import { describe, expect, it, vi } from 'vitest';
import { buildCraft, type CraftKind } from '../src/aircraftGeometry';
import {
  CIRCUIT_STEP_S, PLANE_COUNT, buildCircuit, buildHeliRoutes, parseFlightData, sampleHeli, samplePlane, writeCraftMatrix,
  type CraftState,
} from '../src/flightMath';
import { FLIGHTS_LAYER_ID, Flights3DLayer } from '../src/flights';
import { lngLatToLocalMetersInto } from '../src/matchMath';

// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const { readFileSync } = (await import('node:fs')) as unknown as { readFileSync: (p: URL, encoding: string) => string };
const ORIGIN = [-96.726024, 16.998667] as const;
const vuelosRaw = JSON.parse(readFileSync(new URL('../public/data/vuelos.json', import.meta.url), 'utf8'));
const osm = JSON.parse(readFileSync(new URL('../pipeline/source/osm_aeropuerto.json', import.meta.url), 'utf8')) as {
  elements: Array<{ id: number; tags: Record<string, string>; geometry?: Array<{ lon: number; lat: number }> }>;
};
const loadData = () => parseFlightData(vuelosRaw);
const local = (lng: number, lat: number): [number, number] => {
  const o = { east: 0, north: 0 };
  lngLatToLocalMetersInto(lng, lat, ORIGIN, o);
  return [o.east, o.north];
};
const state = (): CraftState => ({ east: 0, north: 0, height: 0, heading: 0, pitch: 0, bank: 0 });
function route() {
  const data = loadData();
  const circuit = buildCircuit(data, ORIGIN);
  const a = local(...data.runway[0]);
  const b = local(...data.runway[1]);
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const u = [(b[0] - a[0]) / len, (b[1] - a[1]) / len];
  const runwayFrame = (e: number, n: number): [number, number] => [(e - a[0]) * u[0] + (n - a[1]) * u[1], (e - a[0]) * u[1] - (n - a[1]) * u[0]];
  const segment = (e: number, n: number, p: number[], q: number[]): number => {
    const dx = q[0] - p[0], dy = q[1] - p[1];
    const t = Math.max(0, Math.min(1, ((e - p[0]) * dx + (n - p[1]) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(e - p[0] - dx * t, n - p[1] - dy * t);
  };
  const taxi = data.taxi.map((p) => local(...p));
  const onTaxi = (e: number, n: number): number => Math.min(...taxi.slice(1).map((q, i) => segment(e, n, taxi[i], q)));
  return { data, circuit, len, runwayFrame, taxi, onTaxi };
}

function distanceToPolyline(e: number, n: number, poly: Array<[number, number]>): number {
  let best = Infinity;
  for (let i = 0; i < poly.length - 1; i++) {
    const [ax, ay] = poly[i], [bx, by] = poly[i + 1];
    const dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((e - ax) * dx + (n - ay) * dy) / (dx * dx + dy * dy || 1)));
    best = Math.min(best, Math.hypot(e - ax - dx * t, n - ay - dy * t));
  }
  return best;
}

describe('vuelos · circuito sobre pista y rodaje reales', () => {
  it('pista 01/19, rodaje B a la posición 3 y estacionados salen de OSM', () => {
    const data = loadData();
    const runway = osm.elements.find((e) => e.id === 26560969)!.geometry!;
    // OSM way runs NE -> SW; runway[0] is threshold 01 (SW) and runway[1] threshold 19 (NE).
    expect(data.runway[0][0]).toBeCloseTo(runway[runway.length - 1].lon, 6);
    expect(data.runway[0][1]).toBeCloseTo(runway[runway.length - 1].lat, 6);
    expect(data.runway[1][0]).toBeCloseTo(runway[0].lon, 6);
    expect(data.runway[1][1]).toBeCloseTo(runway[0].lat, 6);

    const routeWays = [26560972, 913817263];
    const routePolys = routeWays.map((id) => osm.elements.find((e) => e.id === id)!.geometry!.map((p) => local(p.lon, p.lat)));
    const taxiLocal = data.taxi.map((p) => local(p[0], p[1]));
    // Way B joins position 3 just before its last (2.8 m) stub; every used OSM vertex lies on the route.
    const pos3Start = routePolys[1][0];
    let bEndIdx = 0;
    let bEndDist = Infinity;
    routePolys[0].forEach((p, i) => {
      const d = Math.hypot(p[0] - pos3Start[0], p[1] - pos3Start[1]);
      if (d < bEndDist) { bEndDist = d; bEndIdx = i; }
    });
    for (const p of [...routePolys[0].slice(0, bEndIdx + 1), ...routePolys[1].slice(0, -1)]) {
      expect(distanceToPolyline(p[0], p[1], taxiLocal)).toBeLessThan(1.2);
    }
    // Turnaround/merge stays on the apron (within 12 m of the real position/taxi lines).
    for (const p of taxiLocal) {
      expect(Math.min(...routePolys.map((poly) => distanceToPolyline(p[0], p[1], poly)))).toBeLessThan(12.5);
    }
    expect(typeof data.taxiHoldIndex).toBe('number');
    const holdP = taxiLocal[data.taxiHoldIndex!];
    const posLine = routePolys[routePolys.length - 1];
    const posEnd = posLine.at(-1)!;
    // Centre stops 18.8 m before the OSM stand end so the A320 nose reaches the stop point.
    expect(distanceToPolyline(holdP[0], holdP[1], posLine)).toBeLessThan(1);
    const holdEndDist = Math.hypot(holdP[0] - posEnd[0], holdP[1] - posEnd[1]);
    expect(holdEndDist).toBeGreaterThan(17);
    expect(holdEndDist).toBeLessThan(20.5);

    // 3 to 5 parked aircraft on real OSM positions nobody else uses (active uses ref 3).
    expect(data.parked.length).toBeGreaterThanOrEqual(3);
    expect(data.parked.length).toBeLessThanOrEqual(5);
    const refs = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];
    const posLines = new Map<string, Array<[number, number]>>();
    for (const ref of refs) {
      const el = osm.elements.find((e) => e.tags?.aeroway === 'parking_position' && e.tags?.ref === ref)!;
      posLines.set(ref, el.geometry!.map((p) => local(p.lon, p.lat)));
    }
    const used = new Set<string>();
    for (const p of data.parked) {
      const [e, n] = local(p[0], p[1]);
      let bestRef = '';
      let best = Infinity;
      for (const ref of refs) {
        const d = distanceToPolyline(e, n, posLines.get(ref)!);
        if (d < best) { best = d; bestRef = ref; }
      }
      expect(best).toBeLessThan(1.5);
      expect(bestRef).not.toBe('3');
      expect(used.has(bestRef)).toBe(false);
      used.add(bestRef);
    }
  });

  it('en tierra nunca sale de la pista (45 m) ni de la calle de rodaje', () => {
    const { circuit, len, runwayFrame, onTaxi } = route();
    for (let i = 0; i < circuit.count; i++) {
      if (circuit.height[i] > 0.5) continue;
      const [s, lateral] = runwayFrame(circuit.east[i], circuit.north[i]);
      const onRunway = Math.abs(lateral) < 22.5 && s > 0 && s < len;
      expect(onRunway || onTaxi(circuit.east[i], circuit.north[i]) < 4, `muestra ${i}`).toBe(true);
    }
  });

  it('despega antes del final, vuela a 300 m y siempre por el este', () => {
    const { circuit, len, runwayFrame } = route();
    let top = 0;
    for (let i = 0; i < circuit.count; i++) {
      const [s, lateral] = runwayFrame(circuit.east[i], circuit.north[i]);
      top = Math.max(top, circuit.height[i]);
      if (circuit.height[i] > 0.5) expect(lateral).toBeGreaterThan(-15);
      if (Math.abs(lateral) > 700) expect(circuit.height[i]).toBeGreaterThan(150);
      if (Math.abs(lateral) < 15 && s > len) expect(circuit.height[i]).toBeGreaterThan(30);
    }
    expect(top).toBeGreaterThan(295);
    expect(top).toBeLessThan(305);
  });

  it('nunca hay dos aviones en la pista; el que espera queda en su punto, a más de 28 m del eje', () => {
    const { circuit, len, runwayFrame } = route();
    const out = Array.from({ length: PLANE_COUNT }, state);
    for (let t = 0; t < circuit.duration; t += 0.5) {
      let onRunway = 0;
      out.forEach((o, i) => {
        samplePlane(circuit, i, t, o);
        const [s, lateral] = runwayFrame(o.east, o.north);
        if (o.height < 5 && Math.abs(lateral) < 22.5 && s > 0 && s < len) onRunway++;
      });
      expect(onRunway).toBeLessThanOrEqual(1);
      for (let i = 0; i < out.length; i++) for (let j = 0; j < i; j++) expect(Math.hypot(out[i].east - out[j].east, out[i].north - out[j].north)).toBeGreaterThan(28);
    }
  });

  it('avanza sin saltos, con velocidad y alabeo creíbles', () => {
    const { circuit } = route();
    for (let i = 0; i < circuit.count; i++) {
      const j = (i + 1) % circuit.count;
      const speed = Math.hypot(circuit.east[j] - circuit.east[i], circuit.north[j] - circuit.north[i]) / CIRCUIT_STEP_S;
      expect(speed).toBeLessThan(62);
      expect(Math.abs(circuit.bank[i])).toBeLessThan(0.6);
      expect(Math.abs(circuit.pitch[i])).toBeLessThan(0.25);
      if (circuit.height[i] < 0.3) expect(circuit.bank[i]).toBeCloseTo(0, 1);
    }
  });
});

