import { describe, expect, it, vi } from 'vitest';
import type { Map as MaplibreMap } from 'maplibre-gl';
import { AtlasController, findFreePopupPosition } from '../src/map';
import type { PopupAvoidRect } from '../src/map';
import { INITIAL_PITCH, INITIAL_ZOOM } from '../src/data';

// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const fsMod = (await import('node:fs')) as { readFileSync: (p: string | URL) => Uint8Array };

const GROUND_M = 1546.1;
const AGL_M_AT_INITIAL_ZOOM = 259;

interface TransformLike {
  elevation: number;
  zoom: number;
  pitch: number;
  bearing: number;
  tileZoom: number;
  setElevation(e: number): void;
  setZoom(z: number): void;
}

/** Simula los caminos de MapLibre 5.24.2 que causaron la falla: easeTo congela _elevationFreeze y setTerrain recarga DEM a 0. */
function createTerrainMapMock() {
  type Listener = () => void;
  const listeners = new Map<string, Listener[]>();
  const tr = (init: { elevation: number; zoom: number; pitch: number; bearing: number }): TransformLike => ({
    elevation: init.elevation,
    zoom: init.zoom,
    pitch: init.pitch,
    bearing: init.bearing,
    tileZoom: Math.floor(init.zoom),
    setElevation(e: number) { this.elevation = e; },
    setZoom(z: number) { this.zoom = z; },
  });

  const state = {
    demLoaded: true,
    elevationFreeze: false,
    midEase: null as null | ((k: number) => void),
  };
  const transform = tr({ elevation: GROUND_M, zoom: INITIAL_ZOOM, pitch: INITIAL_PITCH, bearing: -14 });
  let terrain: { options: { source: string; exaggeration: number }; getElevationForLngLatZoom: () => number; getMinTileElevationForLngLatZoom: () => number } | null = null;
  let requested: TransformLike | undefined;

  const fire = (type: string): void => {
    for (const fn of [...(listeners.get(type) ?? [])]) fn();
  };
  const renderStep = (): void => {
    if (terrain) {
      if (!state.elevationFreeze) transform.setElevation(terrain.getElevationForLngLatZoom());
    } else {
      transform.setElevation(0);
    }
  };
  const aglMeters = (pitch: number, zoom: number): number =>
    AGL_M_AT_INITIAL_ZOOM * (Math.cos((pitch * Math.PI) / 180) / Math.cos((INITIAL_PITCH * Math.PI) / 180)) * Math.pow(2, INITIAL_ZOOM - zoom);
  const elevateCameraIfInsideTerrain = (t: TransformLike): { pitch?: number; zoom?: number } => {
    const camAlt = t.elevation + aglMeters(t.pitch, t.zoom);
    const minAlt = terrain ? terrain.getElevationForLngLatZoom() : 0;
    if (camAlt < minAlt) {
      // Mismo efecto que _elevateCameraIfInsideTerrain de MapLibre: baja pitch y zoom para sacar la cámara del terreno.
      return { pitch: Math.max(0, t.pitch - 41.5), zoom: t.zoom - 1.81 };
    }
    return {};
  };

  const map = {
    transform: Object.assign(transform, { width: 1280, height: 800 }),
    _centerClampedToGround: true,
    get _elevationFreeze() { return state.elevationFreeze; },
    set _elevationFreeze(v: boolean) { state.elevationFreeze = v; },
    get _requestedCameraState() { return requested; },
    set _requestedCameraState(v: TransformLike | undefined) { requested = v; },
    on(type: string, fn: Listener) { listeners.set(type, [...(listeners.get(type) ?? []), fn]); },
    off(type: string, fn: Listener) { listeners.set(type, (listeners.get(type) ?? []).filter((f) => f !== fn)); },
    once(type: string, fn: Listener) {
      const wrap = (): void => { this.off(type, wrap); fn(); };
      this.on(type, wrap);
    },
    getLayer: () => undefined,
    getTerrain: () => terrain?.options ?? null,
    getCenter: () => ({ lng: -96.72503, lat: 17.06154 }),
    getZoom: () => transform.zoom,
    getPitch: () => transform.pitch,
    getBearing: () => transform.bearing,
    getCenterElevation: () => transform.elevation,
    queryTerrainElevation: () => (terrain ? terrain.getElevationForLngLatZoom() : null),
    triggerRepaint: () => undefined,
    setCenterElevation(e: number) { transform.setElevation(e); },
    setTerrain(opts: { source: string; exaggeration: number } | null) {
      if (!opts) {
        terrain = null;
        transform.setElevation(0);
        return;
      }
      // tileManager.reload() vacía las teselas DEM: getElevationForLngLatZoom vale 0 hasta que cargan.
      state.demLoaded = false;
      terrain = {
        options: opts,
        getElevationForLngLatZoom: () => (state.demLoaded ? GROUND_M : 0),
        getMinTileElevationForLngLatZoom: () => (state.demLoaded ? GROUND_M : 0),
      };
      transform.setElevation(terrain.getElevationForLngLatZoom());
    },
    easeTo(options: { zoom?: number; pitch?: number; bearing?: number; freezeElevation?: boolean }) {
      requested ??= tr({ elevation: transform.elevation, zoom: transform.zoom, pitch: transform.pitch, bearing: transform.bearing });
      const r = requested;
      const startZoom = r.zoom, startPitch = r.pitch, startBearing = r.bearing;
      const endZoom = options.zoom ?? startZoom, endPitch = options.pitch ?? startPitch, endBearing = options.bearing ?? startBearing;
      const elevationStart = transform.elevation;
      const elevationTarget = terrain ? terrain.getElevationForLngLatZoom() : 0;
      if (terrain) state.elevationFreeze = true;
      fire('movestart');
      for (const k of [0.25, 0.5, 0.75, 1]) {
        if (state.midEase) state.midEase(k);
        r.setZoom(startZoom + (endZoom - startZoom) * k);
        r.pitch = startPitch + (endPitch - startPitch) * k;
        r.bearing = startBearing + (endBearing - startBearing) * k;
        if (terrain && !options.freezeElevation) {
          transform.setElevation(elevationStart + (elevationTarget - elevationStart) * k);
        }
        transform.setZoom(r.zoom);
        transform.pitch = r.pitch;
        transform.bearing = r.bearing;
        transform.setElevation(r.elevation);
        const fix = elevateCameraIfInsideTerrain(r);
        if (fix.pitch !== undefined) transform.pitch = fix.pitch;
        if (fix.zoom !== undefined) transform.setZoom(fix.zoom);
        if (!terrain) transform.setElevation(0);
        else if (!state.elevationFreeze) transform.setElevation(terrain.getElevationForLngLatZoom());
        fire('move');
      }
      if (terrain && options.freezeElevation) state.elevationFreeze = false;
      requested = undefined;
      fire('moveend');
      renderStep();
    },
  };

  const settle = (frames = 20): void => {
    state.demLoaded = true;
    for (let i = 0; i < frames; i++) renderStep();
  };
  const renderedCount = (): number => {
    const ground = terrain ? terrain.getElevationForLngLatZoom() : 0;
    const camAlt = transform.elevation + aglMeters(transform.pitch, transform.zoom);
    if (camAlt <= ground + 1) return 0;
    return transform.pitch < 1 ? 1234 : 1908;
  };

  return { map, state, settle, renderedCount };
}

