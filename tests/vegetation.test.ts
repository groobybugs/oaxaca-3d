import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import * as treeModule from '../src/treeGeometry';
import { lngLatToLocalMeters } from '../src/districtGeometry';
import {
  CITY_TREE_SOURCES,
  SHADOW_ALPHA_CENTER,
  SHRUB_SPECIES_BASE,
  SHRUB_SPECIES_COUNT,
  SHRUB_TRIANGLE_MAX,
  SHRUB_ZONE_BYTES,
  TREE_GRID_CELL_CAPACITY,
  TREE_GRID_CELL_M,
  TREE_LOD_TRIANGLE_MAX,
  TREE_LOD_TRIANGLE_MIN,
  TREE_MAX_VISIBLE,
  TREE_NEAR_LOD,
  TREE_ORIGIN_REBASE_M,
  TREE_SELECTION_RADIUS_M,
  TREE_SPECIES,
  TREE_TRIANGLE_MAX,
  TREE_TRIANGLE_MIN,
  TREE_VARIANT_COUNT,
  TREE_VIEW_PADDING_M,
  TREE_ZONE_BYTES,
  VEGETATION_ORIGIN,
  buildShadowGeometry,
  buildShrubGeometry,
  buildTreeLodGeometry,
  buildTreeVariantGeometry,
  createTreeInstanceMatrix,
  decodeTreeZone,
  neededZoneKeys,
  packTreeGridCell,
  parseTreeFeatures,
  parseTreeManifest,
  shouldRebaseLocalOrigin,
  shouldRebaseLocalOriginTo,
  treeGridKeyFromMeters,
  treeHeightMeters,
  treeRotation,
  treeScale,
  treeTint,
  treeVariantIndex,
  unpackTreeGridCell,
  writeLocalMeters,
  type TreeManifest,
} from '../src/treeGeometry';
import {
  ELEVATION_EPSILON,
  TREE_SHRUB_MAX_VISIBLE,
  VEGETATION_LAYER_ID,
  treeSelectionRadiusForZoom,
  VEGETATION_MIN_ZOOM,
  elevationChanged,
  shouldRenderVegetation,
  vegetationActiveFromMap,
  Vegetation3DLayer,
  TREE_RESELECT_MOVING_MS,
} from '../src/vegetation';

// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const fsMod = (await import('node:fs')) as { readFileSync: (p: string | URL) => Uint8Array };

interface RawFeature {
  properties: { kind: string; crown_m?: number; tone?: number; osm_id?: number };
  geometry: { type: string; coordinates: unknown };
}

const rawPlaza = JSON.parse(
  new TextDecoder().decode(
    fsMod.readFileSync(new URL('../public/data/plaza.geojson', import.meta.url)),
  ),
) as { features: RawFeature[] };
const rawTrees = rawPlaza.features.filter((f) => f.properties.kind === 'tree');
const trees = parseTreeFeatures(rawPlaza);

const manifestRaw = JSON.parse(
  new TextDecoder().decode(
    fsMod.readFileSync(new URL('../public/data/arboles.json', import.meta.url)),
  ),
) as unknown;
const manifest = parseTreeManifest(manifestRaw);

interface EncodedRow {
  dx: number;
  dy: number;
  h: number;
  c: number;
  sp: number;
  src: number;
}

function encodeZone(rows: EncodedRow[]): { n: number; t: string } {
  const bytes: number[] = [];
  for (const row of rows) {
    const val =
      row.dx +
      row.dy * 2 ** 11 +
      row.h * 2 ** 22 +
      row.c * 2 ** 29 +
      row.sp * 2 ** 34 +
      row.src * 2 ** 39;
    for (let i = 0; i < TREE_ZONE_BYTES; i++) bytes.push(Math.floor(val / 2 ** (8 * i)) & 0xff);
  }
  return { n: rows.length, t: btoa(String.fromCharCode(...bytes)) };
}

const fixtureManifest: TreeManifest = {
  origin: [VEGETATION_ORIGIN[0], VEGETATION_ORIGIN[1]],
  zoneM: 1000,
  precisionM: 0.5,
  bytesPerTree: TREE_ZONE_BYTES,
  bytesPerShrub: SHRUB_ZONE_BYTES,
  shrubSpeciesBase: SHRUB_SPECIES_BASE,
  species: TREE_SPECIES.map((s) => s.name),
  sources: [...CITY_TREE_SOURCES],
  zones: ['-1_0', '0_0', '1_0'],
  plaza: {},
  counts: { total: 0, trees: 0, shrubs: 0, bySource: {}, bySpecies: {} },
};

interface EncodedShrubRow {
  dx: number;
  dy: number;
  h: number;
  c: number;
  sp: number;
}

function encodeShrubZone(rows: EncodedShrubRow[]): { sn: number; s: string } {
  const bytes: number[] = [];
  for (const row of rows) {
    const val = row.dx + row.dy * 2 ** 11 + row.h * 2 ** 22 + row.c * 2 ** 26 + row.sp * 2 ** 31;
    for (let i = 0; i < SHRUB_ZONE_BYTES; i++) bytes.push(Math.floor(val / 2 ** (8 * i)) & 0xff);
  }
  return { sn: rows.length, s: btoa(String.fromCharCode(...bytes)) };
}

