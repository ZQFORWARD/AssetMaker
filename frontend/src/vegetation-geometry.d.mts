import type {VegetationSpec} from './types';
export type PlantMesh={name:string;positions:number[];indices:number[];uvs:number[];card_size:number};
export function createVegetationVariant(spec:VegetationSpec,index?:number):{index:number;seed:number;meshes:PlantMesh[]};