describe('controles: relieve y cámara no se rompen', () => {
  it('secuencia 2D → 3D → quitar relieve → poner relieve conserva suelo bajo la cámara y elementos', () => {
    const mock = createTerrainMapMock();
    mock.map.setTerrain({ source: 'dem', exaggeration: 1 });
    mock.settle();
    const ctrl = createControllerWithoutReset(mock);

    for (const action of ['2d', '3d', 'relief-off', 'relief-on'] as const) {
      if (action === '2d' || action === '3d') ctrl.toggle3D();
      else ctrl.toggleRelief();
      mock.settle();
      expect(mock.map._elevationFreeze).toBe(false);
      expect(mock.map.transform.elevation).toBeCloseTo(action === 'relief-off' ? 0 : GROUND_M, 0);
      expect(mock.map.getZoom()).toBeCloseTo(INITIAL_ZOOM, 2);
      expect(mock.renderedCount()).toBeGreaterThan(0);
    }
  });

  it('centro tras 2D, 3D y dos cambios de relieve vuelve a 17.6 / 55 / -14 en 3D y 17.6 / 0 / 0 en 2D', () => {
    const mock = createTerrainMapMock();
    mock.map.setTerrain({ source: 'dem', exaggeration: 1 });
    mock.settle();
    const ctrl = createControllerWithoutReset(mock);

    ctrl.toggle3D();
    ctrl.toggle3D();
    ctrl.toggleRelief();
    ctrl.toggleRelief();
    ctrl.returnToCenter();
    mock.settle();
    expect(mock.map.getZoom()).toBeCloseTo(17.6, 2);
    expect(Math.abs(mock.map.getPitch() - 55)).toBeLessThan(0.5);
    expect(Math.abs(mock.map.getBearing() - -14)).toBeLessThan(0.5);
    expect(mock.map.transform.elevation).toBeCloseTo(GROUND_M, 0);
    expect(mock.map._elevationFreeze).toBe(false);
    expect(mock.renderedCount()).toBeGreaterThan(0);

    ctrl.toggle3D(); // a 2D
    ctrl.returnToCenter();
    mock.settle();
    expect(mock.map.getZoom()).toBeCloseTo(17.6, 2);
    expect(Math.abs(mock.map.getPitch())).toBeLessThan(0.5);
    expect(Math.abs(mock.map.getBearing())).toBeLessThan(0.5);
    expect(mock.renderedCount()).toBeGreaterThan(0);
  });

  it('tocar relieve a media animación de centro no desvía 17.6 / 55 / -14', () => {
    const mock = createTerrainMapMock();
    mock.map.setTerrain({ source: 'dem', exaggeration: 1 });
    mock.settle();
    const ctrl = createControllerWithoutReset(mock);

    mock.map.easeTo({ zoom: 15, pitch: 20, bearing: 40 });
    mock.settle();
    let reliefToggles = 0;
    mock.state.midEase = (k) => {
      if ((k === 0.25 || k === 0.5) && reliefToggles < 2) {
        reliefToggles++;
        ctrl.toggleRelief();
      }
    };
    ctrl.returnToCenter();
    mock.state.midEase = null;
    mock.settle();
    expect(reliefToggles).toBe(2);
    expect(mock.map.getZoom()).toBeCloseTo(17.6, 2);
    expect(Math.abs(mock.map.getPitch() - 55)).toBeLessThan(0.5);
    expect(Math.abs(mock.map.getBearing() - -14)).toBeLessThan(0.5);
    expect(mock.map.transform.elevation).toBeCloseTo(GROUND_M, 0);
    expect(mock.map._elevationFreeze).toBe(false);
    expect(mock.renderedCount()).toBeGreaterThan(0);
  });

  it('la brújula orienta al norte y deja pitch sin cambiar el zoom', () => {
    const mock = createTerrainMapMock();
    mock.map.setTerrain({ source: 'dem', exaggeration: 1 });
    mock.settle();
    const ctrl = createControllerWithoutReset(mock);

    mock.map.easeTo({ zoom: 16.35, bearing: 47 });
    mock.settle();
    ctrl.resetNorthAndPitch();
    mock.settle();
    expect(mock.map.getBearing()).toBeCloseTo(0, 3);
    expect(mock.map.getPitch()).toBeCloseTo(INITIAL_PITCH, 2);
    expect(mock.map.getZoom()).toBeCloseTo(16.35, 4);
    expect(mock.map._elevationFreeze).toBe(false);
  });
});