describe('vegetación 3D · datos reales OSM del Zócalo y la Alameda', () => {
  it('usa exactamente los 9 puntos kind=tree de plaza.geojson, sin inventar', () => {
    expect(trees.length).toBe(9);
    expect(trees.length).toBe(rawTrees.length);
    const unique = new Set(trees.map((t) => `${t.lng},${t.lat}`));
    expect(unique.size).toBe(trees.length);
    for (let i = 0; i < trees.length; i++) {
      const coords = rawTrees[i].geometry.coordinates as [number, number];
      expect(trees[i].lng).toBe(coords[0]);
      expect(trees[i].lat).toBe(coords[1]);
      expect(trees[i].osmId).toBe(rawTrees[i].properties.osm_id ?? null);
      expect(trees[i].source).toBe('plaza');
      expect(trees[i].heightM).toBeGreaterThan(0);
    }
  });

  it('aplica los overrides medidos del manifiesto (altura, copa y especie)', () => {
    const override = parseTreeFeatures(
      {
        features: [
          {
            properties: { kind: 'tree', crown_m: 7, tone: 0, osm_id: 42 },
            geometry: { type: 'Point', coordinates: [-96.725, 17.06] },
          },
        ],
      },
      { 42: [11.5, 9.5, 2] },
    );
    expect(override[0].heightM).toBe(11.5);
    expect(override[0].crownM).toBe(9.5);
    expect(override[0].species).toBe(2);
  });

  it('ignora features que no son kind=tree o sin coordenadas válidas', () => {
    const parsed = parseTreeFeatures({
      features: [
        {
          properties: { kind: 'plaza' },
          geometry: { type: 'Point', coordinates: [-98.73, 20.12] },
        },
        {
          properties: { kind: 'tree', crown_m: 10, tone: 0 },
          geometry: { type: 'Point', coordinates: ['x', 20] },
        },
        {
          properties: { kind: 'tree', crown_m: 10, tone: 1 },
          geometry: { type: 'Point', coordinates: [-98.731, 20.127] },
        },
      ],
    });
    expect(parsed.length).toBe(1);
    expect(parsed[0].lng).toBe(-98.731);
  });
});

