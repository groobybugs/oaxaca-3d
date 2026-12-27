import {
  bbox,
  centroInicial,
  estado,
  estadio,
  hitoCentral,
  latitudes,
  marcaSubtitulo,
  modelos,
  nombre,
  nombreLargo,
  origenes,
  plaza,
  teselas,
  transporte,
} from '../ciudad.json';
import type { BBox } from './types';

/** Solo los campos que usa el visor; `ciudad.json.pipeline` no entra al paquete web. */
export const CIUDAD = {
  nombre: nombre as string,
  nombreLargo: nombreLargo as string,
  estado: estado as string,
  marcaSubtitulo: marcaSubtitulo as string,
  bbox: [...bbox] as BBox,
  centroInicial: [...centroInicial] as [number, number],
  origenes: origenes as {
    plaza: [number, number];
    region: [number, number];
    trafico: [number, number];
    vuelos: [number, number];
    aeropuerto: [number, number];
    holguras: [number, number];
  },
  hitoCentral: hitoCentral as {
    lugarId: string;
    edificioId: number;
    centro: [number, number];
    osmWayId: number;
    nombre: string;
    nombreCorto: string;
    descripcion: string;
    fuente: string;
    wikiTitulo: string;
    alturaM: number | null;
  },
  transporte: transporte as { nombre: string; patrones: string[] },
  latitudes: latitudes as { calles: number; canchas: number },
  estadio: estadio as { modeloId: string; wayId: number; holguraM: number },
  modelos: modelos as Record<
    string,
    { edificiosTapados?: number[]; semianchoM?: number; inclinacionGrados?: number }
  >,
  plaza: plaza as { nombreLugar: string; anilloHito: number[][]; holguraAnilloM: number },
  teselas: teselas as { protocoloDem: string },
};