function createControllerWithoutReset(mock: ReturnType<typeof createTerrainMapMock>) {
  const map = mock.map as unknown as MaplibreMap;
  const ctrl: Record<string, any> = Object.create(AtlasController.prototype);
  ctrl.map = map;
  ctrl.info = { dem: { minzoom: 10, maxzoom: 13 } };
  ctrl.styleLoaded = true;
  ctrl.demSourceAdded = true;
  ctrl.hillshadeAdded = true;
  ctrl.reliefEnabled = Boolean(mock.map.getTerrain());
  ctrl.demElevation = GROUND_M;
  ctrl.is3d = true;
  ctrl.status = { dem: { available: true, enabled: ctrl.reliefEnabled } };
  ctrl.focusCenter = [-96.72503, 17.06154];
  ctrl.userInteracted = true;
  ctrl.modelsLayer = null;
  ctrl.districtLayer = null;
  ctrl.cityChunksLayer = null;
  ctrl.vegetationLayer = null;
  ctrl.extras = null;
  ctrl.emitStatus = vi.fn();
  ctrl.cb = { onToast: vi.fn(), onStatus: vi.fn(), onLandmarks: vi.fn(), onSelect: vi.fn(), onCamera: vi.fn() };
  if (typeof ctrl.bindTerrainElevationGuard === 'function') ctrl.bindTerrainElevationGuard();
  return ctrl;
}

