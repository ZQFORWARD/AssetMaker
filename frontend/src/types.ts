export type ModuleKind = 'wall'|'window'|'door'|'corner'|'floor'|'stairs';
export type VegetationKind = 'tree'|'shrub'|'grass'|'flowers';
export type Kind = ModuleKind|'prop'|VegetationKind;
export type ModuleSpec = {category?:'module';asset_id:string;kind:ModuleKind;width:number;height:number;thickness:number;opening:number;material:'concrete'|'brick'|'wood';triangle_budget:number};
export type PropSpec = {category:'prop';kind:'prop';asset_id:string;source:'image'|'mesh';input_id:string;provider:'triposr';target_height:number;rotation_y:number;triangle_budget:number;texture_size:512|1024|2048;lod_count:1|2|3;collision:'convex'|'box'|'none';resolution:128|192|256;background:'auto'|'alpha'|'keep'};
export type VegetationSpec={category:'vegetation';kind:VegetationKind;asset_id:string;input_id:string|null;height:number;crown_ratio:number;shape:'round'|'conical'|'columnar';branch_density:number;foliage_density:number;leaf_size:number;leaf_color:string;bark_color:string;flower_color:string;seed:number;variant_count:number;lod_count:1|2|3;triangle_budget:number;wind_strength:number;wind_speed:number;collision:'trunk'|'none'};
export type StylePreset = 'clean'|'realistic'|'anime';
export type StyleSettings = {preset:StylePreset;strength:number};
export type Spec = (ModuleSpec|PropSpec|VegetationSpec)&{style?:StyleSettings|null};
export function isProp(s:Spec):s is PropSpec{return s.kind==='prop';}
export function isVegetation(s:Spec):s is VegetationSpec{return s.category==='vegetation';}
export type InputInfo = {id:string;kind:'image'|'mesh';name:string;url:string;sha256:string;width?:number;height?:number};
export type Provider = {id:string;name:string;ready:boolean;installed:boolean;device?:string;torch?:string;cuda?:string;error?:string;missing:string[]};
export type Check = {id:string;label:string;passed:boolean;detail:string};
export type Report = {passed:boolean;checks:Check[];stats?:{vertices:number;triangles:number;materials:number;bounds:{min:number[];max:number[];size:number[]}}};
export type Stage = {id:string;label:string;status:string;started?:string;finished?:string;error?:string;cached?:boolean};
export type Job = {id:string;status:string;created:string;updated:string;spec:Spec;stages:Stage[];error:string|null;artifacts:Record<string,string>;qa:Report|null;godot_qa:Report|null;wind_qa?:Report|null;cancel_requested:boolean;review_status?:string;style_source_id?:string};
export type Health = {status:string;version:string;tools:Record<string,{available:boolean;version:string;path:string;error?:string}>;workers:number;data_directory:string;providers:Provider[]};
export type Socket = {name:string;position:number[];normal:number[];family:string};
export type Manifest = {sockets:Socket[];colliders:{name:string;type?:'box'|'convex'|'capsule';center:number[];size?:number[];vertices?:number[][];radius?:number;height?:number}[];lods?:{level:number;file:string;triangles:number}[];variants?:{index:number;seed:number;base_path:string;signature:string;lods:{level:number;file:string;triangles:number}[]}[];wind?:{height:number;strength:number;speed:number;phase:number;max_displacement:number};processing?:{source_triangles:number;output_triangles:number;vertex_color_bakes:number};provenance?:Record<string,unknown>};
export const templates: {kind:ModuleKind;name:string;code:string}[] = [
  {kind:'wall',name:'直墙',code:'Solid wall'}, {kind:'window',name:'窗洞墙',code:'Window wall'},
  {kind:'door',name:'门洞墙',code:'Door opening'}, {kind:'corner',name:'转角墙',code:'Corner wall'},
  {kind:'floor',name:'楼板',code:'Floor tile'}, {kind:'stairs',name:'楼梯',code:'Stair flight'},
];
export const defaultSpec:ModuleSpec={category:'module',asset_id:'floor_4m_brick',kind:'floor',width:4,height:3,thickness:.24,opening:1.6,material:'brick',triangle_budget:6000};
export const defaultPropSpec:PropSpec={category:'prop',kind:'prop',asset_id:'image_prop',source:'image',input_id:'',provider:'triposr',target_height:1,rotation_y:0,triangle_budget:8000,texture_size:1024,lod_count:3,collision:'convex',resolution:192,background:'auto'};
export const defaultVegetationSpec:VegetationSpec={category:'vegetation',kind:'tree',asset_id:'broadleaf_tree',input_id:null,height:5,crown_ratio:.7,shape:'round',branch_density:1,foliage_density:1,leaf_size:.18,leaf_color:'#638e42',bark_color:'#715138',flower_color:'#da8bbc',seed:2026,variant_count:3,lod_count:3,triangle_budget:16000,wind_strength:.7,wind_speed:1.2,collision:'trunk'};
export const vegetationTemplates:{kind:VegetationKind;name:string;height:number;leaf:number;ratio:number}[]=[
  {kind:'tree',name:'树木',height:5,leaf:.18,ratio:.7},{kind:'shrub',name:'灌木',height:1.2,leaf:.12,ratio:1.2},
  {kind:'grass',name:'草丛',height:.45,leaf:.05,ratio:1.2},{kind:'flowers',name:'花丛',height:.65,leaf:.11,ratio:1.1}];
