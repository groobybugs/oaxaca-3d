import { describe, expect, it } from 'vitest';
import { Matrix4, Vector3 } from 'three';
import { parseLandmarks } from '../src/data';
import { buildLandmarkLocalMatrix } from '../src/models3d';
import indexJson from '../public/landmarks/index.json';
import sdMeta from '../public/landmarks/santo-domingo/meta.json';
import reportJson from '../qa/orientation-report.json';

// Measured minimum rotated rectangle of building id 81099 in public/data/city.pmtiles z16,
// in local ground ENU metres relative to landmark.center [-98.7318009, 20.1275717].
// Produced by qa/check_orientation.py (qa/orientation-report.json).
const MEASURED_MRR_CORNERS_ENU: Array<[number, number]> = [
  [3.2204, -8.3702],
  [-8.3214, -3.1489],
  [-3.1001, 8.393],
  [8.4417, 3.1717],
];

const MODEL_PLAN_HALF_M = 12.94 / 2; // published 12.94 m square plan (generator PLAN = 12.94)
const EARTH_R = 6378137.0;

function meterInMercatorCoordinateUnits(latDeg: number): number {
  return 1 / (2 * Math.PI * EARTH_R * Math.cos((latDeg * Math.PI) / 180));
}

/**
 * Transform model plan corners through the SAME pure matrix helper used by the renderer,
 * then convert local MapLibre Mercator offsets back to ground ENU metres.
 * In MapLibre Mercator, local +X is east and local +Y is south; `scale` converts ground
 * metres at landmark latitude to Mercator units isotropically.
 */
function modelPlanCornersEnu(headingDeg: number, tx = 0, ty = 0, tz = 0, scale = 1): Array<[number, number]> {
  const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, tz, scale, headingDeg);
  const h = MODEL_PLAN_HALF_M;
  const planCorners: Array<[number, number, number]> = [
    [-h, 0, -h],
    [h, 0, -h],
    [h, 0, h],
    [-h, 0, h],
  ];
  return planCorners.map(([x, y, z]) => {
    const v = new Vector3(x, y, z).applyMatrix4(matrix);
    return [(v.x - tx) / scale, -(v.y - ty) / scale];
  });
}

function maxNearestCornerError(modelCorners: Array<[number, number]>, measured: Array<[number, number]>): number {
  return Math.max(
    ...measured.map(([mx, my]) => Math.min(...modelCorners.map(([cx, cy]) => Math.hypot(mx - cx, my - cy)))),
  );
}

