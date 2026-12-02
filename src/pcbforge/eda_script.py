"""geometry.json → 嘉立创EDA专业版脚本（create_in_eda.js）。

骨架逐条照抄本项目已在实机跑通的 R9（3090 个 IMAGE 实机逐层核验）：
  * 先确认当前是 PCB 图页（documentType===3），再做 13 类图元空白检查，任一非空即停；
  * 每个 source 一次 createComplexPolygon(source)，再 pcb_PrimitiveImage.create(bbox左, bbox上, poly, layer, w, h, 0, false, false)；
  * 板框 pcb_PrimitivePolyline.create('', 11, createPolygon(outline), 4, false)；
  * 完成后 save() + zoomToBoardOutline()。
新增（未经实机验证，首次使用请在 3D 里确认）：挂孔用 NPTH 焊盘 pcb_PrimitivePad.create(12, ...metallization=false)。

两种投递：
  mode="manual"：EDA「高级 → 运行脚本 → 导入」手动运行；
  mode="bridge"：经 Run API Gateway 执行。桥请求 30 s 超时，所以脚本立即 return，
                 进度写在 globalThis.__pcbforge，由调用方轮询。
"""
from __future__ import annotations

import json
from pathlib import Path

LAYER_KEYS = [("TOP", "copperFront"), ("TOP_SOLDER_MASK", "front"), ("TOP_SILKSCREEN", "silkFront"),
              ("BOTTOM", "copperBack"), ("BOTTOM_SOLDER_MASK", "back"), ("BOTTOM_SILKSCREEN", "silkBack")]

