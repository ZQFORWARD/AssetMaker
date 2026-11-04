import React, {useEffect,useMemo,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ArrowDown,ArrowDownToLine,ArrowUpRight,Box,Boxes,Check,CheckCheck,ChevronRight,CircleAlert,Clock3,DoorOpen,FileJson,Footprints,Layers,Link2,ListChecks,LoaderCircle,PanelTop,PanelsTopLeft,Play,Plus,RefreshCw,RotateCcw,Settings2,Square,Terminal,Workflow,X} from 'lucide-react';
import {Viewport} from './Viewport';
import {defaultSpec,makeId,specErrors,templates} from './types';
import type {Health,Job,Kind,Manifest,Report,Spec,Stage} from './types';
import './styles.css';

const icons={wall:PanelTop,window:PanelsTopLeft,door:DoorOpen,corner:Boxes,floor:Layers,stairs:Footprints};
const statusNames:Record<string,string>={queued:'排队中',running:'执行中',succeeded:'已通过',failed:'失败',cancelled:'已取消',pending:'等待'};
const stageDescriptions:Record<string,[string,string,string]>={
  spec:['规格与环境','模块参数 → 标准化规格','检查网格、开口、楼梯尺寸和本机工具。'],
  blender:['Blender 后台进程','规格 → GLB / .blend / 纹理','独立进程生成结构、UV、PBR 材质与连接点。'],
  validate:['GLB 数据验收','实际 GLB → 几何验收报告','检查真实顶点、尺寸、法线、UV 和开口射线。'],
  import:['Godot 无界面导入','GLB → Godot 导入资源','每个任务使用独立项目，避免影响现有游戏。'],
  verify:['Godot 场景与物理','导入资源 → .tscn / MeshLibrary','保存并重载场景，验证碰撞、尺寸与连接标记。'],
  package:['交付打包','已通过的资源 → 可下载项目包','包含 GLB、独立材质、场景和验收证据。'],
};
function sameSpec(a:Spec,b:Spec){return (Object.keys(defaultSpec) as (keyof Spec)[]).every(k=>a[k]===b[k]);}
function localTime(value:string){return new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false,timeZone:'Asia/Taipei'}).format(new Date(value));}
function duration(stage:Stage){if(!stage.started||!stage.finished)return '';return ((+new Date(stage.finished)-+new Date(stage.started))/1000).toFixed(1)+' s';}
async function api<T>(url:string,options:RequestInit={}):Promise<T>{
  const response=await fetch(url,{...options,headers:{...(options.body?{'Content-Type':'application/json'}:{}),...options.headers}});
  const result=await response.json();
  if(!response.ok){
    const detail=result.detail;
    throw new Error(Array.isArray(detail)?detail.map((e:{msg:string})=>e.msg.replace('Value error, ','')).join('；'):String(detail||'请求失败'));
  }
  return result;
}
function Badge({status}:{status:string}){return <span className={'badge '+status}><span className="status-dot"/>{statusNames[status]||status}</span>;}
function ReportView({report,title}:{report:Report|null;title:string}){
  return <section className="report-section"><div className="section-heading"><h3>{title}</h3>{report&&<span className={report.passed?'good-text':'bad-text'}>{report.checks.filter(c=>c.passed).length} / {report.checks.length} 通过</span>}</div>
    {report?<div className="checks-grid">{report.checks.map(c=><div className={'check-row '+(!c.passed?'check-failed':'')} key={c.id}>
      {c.passed?<Check size={15}/>:<CircleAlert size={15}/>}<div><span>{c.label}</span><small>{c.detail}</small></div>
    </div>)}</div>:<p className="quiet-empty">构建后显示实际产物的验收结果。</p>}</section>;
}
function App(){
  const [draft,setDraft]=useState<Spec>(()=>{try{const s=JSON.parse(localStorage.getItem('assetmaker.draft')||'null');return s&&templates.some(t=>t.kind===s.kind)?{...defaultSpec,...s}:defaultSpec;}catch{return defaultSpec;}});
  const [health,setHealth]=useState<Health|null>(null),[jobs,setJobs]=useState<Job[]>([]);
  const [selectedId,setSelectedId]=useState(()=>{try{const id=localStorage.getItem('assetmaker.selectedJob')||'';return /^[a-f0-9]{32}$/.test(id)?id:'';}catch{return '';}}),[view,setView]=useState<'preview'|'pipeline'|'jobs'>('preview');
  const [nodeId,setNodeId]=useState('blender'),[manifest,setManifest]=useState<Manifest>();
  const [log,setLog]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [submitting,setSubmitting]=useState(false),[force,setForce]=useState(false),[showSettings,setShowSettings]=useState(false);
  const job=jobs.find(j=>j.id===selectedId)||null;
  const errors=useMemo(()=>specErrors(draft),[draft]);
  const dirty=job?!sameSpec(draft,job.spec):true;
  const actual=job?.status==='succeeded'&&!dirty;
  const active=job?.status==='queued'||job?.status==='running';
  const ready=health&&['blender','godot'].every(n=>health.tools[n]?.available);
  const name=templates.find(t=>t.kind===draft.kind)!.name;
  const modelUrl=actual?job.artifacts.glb:undefined;
  const selectedStage=job?.stages.find(s=>s.id===nodeId);
  const stages=job?.stages||Object.entries(stageDescriptions).map(([id])=>({id,label:({spec:'规格检查',blender:'Blender 生成',validate:'GLB 自动验收',import:'Godot 导入',verify:'Godot 物理与资源验收',package:'交付打包'} as Record<string,string>)[id],status:'pending'}));

  const reloadJobs=async()=>{
    const response=await api<{jobs:Job[]}>('/api/jobs');
    setJobs(previous=>JSON.stringify(previous)===JSON.stringify(response.jobs)?previous:response.jobs);
  };
  useEffect(()=>{
    let cancelled=false;
    api<Health>('/api/health').then(h=>{if(!cancelled)setHealth(h);}).catch(e=>{if(!cancelled)setError(e.message);});
    reloadJobs().catch(e=>setError(e.message));
    const timer=window.setInterval(()=>{reloadJobs().catch(()=>{});},1000);
    return ()=>{cancelled=true;window.clearInterval(timer);};
  },[]);
  useEffect(()=>{localStorage.setItem('assetmaker.draft',JSON.stringify(draft));},[draft]);
  useEffect(()=>{localStorage.setItem('assetmaker.selectedJob',selectedId);},[selectedId]);
  useEffect(()=>{if(notice){const t=window.setTimeout(()=>setNotice(''),6500);return ()=>window.clearTimeout(t);}},[notice]);
  useEffect(()=>{
    let alive=true;setManifest(undefined);
    if(modelUrl&&job?.artifacts.manifest)api<Manifest>(job.artifacts.manifest).then(m=>{if(alive)setManifest(m);}).catch(e=>{if(alive)setError(e.message);});
    return ()=>{alive=false;};
  },[modelUrl,job?.artifacts.manifest]);
  useEffect(()=>{
    if(!selectedId){setLog('');return;}
    let alive=true;
    const read=()=>api<{text:string}>('/api/jobs/'+selectedId+'/log').then(r=>{if(alive)setLog(r.text);}).catch(()=>{});
    read();const t=window.setInterval(read,active?1000:6000);
    return ()=>{alive=false;window.clearInterval(t);};
  },[selectedId,active]);
  function update(patch:Partial<Spec>){
    setError('');setDraft(old=>{const next={...old,...patch};if(patch.kind||patch.width!==undefined||patch.material)next.asset_id=makeId(next);return next;});
  }
  function chooseTemplate(kind:Kind){
    const next={...draft,kind,width:kind==='stairs'?4.5:4,height:3,opening:kind==='door'?1.2:1.6};
    next.asset_id=makeId(next);setDraft(next);setView('preview');setError('');
  }
  function chooseJob(value:Job){setSelectedId(value.id);setDraft(value.spec);setError('');}
  async function submit(){
    if(errors.length||submitting)return;
    setSubmitting(true);setError('');
    try{
      const {job:created,reused}=await api<{job:Job;reused:boolean}>('/api/jobs',{method:'POST',body:JSON.stringify({spec:draft,force})});
      setSelectedId(created.id);setJobs(old=>[created,...old.filter(j=>j.id!==created.id)]);
      setNotice(reused?'已选中相同规格的现有任务或产物。':'任务已提交，正在真实执行 Blender → Godot 流程。');
    }catch(e){setError((e as Error).message);}finally{setSubmitting(false);}
  }
  async function retry(){
    if(!job)return;
    try{const r=await api<{job:Job}>('/api/jobs/'+job.id+'/retry',{method:'POST'});chooseJob(r.job);setJobs(old=>[r.job,...old]);setNotice('已创建新的重试任务。');}catch(e){setError((e as Error).message);}
  }
  async function cancel(){
    if(!job)return;
    try{await api('/api/jobs/'+job.id+'/cancel',{method:'POST'});setNotice('已请求取消，正在停止该任务的工具进程。');await reloadJobs();}catch(e){setError((e as Error).message);}
  }
  async function openGodot(mode:string){
    if(!job)return;
    try{await api('/api/jobs/'+job.id+'/open-godot?mode='+mode,{method:'POST'});setNotice(mode==='editor'?'已启动此任务的独立 Godot 验收项目。':'已启动 Godot 模型预览窗口。');}catch(e){setError((e as Error).message);}
  }
  function fixSpec(){
    if(draft.kind==='stairs')update({width:Math.min(8,Math.ceil(Math.ceil(draft.height/.18)*.24/.5)*.5)});
    else update({opening:Math.min(draft.width-.5,Math.max(draft.kind==='door'?.9:.7,draft.opening))});
  }
  return <div className="app-shell">
    <header className="app-header"><div className="brand"><span className="brand-icon"><Boxes size={24}/></span><strong>AssetMaker</strong><span className="version-tag">MVP 0.1</span></div>
      <div className="header-context"><span className="status-dot green"/>本地工作台<ChevronRight size={13}/><span>模块化建筑</span></div>
      <button className="settings-button" onClick={()=>setShowSettings(!showSettings)} aria-expanded={showSettings}><Settings2 size={16}/><span>运行环境</span></button>
    </header>
    <div className="commandbar"><nav aria-label="工作区域">
      <button className={view==='preview'?'nav-active':''} onClick={()=>setView('preview')}><Box size={15}/>资产工作台</button>
      <button className={view==='pipeline'?'nav-active':''} onClick={()=>setView('pipeline')}><Workflow size={15}/>构建流程</button>
      <button className={view==='jobs'?'nav-active':''} onClick={()=>setView('jobs')}><ListChecks size={15}/>任务记录<span className="count">{jobs.length}</span></button>
    </nav><button className="primary build-button" onClick={submit} disabled={!ready||!!errors.length||submitting}>
      {submitting?<LoaderCircle size={15} className="spin"/>:<Play size={15}/>}构建并导入 Godot
    </button></div>
    {showSettings&&<section className="environment"><div className="section-heading"><h3>本机工具</h3><button onClick={async()=>{try{const r=await api<{tools:Health['tools']}>('/api/tools/refresh',{method:'POST'});setHealth(old=>old?{...old,tools:r.tools}:old);}catch(e){setError((e as Error).message);}}}><RefreshCw size={13}/>重新检测</button></div>
      {['blender','godot'].map(n=><div className="environment-row" key={n}><span className={'status-dot '+(health?.tools[n]?.available?'green':'red')}/><strong>{n==='blender'?'Blender':'Godot'}</strong><span>{health?.tools[n]?.version||'未找到'}</span><code>{health?.tools[n]?.path||'设置 ASSETMAKER_'+n.toUpperCase()}</code></div>)}
      <p>单任务执行 · 每次构建使用独立 Godot 项目 · 工具路径可在 assetmaker.local.json 配置</p>
    </section>}
    {(error||notice)&&<div className={'notification '+(error?'error':'')} role={error?'alert':'status'}>{error?<CircleAlert size={16}/>:<Check size={16}/>}<span>{error||notice}</span><button onClick={()=>{setError('');setNotice('');}} aria-label="关闭通知"><X size={15}/></button></div>}
    <div className="app-body">
      <aside className="library-sidebar"><div className="section-heading"><h2>模块模板</h2><span>06</span></div>
        <div className="template-list">{templates.map(t=>{const Icon=icons[t.kind];return <button className={'template '+(draft.kind===t.kind?'selected':'')} onClick={()=>chooseTemplate(t.kind)} key={t.kind}><Icon size={18}/><span>{t.name}<small>{t.code}</small></span>{draft.kind===t.kind&&<span className="selection-dot"/>}</button>;})}</div>
        <div className="sidebar-divider"/>
        <div className="section-heading"><h2>最近构建</h2><span>{jobs.filter(j=>j.status==='succeeded').length} 已通过</span></div>
        <div className="recent-list">{jobs.slice(0,7).map(j=><button key={j.id} className={'recent-job '+(j.id===selectedId?'selected-job':'')} onClick={()=>chooseJob(j)}>
          <span className={'status-dot '+(j.status==='succeeded'?'green':j.status==='failed'?'red':j.status==='running'?'amber':'')}/><span><strong>{j.spec.asset_id}</strong><small>{localTime(j.created)} · {statusNames[j.status]}</small></span>
        </button>)}</div>
        {!jobs.length&&<div className="sidebar-empty">构建记录将保存在本机。</div>}
        <div className="sidebar-foot"><Link2 size={14}/><span>0.5 m 网格<br/>米制 · Y 轴向上</span></div>
      </aside>
      <main className="workspace">
        {view==='preview'&&<>
          <div className="workspace-heading"><div><div className="eyebrow">MODULAR KIT / {draft.kind.toUpperCase()}</div><h1>{name}<span>{draft.asset_id}</span></h1></div>{job&&!dirty?<Badge status={job.status}/>:<span className="draft-tag">参数草稿</span>}</div>
          <Viewport spec={draft} modelUrl={modelUrl} manifest={actual?manifest:undefined}/>
          <div className="build-summary">
            <div><span className="eyebrow">CURRENT BUILD</span><strong>{job?job.spec.asset_id:'等待第一次构建'}</strong><small>{job?job.id.slice(0,8)+' · '+localTime(job.created):'选择模板并调整参数，开始生产模块。'}</small></div>
            {job&&<div className="build-summary-actions">
              {active?<button onClick={cancel} disabled={job.cancel_requested}><Square size={13}/>{job.cancel_requested?'正在取消':'取消任务'}</button>:job.status!=='succeeded'?<button onClick={retry}><RotateCcw size={14}/>重新构建</button>:null}
              <button onClick={()=>setView('pipeline')}><Workflow size={14}/>流程与日志<ChevronRight size={13}/></button>
            </div>}
          </div>
          {dirty&&job&&<div className="draft-note"><CircleAlert size={14}/>参数与当前构建不同。下方报告属于 {job.spec.asset_id}，重新构建后更新。</div>}
          {job?.error&&<div className="job-error" role="alert"><CircleAlert size={16}/><div><strong>构建未通过</strong><p>{job.error}</p></div></div>}
          <ReportView report={job?.qa||null} title="GLB 几何验收"/>
          <ReportView report={job?.godot_qa||null} title="Godot 场景与物理验收"/>
          {job?.status==='succeeded'&&<section className="delivery"><div className="section-heading"><h3>已通过的交付物</h3><span>任务 {job.id.slice(0,8)}</span></div><div className="delivery-actions">
            <button className="primary" onClick={()=>openGodot('editor')}><ArrowUpRight size={15}/>在 Godot 打开</button>
            <button onClick={()=>openGodot('preview')}><Play size={14}/>运行预览</button>
            <a className="button" href={job.artifacts.godot_zip}><ArrowDownToLine size={14}/>Godot 项目包</a>
            <a className="button" href={job.artifacts.glb} download={job.spec.asset_id+'.glb'}><Box size={14}/>GLB</a>
            <a className="button" href={job.artifacts.blend}><ArrowDownToLine size={14}/>.blend</a>
            <a className="button" href={job.artifacts.qa} target="_blank" rel="noreferrer"><FileJson size={14}/>报告</a>
          </div></section>}
        </>}
        {view==='pipeline'&&<>
          <div className="workspace-heading"><div><div className="eyebrow">BUILD PIPELINE</div><h1>构建流程<span>{job?job.spec.asset_id:'标准模块生产流程'}</span></h1></div>{job&&<Badge status={job.status}/>}</div>
          <div className="pipeline-stage-list">{stages.map((stage,i)=><React.Fragment key={stage.id}>{i>0&&<div className="flow-arrow"><ArrowDown size={14}/></div>}
            <button className={'pipeline-stage '+(nodeId===stage.id?'selected-stage':'')} onClick={()=>setNodeId(stage.id)}>
              <span className={'stage-number '+stage.status}>{stage.status==='succeeded'?<Check size={17}/>:stage.status==='running'?<LoaderCircle size={17} className="spin"/>:String(i+1).padStart(2,'0')}</span>
              <span className="stage-name"><strong>{stage.label}</strong><small>{stageDescriptions[stage.id][0]}</small></span><span className="stage-duration">{duration(stage)}</span><Badge status={stage.status}/>
            </button>
          </React.Fragment>)}</div>
          {job&&<div className="pipeline-controls">{active?<button onClick={cancel} disabled={job.cancel_requested}><Square size={13}/>取消任务</button>:<button onClick={retry}><RotateCcw size={14}/>重新构建此规格</button>}<span>当前模板按固定顺序执行，验收失败会阻止后续步骤。</span></div>}
          <section className="log-panel"><div className="section-heading"><h3><Terminal size={15}/>工具日志</h3><span>{job?.id.slice(0,8)||'尚未构建'}</span></div><pre>{log||'等待工具输出…'}</pre></section>
        </>}
        {view==='jobs'&&<>
          <div className="workspace-heading"><div><div className="eyebrow">LOCAL HISTORY</div><h1>任务记录<span>保存在本机 SQLite</span></h1></div><button onClick={()=>reloadJobs().catch(e=>setError(e.message))}><RefreshCw size={14}/>刷新</button></div>
          <div className="jobs-table-wrap"><table className="jobs-table"><thead><tr><th>资产 / 任务</th><th>创建时间</th><th>状态</th><th>操作</th></tr></thead><tbody>{jobs.map(j=><tr key={j.id} className={j.id===selectedId?'current-row':''}><td><strong>{j.spec.asset_id}</strong><small>{j.id.slice(0,8)} · {j.spec.width} m</small></td><td>{localTime(j.created)}</td><td><Badge status={j.status}/></td><td><button onClick={()=>{chooseJob(j);setView('preview');}}>查看<ChevronRight size={13}/></button></td></tr>)}</tbody></table></div>
          {!jobs.length&&<div className="empty-state"><Boxes size={36}/><h3>开始建立你的模块库</h3><p>从左侧选择模板，点击“构建并导入 Godot”。</p></div>}
        </>}
      </main>
      <aside className="inspector">
        {view==='pipeline'?<><div className="section-heading"><h2>步骤详情</h2><span>{nodeId}</span></div><h3 className="inspector-node-title">{stages.find(s=>s.id===nodeId)?.label}</h3><dl className="properties"><div><dt>处理器</dt><dd>{stageDescriptions[nodeId][0]}</dd></div><div><dt>输入 / 输出</dt><dd>{stageDescriptions[nodeId][1]}</dd></div><div><dt>状态</dt><dd>{statusNames[selectedStage?.status||'pending']}</dd></div></dl><p className="node-description">{stageDescriptions[nodeId][2]}</p>{selectedStage?.error&&<p className="bad-text">{selectedStage.error}</p>}<div className="inspector-separator"/><div className="section-heading"><h2>失败处理</h2></div><p className="node-description">保留产物和日志，停止后续步骤。可修改规格或工具环境，再重新构建。</p></>:<>
          <div className="section-heading"><h2>模块参数</h2><span>实时预览</span></div>
          <label className="field">资产标识<input value={draft.asset_id} onChange={e=>update({asset_id:e.target.value})} spellCheck={false}/></label>
          <label className="field"><span>{draft.kind==='stairs'?'水平跨度':'模块跨度'}<output>{draft.width.toFixed(1)} m</output></span><input type="range" aria-label="模块跨度" min="2" max="8" step=".5" value={draft.width} onChange={e=>update({width:+e.target.value})}/></label>
          {draft.kind!=='floor'&&<label className="field"><span>{draft.kind==='stairs'?'总高度':'层高'}<output>{draft.height.toFixed(2)} m</output></span><input type="range" aria-label="层高" min="2.5" max="4" step=".25" value={draft.height} onChange={e=>update({height:+e.target.value})}/></label>}
          {draft.kind!=='stairs'&&<label className="field"><span>{draft.kind==='floor'?'板厚':'墙厚'}<output>{draft.thickness.toFixed(2)} m</output></span><input type="range" aria-label="厚度" min=".12" max=".5" step=".02" value={draft.thickness} onChange={e=>update({thickness:+e.target.value})}/></label>}
          {['door','window'].includes(draft.kind)&&<label className="field"><span>开口净宽<output>{draft.opening.toFixed(1)} m</output></span><input type="range" aria-label="开口净宽" min=".7" max="3" step=".1" value={draft.opening} onChange={e=>update({opening:+e.target.value})}/></label>}
          <label className="field">共享材质<select value={draft.material} onChange={e=>update({material:e.target.value as Spec['material']})}><option value="concrete">清水混凝土</option><option value="brick">暖色砖墙</option><option value="wood">木板饰面</option></select></label>
          <label className="field">三角形预算<input type="number" min="12" max="100000" step="12" value={draft.triangle_budget} onChange={e=>update({triangle_budget:Math.max(12,Math.min(100000,Number(e.target.value)||12))})}/></label>
          {!!errors.length&&<div className="spec-errors" role="alert">{errors.map(e=><p key={e}>{e}</p>)}{errors.some(e=>e.includes('开口')||e.includes('净宽')||e.includes('踏面'))&&<button onClick={fixSpec}><RotateCcw size={13}/>修正规格</button>}</div>}
          <label className="checkbox-field"><input type="checkbox" checked={force} onChange={e=>setForce(e.target.checked)}/>强制重新构建</label>
          <div className="inspector-separator"/>
          <div className="section-heading"><h2>交付配置</h2><span>Godot</span></div>
          <dl className="properties"><div><dt>几何</dt><dd>GLB + Blender 源文件</dd></div><div><dt>场景</dt><dd>.tscn + 碰撞 + 连接点</dd></div><div><dt>静态库</dt><dd>MeshLibrary .tres</dd></div><div><dt>实际三角形</dt><dd>{job?.qa?.stats?.triangles??'待构建'}</dd></div></dl>
          <div className="inspector-note"><CheckCheck size={16}/><span>只有通过 GLB 和 Godot 两轮验收，才会生成交付包。</span></div>
        </>}
        <div className="environment-mini">{['blender','godot'].map(n=><div key={n}><span className={'status-dot '+(health?.tools[n]?.available?'green':'red')}/><span>{health?.tools[n]?.version||n+' 检测中'}</span></div>)}</div>
      </aside>
    </div>
    <footer className="statusbar"><span><span className={'status-dot '+(health?'green':'red')}/>{health?'本地服务已连接':'连接本地服务中'}<span className="status-divider"/>单任务执行 · {jobs.filter(j=>j.status==='queued'||j.status==='running').length} 个任务处理中</span><span>Blender → GLB 验收 → Godot → 交付</span></footer>
  </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