describe('orientación real de landmarks (Reloj Monumental)', () => {
  // T16: los modelos y el índice de Pachuca ya no están; Oaxaca estrena sus hitos en T06-T10/T16.
  it.skip('public/landmarks/index.json trae heading_deg 24.34 para el Reloj y 0 por defecto para Cristo Rey', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.value.dropped).toBe(0);
    const reloj = parsed.value.items.find((l) => l.id === 'reloj-monumental');
    const cristo = parsed.value.items.find((l) => l.id === 'cristo-rey');
    expect(reloj?.heading_deg).toBeCloseTo(24.34, 6);
    expect(cristo?.heading_deg).toBe(0); // orientación de Cristo desconocida, no inventada
  });

  it.skip('huella medida es un cuadrado de ~12.67 m a -24.34° y 65.66° CCW desde el este', () => {
    // Verify embedded fixture agrees with generated report.
    expect(reportJson.reloj_monumental.building_feature_id).toBe(81099);
    expect(reportJson.reloj_monumental.chosen_heading_deg).toBeCloseTo(24.34, 2);
    const sides: number[] = [];
    for (let i = 0; i < 4; i++) {
      const [x1, y1] = MEASURED_MRR_CORNERS_ENU[i];
      const [x2, y2] = MEASURED_MRR_CORNERS_ENU[(i + 1) % 4];
      const dx = x2 - x1;
      const dy = y2 - y1;
      sides.push(Math.hypot(dx, dy));
      if (i === 1 || i === 2) {
        const ccw = (Math.atan2(dy, dx) * 180) / Math.PI;
        if (i === 1) expect(ccw).toBeCloseTo(65.66, 1);
        else expect(ccw).toBeCloseTo(-24.34, 1);
      }
    }
    for (const s of sides) expect(s).toBeCloseTo(12.668, 1);
  });

  it.skip('esquinas del plan del modelo con heading_deg caen a <0.6 m de las esquinas medidas (misma matriz del renderer)', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const reloj = parsed.value.items.find((l) => l.id === 'reloj-monumental')!;
    const heading = reloj.heading_deg ?? 0;
    const [, lat] = reloj.center;
    // Use non-zero translation and realistic Mercator scale to exercise full T*S*Rx*Ry chain.
    const scale = meterInMercatorCoordinateUnits(lat);
    const tx = 0.23456789;
    const ty = 0.81234567;
    const tz = -0.0000123;
    const corners = modelPlanCornersEnu(heading, tx, ty, tz, scale);
    for (const [mx, my] of MEASURED_MRR_CORNERS_ENU) {
      const nearest = Math.min(...corners.map(([cx, cy]) => Math.hypot(mx - cx, my - cy)));
      expect(nearest).toBeLessThan(0.6);
    }
    expect(maxNearestCornerError(corners, MEASURED_MRR_CORNERS_ENU)).toBeLessThan(0.6);

    // Model centre stays at the vertical axis through model centre (origin offset ~0),
    // which matches footprint centroid within 0.03 m (well inside 0.6 m).
    const meanE = corners.reduce((s, c) => s + c[0], 0) / corners.length;
    const meanN = corners.reduce((s, c) => s + c[1], 0) / corners.length;
    expect(Math.hypot(meanE, meanN)).toBeLessThan(1e-6);
    expect(reportJson.reloj_monumental.orientation.mrr.centroid_offset_dist_m).toBeLessThan(0.6);

    // Heading 0 (axis-aligned north, the old bug) does not match the rotated plaza footprint.
    expect(maxNearestCornerError(modelPlanCornersEnu(0), MEASURED_MRR_CORNERS_ENU)).toBeGreaterThan(0.6);
    // Opposite sign (-heading) also fails.
    expect(maxNearestCornerError(modelPlanCornersEnu(-heading), MEASURED_MRR_CORNERS_ENU)).toBeGreaterThan(0.6);
  });

  it.skip('el signo opuesto (-24.34) rota hacia el lado contrario y falla por margen amplio', () => {
    const good = maxNearestCornerError(modelPlanCornersEnu(24.34), MEASURED_MRR_CORNERS_ENU);
    const bad = maxNearestCornerError(modelPlanCornersEnu(-24.34), MEASURED_MRR_CORNERS_ENU);
    expect(good).toBeLessThan(0.6);
    expect(bad).toBeGreaterThan(0.6);
    expect(bad).toBeGreaterThan(5); // ~6.45 m measured error for wrong sign
  });

  it('heading_deg se valida en parseLandmarks: default 0, rango [-360, 360], finito y numérico', () => {
    const base = {
      id: 'x',
      name: 'X',
      center: [-98.73, 20.12],
      description: '',
      source: 'https://example.org/',
      model: true,
      height_m: 10,
    };
    const missing = parseLandmarks([base]);
    expect(missing.ok && missing.value.items[0].heading_deg).toBe(0);

    const valid = parseLandmarks([
      { ...base, id: 'a', heading_deg: -24.34 },
      { ...base, id: 'b', heading_deg: 0 },
      { ...base, id: 'c', heading_deg: 114.34 },
    ]);
    expect(valid.ok).toBe(true);
    if (valid.ok) {
      expect(valid.value.dropped).toBe(0);
      expect(valid.value.items.map((i) => i.heading_deg)).toEqual([-24.34, 0, 114.34]);
    }

    for (const bad of [NaN, Infinity, -Infinity, '24.34', null, 720, -720.5]) {
      const r = parseLandmarks([{ ...base, heading_deg: bad }]);
      expect(r.ok && r.value.items.length === 0 && r.value.dropped === 1).toBe(true);
    }
  });
});

