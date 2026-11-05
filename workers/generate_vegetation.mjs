import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import * as THREE from 'three';
THREE.TextureLoader.prototype.load=function(){return new THREE.Texture();};
const {createVegetationVariant}=await import('../frontend/src/vegetation-geometry.mjs');
const spec=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
const variants=Array.from({length:spec.variant_count},(_,index)=>{const v=createVegetationVariant(spec,index);v.signature=crypto.createHash('sha256').update(JSON.stringify(v.meshes)).digest('hex');return v;});
await fs.writeFile(process.argv[3],JSON.stringify({generator:'EZ-Tree 1.1.0 + AssetMaker herb generator',spec,variants}));
console.log(JSON.stringify({variants:variants.length,signatures:variants.map(v=>v.signature)}));
