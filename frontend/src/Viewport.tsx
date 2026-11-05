import {useEffect,useRef,useState} from 'react';
import * as THREE from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {ConvexGeometry} from 'three/examples/jsm/geometries/ConvexGeometry.js';
import {Box, Focus, Grid3X3, Link2, RotateCcw, ScanLine} from 'lucide-react';
import {isProp,isVegetation} from './types';
import {applyVegetationWind,draftVegetation} from './vegetationPreview';
import type {Spec,ModuleSpec,Manifest,Socket} from './types';

type BoxRecipe={center:number[];size:number[];trim?:boolean};
function recipe(s:ModuleSpec):{boxes:BoxRecipe[];sockets:Socket[]}{
  const {width:w,height:h,thickness:t,opening:o,kind}=s,boxes:BoxRecipe[]=[],sockets:Socket[]=[];
  const box=(center:number[],size:number[],trim=false)=>boxes.push({center,size,trim});
  const socket=(name:string,position:number[],normal:number[],family='wall')=>sockets.push({name,position,normal,family});
  if(kind==='floor'){
    box([0,-t/2,0],[w,t,w]);
    socket('A',[-w/2,0,0],[-1,0,0],'floor');socket('B',[w/2,0,0],[1,0,0],'floor');
    socket('C',[0,0,-w/2],[0,0,-1],'floor');socket('D',[0,0,w/2],[0,0,1],'floor');
  }else if(kind==='stairs'){
    const count=Math.ceil(h/.18);
    for(let i=0;i<count;i++)box([0,h*(i+1)/count/2,-w/2+(i+.5)*w/count],[1.4,h*(i+1)/count,w/count]);
    socket('A',[0,0,-w/2],[0,0,-1],'stair_bottom');socket('B',[0,h,w/2],[0,0,1],'stair_top');
  }else if(kind==='corner'){
    box([0,h/2,-w/2+t/2],[w,h,t]);box([-w/2+t/2,h/2,t/2],[t,h,w-t]);
    socket('A',[w/2,0,-w/2+t/2],[1,0,0]);socket('B',[-w/2+t/2,0,w/2],[0,0,1]);
  }else{
    if(kind==='wall')box([0,h/2,0],[w,h,t]);
    else{
      const sill=kind==='door'?0:.85,oh=kind==='door'?2.15:1.4,jamb=Math.max(.02,(w-o)/2);
      box([-(w+o)/4,h/2,0],[jamb,h,t]);box([(w+o)/4,h/2,0],[jamb,h,t]);
      box([0,(sill+oh+h)/2,0],[o,h-sill-oh,t]);
      if(sill)box([0,sill/2,0],[o,sill,t]);
      box([-o/2-.025,sill+oh/2,0],[.05,oh,t+.08],true);box([o/2+.025,sill+oh/2,0],[.05,oh,t+.08],true);
      box([0,sill+oh+.025,0],[o+.1,.05,t+.08],true);
      if(sill)box([0,sill-.025,0],[o+.1,.05,t+.14],true);
    }
    socket('A',[-w/2,0,0],[-1,0,0]);socket('B',[w/2,0,0],[1,0,0]);
  }
  return {boxes,sockets};
}
function draftTexture(style:ModuleSpec['material']){
  const c=document.createElement('canvas');c.width=c.height=256;
  const ctx=c.getContext('2d')!;
  ctx.fillStyle=style==='brick'?'#a56543':style==='wood'?'#a78450':'#a0aba1';ctx.fillRect(0,0,256,256);
  if(style==='brick'){
    ctx.strokeStyle='#c7c0a7';ctx.lineWidth=2;
    for(let row=0;row<8;row++){const y=row*32;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(256,y);ctx.stroke();
      for(let x=row%2?32:0;x<256;x+=64){ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y+32);ctx.stroke();}}
  }else if(style==='wood'){
    ctx.strokeStyle='#685233';ctx.lineWidth=2;
    for(let x=0;x<256;x+=64){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,256);ctx.stroke();}
  }
  const texture=new THREE.CanvasTexture(c);texture.colorSpace=THREE.SRGBColorSpace;
  texture.wrapS=texture.wrapT=THREE.RepeatWrapping;texture.anisotropy=4;return texture;
}
function dispose(root:THREE.Object3D){
  const materials=new Set<THREE.Material>(),textures=new Set<THREE.Texture>();
  root.traverse(node=>{if(node instanceof THREE.Mesh||node instanceof THREE.LineSegments){
    node.geometry.dispose();for(const m of Array.isArray(node.material)?node.material:[node.material])materials.add(m);
  }else if(node instanceof THREE.Sprite){materials.add(node.material);}});
  materials.forEach(m=>{Object.values(m).forEach(v=>{if(v instanceof THREE.Texture)textures.add(v);});m.dispose();});
  textures.forEach(t=>t.dispose());
}
function marker(label:string,position:number[]){
  const c=document.createElement('canvas');c.width=c.height=80;
  const x=c.getContext('2d')!;x.fillStyle='#90d7bb';x.beginPath();x.arc(40,40,30,0,Math.PI*2);x.fill();
  x.fillStyle='#143b31';x.font='500 36px system-ui';x.textAlign='center';x.textBaseline='middle';x.fillText(label,40,41);
  const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(c),depthTest:false}));
  sprite.position.fromArray(position);sprite.position.y+=.12;sprite.scale.setScalar(.25);sprite.renderOrder=20;return sprite;
}

