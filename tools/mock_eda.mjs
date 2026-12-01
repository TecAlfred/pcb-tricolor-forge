// tools/mock_eda.mjs —— 第 2 级验证：在 Node 里用假的 eda 对象把 create_in_eda.js 完整跑一遍。
// 用法：node tools/mock_eda.mjs <create_in_eda.js|create_in_eda.bridge.js> [geometry.json]
// 判定：脚本无异常、IMAGE 按层计数与 geometry.delivery 一致、horizonMirror 全为 false、
//      rotation 全为 0、板框 1 条、有孔时 NPTH 焊盘 1 个且 metallization=false、调用了 save()。
// 这只证明"脚本结构和调用参数正确"，不证明当前 EDA 版本真能执行（那是第 3 级，需要实机）。
import { readFileSync } from 'node:fs';

export function makeMockEda({ nonEmpty = false, docType = 3 } = {}) {
  const log = { polylines: [], images: [], pads: [], saved: false, toasts: 0, dialogs: [] };
  const empty = () => ({ getAllPrimitiveId: async () => (nonEmpty ? ['x'] : []) });
  const eda = {
    dmt_SelectControl: { getCurrentDocumentInfo: async () => ({ documentType: docType, uuid: 'mock-doc' }) },
    pcb_MathPolygon: {
      createPolygon: (p) => (Array.isArray(p) && p.length >= 6 ? { kind: 'poly', p } : undefined),
      createComplexPolygon: (s) => {
        if (!Array.isArray(s) || !s.every((r) => Array.isArray(r) && typeof r[0] === 'number')) return undefined;
        return { kind: 'complex', s };
      },
    },
    pcb_PrimitivePolyline: { ...empty(), create: async (net, layer, poly, w, lock) => { log.polylines.push({ layer, w }); return {}; } },
    pcb_PrimitiveImage: {
      ...empty(),
      create: async (x, y, poly, layer, w, h, rot, mirror, lock) => {
        log.images.push({ x, y, layer, w, h, rot, mirror, lock, kind: poly && poly.kind }); return {};
      },
    },
    pcb_PrimitivePad: {
      ...empty(),
      create: async (layer, num, x, y, rot, shape, net, hole, hx, hy, hr, metal, type) => {
        log.pads.push({ layer, num, x, y, shape, hole, metal }); return {};
      },
    },
    pcb_Document: { save: async () => { log.saved = true; return true; }, zoomToBoardOutline: async () => true },
    sys_Message: { showToastMessage: () => { log.toasts++; } },
    sys_Dialog: { showInformationMessage: (m) => { log.dialogs.push(String(m)); } },
  };
  for (const n of ['pcb_PrimitiveLine', 'pcb_PrimitiveArc', 'pcb_PrimitiveFill', 'pcb_PrimitiveRegion',
    'pcb_PrimitiveString', 'pcb_PrimitiveVia', 'pcb_PrimitiveComponent', 'pcb_PrimitivePour',
    'pcb_PrimitiveDimension', 'pcb_PrimitiveObject']) eda[n] = empty();
  return { eda, log };
}

export async function runScript(code, eda) {
  const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor;
  globalThis.__pcbforge = undefined;
  const ret = await new AsyncFunction('eda', code)(eda);
  for (let i = 0; i < 2000 && globalThis.__pcbforge && globalThis.__pcbforge.state === 'running'; i++) {
    await new Promise((r) => setTimeout(r, 1));
  }
  return { ret, status: globalThis.__pcbforge };
}

export function judge(log, status, geo) {
  const errs = [];
  if (!status || status.state !== 'done') errs.push('脚本未完成：' + JSON.stringify(status));
  const byLayer = {};
  for (const im of log.images) byLayer[im.layer] = (byLayer[im.layer] || 0) + 1;
  if (geo) {
    const map = { copperFront: 1, back: 6, front: 5, silkFront: 3, copperBack: 2, silkBack: 4 };
    for (const [k, id] of Object.entries(map)) {
      if ((byLayer[id] || 0) !== geo.delivery.image_counts[k]) errs.push(`图层 ${k} 计数 ${byLayer[id] || 0} ≠ ${geo.delivery.image_counts[k]}`);
    }
    if (!!geo.hole !== (log.pads.length === 1)) errs.push('挂孔数量不符');
  }
  if (log.images.some((i) => i.mirror !== false)) errs.push('存在 horizonMirror!==false 的 IMAGE');
  if (log.images.some((i) => i.rot !== 0)) errs.push('存在 rotation!==0 的 IMAGE');
  if (log.images.some((i) => !(i.w > 0 && i.h > 0))) errs.push('存在宽高非正的 IMAGE');
  if (log.polylines.length !== 1 || log.polylines[0].layer !== 11) errs.push('板框不是恰好 1 条');
  if (log.pads.some((p) => p.metal !== false || p.layer !== 12)) errs.push('挂孔不是多层 NPTH');
  if (!log.saved) errs.push('未调用 save()');
  return { ok: errs.length === 0, errs, byLayer, images: log.images.length, pads: log.pads.length };
}

if (process.argv[1] && process.argv[1].endsWith('mock_eda.mjs')) {
  const [, , scriptPath, geoPath] = process.argv;
  const code = readFileSync(scriptPath, 'utf8');
  const geo = geoPath ? JSON.parse(readFileSync(geoPath, 'utf8')) : null;
  const { eda, log } = makeMockEda();
  const { status } = await runScript(code, eda);
  const r = judge(log, status, geo);
  // 反例：非空图页必须被拒绝
  const neg = makeMockEda({ nonEmpty: true });
  const s2 = (await runScript(code, neg.eda)).status;
  if (!(s2 && s2.state === 'error' && neg.log.images.length === 0)) { r.ok = false; r.errs.push('非空图页没有被拒绝'); }
  const neg2 = makeMockEda({ docType: 1 });
  const s3 = (await runScript(code, neg2.eda)).status;
  if (!(s3 && s3.state === 'error' && neg2.log.images.length === 0)) { r.ok = false; r.errs.push('非 PCB 图页没有被拒绝'); }
  console.log(JSON.stringify(r, null, 1));
  process.exit(r.ok ? 0 : 1);
}