_BODY = r"""
const L={TOP:1,BOTTOM:2,TOP_SILKSCREEN:3,BOTTOM_SILKSCREEN:4,TOP_SOLDER_MASK:5,BOTTOM_SOLDER_MASK:6,BOARD_OUTLINE:11,MULTI:12};
const ST=globalThis.__pcbforge;
const say=(m)=>{try{eda.sys_Message.showToastMessage(m);}catch(_){}};
const step=(stage,extra)=>{ST.stage=stage;Object.assign(ST,extra||{});};
step('checking');
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
if(!doc||doc.documentType!==3)throw new Error('请先打开并聚焦一个空白 PCB 图页（不是 2D/3D 预览页、原理图或首页），再运行。');
ST.docUuid=doc.uuid||null;
const apiNames=['pcb_PrimitivePolyline','pcb_PrimitiveImage','pcb_PrimitivePad','pcb_PrimitiveLine','pcb_PrimitiveArc','pcb_PrimitiveFill','pcb_PrimitiveRegion','pcb_PrimitiveString','pcb_PrimitiveVia','pcb_PrimitiveComponent','pcb_PrimitivePour','pcb_PrimitiveDimension','pcb_PrimitiveObject'];
for(const name of apiNames){
  const api=eda[name];
  if(!api||typeof api.getAllPrimitiveId!=='function')throw new Error('当前 EDA 不支持空白检查：'+name+'。请核对版本，不要删掉检查强行运行。');
  const ids=await api.getAllPrimitiveId();
  if(!Array.isArray(ids))throw new Error('无法确认 PCB 是否空白，已停止。');
  if(ids.length)throw new Error('检测到已有图元（'+name+'）。请新建空白 PCB 再运行；本脚本不会覆盖已有设计。');
}
const g=__GEOMETRY__;
if(g.generator!=='pcbforge'||g.version!==2)throw new Error('几何版本异常。');
const m=g.mirroring||{};
if(m.eda_bottom_horizonMirror!==false||m.bottom_copper_storage!=='same_as_front')throw new Error('镜像约定异常：底层铜应与正面同坐标，且所有 IMAGE horizonMirror=false。');
const isNum=v=>typeof v==='number'&&isFinite(v);
const bboxOf=(sources)=>{let l=Infinity,b=Infinity,r=-Infinity,t=-Infinity;
  for(const s of sources)for(const ring of s)for(let i=0;i<ring.length;){
    if(typeof ring[i]==='string'){i++;continue;}const x=ring[i],y=ring[i+1];
    if(!isNum(x)||!isNum(y))throw new Error('路径坐标异常。');
    l=Math.min(l,x);r=Math.max(r,x);b=Math.min(b,y);t=Math.max(t,y);i+=2;}
  return {l,b,r,t};};
const ob=bboxOf([[g.outline]]);
const layers=__LAYERS__;
let total=0;
for(const [layer,key] of layers){
  const src=g[key];
  if(!Array.isArray(src))throw new Error('缺少图层：'+key);
  if(g.delivery.image_counts[key]!==src.length)throw new Error('图元数与投递记录不一致：'+key);
  for(const s of src){
    if(!Array.isArray(s)||!s.length)throw new Error('source 结构异常：'+key);
    for(const ring of s)if(!Array.isArray(ring)||ring.length<6||!isNum(ring[0])||!isNum(ring[1]))
      throw new Error('轮廓结构异常（必须是扁平的 [外环, 孔...]）：'+key);
  }
  if(src.length){const bb=bboxOf(src);
    if(bb.l<ob.l-1e-3||bb.r>ob.r+1e-3||bb.b<ob.b-1e-3||bb.t>ob.t+1e-3)throw new Error('图层超出板框：'+key);}
  total+=src.length;
}
if(total!==g.delivery.image_primitive_count_total)throw new Error('IMAGE 总数异常：'+total);
step('creating',{total:total,created:0});
const poly=eda.pcb_MathPolygon.createPolygon(g.outline);
if(!poly)throw new Error('板框数据解析失败');
const outlinePrim=await eda.pcb_PrimitivePolyline.create('',L.BOARD_OUTLINE,poly,4,false);
if(!outlinePrim)throw new Error('板框图元创建失败');
// API 只能建出『线条』类型的折线，无法把它设成『板框』类型（EPCB_PrimitiveType 无 BoardOutline，
// polyline 也没有可写的类型属性）。必须由用户在属性面板改类型，否则 EDA 不认它为板子外形。
ST.outlineId=(()=>{try{return outlinePrim.getState_PrimitiveId();}catch(_){return null;}})();
if(g.hole){
  const d=g.hole.d_mm/0.0254;
  const pad=await eda.pcb_PrimitivePad.create(L.MULTI,'H1',g.hole.x_mil,g.hole.y_mil,0,['ELLIPSE',d,d],'',['ROUND',d],0,0,0,false,0);
  if(!pad)throw new Error('挂孔（NPTH）创建失败');
  ST.hole='created';
}
let count=0;
for(const [layer,key] of layers){
  let i=0;
  for(const s of g[key]){
    i++;
    const bb=bboxOf([s]);
    if(!(bb.r>bb.l&&bb.t>bb.b))throw new Error('source BBox 异常：'+key+' 第'+i+'块');
    const p=eda.pcb_MathPolygon.createComplexPolygon(s);
    if(!p)throw new Error('图形数据解析失败：'+key+' 第'+i+'块');
    const img=await eda.pcb_PrimitiveImage.create(bb.l,bb.t,p,layer,bb.r-bb.l,bb.t-bb.b,0,false,false);
    if(!img)throw new Error('图元创建失败：'+key+' 第'+i+'块');
    count++;ST.created=count;
    if(count%250===0)say(g.name+'：已创建 '+count+'/'+total+' 个图像');
  }
}
if(count!==total)throw new Error('实际创建数量异常：'+count+'/'+total);
step('saving');
const saved=await eda.pcb_Document.save();
// 自动选中板框那条折线，方便用户直接在属性面板改『类型』
try{
  if(ST.outlineId && eda.pcb_SelectControl && eda.pcb_SelectControl.doSelectPrimitives){
    await eda.pcb_SelectControl.doSelectPrimitives([ST.outlineId]);
  }
}catch(_){}
try{await eda.pcb_Document.zoomToBoardOutline();}catch(_){}
step('done',{saved:!!saved});
"""

_MANUAL_FINISH = r"""
eda.sys_Dialog.showInformationMessage('已创建 1 条板框'+(g.hole?' + 1 个 NPTH 挂孔':'')+' + '+count+' 个 IMAGE。'+
 '保存'+(saved?'成功':'未确认，请手动 Ctrl+S')+'。\n\n【必做】板框那条线已被自动选中：请在右侧属性面板把「类型」从『线条』改成『板框』，'+
 '否则嘉立创EDA 不会把它当作板子外形（3D 预览和 Gerber 都会是直角矩形）。'+
 '\n\n下一步：打开 3D 预览翻面检查背面方向；「导入更新」后把阻焊设为 '+g.process.mask+
 '、丝印设为 '+g.process.silk+'、表面处理设为沉金，再跑 DRC。',g.name,'知道了');
"""