describe('vegetación 3D · especies y geometría procedural', () => {
  it('define las 17 especies (11 árboles, 3 plantas de jardín y 3 arbustos) con proporción de respaldo', () => {
    expect(TREE_VARIANT_COUNT).toBe(14);
    expect(TREE_SPECIES.length).toBe(17);
    expect(SHRUB_SPECIES_BASE).toBe(14);
    expect(SHRUB_SPECIES_COUNT).toBe(3);
    expect(new Set(TREE_SPECIES.map((s) => s.name)).size).toBe(TREE_SPECIES.length);
    const names = TREE_SPECIES.map((s) => s.name).join('|').toLowerCase();
    for (const required of [
      'laurel', 'jacaranda', 'tulipán', 'fresno', 'huaje', 'coquito',
      'bugambilia', 'ladera', 'cedro', 'cactus', 'agave',
      'órgano', 'nopal', 'candelabro', 'arbusto seco', 'huizache', 'cazahuate',
    ]) {
      expect(names).toContain(required);
    }
    for (const spec of TREE_SPECIES) {
      expect(spec.heightRatio).toBeGreaterThan(0.5);
      expect(spec.heightRatio).toBeLessThan(3);
    }
  });

  it('genera 14 variantes de árbol/planta con 250-900 triángulos, copa densa y tronco', () => {
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const geo = buildTreeVariantGeometry(v, THREE);
      expect(geo.variant).toBe(v);
      expect(geo.triangles).toBeGreaterThanOrEqual(TREE_TRIANGLE_MIN);
      expect(geo.triangles).toBeLessThanOrEqual(TREE_TRIANGLE_MAX);
      expect(geo.triangles).toBeLessThanOrEqual(900);
      expect(geo.crownTriangles).toBeGreaterThan(200);
      expect(geo.trunkTriangles).toBeGreaterThan(0);

      for (const part of [geo.crown, geo.trunk]) {
        const pos = part.getAttribute('position');
        const norm = part.getAttribute('normal');
        const col = part.getAttribute('color');
        expect(pos.count).toBeGreaterThan(0);
        expect(norm.count).toBe(pos.count);
        expect(col.count).toBe(pos.count);
        expect(col.itemSize).toBe(3);
        for (let i = 0; i < pos.count; i++) {
          expect(Number.isFinite(pos.getX(i))).toBe(true);
          expect(Number.isFinite(pos.getY(i))).toBe(true);
          expect(Number.isFinite(pos.getZ(i))).toBe(true);
        }
        for (let i = 0; i < norm.count; i += 11) {
          const length = Math.hypot(norm.getX(i), norm.getY(i), norm.getZ(i));
          expect(length).toBeCloseTo(1, 4);
        }
      }
      geo.crown.dispose();
      geo.trunk.dispose();
    }
  });

  it('normaliza altura a ~1 y copa a ~1 de ancho en todas las especies', () => {
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const geo = buildTreeVariantGeometry(v, THREE);
      const pos = geo.crown.getAttribute('position');
      let minY = Infinity;
      let maxY = -Infinity;
      let maxAbsX = 0;
      let maxAbsZ = 0;
      for (let i = 0; i < pos.count; i++) {
        minY = Math.min(minY, pos.getY(i));
        maxY = Math.max(maxY, pos.getY(i));
        maxAbsX = Math.max(maxAbsX, Math.abs(pos.getX(i)));
        maxAbsZ = Math.max(maxAbsZ, Math.abs(pos.getZ(i)));
      }
      expect(maxY - minY).toBeGreaterThan(0.25);
      expect(maxY).toBeLessThanOrEqual(1.12);
      expect(maxAbsX).toBeLessThanOrEqual(0.65);
      expect(maxAbsZ).toBeLessThanOrEqual(0.65);
      expect(Math.max(maxAbsX, maxAbsZ)).toBeGreaterThanOrEqual(0.25);
      geo.crown.dispose();
      geo.trunk.dispose();
    }
  });

  it('pinta gradiente más oscuro abajo y soleado arriba en copa near y far', () => {
    const avg = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
    const gradient = (positions: THREE.BufferAttribute | THREE.InterleavedBufferAttribute, col: THREE.BufferAttribute | THREE.InterleavedBufferAttribute) => {
      let minY = Infinity;
      let maxY = -Infinity;
      for (let i = 0; i < positions.count; i++) {
        minY = Math.min(minY, positions.getY(i));
        maxY = Math.max(maxY, positions.getY(i));
      }
      const lower: number[] = [];
      const upper: number[] = [];
      for (let i = 0; i < positions.count; i++) {
        const t = (positions.getY(i) - minY) / (maxY - minY);
        const lum = col.getX(i) * 0.2126 + col.getY(i) * 0.7152 + col.getZ(i) * 0.0722;
        if (t <= 0.25) lower.push(lum);
        if (t >= 0.75) upper.push(lum);
      }
      expect(lower.length).toBeGreaterThan(0);
      expect(upper.length).toBeGreaterThan(0);
      expect(avg(lower)).toBeLessThan(avg(upper));
    };
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const near = buildTreeVariantGeometry(v, THREE);
      gradient(near.crown.getAttribute('position'), near.crown.getAttribute('color'));
      near.crown.dispose();
      near.trunk.dispose();
      const far = buildTreeLodGeometry(v, THREE);
      gradient(far.geometry.getAttribute('position'), far.geometry.getAttribute('color'));
      far.geometry.dispose();
    }
  });

  it('ningún color de vértice de copa baja de luminancia relativa 0.10 lineal', () => {
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const near = buildTreeVariantGeometry(v, THREE);
      const far = buildTreeLodGeometry(v, THREE);
      const targets = [
        { col: near.crown.getAttribute('color'), count: near.crown.getAttribute('color').count },
        { col: far.geometry.getAttribute('color'), count: far.geometry.getAttribute('color').count },
      ];
      for (const { col, count } of targets) {
        for (let i = 0; i < count; i++) {
          const lum = col.getX(i) * 0.2126 + col.getY(i) * 0.7152 + col.getZ(i) * 0.0722;
          expect(lum).toBeGreaterThanOrEqual(0.10);
        }
      }
      near.crown.dispose();
      near.trunk.dispose();
      far.geometry.dispose();
    }
  });

  it('normales unitarias finitas y salida determinista en LOD near y far', () => {
    const same = (a: THREE.BufferAttribute | THREE.InterleavedBufferAttribute, b: THREE.BufferAttribute | THREE.InterleavedBufferAttribute) => {
      expect(a.count).toBe(b.count);
      expect(a.itemSize).toBe(b.itemSize);
      for (let i = 0; i < a.count; i++) {
        for (let k = 0; k < a.itemSize; k++) expect(a.getComponent(i, k)).toBe(b.getComponent(i, k));
      }
    };
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const near = buildTreeVariantGeometry(v, THREE);
      const again = buildTreeVariantGeometry(v, THREE);
      const far = buildTreeLodGeometry(v, THREE);
      const farAgain = buildTreeLodGeometry(v, THREE);
      expect(near.triangles).toBe(again.triangles);
      expect(far.triangles).toBe(farAgain.triangles);
      same(near.crown.getAttribute('position'), again.crown.getAttribute('position'));
      same(near.crown.getAttribute('normal'), again.crown.getAttribute('normal'));
      same(near.crown.getAttribute('color'), again.crown.getAttribute('color'));
      same(near.trunk.getAttribute('position'), again.trunk.getAttribute('position'));
      same(far.geometry.getAttribute('position'), farAgain.geometry.getAttribute('position'));
      same(far.geometry.getAttribute('color'), farAgain.geometry.getAttribute('color'));
      const parts = [near.crown, near.trunk, far.geometry];
      for (const part of parts) {
        const norm = part.getAttribute('normal');
        for (let i = 0; i < norm.count; i++) {
          const x = norm.getX(i);
          const y = norm.getY(i);
          const z = norm.getZ(i);
          expect(Number.isFinite(x)).toBe(true);
          expect(Number.isFinite(y)).toBe(true);
          expect(Number.isFinite(z)).toBe(true);
          expect(Math.hypot(x, y, z)).toBeCloseTo(1, 4);
        }
      }
      near.crown.dispose();
      near.trunk.dispose();
      again.crown.dispose();
      again.trunk.dispose();
      far.geometry.dispose();
      farAgain.geometry.dispose();
    }
  });

  it('arbustos de ladera: 3 mallas de 40 triángulos o menos, deterministas y con color', () => {
    for (let k = 0; k < SHRUB_SPECIES_COUNT; k++) {
      const geo = buildShrubGeometry(k, THREE);
      const again = buildShrubGeometry(k, THREE);
      const tris = (geo.getIndex()?.count ?? 0) / 3;
      expect(tris).toBeGreaterThan(0);
      expect(tris).toBeLessThanOrEqual(SHRUB_TRIANGLE_MAX);
      expect(tris).toBeLessThanOrEqual(SHRUB_TRIANGLE_MAX);
      expect(tris).toBeGreaterThanOrEqual(20);
      const pos = geo.getAttribute('position');
      const col = geo.getAttribute('color');
      const norm = geo.getAttribute('normal');
      expect(pos.count).toBeGreaterThan(0);
      expect(col.count).toBe(pos.count);
      expect(norm.count).toBe(pos.count);
      for (let i = 0; i < norm.count; i++) {
        expect(Math.hypot(norm.getX(i), norm.getY(i), norm.getZ(i))).toBeCloseTo(1, 4);
      }
      expect(pos.count).toBe(again.getAttribute('position').count);
      geo.dispose();
      again.dispose();
    }
  });

  it('flores al ras: manchas de color de vértice y mayoría verde en las especies con flor', () => {
    const flowerRatio = (v: number) => {
      const geo = buildTreeVariantGeometry(v, THREE);
      const col = geo.crown.getAttribute('color');
      let colored = 0;
      for (let i = 0; i < col.count; i++) {
        const r = col.getX(i), g = col.getY(i), b = col.getZ(i);
        if (v === 1) { if (b > g * 1.05 && r > g * 0.8) colored += 1; }
        else if (v === 2) { if (r > g * 1.25) colored += 1; }
        else if (v === 6) { if (r > g * 1.2 && b > g * 0.9) colored += 1; }
        else { if (r > g * 1.15) colored += 1; }
      }
      geo.crown.dispose();
      geo.trunk.dispose();
      return colored / col.count;
    };
    for (const v of [1, 2, 6]) {
      const ratio = flowerRatio(v);
      expect(ratio).toBeGreaterThan(0.02);
      expect(ratio).toBeLessThan(0.45);
    }
    expect(flowerRatio(0)).toBe(0);
  });

  it('sombra de contacto con alfa radial RGBA y borde transparente', () => {
    const shadow = buildShadowGeometry(THREE);
    const col = shadow.getAttribute('color');
    expect(col.itemSize).toBe(4);
    expect(col.getW(0)).toBeCloseTo(SHADOW_ALPHA_CENTER, 5);
    let maxRimAlpha = 0;
    let minAlpha = 1;
    for (let i = 1; i < col.count; i++) minAlpha = Math.min(minAlpha, col.getW(i));
    for (let i = col.count - 20; i < col.count; i++) maxRimAlpha = Math.max(maxRimAlpha, col.getW(i));
    expect(maxRimAlpha).toBe(0);
    expect(minAlpha).toBe(0);
    expect(SHADOW_ALPHA_CENTER).toBeGreaterThan(0.2);
  });

  it('variación determinista de rotación y tinte; escala y altura usan medidas', () => {
    for (const tree of trees) {
      expect(treeVariantIndex(tree)).toBe(tree.species);
      expect(treeScale(tree)).toBe(tree.crownM);
      expect(treeHeightMeters(tree)).toBe(tree.heightM);
      expect(treeRotation(tree)).toBeCloseTo(treeRotation(tree), 12);
      expect(treeTint(tree)).toEqual(treeTint(tree));
    }
    const first = trees[0];
    expect(treeRotation(first)).toBeGreaterThanOrEqual(0);
    expect(treeRotation(first)).toBeLessThan(Math.PI * 2);
    const tints = trees.map((tree) => treeTint(tree));
    expect(tints.some((t) => t[0] !== tints[0][0])).toBe(true);
  });
});

