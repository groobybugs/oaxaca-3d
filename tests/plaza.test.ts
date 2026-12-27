import { describe, expect, it } from 'vitest';
import { HEIGHT_COLORS } from '../src/data';
import { WALL_STYLES } from '../src/finishes';
import { STREET_COLORS } from '../src/streets';
import * as styleModule from '../src/style';
import {
  BUILDING_FACADE_FAR_COLOR,
  BUILDING_HEIGHT_COLOR,
  PARKS_EDGE_COLOR,
  PARKS_FLAT_COLOR,
  buildBaseStyle,
  cityLayerDefinitions,
} from '../src/style';
import {
  ANDADOR_IMAGE,
  ARENA_IMAGE,
  GRASS_IMAGE,
  PAVER_IMAGE,
  PLAZA_SOURCE,
  TREE_CANOPY_PX,
  GROUND_LAYER_IDS,
  TREE_LAYER_IDS,
  createAtlasDetailEvent,
  plazaLayerDefinitions,
  pxPerMeterExpr,
  setTreeSymbolsVisible,
  treeIconSizeExpr,
} from '../src/plaza';

// tsconfig limita types a vite/client; usamos APIs Node en tiempo de ejecución de Vitest con tipado local.
// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const fsMod = (await import('node:fs')) as { readFileSync: (p: string | URL) => Uint8Array };
// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const zlibMod = (await import('node:zlib')) as { inflateSync: (b: Uint8Array) => Uint8Array };
type NodeRequire = ((id: string) => unknown) & { resolve: (id: string) => string };
// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const moduleMod = (await import('node:module')) as { createRequire: (url: string) => NodeRequire };
const mlRequire = moduleMod.createRequire(moduleMod.createRequire(import.meta.url).resolve('maplibre-gl/package.json'));

interface CompiledExpr {
  result: string;
  value?: { evaluate: (globals: Record<string, unknown>, feature?: Record<string, unknown>) => unknown };
}
const styleSpec = mlRequire('@maplibre/maplibre-gl-style-spec') as {
  createExpression: (expr: unknown, spec?: Record<string, unknown>) => CompiledExpr;
  validateStyleMin: (style: unknown) => Array<{ message: string }>;
};

function readBytes(p: string | URL): Uint8Array {
  return fsMod.readFileSync(p);
}
function u32(b: Uint8Array, o: number): number {
  return ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0;
}
function ascii(b: Uint8Array, o: number, len: number): string {
  let out = '';
  for (let i = 0; i < len; i++) out += String.fromCharCode(b[o + i]);
  return out;
}


interface GeoFeature {
  type: 'Feature';
  properties: Record<string, unknown>;
  geometry: { type: string; coordinates: unknown };
}
const plazaGeojson = JSON.parse(
  new TextDecoder().decode(readBytes(new URL('../public/data/plaza.geojson', import.meta.url))),
) as {
  type: string;
  attribution?: string;
  license?: string;
  metadata?: { counts?: Record<string, number>; origin?: number[] };
  features: GeoFeature[];
};

const ORIGIN = [-96.725343, 17.060595] as const;

function localMeters(lon: number, lat: number): [number, number] {
  const R = 6378137;
  const x = ((lon - ORIGIN[0]) * Math.PI * R) / 180;
  const m0 = Math.log(Math.tan(Math.PI / 4 + (ORIGIN[1] * Math.PI) / 360));
  const m1 = Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  return [x, (m1 - m0) * R];
}

/** Decodifica PNG RGBA8 no entrelazado para verificar márgenes transparentes reales. */
function decodePngRgba(buf: Uint8Array): { width: number; height: number; colorType: number; pixels: Uint8Array } {
  expect(ascii(buf, 1, 3)).toBe('PNG');
  let offset = 8;
  let width = 0;
  let height = 0;
  let bitDepth = 0;
  let colorType = 0;
  let interlace = 0;
  let palette = new Uint8Array();
  const idat: Uint8Array[] = [];
  let total = 0;
  while (offset < buf.length) {
    const len = u32(buf, offset);
    const type = ascii(buf, offset + 4, 4);
    const data = buf.subarray(offset + 8, offset + 8 + len);
    if (type === 'IHDR') {
      width = u32(data, 0);
      height = u32(data, 4);
      bitDepth = data[8];
      colorType = data[9];
      interlace = data[12];
    } else if (type === 'IDAT') {
      idat.push(data);
      total += data.length;
    } else if (type === 'PLTE') palette = data.slice();
    else if (type === 'IEND') break;
    offset += 12 + len;
  }
  expect(bitDepth).toBe(8);
  expect(interlace).toBe(0);
  const channels = colorType === 6 ? 4 : colorType === 2 ? 3 : colorType === 3 ? 1 : 0;
  expect(channels).toBeGreaterThan(0);
  const joined = new Uint8Array(total);
  let pos = 0;
  for (const chunk of idat) {
    joined.set(chunk, pos);
    pos += chunk.length;
  }
  const raw = zlibMod.inflateSync(joined);
  const stride = width * channels;
  const out = new Uint8Array(width * height * 4);
  const prev = new Uint8Array(stride);
  const line = new Uint8Array(stride);
  const paeth = (a: number, b: number, c: number) => {
    const p = a + b - c;
    const pa = Math.abs(p - a);
    const pb = Math.abs(p - b);
    const pc = Math.abs(p - c);
    return pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
  };
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)];
    for (let i = 0; i < stride; i++) {
      const x = raw[y * (stride + 1) + 1 + i];
      const a = i >= channels ? line[i - channels] : 0;
      const b = prev[i];
      const c = i >= channels ? prev[i - channels] : 0;
      const val =
        filter === 0 ? x :
        filter === 1 ? x + a :
        filter === 2 ? x + b :
        filter === 3 ? x + Math.floor((a + b) / 2) :
        x + paeth(a, b, c);
      line[i] = val & 0xff;
    }
    for (let px = 0; px < width; px++) {
      const src = px * channels;
      const dst = (y * width + px) * 4;
      for (let c = 0; c < 3; c++) out[dst + c] = colorType === 3 ? palette[line[src] * 3 + c] : line[src + c];
      out[dst + 3] = channels === 4 ? line[src + 3] : 255;
    }
    prev.set(line);
  }
  return { width, height, colorType, pixels: out };
}

