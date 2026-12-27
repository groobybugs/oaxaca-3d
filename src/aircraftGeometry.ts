/** Aeronaves low poly con colores por vértice. Metros reales; +Z al frente, +Y arriba, +X a la izquierda. */
export type Vec = readonly [number, number, number];

export interface CraftMesh {
  positions: Float32Array;
  normals: Float32Array;
  colors: Float32Array;
  triangles: number;
}

/** Hélice o rotor: centro en el marco de la nave, radio y eje de giro. */
export interface Spinner {
  at: Vec;
  radius: number;
  axis: 'z' | 'y' | 'x';
  blades: 1 | 2;
}

export interface CraftModel {
  mesh: CraftMesh;
  spinners: readonly Spinner[];
  /** Radio de la sombra. */
  shadow: number;
}

export type CraftKind = 'airliner' | 'regional' | 'turboprop' | 'heli' | 'heliLarge';

// Livery deliberately generic: white/grey aircraft, no airline names, colours or logos.
const WHITE = 0xf3f2ee;
const LIGHT = 0xc9cdd1;
const GLASS = 0x27343f;
const DARK = 0x3a3f44;
const TIRE = 0x1b1d1f;

const channel = (v: number): number => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
const linear = (hex: number): Vec => [channel(((hex >> 16) & 255) / 255), channel(((hex >> 8) & 255) / 255), channel((hex & 255) / 255)];

type Ring = readonly [z: number, rx: number, ry: number, cy?: number, cx?: number];

class Builder {
  private p: number[] = [];
  private n: number[] = [];
  private c: number[] = [];

  /** Triángulo con normal plana orientada hacia afuera de `inside`. */
  tri(a: Vec, b: Vec, c: Vec, inside: Vec, hex: number): void {
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
    const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz);
    if (len < 1e-7) return;
    const flip = nx * (a[0] - inside[0]) + ny * (a[1] - inside[1]) + nz * (a[2] - inside[2]) < 0;
    const k = (flip ? -1 : 1) / len;
    nx *= k; ny *= k; nz *= k;
    const color = linear(hex);
    for (const v of flip ? [a, c, b] : [a, b, c]) {
      this.p.push(v[0], v[1], v[2]);
      this.n.push(nx, ny, nz);
      this.c.push(color[0], color[1], color[2]);
    }
  }

  quad(a: Vec, b: Vec, c: Vec, d: Vec, inside: Vec, hex: number): void {
    this.tri(a, b, c, inside, hex);
    this.tri(a, c, d, inside, hex);
  }

  /** Cuerpo de ocho lados a lo largo de Z. `paint` recibe el tramo y el lado (0 a 7, desde la izquierda y hacia arriba). */
  tube(rings: readonly Ring[], paint: (segment: number, side: number) => number): void {
    const at = (r: Ring, k: number): Vec => {
      const angle = (k / 8) * Math.PI * 2 - Math.PI / 8;
      return [(r[4] ?? 0) + Math.cos(angle) * r[1], (r[3] ?? 0) + Math.sin(angle) * r[2], r[0]];
    };
    for (let i = 0; i < rings.length - 1; i++) {
      const r = rings[i];
      const q = rings[i + 1];
      const inside: Vec = [((r[4] ?? 0) + (q[4] ?? 0)) / 2, ((r[3] ?? 0) + (q[3] ?? 0)) / 2, (r[0] + q[0]) / 2];
      for (let k = 0; k < 8; k++) this.quad(at(r, k), at(r, k + 1), at(q, k + 1), at(q, k), inside, paint(i, k));
    }
  }

  /** Sólido de ocho vértices: cara a (0-3) y cara b (4-7) en el mismo orden. */
  hexa(v: readonly Vec[], hex: number): void {
    const inside: [number, number, number] = [0, 0, 0];
    for (const p of v) for (let i = 0; i < 3; i++) inside[i] += p[i] / 8;
    for (const [a, b, c, d] of [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]) {
      this.quad(v[a], v[b], v[c], v[d], inside, hex);
    }
  }

  box(x: number, y: number, z: number, w: number, h: number, l: number, hex: number): void {
    const X = w / 2, Y = h / 2, Z = l / 2;
    this.hexa([
      [x - X, y - Y, z - Z], [x + X, y - Y, z - Z], [x + X, y - Y, z + Z], [x - X, y - Y, z + Z],
      [x - X, y + Y, z - Z], [x + X, y + Y, z - Z], [x + X, y + Y, z + Z], [x - X, y + Y, z + Z],
    ], hex);
  }

  /** Par de alas o estabilizador: raíz y punta con borde de ataque, borde de salida y altura; punta de color. */
  wings(x0: number, x1: number, root: Vec, tip: Vec, thick: number, hex: number, tipHex: number): void {
    const section = (f: number, side: number): Vec[] => {
      const x = (x0 + (x1 - x0) * f) * side;
      const lead = root[0] + (tip[0] - root[0]) * f;
      const trail = root[1] + (tip[1] - root[1]) * f;
      const y = root[2] + (tip[2] - root[2]) * f;
      const t = (thick * (1 - 0.5 * f)) / 2;
      return [[x, y - t, lead], [x, y - t, trail], [x, y + t, trail], [x, y + t, lead]];
    };
    for (const side of [1, -1]) {
      this.hexa([...section(0, side), ...section(0.88, side)], hex);
      this.hexa([...section(0.88, side), ...section(1, side)], tipHex);
    }
  }

  /** Aleta vertical: base y punta con borde de ataque, borde de salida y altura. */
  fin(base: Vec, tip: Vec, thick: number, hex: number, x = 0): void {
    const t = thick / 2;
    this.hexa([
      [x - t, base[2], base[0]], [x + t, base[2], base[0]], [x + t, base[2], base[1]], [x - t, base[2], base[1]],
      [x - t, tip[2], tip[0]], [x + t, tip[2], tip[0]], [x + t, tip[2], tip[1]], [x - t, tip[2], tip[1]],
    ], hex);
  }

  build(): CraftMesh {
    return {
      positions: Float32Array.from(this.p),
      normals: Float32Array.from(this.n),
      colors: Float32Array.from(this.c),
      triangles: this.p.length / 9,
    };
  }
}

