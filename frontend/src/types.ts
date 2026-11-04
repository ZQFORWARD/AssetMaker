export type Kind = 'wall'|'window'|'door'|'corner'|'floor'|'stairs';
export type Spec = {asset_id:string;kind:Kind;width:number;height:number;thickness:number;opening:number;material:'concrete'|'brick'|'wood';triangle_budget:number};
export type Check = {id:string;label:string;passed:boolean;detail:string};
export type Report = {passed:boolean;checks:Check[];stats?:{vertices:number;triangles:number;materials:number;bounds:{min:number[];max:number[];size:number[]}}};
export type Stage = {id:string;label:string;status:string;started?:string;finished?:string;error?:string};
export type Job = {id:string;status:string;created:string;updated:string;spec:Spec;stages:Stage[];error:string|null;artifacts:Record<string,string>;qa:Report|null;godot_qa:Report|null;cancel_requested:boolean};
export type Health = {status:string;version:string;tools:Record<string,{available:boolean;version:string;path:string;error?:string}>;workers:number;data_directory:string};
export type Socket = {name:string;position:number[];normal:number[];family:string};
export type Manifest = {sockets:Socket[];colliders:{name:string;center:number[];size:number[]}[]};
export const templates: {kind:Kind;name:string;code:string}[] = [
  {kind:'wall',name:'直墙',code:'Solid wall'}, {kind:'window',name:'窗洞墙',code:'Window wall'},
  {kind:'door',name:'门洞墙',code:'Door opening'}, {kind:'corner',name:'转角墙',code:'Corner wall'},
  {kind:'floor',name:'楼板',code:'Floor tile'}, {kind:'stairs',name:'楼梯',code:'Stair flight'},
];
export const defaultSpec:Spec={asset_id:'floor_4m_brick',kind:'floor',width:4,height:3,thickness:.24,opening:1.6,material:'brick',triangle_budget:6000};
export function makeId(s:Spec){return s.kind+'_'+String(s.width).replace('.','p')+'m_'+s.material;}
export function specErrors(s:Spec):string[]{
  const result:string[]=[];
  if(!/^[a-z][a-z0-9_]{0,63}$/.test(s.asset_id))result.push('资产标识使用小写英文字母、数字和下划线，最长 64 位。');
  if(s.width<2||s.width>8||Math.abs(s.width/.5-Math.round(s.width/.5))>1e-6)result.push('跨度应为 2–8 m，按 0.5 m 网格对齐。');
  if((s.kind==='door'||s.kind==='window')&&(s.width-s.opening)/2<.2-1e-6)result.push('开口两侧至少保留 0.20 m 结构。');
  if(s.kind==='door'&&s.opening<.9-1e-6)result.push('门洞净宽至少为 0.90 m。');
  if(s.kind==='stairs'&&s.width/Math.ceil(s.height/.18)<.24-1e-6)result.push('楼梯踏面至少为 0.24 m，请增大跨度。');
  return result;
}