const overlapArea = (a: PopupAvoidRect, b: PopupAvoidRect): number =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

describe('controles: ficha de edificio libre de botones y tarjetas', () => {
  // Medidos en el visor compilado a 390x844 y 1280x800 (modo Alturas, leyenda plegada y expandida).
  const avoid390: PopupAvoidRect[] = [
    { left: 342, top: 12, right: 380, bottom: 319 },
    { left: 12, top: 12, right: 226, bottom: 91 },
    { left: 12, top: 108, right: 226, bottom: 450 },
    { left: 12, top: 763, right: 332, bottom: 806 },
    { left: 12, top: 820, right: 378, bottom: 838 },
  ];
  const avoid1280: PopupAvoidRect[] = [
    { left: 1220, top: 20, right: 1260, bottom: 346 },
    { left: 20, top: 20, right: 277, bottom: 133 },
    { left: 20, top: 152, right: 244, bottom: 260 },
    { left: 20, top: 723, right: 350, bottom: 766 },
    { left: 768, top: 772, right: 1260, bottom: 790 },
  ];

  const cases: Array<{ name: string; w: number; h: number; avoid: PopupAvoidRect[]; points: Array<[number, number]> }> = [
    {
      name: '390x844', w: 390, h: 844, avoid: avoid390,
      points: [[355, 180], [365, 310], [40, 50], [120, 120], [60, 780], [200, 830], [20, 200], [370, 600], [195, 422], [100, 250], [300, 750], [340, 335]],
    },
    {
      name: '1280x800', w: 1280, h: 800, avoid: avoid1280,
      points: [[1230, 180], [1240, 330], [60, 60], [130, 180], [100, 740], [1000, 780], [30, 400], [1250, 600], [640, 400], [280, 250], [1100, 720], [360, 120]],
    },
  ];

  for (const c of cases) {
    it(`en ${c.name} los 12 puntos dan ficha dentro de pantalla y sin solapar controles, título, leyenda ni Lugares`, () => {
      const wCard = 240, hCard = 120;
      for (const [px, py] of c.points) {
        const pos = findFreePopupPosition(px, py, wCard, hCard, c.w, c.h, c.avoid);
        const rect: PopupAvoidRect = { left: pos.x, top: pos.y, right: pos.x + wCard, bottom: pos.y + hCard };
        expect(rect.left, `punto ${px},${py} borde izq`).toBeGreaterThanOrEqual(0);
        expect(rect.top, `punto ${px},${py} borde sup`).toBeGreaterThanOrEqual(0);
        expect(rect.right, `punto ${px},${py} borde der`).toBeLessThanOrEqual(c.w);
        expect(rect.bottom, `punto ${px},${py} borde inf`).toBeLessThanOrEqual(c.h);
        for (const ui of c.avoid) expect(overlapArea(rect, ui), `punto ${px},${py} solapa ${JSON.stringify(ui)}`).toBe(0);
      }
    });
  }

  it('styles.css eleva el popup por encima de botones y Lugares y da área táctil a la X', () => {
    const css = new TextDecoder().decode(fsMod.readFileSync(new URL('../src/styles.css', import.meta.url)));
    const ruleFor = (selector: string): string => {
      const m = css.match(new RegExp(selector.replace('.', '\\.').replace(' ', '\\s*') + '\\s*\\{([^}]*)\\}'));
      return m?.[1] ?? '';
    };
    const zPopup = Number(/z-index:\s*(\d+)/.exec(ruleFor('.maplibregl-popup'))?.[1] ?? -1);
    expect(zPopup).toBeGreaterThan(18);
    const closeRule = ruleFor('.maplibregl-popup-close-button');
    expect(closeRule).toMatch(/width:\s*2[48]px/);
    expect(closeRule).toMatch(/height:\s*2[48]px/);
  });
});