/** Dos tonos neutros, ventanillas en los costados (lados 0 y 4) y panza clara. */
const livery = (accent: number, windows: ReadonlySet<number>, windshield: number) => (segment: number, side: number): number => {
  if (segment === windshield && side >= 1 && side <= 3) return GLASS;
  if (windows.has(segment) && (side === 0 || side === 4)) return GLASS;
  return side === 0 || side === 4 ? accent : side > 4 ? 0xd8d9d6 : WHITE;
};

function nacelle(b: Builder, x: number, y: number, z0: number, z1: number, r: number): void {
  b.tube([
    [z0, r * 0.72, r * 0.72, y, x],
    [z0 - r * 0.35, r * 0.88, r * 0.88, y, x],
    [z1 + r * 0.55, r * 0.88, r * 0.88, y, x],
    [z1, r * 0.58, r * 0.58, y, x],
  ], (i) => (i === 0 || i === 2 ? DARK : LIGHT));
}

/** Airbus A320-size narrow-body jet: 37.6 m long, 35.8 m span. */
function airliner(): CraftModel {
  const b = new Builder();
  b.tube([
    [-18.8, 0.12, 0.16, 3.45], [-17.6, 0.70, 0.85, 3.35], [-15.0, 1.35, 1.50, 3.35],
    [-10.0, 1.95, 2.00, 3.35], [0.0, 2.00, 2.00, 3.35], [9.0, 2.00, 2.00, 3.35],
    [14.0, 1.90, 1.90, 3.30], [17.0, 1.15, 1.20, 3.10], [18.8, 0.14, 0.16, 2.95],
  ], livery(LIGHT, new Set([3, 4, 5]), 6));
  b.wings(0, 17.9, [3.6, -3.4, 2.85], [-3.8, -5.0, 3.50], 0.38, WHITE, LIGHT);
  b.wings(0, 6.1, [-15.2, -18.0, 5.20], [-16.2, -18.5, 5.45], 0.26, WHITE, LIGHT);
  b.fin([-10.8, -17.4, 5.15], [-16.2, -18.7, 11.65], 0.50, LIGHT);
  for (const s of [1, -1]) {
    nacelle(b, 5.7 * s, 2.25, 4.2, -2.2, 0.95);
    b.box(3.25 * s, 0.55, -1.8, 0.55, 1.10, 1.15, TIRE);
    b.box(3.25 * s, 1.45, -1.8, 0.14, 1.0, 0.20, DARK);
    b.box(2.25 * s, 0.62, -1.5, 0.75, 0.10, 0.18, LIGHT);
  }
  b.box(0, 0.38, 12.8, 0.40, 0.76, 0.90, TIRE);
  b.box(0, 0.95, 12.8, 0.12, 0.7, 0.18, DARK);
  return { mesh: b.build(), spinners: [], shadow: 15.5 };
}

/** Embraer E190-size regional jet: 36.2 m long, 28.7 m span. */
function regional(): CraftModel {
  const b = new Builder();
  b.tube([
    [-18.1, 0.10, 0.12, 3.10], [-16.8, 0.70, 0.80, 3.05], [-13.5, 1.35, 1.45, 3.00],
    [-8.0, 1.72, 1.78, 2.95], [0.0, 1.75, 1.80, 2.95], [8.0, 1.75, 1.80, 2.95],
    [12.5, 1.60, 1.65, 2.90], [15.8, 0.95, 1.00, 2.75], [18.1, 0.12, 0.14, 2.60],
  ], livery(LIGHT, new Set([2, 3, 4]), 6));
  b.wings(0, 14.35, [3.2, -2.8, 2.55], [-2.6, -3.9, 3.05], 0.32, WHITE, LIGHT);
  b.wings(0, 5.0, [-14.4, -17.2, 4.70], [-15.2, -17.6, 4.90], 0.22, WHITE, LIGHT);
  b.fin([-10.2, -16.8, 4.60], [-15.2, -17.9, 10.50], 0.42, LIGHT);
  for (const s of [1, -1]) {
    nacelle(b, 4.3 * s, 2.00, 3.4, -1.8, 0.82);
    b.box(2.85 * s, 0.50, -1.3, 0.48, 1.00, 1.02, TIRE);
    b.box(2.85 * s, 1.30, -1.3, 0.12, 0.9, 0.18, DARK);
    b.box(2.0 * s, 0.57, -1.0, 0.65, 0.09, 0.16, LIGHT);
  }
  b.box(0, 0.34, 12.2, 0.36, 0.68, 0.82, TIRE);
  b.box(0, 0.82, 12.2, 0.11, 0.6, 0.16, DARK);
  return { mesh: b.build(), spinners: [], shadow: 13.0 };
}