export type ReferenceAnalysis={input_id:string;kind:VegetationKind;method:string;suggestions:Partial<VegetationSpec>;preview_url:string;note:string};
export function makeId(s:ModuleSpec){return s.kind+'_'+String(s.width).replace('.','p')+'m_'+s.material;}
export function sameGeometrySpec(a:Spec,b:Spec){
  const keys=Object.keys(isVegetation(a)?defaultVegetationSpec:isProp(a)?defaultPropSpec:defaultSpec) as (keyof typeof a)[];
  if(a.kind!==b.kind)return false;
  return keys.every(k=>k==='category'?(a.category||'module')===(b.category||'module'):a[k]===b[k]);
}
export function sameSpec(a:Spec,b:Spec){
  return sameGeometrySpec(a,b)&&a.style?.preset===b.style?.preset&&a.style?.strength===b.style?.strength;
}
export function specErrors(s:Spec):string[]{
  const result:string[]=[];
  if(!/^[a-z][a-z0-9_]{0,63}$/.test(s.asset_id))result.push('资产标识使用小写英文字母、数字和下划线，最长 64 位。');
  if(isVegetation(s)){
    if(!Number.isFinite(s.height)||s.height<.1||s.height>25)result.push('植株高度应为 0.1–25 m。');
    if(s.variant_count<1||s.variant_count>5)result.push('每次支持 1–5 个变体。');
    return result;
  }
  if(isProp(s)){
    if(!/^[a-f0-9]{32}$/.test(s.input_id))result.push('请上传参考图片或 GLB 模型。');
    if(!Number.isFinite(s.target_height)||s.target_height<.05||s.target_height>50)result.push('目标高度应为 0.05–50 m。');
    return result;
  }
  if(s.width<2||s.width>8||Math.abs(s.width/.5-Math.round(s.width/.5))>1e-6)result.push('跨度应为 2–8 m，按 0.5 m 网格对齐。');
  if((s.kind==='door'||s.kind==='window')&&(s.width-s.opening)/2<.2-1e-6)result.push('开口两侧至少保留 0.20 m 结构。');
  if(s.kind==='door'&&s.opening<.9-1e-6)result.push('门洞净宽至少为 0.90 m。');
  if(s.kind==='stairs'&&s.width/Math.ceil(s.height/.18)<.24-1e-6)result.push('楼梯踏面至少为 0.24 m，请增大跨度。');
  return result;
}
