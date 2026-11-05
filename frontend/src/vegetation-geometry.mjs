import {Tree} from '@dgreenheck/ez-tree';
export function createVegetationVariant(spec,index=0){
function random(seed){let state=seed>>>0;return ()=>{state+=0x6D2B79F5;let x=state;x=Math.imul(x^(x>>>15),x|1);x^=x+Math.imul(x^(x>>>7),x|61);return ((x^(x>>>14))>>>0)/4294967296;};}
function empty(name,cardSize=0){return {name,positions:[],indices:[],uvs:[],card_size:cardSize};}
function quad(mesh,points){const n=mesh.positions.length/3;for(const p of points)mesh.positions.push(...p);mesh.indices.push(n,n+1,n+2,n,n+2,n+3);mesh.uvs.push(0,0,1,0,1,1,0,1);}
function smallPlants(seed){
  const rng=random(seed),stem=empty('stem'),leaves=empty('foliage',spec.kind==='grass'?10:4),petals=empty('petal',4);
  const count=Math.round((spec.kind==='grass'?95:13)*spec.foliage_density*(spec.kind==='flowers'?spec.branch_density:1));
  const radius=spec.crown_ratio*.45;
  function tube(x,z,height,bend){
    const n=stem.positions.length/3,r=.006;
    for(let ring=0;ring<5;ring++)for(let i=0;i<6;i++){
      const t=ring/4,a=i*Math.PI/3;
      stem.positions.push(x+bend*t*t+Math.cos(a)*r*(1-t*.5),height*t,z+Math.sin(a)*r*(1-t*.5));
      stem.uvs.push(i/5,t);
    }
    for(let j=0;j<4;j++)for(let i=0;i<6;i++){const a=n+j*6+i,b=n+j*6+(i+1)%6;stem.indices.push(a,b,a+6,b,b+6,a+6);}
  }
  for(let i=0;i<count;i++){
    const angle=rng()*Math.PI*2,rad=Math.sqrt(rng())*radius,x=Math.cos(angle)*rad,z=Math.sin(angle)*rad;
    const h=.55+rng()*.45,bend=(rng()-.5)*.35;
    if(spec.kind==='grass'){
      const direction=rng()*Math.PI*2,width=Math.max(.012,spec.leaf_size/spec.height*.6),segments=4;
      const n=leaves.positions.length/3;
      for(let j=0;j<=segments;j++){
        const t=j/segments,w=width*(1-t*.94),lean=t*t*.28;
        for(const side of [-1,1]){leaves.positions.push(x+Math.cos(direction)*w*side+Math.sin(angle)*lean,h*t,z+Math.sin(direction)*w*side+Math.cos(angle)*lean);leaves.uvs.push(side===-1?0:1,t);}
      }
      for(let j=0;j<segments;j++){const a=n+j*2;leaves.indices.push(a,a+1,a+2,a+1,a+3,a+2);}
    }else{
      tube(x,z,h,bend);
      for(let side of [-1,1]){
        const y=h*(.3+rng()*.2),size=Math.max(.04,Math.min(.25,spec.leaf_size/spec.height*.7))*(.8+rng()*.4);
        quad(leaves,[[x,y,z],[x+size*side,y+size*.3,z-size*.45],[x+size*1.6*side,y+size*.8,z],[x+size*side,y+size*.3,z+size*.45]]);
      }
      const headX=x+bend,headZ=z,p=Math.max(.045,Math.min(.16,spec.leaf_size/spec.height*.5))*(.8+rng()*.4);
      for(let k=0;k<6;k++){
        const a=k*Math.PI/3,c=Math.cos(a),s=Math.sin(a),w=p*.56;
        quad(petals,[[headX,h,headZ],[headX+c*p*.6-s*w,h+.025,headZ+s*p*.6+c*w],
          [headX+c*p*1.8,h+.04,headZ+s*p*1.8],[headX+c*p*.6+s*w,h+.025,headZ+s*p*.6-c*w]]);
      }
      const center=p*.4;
      quad(petals,[[headX-center,h+.045,headZ-center],[headX+center,h+.045,headZ-center],[headX+center,h+.045,headZ+center],[headX-center,h+.045,headZ+center]]);
    }
  }
  return [stem,leaves,petals].filter(m=>m.indices.length);
}
function woody(seed){
  const tree=new Tree();
  tree.loadPreset(spec.kind==='shrub'?'Bush 1':spec.shape==='conical'?'Pine Small':'Ash Small');
  const o=tree.options;
  o.seed=seed;o.bark.textured=false;o.trellis.enabled=false;
  o.branch.levels=spec.kind==='shrub'?3:2;
  o.branch.children[0]=Math.max(4,Math.round((spec.kind==='shrub'?6:10)*spec.branch_density));
  o.branch.children[1]=Math.max(2,Math.round(3*spec.branch_density));o.branch.children[2]=2;
  o.leaves.count=Math.max(3,Math.round((spec.kind==='shrub'?12:32)*spec.foliage_density));
  o.leaves.size=(spec.leaf_size/spec.height)*45;
  o.leaves.sizeVariance=.35;o.leaves.billboard='double';
  o.branch.segments[0]=8;o.branch.segments[1]=6;o.branch.segments[2]=4;o.branch.segments[3]=3;
  if(spec.shape==='columnar'){o.branch.angle[1]=25;o.branch.length[1]*=.55;}
  tree.generate();
  const result=[
    {name:'bark',positions:[...tree.branches.verts],indices:[...tree.branches.indices],uvs:[...tree.branches.uvs],card_size:0},
    {name:'foliage',positions:[...tree.leaves.verts],indices:[...tree.leaves.indices],uvs:[...tree.leaves.uvs],card_size:4}
  ];
  tree.branchesMesh.geometry.dispose();tree.leavesMesh.geometry.dispose();
  return result;
}

const seed=(spec.seed+index*104729)%2147483648;
  const meshes=['tree','shrub'].includes(spec.kind)?woody(seed):smallPlants(seed);
  let ymin=Infinity,ymax=-Infinity,xmin=Infinity,xmax=-Infinity,zmin=Infinity,zmax=-Infinity;
  for(const mesh of meshes)for(let i=0;i<mesh.positions.length;i+=3){
    const [x,y,z]=mesh.positions.slice(i,i+3);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);zmin=Math.min(zmin,z);zmax=Math.max(zmax,z);
  }
  const sy=spec.height/(ymax-ymin),horizontal=spec.height*spec.crown_ratio/Math.max(xmax-xmin,zmax-zmin);
  for(const mesh of meshes)for(let i=0;i<mesh.positions.length;i+=3){mesh.positions[i]*=horizontal;mesh.positions[i+1]=(mesh.positions[i+1]-ymin)*sy;mesh.positions[i+2]*=horizontal;}
  
return {index,seed,meshes};
}
