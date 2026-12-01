"""嘉立创EDA 桥（clean-room 实现，与官方 Run API Gateway 扩展协议兼容）。

为什么自己写：官方 easyeda-api skill 的 bridge-server.mjs 仓库里没有 LICENSE 文件，不便随仓库再分发；
它也需要 node + ws。这里只按扩展公开的协议（Apache-2.0：easyeda/eext-run-api-gateway）重新实现：

  扩展 → ws://127.0.0.1:{49620..49629}/eda
  服务端发 {type:"handshake", service:"easyeda-bridge"}
  扩展发 {type:"register", windowId}；心跳 ping/pong
  服务端发 {type:"execute", id, code}；扩展回 {type:"result"|"error", id, result|error}
  另提供 GET /health（与官方同字段），方便 curl 检查。

如果端口上已经有官方 node 桥在跑（/health 返回 service=easyeda-bridge 且不是本实现），
EdaClient 会自动改用它的 HTTP /execute，不会抢端口。

只监听 127.0.0.1。它等同于把 EDA 的脚本入口暴露给本机进程，不要转发到局域网/隧道。
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
import urllib.request
import uuid

PORTS = range(49620, 49630)
SERVICE = "easyeda-bridge"
IMPL = "pcbforge"


def probe_existing(timeout: float = 0.6) -> dict | None:
    for port in PORTS:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
                d = json.loads(r.read().decode())
                if d.get("service") == SERVICE:
                    d["port"] = port
                    return d
        except Exception:
            continue
    return None


class _Server:
    def __init__(self):
        self.clients: dict[str, object] = {}
        self.active: str | None = None
        self.pending: dict[str, asyncio.Future] = {}
        self.port: int | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self._stop = None

    async def _handler(self, ws):
        path = getattr(getattr(ws, "request", None), "path", "/eda")
        await ws.send(json.dumps({"type": "handshake", "service": SERVICE, "clientType": "eda",
                                  "timestamp": int(time.time() * 1000)}))
        wid = None
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except Exception:
                    continue
                t = msg.get("type")
                if t == "register" and msg.get("windowId"):
                    wid = msg["windowId"]
                    self.clients[wid] = ws
                    if not self.active or self.active not in self.clients:
                        self.active = wid
                elif t == "ping":
                    await ws.send(json.dumps({"type": "pong", "id": msg.get("id"),
                                              "timestamp": int(time.time() * 1000)}))
                elif t in ("result", "error"):
                    fut = self.pending.pop(msg.get("id"), None)
                    if fut and not fut.done():
                        if t == "result":
                            fut.set_result(msg.get("result"))
                        else:
                            fut.set_exception(RuntimeError(msg.get("error") or "EDA error"))
        finally:
            if wid and self.clients.get(wid) is ws:
                del self.clients[wid]
                if self.active == wid:
                    self.active = next(iter(self.clients), None)
            _ = path

    def _health(self):
        return {"service": SERVICE, "impl": IMPL, "status": "ok", "edaConnected": bool(self.clients),
                "edaWindowCount": len(self.clients), "activeWindowId": self.active,
                "pendingRequests": len(self.pending), "timestamp": int(time.time() * 1000)}

    async def _serve(self, ready: threading.Event):
        from websockets.asyncio.server import serve
        from websockets.datastructures import Headers
        from websockets.http11 import Response

        def process_request(conn, request):
            if request.path.startswith("/health") or request.path.startswith("/eda-windows"):
                body = json.dumps(self._health() if request.path.startswith("/health") else
                                  {"windows": [{"windowId": k, "active": k == self.active} for k in self.clients],
                                   "activeWindowId": self.active, "count": len(self.clients)}).encode()
                return Response(200, "OK", Headers([("Content-Type", "application/json"),
                                                    ("Content-Length", str(len(body)))]), body)
            return None

        last = None
        for port in PORTS:
            try:
                server = await serve(self._handler, "127.0.0.1", port, process_request=process_request,
                                     max_size=None, ping_interval=None)
                self.port = port
                break
            except OSError as e:
                last = e
        else:
            raise RuntimeError(f"49620-49629 全部被占用：{last}")
        self._stop = asyncio.Event()
        ready.set()
        async with server:
            await self._stop.wait()

    def start(self, timeout: float = 5.0):
        ready = threading.Event()
        err = []

        def run():
            self.loop = asyncio.new_event_loop()
            try:
                self.loop.run_until_complete(self._serve(ready))
            except Exception as e:  # pragma: no cover
                err.append(e)
                ready.set()

        threading.Thread(target=run, daemon=True, name="pcbforge-bridge").start()
        ready.wait(timeout)
        if err:
            raise err[0]
        return self.port

    def stop(self):
        if self.loop and self._stop:
            self.loop.call_soon_threadsafe(self._stop.set)

    def execute(self, code: str, timeout: float = 30.0, window: str | None = None):
        wid = window or self.active
        if not wid or wid not in self.clients:
            raise RuntimeError("没有已连接的 EDA 窗口：打开嘉立创EDA → 顶部 API Gateway → Reconnect")
        ws = self.clients[wid]

        async def go():
            rid = str(uuid.uuid4())
            fut = self.loop.create_future()
            self.pending[rid] = fut
            await ws.send(json.dumps({"type": "execute", "id": rid, "code": code, "windowId": wid,
                                      "timestamp": int(time.time() * 1000)}))
            try:
                return await asyncio.wait_for(fut, timeout)
            finally:
                self.pending.pop(rid, None)

        return asyncio.run_coroutine_threadsafe(go(), self.loop).result(timeout + 5)


class EdaClient:
    """统一入口：优先复用已在跑的官方桥，否则在本进程里起一个兼容桥。"""

    def __init__(self):
        self.mode = None
        self.port = None
        self._srv: _Server | None = None

    def connect(self, wait_s: float = 60.0) -> dict:
        ex = probe_existing()
        if ex and ex.get("impl") != IMPL:
            self.mode, self.port = "external-http", ex["port"]
        else:
            self._srv = _Server()
            self.port = self._srv.start()
            self.mode = "embedded"
        t0 = time.time()
        while time.time() - t0 < wait_s:
            h = self.health()
            if h.get("edaConnected"):
                return h
            time.sleep(1.5)
        return self.health()

    def health(self) -> dict:
        if self.mode == "embedded":
            return {**self._srv._health(), "port": self.port, "mode": self.mode}
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=3) as r:
            return {**json.loads(r.read().decode()), "port": self.port, "mode": self.mode}

    def execute(self, code: str, timeout: float = 30.0):
        if self.mode == "embedded":
            return self._srv.execute(code, timeout)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/execute",
                                     data=json.dumps({"code": code}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout + 5) as r:
            d = json.loads(r.read().decode())
        if not d.get("success"):
            raise RuntimeError(d.get("error"))
        return d.get("result")

    def close(self):
        if self._srv:
            self._srv.stop()


def push_board(script_path: str, poll_s: float = 2.0, max_wait_s: float = 1800, wait_connect_s: float = 90,
               client: EdaClient | None = None, log=print) -> dict:
    """把 create_in_eda.bridge.js 送进 EDA：先探针（文档类型/空白），再异步启动，轮询到 done/error。
    超时 ≠ 没执行：任何异常都先读状态，不盲目重发（规则手册 §8）。"""
    from .eda_script import LAYER_COUNT_JS, PROBE_JS, STATUS_JS
    own = client is None
    c = client or EdaClient()
    try:
        h = c.connect(wait_connect_s) if own else c.health()
        if not h.get("edaConnected"):
            return {"ok": False, "stage": "connect", "health": h,
                    "hint": "EDA 没连上：嘉立创EDA → 扩展管理器勾选 Run API Gateway「允许外部交互」→ 顶部 API Gateway → Reconnect"}
        probe = c.execute(PROBE_JS)
        log(f"[eda] 当前文档 {probe}")
        if not probe or probe.get("documentType") != 3:
            return {"ok": False, "stage": "probe", "probe": probe, "hint": "请先打开一个空白 PCB 图页"}
        code = open(script_path, encoding="utf-8").read()
        try:
            started = c.execute(code, timeout=60)
        except Exception as e:
            log(f"[eda] 启动请求异常（{e}），先读状态再决定，不重发")
            started = None
        t0 = time.time()
        st = None
        while time.time() - t0 < max_wait_s:
            st = c.execute(STATUS_JS)
            if st and st.get("state") in ("done", "error"):
                break
            if st:
                log(f"[eda] {st.get('stage')} {st.get('created', 0)}/{st.get('total', '?')}")
            time.sleep(poll_s)
        counts = c.execute(LAYER_COUNT_JS) if st and st.get("state") == "done" else None
        return {"ok": bool(st and st.get("state") == "done"), "started": started, "status": st,
                "doc_uuid": probe.get("uuid"), "layer_counts": counts,
                "validation_stage_3": "live_created" if st and st.get("state") == "done" else "failed"}
    finally:
        if own:
            c.close()