describe('vegetación 3D · manifiesto, zonas y decodificación compacta', () => {
  it('decodifica zona de 6 bytes/árbol-planta (fuente recreacion incluida) y 4 bytes/arbusto', () => {
    const zone = {
      ...encodeZone([
        { dx: 100, dy: 200, h: 20, c: 30, sp: 1, src: 3 },
        { dx: 1999, dy: 0, h: 127, c: 31, sp: 13, src: 4 },
      ]),
      ...encodeShrubZone([
        { dx: 10, dy: 20, h: 0, c: 3, sp: 1 },
        { dx: 500, dy: 700, h: 15, c: 31, sp: 2 },
      ]),
    };
    const decoded = decodeTreeZone(zone, '0_0', fixtureManifest);
    expect(decoded).not.toBeNull();
    expect(decoded?.count).toBe(2);
    expect(decoded?.east[0]).toBeCloseTo(50, 9);
    expect(decoded?.north[0]).toBeCloseTo(100, 9);
    expect(decoded?.heightM[0]).toBeCloseTo(10, 6);
    expect(decoded?.crownM[0]).toBeCloseTo(15, 6);
    expect(decoded?.species[0]).toBe(1);
    expect(decoded?.source[0]).toBe(3);
    expect(decoded?.east[1]).toBeCloseTo(999.5, 9);
    expect(decoded?.heightM[1]).toBeCloseTo(63.5, 6);
    expect(decoded?.crownM[1]).toBeCloseTo(15.5, 6);
    expect(decoded?.species[1]).toBe(13);
    expect(decoded?.source[1]).toBe(4);
    expect(decoded?.shrubCount).toBe(2);
    expect(decoded?.shrubEast[0]).toBeCloseTo(5, 9);
    expect(decoded?.shrubNorth[0]).toBeCloseTo(10, 9);
    expect(decoded?.shrubHeightM[0]).toBeCloseTo(1.0, 6);
    expect(decoded?.shrubCrownM[0]).toBeCloseTo(0.9, 6);
    expect(decoded?.shrubSpecies[0]).toBe(SHRUB_SPECIES_BASE + 1);
    expect(decoded?.shrubSource[0]).toBe(5);
    expect(decoded?.shrubHeightM[1]).toBeCloseTo(2.5, 6);
    expect(decoded?.shrubCrownM[1]).toBeCloseTo(9.3, 6);
    expect(decoded?.shrubSpecies[1]).toBe(SHRUB_SPECIES_BASE + 2);

    const negative = decodeTreeZone(encodeZone([{ dx: 10, dy: 20, h: 10, c: 10, sp: 0, src: 1 }]), '-1_0', fixtureManifest);
    expect(negative?.east[0]).toBeCloseTo(-1000 + 5, 9);
    expect(negative?.north[0]).toBeCloseTo(10, 9);

    // Un arbusto corrupto invalida la zona completa.
    const bad = decodeTreeZone({ n: 0, t: '', sn: 1, s: 'AA==' }, '0_0', fixtureManifest);
    expect(bad).toBeNull();
  });

  it('rechaza zonas corruptas y calcula las zonas necesarias alrededor del centro', () => {
    expect(decodeTreeZone({ n: 1, t: 'AA==' }, '0_0', fixtureManifest)).toBeNull();
    expect(decodeTreeZone(null, '0_0', fixtureManifest)).toBeNull();
    expect(decodeTreeZone({ n: 1, t: 'AAAA' }, 'x_y', fixtureManifest)).toBeNull();
    expect(parseTreeManifest(null)).toBeNull();
    expect(parseTreeManifest({ origin: [0, 0], zoneM: 0, precisionM: 0.5 })).toBeNull();
    expect(neededZoneKeys(fixtureManifest, 500, 500, 100)).toEqual(['0_0']);
    expect(neededZoneKeys(fixtureManifest, 999, 500, 100).sort()).toEqual(['0_0', '1_0']);
    expect(neededZoneKeys(fixtureManifest, -1001, 500, 100)).toEqual(['-1_0']);
    expect(neededZoneKeys(fixtureManifest, 5000, 500, 100)).toEqual([]);
  });

  it('publica manifiesto y zonas por bloques de 1000 m con conteos coherentes', () => {
    expect(manifest).not.toBeNull();
    if (!manifest) return;
    expect(manifest.zoneM).toBe(1000);
    expect(manifest.precisionM).toBe(0.5);
    expect(manifest.bytesPerTree).toBe(6);
    expect(manifest.bytesPerShrub).toBe(5);
    expect(manifest.species).toEqual(TREE_SPECIES.map((s) => s.name));
    expect(manifest.sources).toEqual([...CITY_TREE_SOURCES]);
    expect(manifest.zones.length).toBeGreaterThan(20);

    const bySource: Record<string, number> = {};
    const bySpecies: Record<string, number> = {};
    let totalTrees = 0;
    let totalShrubs = 0;
    let flowering = 0;
    const largeTrees: Array<{ x: number; y: number; c: number; h: number }> = [];
    const shrubPts: Array<{ x: number; y: number }> = [];
    const plazaLocal = trees.map((t) => {
      const out: [number, number] = [0, 0];
      writeLocalMeters(t.lng, t.lat, VEGETATION_ORIGIN, out);
      return out;
    });
    for (const key of manifest.zones) {
      const raw = JSON.parse(
        new TextDecoder().decode(
          fsMod.readFileSync(new URL(`../public/data/arboles/${key}.json`, import.meta.url)),
        ),
      ) as unknown;
      const zone = decodeTreeZone(raw, key, manifest);
      expect(zone).not.toBeNull();
      if (!zone) continue;
      totalTrees += zone.count;
      totalShrubs += zone.shrubCount;
      let badValues = 0;
      let nearPlaza = 0;
      for (let i = 0; i < zone.count; i++) {
        const sp = zone.species[i];
        const src = zone.source[i];
        if (sp >= SHRUB_SPECIES_BASE || src >= 5) badValues += 1;
        if (!(zone.heightM[i] > 0) || !(zone.crownM[i] > 0)) badValues += 1;
        const sourceName = CITY_TREE_SOURCES[src];
        bySource[sourceName] = (bySource[sourceName] ?? 0) + 1;
        const speciesName = manifest.species[sp];
        bySpecies[speciesName] = (bySpecies[speciesName] ?? 0) + 1;
        if (sp === 1 || sp === 2 || sp === 6) flowering += 1;
        if (zone.crownM[i] >= 4.0 && zone.source[i] !== 4) {
          largeTrees.push({ x: zone.east[i], y: zone.north[i], c: zone.crownM[i], h: zone.heightM[i] });
        }
        let minD2 = Infinity;
        for (const p of plazaLocal) {
          const dx = zone.east[i] - p[0];
          const dy = zone.north[i] - p[1];
          const d2 = dx * dx + dy * dy;
          if (d2 < minD2) minD2 = d2;
        }
        if (minD2 < 4.0) nearPlaza += 1;
      }
      for (let i = 0; i < zone.shrubCount; i++) {
        const sp = zone.shrubSpecies[i];
        const src = zone.shrubSource[i];
        if (sp < SHRUB_SPECIES_BASE || sp >= SHRUB_SPECIES_BASE + SHRUB_SPECIES_COUNT) badValues += 1;
        if (src !== 5) badValues += 1;
        if (!(zone.shrubHeightM[i] >= 1.0 - 1e-6) || !(zone.shrubHeightM[i] <= 2.5 + 1e-6)) badValues += 1;
        if (!(zone.shrubCrownM[i] > 0)) badValues += 1;
        bySource[CITY_TREE_SOURCES[src]] = (bySource[CITY_TREE_SOURCES[src]] ?? 0) + 1;
        const speciesName = manifest.species[sp];
        bySpecies[speciesName] = (bySpecies[speciesName] ?? 0) + 1;
        shrubPts.push({ x: zone.shrubEast[i], y: zone.shrubNorth[i] });
      }
      expect(badValues).toBe(0);
      expect(nearPlaza).toBe(0);
    }
    expect(totalTrees).toBe(manifest.counts.trees);
    expect(totalShrubs).toBe(manifest.counts.shrubs);
    expect(totalTrees + totalShrubs).toBe(manifest.counts.total);
    expect(totalTrees).toBeGreaterThan(50000);
    expect(totalShrubs).toBeGreaterThan(20000);
    expect(bySource).toEqual(manifest.counts.bySource);
    expect(bySpecies).toEqual(manifest.counts.bySpecies);
    expect(bySource.copa).toBeGreaterThan(45000);
    expect(bySource.node).toBeGreaterThan(100);
    expect(bySource.recreacion).toBeGreaterThanOrEqual(648);
    expect(bySource.recreacion).toBeLessThanOrEqual(798);
    expect(bySource.arbusto).toBe(totalShrubs);
    expect(bySpecies['arbusto tipo bugambilia']).toBeGreaterThan(0);
    expect(bySpecies['cactus columnar']).toBeGreaterThan(0);
    expect(bySpecies['agave']).toBeGreaterThan(0);
    expect(bySpecies['órgano']).toBeGreaterThan(100);
    expect(bySpecies['nopal']).toBeGreaterThan(20);
    expect(bySpecies['candelabro']).toBeGreaterThan(10);
    for (const sh of ['arbusto seco', 'huizache', 'cazahuate']) expect(bySpecies[sh]).toBeGreaterThan(1000);
    // La flor es acento: la mayoría de los árboles sigue siendo verde.
    expect(flowering / totalTrees).toBeGreaterThan(0.02);
    expect(flowering / totalTrees).toBeLessThan(0.25);

    // Separación mínima de árboles grandes: 0.45 del diámetro de copa mayor.
    const tgrid = new Map<string, number[]>();
    const cell = 8;
    for (let i = 0; i < largeTrees.length; i++) {
      const t = largeTrees[i];
      const gx = Math.floor(t.x / cell), gy = Math.floor(t.y / cell);
      for (let dx = -1; dx <= 1; dx++) {
        for (let dy = -1; dy <= 1; dy++) {
          const arr = tgrid.get(`${gx + dx}_${gy + dy}`);
          if (!arr) continue;
          for (const j of arr) {
            const o = largeTrees[j];
            const d = Math.hypot(t.x - o.x, t.y - o.y);
            const minD = 0.45 * Math.max(t.c, o.c);
            expect(d).toBeGreaterThanOrEqual(minD - 1e-6);
          }
        }
      }
      const k = `${gx}_${gy}`;
      const arr = tgrid.get(k) ?? [];
      arr.push(i);
      tgrid.set(k, arr);
    }
    // Separación mínima de arbustos: 4 m.
    const sgrid = new Map<string, number[]>();
    for (let i = 0; i < shrubPts.length; i++) {
      const p = shrubPts[i];
      const gx = Math.floor(p.x / 4), gy = Math.floor(p.y / 4);
      for (let dx = -1; dx <= 1; dx++) {
        for (let dy = -1; dy <= 1; dy++) {
          const arr = sgrid.get(`${gx + dx}_${gy + dy}`);
          if (!arr) continue;
          for (const j of arr) {
            const o = shrubPts[j];
            expect(Math.hypot(p.x - o.x, p.y - o.y)).toBeGreaterThanOrEqual(4 - 1e-6);
          }
        }
      }
      const k = `${gx}_${gy}`;
      const arr = sgrid.get(k) ?? [];
      arr.push(i);
      sgrid.set(k, arr);
    }
  });

  it('la vista inicial pide solo las 6 zonas del centro (coincide con scripts/size-report.mjs)', () => {
    if (!manifest) return;
    const center = [0, 0] as [number, number];
    writeLocalMeters(-96.725026, 17.061542, manifest.origin, center);
    const radius = treeSelectionRadiusForZoom(17.6);
    expect(radius).toBe(TREE_SELECTION_RADIUS_M);
    expect(treeSelectionRadiusForZoom(16)).toBe(2100);
    expect(treeSelectionRadiusForZoom(15.8)).toBe(2800);
    const keys = neededZoneKeys(manifest, center[0], center[1], radius);
    expect([...keys].sort()).toEqual(['-1_-1', '-1_0', '-1_1', '0_-1', '0_0', '0_1']);
    // La lista permitida por scripts/size-report.mjs debe ser exactamente la que pide el visor.
    const report = new TextDecoder().decode(fsMod.readFileSync(new URL('../scripts/size-report.mjs', import.meta.url)));
    const match = /INITIAL_TREE_ZONES = new Set\(\[([^\]]+)\]\)/.exec(report);
    expect(match).not.toBeNull();
    const allowed = [...(match?.[1] ?? '').matchAll(/'([^']+)'/g)].map((m) => m[1]).sort();
    expect(allowed).toEqual([...keys].sort());
  });
});