_MANUAL_FAIL = r"""
eda.sys_Dialog.showInformationMessage(String(e)+'\n已中断，可能留下部分图元。不要在同一文档盲目重跑：先撤销或新建空白 PCB。',g_name,'知道了');
"""


def build_script(geo: dict, mode: str = "manual") -> str:
    if mode not in ("manual", "bridge"):
        raise ValueError("mode 只能是 manual | bridge")
    layers_js = "[" + ",".join(f"[L.{a},'{b}']" for a, b in LAYER_KEYS) + "]"
    body = _BODY.replace("__GEOMETRY__", json.dumps(geo, ensure_ascii=False, separators=(",", ":"))) \
                .replace("__LAYERS__", layers_js)
    name = json.dumps(geo.get("name", "pcbforge"), ensure_ascii=False)
    total = geo["delivery"]["image_primitive_count_total"]
    head = (f"// pcbforge · {geo.get('name')} · 1 板框 + {total} IMAGE"
            f"{' + 1 NPTH 挂孔' if geo.get('hole') else ''}\n"
            "// 用法：嘉立创EDA专业版 → 新建空白 PCB → 高级 → 运行脚本 → 导入本文件 → 运行一次（不要连点）。\n"
            "// 脚本检测到已有图元会直接停止，不会删除或覆盖旧设计。\n")
    init = (f"globalThis.__pcbforge={{state:'running',stage:'init',name:{name},created:0,total:{total},"
            "started:Date.now()};\n")
    if mode == "manual":
        return (head + init + "(async()=>{const g_name=" + name + ";\ntry{" + body + _MANUAL_FINISH +
                "globalThis.__pcbforge.state='done';\n}catch(e){globalThis.__pcbforge.state='error';"
                "globalThis.__pcbforge.error=String(e);" + _MANUAL_FAIL + "}})();\n")
    return (head + "if(globalThis.__pcbforge&&globalThis.__pcbforge.state==='running')"
            "return {started:false,reason:'已有 pcbforge 任务在运行',status:globalThis.__pcbforge};\n" + init +
            "(async()=>{try{" + body + "globalThis.__pcbforge.state='done';\n}catch(e){"
            "globalThis.__pcbforge.state='error';globalThis.__pcbforge.error=String(e);}})();\n"
            f"return {{started:true,total:{total}}};\n")


def write_scripts(geometry_json: str | Path, outdir: str | Path | None = None) -> dict:
    geometry_json = Path(geometry_json)
    geo = json.loads(geometry_json.read_text(encoding="utf-8"))
    outdir = Path(outdir) if outdir else geometry_json.parent
    outdir.mkdir(parents=True, exist_ok=True)
    out = {}
    for mode, fname in (("manual", "create_in_eda.js"), ("bridge", "create_in_eda.bridge.js")):
        p = outdir / fname
        p.write_text(build_script(geo, mode), encoding="utf-8")
        out[mode] = str(p)
    return out


STATUS_JS = "return globalThis.__pcbforge||null;"

PROBE_JS = r"""
const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
const counts={};
for(const n of ['pcb_PrimitivePolyline','pcb_PrimitiveImage','pcb_PrimitivePad']){
  try{const ids=await eda[n].getAllPrimitiveId();counts[n]=Array.isArray(ids)?ids.length:null;}catch(e){counts[n]='err';}
}
return {hasDoc:!!d,documentType:d?d.documentType:null,uuid:d?d.uuid:null,counts};
"""

LAYER_COUNT_JS = r"""
const out={};
for(const [k,id] of [['TOP',1],['BOTTOM',2],['TOP_SILKSCREEN',3],['BOTTOM_SILKSCREEN',4],['TOP_SOLDER_MASK',5],['BOTTOM_SOLDER_MASK',6]]){
  try{const ids=await eda.pcb_PrimitiveImage.getAllPrimitiveId(id);out[k]=Array.isArray(ids)?ids.length:null;}catch(e){out[k]='err:'+e;}
}
return out;
"""
