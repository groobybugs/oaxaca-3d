import { describe, expect, it } from 'vitest';

// tsconfig limita types a vite/client; usamos APIs Node en tiempo de ejecución de Vitest con tipado local.
// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const fsMod = (await import('node:fs')) as { readFileSync: (p: string | URL) => Uint8Array };
// @ts-expect-error módulo nativo Node sin @types/node en tsconfig
const cpMod = (await import('node:child_process')) as {
  execFileSync: (cmd: string, args: string[], opts: { maxBuffer: number }) => Uint8Array;
};

const ZOOM = 13;
const TILE_PX = 256;
const R_MERCATOR = 6378137;

function decodeTerrariumWebP(url: URL): Float64Array {
  const raw = cpMod.execFileSync(
    'ffmpeg',
    ['-v', 'error', '-i', decodeURIComponent(url.pathname), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
    { maxBuffer: 4 * 1024 * 1024 },
  );
  expect(raw.length).toBe(TILE_PX * TILE_PX * 3);
  const out = new Float64Array(TILE_PX * TILE_PX);
  for (let i = 0; i < out.length; i++) {
    out[i] = raw[i * 3] * 256 + raw[i * 3 + 1] + raw[i * 3 + 2] / 256 - 32768;
  }
  return out;
}

function solve3(a: number[][], b: number[]): number[] {
  const m = a.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < 3; col++) {
    let piv = col;
    for (let r = col + 1; r < 3; r++) if (Math.abs(m[r][col]) > Math.abs(m[piv][col])) piv = r;
    [m[col], m[piv]] = [m[piv], m[col]];
    const div = m[col][col];
    for (let k = col; k < 4; k++) m[col][k] /= div;
    for (let r = 0; r < 3; r++) {
      if (r === col) continue;
      const f = m[r][col];
      for (let k = col; k < 4; k++) m[r][k] -= f * m[col][k];
    }
  }
  return [m[0][3], m[1][3], m[2][3]];
}

describe('relieve real INEGI en la tesela z13 del Zócalo', () => {
  it('el piso del Zócalo, Alameda y Catedral no se desvía de un plano más de 2 m en total', () => {
    const lon0 = -96.7253;
    const lat0 = 17.0606;
    const n = 2 ** ZOOM;
    const xTile = Math.floor(((lon0 + 180) / 360) * n);
    const latRad = (lat0 * Math.PI) / 180;
    const yTile = Math.floor(((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n);
    const tileUrl = new URL(`../public/data/dem/${ZOOM}/${xTile}/${yTile}.webp`, import.meta.url);
    const dem = decodeTerrariumWebP(tileUrl);

    const world = Math.PI * 2 * R_MERCATOR;
    const span = world / n;
    const left = xTile * span - world / 2;
    const top = world / 2 - yTile * span;

    const cols = 15;
    const rows = 20;
    const lonMin = -96.7259;
    const lonMax = -96.7247;
    const latMin = 17.0601;
    const latMax = 17.0622;
    const zs: number[] = [];
    const is: number[] = [];
    const js: number[] = [];
    for (let j = 0; j < rows; j++) {
      const lat = latMin + ((latMax - latMin) * j) / (rows - 1);
      const my = R_MERCATOR * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
      for (let i = 0; i < cols; i++) {
        const lon = lonMin + ((lonMax - lonMin) * i) / (cols - 1);
        const mx = (lon * Math.PI * R_MERCATOR) / 180;
        const fx = ((mx - left) / span) * TILE_PX - 0.5;
        const fy = ((top - my) / span) * TILE_PX - 0.5;
        const x0 = Math.min(Math.max(Math.floor(fx), 0), TILE_PX - 2);
        const y0 = Math.min(Math.max(Math.floor(fy), 0), TILE_PX - 2);
        const u = Math.min(Math.max(fx - x0, 0), 1);
        const v = Math.min(Math.max(fy - y0, 0), 1);
        const h00 = dem[y0 * TILE_PX + x0];
        const h01 = dem[y0 * TILE_PX + x0 + 1];
        const h10 = dem[(y0 + 1) * TILE_PX + x0];
        const h11 = dem[(y0 + 1) * TILE_PX + x0 + 1];
        zs.push((h00 * (1 - u) + h01 * u) * (1 - v) + (h10 * (1 - u) + h11 * u) * v);
        is.push(i);
        js.push(j);
      }
    }

    // Ajuste mínimos cuadrados z = a*i + b*j + c (la rejilla lon/lat es regular, equivale al plano en lon/lat).
    const nPts = zs.length;
    const sii = is.reduce((acc, v) => acc + v * v, 0);
    const sjj = js.reduce((acc, v) => acc + v * v, 0);
    const sij = is.reduce((acc, v, k) => acc + v * js[k], 0);
    const si = is.reduce((acc, v) => acc + v, 0);
    const sj = js.reduce((acc, v) => acc + v, 0);
    const sz = zs.reduce((acc, v) => acc + v, 0);
    const siz = zs.reduce((acc, v, k) => acc + v * is[k], 0);
    const sjz = zs.reduce((acc, v, k) => acc + v * js[k], 0);
    const [a, b, c] = solve3(
      [[sii, sij, si], [sij, sjj, sj], [si, sj, nPts]],
      [siz, sjz, sz],
    );

    let minR = Infinity;
    let maxR = -Infinity;
    let sum = 0;
    const resid = zs.map((z, k) => {
      const r = z - (a * is[k] + b * js[k] + c);
      minR = Math.min(minR, r);
      maxR = Math.max(maxR, r);
      sum += r;
      return r;
    });
    const mean = sum / nPts;
    const std = Math.sqrt(resid.reduce((acc, r) => acc + (r - mean) ** 2, 0) / nPts);
    const total = maxR - minR;
    expect(total, `desvio contra plano total=${total.toFixed(3)} m, std=${std.toFixed(3)} m`).toBeLessThanOrEqual(2.0);
  });
});