function rgbToHsv(r: number, g: number, b: number): [number, number, number] {
  const rn = r / 255, gn = g / 255, bn = b / 255;
  const max = Math.max(rn, gn, bn), min = Math.min(rn, gn, bn);
  const d = max - min;
  let h = 0;
  if (d > 1e-6) {
    if (max === rn) h = 60 * (((gn - bn) / d) % 6);
    else if (max === gn) h = 60 * ((bn - rn) / d + 2);
    else h = 60 * ((rn - gn) / d + 4);
  }
  if (h < 0) h += 360;
  return [h, max === 0 ? 0 : d / max, max];
}

function yiq(r: number, g: number, b: number): number {
  return 0.299 * r + 0.587 * g + 0.114 * b;
}

function hexToRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.replace('#', ''), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function pxAt(img: { width: number; pixels: Uint8Array }, x: number, y: number): [number, number, number] {
  const i = (y * img.width + x) * 4;
  return [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]];
}

describe('plaza, cantera y árboles OSM reales', () => {
  it('genera GeoJSON estático con 9 árboles reales dentro del radio consultado y atribución ODbL', () => {
    expect(plazaGeojson.type).toBe('FeatureCollection');
    expect(plazaGeojson.attribution).toContain('OpenStreetMap');
    expect(plazaGeojson.license).toBe('ODbL-1.0');
    expect(plazaGeojson.metadata?.counts?.trees).toBe(9);
    expect(plazaGeojson.metadata?.counts?.pedestrian_ways).toBe(0);
    expect(plazaGeojson.metadata?.counts?.square_ways).toBe(1);
    expect(plazaGeojson.metadata?.counts?.plaza_ways).toBe(2);
    expect(plazaGeojson.metadata?.counts?.alameda_ways).toBe(1);
    expect(plazaGeojson.metadata?.counts?.fountain_ways).toBe(6);
    expect(plazaGeojson.metadata?.counts?.andador_ways).toBe(1);
    expect(plazaGeojson.metadata?.counts?.grass_ways).toBe(0);
    expect(plazaGeojson.metadata?.counts?.garden_ways).toBe(0);
    expect(plazaGeojson.metadata?.counts?.barrier_elements).toBe(8);

    const trees = plazaGeojson.features.filter((f) => f.properties.kind === 'tree');
    expect(trees).toHaveLength(9);
    const ids = new Set<number>();
    for (const t of trees) {
      expect(t.geometry.type).toBe('Point');
      const [lon, lat] = t.geometry.coordinates as number[];
      const [mx, my] = localMeters(lon, lat);
      // around:320 de Overpass mide metros de superficie (no Mercator local).
      expect(Math.hypot(mx, my) * Math.cos((ORIGIN[1] * Math.PI) / 180)).toBeLessThanOrEqual(321.5);
      expect(typeof t.properties.osm_id).toBe('number');
      ids.add(t.properties.osm_id as number);
      expect(t.properties.crown_m as number).toBeGreaterThanOrEqual(8);
      expect(t.properties.crown_m as number).toBeLessThanOrEqual(12);
      expect([0, 1, 2, 3]).toContain(t.properties.tone);
    }
    expect(ids.size).toBe(9);
  });

  it('incluye Zócalo, Alameda, 6 fuentes y andador reales con anillos bien cerrados', () => {
    const pedIds = new Set(
      plazaGeojson.features
        .filter((f) => f.properties.kind === 'pedestrian')
        .map((f) => f.properties.osm_id),
    );
    expect(pedIds).toEqual(new Set());
    const squareIds = new Set(
      plazaGeojson.features
        .filter((f) => f.properties.kind === 'plaza')
        .map((f) => f.properties.osm_id),
    );
    expect(squareIds).toEqual(new Set([30049804]));
    const alamedaIds = new Set(
      plazaGeojson.features
        .filter((f) => f.properties.kind === 'alameda')
        .map((f) => f.properties.osm_id),
    );
    expect(alamedaIds).toEqual(new Set([30049809]));

    for (const f of plazaGeojson.features) {
      if (f.geometry.type === 'Polygon') {
        const rings = f.geometry.coordinates as number[][][];
        for (const ring of rings) {
          expect(ring.length).toBeGreaterThanOrEqual(4);
          expect(ring[0]).toEqual(ring[ring.length - 1]);
          for (const pt of ring) expect(pt).toHaveLength(2);
        }
      }
    }

    const parts = new Set(plazaGeojson.features.map((f) => `${String(f.properties.kind)}:${String(f.properties.part)}`));
    for (const required of [
      'plaza:field',
      'plaza:border',
      'plaza:inlay',
      'plaza:kerb',
      'alameda:field',
      'alameda:border',
      'alameda:inlay',
      'alameda:kerb',
      'fountain:field',
      'fountain:kerb',
      'andador:field',
      'explanada:field',
      'quiosco:footprint',
      'atrio:field',
      'jardinera:field',
      'jardinera:kerb',
      'plaza_arena:field',
      'pasto_seco:field',
      'pasto_seco:edge',
    ]) {
      expect(parts.has(required)).toBe(true);
    }
    // Jardineras del atrio: recreación aproximada declarada (2–4 campos con kerb y source=recreacion).
    const jarFeatures = plazaGeojson.features.filter((f) => f.properties.kind === 'jardinera');
    const jarFields = jarFeatures.filter((f) => f.properties.part === 'field');
    const jarKerbs = jarFeatures.filter((f) => f.properties.part === 'kerb');
    expect(jarFields.length).toBe(3);
    expect(jarFields.length).toBeGreaterThanOrEqual(2);
    expect(jarFields.length).toBeLessThanOrEqual(4);
    expect(jarKerbs.length).toBe(jarFields.length);
    expect(jarFeatures.every((f) => f.properties.source === 'recreacion')).toBe(true);
    expect(plazaGeojson.metadata?.counts?.jardinera_fields).toBe(3);
    expect(plazaGeojson.metadata?.counts?.atrio_fields).toBe(1);
    const arenaF = plazaGeojson.features.filter((f) => f.properties.kind === 'plaza_arena' && f.properties.part === 'field');
    expect(arenaF).toHaveLength(1);
    expect(arenaF[0].properties.area_m2 as number).toBeGreaterThan(800);
    const fountainIds = new Set(
      plazaGeojson.features
        .filter((f) => f.properties.kind === 'fountain' && f.properties.part === 'field')
        .map((f) => f.properties.osm_id),
    );
    expect(fountainIds).toEqual(new Set([907563216, 907563218, 907563220, 907563221, 907563222, 1423690985]));
    const andadorPolys = plazaGeojson.features.filter(
      (f) => f.properties.kind === 'andador' && f.properties.part === 'field' && f.geometry.type === 'Polygon',
    );
    expect(andadorPolys.length).toBe(6);
    expect(andadorPolys.every((f) => f.properties.osm_id === 467214667)).toBe(true);
    const meta = plazaGeojson.metadata as unknown as { andador?: { paved_blocks?: number; area_m2?: number; width_m?: { min?: number; median?: number } } };
    expect(meta.andador?.paved_blocks).toBe(6);
    expect(meta.andador?.area_m2).toBeGreaterThan(3500);
    expect(meta.andador?.width_m?.min).toBeGreaterThanOrEqual(6);
    expect(meta.andador?.width_m?.median).toBeGreaterThan(9);

    // Explanada frente a la Catedral: 3 campos (principal bajo modelo + Alameda + banda junto al Zócalo), sin osm_id.
    const expl = plazaGeojson.features.filter(
      (f) => f.properties.kind === 'explanada' && f.properties.part === 'field',
    );
    expect(expl).toHaveLength(3);
    for (const e of expl) {
      expect(e.properties.osm_id).toBeUndefined();
      expect(e.properties.area_m2 as number).toBeGreaterThan(200);
    }
    expect(expl.reduce((s, e) => s + (e.properties.area_m2 as number), 0)).toBeGreaterThan(9500);
    const qfp = plazaGeojson.features.filter(
      (f) => f.properties.kind === 'quiosco' && f.properties.part === 'footprint',
    );
    expect(qfp).toHaveLength(1);
    expect(qfp[0].properties.area_m2 as number).toBeGreaterThan(125);
    const meta2 = plazaGeojson.metadata as unknown as {
      counts?: { explanada_fields?: number; quiosco_footprints?: number };
      explanada?: { area_m2?: number };
    };
    expect(meta2.counts?.explanada_fields).toBe(3);
    expect(meta2.counts?.quiosco_footprints).toBe(1);
    expect(meta2.explanada?.area_m2).toBeGreaterThan(9500);

    // Atrio de Santo Domingo (explanada de losa) y pasto seco de Monte Albán (+20 m).
    const atrio = plazaGeojson.features.filter((f) => f.properties.kind === 'atrio' && f.properties.part === 'field');
    expect(atrio).toHaveLength(1);
    expect(atrio[0].properties.area_m2 as number).toBeGreaterThan(3500);
    const pasto = plazaGeojson.features.filter((f) => f.properties.kind === 'pasto_seco' && f.properties.part === 'field');
    expect(pasto.length).toBeGreaterThanOrEqual(1);
    expect(pasto.reduce((s, f) => s + (f.properties.area_m2 as number), 0)).toBeGreaterThan(150000);
    const pastoEdges = plazaGeojson.features.filter((f) => f.properties.kind === 'pasto_seco' && f.properties.part === 'edge');
    expect(pastoEdges.length).toBe(pasto.length);
  });

  it('cantera_pavers.png es losa cuadrada gris cálido claro (#B4B2A8) de junta suave y seamless', () => {
    const paver = decodePngRgba(
      readBytes(new URL('../pipeline/textures/cantera_pavers.png', import.meta.url)),
    );
    expect(paver.width).toBe(256);
    expect(paver.height).toBe(256);
    expect([3, 6]).toContain(paver.colorType);

    let sumR = 0, sumG = 0, sumB = 0;
    let hueMin = 360, hueMax = 0, satMax = 0;
    const lums: number[] = [];
    for (let y = 0; y < paver.height; y++) {
      for (let x = 0; x < paver.width; x++) {
        const i = (y * paver.width + x) * 4;
        const r = paver.pixels[i], g = paver.pixels[i + 1], b = paver.pixels[i + 2];
        expect(paver.pixels[i + 3]).toBe(255);
        sumR += r; sumG += g; sumB += b;
        const [h, s] = rgbToHsv(r, g, b);
        if (h < hueMin) hueMin = h;
        if (h > hueMax) hueMax = h;
        if (s > satMax) satMax = s;
        lums.push(yiq(r, g, b));
      }
    }
    const n = paver.width * paver.height;
    const meanR = sumR / n, meanG = sumG / n, meanB = sumB / n;
    // Gris cálido claro #B4B2A8 = (180,178,168), desaturado (no verdosa), hue cálido ~50°.
    expect(Math.abs(meanR - 180)).toBeLessThan(1);
    expect(Math.abs(meanG - 178)).toBeLessThan(1);
    expect(Math.abs(meanB - 168)).toBeLessThan(1);
    expect(meanR).toBeGreaterThan(meanG);
    expect(meanG).toBeGreaterThan(meanB + 5);
    expect(hueMin).toBeGreaterThan(35);
    expect(hueMax).toBeLessThan(70);
    expect(hueMax - hueMin).toBeLessThan(15);
    expect(satMax).toBeLessThan(0.10);

    // Contraste de junta muy bajo: p5-p95 ~9 %, coeficiente de variación ~2 %.
    lums.sort((a, b) => a - b);
    const meanL = lums.reduce((a, b) => a + b, 0) / lums.length;
    const p5 = lums[Math.floor(lums.length * 0.05)];
    const p95 = lums[Math.floor(lums.length * 0.95)];
    expect((p95 - p5) / meanL).toBeGreaterThan(0.05);
    expect((p95 - p5) / meanL).toBeLessThan(0.14);
    const variance = lums.reduce((a, v) => a + (v - meanL) ** 2, 0) / lums.length;
    expect(Math.sqrt(variance) / meanL).toBeGreaterThan(0.01);
    expect(Math.sqrt(variance) / meanL).toBeLessThan(0.04);

    // Juntas algo más oscuras que el centro de losa, pero con salto suave (<12 % de la luminancia).
    let jointRowL = 0, centerRowL = 0;
    for (let x = 0; x < 256; x++) {
      const [jr, jg, jb] = pxAt(paver, x, 0);
      const [cr, cg, cb] = pxAt(paver, x, 32);
      jointRowL += yiq(jr, jg, jb);
      centerRowL += yiq(cr, cg, cb);
    }
    expect(jointRowL).toBeLessThan(centerRowL - 2500);
    expect(centerRowL - jointRowL).toBeLessThan(centerRowL * 0.12);
    let jointColL = 0, centerColL = 0;
    for (const y of [32, 96, 160, 224]) {
      const [jr, jg, jb] = pxAt(paver, 0, y);
      const [cr, cg, cb] = pxAt(paver, 32, y);
      jointColL += yiq(jr, jg, jb);
      centerColL += yiq(cr, cg, cb);
    }
    expect(jointColL).toBeLessThan(centerColL - 30);
    expect(centerColL - jointColL).toBeLessThan(centerColL * 0.12);

    // Sin costuras: borde 255→0 equivalente a las juntas interiores en x e y (malla 64x64).
    const boundaryDiffX = (x0: number, x1: number) => {
      let s = 0;
      for (let y = 0; y < 256; y++) {
        const a = pxAt(paver, x0, y), b = pxAt(paver, x1, y);
        s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
      }
      return s / (256 * 3);
    };
    const wrapDx = boundaryDiffX(255, 0);
    let intDx = 0;
    for (let c = 1; c < 4; c++) intDx += boundaryDiffX(c * 64 - 1, c * 64);
    intDx /= 3;
    expect(wrapDx / intDx).toBeGreaterThan(0.55);
    expect(wrapDx / intDx).toBeLessThan(1.45);
    const boundaryDiffY = (y0: number, y1: number) => {
      let s = 0;
      for (let x = 0; x < 256; x++) {
        const a = pxAt(paver, x, y0), b = pxAt(paver, x, y1);
        s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
      }
      return s / (256 * 3);
    };
    const wrapDy = boundaryDiffY(255, 0);
    let intDy = 0;
    for (let c = 1; c < 4; c++) intDy += boundaryDiffY(c * 64 - 1, c * 64);
    intDy /= 3;
    expect(wrapDy / intDy).toBeGreaterThan(0.55);
    expect(wrapDy / intDy).toBeLessThan(1.45);

    // Capas de piso: textura base + velo liso que domina z16–z18.5; clases nuevas soportadas.
    const layers = plazaLayerDefinitions();
    for (const l of layers) {
      if (l.id === 'plaza-ground-field' || l.id === 'pedestrian-field') {
        expect((l.paint as Record<string, unknown>)['fill-pattern']).toBe(PAVER_IMAGE);
      }
    }
    const ground = layers.find((l) => l.id === 'plaza-ground-field');
    expect(JSON.stringify((ground as { filter: unknown } | undefined)?.filter)).toContain('explanada');
    expect(JSON.stringify((ground as { filter: unknown } | undefined)?.filter)).toContain('atrio');
    const solid = layers.find((l) => l.id === 'plaza-ground-solid') as
      | (ReturnType<typeof plazaLayerDefinitions>[number] & { paint: Record<string, unknown> })
      | undefined;
    expect(solid).toBeDefined();
    expect(solid!.paint['fill-color']).toBe('#B4B2A8');
    const solidOp = styleSpec.createExpression(solid!.paint['fill-opacity'], { type: 'number' });
    expect(solidOp.result).toBe('success');
    const opAt = (z: number) => solidOp.value!.evaluate({ zoom: z }, { properties: {} }) as number;
    expect(opAt(16)).toBe(1);
    expect(opAt(18.5)).toBeGreaterThanOrEqual(0.88);
    expect(opAt(20)).toBeLessThanOrEqual(0.25);

    const jar = layers.find((l) => l.id === 'jardinera-field') as { paint: Record<string, unknown> } | undefined;
    expect(jar?.paint['fill-color']).toBe('#B98F7A');
    // La tierra rojiza se pinta encima del piso del atrio y debajo de la guarnición kerb.
    const ids = GROUND_LAYER_IDS as readonly string[];
    expect(ids.indexOf('jardinera-field')).toBeGreaterThan(ids.indexOf('plaza-ground-solid'));
    expect(ids.indexOf('jardinera-field')).toBeLessThan(ids.indexOf('plaza-kerb'));
    const arenaLayer = layers.find((l) => l.id === 'plaza-arena-field') as { paint: Record<string, unknown> } | undefined;
    expect(arenaLayer?.paint['fill-color']).toBe('#d6c6a6');
    expect(arenaLayer?.paint['fill-pattern']).toBe(ARENA_IMAGE);
    const pseco = layers.find((l) => l.id === 'pasto-seco-field') as { paint: Record<string, unknown> } | undefined;
    expect(pseco?.paint['fill-color']).toBe('#97905A');
    const pedge = layers.find((l) => l.id === 'pasto-seco-edge') as { paint: Record<string, unknown> } | undefined;
    expect(pedge?.paint['line-color']).toBe('#97905A');
    expect(pedge?.paint['line-blur']).toBeDefined();
  });

  it('andador peatonal en cantera neutra y roads-path continuo sin guiones con opacidad <=0.5', () => {
    expect(STREET_COLORS.pedestrianPaving).toBe('#C9C5B8');
    expect(STREET_COLORS.pedestrianKerb).toBe('#A5A196');
    expect(STREET_COLORS.path).toBe('#C4BBA6');
    const city = cityLayerDefinitions();
    const ped = city.find((l) => l.id === 'roads-pedestrian') as { paint: Record<string, unknown> } | undefined;
    const pedKerb = city.find((l) => l.id === 'roads-pedestrian-kerb') as { paint: Record<string, unknown> } | undefined;
    expect(ped?.paint['line-color']).toBe(STREET_COLORS.pedestrianPaving);
    expect(pedKerb?.paint['line-color']).toBe(STREET_COLORS.pedestrianKerb);

    const rp = city.find((l) => l.id === 'roads-path') as { paint: Record<string, unknown> } | undefined;
    expect(rp).toBeDefined();
    expect(rp!.paint).not.toHaveProperty('line-dasharray');
    expect(rp!.paint['line-color']).toBe('#C4BBA6');
    const op = styleSpec.createExpression(rp!.paint['line-opacity'], { type: 'number' });
    expect(op.result).toBe('success');
    for (const z of [15, 16, 16.5, 17, 18, 19.3, 22]) {
      const v = op.value!.evaluate({ zoom: z }, { properties: {} }) as number;
      expect(v).toBeGreaterThan(0);
      expect(v).toBeLessThanOrEqual(0.5);
    }
  });

  it('cantera_verde.png es losa verde clara ~#9aa596, con juntas visibles, seamless y aplicada al andador', () => {
    const verde = decodePngRgba(
      readBytes(new URL('../pipeline/textures/cantera_verde.png', import.meta.url)),
    );
    expect(verde.width).toBe(256);
    expect(verde.height).toBe(256);
    expect(verde.colorType).toBe(6);
    let sumR = 0, sumG = 0, sumB = 0;
    let hueMin = 360, hueMax = 0;
    const lums: number[] = [];
    for (let y = 0; y < verde.height; y++) {
      for (let x = 0; x < verde.width; x++) {
        const i = (y * verde.width + x) * 4;
        const r = verde.pixels[i], g = verde.pixels[i + 1], b = verde.pixels[i + 2];
        expect(verde.pixels[i + 3]).toBe(255);
        sumR += r; sumG += g; sumB += b;
        const [h] = rgbToHsv(r, g, b);
        if (h < hueMin) hueMin = h;
        if (h > hueMax) hueMax = h;
        lums.push(yiq(r, g, b));
      }
    }
    const n = 256 * 256;
    const meanR = sumR / n, meanG = sumG / n, meanB = sumB / n;
    // Gris verdoso claro #9aa596 (154, 165, 150): G > R > B y baja saturación.
    expect(Math.abs(meanR - 154)).toBeLessThan(4);
    expect(Math.abs(meanG - 165)).toBeLessThan(4);
    expect(Math.abs(meanB - 150)).toBeLessThan(4);
    expect(meanG).toBeGreaterThan(meanR);
    expect(meanR).toBeGreaterThan(meanB);
    expect(hueMin).toBeGreaterThan(90);
    expect(hueMax).toBeLessThan(120);
    expect(hueMax - hueMin).toBeLessThan(11);
    const meanL = lums.reduce((a, b) => a + b, 0) / lums.length;
    lums.sort((a, b) => a - b);
    const p5 = lums[Math.floor(lums.length * 0.05)];
    const p95 = lums[Math.floor(lums.length * 0.95)];
    expect((p95 - p5) / meanL).toBeGreaterThan(0.20);
    expect((p95 - p5) / meanL).toBeLessThan(0.40);
    // Juntas visibles y más oscuras que el centro de losa.
    let jointRowL = 0, centerRowL = 0;
    for (let x = 0; x < 256; x++) {
      const [jr, jg, jb] = pxAt(verde, x, 0);
      const [cr, cg, cb] = pxAt(verde, x, 16);
      jointRowL += yiq(jr, jg, jb);
      centerRowL += yiq(cr, cg, cb);
    }
    expect(jointRowL).toBeLessThan(centerRowL - 512);
    // Sin costuras en el borde horizontal y vertical.
    const boundaryDiffX = (x0: number, x1: number) => {
      let s = 0;
      for (let y = 0; y < 256; y++) {
        const a = pxAt(verde, x0, y), b = pxAt(verde, x1, y);
        s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
      }
      return s / (256 * 3);
    };
    const wrapDx = boundaryDiffX(255, 0);
    let intDx = 0;
    for (let c = 1; c < 4; c++) intDx += boundaryDiffX(c * 64 - 1, c * 64);
    intDx /= 3;
    expect(wrapDx / intDx).toBeGreaterThan(0.55);
    expect(wrapDx / intDx).toBeLessThan(1.45);
    const wrapDy = (() => {
      let s = 0;
      for (let x = 0; x < 256; x++) {
        const a = pxAt(verde, x, 255), b = pxAt(verde, x, 0);
        s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
      }
      return s / (256 * 3);
    })();
    let intDy = 0;
    for (let c = 1; c < 8; c++) {
      intDy += (() => {
        let s = 0;
        for (let x = 0; x < 256; x++) {
          const a = pxAt(verde, x, c * 32 - 1), b = pxAt(verde, x, c * 32);
          s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
        }
        return s / (256 * 3);
      })();
    }
    intDy /= 7;
    expect(wrapDy / intDy).toBeGreaterThan(0.55);
    expect(wrapDy / intDy).toBeLessThan(1.45);
    const andador = plazaLayerDefinitions().find((l) => l.id === 'andador-field') as
      | (ReturnType<typeof plazaLayerDefinitions>[number] & { paint: Record<string, unknown> })
      | undefined;
    expect(andador).toBeDefined();
    expect(andador!.paint['fill-pattern']).toBe(ANDADOR_IMAGE);
    expect(andador!.paint['fill-color']).toBe('#9aa596');
  });

  it('grass.png es pasto verde altiplano apagado seamless y se aplica solo a parques reales en z>=15', () => {
    const grass = decodePngRgba(
      readBytes(new URL('../pipeline/textures/grass.png', import.meta.url)),
    );
    expect(grass.width).toBe(256);
    expect(grass.height).toBe(256);
    expect([3, 6]).toContain(grass.colorType);

    let sumR = 0, sumG = 0, sumB = 0, dryCount = 0;
    const lums: number[] = [];
    for (let y = 0; y < 256; y++) {
      for (let x = 0; x < 256; x++) {
        const i = (y * 256 + x) * 4;
        const r = grass.pixels[i], g = grass.pixels[i + 1], b = grass.pixels[i + 2];
        expect(grass.pixels[i + 3]).toBe(255);
        sumR += r; sumG += g; sumB += b;
        const [h, s] = rgbToHsv(r, g, b);
        if (h < 78 && s > 0.15) dryCount++;
        lums.push(yiq(r, g, b));
      }
    }
    const n = 256 * 256;
    const meanR = sumR / n, meanG = sumG / n, meanB = sumB / n;
    // Verdes oliva pradera del altiplano mexicano: G > R > B, no verde pálido plano ni neón.
    expect(meanG).toBeGreaterThan(meanR + 10);
    expect(meanR).toBeGreaterThan(meanB + 20);
    expect(meanG).toBeLessThan(180); // más natural y contenido que #b6cd9f (G=205)
    expect(dryCount / n).toBeGreaterThan(0.01); // parches secos suaves presentes
    expect(dryCount / n).toBeLessThan(0.5);

    // Textura real (no plana) pero contraste suave sin ruido duro.
    const meanL = lums.reduce((a, b) => a + b, 0) / lums.length;
    const variance = lums.reduce((a, v) => a + (v - meanL) ** 2, 0) / lums.length;
    expect(Math.sqrt(variance) / meanL).toBeGreaterThan(0.015);
    expect(Math.sqrt(variance) / meanL).toBeLessThan(0.08);

    // Continuidad seamless en ambos ejes.
    const adjDiff = (wrap: boolean) => {
      let s = 0, count = 0;
      for (let y = 0; y < 256; y++) {
        if (wrap) {
          const a = pxAt(grass, 255, y), b = pxAt(grass, 0, y);
          s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
          count += 3;
        } else {
          for (let x = 1; x < 256; x++) {
            const a = pxAt(grass, x - 1, y), b = pxAt(grass, x, y);
            s += Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
            count += 3;
          }
        }
      }
      return s / count;
    };
    expect(adjDiff(true) / adjDiff(false)).toBeGreaterThan(0.6);
    expect(adjDiff(true) / adjDiff(false)).toBeLessThan(1.5);

    // Capas de parques: solo source-layer real 'parks', textura desde z>=15 con transición suave.
    const layers = cityLayerDefinitions();
    const parksFill = layers.find((l) => l.id === 'parks-fill') as
      | (typeof layers)[number] & { paint: Record<string, unknown> }
      | undefined;
    expect(parksFill).toBeDefined();
    expect((parksFill! as unknown as { source: string }).source).toBe('city');
    expect((parksFill as unknown as { 'source-layer': string })['source-layer']).toBe('parks');
    expect(parksFill!.minzoom ?? 0).toBeGreaterThanOrEqual(15);
    expect(parksFill!.paint['fill-pattern']).toBe(GRASS_IMAGE);

    const opExpr = styleSpec.createExpression(parksFill!.paint['fill-opacity'], { type: 'number' });
    expect(opExpr.result).toBe('success');
    const opAt = (z: number) => opExpr.value!.evaluate({ zoom: z }, { properties: {} }) as number;
    expect(opAt(15)).toBe(0);
    const mid = opAt(15.6);
    expect(mid).toBeGreaterThan(0.2);
    expect(mid).toBeLessThan(0.8);
    expect(opAt(17)).toBe(1);

    // Base de color plano debajo para crossfade (sin parpadeo ni huecos al fondo papel).
    const flatIdx = layers.findIndex((l) => l.id === 'parks-fill-flat');
    const fillIdx = layers.findIndex((l) => l.id === 'parks-fill');
    expect(flatIdx).toBeGreaterThanOrEqual(0);
    expect(flatIdx).toBeLessThan(fillIdx);
    const flatPaint = layers[flatIdx].paint as Record<string, unknown>;
    expect(flatPaint['fill-color']).toBe(PARKS_FLAT_COLOR);

    // Línea de borde ligeramente más oscura.
    const outline = layers.find((l) => l.id === 'parks-outline') as { paint: Record<string, unknown> };
    expect(outline).toBeDefined();
    expect(outline.paint['line-color']).toBe(PARKS_EDGE_COLOR);
    const [or, og, ob] = hexToRgb(PARKS_EDGE_COLOR);
    expect(yiq(or, og, ob)).toBeLessThan(yiq(182, 205, 159) - 20);

    // Cero capas que inventen polígonos verdes fuera de 'parks'.
    const greenFills = layers.filter((l) => l.type === 'fill' && /park|grass/i.test(l.id));
    for (const l of greenFills) {
      expect((l as unknown as { 'source-layer': string })['source-layer']).toBe('parks');
    }
  });

  it('sprites de copa 160×160 conservan márgenes transparentes sin recortes', () => {
    for (let i = 0; i < 4; i++) {
      const tex = decodePngRgba(
        readBytes(new URL(`../pipeline/textures/tree_canopy_${i}.png`, import.meta.url)),
      );
      expect(tex.width).toBe(160);
      expect(tex.height).toBe(160);
      expect(tex.colorType).toBe(6);
      // Margen exterior de 4 px completamente transparente: sombra y copa nunca se cortan.
      for (let y = 0; y < tex.height; y++) {
        for (let x = 0; x < tex.width; x++) {
          const edge = x < 4 || y < 4 || x >= tex.width - 4 || y >= tex.height - 4;
          if (edge) expect(tex.pixels[(y * tex.width + x) * 4 + 3]).toBe(0);
        }
      }
      // Centro opaco (copa presente).
      expect(tex.pixels[(80 * 160 + 80) * 4 + 3]).toBe(255);
    }
  });

  it('definiciones de capas y estilo completo pasan validación oficial MapLibre style-spec', () => {
    const layers = plazaLayerDefinitions();
    expect(layers).toHaveLength(GROUND_LAYER_IDS.length + TREE_LAYER_IDS.length);
    for (const l of layers) expect((l as { source?: string }).source).toBe(PLAZA_SOURCE);

    const base = buildBaseStyle([-98.795, 20.05, -98.71, 20.155], []);
    const city = cityLayerDefinitions();
    const combined = {
      ...base,
      sources: {
        ...base.sources,
        city: { type: 'vector', tiles: ['local://{z}/{x}/{y}'] },
        [PLAZA_SOURCE]: { type: 'geojson', data: plazaGeojson },
      },
      layers: [...base.layers, ...city, ...layers],
    };
    const errors = styleSpec.validateStyleMin(combined);
    expect(errors.map((e) => e.message)).toEqual([]);
  });

  it('tamaño de símbolos de árbol es exactamente métrico en z16–z19 y evita colisión de etiquetas', () => {
    const compiled = styleSpec.createExpression(treeIconSizeExpr(), { type: 'number' });
    expect(compiled.result).toBe('success');
    const evalPx = (z: number, crown_m: number) => {
      const iconSize = compiled.value!.evaluate({ zoom: z }, { properties: { crown_m } }) as number;
      return iconSize * TREE_CANOPY_PX; // ancho de copa en píxeles CSS
    };
    const ppm = styleSpec.createExpression(pxPerMeterExpr(), { type: 'number' });
    for (const z of [16, 16.5, 17, 18, 18.25, 19]) {
      const expectedPx = 10 * (ppm.value!.evaluate({ zoom: z }) as number);
      expect(evalPx(z, 10)).toBeCloseTo(expectedPx, 8);
    }

    for (const layer of plazaLayerDefinitions().filter((l) => l.type === 'symbol')) {
      const layout = (layer as { layout: Record<string, unknown> }).layout;
      // Símbolos solo para 2D: ocultos por defecto (3D usa árboles 3D reales).
      expect(layout['visibility']).toBe('none');
      // En 2D aparecen todos y nunca entran al índice de colisión de etiquetas.
      expect(layout['icon-allow-overlap']).toBe(true);
      expect(layout['icon-ignore-placement']).toBe(true);
      expect(layout['text-field']).toBeUndefined();
      expect(layer.minzoom ?? 0).toBeLessThanOrEqual(16);
    }
  });

  it('setTreeSymbolsVisible alterna visibility en las 4 capas de árboles y nada más', () => {
    const calls: Array<[string, string, unknown]> = [];
    const present = new Set<string>([...TREE_LAYER_IDS.slice(0, 2), 'parks-fill']);
    const fakeMap = {
      getLayer: (id: string) => (present.has(id) ? { id } : undefined),
      getLayoutProperty: () => undefined,
      setLayoutProperty: (id: string, prop: string, value: unknown) => {
        calls.push([id, prop, value]);
      },
    };
    const target = fakeMap as unknown as Parameters<typeof setTreeSymbolsVisible>[0];
    setTreeSymbolsVisible(target, true);
    expect(calls).toEqual(TREE_LAYER_IDS.slice(0, 2).map((id) => [id, 'visibility', 'visible']));
    calls.length = 0;
    setTreeSymbolsVisible(target, false);
    expect(calls).toEqual(TREE_LAYER_IDS.slice(0, 2).map((id) => [id, 'visibility', 'none']));
  });

  it('preserva mapa original de colores por altura en Alturas y aplica mezcla contenida en Fachadas', () => {
    const hExpr = styleSpec.createExpression(BUILDING_HEIGHT_COLOR, { type: 'color' });
    expect(hExpr.result).toBe('success');
    for (const [src, hex] of [
      ['measured', HEIGHT_COLORS.measured],
      ['floors', HEIGHT_COLORS.floors],
      ['inegi', HEIGHT_COLORS.inegi],
      ['google', HEIGHT_COLORS.google],
      ['estimated', HEIGHT_COLORS.estimated],
    ] as const) {
      const rgba = hExpr.value!.evaluate({ zoom: 17 }, { properties: { source: src } }) as { toString(): string };
      // Color en style-spec se representa como objeto Color con r/g/b/a.
      const c = rgba as unknown as { r: number; g: number; b: number };
      const toHex = (n: number) => Math.round(n * 255).toString(16).padStart(2, '0');
      expect(`#${toHex(c.r)}${toHex(c.g)}${toHex(c.b)}`).toBe(hex);
    }

    const fExpr = styleSpec.createExpression(BUILDING_FACADE_FAR_COLOR, { type: 'color' });
    expect(fExpr.result).toBe('success');
    const seen = new Set<string>();
    for (let id = 0; id < 24; id++) {
      const c = fExpr.value!.evaluate({ zoom: 17 }, { id, properties: {} }) as unknown as { r: number; g: number; b: number };
      const toHex = (n: number) => Math.round(n * 255).toString(16).padStart(2, '0');
      const hex = `#${toHex(c.r)}${toHex(c.g)}${toHex(c.b)}`;
      expect(hex).not.toBe(HEIGHT_COLORS.measured); // no naranja-rojo sólido uniforme
      seen.add(hex);
      const rr = c.r * 255, gg = c.g * 255, bb = c.b * 255;
      const [h, s] = rgbToHsv(rr, gg, bb);
      // Ningún naranja saturado junto a fachadas suaves.
      expect(h >= 18 && h <= 42 && s > 0.35).toBe(false);
    }
    expect(seen.size).toBeGreaterThanOrEqual(4);

    // Luminancia similar a la paleta de muros de src/finishes.ts y ladrillo solo ocasional.
    const wallYiq = WALL_STYLES.map((w) => {
      const [r, g, b] = hexToRgb(w.base);
      return yiq(r, g, b);
    });
    const wallMean = wallYiq.reduce((a, b) => a + b, 0) / wallYiq.length;
    const farYiq: number[] = [];
    let brickLike = 0;
    for (let id = 0; id < 12; id++) {
      const c = fExpr.value!.evaluate({ zoom: 17 }, { id, properties: {} }) as unknown as { r: number; g: number; b: number };
      const y = yiq(c.r * 255, c.g * 255, c.b * 255);
      farYiq.push(y);
      const [h, s] = rgbToHsv(c.r * 255, c.g * 255, c.b * 255);
      if (h < 18 && s > 0.2) brickLike++;
    }
    const farMean = farYiq.reduce((a, b) => a + b, 0) / farYiq.length;
    expect(Math.abs(farMean - wallMean) / wallMean).toBeLessThan(0.12);
    expect(brickLike).toBeGreaterThanOrEqual(1);
    expect(brickLike).toBeLessThanOrEqual(2);
  });

  it('buildingFilterForMode eliminado y main.ts no filtra buildings-3d (filtro pertenece a map.ts)', () => {
    expect('buildingFilterForMode' in styleModule).toBe(false);
    const mainSrc = new TextDecoder().decode(readBytes(new URL('../src/main.ts', import.meta.url)));
    expect(mainSrc).not.toContain('buildingFilterForMode');
    expect(mainSrc).not.toMatch(/setFilter\(\s*['"]buildings-3d/);
    const b = cityLayerDefinitions().find((l) => l.id === 'buildings-3d');
    expect(b).not.toHaveProperty('filter');
  });

  it('quiosco: lod0 <110 KB, lod1 <250 KB, nodo identidad, _PANEL y meta/índice coherentes', () => {
    const lod0 = readBytes(new URL('../public/landmarks/quiosco/lod0.glb', import.meta.url));
    const lod1 = readBytes(new URL('../public/landmarks/quiosco/lod1.glb', import.meta.url));
    expect(lod0.length).toBeLessThan(110 * 1024);
    expect(lod1.length).toBeLessThan(250 * 1024);
    for (const buf of [lod0, lod1]) {
      expect(ascii(buf, 0, 4)).toBe('glTF');
      const jsonLen = new DataView(buf.buffer, buf.byteOffset, buf.byteLength).getUint32(12, true);
      const gltf = JSON.parse(new TextDecoder().decode(buf.subarray(20, 20 + jsonLen)).trim()) as {
        asset: { version: string };
        nodes: Array<Record<string, unknown>>;
        meshes: Array<{ primitives: Array<{ attributes: Record<string, number> }> }>;
        accessors: Array<{ min?: number[]; max?: number[] }>;
      };
      expect(gltf.asset.version).toBe('2.0');
      const node = gltf.nodes[0];
      expect(node.matrix).toBeUndefined();
      expect(node.translation).toBeUndefined();
      expect(node.rotation).toBeUndefined();
      expect(node.scale).toBeUndefined();
      expect(gltf.meshes[0].primitives.length).toBeGreaterThan(0);
      for (const prim of gltf.meshes[0].primitives) expect(prim.attributes._PANEL).toBeDefined();
      const posAcc = gltf.accessors[gltf.meshes[0].primitives[0].attributes.POSITION];
      expect(posAcc.min?.[1]).toBeCloseTo(0, 3);
      expect(posAcc.max?.[1]).toBeCloseTo(9.44, 2);
    }
    const meta = JSON.parse(
      new TextDecoder().decode(readBytes(new URL('../public/landmarks/quiosco/meta.json', import.meta.url))),
    ) as { hide_ids: number[]; height_m: number | null; y_max: number; center: number[]; panels: Record<string, string> };
    expect(meta.hide_ids).toEqual([173075]);
    expect(meta.height_m).toBeNull(); // medida propia, no publicada
    expect(meta.y_max).toBeCloseTo(9.44, 2);
    expect(meta.center).toEqual([-96.7253456, 17.0605974]);
    expect(Object.keys(meta.panels).length).toBe(6);
    expect(Object.values(meta.panels)).toEqual(expect.arrayContaining([
      'basamento_cantera', 'hierro', 'plafon_crema', 'lamina_gris_azul', 'lamina_gris_azul_rib', 'piso_madera',
    ]));
    const index = JSON.parse(
      new TextDecoder().decode(readBytes(new URL('../public/landmarks/index.json', import.meta.url))),
    ) as Array<{ id: string; model: boolean; height_m: number | null; description?: string }>;
    const q = index.find((e) => e.id === 'quiosco');
    expect(q?.model).toBe(true);
    expect(q?.height_m).toBeNull();
    expect((q?.description ?? '').length).toBeGreaterThan(30);
    expect((q?.description ?? '').length).toBeLessThanOrEqual(350);
    expect(q?.description).toContain('INEGI');
  });

  it('evento CustomEvent("atlas-detail", {detail}) usa booleano (true = fachadas)', () => {
    const on = createAtlasDetailEvent(true);
    expect(on).toBeInstanceOf(CustomEvent);
    expect(on.type).toBe('atlas-detail');
    expect(on.detail).toBe(true);
    expect(createAtlasDetailEvent(false).detail).toBe(false);
  });
});
