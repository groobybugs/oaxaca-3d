// Nada que se apoye en el suelo puede quedar sobre el asfalto. La revisión completa, con edificios,
// está en pipeline/check_placement.py; aquí se usa vida/, cuya geometría está simplificada a 0.85 m.
import { describe, expect, it } from 'vitest';
import { ASPHALT_WIDTH_M } from '../src/streets';
import {
  VEGETATION_ORIGIN,
  decodeTreeZone,
  parseTreeManifest,
  writeLngLatFromLocalMeters,
} from '../src/treeGeometry';
import {
  distancePointToPolyline,
  isVehicleClass,
  lngLatToLocalMeters,
  mergeVidaZones,
  type VidaZone,
  type VidaZones,
} from '../src/trafficMath';

// @ts-expect-error node:fs sin tipos en este proyecto; solo se usa en pruebas
const fs = (await import('node:fs')) as unknown as { readFileSync: (p: URL) => Uint8Array };
const load = (name: string): unknown =>
  JSON.parse(new TextDecoder().decode(fs.readFileSync(new URL(`../public/data/${name}`, import.meta.url))));

const index = load('vida/zonas.json') as VidaZones;
const network = mergeVidaZones(index, index.zones.map((key) => load(`vida/${key}.json`) as VidaZone));
const TOLERANCE_M = 1.1;
const streets = network.roads
  .filter((r) => isVehicleClass(r.cls))
  .map((r) => ({
    r,
    half: (r.widthM ?? ASPHALT_WIDTH_M[r.cls] ?? 6) / 2,
    minX: Math.min(...r.xs), maxX: Math.max(...r.xs), minY: Math.min(...r.ys), maxY: Math.max(...r.ys),
  }));

// Rejilla espacial de 200 m para revisar árboles, arbustos y plantas sin recorrer toda la red.
const GRID_CELL_M = 200;
const streetGrid = new Map<string, typeof streets>();
const gridKey = (gx: number, gy: number): string => `${gx},${gy}`;
for (const s of streets) {
  const x0 = s.minX - s.half, x1 = s.maxX + s.half;
  const y0 = s.minY - s.half, y1 = s.maxY + s.half;
  for (let gx = Math.floor(x0 / GRID_CELL_M); gx <= Math.floor(x1 / GRID_CELL_M); gx++) {
    for (let gy = Math.floor(y0 / GRID_CELL_M); gy <= Math.floor(y1 / GRID_CELL_M); gy++) {
      const key = gridKey(gx, gy);
      const arr = streetGrid.get(key);
      if (arr) arr.push(s);
      else streetGrid.set(key, [s]);
    }
  }
}

function onAsphalt(lng: number, lat: number): boolean {
  const [x, y] = lngLatToLocalMeters(lng, lat, network.origin);
  const candidates = streetGrid.get(gridKey(Math.floor(x / GRID_CELL_M), Math.floor(y / GRID_CELL_M)));
  if (!candidates) return false;
  return candidates.some(
    ({ r, half, minX, maxX, minY, maxY }) =>
      x > minX - half && x < maxX + half && y > minY - half && y < maxY + half &&
      distancePointToPolyline(x, y, r.xs, r.ys) < half - TOLERANCE_M,
  );
}

type Row = [string, number, number, ...unknown[]];

const manifest = parseTreeManifest(load('arboles.json'));
if (!manifest) throw new Error('arboles.json inválido');
const treeRows: Row[] = [];
const ll: [number, number] = [0, 0];
for (const key of manifest.zones) {
  const zone = decodeTreeZone(load(`arboles/${key}.json`), key, manifest);
  if (!zone) throw new Error(`zona inválida ${key}`);
  for (let i = 0; i < zone.count; i++) {
    writeLngLatFromLocalMeters(zone.east[i], zone.north[i], VEGETATION_ORIGIN, ll);
    treeRows.push(['tree', ll[0], ll[1]]);
  }
  for (let i = 0; i < zone.shrubCount; i++) {
    writeLngLatFromLocalMeters(zone.shrubEast[i], zone.shrubNorth[i], VEGETATION_ORIGIN, ll);
    treeRows.push(['arbusto', ll[0], ll[1]]);
  }
}
describe('colocación · nada sobre el asfalto', () => {
  it('mobiliario', () => {
    const rows = load('mobiliario.json') as Row[];
    expect(rows.length).toBeGreaterThan(1000);
    expect(rows.filter((r) => onAsphalt(r[1], r[2]))).toEqual([]);
  });

  it('porterías y canastas', () => {
    const rows = (load('canchas.json') as { props: Row[] }).props;
    expect(rows.length).toBeGreaterThan(100);
    expect(rows.filter((r) => onAsphalt(r[1], r[2]))).toEqual([]);
  });

  it('parque', () => {
    const rows = load('parque.json') as Row[];
    expect(rows.length).toBeGreaterThan(100);
    expect(rows.filter((r) => onAsphalt(r[1], r[2]))).toEqual([]);
  });

  it('partidos', () => {
    const rows = (load('partidos.json') as Row[]).filter((r) => !r.includes('stadium'));
    expect(rows.length).toBe(79);
    expect(rows.filter((r) => onAsphalt(r[1], r[2]))).toEqual([]);
  });

  it('árboles, arbustos y plantas', () => {
    expect(treeRows.length).toBeGreaterThan(150);
    expect(treeRows.length).toBeGreaterThan(150000);
    const bad: Row[] = [];
    for (const row of treeRows) {
      if (onAsphalt(row[1], row[2])) bad.push(row);
    }
    expect(bad).toEqual([]);
  });
});