describe('vegetación 3D · matrices en metros locales', () => {
  it('coloca cada árbol en su este/norte local con altura y copa medidas', () => {
    for (const tree of trees) {
      const [east, north] = lngLatToLocalMeters(tree.lng, tree.lat, VEGETATION_ORIGIN);
      const crownScale = treeScale(tree);
      const heightScale = treeHeightMeters(tree);
      const rotation = treeRotation(tree);
      const up = 37.25;
      const matrix = createTreeInstanceMatrix(east, north, up, crownScale, heightScale, rotation, THREE);

      const origin = new THREE.Vector3(0, 0, 0).applyMatrix4(matrix);
      expect(origin.x).toBeCloseTo(east, 6);
      expect(origin.y).toBeCloseTo(up, 6);
      expect(origin.z).toBeCloseTo(-north, 6);

      const tip = new THREE.Vector3(0, 1, 0).applyMatrix4(matrix);
      expect(tip.x).toBeCloseTo(east, 6);
      expect(tip.y).toBeCloseTo(up + heightScale, 6);
      expect(tip.z).toBeCloseTo(-north, 6);

      const side = new THREE.Vector3(0.5, 0, 0).applyMatrix4(matrix);
      const dx = side.x - origin.x;
      const dz = side.z - origin.z;
      expect(Math.hypot(dx, dz)).toBeCloseTo(crownScale * 0.5, 6);
    }
  });

  it('respeta el umbral de 0.05 m al actualizar elevaciones', () => {
    expect(ELEVATION_EPSILON).toBe(0.05);
    expect(elevationChanged(0, 0.04)).toBe(false);
    expect(elevationChanged(0, 0.05)).toBe(false);
    expect(elevationChanged(0, 0.06)).toBe(true);
    expect(elevationChanged(-1.2, -1.14)).toBe(true);
  });
});