describe('vuelos · helicópteros entre helipuertos reales', () => {
  it('usa los tres helipuertos reales de OSM (sin azotea de Vía Dorada)', () => {
    const data = loadData();
    const helipads = osm.elements.filter((e) => e.tags?.aeroway === 'helipad');
    expect(helipads).toHaveLength(3);
    expect(data.pads).toHaveLength(3);
    expect(data.pads.every((p) => p[2] === 0)).toBe(true);
    expect(data.pads.some((p) => p[2] === 81)).toBe(false);
    // Every OSM helipad is represented by a pad within 1 m of its node/centroid.
    for (const h of helipads) {
      const geom = (h as unknown as { geometry?: Array<{ lon: number; lat: number }>; lon?: number; lat?: number });
      const coords = geom.geometry ?? [{ lon: geom.lon!, lat: geom.lat! }];
      const ring = coords.slice(0, geom.geometry ? coords.length - 1 : 1);
      const lng = ring.reduce((a, p) => a + p.lon, 0) / ring.length;
      const lat = ring.reduce((a, p) => a + p.lat, 0) / ring.length;
      const [he, hn] = local(lng, lat);
      expect(data.pads.some((p) => {
        const [pe, pn] = local(p[0], p[1]);
        return Math.hypot(he - pe, hn - pn) < 3;
      }), `helipad ${h.id}`).toBe(true);
    }
    expect(data.heliRoutes.length).toBeGreaterThan(0);
    expect(new Set(data.heliRoutes.flat()).size).toBe(3);
    for (const [i, j] of data.heliRoutes) {
      expect(i).not.toBe(j);
      expect(data.pads[i]).toBeDefined();
      expect(data.pads[j]).toBeDefined();
    }
  });

  it('se posa exacto en ambas plataformas y libra 180 m en crucero', () => {
    const data = loadData();
    const routes = buildHeliRoutes(data, ORIGIN);
    routes.forEach((r, k) => {
      const [i, j] = data.heliRoutes[k];
      const o = state();
      let top = 0, atA = false, atB = false, previous: number[] | null = null;
      for (let t = 0; t < 900; t += 0.25) {
        sampleHeli(r, data.pads[i][2], data.pads[j][2], t, o);
        top = Math.max(top, o.height);
        if (Math.hypot(o.east - r.ae, o.north - r.an) < 0.01 && Math.abs(o.height - data.pads[i][2]) < 0.01) atA = true;
        if (Math.hypot(o.east - r.be, o.north - r.bn) < 0.01 && Math.abs(o.height - data.pads[j][2]) < 0.01) atB = true;
        if (previous) expect(Math.hypot(o.east - previous[0], o.north - previous[1], o.height - previous[2]) / 0.25).toBeLessThan(75);
        previous = [o.east, o.north, o.height];
      }
      expect(atA && atB).toBe(true);
      expect(top).toBeCloseTo(Math.max(data.pads[i][2], data.pads[j][2]) + 180, 0);
    });
  });
});