describe('orientación real de landmarks (Santo Domingo, T06)', () => {
  // Hito santo-domingo: centroide de la union de huellas OSM (templo way 121991411 +
  // exconvento relation 2084422) y giro 8.57° del lado largo de la huella del templo.
  // Esquinas del MRR del edificio 176895 de city.pmtiles (Templo) en ENU relativo al
  // centro del indice, y sobre de la huella del templo en coordenadas del modelo [x, z].
  const SD_PMTILES_MRR_CORNERS_ENU: Array<[number, number]> = [
    [-32.155, -22.216],
    [30.162, -31.58],
    [23.216, -77.806],
    [-39.101, -68.441],
  ];
  const SD_MODEL_ENVELOPE_XZ: Array<[number, number]> = [
    [-28.522, 26.706],
    [34.57, 26.706],
    [34.57, 73.464],
    [-28.522, 73.464],
  ];

  function sdEnvelopeCornersEnu(
    headingDeg: number,
    tx: number,
    ty: number,
    tz: number,
    scale: number,
  ): Array<[number, number]> {
    const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, tz, scale, headingDeg);
    return SD_MODEL_ENVELOPE_XZ.map(([x, z]) => {
      const v = new Vector3(x, 0, z).applyMatrix4(matrix);
      return [(v.x - tx) / scale, -(v.y - ty) / scale];
    });
  }

  it('índice y meta coherentes: centro en la huella, giro 8.57 y altura 35', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const sd = parsed.value.items.find((l) => l.id === 'santo-domingo');
    expect(sd).toBeTruthy();
    expect(sd?.model).toBe(true);
    expect(sd?.height_m).toBe(35);
    expect(sd?.heading_deg).toBeCloseTo(8.57, 6);
    expect(sd?.center[0]).toBeCloseTo(-96.7229537, 7);
    expect(sd?.center[1]).toBeCloseTo(17.0660707, 7);
    expect(sdMeta.id).toBe('santo-domingo');
    expect(sdMeta.city_id).toBe('oaxaca');
    expect(sdMeta.center).toEqual(sd?.center);
    expect(sdMeta.heading_deg).toBeCloseTo(sd!.heading_deg!, 6);
    expect(sdMeta.height_m).toBe(35);
    expect(sdMeta.hide_ids).toEqual([176895, 177051]);
  });

  it('esquinas del sobre con heading_deg caen a <1 m de PMTiles; 0 y signo opuesto fallan', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const sd = parsed.value.items.find((l) => l.id === 'santo-domingo');
    expect(sd).toBeTruthy();
    const heading = sd!.heading_deg ?? 0;
    // Giro de la huella del templo (8.5780°) y del exconvento (8.6916°) en PMTiles: ambos < 1°.
    expect(Math.abs(heading - 8.5457)).toBeLessThan(1);
    expect(Math.abs(heading - 8.706)).toBeLessThan(1);
    const scale = meterInMercatorCoordinateUnits(sd!.center[1]);
    const tx = 0.23456789;
    const ty = 0.81234567;
    const tz = -0.0000123;
    const corners = sdEnvelopeCornersEnu(heading, tx, ty, tz, scale);
    expect(maxNearestCornerError(corners, SD_PMTILES_MRR_CORNERS_ENU)).toBeLessThan(1.0);
    expect(maxNearestCornerError(sdEnvelopeCornersEnu(0, tx, ty, tz, scale), SD_PMTILES_MRR_CORNERS_ENU)).toBeGreaterThan(1.0);
    expect(maxNearestCornerError(sdEnvelopeCornersEnu(-heading, tx, ty, tz, scale), SD_PMTILES_MRR_CORNERS_ENU)).toBeGreaterThan(1.0);
  });
});