describe('vegetación 3D · visibilidad y capa', () => {
  it('expone id vegetation-3d y umbral de zoom 15.5', () => {
    expect(VEGETATION_LAYER_ID).toBe('vegetation-3d');
    expect(VEGETATION_MIN_ZOOM).toBe(15.5);
  });

  it('sigue visible en zoom cercano descentrado sin proyectar el origen', () => {
    expect(shouldRenderVegetation({ ready: true, is3d: true, zoom: 15.5 })).toBe(true);
    expect(shouldRenderVegetation({ ready: true, is3d: true, zoom: 19.2 })).toBe(true);
    expect(shouldRenderVegetation({ ready: true, is3d: true, zoom: 15.49 })).toBe(false);
    expect(shouldRenderVegetation({ ready: true, is3d: false, zoom: 19.2 })).toBe(false);
    expect(shouldRenderVegetation({ ready: false, is3d: true, zoom: 19.2 })).toBe(false);

    const offCentreMap = {
      getZoom: () => 18.6,
      getCenter: () => ({ lng: -96.72, lat: 17.06 }),
      getBounds: () => ({
        getWest: () => -96.73,
        getEast: () => -96.71,
        getSouth: () => 17.05,
        getNorth: () => 17.07,
      }),
    };
    expect(vegetationActiveFromMap(offCentreMap, true, true)).toBe(true);
    expect(vegetationActiveFromMap(offCentreMap, true, false)).toBe(false);
  });
});