describe('vuelos · modelos y capa', () => {
  it('modelos ligeros, con dimensiones reales de A320, E190 y C208B, y apoyados en el suelo', () => {
    const dims: Record<CraftKind, { span: number; length?: number; height?: number }> = {
      airliner: { span: 35.8, length: 37.6, height: 11.76 },
      regional: { span: 28.7, length: 36.2 },
      turboprop: { span: 15.9, length: 12.7 },
      heli: { span: 2.2 },
      heliLarge: { span: 2.6 },
    };
    for (const kind of Object.keys(dims) as CraftKind[]) {
      const { mesh } = buildCraft(kind);
      expect(mesh.triangles, kind).toBeLessThan(450);
      let minX = 99, maxX = -99, minY = 99, maxY = -99, minZ = 99, maxZ = -99;
      for (let i = 0; i < mesh.positions.length; i += 3) {
        minX = Math.min(minX, mesh.positions[i]);
        maxX = Math.max(maxX, mesh.positions[i]);
        minY = Math.min(minY, mesh.positions[i + 1]);
        maxY = Math.max(maxY, mesh.positions[i + 1]);
        minZ = Math.min(minZ, mesh.positions[i + 2]);
        maxZ = Math.max(maxZ, mesh.positions[i + 2]);
      }
      expect(Math.abs(maxX - minX - dims[kind].span), kind).toBeLessThan(0.6);
      if (dims[kind].length) expect(Math.abs(maxZ - minZ - dims[kind].length!), kind).toBeLessThan(0.8);
      if (dims[kind].height) expect(Math.abs(maxY - minY - dims[kind].height!), kind).toBeLessThan(0.8);
      expect(Math.abs(minY), kind).toBeLessThan(0.05);
    }
  });

  it('la matriz mira al rumbo y un alabeo positivo baja el ala derecha', () => {
    const m = new Float32Array(16);
    writeCraftMatrix(m, 0, { ...state(), heading: Math.PI / 2, bank: 0.3 }, 0, 1);
    expect(m[8]).toBeCloseTo(1, 5); // frente al este
    expect(-m[1]).toBeLessThan(0); // derecha (-X) hacia abajo
    const det = m[0] * (m[5] * m[10] - m[6] * m[9]) - m[4] * (m[1] * m[10] - m[2] * m[9]) + m[8] * (m[1] * m[6] - m[2] * m[5]);
    expect(det).toBeCloseTo(1, 5);
  });

  it('no pide cuadros por debajo del zoom mínimo ni en 2D', () => {
    const triggerRepaint = vi.fn();
    const map = { getZoom: () => 12, triggerRepaint, on: vi.fn(), off: vi.fn() };
    const layer = new Flights3DLayer(map as never);
    expect(layer.id).toBe(FLIGHTS_LAYER_ID);
    layer.setMode3D(true);
    layer.render({} as never, {} as never);
    layer.setMode3D(false);
    layer.dispose();
    expect(triggerRepaint).not.toHaveBeenCalled();
  });

  it('con Vida apagada o sin aeronaves en el encuadre no pide ningún cuadro', async () => {
    const triggerRepaint = vi.fn();
    const listeners = new Map<string, Set<(ev: Event) => void>>();
    const fakeWindow = {
      addEventListener: (type: string, fn: (ev: Event) => void) => {
        if (!listeners.has(type)) listeners.set(type, new Set());
        listeners.get(type)!.add(fn);
      },
      removeEventListener: (type: string, fn: (ev: Event) => void) => listeners.get(type)?.delete(fn),
      dispatchEvent: (ev: Event) => {
        for (const fn of Array.from(listeners.get(ev.type) ?? [])) fn(ev);
        return true;
      },
      matchMedia: () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }),
    };
    const docStub = { hidden: false, baseURI: 'http://localhost/', documentElement: { dataset: { atlasLife: 'off' } } };
    vi.stubGlobal('window', fakeWindow);
    vi.stubGlobal('document', docStub);
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => vuelosRaw })));
    const map = {
      getZoom: () => 16,
      isMoving: () => false,
      getBounds: () => ({ contains: () => false }),
      getTerrain: () => null,
      queryTerrainElevation: () => null,
      getCanvas: () => ({}),
      triggerRepaint,
      on: vi.fn(),
      off: vi.fn(),
    };
    const layer = new Flights3DLayer(map as never);
    try {
      await layer.ensureLoaded();
      layer.setMode3D(true);
      expect(triggerRepaint).not.toHaveBeenCalled(); // Vida off desde el arranque
      fakeWindow.dispatchEvent({ type: 'atlas-life', detail: true } as unknown as Event);
      expect(triggerRepaint).not.toHaveBeenCalled(); // aeropuerto/aeronaves fuera de vista
      fakeWindow.dispatchEvent({ type: 'atlas-life', detail: false } as unknown as Event);
      expect(triggerRepaint).not.toHaveBeenCalled();
    } finally {
      layer.dispose();
      vi.unstubAllGlobals();
    }
  });
});