function previewToon(root:THREE.Object3D){
  const replaced=new Map<THREE.MeshStandardMaterial,THREE.MeshToonMaterial>();
  const ramp=new THREE.DataTexture(new Uint8Array([22,62,136,226,255]),5,1,THREE.RedFormat);
  ramp.minFilter=ramp.magFilter=THREE.NearestFilter;ramp.needsUpdate=true;
  const convert=(material:THREE.Material)=>{
    if(!(material instanceof THREE.MeshStandardMaterial))return material;
    const existing=replaced.get(material);if(existing)return existing;
    const toon=new THREE.MeshToonMaterial({
      name:material.name,color:material.color,map:material.map,gradientMap:ramp,
      alphaMap:material.alphaMap,alphaTest:material.alphaTest,opacity:material.opacity,transparent:material.transparent,
      side:material.side,depthWrite:material.depthWrite,vertexColors:material.vertexColors,
      normalMap:material.normalMap,normalScale:material.normalScale,aoMap:material.aoMap,aoMapIntensity:material.aoMapIntensity,
      emissive:material.emissive,emissiveMap:material.emissiveMap,emissiveIntensity:material.emissiveIntensity,
    });
    replaced.set(material,toon);return toon;
  };
  const retained=new Set<THREE.Texture>();
  root.traverse(node=>{
    if(!(node instanceof THREE.Mesh))return;
    node.material=Array.isArray(node.material)?node.material.map(convert):convert(node.material);
    for(const mat of Array.isArray(node.material)?node.material:[node.material])
      Object.values(mat).forEach(v=>{if(v instanceof THREE.Texture)retained.add(v);});
  });
  const unused=new Set<THREE.Texture>();
  for(const mat of replaced.keys()){
    Object.values(mat).forEach(v=>{if(v instanceof THREE.Texture&&!retained.has(v))unused.add(v);});
    mat.dispose();
  }
  unused.forEach(texture=>texture.dispose());
  if(!replaced.size)ramp.dispose();
}