/** Cessna 208B Grand Caravan-size single turboprop: 12.7 m long, 15.9 m span. */
function turboprop(): CraftModel {
  const b = new Builder();
  b.tube([
    [-6.35, 0.08, 0.12, 2.55], [-5.90, 0.35, 0.42, 2.45], [-4.20, 0.72, 0.82, 2.25],
    [-1.50, 0.82, 0.95, 2.15], [2.20, 0.82, 0.95, 2.15], [4.00, 0.72, 0.80, 2.05],
    [5.50, 0.50, 0.55, 1.98], [6.35, 0.12, 0.14, 1.95],
  ], livery(LIGHT, new Set([3, 4]), 6));
  b.wings(0, 7.95, [2.4, -0.1, 3.25], [1.4, -0.5, 3.45], 0.24, WHITE, LIGHT);
  b.wings(0, 2.65, [-5.0, -6.25, 3.15], [-5.45, -6.35, 3.30], 0.14, WHITE, LIGHT);
  b.fin([-4.8, -6.20, 2.80], [-5.7, -6.35, 5.00], 0.22, LIGHT);
  for (const s of [1, -1]) {
    b.box(1.55 * s, 0.33, 0.4, 0.25, 0.66, 0.72, TIRE);
    b.box(1.55 * s, 1.05, 0.4, 0.10, 0.85, 0.14, DARK);
  }
  b.box(0, 0.27, 4.2, 0.18, 0.54, 0.50, TIRE);
  b.box(0, 0.70, 4.2, 0.10, 0.45, 0.12, DARK);
  b.box(0, 1.98, 6.26, 0.18, 0.18, 0.18, DARK);
  return { mesh: b.build(), spinners: [{ at: [0, 1.98, 6.55], radius: 1.35, axis: 'z', blades: 1 }], shadow: 6.5 };
}

function helicopter(k: number, accent: number): CraftModel {
  const b = new Builder();
  b.tube([
    [-6.4 * k, 0.1 * k, 0.14 * k, 2.0 * k], [-1.9 * k, 0.24 * k, 0.3 * k, 1.85 * k], [-1.0 * k, 0.72 * k, 0.86 * k, 1.5 * k], [0.4 * k, 0.86 * k, 1.0 * k, 1.45 * k],
    [1.5 * k, 0.78 * k, 0.86 * k, 1.35 * k], [2.4 * k, 0.4 * k, 0.4 * k, 1.05 * k], [2.65 * k, 0.06 * k, 0.08 * k, 1.0 * k],
  ], (i, side) => {
    if (i === 4 && side <= 4) return GLASS;
    if (i === 3 && (side === 1 || side === 3)) return GLASS;
    if (i === 0) return side >= 1 && side <= 3 ? accent : WHITE;
    return side === 0 || side === 4 || side === 2 ? accent : WHITE;
  });
  b.box(0, 2.62 * k, 0, 0.7 * k, 0.5 * k, 1.5 * k, DARK);
  b.box(0, 2.98 * k, 0.1 * k, 0.14 * k, 0.4 * k, 0.14 * k, DARK);
  b.fin([-5.9 * k, -6.6 * k, 1.9 * k], [-6.4 * k, -6.9 * k, 3.1 * k], 0.12 * k, accent);
  b.wings(0, 1.1 * k, [-5.0 * k, -5.5 * k, 2.0 * k], [-5.1 * k, -5.5 * k, 2.0 * k], 0.08 * k, WHITE, accent);
  for (const s of [1, -1]) {
    b.box(1.0 * k * s, 0.08 * k, 0.4 * k, 0.12 * k, 0.12 * k, 3.4 * k, DARK);
    for (const z of [1.2, -0.4]) b.box(0.86 * k * s, 0.4 * k, z * k, 0.1 * k, 0.62 * k, 0.1 * k, DARK);
  }
  return {
    mesh: b.build(),
    spinners: [{ at: [0, 3.18 * k, 0.1 * k], radius: 5 * k, axis: 'y', blades: 2 }, { at: [0.2 * k, 2.5 * k, -6.5 * k], radius: 0.85 * k, axis: 'x', blades: 1 }],
    shadow: 3.4 * k,
  };
}

export function buildCraft(kind: CraftKind): CraftModel {
  if (kind === 'airliner') return airliner();
  if (kind === 'regional') return regional();
  if (kind === 'turboprop') return turboprop();
  return kind === 'heli' ? helicopter(1, LIGHT) : helicopter(1.18, DARK);
}