describe('vegetación 3D · rejilla, LOD y presupuesto de visibles', () => {
  it('rejilla de 250 m, radio de 900 m, tope de 4000 y LOD cercano de 250', () => {
    expect(TREE_GRID_CELL_M).toBe(250);
    expect(TREE_SELECTION_RADIUS_M).toBe(900);
    expect(TREE_MAX_VISIBLE).toBe(4000);
    expect(TREE_SHRUB_MAX_VISIBLE).toBe(10000);
    expect(TREE_NEAR_LOD).toBe(250);
    expect(TREE_ORIGIN_REBASE_M).toBe(1000);
    expect(TREE_VIEW_PADDING_M).toBe(250);
    expect(TREE_GRID_CELL_CAPACITY).toBe(512);
    const key = packTreeGridCell(-3, 7);
    expect(unpackTreeGridCell(key)).toEqual([-3, 7]);
    expect(treeGridKeyFromMeters(249.9, -0.1)).toBe(packTreeGridCell(0, -1));
  });

  it('genera versión económica de 60 a 90 triángulos por especie', () => {
    for (let v = 0; v < TREE_VARIANT_COUNT; v++) {
      const lod = buildTreeLodGeometry(v, THREE);
      expect(lod.variant).toBe(v);
      expect(lod.triangles).toBeGreaterThanOrEqual(TREE_LOD_TRIANGLE_MIN);
      expect(lod.triangles).toBeLessThanOrEqual(TREE_LOD_TRIANGLE_MAX);
      const pos = lod.geometry.getAttribute('position');
      const norm = lod.geometry.getAttribute('normal');
      const col = lod.geometry.getAttribute('color');
      expect(pos.count).toBeGreaterThan(0);
      expect(norm.count).toBe(pos.count);
      expect(col.count).toBe(pos.count);
      lod.geometry.dispose();
    }
  });

  it('proyecta metros locales y rebasa el origen flotante al superar 1 km', () => {
    const out: [number, number] = [0, 0];
    const [districtEast, districtNorth] = lngLatToLocalMeters(
      VEGETATION_ORIGIN[0] + 0.002,
      VEGETATION_ORIGIN[1] + 0.001,
      VEGETATION_ORIGIN,
    );
    writeLocalMeters(
      VEGETATION_ORIGIN[0] + 0.002,
      VEGETATION_ORIGIN[1] + 0.001,
      VEGETATION_ORIGIN,
      out,
    );
    expect(out[0]).toBeCloseTo(districtEast, 6);
    expect(out[1]).toBeCloseTo(districtNorth, 6);

    const near: [number, number] = [VEGETATION_ORIGIN[0] + 0.002, VEGETATION_ORIGIN[1]];
    const far: [number, number] = [VEGETATION_ORIGIN[0] + 0.02, VEGETATION_ORIGIN[1]];
    expect(shouldRebaseLocalOrigin(VEGETATION_ORIGIN, near)).toBe(false);
    expect(shouldRebaseLocalOrigin(VEGETATION_ORIGIN, far)).toBe(true);
    expect(shouldRebaseLocalOriginTo(VEGETATION_ORIGIN, far[0], far[1])).toBe(true);
    expect(shouldRebaseLocalOriginTo(VEGETATION_ORIGIN, near[0], near[1])).toBe(false);
  });
});

