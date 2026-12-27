import type { BufferGeometry, Color, Matrix4 } from 'three';
import {
  TREE_GRID_CELL_CAPACITY,
  TREE_GRID_CELL_M,
  TREE_MAX_VISIBLE,
  TREE_NEAR_LOD,
  TREE_ORIGIN_REBASE_M,
  TREE_SELECTION_RADIUS_M,
  TREE_SHRUB_MAX_VISIBLE,
  TREE_VIEW_PADDING_M,
  VEGETATION_MIN_ZOOM,
  VEGETATION_ORIGIN,
  treeSelectionRadiusForZoom,
} from './vegetation';

export {
  TREE_GRID_CELL_CAPACITY,
  TREE_GRID_CELL_M,
  TREE_MAX_VISIBLE,
  TREE_NEAR_LOD,
  TREE_ORIGIN_REBASE_M,
  TREE_SELECTION_RADIUS_M,
  TREE_SHRUB_MAX_VISIBLE,
  TREE_VIEW_PADDING_M,
  VEGETATION_MIN_ZOOM,
  VEGETATION_ORIGIN,
  treeSelectionRadiusForZoom,
};

type ThreeNS = typeof import('three');

export const TREE_TRIANGLE_MIN = 250;
export const TREE_TRIANGLE_MAX = 900;
export const SHADOW_ALPHA_CENTER = 0.38;
export const SHADOW_RADIUS = 0.72;
export const TREE_LOD_TRIANGLE_MIN = 60;
export const TREE_LOD_TRIANGLE_MAX = 90;
export const TREE_ZONE_BYTES = 6;
export const SHRUB_ZONE_BYTES = 5;
export const SHRUB_SPECIES_BASE = 14;
export const SHRUB_SPECIES_COUNT = 3;
export const SHRUB_TRIANGLE_MAX = 40;

export type CityTreeSource = 'node' | 'row' | 'wood' | 'copa' | 'recreacion' | 'arbusto';
export const CITY_TREE_SOURCES: readonly CityTreeSource[] = ['node', 'row', 'wood', 'copa', 'recreacion', 'arbusto'];

const GRID_EARTH_CIRCUMFERENCE = 2 * Math.PI * 6378137;

export interface TreePoint {
  lng: number;
  lat: number;
  heightM: number;
  crownM: number;
  species: number;
  source: 'plaza' | CityTreeSource;
  osmId: number | null;
}

export interface ShrubPoint {
  lng: number;
  lat: number;
  heightM: number;
  crownM: number;
  species: number;
  source: 'arbusto';
}

export interface TreeSpeciesSpec {
  readonly name: string;
  readonly heightRatio: number;
  readonly lobeCount: number;
  readonly branchCount: number;
}

/** Especies de Oaxaca; el índice es el que se guarda en las zonas (recreación por forma y lugar). */
export const TREE_SPECIES: readonly TreeSpeciesSpec[] = [
  { name: 'laurel de la India', heightRatio: 1.0, lobeCount: 6, branchCount: 3 },
  { name: 'jacaranda', heightRatio: 0.92, lobeCount: 5, branchCount: 3 },
  { name: 'tulipán africano', heightRatio: 1.08, lobeCount: 5, branchCount: 3 },
  { name: 'fresno', heightRatio: 1.32, lobeCount: 5, branchCount: 2 },
  { name: 'huaje', heightRatio: 0.88, lobeCount: 6, branchCount: 3 },
  { name: 'palma o coquito', heightRatio: 2.3, lobeCount: 12, branchCount: 0 },
  { name: 'arbusto tipo bugambilia', heightRatio: 0.82, lobeCount: 5, branchCount: 2 },
  { name: 'árbol seco de ladera', heightRatio: 0.98, lobeCount: 5, branchCount: 3 },
  { name: 'cedro', heightRatio: 1.55, lobeCount: 6, branchCount: 2 },
  { name: 'cactus columnar', heightRatio: 2.1, lobeCount: 0, branchCount: 2 },
  { name: 'agave', heightRatio: 0.72, lobeCount: 0, branchCount: 0 },
  { name: 'órgano', heightRatio: 2.6, lobeCount: 0, branchCount: 0 },
  { name: 'nopal', heightRatio: 0.95, lobeCount: 0, branchCount: 0 },
  { name: 'candelabro', heightRatio: 1.6, lobeCount: 0, branchCount: 0 },
  { name: 'arbusto seco', heightRatio: 0.7, lobeCount: 0, branchCount: 0 },
  { name: 'huizache', heightRatio: 0.65, lobeCount: 0, branchCount: 0 },
  { name: 'cazahuate', heightRatio: 0.7, lobeCount: 0, branchCount: 0 },
];
export const TREE_VARIANT_COUNT = 14;
export const TREE_VARIANTS = TREE_SPECIES.slice(0, TREE_VARIANT_COUNT);
export const SHRUB_SPECIES = TREE_SPECIES.slice(SHRUB_SPECIES_BASE, SHRUB_SPECIES_BASE + SHRUB_SPECIES_COUNT);

export interface VariantGeometry {
  variant: number;
  trunk: BufferGeometry;
  crown: BufferGeometry;
  trunkTriangles: number;
  crownTriangles: number;
  triangles: number;
}

export interface LodGeometry {
  variant: number;
  geometry: BufferGeometry;
  triangles: number;
}

export interface TreeManifest {
  origin: [number, number];
  zoneM: number;
  precisionM: number;
  bytesPerTree: number;
  bytesPerShrub: number;
  shrubSpeciesBase: number;
  species: string[];
  sources: string[];
  zones: string[];
  plaza: Record<string, [number | null, number | null, number]>;
  counts: {
    total: number;
    trees: number;
    shrubs: number;
    bySource: Record<string, number>;
    bySpecies: Record<string, number>;
  };
}

export interface DecodedZone {
  count: number;
  east: Float64Array;
  north: Float64Array;
  heightM: Float32Array;
  crownM: Float32Array;
  species: Uint8Array;
  source: Uint8Array;
  shrubCount: number;
  shrubEast: Float64Array;
  shrubNorth: Float64Array;
  shrubHeightM: Float32Array;
  shrubCrownM: Float32Array;
  shrubSpecies: Uint8Array;
  shrubSource: Uint8Array;
}

type FlowerMode = 'none' | 'jacaranda' | 'tulipan' | 'bugambilia';

interface Palette {
  low: string;
  mid: string;
  high: string;
  flower: string;
  flowerLow: string;
  accent: number;
  accentMinT: number;
  mode: FlowerMode;
}

interface SpeciesLook {
  palette: Palette;
  barkLow: string;
  barkMid: string;
  barkHigh: string;
  trunkRadius: number;
  trunkHeight: number;
  branchReach: number;
}