export function Viewport({spec,modelUrl,manifest,displayLabel,variantIndex=0,viewKey,toon=false,comparison}:{spec:Spec;modelUrl?:string;manifest?:Manifest;displayLabel?:string;variantIndex?:number;viewKey?:string;toon?:boolean;comparison?:{before:boolean;onChange:(value:boolean)=>void}}){
  const host=useRef<HTMLDivElement>(null);
  const controlsRef=useRef<OrbitControls|null>(null);
  const [mode,setMode]=useState<'module'|'assembly'>('module');
  const [sockets,setSockets]=useState(true),[collision,setCollision]=useState(false),[wire,setWire]=useState(false);
  const [wind,setWind]=useState(()=>!window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [loadState,setLoadState]=useState(''),[error,setError]=useState('');
  const fitRef=useRef<(()=>void)|null>(null);
  const cameraPose=useRef<{key:string;position:THREE.Vector3;target:THREE.Vector3}|null>(null);
  const comparing=!!comparison;
  useEffect(()=>{
    if(!host.current)return;
    let renderer:THREE.WebGLRenderer;
    try{renderer=new THREE.WebGLRenderer({antialias:true});}catch(e){setError('当前浏览器无法初始化 3D 视图。'+String(e));return;}
    setError('');let cancelled=false;
    const scene=new THREE.Scene();scene.background=new THREE.Color('#1b2529');
    const camera=new THREE.PerspectiveCamera(38,1,isProp(spec)?Math.max(.0001,spec.target_height/1000):.01,500);
    const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=false;controls.minDistance=.05;controls.maxDistance=300;
    camera.position.set(3,2,4);controls.target.set(0,.5,0);controls.update();
    controlsRef.current=controls;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
    renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure=comparing?.98:1.2;host.current.appendChild(renderer.domElement);
    scene.add(new THREE.HemisphereLight('#ebfff6','#50616a',comparing?1.15:2.6));
    const light=new THREE.DirectionalLight('#fff5e2',comparing?2.35:3.2);light.position.set(4,8,6);scene.add(light);
    const back=new THREE.DirectionalLight('#a7c7e6',comparing?.65:1.5);back.position.set(-5,3,-4);scene.add(back);
    const grid=new THREE.GridHelper(24,48,'#51645f','#34463e');scene.add(grid);
    const content=new THREE.Group();scene.add(content);
    const render=()=>renderer.render(scene,camera);
    controls.addEventListener('change',render);
    const resize=()=>{if(!host.current)return;const {width,height}=host.current.getBoundingClientRect();
      if(!width||!height)return;renderer.setSize(width,height);camera.aspect=width/height;camera.updateProjectionMatrix();render();};
    const observer=new ResizeObserver(resize);observer.observe(host.current);
    const fallback=isProp(spec)||isVegetation(spec)?{boxes:[],sockets:[]}:recipe(spec);
    const socketData=manifest?.sockets||fallback.sockets;
    const colliderData=manifest?.colliders||fallback.boxes.filter(b=>!b.trim).map(b=>({center:b.center,size:b.size,name:''}));
    let animationFrame=0,installed=false;
    const time={value:0},startTime=performance.now();
    function animate(){
      if(cancelled)return;
      time.value=(performance.now()-startTime)/1000;
      render();animationFrame=requestAnimationFrame(animate);
    }
    function fit(){
      const bounds=new THREE.Box3().setFromObject(content);
      const size=bounds.getSize(new THREE.Vector3()),center=bounds.getCenter(new THREE.Vector3());
      const distance=Math.max(size.length()*.95,isProp(spec)?spec.target_height:isVegetation(spec)?spec.height:3);
      camera.position.copy(center).add(new THREE.Vector3(distance*.8,distance*.62,distance));
      controls.target.copy(center);controls.update();grid.position.y=bounds.min.y-.025;resize();
    }
    fitRef.current=fit;
    function install(model:THREE.Object3D){
      if(cancelled){dispose(model);return;}
      if(toon)previewToon(model);
      model.traverse(node=>{if(node instanceof THREE.Mesh){for(const mat of Array.isArray(node.material)?node.material:[node.material])if(mat instanceof THREE.MeshStandardMaterial||mat instanceof THREE.MeshToonMaterial)mat.wireframe=wire;}});
      const module=new THREE.Group();module.add(model);
      if(sockets)socketData.forEach(s=>module.add(marker(s.name,s.position)));
      if(collision)colliderData.forEach(c=>{
        const shape=('type' in c&&c.type==='capsule')?new THREE.CapsuleGeometry(c.radius!,Math.max(0,c.height!-2*c.radius!),4,8):('vertices' in c&&c.vertices)?new ConvexGeometry(c.vertices.map(p=>new THREE.Vector3().fromArray(p))):new THREE.BoxGeometry(...c.size! as [number,number,number]);
        const geom=new THREE.EdgesGeometry(shape);shape.dispose();
        const lines=new THREE.LineSegments(geom,new THREE.LineBasicMaterial({color:'#91ebbe',transparent:true,opacity:.8,depthTest:false}));
        lines.position.fromArray(c.center);lines.renderOrder=10;module.add(lines);
      });
      content.add(module);
      if(isVegetation(spec)){
        const phase=(spec.seed+variantIndex*104729)%2147483648%10007/1000;
        applyVegetationWind(model,{height:spec.height,strength:wind?spec.wind_strength:0,speed:spec.wind_speed,phase},time);
      }
      if(mode==='assembly'&&socketData.length>=2){
        const clone=module.clone(true),a=socketData[0],b=socketData[1];
        const rotation=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3().fromArray(a.normal),new THREE.Vector3().fromArray(b.normal).negate());
        clone.quaternion.copy(rotation);
        clone.position.copy(new THREE.Vector3().fromArray(b.position).sub(new THREE.Vector3().fromArray(a.position).applyQuaternion(rotation)));
        content.add(clone);
      }
      fit();
      const pose=cameraPose.current;
      if(viewKey&&pose?.key===viewKey){
        camera.position.copy(pose.position);controls.target.copy(pose.target);controls.update();render();
      }
      installed=true;
      setLoadState(displayLabel||(modelUrl?'Blender GLB · 实际产物':isVegetation(spec)?'程序化参数预览 · Seed '+((spec.seed+variantIndex*104729)%2147483648):'参数预览 · 尚未构建'));
      if(isVegetation(spec)&&wind&&spec.wind_strength>0&&spec.wind_speed>0)animate();
    }
    if(modelUrl){
      setLoadState('正在加载真实 GLB…');
      new GLTFLoader().load(modelUrl,gltf=>install(gltf.scene),undefined,e=>{if(!cancelled){setError('GLB 加载失败：'+String(e));setLoadState('加载失败');}});
    }else if(isVegetation(spec)){
      setLoadState('正在生成本地参数预览…');
      draftVegetation(spec,variantIndex).then(install).catch(e=>{if(!cancelled)setError(String(e));});
    }else if(!isProp(spec)){
      const group=new THREE.Group(),texture=draftTexture(spec.material);
      const surface=new THREE.MeshStandardMaterial({map:texture,roughness:.82});
      const trim=new THREE.MeshStandardMaterial({color:'#476359',roughness:.65});
      fallback.boxes.forEach(item=>{
        const geometry=new THREE.BoxGeometry(...item.size as [number,number,number]),p=geometry.getAttribute('position'),n=geometry.getAttribute('normal'),uv=geometry.getAttribute('uv');
        for(let i=0;i<p.count;i++){
          const x=p.getX(i)+item.center[0],y=p.getY(i)+item.center[1],z=p.getZ(i)+item.center[2];
          if(Math.abs(n.getY(i))>.5)uv.setXY(i,x/2,z/2);else if(Math.abs(n.getZ(i))>.5)uv.setXY(i,x/2,y/2);else uv.setXY(i,z/2,y/2);
        }
        const mesh=new THREE.Mesh(geometry,item.trim?trim:surface);mesh.position.fromArray(item.center);group.add(mesh);
      });install(group);
    }else setLoadState('等待输入与构建 · 本地图片生成 3D');
    resize();
    return ()=>{if(viewKey&&installed)cameraPose.current={key:viewKey,position:camera.position.clone(),target:controls.target.clone()};cancelled=true;cancelAnimationFrame(animationFrame);observer.disconnect();controls.dispose();controlsRef.current=null;fitRef.current=null;dispose(scene);renderer.dispose();renderer.domElement.remove();};
  },[spec,modelUrl,manifest,displayLabel,mode,sockets,collision,wire,wind,variantIndex,viewKey,toon,comparing]);
  return <div className="viewport-block">
    <div className="viewport-tools"><div className="segmented">
      <button className={isProp(spec)||isVegetation(spec)||mode==='module'?'active':''} onClick={()=>setMode('module')}>{isVegetation(spec)?'植被预览':isProp(spec)?'物件预览':'单模块'}</button>
      {!isProp(spec)&&!isVegetation(spec)&&<button className={mode==='assembly'?'active':''} onClick={()=>setMode('assembly')}>连接点拼装</button>}
    </div><div className="viewport-actions">
      {comparison&&<div className="segmented style-comparison" role="group" aria-label="风格前后对照"><button className={comparison.before?'active':''} aria-pressed={comparison.before} onClick={()=>comparison.onChange(true)}>转换前</button><button className={!comparison.before?'active':''} aria-pressed={!comparison.before} onClick={()=>comparison.onChange(false)}>转换后</button></div>}
      <button onClick={()=>fitRef.current?.()} title="适应视图" aria-label="适应视图"><Focus size={15}/></button>
      <button onClick={()=>{const c=controlsRef.current;if(c){const d=c.object.position.distanceTo(c.target);c.object.position.copy(c.target).add(new THREE.Vector3(0,.01,d));c.update();}}} title="正视" aria-label="正视"><Box size={15}/></button>
    </div></div>
    <div className="viewport" ref={host} aria-label={modelUrl?'实际 GLB 模型预览':'参数化草稿预览'}>{error&&<div className="viewport-error" role="alert">{error}</div>}{isProp(spec)&&!modelUrl&&<div className="prop-empty-preview"><Box size={30}/><span>{spec.source==='image'?'上传图片，使用本地模型生成真实 3D':'上传 GLB，预览并进入后处理'}</span></div>}</div>
    <div className="viewport-bottom"><span className="source-label"><span className={'status-dot '+(modelUrl?'green':'')}/>{loadState}</span><span>拖动旋转 · 滚轮缩放 · Y↑ / m</span></div>
    <div className="viewport-options">
      {!isProp(spec)&&!isVegetation(spec)&&<label><input type="checkbox" checked={sockets} onChange={e=>setSockets(e.target.checked)}/><Link2 size={13}/>连接点</label>}
      {isVegetation(spec)&&<label><input type="checkbox" checked={wind} onChange={e=>setWind(e.target.checked)}/>风动预览</label>}
      <label><input type="checkbox" checked={collision} onChange={e=>setCollision(e.target.checked)}/><ScanLine size={13}/>碰撞体</label>
      <label><input type="checkbox" checked={wire} onChange={e=>setWire(e.target.checked)}/><Grid3X3 size={13}/>线框</label>
      <span>{isVegetation(spec)?'高度 '+spec.height.toFixed(2)+' m · 变体 '+(variantIndex+1):isProp(spec)?'目标高度 '+spec.target_height.toFixed(2)+' m':mode==='assembly'?'按连接点位置与法向拼接两个模块':'跨度 '+spec.width.toFixed(1)+' m'}</span>
    </div>
  </div>;
}