describe('selección de árboles con la cámara en movimiento', () => {
  it('rehace la selección a lo sumo una vez por turno y no pierde lo pendiente al detenerse', () => {
    let moving = true;
    let nowMs = 1000;
    let lng = VEGETATION_ORIGIN[0];
    const nowSpy = vi.spyOn(performance, 'now').mockImplementation(() => nowMs);
    try {
      const map = {
        isMoving: () => moving,
        getZoom: () => 17,
        getCenter: () => ({ lng, lat: VEGETATION_ORIGIN[1] }),
        getBounds: () => ({ getWest: () => lng - 0.002, getEast: () => lng + 0.002, getSouth: () => VEGETATION_ORIGIN[1] - 0.002, getNorth: () => VEGETATION_ORIGIN[1] + 0.002 }),
        getTerrain: () => null,
      };
      const layer = new Vegetation3DLayer(map as never, null as never) as unknown as Record<string, unknown> & {
        syncViewSelection: (force: boolean) => boolean;
      };
      const refill = vi.fn();
      Object.assign(layer, { ready: true, treeMod: treeModule, originInitialized: true, refillVisible: refill, requestZones: () => undefined });
      const cells = new Map<number, unknown>();
      for (let cx = -40; cx <= 40; cx++) for (let cy = -4; cy <= 4; cy++) cells.set(treeModule.packTreeGridCell(cx, cy), { cx, cy, treeIndices: [], shrubIndices: [] });
      layer.gridCells = cells;

      expect(layer.syncViewSelection(false)).toBe(true); // la primera entra aunque se esté moviendo
      layer.treesDirty = true; // llega una zona a media animación
      nowMs += TREE_RESELECT_MOVING_MS - 1;
      expect(layer.syncViewSelection(true)).toBe(false);
      expect(layer.treesDirty).toBe(true); // sigue pendiente
      nowMs += 1;
      expect(layer.syncViewSelection(false)).toBe(true);
      expect(layer.treesDirty).toBe(false);

      lng += 0.004; // celdas nuevas dentro del mismo turno
      expect(layer.syncViewSelection(false)).toBe(false);
      moving = false; // moveend
      expect(layer.syncViewSelection(false)).toBe(true);
      expect(refill).toHaveBeenCalledTimes(3);
    } finally {
      nowSpy.mockRestore();
    }
  });
});