const SPECIES_LOOK: readonly SpeciesLook[] = [
  { // laurel: densa, ancha, oscura, tronco grueso
    palette: { low: '#4d6a3c', mid: '#5f8446', high: '#839d58', flower: '#b991ef', flowerLow: '#9570d6', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#6d5947', barkMid: '#85705a', barkHigh: '#a08a70', trunkRadius: 0.062, trunkHeight: 0.4, branchReach: 0.26,
  },
  { // jacaranda: lila en flores
    palette: { low: '#4f6d3d', mid: '#62874a', high: '#85a25c', flower: '#b991ef', flowerLow: '#9570d6', accent: 0.92, accentMinT: 0.42, mode: 'jacaranda' },
    barkLow: '#6f5b49', barkMid: '#87705b', barkHigh: '#a28b71', trunkRadius: 0.045, trunkHeight: 0.36, branchReach: 0.3,
  },
  { // tulipan africano: flor naranja rojiza
    palette: { low: '#4e6b3c', mid: '#638648', high: '#84a15a', flower: '#f06a32', flowerLow: '#cf4a22', accent: 0.9, accentMinT: 0.42, mode: 'tulipan' },
    barkLow: '#6b5645', barkMid: '#836c57', barkHigh: '#9c856c', trunkRadius: 0.043, trunkHeight: 0.42, branchReach: 0.24,
  },
  { // fresno: alto, ovalado, verde claro
    palette: { low: '#536f3d', mid: '#6f914d', high: '#95b062', flower: '#c0b27a', flowerLow: '#a89a65', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#746352', barkMid: '#8c7a64', barkHigh: '#a5937a', trunkRadius: 0.032, trunkHeight: 0.5, branchReach: 0.15,
  },
  { // huaje: copa abierta y ligera
    palette: { low: '#5a7743', mid: '#7d9c55', high: '#a3b96f', flower: '#c7b67d', flowerLow: '#ad9c65', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#71604e', barkMid: '#8a7760', barkHigh: '#a49078', trunkRadius: 0.042, trunkHeight: 0.38, branchReach: 0.34,
  },
  { // palma o coquito
    palette: { low: '#4d6b3c', mid: '#63864a', high: '#86a15c', flower: '#c7b56a', flowerLow: '#a8964f', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#8d7a61', barkMid: '#a89276', barkHigh: '#c0ab8c', trunkRadius: 0.04, trunkHeight: 0.82, branchReach: 0,
  },
  { // arbusto tipo bugambilia: flores magenta
    palette: { low: '#4b683c', mid: '#627f47', high: '#7e9a58', flower: '#c95b9c', flowerLow: '#a83e7f', accent: 0.86, accentMinT: 0.34, mode: 'bugambilia' },
    barkLow: '#6f5d4b', barkMid: '#84725c', barkHigh: '#9c8970', trunkRadius: 0.05, trunkHeight: 0.24, branchReach: 0.2,
  },
  { // arbol seco de ladera: copaloide, verde olivo
    palette: { low: '#57623e', mid: '#767b4c', high: '#979a62', flower: '#b0a56e', flowerLow: '#978c58', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#7a6d5c', barkMid: '#938572', barkHigh: '#ab9d87', trunkRadius: 0.05, trunkHeight: 0.42, branchReach: 0.28,
  },
  { // cedro: conifera alto
    palette: { low: '#4d6b51', mid: '#5f7f5d', high: '#7b9675', flower: '#9aad7a', flowerLow: '#809466', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#6a5948', barkMid: '#82705b', barkHigh: '#9c8970', trunkRadius: 0.036, trunkHeight: 0.35, branchReach: 0.12,
  },
  { // cactus columnar: verde azulado
    palette: { low: '#48695b', mid: '#5f8470', high: '#84a28f', flower: '#d98ca8', flowerLow: '#b56a86', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#4f6f62', barkMid: '#628474', barkHigh: '#7e9d8b', trunkRadius: 0.1, trunkHeight: 0.06, branchReach: 0,
  },
  { // agave: roseta verde azulada
    palette: { low: '#4f7068', mid: '#6e9385', high: '#9db7aa', flower: '#b9c486', flowerLow: '#9baa6b', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#50695f', barkMid: '#688275', barkHigh: '#879f90', trunkRadius: 0.12, trunkHeight: 0.06, branchReach: 0,
  },
  { // órgano: columnas verticales verdes
    palette: { low: '#44663d', mid: '#5d814b', high: '#86a264', flower: '#d7c27c', flowerLow: '#bda665', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#4a6044', barkMid: '#5d7853', barkHigh: '#799463', trunkRadius: 0.07, trunkHeight: 0.04, branchReach: 0,
  },
  { // nopal: paletas azul-verdosas
    palette: { low: '#456845', mid: '#5d8351', high: '#85a66a', flower: '#d77b8a', flowerLow: '#b75968', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#6a5a43', barkMid: '#827058', barkHigh: '#9a886e', trunkRadius: 0.09, trunkHeight: 0.05, branchReach: 0,
  },
  { // candelabro: cactus columnar ramificado
    palette: { low: '#416756', mid: '#5b836c', high: '#85a58e', flower: '#d9a1b2', flowerLow: '#b97f90', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#456356', barkMid: '#597a68', barkHigh: '#769481', trunkRadius: 0.08, trunkHeight: 0.04, branchReach: 0,
  },
];

const SHRUB_LOOKS: readonly SpeciesLook[] = [
  { // arbusto seco: olivo grisáceo, seco
    palette: { low: '#6b6743', mid: '#858256', high: '#a49d6d', flower: '#c4b47a', flowerLow: '#a4945f', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#786b54', barkMid: '#908268', barkHigh: '#a8987b', trunkRadius: 0.06, trunkHeight: 0.2, branchReach: 0.3,
  },
  { // huizache: verde amarillento ligero
    palette: { low: '#5f6d42', mid: '#7f8a52', high: '#a4ab6e', flower: '#d8c47e', flowerLow: '#b9a460', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#6e624d', barkMid: '#877960', barkHigh: '#9f9074', trunkRadius: 0.055, trunkHeight: 0.22, branchReach: 0.32,
  },
  { // cazahuate: olivo oscuro redondeado
    palette: { low: '#4d5c3d', mid: '#69794c', high: '#8e9866', flower: '#d8c78a', flowerLow: '#b7a36b', accent: 0, accentMinT: 1, mode: 'none' },
    barkLow: '#665a48', barkMid: '#7e7059', barkHigh: '#96866d', trunkRadius: 0.06, trunkHeight: 0.2, branchReach: 0.28,
  },
];

function srgbToLinearChannel(v: number): number {
  const c = v / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function hexLinear(hex: string): [number, number, number] {
  const h = hex.replace('#', '');
  return [
    srgbToLinearChannel(parseInt(h.slice(0, 2), 16)),
    srgbToLinearChannel(parseInt(h.slice(2, 4), 16)),
    srgbToLinearChannel(parseInt(h.slice(4, 6), 16)),
  ];
}

function linearPalette(pal: Palette): {
  low: [number, number, number];
  mid: [number, number, number];
  high: [number, number, number];
  flower: [number, number, number];
  flowerLow: [number, number, number];
  accent: number;
  accentMinT: number;
  mode: FlowerMode;
} {
  return {
    low: hexLinear(pal.low),
    mid: hexLinear(pal.mid),
    high: hexLinear(pal.high),
    flower: hexLinear(pal.flower),
    flowerLow: hexLinear(pal.flowerLow),
    accent: pal.accent,
    accentMinT: pal.accentMinT,
    mode: pal.mode,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function hash32(n: number): number {
  let h = (n | 0) ^ 0x9e3779b9;
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
}

function treeSeed(tree: TreePoint): number {
  const lngQ = Math.round(tree.lng * 1e6) >>> 0;
  const latQ = Math.round(Math.abs(tree.lat) * 1e6) >>> 0;
  let seed = hash32(lngQ ^ Math.imul(latQ, 0x9e3779b1));
  if (tree.osmId !== null) seed = hash32(seed ^ hash32(tree.osmId));
  return seed >>> 0;
}

function unitFromSeed(seed: number, salt: number): number {
  return (hash32(seed ^ Math.imul(salt, 0x85ebca6b)) >>> 0) / 4294967296;
}

/** Lee los 9 puntos reales kind='tree' de plaza.geojson; aplica overrides medidos del manifiesto. */
export function parseTreeFeatures(raw: unknown, overrides: TreeManifest['plaza'] = {}): TreePoint[] {
  if (!isRecord(raw) || !Array.isArray(raw.features)) return [];
  const trees: TreePoint[] = [];
  for (const feature of raw.features) {
    if (!isRecord(feature) || !isRecord(feature.properties) || !isRecord(feature.geometry)) continue;
    const props = feature.properties;
    if (props.kind !== 'tree') continue;
    const geometry = feature.geometry;
    if (geometry.type !== 'Point' || !Array.isArray(geometry.coordinates) || geometry.coordinates.length < 2) continue;
    const lng = Number(geometry.coordinates[0]);
    const lat = Number(geometry.coordinates[1]);
    let crownM = Number(props.crown_m);
    if (!Number.isFinite(lng) || !Number.isFinite(lat) || !Number.isFinite(crownM) || crownM <= 0) continue;
    const osmRaw = Number(props.osm_id);
    const osmId = Number.isFinite(osmRaw) ? osmRaw : null;
    const override = osmId !== null && isRecord(overrides) ? overrides[String(osmId)] : undefined;
    const toneRaw = Number(props.tone);
    const fallbackSpecies = Number.isFinite(toneRaw)
      ? ((Math.trunc(toneRaw) % TREE_VARIANT_COUNT) + TREE_VARIANT_COUNT) % TREE_VARIANT_COUNT
      : 0;
    let heightM: number | null = null;
    let species = fallbackSpecies;
    if (Array.isArray(override)) {
      if (typeof override[0] === 'number' && Number.isFinite(override[0]) && override[0] > 0) heightM = override[0];
      if (typeof override[1] === 'number' && Number.isFinite(override[1]) && override[1] > 0) crownM = override[1];
      if (typeof override[2] === 'number' && Number.isFinite(override[2])) {
        species = ((Math.trunc(override[2]) % TREE_VARIANT_COUNT) + TREE_VARIANT_COUNT) % TREE_VARIANT_COUNT;
      }
    }
    const spec = TREE_SPECIES[species];
    trees.push({
      lng,
      lat,
      crownM,
      heightM: heightM ?? crownM * spec.heightRatio,
      species,
      source: 'plaza',
      osmId,
    });
  }
  return trees;
}

export function parseTreeManifest(raw: unknown): TreeManifest | null {
  if (!isRecord(raw)) return null;
  const origin = raw.origin;
  if (!Array.isArray(origin) || origin.length < 2) return null;
  const ox = Number(origin[0]);
  const oy = Number(origin[1]);
  const zoneM = Number(raw.zoneM);
  const precisionM = Number(raw.precisionM);
  if (!Number.isFinite(ox) || !Number.isFinite(oy) || !Number.isFinite(zoneM) || zoneM <= 0) return null;
  if (!Number.isFinite(precisionM) || precisionM <= 0) return null;
  const species = Array.isArray(raw.species) ? raw.species.map((s) => String(s)) : [];
  const sources = Array.isArray(raw.sources) ? raw.sources.map((s) => String(s)) : [];
  const bytesPerTree = Number(raw.bytesPerTree);
  const bytesPerShrub = Number(raw.bytesPerShrub);
  const shrubSpeciesBaseRaw = Number(raw.shrubSpeciesBase);
  const zones = Array.isArray(raw.zones) ? raw.zones.map((z) => String(z)) : [];
  const plaza: TreeManifest['plaza'] = {};
  if (isRecord(raw.plaza)) {
    for (const [key, value] of Object.entries(raw.plaza)) {
      if (!Array.isArray(value) || value.length < 3) continue;
      const h = value[0] === null || value[0] === undefined ? null : Number(value[0]);
      const c = value[1] === null || value[1] === undefined ? null : Number(value[1]);
      const sp = Number(value[2]);
      if (!Number.isFinite(sp)) continue;
      plaza[key] = [
        h !== null && Number.isFinite(h) ? h : null,
        c !== null && Number.isFinite(c) ? c : null,
        sp,
      ];
    }
  }
  const countsRaw = isRecord(raw.counts) ? raw.counts : {};
  const toCounts = (value: unknown): Record<string, number> => {
    const out: Record<string, number> = {};
    if (!isRecord(value)) return out;
    for (const [k, v] of Object.entries(value)) {
      const n = Number(v);
      if (Number.isFinite(n)) out[k] = n;
    }
    return out;
  };
  const totalRaw = Number(countsRaw.total);
  const treesRaw = Number(countsRaw.trees);
  const shrubsRaw = Number(countsRaw.shrubs);
  const counts = {
    total: Number.isFinite(totalRaw) ? totalRaw : 0,
    trees: Number.isFinite(treesRaw) ? treesRaw : 0,
    shrubs: Number.isFinite(shrubsRaw) ? shrubsRaw : 0,
    bySource: toCounts(countsRaw.bySource),
    bySpecies: toCounts(countsRaw.bySpecies),
  };
  return {
    origin: [ox, oy],
    zoneM,
    precisionM,
    bytesPerTree: Number.isFinite(bytesPerTree) && bytesPerTree > 0 ? bytesPerTree : TREE_ZONE_BYTES,
    bytesPerShrub: Number.isFinite(bytesPerShrub) && bytesPerShrub > 0 ? bytesPerShrub : SHRUB_ZONE_BYTES,
    shrubSpeciesBase: Number.isFinite(shrubSpeciesBaseRaw) && shrubSpeciesBaseRaw >= 0 ? shrubSpeciesBaseRaw : SHRUB_SPECIES_BASE,
    species,
    sources,
    zones,
    plaza,
    counts,
  };
}

function parseZoneKey(key: string): [number, number] | null {
  const parts = key.split('_');
  if (parts.length !== 2) return null;
  const cx = Number(parts[0]);
  const cy = Number(parts[1]);
  if (!Number.isInteger(cx) || !Number.isInteger(cy)) return null;
  return [cx, cy];
}

/** Claves de zona que tocan el círculo de selección alrededor del centro (metros locales del manifiesto). */
export function neededZoneKeys(
  manifest: TreeManifest,
  centerEast: number,
  centerNorth: number,
  radiusM: number,
): string[] {
  const radiusSq = radiusM * radiusM;
  const out: string[] = [];
  for (const key of manifest.zones) {
    const parsed = parseZoneKey(key);
    if (!parsed) continue;
    const x0 = parsed[0] * manifest.zoneM;
    const y0 = parsed[1] * manifest.zoneM;
    const dx = centerEast < x0 ? x0 - centerEast : centerEast > x0 + manifest.zoneM ? centerEast - (x0 + manifest.zoneM) : 0;
    const dy = centerNorth < y0 ? y0 - centerNorth : centerNorth > y0 + manifest.zoneM ? centerNorth - (y0 + manifest.zoneM) : 0;
    if (dx * dx + dy * dy <= radiusSq) out.push(key);
  }
  return out;
}

function decodeBase64(text: string): Uint8Array {
  if (typeof atob === 'function') {
    const bin = atob(text);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
  }
  return new Uint8Array(0);
}

/** Decodifica una zona compacta: 6 bytes/árbol-planta + 4 bytes/arbusto en base64. */
export function decodeTreeZone(raw: unknown, key: string, manifest: TreeManifest): DecodedZone | null {
  if (!isRecord(raw)) return null;
  const parsedKey = parseZoneKey(key);
  if (!parsedKey) return null;
  const n = Number(raw.n);
  const text = typeof raw.t === 'string' ? raw.t : '';
  if (!Number.isInteger(n) || n < 0) return null;
  const bytes = decodeBase64(text);
  if (bytes.length < n * TREE_ZONE_BYTES) return null;
  const snRaw = raw.sn === undefined || raw.sn === null ? 0 : Number(raw.sn);
  if (!Number.isInteger(snRaw) || snRaw < 0) return null;
  const stext = typeof raw.s === 'string' ? raw.s : '';
  const sbytes = snRaw > 0 ? decodeBase64(stext) : new Uint8Array(0);
  if (snRaw > 0 && sbytes.length < snRaw * SHRUB_ZONE_BYTES) return null;
  const originOffset: [number, number] = [0, 0];
  writeLocalMeters(manifest.origin[0], manifest.origin[1], VEGETATION_ORIGIN, originOffset);
  const [cx, cy] = parsedKey;
  const zoneEast = originOffset[0] + cx * manifest.zoneM;
  const zoneNorth = originOffset[1] + cy * manifest.zoneM;
  const precision = manifest.precisionM;
  const east = new Float64Array(n);
  const north = new Float64Array(n);
  const heightM = new Float32Array(n);
  const crownM = new Float32Array(n);
  const species = new Uint8Array(n);
  const source = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const b = i * TREE_ZONE_BYTES;
    const lo = (bytes[b] | (bytes[b + 1] << 8) | (bytes[b + 2] << 16) | (bytes[b + 3] << 24)) >>> 0;
    const hi = (bytes[b + 4] | (bytes[b + 5] << 8)) >>> 0;
    const dx = lo & 0x7ff;
    const dy = (lo >>> 11) & 0x7ff;
    const h = (lo >>> 22) & 0x7f;
    const c = ((lo >>> 29) & 0x07) | ((hi & 0x03) << 3);
    const sp = (hi >>> 2) & 0x1f;
    const src = (hi >>> 7) & 0x07;
    east[i] = zoneEast + dx * precision;
    north[i] = zoneNorth + dy * precision;
    heightM[i] = h * precision;
    crownM[i] = c * precision;
    species[i] = sp;
    source[i] = src;
  }
  const shrubEast = new Float64Array(snRaw);
  const shrubNorth = new Float64Array(snRaw);
  const shrubHeightM = new Float32Array(snRaw);
  const shrubCrownM = new Float32Array(snRaw);
  const shrubSpecies = new Uint8Array(snRaw);
  const shrubSource = new Uint8Array(snRaw);
  const shrubSourceIndex = Math.max(0, manifest.sources.indexOf('arbusto'));
  for (let i = 0; i < snRaw; i++) {
    const b = i * SHRUB_ZONE_BYTES;
    const lo = (sbytes[b] | (sbytes[b + 1] << 8) | (sbytes[b + 2] << 16) | (sbytes[b + 3] << 24)) >>> 0;
    const dx = lo & 0x7ff;
    const dy = (lo >>> 11) & 0x7ff;
    const hu = (lo >>> 22) & 0x0f;
    const cu = (lo >>> 26) & 0x1f;
    const spl = ((lo >>> 31) & 0x01) | ((sbytes[b + 4] & 0x01) << 1);
    shrubEast[i] = zoneEast + dx * precision;
    shrubNorth[i] = zoneNorth + dy * precision;
    shrubHeightM[i] = 1.0 + hu * 0.1;
    shrubCrownM[i] = cu * 0.3;
    shrubSpecies[i] = manifest.shrubSpeciesBase + spl;
    shrubSource[i] = shrubSourceIndex;
  }
  return {
    count: n,
    east,
    north,
    heightM,
    crownM,
    species,
    source,
    shrubCount: snRaw,
    shrubEast,
    shrubNorth,
    shrubHeightM,
    shrubCrownM,
    shrubSpecies,
    shrubSource,
  };
}

/** Proyecta lng/lat a metros locales este/norte sobre un arreglo reutilizable. */
export function writeLocalMeters(
  lng: number,
  lat: number,
  origin: [number, number],
  out: [number, number],
): void {
  const lat0 = (origin[1] * Math.PI) / 180;
  const s = 1 / (GRID_EARTH_CIRCUMFERENCE * Math.cos(lat0));
  const x0 = (origin[0] + 180) / 360;
  const y0 = (1 - Math.asinh(Math.tan(lat0)) / Math.PI) / 2;
  const cl = Math.max(-85.05112878, Math.min(85.05112878, lat));
  const latRad = (cl * Math.PI) / 180;
  const x = (lng + 180) / 360;
  const y = (1 - Math.asinh(Math.tan(latRad)) / Math.PI) / 2;
  out[0] = (x - x0) / s;
  out[1] = -(y - y0) / s;
}

/** Inversa de writeLocalMeters: metros locales -> lng/lat sobre out=[lon,lat]. */
export function writeLngLatFromLocalMeters(
  east: number,
  north: number,
  origin: [number, number],
  out: [number, number],
): void {
  const lat0 = (origin[1] * Math.PI) / 180;
  const s = 1 / (GRID_EARTH_CIRCUMFERENCE * Math.cos(lat0));
  const x0 = (origin[0] + 180) / 360;
  const y0 = (1 - Math.asinh(Math.tan(lat0)) / Math.PI) / 2;
  const x = x0 + east * s;
  const y = y0 - north * s;
  out[0] = x * 360 - 180;
  out[1] = (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
}

/** Distancia aproximada en metros entre dos coordenadas lng/lat. */
export function lngLatDistanceMeters(a: [number, number], b: [number, number]): number {
  const latMid = ((a[1] + b[1]) * 0.5 * Math.PI) / 180;
  const dx = (((b[0] - a[0]) * Math.PI) / 180) * 6378137 * Math.cos(latMid);
  const dy = (((b[1] - a[1]) * Math.PI) / 180) * 6378137;
  return Math.hypot(dx, dy);
}

export function lngLatDistanceMetersTo(origin: [number, number], lng: number, lat: number): number {
  const latMid = ((origin[1] + lat) * 0.5 * Math.PI) / 180;
  const dx = (((lng - origin[0]) * Math.PI) / 180) * 6378137 * Math.cos(latMid);
  const dy = (((lat - origin[1]) * Math.PI) / 180) * 6378137;
  return Math.hypot(dx, dy);
}

export function shouldRebaseLocalOrigin(
  origin: [number, number],
  center: [number, number],
  thresholdM = TREE_ORIGIN_REBASE_M,
): boolean {
  return lngLatDistanceMeters(origin, center) > thresholdM;
}

export function shouldRebaseLocalOriginTo(
  origin: [number, number],
  lng: number,
  lat: number,
  thresholdM = TREE_ORIGIN_REBASE_M,
): boolean {
  return lngLatDistanceMetersTo(origin, lng, lat) > thresholdM;
}

export function packTreeGridCell(cx: number, cy: number): number {
  return (cx + 32768) * 65536 + (cy + 32768);
}

export function unpackTreeGridCell(key: number): [number, number] {
  const cy = (key % 65536) - 32768;
  const cx = Math.floor(key / 65536) - 32768;
  return [cx, cy];
}

export function treeGridKeyFromMeters(east: number, north: number): number {
  return packTreeGridCell(Math.floor(east / TREE_GRID_CELL_M), Math.floor(north / TREE_GRID_CELL_M));
}

export function treeVariantIndex(tree: TreePoint): number {
  return ((Math.trunc(tree.species) % TREE_VARIANT_COUNT) + TREE_VARIANT_COUNT) % TREE_VARIANT_COUNT;
}

export function treeScale(tree: TreePoint): number {
  return tree.crownM;
}

export function treeHeightMeters(tree: TreePoint): number {
  return tree.heightM;
}

export function treeRotation(tree: TreePoint): number {
  return unitFromSeed(treeSeed(tree), 23) * Math.PI * 2;
}

export function treeTint(tree: TreePoint): [number, number, number] {
  const seed = treeSeed(tree);
  return [
    0.95 + 0.1 * unitFromSeed(seed, 31),
    0.96 + 0.08 * unitFromSeed(seed, 37),
    0.93 + 0.1 * unitFromSeed(seed, 41),
  ];
}

export function createTreeInstanceMatrix(
  east: number,
  north: number,
  up: number,
  crownScale: number,
  heightScale: number,
  rotation: number,
  three: ThreeNS,
): Matrix4 {
  const position = new three.Vector3(east, up, -north);
  const quaternion = new three.Quaternion().setFromAxisAngle(new three.Vector3(0, 1, 0), rotation);
  const size = new three.Vector3(crownScale, heightScale, crownScale);
  return new three.Matrix4().compose(position, quaternion, size);
}

export function createShadowInstanceMatrix(
  east: number,
  north: number,
  up: number,
  crownScale: number,
  three: ThreeNS,
): Matrix4 {
  const position = new three.Vector3(east, up, -north);
  const quaternion = new three.Quaternion();
  const size = new three.Vector3(crownScale * SHADOW_RADIUS, 1, crownScale * SHADOW_RADIUS);
  return new three.Matrix4().compose(position, quaternion, size);
}

// ---------------------------------------------------------------------------
// Geometría procedural (lazy chunk): normalizada a altura 1 y copa de ancho 1.
// ---------------------------------------------------------------------------

interface IcoData {
  verts: Array<[number, number, number]>;
  faces: Array<[number, number, number]>;
}

const icoCache = new Map<number, IcoData>();

function makeIco(detail: number): IcoData {
  const cached = icoCache.get(detail);
  if (cached) return cached;
  const t = (1 + Math.sqrt(5)) / 2;
  let verts: Array<[number, number, number]> = [
    [-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0],
    [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
    [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1],
  ].map(([x, y, z]) => {
    const l = Math.hypot(x, y, z);
    return [x / l, y / l, z / l] as [number, number, number];
  });
  let faces: Array<[number, number, number]> = [
    [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
    [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
    [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
    [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
  ];
  faces = faces.map(([a, b, c]) => {
    const pa = verts[a];
    const pb = verts[b];
    const pc = verts[c];
    const nx = (pb[1] - pa[1]) * (pc[2] - pa[2]) - (pb[2] - pa[2]) * (pc[1] - pa[1]);
    const ny = (pb[2] - pa[2]) * (pc[0] - pa[0]) - (pb[0] - pa[0]) * (pc[2] - pa[2]);
    const nz = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
    return nx * pa[0] + ny * pa[1] + nz * pa[2] < 0 ? ([a, c, b] as [number, number, number]) : ([a, b, c] as [number, number, number]);
  });
  for (let d = 0; d < detail; d++) {
    const midCache = new Map<string, number>();
    const midpoint = (a: number, b: number): number => {
      const key = a < b ? `${a}:${b}` : `${b}:${a}`;
      const existing = midCache.get(key);
      if (existing !== undefined) return existing;
      const pa = verts[a];
      const pb = verts[b];
      const x = pa[0] + pb[0];
      const y = pa[1] + pb[1];
      const z = pa[2] + pb[2];
      const l = Math.hypot(x, y, z);
      const idx = verts.length;
      verts.push([x / l, y / l, z / l]);
      midCache.set(key, idx);
      return idx;
    };
    const next: Array<[number, number, number]> = [];
    for (const [a, b, c] of faces) {
      const ab = midpoint(a, b);
      const bc = midpoint(b, c);
      const ca = midpoint(c, a);
      next.push([a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]);
    }
    faces = next;
  }
  const data: IcoData = { verts, faces };
  icoCache.set(detail, data);
  return data;
}

function srgbColor(three: ThreeNS, hex: string): Color {
  return new three.Color().setStyle(hex, three.SRGBColorSpace);
}

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function foliageNoise(x: number, y: number, z: number, seed: number): number {
  const s = seed * 1.6180339887;
  const n1 = Math.sin(x * 6.4 + s) * Math.sin(y * 5.2 + s * 1.7) * Math.cos(z * 4.8 + s * 0.8);
  const n2 = Math.sin(x * 12.7 + y * 9.1 + s * 2.2) * Math.cos(z * 11.3 - s * 1.3);
  const n3 = Math.sin((x - z) * 8.6 + y * 3.4 + s * 4.4);
  return n1 * 0.62 + n2 * 0.26 + n3 * 0.12;
}

interface LobeSpec {
  x: number;
  y: number;
  z: number;
  rx: number;
  ry: number;
  rz: number;
  detail: number;
  seed: number;
  shade?: number;
  flower?: boolean;
}

interface CrownAcc {
  pos: number[];
  norm: number[];
  col: number[];
  idx: number[];
}

function appendLobes(acc: CrownAcc, lobes: LobeSpec[], look: SpeciesLook): void {
  interface Raw {
    pos: number[];
    norm: number[];
    flower: boolean;
    shade: number;
    seed: number;
    detail: number;
  }
  const raw: Raw[] = [];
  let minY = Infinity;
  let maxY = -Infinity;
  for (const lobe of lobes) {
    const ico = makeIco(lobe.detail);
    const pos: number[] = [];
    const norm: number[] = [];
    for (const [dx, dy, dz] of ico.verts) {
      const deform = 1 + 0.24 * foliageNoise(dx, dy, dz, lobe.seed);
      const px = lobe.x + dx * lobe.rx * deform;
      const py = lobe.y + dy * lobe.ry * deform;
      const pz = lobe.z + dz * lobe.rz * deform;
      pos.push(px, py, pz);
      if (py < minY) minY = py;
      if (py > maxY) maxY = py;
      // Normal elipsoidal suave
      let nx = dx / lobe.rx;
      let ny = dy / lobe.ry;
      let nz = dz / lobe.rz;
      const nl = Math.hypot(nx, ny, nz) || 1;
      nx /= nl;
      ny /= nl;
      nz /= nl;
      norm.push(nx, ny, nz);
    }
    raw.push({
      pos,
      norm,
      flower: Boolean(lobe.flower),
      shade: (() => {
        const rawShade = lobe.shade ?? 1;
        return rawShade < 1 ? 1 - (1 - rawShade) * 0.35 : rawShade;
      })(),
      seed: lobe.seed,
      detail: lobe.detail,
    });
  }
  const span = Math.max(maxY - minY, 1e-5);
  const pal = linearPalette(look.palette);
  for (const lobe of raw) {
    const offset = acc.pos.length / 3;
    const count = lobe.pos.length / 3;
    for (let i = 0; i < count; i++) {
      const px = lobe.pos[i * 3];
      const py = lobe.pos[i * 3 + 1];
      const pz = lobe.pos[i * 3 + 2];
      acc.pos.push(px, py, pz);
      acc.norm.push(lobe.norm[i * 3], lobe.norm[i * 3 + 1], lobe.norm[i * 3 + 2]);
      const t = clamp01((py - minY) / span);
      let base: [number, number, number];
      if (lobe.flower) {
        base = [
          pal.flowerLow[0] + (pal.flower[0] - pal.flowerLow[0]) * (0.4 + 0.6 * t),
          pal.flowerLow[1] + (pal.flower[1] - pal.flowerLow[1]) * (0.4 + 0.6 * t),
          pal.flowerLow[2] + (pal.flower[2] - pal.flowerLow[2]) * (0.4 + 0.6 * t),
        ];
      } else {
        base =
          t < 0.5
            ? [
                pal.low[0] + (pal.mid[0] - pal.low[0]) * (t * 2),
                pal.low[1] + (pal.mid[1] - pal.low[1]) * (t * 2),
                pal.low[2] + (pal.mid[2] - pal.low[2]) * (t * 2),
              ]
            : [
                pal.mid[0] + (pal.high[0] - pal.mid[0]) * ((t - 0.5) * 2),
                pal.mid[1] + (pal.high[1] - pal.mid[1]) * ((t - 0.5) * 2),
                pal.mid[2] + (pal.high[2] - pal.mid[2]) * ((t - 0.5) * 2),
              ];
      }
      const mh = hash32(
        Math.round(px * 113) ^ Math.round(py * 131) ^ Math.round(pz * 151) ^ Math.imul(lobe.seed, 2654435761),
      );
      const mott = lobe.flower ? 0.96 + 0.08 * ((mh & 255) / 256) : 0.94 + 0.18 * ((mh & 1023) / 1024);
      let r = base[0] * lobe.shade * mott;
      let g = base[1] * lobe.shade * mott;
      let b = base[2] * lobe.shade * mott;
      if (!lobe.flower && pal.mode !== 'none' && t >= pal.accentMinT) {
        let strength = 0;
        if (pal.mode === 'jacaranda') {
          // Manchas anchas de lila al ras, coherentes entre vértices vecinos.
          const n = foliageNoise(px * 3.2, py * 4.4, pz * 3.2, lobe.seed * 0.23 + 2.7);
          if (n > -0.02) strength = pal.accent * clamp01((n + 0.02) / 0.32) * (0.84 + 0.16 * t);
        } else if (pal.mode === 'tulipan') {
          // Muchos racimos chicos rojo anaranjado repartidos en la mitad alta.
          const n = foliageNoise(px * 12.0, py * 11.0, pz * 12.0, lobe.seed * 0.31 + 4.1);
          const h = hash32(Math.round(px * 997) ^ Math.round(py * 7919) ^ Math.round(pz * 613) ^ Math.imul(lobe.seed, 65537));
          if (n > 0.07 && h % 100 < 74) strength = pal.accent * (0.72 + 0.28 * clamp01(n / 0.7));
        } else if (pal.mode === 'bugambilia') {
          const n = foliageNoise(px * 5.0, py * 6.0, pz * 5.0, lobe.seed * 0.37 + 3.3);
          if (n > 0.0) strength = pal.accent * clamp01((n - 0.0) / 0.4);
        }
        if (strength > 0) {
          const f = clamp01(strength);
          const fr = pal.flowerLow[0] + (pal.flower[0] - pal.flowerLow[0]) * t;
          const fg = pal.flowerLow[1] + (pal.flower[1] - pal.flowerLow[1]) * t;
          const fb = pal.flowerLow[2] + (pal.flower[2] - pal.flowerLow[2]) * t;
          r += (fr - r) * f;
          g += (fg - g) * f;
          b += (fb - b) * f;
        }
      }
      acc.col.push(clamp01(r), clamp01(g), clamp01(b));
    }
    const ico = makeIco(lobe.detail);
    for (const [a, b, c] of ico.faces) {
      acc.idx.push(offset + a, offset + b, offset + c);
    }
  }
  appendFlushFlowerTriangles(acc, lobes, look, pal);
}

function appendFlushFlowerTriangles(
  acc: CrownAcc,
  lobes: LobeSpec[],
  look: SpeciesLook,
  pal: ReturnType<typeof linearPalette>,
): void {
  if (pal.mode === 'none') return;
  const counts: Record<string, number> = { jacaranda: 24, tulipan: 36, bugambilia: 18 };
  const total = counts[pal.mode] ?? 0;
  if (total <= 0) return;
  const minT = pal.mode === 'tulipan' ? 0.62 : pal.mode === 'jacaranda' ? 0.56 : 0.35;
  const candidates = lobes.filter((l) => l.y >= minT && l.detail > 0);
  const src = candidates.length ? candidates : lobes;
  if (!src.length) return;
  const seedBase = Math.round(look.trunkHeight * 1000) + Math.round(look.trunkRadius * 10000) + look.palette.low.charCodeAt(1);
  for (let k = 0; k < total; k++) {
    const lobe = src[k % src.length];
    const u1 = unitFromSeed(seedBase ^ Math.imul(k + 1, 2654435761), 21);
    const u2 = unitFromSeed(seedBase ^ Math.imul(k + 1, 2246822519), 22);
    const yy = pal.mode === 'tulipan' ? 0.28 + 0.62 * u1 : 0.36 + 0.58 * u1;
    const phi = u2 * Math.PI * 2;
    const rr = Math.sqrt(Math.max(0, 1 - yy * yy));
    const dx = rr * Math.cos(phi);
    const dy = yy;
    const dz = rr * Math.sin(phi);
    const deform = 1 + 0.24 * foliageNoise(dx, dy, dz, lobe.seed);
    const px = lobe.x + dx * lobe.rx * deform * 1.018;
    const py = lobe.y + dy * lobe.ry * deform * 1.018;
    const pz = lobe.z + dz * lobe.rz * deform * 1.018;
    let nx = dx / lobe.rx;
    let ny = dy / lobe.ry;
    let nz = dz / lobe.rz;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    // base tangente ortonormal (u, v = n x u)
    let ux = -nz;
    let uy = 0;
    let uz = nx;
    let ul = Math.hypot(ux, uy, uz);
    if (ul < 1e-5) {
      ux = 1; uy = 0; uz = 0; ul = 1;
    }
    ux /= ul; uy /= ul; uz /= ul;
    const vx = ny * uz - nz * uy;
    const vy = nz * ux - nx * uz;
    const vz = nx * uy - ny * ux;
    const size = (pal.mode === 'tulipan' ? 0.022 : pal.mode === 'jacaranda' ? 0.03 : 0.025) * (0.75 + 0.5 * unitFromSeed(seedBase ^ Math.imul(k + 7, 374761393), 23));
    const rot = unitFromSeed(seedBase ^ Math.imul(k + 3, 668265263), 24) * Math.PI * 2;
    const t = clamp01((py + 0.0) * 0.8 + 0.5);
    const fr = pal.flowerLow[0] + (pal.flower[0] - pal.flowerLow[0]) * t;
    const fg = pal.flowerLow[1] + (pal.flower[1] - pal.flowerLow[1]) * t;
    const fb = pal.flowerLow[2] + (pal.flower[2] - pal.flowerLow[2]) * t;
    const base = acc.pos.length / 3;
    for (let j = 0; j < 3; j++) {
      const ang = rot + (j * Math.PI * 2) / 3;
      const ca = Math.cos(ang) * size;
      const sa = Math.sin(ang) * size;
      acc.pos.push(px + ux * ca + vx * sa, py + uy * ca + vy * sa, pz + uz * ca + vz * sa);
      acc.norm.push(nx, ny, nz);
      acc.col.push(clamp01(fr), clamp01(fg), clamp01(fb));
    }
    acc.idx.push(base, base + 1, base + 2);
  }
}

interface TrunkAcc {
  pos: number[];
  norm: number[];
  col: number[];
  idx: number[];
}

function appendFrustum(
  acc: TrunkAcc,
  a: [number, number, number],
  b: [number, number, number],
  radiusA: number,
  radiusB: number,
  sides: number,
  colorA: Color,
  colorB: Color,
): void {
  const ax = b[0] - a[0];
  const ay = b[1] - a[1];
  const az = b[2] - a[2];
  const length = Math.hypot(ax, ay, az);
  if (length < 1e-7) return;
  const dx = ax / length;
  const dy = ay / length;
  const dz = az / length;
  const rx0 = Math.abs(dy) > 0.9 ? 1 : 0;
  const ry0 = Math.abs(dy) > 0.9 ? 0 : 1;
  // u = axis x reference
  let ux = dy * 0 - dz * ry0;
  let uy = dz * rx0 - dx * 0;
  let uz = dx * ry0 - dy * rx0;
  let ul = Math.hypot(ux, uy, uz) || 1;
  ux /= ul; uy /= ul; uz /= ul;
  // v = axis x u
  let vx = dy * uz - dz * uy;
  let vy = dz * ux - dx * uz;
  let vz = dx * uy - dy * ux;
  const vl = Math.hypot(vx, vy, vz) || 1;
  vx /= vl; vy /= vl; vz /= vl;
  const base = acc.pos.length / 3;
  const rings: Array<{ o: [number, number, number]; r: number; col: Color }> = [
    { o: a, r: radiusA, col: colorA },
    { o: b, r: radiusB, col: colorB },
  ];
  for (const ring of rings) {
    for (let s = 0; s < sides; s++) {
      const ang = (s / sides) * Math.PI * 2;
      const ca = Math.cos(ang) * ring.r;
      const sa = Math.sin(ang) * ring.r;
      acc.pos.push(ring.o[0] + ux * ca + vx * sa, ring.o[1] + uy * ca + vy * sa, ring.o[2] + uz * ca + vz * sa);
      acc.col.push(ring.col.r, ring.col.g, ring.col.b);
      acc.norm.push(0, 0, 0);
    }
  }
  const triStart = acc.idx.length;
  for (let s = 0; s < sides; s++) {
    const next = (s + 1) % sides;
    const a0 = base + s;
    const a1 = base + next;
    const b0 = base + sides + s;
    const b1 = base + sides + next;
    acc.idx.push(a0, a1, b0, a1, b1, b0);
  }
  const vertexCount = sides * 2;
  const localNormals = new Float64Array(vertexCount * 3);
  for (let t = 0; t < sides * 2; t++) {
    const ia = acc.idx[triStart + t * 3];
    const ib = acc.idx[triStart + t * 3 + 1];
    const ic = acc.idx[triStart + t * 3 + 2];
    const p1x = acc.pos[ia * 3], p1y = acc.pos[ia * 3 + 1], p1z = acc.pos[ia * 3 + 2];
    const p2x = acc.pos[ib * 3], p2y = acc.pos[ib * 3 + 1], p2z = acc.pos[ib * 3 + 2];
    const p3x = acc.pos[ic * 3], p3y = acc.pos[ic * 3 + 1], p3z = acc.pos[ic * 3 + 2];
    const nx = (p2y - p1y) * (p3z - p1z) - (p2z - p1z) * (p3y - p1y);
    const ny = (p2z - p1z) * (p3x - p1x) - (p2x - p1x) * (p3z - p1z);
    const nz = (p2x - p1x) * (p3y - p1y) - (p2y - p1y) * (p3x - p1x);
    for (const vi of [ia - base, ib - base, ic - base]) {
      localNormals[vi * 3] += nx;
      localNormals[vi * 3 + 1] += ny;
      localNormals[vi * 3 + 2] += nz;
    }
  }
  for (let i = 0; i < vertexCount; i++) {
    let nx = localNormals[i * 3];
    let ny = localNormals[i * 3 + 1];
    let nz = localNormals[i * 3 + 2];
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    acc.norm[(base + i) * 3] = nx;
    acc.norm[(base + i) * 3 + 1] = ny;
    acc.norm[(base + i) * 3 + 2] = nz;
  }
}

function toGeometry(acc: { pos: number[]; norm: number[]; col: number[]; idx: number[] }, three: ThreeNS): BufferGeometry {
  const geometry = new three.BufferGeometry();
  geometry.setAttribute('position', new three.Float32BufferAttribute(acc.pos, 3));
  geometry.setAttribute('normal', new three.Float32BufferAttribute(acc.norm, 3));
  geometry.setAttribute('color', new three.Float32BufferAttribute(acc.col, 3));
  geometry.setIndex(acc.idx);
  geometry.computeBoundingSphere();
  return geometry;
}

function buildLeafGeometry(acc: TrunkAcc, three: ThreeNS, look: SpeciesLook, trunkHeight: number, radius: number, branchCount: number, reach: number): BufferGeometry {
  const low = srgbColor(three, look.barkLow);
  const mid = srgbColor(three, look.barkMid);
  const high = srgbColor(three, look.barkHigh);
  const top = trunkHeight * (branchCount > 0 ? 0.64 : 1);
  const bendX = 0.012 * Math.sin(look.trunkHeight * 31);
  const bendZ = 0.01 * Math.cos(look.trunkHeight * 27);
  appendFrustum(acc, [0, 0, 0], [bendX * 0.5, top * 0.45, bendZ * 0.5], radius * 1.28, radius * 0.92, 6, low, mid);
  appendFrustum(acc, [bendX * 0.5, top * 0.45, bendZ * 0.5], [bendX, trunkHeight, bendZ], radius * 0.92, radius * 0.46, 6, mid, high);
  for (let i = 0; i < branchCount; i++) {
    const angle = (i / Math.max(1, branchCount)) * Math.PI * 2 + 0.6;
    const startY = trunkHeight * (0.48 + 0.1 * (i % 2));
    const start: [number, number, number] = [bendX * 0.5, startY, bendZ * 0.5];
    const endY = Math.min(1, trunkHeight + (1 - trunkHeight) * (0.36 + 0.2 * (i % 2)));
    const end: [number, number, number] = [Math.cos(angle) * reach, endY, Math.sin(angle) * reach];
    appendFrustum(acc, start, end, radius * 0.48, radius * 0.16, 4, mid, high);
  }
  return toGeometry(acc, three);
}

function lobe(x: number, y: number, z: number, rx: number, ry: number, rz: number, detail: number, seed: number, shade?: number, flower?: boolean): LobeSpec {
  return { x, y, z, rx, ry, rz, detail, seed, shade, flower };
}

function broadleafLobes(species: number): LobeSpec[] {
  const gold = 2.399963229728653;
  const lobes: LobeSpec[] = [];
  if (species === 0) {
    lobes.push(lobe(0, 0.62, 0, 0.31, 0.25, 0.3, 1, 1.3, 1.0));
    for (let i = 0; i < 5; i++) {
      const a = i * gold + 0.35;
      lobes.push(lobe(Math.cos(a) * 0.22, 0.55 + (i % 2) * 0.1, Math.sin(a) * 0.21, 0.2, 0.18, 0.19, 1, 2.1 + i * 1.27, 0.94 + 0.05 * (i % 3)));
    }
  } else if (species === 1) {
    lobes.push(lobe(0, 0.57, 0, 0.33, 0.18, 0.3, 1, 3.1, 1.0));
    for (let i = 0; i < 5; i++) {
      const a = i * gold + 0.2;
      lobes.push(lobe(Math.cos(a) * 0.24, 0.52 + (i % 2) * 0.07, Math.sin(a) * 0.22, 0.2, 0.14, 0.18, 1, 4.2 + i * 1.1, 0.95 + 0.04 * (i % 2)));
    }
  } else if (species === 2) {
    lobes.push(lobe(0, 0.67, 0, 0.29, 0.23, 0.27, 1, 6.2, 1.0));
    for (let i = 0; i < 5; i++) {
      const a = i * gold + 0.45;
      lobes.push(lobe(Math.cos(a) * 0.19, 0.59 + (i % 2) * 0.11, Math.sin(a) * 0.18, 0.19, 0.17, 0.18, 1, 7.1 + i * 1.37, 0.94 + 0.05 * (i % 3)));
    }
  } else if (species === 3) {
    lobes.push(lobe(0, 0.66, 0, 0.2, 0.25, 0.19, 1, 9.3, 1.0));
    for (let i = 0; i < 4; i++) {
      const a = i * gold + 0.3;
      const y = 0.4 + i * 0.15;
      lobes.push(lobe(Math.cos(a) * 0.12, y, Math.sin(a) * 0.11, 0.16, 0.17, 0.15, 1, 10.1 + i * 1.22, 0.94 + 0.05 * (i % 2)));
    }
  } else if (species === 4) {
    lobes.push(lobe(0, 0.58, 0, 0.3, 0.15, 0.28, 1, 11.2, 1.0));
    for (let i = 0; i < 6; i++) {
      const a = i * gold + 0.15;
      lobes.push(lobe(Math.cos(a) * 0.24, 0.5 + (i % 2) * 0.08, Math.sin(a) * 0.22, 0.18, 0.115, 0.17, 1, 12.4 + i * 1.17, 0.93 + 0.06 * (i % 3)));
    }
  } else if (species === 6) {
    lobes.push(lobe(0, 0.46, 0, 0.34, 0.31, 0.33, 1, 13.5, 1.0));
    for (let i = 0; i < 4; i++) {
      const a = i * gold + 0.5;
      lobes.push(lobe(Math.cos(a) * 0.2, 0.4 + (i % 2) * 0.14, Math.sin(a) * 0.19, 0.22, 0.2, 0.21, 1, 14.6 + i * 1.31, 0.94 + 0.05 * (i % 2)));
    }
  } else if (species === 7) {
    lobes.push(lobe(0, 0.62, 0, 0.25, 0.18, 0.23, 1, 16.3, 1.0));
    for (let i = 0; i < 4; i++) {
      const a = i * gold + 0.8;
      lobes.push(lobe(Math.cos(a) * 0.23, 0.53 + (i % 2) * 0.12, Math.sin(a) * 0.2, 0.16, 0.13, 0.15, 1, 17.2 + i * 1.43, 0.92 + 0.06 * (i % 2)));
    }
  } else if (species === 8) {
    for (let i = 0; i < 6; i++) {
      const t = i / 5;
      const w = 0.26 - t * 0.15;
      lobes.push(lobe(Math.sin(i * 1.7) * 0.015, 0.36 + t * 0.56, Math.cos(i * 1.3) * 0.015, w, 0.105, w * 0.94, 1, 18.4 + i * 1.21, 0.93 + 0.06 * (i % 2)));
    }
  }
  if ([0, 1, 2, 3, 4, 6, 7, 8].includes(species)) {
    for (let i = 0; i < 6; i++) {
      const a = i * gold + species * 0.7;
      const rad = 0.3 + (i % 2) * 0.06;
      const y = 0.45 + (i % 3) * 0.12;
      const size = 0.09 + (i % 3) * 0.02;
      lobes.push(lobe(
        Math.cos(a) * rad,
        y,
        Math.sin(a) * rad * 0.94,
        size * 1.15,
        size,
        size * 1.08,
        0,
        30 + species * 3.1 + i * 1.7,
        0.95 + 0.05 * (i % 2),
      ));
    }
  }
  return lobes;
}

function buildPalm(three: ThreeNS, look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  const low = srgbColor(three, look.barkLow);
  const mid = srgbColor(three, look.barkMid);
  const high = srgbColor(three, look.barkHigh);
  const p0: [number, number, number] = [0, 0, 0];
  const p1: [number, number, number] = [0.014, 0.28, 0.01];
  const p2: [number, number, number] = [-0.008, 0.58, 0.012];
  const p3: [number, number, number] = [0, 0.82, 0];
  appendFrustum(trunkAcc, p0, p1, 0.048, 0.036, 6, low, mid);
  appendFrustum(trunkAcc, p1, p2, 0.036, 0.028, 6, mid, mid);
  appendFrustum(trunkAcc, p2, p3, 0.028, 0.022, 6, mid, high);

  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  appendLobes(crownAcc, [lobe(0, 0.86, 0, 0.075, 0.065, 0.075, 1, 1.9, 0.95)], look);
  const pal = linearPalette(look.palette);
  const fronds = 12;
  for (let f = 0; f < fronds; f++) {
    const angle = (f / fronds) * Math.PI * 2 + 0.17;
    const dirX = Math.cos(angle);
    const dirZ = Math.sin(angle);
    const sideX = -dirZ;
    const sideZ = dirX;
    const segs = [
      { r: 0.0, y: 0.82, w: 0.025 },
      { r: 0.17, y: 1.03, w: 0.095 },
      { r: 0.34, y: 0.95, w: 0.085 },
      { r: 0.49, y: 0.72, w: 0.012 },
    ];
    const shade = 0.94 + 0.1 * ((f * 0.37) % 1);
    const baseIdx = crownAcc.pos.length / 3;
    for (let s = 0; s < segs.length; s++) {
      const seg = segs[s];
      const cx = dirX * seg.r;
      const cz = dirZ * seg.r;
      const t = clamp01((seg.y - 0.68) / 0.38);
      const col: [number, number, number] = t < 0.5
        ? [pal.low[0] + (pal.mid[0] - pal.low[0]) * t * 2, pal.low[1] + (pal.mid[1] - pal.low[1]) * t * 2, pal.low[2] + (pal.mid[2] - pal.low[2]) * t * 2]
        : [pal.mid[0] + (pal.high[0] - pal.mid[0]) * (t - 0.5) * 2, pal.mid[1] + (pal.high[1] - pal.mid[1]) * (t - 0.5) * 2, pal.mid[2] + (pal.high[2] - pal.mid[2]) * (t - 0.5) * 2];
      const thick = 0.018;
      // 4 vertices per cross-section: left, right (top) and left, right (bottom offset)
      const xs = [cx - sideX * seg.w, cx + sideX * seg.w, cx - sideX * seg.w * 0.85, cx + sideX * seg.w * 0.85];
      const zs = [cz - sideZ * seg.w, cz + sideZ * seg.w, cz - sideZ * seg.w * 0.85, cz + sideZ * seg.w * 0.85];
      const ys = [seg.y, seg.y, seg.y - thick, seg.y - thick];
      for (let k = 0; k < 4; k++) {
        crownAcc.pos.push(xs[k], ys[k], zs[k]);
        crownAcc.col.push(clamp01(col[0] * shade), clamp01(col[1] * shade), clamp01(col[2] * shade));
        const ny = k < 2 ? 0.86 : -0.86;
        crownAcc.norm.push(dirX * 0.3, ny, dirZ * 0.3);
      }
    }
    for (let s = 0; s < segs.length - 1; s++) {
      const a = baseIdx + s * 4;
      const b = baseIdx + (s + 1) * 4;
      // top (0,1), bottom (2,3)
      crownAcc.idx.push(a, b, a + 1, a + 1, b, b + 1);
      crownAcc.idx.push(a + 2, a + 3, b + 2, a + 3, b + 3, b + 2);
    }
  }
  for (let i = 0; i < crownAcc.norm.length; i += 3) {
    const l = Math.hypot(crownAcc.norm[i], crownAcc.norm[i + 1], crownAcc.norm[i + 2]) || 1;
    crownAcc.norm[i] /= l;
    crownAcc.norm[i + 1] /= l;
    crownAcc.norm[i + 2] /= l;
  }
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

function appendColumn(
  acc: TrunkAcc,
  points: Array<[number, number, number]>,
  radii: number[],
  sides: number,
  low: Color,
  mid: Color,
  high: Color,
): void {
  for (let i = 0; i < points.length - 1; i++) {
    const t = i / Math.max(1, points.length - 2);
    const cA = t < 0.5 ? (i === 0 ? low : mid) : mid;
    const cB = i + 1 === points.length - 1 ? high : mid;
    appendFrustum(acc, points[i], points[i + 1], radii[i], radii[i + 1], sides, cA, cB);
  }
}

function buildCactus(three: ThreeNS, _look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const low = srgbColor(three, '#48695b');
  const mid = srgbColor(three, '#5f8470');
  const high = srgbColor(three, '#8caa96');
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  appendFrustum(trunkAcc, [0, 0, 0], [0, 0.06, 0], 0.14, 0.12, 8, low, mid);
  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  // Tallo principal con ligera curvatura, 6 tramos de 10 lados.
  const mainPts: Array<[number, number, number]> = [];
  const mainRad: number[] = [];
  for (let i = 0; i <= 6; i++) {
    const t = i / 6;
    mainPts.push([Math.sin(t * 2.4) * 0.03, 0.05 + t * 0.88, Math.cos(t * 1.9) * 0.025]);
    mainRad.push(t < 0.75 ? 0.11 - t * 0.02 : Math.max(0.02, 0.08 * (1 - (t - 0.75) / 0.25) + 0.015));
  }
  appendColumn(crownAcc, mainPts, mainRad, 10, low, mid, high);
  // Dos brazos cortos y redondeados.
  const arms: Array<{ side: number; y: number }> = [
    { side: -1, y: 0.42 },
    { side: 1, y: 0.56 },
  ];
  for (const arm of arms) {
    const x0 = arm.side * 0.08;
    const x1 = arm.side * 0.28;
    const pts: Array<[number, number, number]> = [
      [x0, arm.y, 0],
      [x1, arm.y + 0.08, 0],
      [x1, arm.y + 0.3, 0],
      [x1 - arm.side * 0.02, arm.y + 0.42, 0],
    ];
    appendColumn(crownAcc, pts, [0.07, 0.065, 0.06, 0.02], 8, low, mid, high);
  }
  // Tercer brazo con punta rosa al ras (sin esferas).
  const pinkTip = srgbColor(three, '#d98ca8');
  appendColumn(crownAcc, [[0.0, 0.26, 0.0], [0.2, 0.32, 0.05], [0.2, 0.5, 0.06], [0.18, 0.62, 0.06]], [0.06, 0.055, 0.045, 0.016], 8, low, mid, pinkTip);
  // Normales planas unitarias para los tallos (las columnas ya traen normales suaves).
  for (let i = 0; i < crownAcc.norm.length; i += 3) {
    if (crownAcc.norm[i] === 0 && crownAcc.norm[i + 1] === 0 && crownAcc.norm[i + 2] === 0) {
      crownAcc.norm[i] = 0; crownAcc.norm[i + 1] = 1; crownAcc.norm[i + 2] = 0;
    }
  }
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

function appendTaperedLeaf(
  acc: CrownAcc,
  sideX: number,
  sideZ: number,
  dirX: number,
  dirZ: number,
  r: number[],
  ys: number[],
  ws: number[],
  shades: [number, number, number],
  low: [number, number, number],
  mid: [number, number, number],
  high: [number, number, number],
): void {
  const segs = r.length;
  const base = acc.pos.length / 3;
  for (let s = 0; s < segs; s++) {
    const cx = dirX * r[s];
    const cz = dirZ * r[s];
    const t = s / (segs - 1);
    const col: [number, number, number] = t < 0.5
      ? [low[0] + (mid[0] - low[0]) * t * 2, low[1] + (mid[1] - low[1]) * t * 2, low[2] + (mid[2] - low[2]) * t * 2]
      : [mid[0] + (high[0] - mid[0]) * (t - 0.5) * 2, mid[1] + (high[1] - mid[1]) * (t - 0.5) * 2, mid[2] + (high[2] - mid[2]) * (t - 0.5) * 2];
    const shade = shades[s % 3];
    acc.pos.push(cx - sideX * ws[s], ys[s], cz - sideZ * ws[s]);
    acc.pos.push(cx + sideX * ws[s], ys[s], cz + sideZ * ws[s]);
    acc.pos.push(cx - sideX * ws[s], ys[s] - 0.03, cz - sideZ * ws[s]);
    acc.pos.push(cx + sideX * ws[s], ys[s] - 0.03, cz + sideZ * ws[s]);
    for (let k = 0; k < 4; k++) {
      acc.col.push(clamp01(col[0] * shade), clamp01(col[1] * shade), clamp01(col[2] * shade));
      const ny = k < 2 ? 0.78 : -0.78;
      const nl = Math.hypot(dirX * 0.4, ny, dirZ * 0.4) || 1;
      acc.norm.push((dirX * 0.4) / nl, ny / nl, (dirZ * 0.4) / nl);
    }
  }
  for (let s = 0; s < segs - 1; s++) {
    const a = base + s * 4;
    const b = base + (s + 1) * 4;
    acc.idx.push(a, b, a + 1, a + 1, b, b + 1);
    acc.idx.push(a + 2, a + 3, b + 2, a + 3, b + 3, b + 2);
  }
}

function buildAgave(three: ThreeNS, look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const pal = linearPalette(look.palette);
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  const low = srgbColor(three, '#4f7068');
  const mid = srgbColor(three, '#6e9385');
  appendFrustum(trunkAcc, [0, 0, 0], [0, 0.08, 0], 0.16, 0.11, 10, low, mid);
  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  appendLobes(crownAcc, [lobe(0, 0.24, 0, 0.11, 0.1, 0.11, 1, 51.2, 0.95)], look);
  const leafCount = 20;
  for (let i = 0; i < leafCount; i++) {
    const outer = i < 12;
    const idx = outer ? i : i - 12;
    const count = outer ? 12 : 8;
    const angle = (idx / count) * Math.PI * 2 + (outer ? 0.12 : 0.5);
    const dirX = Math.cos(angle);
    const dirZ = Math.sin(angle);
    const sideX = -dirZ;
    const sideZ = dirX;
    const spread = outer ? 0.47 : 0.27;
    const ys = outer ? [0.16, 0.28, 0.36] : [0.2, 0.42, 0.66];
    const rs = [0.06, spread * 0.55, spread];
    const ws = outer ? [0.055, 0.06, 0.012] : [0.05, 0.052, 0.012];
    const shade = 0.92 + 0.12 * ((i * 0.29) % 1);
    appendTaperedLeaf(crownAcc, sideX, sideZ, dirX, dirZ, rs, ys, ws, [shade, shade, shade], pal.low, pal.mid, pal.high);
  }
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

function buildOrgano(three: ThreeNS, look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const low = srgbColor(three, look.palette.low);
  const mid = srgbColor(three, look.palette.mid);
  const high = srgbColor(three, look.palette.high);
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  appendFrustum(trunkAcc, [0, 0, 0], [0, 0.045, 0], 0.13, 0.1, 6, low, mid);
  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  // 8 columnas verticales tipo órgano (postes de 4 a 8 m), sin esferas.
  const stems: Array<[number, number, number, number]> = [
    [0.0, 0.0, 0.98, 0.082], [0.21, 0.1, 0.84, 0.07], [-0.2, 0.12, 0.76, 0.068],
    [0.08, -0.22, 0.9, 0.072], [-0.15, -0.19, 0.7, 0.065], [0.28, -0.09, 0.64, 0.063],
    [-0.29, -0.03, 0.6, 0.063], [0.03, 0.27, 0.72, 0.066],
  ];
  for (const [sx, sz, top, rad] of stems) {
    const pts: Array<[number, number, number]> = [
      [sx, 0.01, sz],
      [sx + sx * 0.08, top * 0.36, sz + sz * 0.08],
      [sx + sx * 0.04, top * 0.72, sz + sz * 0.04],
      [sx, top, sz],
    ];
    appendColumn(crownAcc, pts, [rad, rad * 0.96, rad * 0.9, 0.014], 6, low, mid, high);
  }
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

function buildNopal(three: ThreeNS, look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const low = srgbColor(three, look.palette.low);
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  appendFrustum(trunkAcc, [0, 0, 0], [0, 0.055, 0], 0.12, 0.085, 6, srgbColor(three, look.barkMid), low);
  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  // 13 paletas carnosas (ico detalle 0 = 20 triángulos cada una).
  const pads: Array<[number, number, number, number, number, number, number]> = [
    [0, 0.24, 0, 0.20, 0.22, 0.09, 0.96],
    [0.17, 0.34, 0.03, 0.16, 0.19, 0.08, 1.0],
    [-0.17, 0.33, -0.02, 0.16, 0.19, 0.08, 0.95],
    [0.06, 0.52, 0.06, 0.18, 0.21, 0.085, 1.03],
    [-0.1, 0.58, -0.04, 0.17, 0.2, 0.08, 0.98],
    [0.25, 0.55, -0.03, 0.14, 0.17, 0.075, 1.01],
    [-0.24, 0.55, 0.03, 0.14, 0.16, 0.075, 0.94],
    [0.0, 0.78, 0.02, 0.16, 0.18, 0.08, 1.04],
    [0.18, 0.78, -0.02, 0.12, 0.14, 0.07, 0.99],
    [-0.16, 0.76, 0.03, 0.12, 0.14, 0.07, 1.0],
    [0.06, 0.42, -0.12, 0.13, 0.15, 0.07, 0.94],
    [-0.08, 0.5, 0.13, 0.13, 0.15, 0.07, 0.97],
    [0.0, 0.16, 0.06, 0.12, 0.12, 0.065, 0.9],
  ];
  appendLobes(crownAcc, pads.map(([x, y, z, rx, ry, rz, shade], i) => lobe(x, y, z, rx, ry, rz, 0, 71.3 + i * 1.37, shade)), look);
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

function buildCandelabro(three: ThreeNS, look: SpeciesLook): { crown: BufferGeometry; trunk: BufferGeometry } {
  const low = srgbColor(three, look.palette.low);
  const mid = srgbColor(three, look.palette.mid);
  const high = srgbColor(three, look.palette.high);
  const trunkAcc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  appendFrustum(trunkAcc, [0, 0, 0], [0, 0.05, 0], 0.12, 0.095, 6, low, mid);
  const crownAcc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  // Tronco central y seis brazos candelabro.
  appendColumn(crownAcc, [[0, 0.04, 0], [0.02, 0.3, 0.01], [-0.015, 0.58, 0.02], [0.01, 0.82, 0], [0, 0.98, 0]], [0.095, 0.085, 0.075, 0.06, 0.022], 8, low, mid, high);
  for (let a = 0; a < 6; a++) {
    const ang = (a / 6) * Math.PI * 2 + 0.35;
    const dx = Math.cos(ang);
    const dz = Math.sin(ang);
    const baseY = 0.28 + (a % 3) * 0.11;
    const reach = 0.22 + (a % 2) * 0.06;
    const pts: Array<[number, number, number]> = [
      [dx * 0.045, baseY, dz * 0.045],
      [dx * reach, baseY + 0.09, dz * reach],
      [dx * reach, baseY + 0.31, dz * reach],
      [dx * reach * 0.92, baseY + 0.46, dz * reach * 0.92],
    ];
    appendColumn(crownAcc, pts, [0.062, 0.058, 0.052, 0.016], 8, low, mid, high);
  }
  return { crown: toGeometry(crownAcc, three), trunk: toGeometry(trunkAcc, three) };
}

/** Arbustos de ladera: 40 triángulos o menos por malla. */
export function buildShrubGeometry(kind: number, three: ThreeNS): BufferGeometry {
  const k = ((Math.trunc(kind) % SHRUB_SPECIES_COUNT) + SHRUB_SPECIES_COUNT) % SHRUB_SPECIES_COUNT;
  const look = SHRUB_LOOKS[k];
  const acc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  // Una sola nube deformada por especie (20 triángulos; el tope es 40).
  const specs: LobeSpec[] = k === 0
    ? [lobe(0, 0.44, 0, 0.46, 0.36, 0.42, 0, 81.2 + k * 2.1, 1.0)]
    : k === 1
      ? [lobe(0, 0.48, 0, 0.43, 0.33, 0.41, 0, 81.2 + k * 2.1, 1.0)]
      : [lobe(0, 0.43, 0, 0.48, 0.37, 0.45, 0, 81.2 + k * 2.1, 1.0)];
  appendLobes(acc, specs, look);
  return toGeometry(acc, three);
}

function buildCrownGeometry(species: number, three: ThreeNS): BufferGeometry {
  const look = SPECIES_LOOK[species];
  if (species === 5) return buildPalm(three, look).crown;
  if (species === 9) return buildCactus(three, look).crown;
  if (species === 10) return buildAgave(three, look).crown;
  if (species === 11) return buildOrgano(three, look).crown;
  if (species === 12) return buildNopal(three, look).crown;
  if (species === 13) return buildCandelabro(three, look).crown;
  const acc: CrownAcc = { pos: [], norm: [], col: [], idx: [] };
  appendLobes(acc, broadleafLobes(species), look);
  return toGeometry(acc, three);
}

function buildTrunkGeometry(species: number, three: ThreeNS): BufferGeometry {
  const look = SPECIES_LOOK[species];
  if (species === 5) return buildPalm(three, look).trunk;
  if (species === 9) return buildCactus(three, look).trunk;
  if (species === 10) return buildAgave(three, look).trunk;
  if (species === 11) return buildOrgano(three, look).trunk;
  if (species === 12) return buildNopal(three, look).trunk;
  if (species === 13) return buildCandelabro(three, look).trunk;
  const acc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  return buildLeafGeometry(acc, three, look, look.trunkHeight, look.trunkRadius, TREE_SPECIES[species].branchCount, look.branchReach);
}

export function buildTreeVariantGeometry(variant: number, three: ThreeNS): VariantGeometry {
  const v = ((Math.trunc(variant) % TREE_VARIANT_COUNT) + TREE_VARIANT_COUNT) % TREE_VARIANT_COUNT;
  const crown = buildCrownGeometry(v, three);
  const trunk = buildTrunkGeometry(v, three);
  const crownTriangles = (crown.getIndex()?.count ?? 0) / 3;
  const trunkTriangles = (trunk.getIndex()?.count ?? 0) / 3;
  return {
    variant: v,
    trunk,
    crown,
    trunkTriangles,
    crownTriangles,
    triangles: trunkTriangles + crownTriangles,
  };
}

/** Versión económica para árboles lejanos: 60-90 triángulos por especie. */
export function buildTreeLodGeometry(species: number, three: ThreeNS): LodGeometry {
  const v = ((Math.trunc(species) % TREE_VARIANT_COUNT) + TREE_VARIANT_COUNT) % TREE_VARIANT_COUNT;
  const look = SPECIES_LOOK[v];
  const acc: TrunkAcc = { pos: [], norm: [], col: [], idx: [] };
  const pal = look.palette;
  const barkLow = srgbColor(three, look.barkLow);
  const barkHigh = srgbColor(three, look.barkHigh);
  const palLow = srgbColor(three, pal.low);
  const palMid = srgbColor(three, pal.mid);
  const palHigh = srgbColor(three, pal.high);
  const flower = srgbColor(three, pal.flower);
  const ico = makeIco(0);
  const pushLobe = (x: number, y: number, z: number, rx: number, ry: number, rz: number, shadeRaw: number, flowerTop: boolean) => {
    const shade = shadeRaw < 1 ? 1 - (1 - shadeRaw) * 0.4 : shadeRaw;
    const offset = acc.pos.length / 3;
    for (const [dx, dy, dz] of ico.verts) {
      const px = x + dx * rx;
      const py = y + dy * ry;
      const pz = z + dz * rz;
      acc.pos.push(px, py, pz);
      const nl = Math.hypot(dx / rx, dy / ry, dz / rz) || 1;
      acc.norm.push(dx / rx / nl, dy / ry / nl, dz / rz / nl);
      const t = clamp01((py - (y - ry)) / Math.max(1e-5, 2 * ry));
      const base = t < 0.5 ? palLow.clone().lerp(palMid, t * 2) : palMid.clone().lerp(palHigh, (t - 0.5) * 2);
      const vh = hash32(Math.round(px * 613) ^ Math.round(pz * 977) ^ Math.round(py * 389));
      if (flowerTop && t > 0.55 && vh % 100 < 34) base.lerp(flower, 0.7);
      const mott = 0.94 + 0.14 * (((vh >>> 8) & 255) / 256);
      acc.col.push(clamp01(base.r * shade * mott), clamp01(base.g * shade * mott), clamp01(base.b * shade * mott));
    }
    for (const [a, b, c] of ico.faces) acc.idx.push(offset + a, offset + b, offset + c);
  };
  const pushTrunk = (top: number, radius: number) => {
    appendFrustum(acc, [0, 0, 0], [0, top, 0], radius, radius * 0.45, 6, barkLow, barkHigh);
  };
  if (v === 5) {
    // Palma lejana: tronco + 6 frondas de 8 triángulos + cogollo.
    pushTrunk(0.82, 0.04);
    for (let f = 0; f < 6; f++) {
      const a = (f / 6) * Math.PI * 2;
      const dx = Math.cos(a);
      const dz = Math.sin(a);
      const sx = -dz;
      const sz = dx;
      const base = acc.pos.length / 3;
      const pts: Array<[number, number, number]> = [
        [0, 0.8, 0],
        [dx * 0.26, 0.98, dz * 0.26],
        [dx * 0.5, 0.72, dz * 0.5],
      ];
      for (let s = 0; s < 3; s++) {
        const w = s === 1 ? 0.08 : 0.015;
        const [px, py, pz] = pts[s];
        for (const side of [-1, 1]) {
          acc.pos.push(px + sx * w * side, py - (side < 0 ? 0.018 : 0), pz + sz * w * side);
          const col = s === 2 ? palHigh : s === 1 ? palMid : palLow;
          acc.col.push(col.r, col.g, col.b);
          const nx = dx * 0.3;
          const ny = side < 0 ? -0.85 : 0.85;
          const nz = dz * 0.3;
          const nl = Math.hypot(nx, ny, nz);
          acc.norm.push(nx / nl, ny / nl, nz / nl);
        }
      }
      acc.idx.push(base, base + 2, base + 1, base + 1, base + 2, base + 3);
      acc.idx.push(base + 2, base + 4, base + 3, base + 3, base + 4, base + 5);
      acc.idx.push(base + 4, base + 6, base + 5, base + 5, base + 6, base + 7);
    }
    pushLobe(0, 0.8, 0, 0.07, 0.06, 0.07, 1, false);
  } else if (v === 9) {
    pushTrunk(0.06, 0.1);
    pushLobe(0, 0.34, 0, 0.11, 0.32, 0.11, 0.98, false);
    pushLobe(0.02, 0.7, 0, 0.095, 0.3, 0.095, 1.03, true);
    pushLobe(-0.24, 0.46, 0, 0.06, 0.16, 0.06, 0.94, false);
  } else if (v === 10) {
    pushTrunk(0.06, 0.1);
    pushLobe(0, 0.25, 0, 0.3, 0.2, 0.3, 0.95, false);
    pushLobe(0.18, 0.34, 0.06, 0.2, 0.16, 0.2, 1.02, false);
    pushLobe(-0.17, 0.32, -0.05, 0.2, 0.16, 0.2, 1.0, false);
  } else if (v === 11) {
    pushLobe(0, 0.52, 0, 0.075, 0.48, 0.075, 0.98, false);
    pushLobe(0.09, 0.36, 0.03, 0.06, 0.36, 0.06, 1.0, false);
    pushLobe(-0.09, 0.4, -0.03, 0.06, 0.38, 0.06, 0.95, false);
    pushLobe(0.15, 0.3, -0.05, 0.05, 0.3, 0.05, 0.97, false);
  } else if (v === 12) {
    pushTrunk(0.05, 0.08);
    pushLobe(0, 0.35, 0, 0.3, 0.26, 0.2, 1, false);
    pushLobe(0.18, 0.6, 0, 0.2, 0.22, 0.16, 0.97, false);
    pushLobe(-0.18, 0.55, 0.05, 0.18, 0.2, 0.15, 0.95, false);
  } else if (v === 13) {
    pushTrunk(0.04, 0.09);
    pushLobe(0, 0.42, 0, 0.11, 0.36, 0.11, 0.98, false);
    pushLobe(0.28, 0.5, 0, 0.08, 0.22, 0.08, 1.0, false);
    pushLobe(-0.25, 0.55, 0.05, 0.08, 0.2, 0.08, 0.95, false);
  } else {
    const crownSpecs: Record<number, Array<[number, number, number, number, number, number, number, boolean]>> = {
      0: [[0, 0.63, 0, 0.36, 0.29, 0.35, 1, false], [0.2, 0.53, 0.12, 0.2, 0.19, 0.2, 0.94, false], [-0.2, 0.56, -0.1, 0.21, 0.19, 0.2, 0.97, false]],
      1: [[0, 0.58, 0, 0.4, 0.19, 0.36, 1, true], [0.2, 0.52, 0.15, 0.2, 0.14, 0.18, 0.95, true], [-0.2, 0.55, -0.13, 0.21, 0.14, 0.19, 0.97, true]],
      2: [[0, 0.68, 0, 0.31, 0.25, 0.29, 1, true], [0.18, 0.6, 0.1, 0.19, 0.18, 0.18, 0.95, true], [-0.16, 0.63, -0.11, 0.2, 0.17, 0.19, 0.98, true]],
      3: [[0, 0.64, 0, 0.19, 0.27, 0.18, 1, false], [0, 0.43, 0, 0.16, 0.17, 0.15, 0.94, false], [0, 0.84, 0, 0.14, 0.15, 0.13, 1.04, false]],
      4: [[0, 0.58, 0, 0.38, 0.17, 0.36, 1, false], [0.25, 0.52, 0.15, 0.2, 0.12, 0.19, 0.95, false], [-0.24, 0.55, -0.14, 0.2, 0.12, 0.2, 0.98, false]],
      6: [[0, 0.47, 0, 0.38, 0.33, 0.36, 1, true], [0.2, 0.42, 0.14, 0.22, 0.21, 0.21, 0.95, true], [-0.19, 0.48, -0.13, 0.23, 0.2, 0.22, 0.98, true]],
      7: [[0, 0.62, 0, 0.3, 0.2, 0.27, 1, false], [0.24, 0.54, 0.12, 0.17, 0.14, 0.16, 0.93, false], [-0.22, 0.57, -0.1, 0.17, 0.13, 0.17, 0.97, false]],
      8: [[0, 0.52, 0, 0.24, 0.17, 0.22, 0.97, false], [0, 0.72, 0, 0.17, 0.16, 0.16, 1.0, false], [0, 0.9, 0, 0.11, 0.13, 0.11, 1.04, false]],
    };
    const specs = crownSpecs[v] ?? crownSpecs[0];
    for (const [x, y, z, rx, ry, rz, shade, fl] of specs) pushLobe(x, y, z, rx, ry, rz, shade, fl);
    pushTrunk(look.trunkHeight, look.trunkRadius);
  }
  const geometry = toGeometry(acc, three);
  return { variant: v, geometry, triangles: acc.idx.length / 3 };
}

/** Disco con alfa radial en colores de vértice (RGBA): opaco al centro, transparente en el borde. */
export function buildShadowGeometry(three: ThreeNS): BufferGeometry {
  const segments = 20;
  const pos: number[] = [];
  const col: number[] = [];
  const idx: number[] = [];
  const y = 0.025;
  const shade = 0.05;

  pos.push(0, y, 0);
  col.push(shade, shade * 0.85, shade * 0.7, SHADOW_ALPHA_CENTER);

  const rings = [
    { radius: 0.45, alpha: SHADOW_ALPHA_CENTER * 0.62 },
    { radius: 1, alpha: 0 },
  ];
  for (const ring of rings) {
    for (let s = 0; s < segments; s++) {
      const angle = (s / segments) * Math.PI * 2;
      pos.push(Math.cos(angle) * ring.radius, y, Math.sin(angle) * ring.radius);
      col.push(shade, shade * 0.85, shade * 0.7, ring.alpha);
    }
  }

  const ring0 = 1;
  const ring1 = 1 + segments;
  for (let s = 0; s < segments; s++) {
    const next = (s + 1) % segments;
    idx.push(0, ring0 + next, ring0 + s);
    idx.push(ring0 + s, ring0 + next, ring1 + s);
    idx.push(ring1 + s, ring0 + next, ring1 + next);
  }

  const geometry = new three.BufferGeometry();
  geometry.setAttribute('position', new three.Float32BufferAttribute(pos, 3));
  geometry.setAttribute('color', new three.Float32BufferAttribute(col, 4));
  geometry.setIndex(idx);
  geometry.computeBoundingSphere();
  return geometry;
}
