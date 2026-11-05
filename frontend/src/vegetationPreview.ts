import * as THREE from 'three';
import type {VegetationSpec} from './types';

function plantTexture(color:string,kind:string){
  const canvas=document.createElement('canvas');canvas.width=canvas.height=128;
  const ctx=canvas.getContext('2d')!,image=ctx.createImageData(128,128);
  const rgb=[1,3,5].map(i=>parseInt(color.slice(i,i+2),16)/255);
  for(let row=0;row<128;row++)for(let col=0;col<128;col++){
    const x=col/127,y=1-row/127,wave=Math.max(0,Math.sin(Math.PI*y));
    const width=kind==='grass'?.48*Math.sqrt(1-y)+.008:kind==='petal'?.46*Math.pow(wave,.45)+.015:.4*Math.pow(wave,.65)+.018;
    const alpha=kind==='bark'?1:THREE.MathUtils.clamp((width-Math.abs(x-.5))*128/2,0,1);
    const vein=Math.exp(-Math.pow((x-.5)/.017,2));
    const shade=kind==='bark'?.82+.1*Math.sin(x*95+Math.sin(y*23))+.06*Math.sin(x*181):.8+.16*y-.13*vein+.04*Math.sin((x-.5)*45+y*35);
    const offset=(row*128+col)*4;
    for(let channel=0;channel<3;channel++)image.data[offset+channel]=Math.round(255*THREE.MathUtils.clamp(rgb[channel]*shade,0,1));
    image.data[offset+3]=Math.round(alpha*255);
  }
  ctx.putImageData(image,0,0);
  const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;
  texture.flipY=false;texture.wrapS=texture.wrapT=THREE.RepeatWrapping;return texture;
}

export async function draftVegetation(spec:VegetationSpec,index:number){
  const {createVegetationVariant}=await import('./vegetation-geometry.mjs');
  const data=createVegetationVariant(spec,index),root=new THREE.Group();
  const materials:Record<string,THREE.MeshStandardMaterial>={};
  for(const name of ['bark','stem','foliage','petal']){
    const transparent=name==='foliage'||name==='petal';
    const color=name==='bark'?spec.bark_color:name==='petal'?spec.flower_color:spec.leaf_color;
    const texture=plantTexture(color,name==='foliage'?(spec.kind==='grass'?'grass':'leaf'):name==='petal'?'petal':'bark');
    materials[name]=new THREE.MeshStandardMaterial({name,map:texture,roughness:.88,side:transparent?THREE.DoubleSide:THREE.FrontSide,alphaTest:transparent?.45:0});
  }
  for(const part of data.meshes){
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(part.positions,3));
    geometry.setIndex(part.indices);
    const uv=part.uvs.map((value,i)=>i%2?1-value:value);
    geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));
    const wind:number[]=[];
    for(let i=0;i<part.positions.length/3;i++){
      const y=part.positions[i*3+1],weight=Math.pow(THREE.MathUtils.clamp((y-spec.height*.03)/(spec.height*.97),0,1),2);
      const phase=part.card_size?((Math.sin(Math.floor(i/part.card_size)*12.9898+data.seed*.071)*43758.5453)%1+1)%1:(data.seed%10007)/10007;
      wind.push(weight,1-phase);
    }
    geometry.setAttribute('uv1',new THREE.Float32BufferAttribute(wind,2));geometry.computeVertexNormals();geometry.computeBoundingSphere();
    root.add(new THREE.Mesh(geometry,materials[part.name]));
  }
  return root;
}

export function applyVegetationWind(model:THREE.Object3D,params:{height:number;strength:number;speed:number;phase:number},time:{value:number}){
  model.traverse(node=>{
    if(!(node instanceof THREE.Mesh))return;
    const attribute=node.geometry.getAttribute('uv1')||node.geometry.getAttribute('uv2');
    if(!attribute)return;
    node.geometry.setAttribute('plantWind',attribute);
    node.frustumCulled=false;
    for(const material of Array.isArray(node.material)?node.material:[node.material]){
      if(!(material instanceof THREE.MeshStandardMaterial||material instanceof THREE.MeshToonMaterial))continue;
      const flutter=/foliage|petal/i.test(material.name)?1:0;
      material.onBeforeCompile=shader=>{
        Object.assign(shader.uniforms,{plantTime:time,plantStrength:{value:params.strength},plantSpeed:{value:params.speed},plantHeight:{value:params.height},plantPhase:{value:params.phase},plantFlutter:{value:flutter}});
        shader.vertexShader=['attribute vec2 plantWind;','uniform float plantTime;','uniform float plantStrength;','uniform float plantSpeed;','uniform float plantHeight;','uniform float plantPhase;','uniform float plantFlutter;',shader.vertexShader].join('\n');
        shader.vertexShader=shader.vertexShader.replace('#include <begin_vertex>',[
          '#include <begin_vertex>',
          'float phase = plantPhase + dot(modelMatrix[3].xz, vec2(0.17, 0.11));',
          'float gust = sin(plantTime*plantSpeed*0.9+phase)+0.35*sin(plantTime*plantSpeed*1.8+phase*0.7);',
          'float bend = plantHeight*plantStrength*0.035*plantWind.x*gust;',
          'transformed.x += bend; transformed.z += bend*0.45;',
          'transformed.x += sin(plantTime*plantSpeed*4.0+plantWind.y*6.283185)*plantHeight*plantStrength*0.009*plantFlutter*(1.0-uv.y)*plantWind.x;'
        ].join('\n'));
      };
      material.customProgramCacheKey=()=> 'assetmaker-vegetation-wind-v1';
      material.needsUpdate=true;
    }
  });
}