describe('orientación de Monte Albán', () => {
  it('heading_deg 3.67 alinea el eje largo de la huella con el rumbo medido (error menor a 1 grado)', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const monte = parsed.value.items.find((l) => l.id === 'monte-alban');
    expect(monte).toBeDefined();
    expect(monte!.model).toBe(true);
    expect(monte!.heading_deg).toBeCloseTo(3.67, 6);
    expect(monte!.height_m).toBeNull();
    expect(monte!.center[0]).toBeCloseTo(-96.7680012, 6);
    expect(monte!.center[1]).toBeCloseTo(17.0439487, 6);

    // Misma matriz del renderer: con heading 0 el norte del modelo es -Z. En el
    // marco Mercator del visor el eje largo de la huella mide 3.669 grados
    // horario desde el norte (3.038 en cuadricula UTM 14N).
    const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, 0, 0, 0, 1, monte!.heading_deg);
    const north = new Vector3(0, 0, -1).applyMatrix4(matrix);
    expect((Math.atan2(north.x, -north.y) * 180) / Math.PI).toBeCloseTo(3.67, 6);
    const east = new Vector3(1, 0, 0).applyMatrix4(matrix);
    expect((Math.atan2(east.x, -east.y) * 180) / Math.PI).toBeCloseTo(93.67, 6);
    // Rumbo medio (ponderado por area, mod 90) en Mercator de las 35 huellas
    // reales de city.pmtiles dentro de la huella, sin el anillo de talud 95800
    // ni las huellas menores a 100 m2: 4.503 grados. Error 0.83 grados (< 1).
    expect(Math.abs(monte!.heading_deg! - 4.503)).toBeLessThan(1);
  });
});


describe('orientación real de landmarks (Teatro Macedonio Alcalá)', () => {
  // Measured minimum rotated rectangle of building id 179700 in city.pmtiles z16,
  // local ground ENU metres relative to landmark center [-96.7234094, 17.0614311].
  const TEATRO_MRR_ENU: Array<[number, number]> = [
    [16.7571, -24.2806],
    [-25.8403, -15.4976],
    [-17.334, 25.7576],
    [25.2633, 16.9746],
  ];
  // Structural footprint MRR in model metres (huella OSM way 253378452).
  const TEATRO_PLAN_CORNERS: Array<[number, number]> = [
    [-22.1441, -21.732],
    [21.2691, -21.732],
    [21.2691, 20.4306],
    [-22.1441, 20.4306],
  ];
  const TEATRO_HEADING = 11.68;

  function teatroCornersEnu(headingDeg: number): Array<[number, number]> {
    const scale = meterInMercatorCoordinateUnits(17.0614311);
    const tx = 0.123456;
    const ty = 0.654321;
    const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, 0, scale, headingDeg);
    return TEATRO_PLAN_CORNERS.map(([x, z]) => {
      const v = new Vector3(x, 0, z).applyMatrix4(matrix);
      return [(v.x - tx) / scale, -(v.y - ty) / scale];
    });
  }

  function teatroMaxCornerError(headingDeg: number): number {
    const corners = teatroCornersEnu(headingDeg);
    return Math.max(
      ...TEATRO_MRR_ENU.map(([mx, my]) => Math.min(...corners.map(([cx, cy]) => Math.hypot(mx - cx, my - cy)))),
    );
  }

  it('el índice trae el Teatro con model true, centro de huella y heading_deg 11.68', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const teatro = parsed.value.items.find((l) => l.id === 'teatro-macedonio-alcala');
    expect(teatro).toBeDefined();
    expect(teatro?.model).toBe(true);
    expect(teatro?.height_m).toBeNull();
    expect(teatro?.heading_deg).toBeCloseTo(TEATRO_HEADING, 6);
    expect(teatro?.center[0]).toBeCloseTo(-96.7234094, 6);
    expect(teatro?.center[1]).toBeCloseTo(17.0614311, 6);
  });

  it('el giro sale de los lados de la huella y coincide con el edificio 179700 a menos de 1 grado y 1 m', () => {
    const edgeAngle = (Math.atan2(TEATRO_MRR_ENU[1][1] - TEATRO_MRR_ENU[0][1], TEATRO_MRR_ENU[1][0] - TEATRO_MRR_ENU[0][0]) * 180) / Math.PI;
    const measuredHeading = -(((edgeAngle + 45) % 90) - 45);
    // MRR edge angle CCW from east is -11.6503 deg -> heading clockwise from north 11.6503 deg.
    expect(Math.abs(measuredHeading - TEATRO_HEADING)).toBeLessThan(1);
    const error = teatroMaxCornerError(TEATRO_HEADING);
    expect(error).toBeLessThan(1);
    // Wrong rotation (north-aligned or opposite sign) fails by more than 1 m.
    expect(teatroMaxCornerError(0)).toBeGreaterThan(1);
    expect(teatroMaxCornerError(-TEATRO_HEADING)).toBeGreaterThan(1);
  });
});


