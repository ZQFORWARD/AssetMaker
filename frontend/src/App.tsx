import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ArrowDown,ArrowDownToLine,ArrowUpRight,Box,Boxes,Check,CheckCheck,ChevronRight,CircleAlert,DoorOpen,FileJson,Footprints,ImagePlus,Layers,Link2,ListChecks,LoaderCircle,PanelTop,PanelsTopLeft,Play,RefreshCw,RotateCcw,Settings2,Square,Terminal,Upload,Workflow,X,TreeDeciduous,Sprout,Flower2} from 'lucide-react';
import {Viewport} from './Viewport';
import {StyleControls,styleNames} from './StyleControls';
import {defaultSpec,defaultPropSpec,defaultVegetationSpec,isProp,isVegetation,makeId,sameGeometrySpec,sameSpec,specErrors,templates,vegetationTemplates} from './types';
import type {Health,InputInfo,Job,Manifest,ModuleKind,ModuleSpec,PropSpec,Provider,Report,Spec,Stage,StyleSettings,VegetationSpec,VegetationKind,ReferenceAnalysis} from './types';

const icons={wall:PanelTop,window:PanelsTopLeft,door:DoorOpen,corner:Boxes,floor:Layers,stairs:Footprints};
const statusNames:Record<string,string>={queued:'排队中',running:'执行中',succeeded:'技术通过',failed:'失败',cancelled:'已取消',pending:'等待'};
const descriptions:Record<string,[string,string,string]>={
  spec:['规格与环境','输入、参数 → 任务规格','按建筑或通用物件规则检查输入与运行环境。'],
  blender:['Blender 后台进程','规格 → GLB / .blend','程序化生成建筑结构、UV、材质与连接点。'],
  source:['本地输入处理','图片 / GLB → 标准输入','图片去背、居中并保留透明主体；GLB 保留源文件。'],
  generate:['本地 TripoSR / 模型导入','标准输入 → 原始 GLB','图片使用本机 CUDA 推理；相同输入可复用推理缓存。'],
  postprocess:['Blender 后台进程','原始 GLB → 游戏物件','规范尺寸、落地、减面、颜色烘焙、LOD 与碰撞。'],
  reuse:['已验收成品','来源任务 → 原始几何','复用原始贴图、网格、LOD、碰撞与风动权重。'],
  style:['本地材质转换','原始材质 → 风格化 GLB','写入新贴图和材质参数，逐个核对几何、UV 和透明通道。'],
  validate:['GLB 数据验收','实际网格 → 几何报告','读取真实 GLB，检查尺寸、面数、UV、法线、LOD 与材质。'],
  import:['Godot 无界面导入','GLB → Godot 资源','在独立项目中导入所有层级、贴图与材质。'],
  verify:['Godot 场景与物理','保存重载 → 验收结果','重载场景后检查尺度、LOD、材质与物理碰撞。'],
  package:['交付打包','已通过资源 → 项目包','保留来源与技术验收报告，生成可独立打开的 Godot 项目。'],
  wind:['Godot 真实渲染','两个固定时间 → 风动画面','使用实际 GPU 渲染验证位移；根部权重另外从 GLB 检查。'],
};
const stageLabels:Record<string,string>={spec:'规格检查',blender:'Blender 生成',source:'输入与参考图',generate:'原始模型',postprocess:'Blender 后处理',reuse:'复用成品几何',style:'本地材质风格转换',validate:'GLB 自动验收',import:'Godot 导入',verify:'Godot 资源与物理验收',wind:'风动渲染验收',package:'交付打包'};
const vegetationDescriptions:Record<string,[string,string,string]>={
  source:['本地参考图分析','参考图 → 配色与轮廓记录','使用本地分割与像素统计辅助参数，不推测真实尺寸。'],
  generate:['EZ-Tree / 本地花草生成器','种子与参数 → 随机变体','与网页参数预览共用同一几何生成代码。'],
  blender:['Blender 植被处理','枝干、叶片 → LOD 与风动网格','生成双面裁切纹理、UV2 风动权重和树干碰撞。'],
};
function localTime(value:string){return new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false,timeZone:'Asia/Taipei'}).format(new Date(value));}
function duration(s:Stage){return s.started&&s.finished?((+new Date(s.finished)-+new Date(s.started))/1000).toFixed(1)+' s':'';}
async function api<T>(url:string,options:RequestInit={}):Promise<T>{
  const response=await fetch(url,{...options,headers:{...(options.body&&!(options.body instanceof FormData)?{'Content-Type':'application/json'}:{}),...options.headers}});
  const result=await response.json();
  if(!response.ok){const detail=result.detail;throw new Error(Array.isArray(detail)?detail.map((e:{msg:string})=>e.msg.replace('Value error, ','')).join('；'):String(detail||'请求失败'));}
  return result;
}
function Badge({status,label}:{status:string;label?:string}){return <span className={'badge '+status}><span className="status-dot"/>{label||statusNames[status]||status}</span>;}
function ReportView({report,title}:{report:Report|null;title:string}){
  return <section className="report-section"><div className="section-heading"><h3>{title}</h3>{report&&<span className={report.passed?'good-text':'bad-text'}>{report.checks.filter(c=>c.passed).length} / {report.checks.length} 通过</span>}</div>
    {report?<div className="checks-grid">{report.checks.map(c=><div className={'check-row '+(!c.passed?'check-failed':'')} key={c.id}>{c.passed?<Check size={15}/>:<CircleAlert size={15}/>}<div><span>{c.label}</span><small>{c.detail}</small></div></div>)}</div>:<p className="quiet-empty">构建后显示实际产物的验收结果。</p>}</section>;
}
type Update=(value:Partial<ModuleSpec>&Partial<PropSpec>|Record<string,unknown>)=>void;
function ModuleFields({spec:s,update}:{spec:ModuleSpec;update:Update}){
  return <>
    <label className="field"><span>{s.kind==='stairs'?'水平跨度':'模块跨度'}<output>{s.width.toFixed(1)} m</output></span><input type="range" aria-label="模块跨度" min="2" max="8" step=".5" value={s.width} onChange={e=>update({width:+e.target.value})}/></label>
    {s.kind!=='floor'&&<label className="field"><span>{s.kind==='stairs'?'总高度':'层高'}<output>{s.height.toFixed(2)} m</output></span><input type="range" aria-label="层高" min="2.5" max="4" step=".25" value={s.height} onChange={e=>update({height:+e.target.value})}/></label>}
    {s.kind!=='stairs'&&<label className="field"><span>{s.kind==='floor'?'板厚':'墙厚'}<output>{s.thickness.toFixed(2)} m</output></span><input type="range" aria-label="厚度" min=".12" max=".5" step=".02" value={s.thickness} onChange={e=>update({thickness:+e.target.value})}/></label>}
    {['door','window'].includes(s.kind)&&<label className="field"><span>开口净宽<output>{s.opening.toFixed(1)} m</output></span><input type="range" aria-label="开口净宽" min=".7" max="3" step=".1" value={s.opening} onChange={e=>update({opening:+e.target.value})}/></label>}
    <label className="field">共享材质<select value={s.material} onChange={e=>update({material:e.target.value})}><option value="concrete">清水混凝土</option><option value="brick">暖色砖墙</option><option value="wood">木板饰面</option></select></label>
  </>;
}
function PropFields({spec:s,update,provider}:{spec:PropSpec;update:Update;provider?:Provider}){
  return <>
    <label className="field">实际高度（米）<input type="number" aria-label="实际高度" min=".05" max="50" step=".05" value={s.target_height} onChange={e=>update({target_height:+e.target.value})}/></label>
    <label className="field"><span>朝向调整<output>{s.rotation_y}°</output></span><input type="range" aria-label="朝向调整" min="-180" max="180" step="15" value={s.rotation_y} onChange={e=>update({rotation_y:+e.target.value})}/></label>
    {s.source==='image'&&<><label className="field">本地模型<select value="triposr" disabled><option>TripoSR · MIT · 本地 CUDA</option></select><small className={provider?.ready?'good-text':'bad-text'}>{provider?.ready?provider.device:'模型未就绪，请运行 setup-local-model.cmd'}</small></label>
      <label className="field">图片背景<select value={s.background} onChange={e=>update({background:e.target.value})}><option value="auto">自动去背 / 保留透明主体</option><option value="alpha">使用已有透明通道</option><option value="keep">保留背景</option></select></label>
      <label className="field">生成质量<select value={s.resolution} onChange={e=>update({resolution:+e.target.value})}><option value="128">快速 · 128</option><option value="192">均衡 · 192</option><option value="256">精细 · 256</option></select></label></>}
    <label className="field">颜色烘焙分辨率<select value={s.texture_size} onChange={e=>update({texture_size:+e.target.value})}><option value="512">512 px</option><option value="1024">1024 px</option><option value="2048">2048 px</option></select><small>仅用于把顶点颜色烘焙成贴图。</small></label>
    <label className="field">LOD 层级<select value={s.lod_count} onChange={e=>update({lod_count:+e.target.value})}><option value="1">仅 LOD0</option><option value="2">LOD0 + LOD1</option><option value="3">LOD0 + LOD1 + LOD2</option></select></label>
    <label className="field">碰撞策略<select value={s.collision} onChange={e=>update({collision:e.target.value})}><option value="convex">简化凸包</option><option value="box">包围盒</option><option value="none">无碰撞</option></select></label>
  </>;
}
function VegetationFields({spec:s,update}:{spec:VegetationSpec;update:Update}){
  return <>
    <label className="field">植株高度（米）<input type="number" aria-label="植株高度" min=".1" max="25" step=".1" value={s.height} onChange={e=>update({height:+e.target.value})}/></label>
    <label className="field"><span>冠幅 / 高度<output>{s.crown_ratio.toFixed(2)}</output></span><input aria-label="冠幅比例" type="range" min=".2" max="1.8" step=".05" value={s.crown_ratio} onChange={e=>update({crown_ratio:+e.target.value})}/></label>
    {['tree','shrub'].includes(s.kind)&&<label className="field">树冠形状<select value={s.shape} onChange={e=>update({shape:e.target.value})}><option value="round">舒展圆冠</option><option value="conical">锥形</option><option value="columnar">柱形</option></select></label>}
    {s.kind!=='grass'&&<label className="field"><span>{s.kind==='flowers'?'茎秆密度':'枝条密度'}<output>{s.branch_density.toFixed(1)}</output></span><input type="range" aria-label="枝条密度" min=".3" max="2" step=".1" value={s.branch_density} onChange={e=>update({branch_density:+e.target.value})}/></label>}
    <label className="field"><span>叶片密度<output>{s.foliage_density.toFixed(1)}</output></span><input aria-label="叶片密度" type="range" min=".2" max="2" step=".1" value={s.foliage_density} onChange={e=>update({foliage_density:+e.target.value})}/></label>
    <label className="field"><span>叶片 / 花瓣尺度<output>{s.leaf_size.toFixed(2)} m</output></span><input type="range" aria-label="叶片尺度" min=".02" max=".8" step=".01" value={s.leaf_size} onChange={e=>update({leaf_size:+e.target.value})}/></label>
    <div className="plant-colors"><label className="field">叶色<input type="color" aria-label="叶色" value={s.leaf_color} onChange={e=>update({leaf_color:e.target.value})}/></label>{['tree','shrub'].includes(s.kind)&&<label className="field">树皮<input type="color" aria-label="树皮颜色" value={s.bark_color} onChange={e=>update({bark_color:e.target.value})}/></label>}{s.kind==='flowers'&&<label className="field">花色<input type="color" aria-label="花色" value={s.flower_color} onChange={e=>update({flower_color:e.target.value})}/></label>}</div>
    <label className="field">随机种子<div className="seed-controls"><input type="number" aria-label="随机种子" min="0" max="2147483647" value={s.seed} onChange={e=>update({seed:Math.max(0,Math.min(2147483647,+e.target.value))})}/><button type="button" aria-label="更换随机种子" onClick={()=>update({seed:crypto.getRandomValues(new Uint32Array(1))[0]%2147483648})}><RefreshCw size={14}/></button></div></label>
    <label className="field">随机变体数量<select value={s.variant_count} onChange={e=>update({variant_count:+e.target.value})}>{[1,2,3,4,5].map(n=><option key={n} value={n}>{n} 个变体</option>)}</select></label>
    <label className="field">LOD 层级<select value={s.lod_count} onChange={e=>update({lod_count:+e.target.value})}>{[1,2,3].map(n=><option key={n} value={n}>{n} 个层级</option>)}</select></label>
    <label className="field"><span>风强<output>{s.wind_strength.toFixed(1)}</output></span><input aria-label="风强" type="range" min="0" max="2" step=".1" value={s.wind_strength} onChange={e=>update({wind_strength:+e.target.value})}/></label>
    <label className="field"><span>风速<output>{s.wind_speed.toFixed(1)}</output></span><input aria-label="风速" type="range" min="0" max="4" step=".1" value={s.wind_speed} onChange={e=>update({wind_speed:+e.target.value})}/></label>
    {s.kind==='tree'&&<label className="field">碰撞<select value={s.collision} onChange={e=>update({collision:e.target.value})}><option value="trunk">仅树干胶囊</option><option value="none">无碰撞</option></select></label>}
  </>;
}
export default function App(){
  const [draft,setDraft]=useState<Spec>(()=>{try{const saved=JSON.parse(localStorage.getItem('assetmaker.draft')||'null');if(saved?.category==='vegetation')return {...defaultVegetationSpec,...saved};if(saved?.kind==='prop')return {...defaultPropSpec,...saved};return saved&&templates.some(t=>t.kind===saved.kind)?{...defaultSpec,...saved}:defaultSpec;}catch{return defaultSpec;}});
  const lastProp=useRef<PropSpec>(isProp(draft)?draft:defaultPropSpec);
  const lastVegetation=useRef<VegetationSpec>(isVegetation(draft)?draft:defaultVegetationSpec);
  const [health,setHealth]=useState<Health|null>(null),[jobs,setJobs]=useState<Job[]>([]);
  const [selectedId,setSelectedId]=useState(()=>{try{const id=localStorage.getItem('assetmaker.selectedJob')||'';return /^[a-f0-9]{32}$/.test(id)?id:'';}catch{return '';}});
  const [view,setView]=useState<'preview'|'pipeline'|'jobs'>('preview'),[nodeId,setNodeId]=useState('blender');
  const [manifest,setManifest]=useState<Manifest>(),[input,setInput]=useState<InputInfo|null>(null),[lod,setLod]=useState(0);
  const [compareBefore,setCompareBefore]=useState(false);
  const [variantIndex,setVariantIndex]=useState(0),[reference,setReference]=useState<ReferenceAnalysis|null>(null),[analyzing,setAnalyzing]=useState(false);
  const [log,setLog]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [submitting,setSubmitting]=useState(false),[uploading,setUploading]=useState(false),[refreshing,setRefreshing]=useState(false);
  const [force,setForce]=useState(false),[showSettings,setShowSettings]=useState(false),[online,setOnline]=useState(false);
  const job=jobs.find(j=>j.id===selectedId)||null,prop=isProp(draft),veg=isVegetation(draft),provider=health?.providers?.find(p=>p.id==='triposr');
  const errors=useMemo(()=>specErrors(draft),[draft]),dirty=job?!sameSpec(draft,job.spec):true;
  const actual=job?.status==='succeeded'&&!dirty,active=job?.status==='queued'||job?.status==='running';
  const existing=job?.status==='succeeded'&&sameGeometrySpec(draft,job.spec)?job:null;
  const styleSource=draft.style?(existing&&dirty?existing.id:actual?job.style_source_id:undefined):undefined;
  const ready=online&&health?.tools.godot?.available&&(styleSource||(health.tools.blender?.available&&(!prop||draft.source==='mesh'||provider?.ready)));
  const name=veg?(vegetationTemplates.find(t=>t.kind===draft.kind)?.name||'植被'):prop?'通用物件':templates.find(t=>t.kind===draft.kind)?.name||'资产';
  const inputId=veg?draft.input_id||'':prop?draft.input_id:'';
  const draftMatches=job&&!dirty;
  const resultKey=veg?'variant_'+variantIndex+'_lod'+Math.max(0,lod):prop&&lod===-1?'raw_glb':prop&&lod>0?'lod'+lod:'glb';
  const originalUrl=existing?.artifacts['before_'+resultKey];
  const before=!!originalUrl&&(!actual||compareBefore);
  const modelUrl=existing?(before?originalUrl:existing.artifacts[resultKey]||existing.artifacts.glb):draftMatches&&!veg?(job.artifacts.preview_glb||job.artifacts.raw_glb):(prop&&draft.source==='mesh'&&input?.id===inputId?input.url:undefined);
  const resultLayer=veg?'变体 '+(variantIndex+1)+' · LOD'+Math.max(0,lod):prop?'LOD'+lod:'GLB';
  const resultStyle=actual&&resultKey!=='raw_glb'?job.spec.style:null;
  const displayLabel=existing?(resultKey==='raw_glb'?'原始 GLB · 未经后处理':!actual?'转换前 · 当前成品 · '+resultLayer:resultStyle?(before?'转换前 · 原始材质':'转换后 · '+styleNames[resultStyle.preset])+' · '+resultLayer:'已验收 · '+resultLayer):modelUrl?(draftMatches&&job?.artifacts.preview_glb?'生成产物 · 待验收':draftMatches&&job?.artifacts.raw_glb?'本地模型原始产物':'输入 GLB · 原始尺寸'):undefined;
  const draftStages=veg?['spec','source','generate','blender','validate','import','verify','wind','package']:prop?['spec','source','generate','postprocess','validate','import','verify','package']:['spec','blender','validate','import','verify','package'];
  if(draft.style)draftStages.splice(draftStages.indexOf('validate'),0,'style');
  const stages:Stage[]=job?.stages||draftStages.map(id=>({id,label:stageLabels[id],status:'pending'}));
  const inspected=stages.find(s=>s.id===nodeId)||stages[1];
  const describe=(id:string)=>isVegetation(job?.spec||draft)?vegetationDescriptions[id]||descriptions[id]:descriptions[id];
  async function reloadJobs(){const r=await api<{jobs:Job[]}>('/api/jobs');setOnline(true);setJobs(old=>JSON.stringify(old)===JSON.stringify(r.jobs)?old:r.jobs);}
  useEffect(()=>{
    let live=true;
    const healthRead=()=>api<Health>('/api/health').then(h=>{if(live){setHealth(h);setOnline(true);}}).catch(()=>{if(live)setOnline(false);});
    healthRead();reloadJobs().catch(e=>setError(e.message));
    const timer=window.setInterval(()=>reloadJobs().catch(()=>setOnline(false)),1000);
    const healthTimer=window.setInterval(healthRead,15000);
    return ()=>{live=false;window.clearInterval(timer);window.clearInterval(healthTimer);};
  },[]);
  useEffect(()=>{localStorage.setItem('assetmaker.draft',JSON.stringify(draft));if(isProp(draft))lastProp.current=draft;if(isVegetation(draft))lastVegetation.current=draft;},[draft]);
  useEffect(()=>{if(veg&&variantIndex>=draft.variant_count)setVariantIndex(0);},[veg,veg?draft.variant_count:0,variantIndex]);
  useEffect(()=>{localStorage.setItem('assetmaker.selectedJob',selectedId);},[selectedId]);
  useEffect(()=>{if(notice){const t=window.setTimeout(()=>setNotice(''),6500);return ()=>window.clearTimeout(t);}},[notice]);
  useEffect(()=>{let live=true;setInput(null);if(inputId)api<InputInfo>('/api/inputs/'+inputId).then(r=>{if(live)setInput(r);}).catch(e=>{if(live)setError(e.message);});return ()=>{live=false;};},[inputId]);
  useEffect(()=>{let live=true;setReference(null);if(veg&&inputId){setAnalyzing(true);api<ReferenceAnalysis>('/api/vegetation/reference',{method:'POST',body:JSON.stringify({input_id:inputId,kind:draft.kind})}).then(r=>{if(live)setReference(r);}).catch(e=>{if(live)setError(e.message);}).finally(()=>{if(live)setAnalyzing(false);});}else setAnalyzing(false);return ()=>{live=false;};},[inputId,veg?draft.kind:'']);
  const manifestUrl=(draftMatches||existing)?job?.artifacts.manifest:undefined;
  useEffect(()=>{let live=true;setManifest(undefined);if(manifestUrl)api<Manifest>(manifestUrl).then(m=>{if(live)setManifest(m);}).catch(()=>{});return ()=>{live=false;};},[manifestUrl]);
  useEffect(()=>{if(!selectedId){setLog('');return;}let live=true;const read=()=>api<{text:string}>('/api/jobs/'+selectedId+'/log').then(r=>{if(live)setLog(r.text);}).catch(()=>{});read();const timer=window.setInterval(read,active?1000:6000);return ()=>{live=false;window.clearInterval(timer);};},[selectedId,active]);
  function update(patch:Record<string,unknown>){setError('');setDraft(old=>{const next={...old,...patch} as Spec;if(!isProp(next)&&!isVegetation(next)&&(patch.width!==undefined||patch.material))next.asset_id=makeId(next);return next;});}
  function selectStyle(style:StyleSettings|null){setCompareBefore(false);setLod(old=>Math.max(old,0));update({style});}
  function chooseTemplate(kind:ModuleKind){if(draft.kind===kind)return;const base=isProp(draft)||isVegetation(draft)?defaultSpec:draft;const next:ModuleSpec={...base,kind,category:'module',width:kind==='stairs'?4.5:4,height:3,opening:kind==='door'?1.2:1.6};next.asset_id=makeId(next);setSelectedId('');setDraft(next);setView('preview');setError('');setLod(0);}
  function chooseProp(){if(prop)return;setSelectedId('');setDraft(lastProp.current);setView('preview');setNodeId('generate');setLod(0);setError('');}
  function chooseVegetation(kind:VegetationKind){if(draft.kind===kind)return;const t=vegetationTemplates.find(t=>t.kind===kind)!;const base=lastVegetation.current;setSelectedId('');setDraft({...base,kind,asset_id:kind+'_variants',height:t.height,crown_ratio:t.ratio,leaf_size:t.leaf,collision:kind==='tree'?'trunk':'none'});setVariantIndex(0);setLod(0);setNodeId('generate');setView('preview');setError('');}
  function chooseJob(value:Job){setSelectedId(value.id);setDraft(value.spec);setNodeId(value.spec.style?'style':isProp(value.spec)?'postprocess':'blender');setVariantIndex(0);setLod(0);setCompareBefore(false);setError('');}
  function applyInput(value:InputInfo){if(veg&&value.kind!=='image'){setError('植被参考文件需要图片。');return;}setInput(value);setDraft(old=>isVegetation(old)?{...old,input_id:value.id}:({...defaultPropSpec,...(isProp(old)?old:{}),input_id:value.id,source:value.kind,asset_id:('prop_'+value.name.replace(/\.[^.]+$/,'').toLowerCase().replace(/[^a-z0-9_]/g,'_')).slice(0,63)} as PropSpec));setView('preview');setError('');setNotice(veg?'参考图已保存，正在估算配色与轮廓。':'输入已保存在本机，点击构建开始处理。');}
  async function upload(file:File){setUploading(true);setError('');try{const form=new FormData();form.append('file',file);applyInput(await api<InputInfo>('/api/inputs',{method:'POST',body:form}));}catch(e){setError((e as Error).message);}finally{setUploading(false);}}
  async function example(){setUploading(true);try{applyInput(await api<InputInfo>('/api/inputs/example',{method:'POST'}));}catch(e){setError((e as Error).message);}finally{setUploading(false);}}
  async function vegetationExample(){if(!veg)return;setUploading(true);try{applyInput(await api<InputInfo>('/api/vegetation/example?kind='+draft.kind,{method:'POST'}));}catch(e){setError((e as Error).message);}finally{setUploading(false);}}
  async function submit(){
    if(errors.length||submitting)return;setSubmitting(true);setError('');
    try{const r=await api<{job:Job;reused:boolean}>('/api/jobs',{method:'POST',body:JSON.stringify({spec:draft,force,style_source_id:styleSource})});setSelectedId(r.job.id);setJobs(old=>[r.job,...old.filter(j=>j.id!==r.job.id)]);setLod(0);setCompareBefore(false);if(draft.style)setNodeId('style');setNotice(r.reused?'已选中相同规格的现有任务。':styleSource?'已提交风格转换，复用当前资产的原始几何。':'任务已提交，正在本机处理。');}
    catch(e){setError((e as Error).message);}finally{setSubmitting(false);}
  }
  async function retry(){if(!job)return;try{const r=await api<{job:Job}>('/api/jobs/'+job.id+'/retry',{method:'POST'});chooseJob(r.job);setJobs(old=>[r.job,...old]);setNotice('已创建重试任务；可用的原始推理结果将被复用。');}catch(e){setError((e as Error).message);}}
  async function cancel(){if(!job)return;try{await api('/api/jobs/'+job.id+'/cancel',{method:'POST'});setNotice('已请求停止当前任务的工具进程。');await reloadJobs();}catch(e){setError((e as Error).message);}}
  async function openGodot(mode:string){if(!job)return;try{await api('/api/jobs/'+job.id+'/open-godot?mode='+mode,{method:'POST'});setNotice('已启动此任务的独立 Godot '+(mode==='editor'?'验收项目。':'预览窗口。'));}catch(e){setError((e as Error).message);}}
  async function approve(){if(!job)return;try{const r=await api<Job>('/api/jobs/'+job.id+'/approve',{method:'POST'});setJobs(old=>old.map(j=>j.id===r.id?r:j));setNotice('已记录外观确认，资产已入库。');}catch(e){setError((e as Error).message);}}
  async function refresh(){setRefreshing(true);try{const a=await api<{tools:Health['tools']}>('/api/tools/refresh',{method:'POST'});const b=await api<{providers:Provider[]}>('/api/providers/refresh',{method:'POST'});setHealth(old=>old?{...old,tools:a.tools,providers:b.providers}:old);}catch(e){setError((e as Error).message);}finally{setRefreshing(false);}}
  function fixSpec(){if(isProp(draft)||isVegetation(draft))return;if(draft.kind==='stairs')update({width:Math.min(8,Math.ceil(Math.ceil(draft.height/.18)*.24/.5)*.5)});else update({opening:Math.min(draft.width-.5,Math.max(draft.kind==='door'?.9:.7,draft.opening))});}
  const maskUrl=prop&&job&&isProp(job.spec)&&job.spec.input_id===draft.input_id&&job.spec.background===draft.background?job.artifacts.foreground:undefined;
  return <div className="app-shell">
    <header className="app-header"><div className="brand"><span className="brand-icon"><Boxes size={24}/></span><strong>AssetMaker</strong><span className="version-tag">MVP 0.4</span></div><div className="header-context"><span className={'status-dot '+(online?'green':'red')}/>本地工作台<ChevronRight size={13}/><span>{veg?'程序化植被':prop?'图片与通用物件':'模块化建筑'}</span></div><button className="settings-button" onClick={()=>setShowSettings(!showSettings)} aria-expanded={showSettings}><Settings2 size={16}/><span>运行环境</span></button></header>
    <div className="commandbar"><nav aria-label="工作区域"><button className={view==='preview'?'nav-active':''} onClick={()=>setView('preview')}><Box size={15}/>资产工作台</button><button className={view==='pipeline'?'nav-active':''} onClick={()=>setView('pipeline')}><Workflow size={15}/>构建流程</button><button className={view==='jobs'?'nav-active':''} onClick={()=>setView('jobs')}><ListChecks size={15}/>任务记录<span className="count">{jobs.length}</span></button></nav><button className="primary build-button" onClick={submit} disabled={!ready||!!errors.length||submitting||uploading}>{submitting?<LoaderCircle size={15} className="spin"/>:<Play size={15}/>} {styleSource?'转换并导入 Godot':draft.style?'构建、转换并导入':'构建并导入 Godot'}</button></div>
    {showSettings&&<section className="environment"><div className="section-heading"><h3>本机工具与模型</h3><button onClick={refresh} disabled={refreshing}><RefreshCw size={13} className={refreshing?'spin':''}/>{refreshing?'检测中':'重新检测'}</button></div>{['blender','godot'].map(n=><div className="environment-row" key={n}><span className={'status-dot '+(health?.tools[n]?.available?'green':'red')}/><strong>{n==='blender'?'Blender':'Godot'}</strong><span>{health?.tools[n]?.version||'未找到'}</span><code>{health?.tools[n]?.path}</code></div>)}<div className="environment-row"><span className={'status-dot '+(provider?.ready?'green':'red')}/><strong>TripoSR</strong><span>{provider?.ready?'本地 CUDA 已就绪':'未就绪'}</span><code>{provider?.device} · PyTorch {provider?.torch} · CUDA {provider?.cuda}</code></div><p>图片和推理在本机处理。模型环境独立；首次安装或修复可运行 setup-local-model.cmd。</p></section>}
    {(error||notice)&&<div className={'notification '+(error?'error':'')} role={error?'alert':'status'}>{error?<CircleAlert size={16}/>:<Check size={16}/>}<span>{error||notice}</span><button onClick={()=>{setError('');setNotice('');}} aria-label="关闭通知"><X size={15}/></button></div>}
    <div className="app-body"><aside className="library-sidebar">
      <div className="section-heading"><h2>资产类型</h2><span>本地生成</span></div><button className={'template prop-template '+(prop?'selected':'')} onClick={chooseProp}><ImagePlus size={19}/><span>通用物件<small>Image / GLB workflow</small></span></button>
      <div className="plant-template-list">{vegetationTemplates.map(t=><button key={t.kind} className={'template '+(draft.kind===t.kind?'selected':'')} onClick={()=>chooseVegetation(t.kind)}>{t.kind==='tree'?<TreeDeciduous size={18}/>:t.kind==='flowers'?<Flower2 size={18}/>:<Sprout size={18}/>}<span>{t.name}<small>{t.kind.toUpperCase()}</small></span></button>)}</div>
      <details className="module-templates" open={!veg}><summary>建筑模块</summary><div className="template-list">{templates.map(t=>{const Icon=icons[t.kind];return <button key={t.kind} className={'template '+(draft.kind===t.kind?'selected':'')} onClick={()=>chooseTemplate(t.kind)}><Icon size={18}/><span>{t.name}<small>{t.code}</small></span></button>;})}</div></details>
      <div className="sidebar-divider"/><div className="section-heading"><h2>最近构建</h2><span>{jobs.filter(j=>j.status==='succeeded').length} 技术通过</span></div><div className="recent-list">{jobs.slice(0,7).map(j=><button key={j.id} className={'recent-job '+(j.id===selectedId?'selected-job':'')} onClick={()=>chooseJob(j)}><span className={'status-dot '+(j.status==='succeeded'?'green':j.status==='failed'?'red':j.status==='running'?'amber':'')}/><span><strong>{j.spec.asset_id}</strong><small>{j.spec.style?styleNames[j.spec.style.preset]:localTime(j.created)} · {j.review_status==='approved'?'已入库':statusNames[j.status]}</small></span></button>)}</div><div className="sidebar-foot"><Link2 size={14}/><span>米制 · Y 轴向上<br/>输入与产物保存在本机</span></div>
    </aside><main className="workspace">
      {view==='preview'&&<>
        <div className="workspace-heading"><div><div className="eyebrow">{veg?'VEGETATION / '+draft.kind.toUpperCase():prop?'GENERAL ASSET / '+draft.source.toUpperCase():'MODULAR KIT / '+draft.kind.toUpperCase()}</div><h1>{name}<span>{draft.asset_id}</span></h1></div>{job&&!dirty?<Badge status={job.status} label={job.review_status==='approved'?'已入库':undefined}/>:<span className="draft-tag">参数草稿</span>}</div>
        {veg&&<section className="input-workspace vegetation-reference">
          <div className="input-toolbar"><strong>参考图（可选）</strong><span className="local-model-state">本地配色与轮廓估算</span></div>
          <div className="input-dropzone" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(e.dataTransfer.files[0])upload(e.dataTransfer.files[0]);}}>
            {input&&input.id===inputId?<><div className="reference-image"><img src={input.url} alt="植被参考图片"/><span>参考图片</span></div>{reference&&<div className="reference-image"><img src={reference.preview_url} alt="植被主体分析"/><span>主体分析</span></div>}<div className="input-info"><strong>{input.name}</strong><label className="button upload-label"><Upload size={13}/>更换参考<input type="file" aria-label="上传植被参考图" accept=".png,.jpg,.jpeg,.webp" onChange={e=>{if(e.target.files?.[0])upload(e.target.files[0]);e.target.value='';}}/></label><button onClick={()=>update({input_id:null})}>移除参考</button></div></>:<div className="upload-empty"><ImagePlus size={23}/><span>上传参考图，辅助设置配色和冠幅</span><label className="button upload-label">选择参考图<input type="file" aria-label="上传植被参考图" accept=".png,.jpg,.jpeg,.webp" disabled={uploading} onChange={e=>{if(e.target.files?.[0])upload(e.target.files[0]);e.target.value='';}}/></label><button onClick={vegetationExample} disabled={uploading}>使用示意参考图</button></div>}
          </div>
          {analyzing&&<p className="input-help"><LoaderCircle size={13} className="spin"/>正在本地分析参考图…</p>}
          {reference&&<div className="reference-suggestions"><div><span className="palette-swatch" style={{background:reference.suggestions.leaf_color}}/><span>建议叶色 {reference.suggestions.leaf_color}</span><span>冠幅比例 {reference.suggestions.crown_ratio}</span></div><button onClick={()=>{update(reference.suggestions as Record<string,unknown>);setNotice('已应用参考图建议，仍可继续手动调节。');}}>应用配色与轮廓建议</button><small>{reference.note}</small></div>}
        </section>}
        {prop&&<section className="input-workspace">
          <div className="input-toolbar"><div className="segmented"><button className={draft.source==='image'?'active':''} onClick={()=>update({source:'image',input_id:'',asset_id:'image_prop'})}><ImagePlus size={13}/>图片生成 3D</button><button className={draft.source==='mesh'?'active':''} onClick={()=>update({source:'mesh',input_id:'',asset_id:'imported_prop'})}><Box size={13}/>导入 GLB</button></div><span className={'local-model-state '+(provider?.ready?'good-text':'')}>{draft.source==='image'?'TripoSR · 本地':'静态模型后处理'}</span></div>
          <div className={'input-dropzone '+(uploading?'uploading':'')} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const file=e.dataTransfer.files[0];if(file)upload(file);}}>
            {input&&input.id===inputId?<><div className="reference-image">{input.kind==='image'?<img src={input.url} alt="上传的参考图片"/>:<Box size={32}/>}<span>{input.kind==='image'?'参考图片':'输入模型'}</span></div>{maskUrl&&<div className="reference-image"><img src={maskUrl} alt="本地去背结果"/><span>本地去背结果</span></div>}<div className="input-info"><strong>{input.name}</strong><small>{input.kind==='image'?input.width+' × '+input.height+' px':'内嵌资源 GLB'}</small><label className="button upload-label"><Upload size={13}/>{uploading?'上传中':'更换文件'}<input type="file" aria-label="上传输入文件" accept=".png,.jpg,.jpeg,.webp,.glb" onChange={e=>{if(e.target.files?.[0])upload(e.target.files[0]);e.target.value='';}} disabled={uploading}/></label></div></>:<div className="upload-empty"><Upload size={24}/><strong>{draft.source==='image'?'拖入参考图片':'拖入静态 GLB 模型'}</strong><small>{draft.source==='image'?'PNG / JPEG / WebP，建议主体清晰':'内嵌贴图，支持保留 PBR 材质'}</small><label className="button upload-label">{uploading?'上传中…':'选择文件'}<input type="file" aria-label="上传输入文件" accept={draft.source==='image'?'.png,.jpg,.jpeg,.webp':'.glb'} onChange={e=>{if(e.target.files?.[0])upload(e.target.files[0]);e.target.value='';}} disabled={uploading}/></label>{draft.source==='image'&&<button onClick={example} disabled={uploading}>使用椅子示例图片</button>}</div>}
          </div>
          {input&&draft.source==='image'&&<p className="input-help">实际尺寸由右侧参数确定。原始输入、去背结果与生成模型均保留在本机。</p>}
        </section>}
        <StyleControls style={draft.style} canReuse={!!existing} onChange={selectStyle}/>
        {existing&&prop&&manifest?.lods&&<div className="lod-toolbar"><span>输入 / 后处理产物</span>{existing.artifacts.raw_glb&&<button className={lod===-1?'active':''} onClick={()=>setLod(-1)}>输入 GLB<small>{manifest.processing?.source_triangles} tris</small></button>}{manifest.lods.map(level=><button key={level.level} className={lod===level.level?'active':''} onClick={()=>setLod(level.level)}>LOD{level.level}<small>{level.triangles} tris</small></button>)}</div>}
        {veg&&<div className="variant-toolbar"><div className="section-heading"><h3>随机变体</h3><button onClick={()=>update({seed:crypto.getRandomValues(new Uint32Array(1))[0]%2147483648})}><RefreshCw size={13}/>新随机种子</button></div><div className="variant-choices">{Array.from({length:draft.variant_count},(_,index)=><button key={index} className={variantIndex===index?'active':''} onClick={()=>{setVariantIndex(index);setLod(0);}}>变体 {index+1}<small>Seed {(draft.seed+index*104729)%2147483648}</small></button>)}</div></div>}
        {existing&&veg&&manifest?.variants&&<div className="lod-toolbar"><span>已生成的真实层级</span>{manifest.variants[variantIndex]?.lods.map(level=><button key={level.level} className={lod===level.level?'active':''} onClick={()=>setLod(level.level)}>LOD{level.level}<small>{level.triangles} tris</small></button>)}</div>}
        <Viewport spec={existing?.spec??draft} modelUrl={modelUrl} manifest={(draftMatches||existing)&&lod>=0?manifest:undefined} displayLabel={displayLabel} variantIndex={variantIndex}
          viewKey={existing?existing.id+':'+resultKey:undefined} toon={!before&&resultStyle?.preset==='anime'}
          comparison={actual&&originalUrl?{before,onChange:setCompareBefore}:undefined}/>
        <div className="build-summary"><div><span className="eyebrow">CURRENT BUILD</span><strong>{job?.spec.asset_id||'等待第一次构建'}</strong><small>{job?job.id.slice(0,8)+' · '+localTime(job.created):'选择输入与参数后，开始真实构建。'}</small></div>{job&&<div className="build-summary-actions">{active?<button onClick={cancel} disabled={job.cancel_requested}><Square size={13}/>{job.cancel_requested?'正在取消':'取消任务'}</button>:job.status!=='succeeded'?<button onClick={retry}><RotateCcw size={14}/>重新构建</button>:null}<button onClick={()=>setView('pipeline')}><Workflow size={14}/>流程与日志<ChevronRight size={13}/></button></div>}</div>
        {dirty&&job&&<div className="draft-note"><CircleAlert size={14}/>{styleSource?'风格参数已更改。转换后会创建独立成品，当前任务保留。':'参数与当前任务不同。报告属于 '+job.spec.asset_id+'，重新构建后更新。'}</div>}
        {job?.error&&<div className="job-error" role="alert"><CircleAlert size={16}/><div><strong>构建未通过</strong><p>{job.error}</p></div></div>}
        <ReportView report={job?.qa||null} title="GLB 几何验收"/><ReportView report={job?.godot_qa||null} title="Godot 资源与物理验收"/>
        {job?.wind_qa&&<><ReportView report={job.wind_qa} title="Godot 实际风动渲染验收"/><div className="wind-frame-comparison"><figure><img src={job.artifacts.wind_frame0} alt="Godot 风动验收时间零"/><figcaption>Godot / t = 0 s</figcaption></figure><figure><img src={job.artifacts.wind_frame1} alt="Godot 风动验收时间一点七秒"/><figcaption>Godot / t = 1.7 s</figcaption></figure></div></>}
        {job?.status==='succeeded'&&<section className="delivery"><div className="section-heading"><h3>{job.review_status==='approved'?'已入库资产':'技术验收通过的交付物'}</h3><span>{job.spec.style?styleNames[job.spec.style.preset]+' · ':''}{job.id.slice(0,8)}</span></div>{job.review_status==='pending'&&<div className="review-row"><span>请旋转检查外观、背面和材质，再确认入库。</span><button className="primary" onClick={approve}><CheckCheck size={14}/>确认外观并入库</button></div>}<div className="delivery-actions"><button onClick={()=>openGodot('editor')}><ArrowUpRight size={15}/>在 Godot 打开</button><button onClick={()=>openGodot('preview')}><Play size={14}/>运行预览</button><a className="button" href={job.artifacts.godot_zip}><ArrowDownToLine size={14}/>Godot 项目包</a><a className="button" href={job.artifacts.glb} download={job.spec.asset_id+'.glb'}><Box size={14}/>{job.spec.style?'风格化 GLB':'GLB'}</a><a className="button" href={job.artifacts.blend}><ArrowDownToLine size={14}/>{job.spec.style?'原始 .blend':'.blend'}</a><a className="button" href={job.artifacts.qa} target="_blank" rel="noreferrer"><FileJson size={14}/>验收报告</a>{job.artifacts.style_report&&<a className="button" href={job.artifacts.style_report} target="_blank" rel="noreferrer"><FileJson size={14}/>风格报告</a>}</div></section>}
      </>}
      {view==='pipeline'&&<><div className="workspace-heading"><div><div className="eyebrow">BUILD PIPELINE</div><h1>构建流程<span>{job?.spec.asset_id||'当前资产流程'}</span></h1></div>{job&&<Badge status={job.status}/>}</div><div className="pipeline-stage-list">{stages.map((s,i)=><React.Fragment key={s.id}>{i>0&&<div className="flow-arrow"><ArrowDown size={14}/></div>}<button className={'pipeline-stage '+(inspected.id===s.id?'selected-stage':'')} onClick={()=>setNodeId(s.id)}><span className={'stage-number '+s.status}>{s.status==='succeeded'?<Check size={17}/>:s.status==='running'?<LoaderCircle size={17} className="spin"/>:String(i+1).padStart(2,'0')}</span><span className="stage-name"><strong>{s.label}</strong><small>{describe(s.id)?.[0]}{s.cached?' · 缓存复用':''}</small></span><span className="stage-duration">{duration(s)}</span><Badge status={s.status}/></button></React.Fragment>)}</div>{job&&<div className="pipeline-controls">{active?<button onClick={cancel} disabled={job.cancel_requested}><Square size={13}/>取消任务</button>:<button onClick={retry}><RotateCcw size={14}/>重新构建此规格</button>}<span>后处理重跑会复用可用的原始推理结果。</span></div>}<section className="log-panel"><div className="section-heading"><h3><Terminal size={15}/>工具日志</h3><span>{job?.id.slice(0,8)||'尚未构建'}</span></div><pre>{log||'等待工具输出…'}</pre></section></>}
      {view==='jobs'&&<><div className="workspace-heading"><div><div className="eyebrow">LOCAL HISTORY</div><h1>任务记录<span>本机 SQLite</span></h1></div><button onClick={()=>reloadJobs().catch(e=>setError(e.message))}><RefreshCw size={14}/>刷新</button></div><div className="jobs-table-wrap"><table className="jobs-table"><thead><tr><th>资产 / 来源</th><th>创建时间</th><th>状态</th><th>操作</th></tr></thead><tbody>{jobs.map(j=><tr key={j.id} className={j.id===selectedId?'current-row':''}><td><strong>{j.spec.asset_id}</strong><small>{j.id.slice(0,8)} · {j.spec.style?styleNames[j.spec.style.preset]:isVegetation(j.spec)?'本地植被':isProp(j.spec)?j.spec.source==='image'?'本地图片生成':'GLB 导入':'建筑模块'}</small></td><td>{localTime(j.created)}</td><td><Badge status={j.status} label={j.review_status==='approved'?'已入库':undefined}/></td><td><button onClick={()=>{chooseJob(j);setView('preview');}}>查看<ChevronRight size={13}/></button></td></tr>)}</tbody></table></div></>}
    </main><aside className="inspector">
      {view==='pipeline'?<><div className="section-heading"><h2>步骤详情</h2><span>{inspected.id}</span></div><h3 className="inspector-node-title">{inspected.label}</h3><dl className="properties"><div><dt>处理器</dt><dd>{describe(inspected.id)?.[0]}</dd></div><div><dt>输入 / 输出</dt><dd>{describe(inspected.id)?.[1]}</dd></div><div><dt>状态</dt><dd>{statusNames[inspected.status]}</dd></div></dl><p className="node-description">{describe(inspected.id)?.[2]}</p>{inspected.error&&<p className="bad-text">{inspected.error}</p>}<div className="inspector-separator"/><h3>失败处理</h3><p className="node-description">停止后续步骤，保留原始模型、过程产物和日志。修正后可重新构建。</p></>:<>
        <div className="section-heading"><h2>{veg?'植被参数':prop?'物件参数':'模块参数'}</h2><span>{veg?'同源参数预览':prop?'后处理配置':'实时预览'}</span></div><label className="field">资产标识<input value={draft.asset_id} onChange={e=>update({asset_id:e.target.value})} spellCheck={false}/></label>
        {prop?<PropFields spec={draft} update={update} provider={provider}/>:veg?<VegetationFields spec={draft} update={update}/>:<ModuleFields spec={draft} update={update}/>}
        <label className="field">三角形预算<input type="number" min={veg?1000:prop?100:12} max={veg?80000:prop?200000:100000} step="100" value={draft.triangle_budget} onChange={e=>update({triangle_budget:Math.max(veg?1000:prop?100:12,Math.min(veg?80000:prop?200000:100000,+e.target.value||100))})}/></label>
        {!!errors.filter(e=>!e.startsWith('请上传')).length&&<div className="spec-errors" role="alert">{errors.filter(e=>!e.startsWith('请上传')).map(e=><p key={e}>{e}</p>)}{!prop&&!veg&&errors.some(e=>e.includes('开口')||e.includes('净宽')||e.includes('踏面'))&&<button onClick={fixSpec}><RotateCcw size={13}/>修正规格</button>}</div>}
        <label className="checkbox-field"><input type="checkbox" checked={force} onChange={e=>setForce(e.target.checked)}/>强制新建处理任务</label><div className="inspector-separator"/><div className="section-heading"><h2>交付配置</h2><span>Godot</span></div><dl className="properties"><div><dt>几何</dt><dd>GLB + Blender 源文件</dd></div><div><dt>场景</dt><dd>.tscn + 材质 + 碰撞</dd></div><div><dt>层级</dt><dd>{prop||veg?draft.lod_count+' 个 LOD':'MeshLibrary'}</dd></div><div><dt>实际三角形</dt><dd>{job?.qa?.stats?.triangles??'待构建'}</dd></div></dl><div className="inspector-note"><CheckCheck size={16}/><span>技术验收与外观确认分别记录。植被在本机生成，并验证实际风动渲染。</span></div>
      </>}<div className="environment-mini">{['blender','godot'].map(n=><div key={n}><span className={'status-dot '+(health?.tools[n]?.available?'green':'red')}/><span>{health?.tools[n]?.version||n+' 检测中'}</span></div>)}<div><span className={'status-dot '+(provider?.ready?'green':'red')}/><span>TripoSR · {provider?.ready?'本地 CUDA 就绪':'未就绪'}</span></div></div>
    </aside></div><footer className="statusbar"><span><span className={'status-dot '+(online?'green':'red')}/>{online?'本地服务已连接':'本地服务未连接'}<span className="status-divider"/>单任务执行 · {jobs.filter(j=>['queued','running'].includes(j.status)).length} 个任务处理中</span><span>输入 → 生成 / 导入 → 后处理 → Godot → 交付</span></footer>
  </div>;
}