/** Mock con reloj virtual y pasos de ease fieles a MapLibre 5.24.2 (tr separado de transform, _updateElevation, _elevateCameraIfInsideTerrain). */
function createBurstMapMock(initialRelief: boolean) {
  type Handler = (e?: any) => void;
  const listeners = new Map<string, Array<{ fn: Handler; once: boolean }>>();
  const makeState = (init: { center: { lng: number; lat: number }; zoom: number; pitch: number; bearing: number; elevation: number }) => ({
    ...init,
    setElevation(e: number) { this.elevation = e; },
    setZoom(z: number) { this.zoom = z; },
    setCenter(c: { lng: number; lat: number }) { this.center = c; },
  });
  const lerp = (a: number, b: number, k: number): number => a + (b - a) * k;
  const state = {
    now: 0,
    demReadyAt: 0,
    elevationFreeze: false,
    elevationStart: undefined as number | undefined,
    elevationTarget: 0,
    moving: false,
    jumpCalls: [] as Array<{ moving: boolean }>,
    easeCalls: [] as Array<{ t: number }>,
    logFrom: 0,
    postGestureEaseCalls: 0,
  };
  const transform = Object.assign(makeState({
    center: { lng: -96.7225, lat: 17.063 }, zoom: 17.6, pitch: 55, bearing: -14, elevation: initialRelief ? GROUND_M : 0,
  }), { width: 1280, height: 800, tileZoom: 17 });
  let terrain: { options: { source: string; exaggeration: number }; getElevationForLngLatZoom: () => number; getMinTileElevationForLngLatZoom: () => number } | null = null;
  let requested: ReturnType<typeof makeState> | undefined;
  let ease: {
    running: boolean; t: number; duration: number;
    tr: ReturnType<typeof makeState>;
    start: { lng: number; lat: number; zoom: number; pitch: number; bearing: number };
    end: { lng: number; lat: number; zoom: number; pitch: number; bearing: number };
    isZooming: boolean; freezeElevation: boolean;
  } | null = null;

  const fire = (type: string, ev?: unknown): void => {
    const list = [...(listeners.get(type) ?? [])];
    for (const item of list) {
      if (item.once) listeners.set(type, (listeners.get(type) ?? []).filter((x) => x !== item));
      item.fn(ev);
    }
  };
  // Camera de MapLibre borra _requestedCameraState en su listener de moveend, antes que los del controlador.
  listeners.set('moveend', [{ fn: () => { requested = undefined; }, once: false }]);
  if (initialRelief) terrain = makeTerrainObj();
  function makeTerrainObj() {
    const groundNow = (): number => (state.now >= state.demReadyAt ? GROUND_M : 0);
    return { options: { source: 'dem', exaggeration: 1 }, getElevationForLngLatZoom: groundNow, getMinTileElevationForLngLatZoom: groundNow };
  }

  const agl = (pitch: number, zoom: number): number =>
    AGL_M_AT_INITIAL_ZOOM * (Math.cos((pitch * Math.PI) / 180) / Math.cos((INITIAL_PITCH * Math.PI) / 180)) * Math.pow(2, INITIAL_ZOOM - zoom);
  const renderStep = (): void => {
    if (terrain) {
      if (!state.elevationFreeze) transform.setElevation(terrain.getElevationForLngLatZoom());
    } else {
      transform.setElevation(0);
    }
  };
  const applyUpdatedTransform = (tr: ReturnType<typeof makeState>): void => {
    transform.setCenter({ lng: tr.center.lng, lat: tr.center.lat });
    transform.setZoom(tr.zoom);
    transform.pitch = tr.pitch;
    transform.bearing = tr.bearing;
    transform.setElevation(tr.elevation);
    const ground = terrain ? terrain.getElevationForLngLatZoom() : 0;
    const camAlt = tr.elevation + agl(tr.pitch, tr.zoom);
    if (camAlt < ground) {
      // _elevateCameraIfInsideTerrain: ajusta pitch y zoom en el transform que se pinta.
      transform.pitch = Math.max(0, tr.pitch - 41.5);
      transform.setZoom(tr.zoom - 1.65);
    }
  };
  const prepareElevation = (center: { lng: number; lat: number }): void => {
    state.elevationStart = transform.elevation;
    state.elevationTarget = terrain ? terrain.getElevationForLngLatZoom() : 0;
    state.elevationFreeze = true;
    void center;
  };
  const updateElevation = (k: number): void => {
    if (!terrain) return;
    if (state.elevationStart === undefined) prepareElevation(transform.center);
    const elevation = terrain.getElevationForLngLatZoom();
    const start = state.elevationStart as number;
    if (k < 1 && elevation !== state.elevationTarget) {
      const pitch1 = state.elevationTarget - start;
      const pitch2 = (elevation - (pitch1 * k + start)) / (1 - k);
      state.elevationStart = start + k * (pitch1 - pitch2);
      state.elevationTarget = elevation;
    }
    const s0 = state.elevationStart as number;
    transform.setElevation(s0 + (state.elevationTarget - s0) * k);
  };

  const map = {
    transform,
    _centerClampedToGround: true,
    get _elevationFreeze() { return state.elevationFreeze; },
    set _elevationFreeze(v: boolean) { state.elevationFreeze = v; },
    get _requestedCameraState() { return requested; },
    set _requestedCameraState(v) { requested = v; },
    on(type: string, fn: Handler) { listeners.set(type, [...(listeners.get(type) ?? []), { fn, once: false }]); },
    off(type: string, fn: Handler) { listeners.set(type, (listeners.get(type) ?? []).filter((x) => x.fn !== fn)); },
    once(type: string, fn: Handler) { listeners.set(type, [...(listeners.get(type) ?? []), { fn, once: true }]); },
    getLayer: () => undefined,
    getTerrain: () => terrain?.options ?? null,
    getCenter: () => transform.center,
    getZoom: () => transform.zoom,
    getPitch: () => transform.pitch,
    getBearing: () => transform.bearing,
    getCenterElevation: () => transform.elevation,
    isMoving: () => state.moving,
    queryTerrainElevation: () => (terrain ? terrain.getElevationForLngLatZoom() : null),
    triggerRepaint: () => undefined,
    setCenterElevation(e: number) { transform.setElevation(e); },
    stop() {
      if (ease && ease.running) { ease.running = false; state.moving = false; fire('moveend'); }
    },
    setTerrain(opts: { source: string; exaggeration: number } | null) {
      if (!opts) {
        terrain = null;
        transform.setElevation(0);
        return;
      }
      state.demReadyAt = state.now + 350; // teselas DEM tardan en volver tras reload
      terrain = makeTerrainObj();
      transform.setElevation(terrain.getElevationForLngLatZoom());
    },
    jumpTo(options: { center?: [number, number]; zoom?: number; pitch?: number; bearing?: number }) {
      state.jumpCalls.push({ moving: state.moving });
      if (ease) ease.running = false;
      state.moving = false;
      if (options.zoom !== undefined) transform.setZoom(options.zoom);
      if (options.pitch !== undefined) transform.pitch = options.pitch;
      if (options.bearing !== undefined) transform.bearing = options.bearing;
      if (options.center) transform.setCenter({ lng: options.center[0], lat: options.center[1] });
      if (terrain) transform.setElevation(terrain.getElevationForLngLatZoom());
      fire('movestart', {});
      fire('moveend');
    },
    easeTo(options: { center?: [number, number]; zoom?: number; pitch?: number; bearing?: number; duration?: number; freezeElevation?: boolean }) {
      state.easeCalls.push({ t: state.now });
      if (state.now >= state.logFrom && state.logFrom > 0) state.postGestureEaseCalls++;
      map.stop(); // _stop de MapLibre al arrancar otro easeTo: dispara moveend del anterior
      const tr = terrain
        ? (requested ?? (requested = makeState({ ...transform, center: { ...transform.center } })))
        : transform; // _getTransformForUpdate: sin relieve usa el propio transform
      const endZoom = options.zoom ?? tr.zoom, endPitch = options.pitch ?? tr.pitch, endBearing = options.bearing ?? tr.bearing;
      const endCenter = options.center ? { lng: options.center[0], lat: options.center[1] } : { lng: tr.center.lng, lat: tr.center.lat };
      ease = {
        running: true, t: 0, duration: options.duration ?? 500, tr, freezeElevation: Boolean(options.freezeElevation), isZooming: endZoom !== tr.zoom,
        start: { lng: tr.center.lng, lat: tr.center.lat, zoom: tr.zoom, pitch: tr.pitch, bearing: tr.bearing },
        end: { lng: endCenter.lng, lat: endCenter.lat, zoom: endZoom, pitch: endPitch, bearing: endBearing },
      };
      state.moving = true;
      fire('movestart', {});
      if (terrain) prepareElevation(endCenter);
    },
  };

  const advance = (ms: number): void => {
    for (let rem = ms; rem > 0.001; ) {
      const dt = Math.min(50, rem);
      rem -= dt;
      state.now += dt;
      if (ease && ease.running) {
        ease.t += dt;
        const k = Math.min(1, ease.t / ease.duration), e = ease, tr = e.tr;
        if (e.isZooming) tr.setZoom(lerp(e.start.zoom, e.end.zoom, k));
        tr.pitch = lerp(e.start.pitch, e.end.pitch, k);
        tr.bearing = lerp(e.start.bearing, e.end.bearing, k);
        tr.setCenter({ lng: lerp(e.start.lng, e.end.lng, k), lat: lerp(e.start.lat, e.end.lat, k) });
        if (terrain && !e.freezeElevation) updateElevation(k);
        applyUpdatedTransform(tr);
        fire('move');
        if (k >= 1) {
          e.running = false;
          state.moving = false;
          if (terrain && e.freezeElevation) {
            state.elevationFreeze = false; // _finalizeElevation: recalculateZoomAndCenter puede tocar zoom si la cota no coincide
            const ground = terrain.getElevationForLngLatZoom();
            if (Math.abs(transform.elevation - ground) > 0.5) transform.setZoom(transform.zoom + (transform.elevation - ground) * 0.002);
          }
          fire('moveend');
        }
      }
      renderStep();
    }
  };

  const setCamera = (v: { zoom: number; pitch: number; bearing: number; lng: number; lat: number }): void => {
    map.stop();
    transform.setZoom(v.zoom);
    transform.pitch = v.pitch;
    transform.bearing = v.bearing;
    transform.setCenter({ lng: v.lng, lat: v.lat });
    renderStep();
  };

  const userGesture = (type: string): void => {
    fire('movestart', { originalEvent: { type } }); // gesto real del usuario, no boton
    map.stop();
    state.logFrom = state.now + 1;
    transform.setZoom(14.35);
    transform.pitch = 22;
    transform.bearing = 63;
    transform.setCenter({ lng: -96.71, lat: 17.05 });
    renderStep();
    fire('moveend');
    state.logFrom = state.now + 1;
  };

  const renderedCount = (): number => {
    const ground = terrain ? terrain.getElevationForLngLatZoom() : 0;
    return transform.elevation + agl(transform.pitch, transform.zoom) <= ground + 1 ? 0 : 1908;
  };

  return { map, state, transform, advance, setCamera, userGesture, renderedCount };
}