describe('orientación real de landmarks (Catedral de Oaxaca)', () => {
  // Medido en public/data/city.pmtiles (capa buildings z16, edificio 173079) en
  // ENU local respecto a landmarks/index.json center [-96.725026, 17.061542].
  const PMTILES_173079_MRR_ENU: Array<[number, number]> = [
    [40.652, 25.0295],
    [26.6654, -41.7638],
    [-50.4256, -25.6208],
    [-36.439, 41.1725],
  ];
  const PMTILES_173079_LONG_AZ = 101.8269;
  const PMTILES_173079_CENTROID_ENU: [number, number] = [-0.0258, 0.0564];
  // Caja MRR de la huella OSM way 121991412 en ejes del modelo (x=u, z=-v);
  // sus lados miden 78.74 x 68.19 m y el giro se calcula con sus lados.
  const HUELLA_MRR_XZ = { xmin: -44.045, xmax: 34.699, zmin: -32.769, zmax: 35.422 };

  function catedralPlanCornersEnu(headingDeg: number, tx = 0, ty = 0, scale = 1): Array<[number, number]> {
    const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, 0, scale, headingDeg);
    const { xmin, xmax, zmin, zmax } = HUELLA_MRR_XZ;
    const plan: Array<[number, number]> = [[xmin, zmin], [xmax, zmin], [xmax, zmax], [xmin, zmax]];
    return plan.map(([x, z]) => {
      const v = new Vector3(x, 0, z).applyMatrix4(matrix);
      return [(v.x - tx) / scale, -(v.y - ty) / scale];
    });
  }

  function maxCatedralCornerError(model: Array<[number, number]>, measured: Array<[number, number]>): number {
    return Math.max(
      ...measured.map(([mx, my]) => Math.min(...model.map(([cx, cy]) => Math.hypot(mx - cx, my - cy)))),
    );
  }

  it('public/landmarks/index.json trae catedral con modelo, height_m null y heading_deg 11.89', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.value.dropped).toBe(0);
    const catedral = parsed.value.items.find((l) => l.id === 'catedral');
    expect(catedral?.model).toBe(true);
    expect(catedral?.heading_deg).toBeCloseTo(11.89, 6);
    expect(catedral?.height_m).toBeNull();
    expect(catedral?.description).toContain('25.7 m es estimada con una foto, no medida');
    expect(catedral?.description).toContain('esquema');
  });

  it('el giro 11.89° alinea la planta con el edificio real 173079 (< 1 grado y < 1 m)', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const catedral = parsed.value.items.find((l) => l.id === 'catedral')!;
    const heading = catedral.heading_deg ?? 0;
    const [, lat] = catedral.center;
    const scale = meterInMercatorCoordinateUnits(lat);
    const tx = 0.23456789;
    const ty = 0.81234567;
    const corners = catedralPlanCornersEnu(heading, tx, ty, scale);
    const error = maxCatedralCornerError(corners, PMTILES_173079_MRR_ENU);
    expect(error).toBeLessThan(1.0);
    expect(error).toBeGreaterThan(0.0);

    // El origen del modelo coincide con el centroide del edificio 173079 (< 1 m).
    const dCent = Math.hypot(PMTILES_173079_CENTROID_ENU[0], PMTILES_173079_CENTROID_ENU[1]);
    expect(dCent).toBeLessThan(1.0);

    // El lado largo de la planta (eje +X del modelo) tiene azimut 101.89°, a < 1°
    // del lado largo medido del edificio 173079 (101.8269°).
    const [e0, n0] = corners[0];
    const [e1, n1] = corners[1];
    const az = ((Math.atan2(e1 - e0, n1 - n0) * 180) / Math.PI + 360) % 360;
    expect(az).toBeCloseTo(101.89, 1);
    expect(Math.abs(az - PMTILES_173079_LONG_AZ)).toBeLessThan(1.0);

    // El giro con signo opuesto y el giro cero no ajustan la huella.
    expect(maxCatedralCornerError(catedralPlanCornersEnu(-heading), PMTILES_173079_MRR_ENU)).toBeGreaterThan(1.0);
    expect(maxCatedralCornerError(catedralPlanCornersEnu(0), PMTILES_173079_MRR_ENU)).toBeGreaterThan(1.0);
  });
});


