import {Palette} from 'lucide-react';
import type {StylePreset,StyleSettings} from './types';

export const styleNames:Record<StylePreset,string>={
  clean:'半写实 · 干净材质',realistic:'写实',anime:'日系 · 手绘',
};

const profiles=[
  {id:'original',title:'原始材质',tag:'保留输入',colors:['#6e7776','#86908b','#b8c0b4']},
  {id:'clean',title:'半写实',tag:'干净材质',colors:['#6e8b83','#a5b7a1','#e6d8b8']},
  {id:'realistic',title:'写实',tag:'表面细节',colors:['#4d5353','#7e7262','#a89476']},
  {id:'anime',title:'日系',tag:'手绘色阶',colors:['#7477a0','#b8aedb','#f1c8aa']},
] as const;

const details:Record<StylePreset,string>={
  clean:'柔化细碎纹理，保留主要结构，统一表面质感。',
  realistic:'增强已有纹理的细节，可从不透明贴图补充细微凹凸。',
  anime:'简化色阶、强调配色，并在 Godot 使用卡通光照。',
};

export function StyleControls({style,canReuse,onChange}:{style?:StyleSettings|null;canReuse:boolean;onChange:(style:StyleSettings|null)=>void}){
  const selected=style?.preset||'original';
  return <section className="style-workspace" aria-labelledby="style-title">
    <div className="style-heading"><h3 id="style-title"><Palette size={16}/>材质风格转换</h3><span>本地处理 · 保留模型结构</span></div>
    <div className="style-presets" role="group" aria-label="材质风格预设">
      {profiles.map(p=><button key={p.id} type="button" aria-pressed={selected===p.id} aria-label={p.id==='original'?p.title:styleNames[p.id]} onClick={()=>{if(selected!==p.id)onChange(p.id==='original'?null:{preset:p.id,strength:style?.strength??.85});}}>
        <span className="style-swatches" aria-hidden="true">{p.colors.map(color=><i key={color} style={{background:color}}/>)}</span>
        <strong>{p.title}</strong><small>{p.tag}</small>
      </button>)}
    </div>
    {style?<div className="style-adjust">
      <div><p>{details[style.preset]}</p><small>{canReuse?'可复用当前成品的网格、LOD 和碰撞。':'在下一次构建中应用到所有层级与变体。'}</small></div>
      <label><span>风格强度 <output>{Math.round(style.strength*100)}%</output></span><input aria-label="风格强度" type="range" min="10" max="100" step="5" value={Math.round(style.strength*100)} onChange={e=>onChange({...style,strength:+e.target.value/100})}/></label>
    </div>:<p className="style-hint">{canReuse?'选择预设，可直接转换当前成品。':'选择预设，随资产构建转换贴图与材质。'}</p>}
  </section>;
}