describe('T25b: ráfagas de botones, relieve a media animación y gesto del usuario', () => {
  const flushMicrotasks = () => new Promise((r) => setTimeout(r, 0));

  it('un botón a media animación conserva la meta completa y no congela zoom ni centro a medio camino', async () => {
    const mock = createBurstMapMock(true);
    const ctrl: Record<string, any> = createControllerWithoutReset(mock as unknown as ReturnType<typeof createTerrainMapMock>);

    mock.setCamera({ zoom: 16.2, pitch: 30, bearing: 40, lng: -96.715, lat: 17.07 });
    ctrl.returnToCenter();
    mock.advance(220);
    ctrl.resetNorthAndPitch(); // brujula a mitad de camino a centro: conserva zoom y centro de la meta de centro
    mock.advance(2000);
    await flushMicrotasks();
    expect(mock.map.getZoom()).toBeCloseTo(INITIAL_ZOOM, 2);
    expect(Math.abs(mock.map.getCenter().lng - ctrl.focusCenter[0])).toBeLessThan(1e-5);
    expect(Math.abs(mock.map.getCenter().lat - ctrl.focusCenter[1])).toBeLessThan(1e-5);
    expect(Math.abs(mock.map.getBearing())).toBeLessThan(0.5);
    expect(mock.map.getPitch()).toBeCloseTo(INITIAL_PITCH, 1);

    mock.setCamera({ zoom: 17.15, pitch: 12, bearing: 22, lng: -96.72, lat: 17.064 });
    ctrl.returnToCenter();
    mock.advance(200);
    ctrl.toggle3D(); // 2D/3D a mitad de camino a centro: cambia pitch/rumbo y conserva zoom 17.6 y centro meta
    mock.advance(2500);
    await flushMicrotasks();
    expect(mock.map.getZoom()).toBeCloseTo(INITIAL_ZOOM, 2);
    expect(mock.map.getPitch()).toBeLessThan(0.5);
    expect(Math.abs(mock.map.getBearing())).toBeLessThan(0.5);
    expect(Math.abs(mock.map.getCenter().lng - ctrl.focusCenter[0])).toBeLessThan(1e-5);
    expect(mock.state.jumpCalls.every((j) => !j.moving)).toBe(true);
  });

  it('relieve a media animación en ráfagas C3R, CRR y CCB llega a la meta con elementos y terreno esperado', async () => {
    for (const startRelief of [true, false]) {
      const mock = createBurstMapMock(startRelief);
      const ctrl: Record<string, any> = createControllerWithoutReset(mock as unknown as ReturnType<typeof createTerrainMapMock>);
      ctrl.reliefEnabled = startRelief;
      let d3 = true, rel = startRelief;
      const tap = (ch: string): void => {
        if (ch === 'C') ctrl.returnToCenter();
        else if (ch === '3') { ctrl.toggle3D(); d3 = !d3; }
        else if (ch === 'R') { ctrl.toggleRelief(); rel = !rel; }
        else if (ch === 'B') ctrl.resetNorthAndPitch();
      };
      // Encadena ráfagas como controles.mjs (sin reiniciar el mapa entre ráfagas).
      for (const burst of ['C3R', 'CRR', 'CCB', 'R3C', 'RBR', '3CR', 'CBR']) {
        for (const ch of burst) { tap(ch); mock.advance(210); }
        mock.advance(3500);
        await flushMicrotasks();
        expect(mock.map.getZoom(), `${burst} relIni=${startRelief} zoom`).toBeCloseTo(17.6, 2);
        expect(Math.abs(mock.map.getPitch() - (d3 ? 55 : 0)), `${burst} pitch`).toBeLessThan(0.5);
        expect(Boolean(mock.map.getTerrain()), `${burst} relieve`).toBe(rel);
        expect(mock.renderedCount(), `${burst} elementos`).toBeGreaterThan(0);
        if (burst.endsWith('C')) expect(Math.abs(mock.map.getBearing() - (d3 ? -14 : 0)), `${burst} rumbo`).toBeLessThan(0.5);
        expect(mock.state.jumpCalls.every((j) => !j.moving)).toBe(true);
      }
    }
  });

  it('arrastre, rueda o pellizco olvidan la meta al instante y nunca regresan la cámara', async () => {
    for (const gesture of ['pointerdown', 'wheel', 'touchstart']) {
      const mock = createBurstMapMock(true);
      const ctrl: Record<string, any> = createControllerWithoutReset(mock as unknown as ReturnType<typeof createTerrainMapMock>);
      ctrl.returnToCenter();
      mock.advance(200);
      expect(ctrl.buttonGoal).toBeTruthy();
      mock.userGesture(gesture);
      expect(ctrl.buttonGoal).toBeNull();
      mock.advance(2500);
      await flushMicrotasks();
      expect(mock.map.getZoom()).toBeCloseTo(14.35, 4);
      expect(mock.map.getPitch()).toBeCloseTo(22, 4);
      expect(mock.map.getBearing()).toBeCloseTo(63, 4);
      expect(mock.map.getCenter().lng).toBeCloseTo(-96.71, 7);
      expect(mock.state.postGestureEaseCalls).toBe(0);
      expect(mock.state.jumpCalls).toHaveLength(0);
    }
  });
});