// T19: Basílica de Nuestra Señora de la Soledad, Oaxaca.
// Planta y giro medidos contra la huella OSM way 155296070 y el edificio real
// 174106 de public/data/city.pmtiles (ENU conforme de Mercator relativo a
// center = [-96.7301915, 17.0635006]). heading_deg = 9.5549° horario desde el norte.
const SOLEDAD_MODEL_FOOTPRINT_XZ: Array<[number, number]> = [
  [-0.288, 6.893],
  [28.666, 6.896],
  [28.657, -11.492],
  [0.081, -11.491],
  [0.083, -15.453],
  [-20.95, -15.457],
  [-20.951, -8.921],
  [-20.956, 12.076],
  [-20.953, 18.951],
  [-0.288, 18.949],
];

const SOLEDAD_PMTILES_174106_ENU: Array<[number, number]> = [
  [-23.7611, -15.1717],
  [-18.0523, 18.7955],
  [2.642, 15.2275],
  [1.9284, 11.3741],
  [30.1868, 6.5216],
  [27.1897, -11.6037],
  [-1.4969, -6.7513],
  [-3.4949, -18.597],
];

const SOLEDAD_REAL_LONG_BEARING_DEG = 99.593;

function soledadPlanEnu(
  headingDeg: number,
  tx = 0,
  ty = 0,
  tz = 0,
  scale = 1,
): Array<[number, number]> {
  const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, tz, scale, headingDeg);
  return SOLEDAD_MODEL_FOOTPRINT_XZ.map(([x, z]) => {
    const v = new Vector3(x, 0, z).applyMatrix4(matrix);
    return [(v.x - tx) / scale, -(v.y - ty) / scale];
  });
}

function soledadPointSegmentDistance(
  p: [number, number],
  a: [number, number],
  b: [number, number],
): number {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  return Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy));
}

function soledadRingDistance(points: Array<[number, number]>, ring: Array<[number, number]>): number {
  let worst = 0;
  for (const p of points) {
    let best = Infinity;
    for (let i = 0; i < ring.length; i++) {
      best = Math.min(best, soledadPointSegmentDistance(p, ring[i], ring[(i + 1) % ring.length]));
    }
    worst = Math.max(worst, best);
  }
  return worst;
}

describe('orientación de la Basílica de la Soledad (T19)', () => {
  it('el índice trae la Soledad con heading 9.5549, centro de huella y altura sin publicar', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const soledad = parsed.value.items.find((l) => l.id === 'soledad');
    expect(soledad).toBeDefined();
    expect(soledad!.center).toEqual([-96.7301915, 17.0635006]);
    expect(soledad!.heading_deg).toBeCloseTo(9.5549, 3);
    expect(soledad!.model).toBe(true);
    expect(soledad!.height_m).toBeNull();
    expect(soledad!.description).toContain('medida por este proyecto con el modelo de superficie de INEGI');
  });

  it('la planta girada coincide con el edificio real 174106 a menos de 1 m y 1 grado', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const heading = parsed.value.items.find((l) => l.id === 'soledad')!.heading_deg ?? 0;
    const scale = meterInMercatorCoordinateUnits(17.0635006);
    const modelEnu = soledadPlanEnu(heading, 0.2345, 0.8123, -0.0001, scale);
    const err =
      Math.max(
        soledadRingDistance(SOLEDAD_PMTILES_174106_ENU, modelEnu),
        soledadRingDistance(modelEnu, SOLEDAD_PMTILES_174106_ENU),
      );
    expect(err).toBeLessThan(1.0);

    const axisMatrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, 0, 0, 0, 1, heading);
    const axis = new Vector3(1, 0, 0).applyMatrix4(axisMatrix);
    const bearing = (Math.atan2(axis.x, -axis.y) * 180) / Math.PI;
    const diff = Math.abs(((bearing - SOLEDAD_REAL_LONG_BEARING_DEG + 540) % 360) - 180);
    expect(diff).toBeLessThan(1.0);
    // Fachada al oriente, no al norte ni al poniente
    expect(axis.x).toBeGreaterThan(0.9);
    expect(Math.abs(axis.y)).toBeLessThan(0.25);
  });

  it('heading 0 y el signo opuesto no ajustan a la huella real', () => {
    const bad0 = soledadPlanEnu(0);
    const err0 = soledadRingDistance(SOLEDAD_PMTILES_174106_ENU, bad0);
    expect(err0).toBeGreaterThan(1.0);
    const bad = soledadPlanEnu(-9.5549);
    const errBad = soledadRingDistance(SOLEDAD_PMTILES_174106_ENU, bad);
    expect(errBad).toBeGreaterThan(1.0);
  });
});


// T09: Auditorio Guelaguetza. Rectangulo minimo orientado del edificio 174857
// (Overture/OSM en public/data/city.pmtiles z16), en ENU metros respecto al
// centroide de la huella [-96.7309682, 17.0687644]. Lado largo 136.21 m a
// 36.414 grados; heading_deg = 36.414 - 90 = -53.586 (redondeado -53.59).
const AUDITORIO_BUILDING_MRR_ENU: Array<[number, number]> = [
  [-7.8466, 89.2844],
  [88.3089, 18.4481],
  [7.488, -91.2608],
  [-88.6675, -20.4245],
];
const AUDITORIO_LOCAL_MRR_CORNERS: Array<[number, number]> = [
  [-68.977962, -59.338275],
  [67.234649, -59.338275],
  [67.234649, 60.143941],
  [-68.977962, 60.143941],
];

describe('orientación real de landmarks (Auditorio Guelaguetza)', () => {
  it('el índice trae centro, altura 55 m y heading_deg -53.59 calculado de la huella', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const aud = parsed.value.items.find((l) => l.id === 'auditorio-guelaguetza');
    expect(aud).toBeTruthy();
    if (!aud) return;
    expect(aud.model).toBe(true);
    expect(aud.height_m).toBe(55);
    expect(aud.center[0]).toBeCloseTo(-96.7309682, 6);
    expect(aud.center[1]).toBeCloseTo(17.0687644, 6);
    expect(aud.heading_deg).toBeCloseTo(-53.59, 2);
    // giro medido contra el edificio 174857 de city.pmtiles (< 1 grado)
    const measuredAzLongDeg = 36.41417220659588;
    expect(Math.abs((aud.heading_deg ?? 0) + 90 - measuredAzLongDeg)).toBeLessThan(1);
  });

  it('las esquinas del plan rotadas con la matriz del renderer caen a <1 m del edificio real', () => {
    const parsed = parseLandmarks(indexJson);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    const aud = parsed.value.items.find((l) => l.id === 'auditorio-guelaguetza')!;
    const heading = aud.heading_deg ?? 0;
    const scale = meterInMercatorCoordinateUnits(aud.center[1]);
    const tx = 0.31;
    const ty = 0.72;
    const tz = 0.00004;
    const matrix = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, tz, scale, heading);
    const corners = AUDITORIO_LOCAL_MRR_CORNERS.map(([x, z]) => {
      const v = new Vector3(x, 0, z).applyMatrix4(matrix);
      return [(v.x - tx) / scale, -(v.y - ty) / scale] as [number, number];
    });
    let worst = 0;
    for (const [mx, my] of AUDITORIO_BUILDING_MRR_ENU) {
      const nearest = Math.min(...corners.map(([cx, cy]) => Math.hypot(mx - cx, my - cy)));
      worst = Math.max(worst, nearest);
    }
    expect(worst).toBeLessThan(1);
    // el signo contrario de giro no ajusta
    const bad = buildLandmarkLocalMatrix({ Matrix4, Vector3 }, tx, ty, tz, scale, -heading);
    const badCorners = AUDITORIO_LOCAL_MRR_CORNERS.map(([x, z]) => {
      const v = new Vector3(x, 0, z).applyMatrix4(bad);
      return [(v.x - tx) / scale, -(v.y - ty) / scale] as [number, number];
    });
    const badWorst = Math.max(
      ...AUDITORIO_BUILDING_MRR_ENU.map(([mx, my]) =>
        Math.min(...badCorners.map(([cx, cy]) => Math.hypot(mx - cx, my - cy))),
      ),
    );
    expect(badWorst).toBeGreaterThan(1);
  });
});