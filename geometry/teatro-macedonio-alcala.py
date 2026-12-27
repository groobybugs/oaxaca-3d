#!/usr/bin/env python3
"""Reproducible Oaxaca 3D mesh for the Teatro Macedonio Alcala.

Measured inputs (sources):
  - Footprint: OSM way 253378452 (16 vertices), area 1718.98 m2, centroid
    [-96.7234094, 17.0614311], sides 43.41 m x 42.16 m rotated 11.68 deg
    clockwise from north (way in pipeline/source/osm_lugares.json; matches
    city.pmtiles building 179700 to 0.03 deg and 0.015 m).
  - Heights: project measurement from INEGI Modelo Digital de Elevacion de
    superficie y terreno 1.5 m, 2019-2021 (https://www.inegi.org.mx/app/mapas/): body 14 to 16 m, hall
    about 19.5 m, stage box 22.1 m maximum in the southeast, northwest corner
    maximum 19.3 m (smoothed). Model: body cornice 14.75 m, balustrade 15.95 m,
    hall ridge 19.80 m, stage box 22.0 m, dome lantern 20.95 m and mast to
    22.00 m (same overall height as the stage box).
  - Cited architecture: three doors with stilted green cantera arches at the
    corner, upper Corinthian columns, linteled openings with pediments,
    balustrade, metal dome (Wikipedia; Oaxaca Mio; IUGS for green tuff).

Schematic (not surveyed): bay layout and counts, opening profiles, columns,
dome profile, frieze lettering, iron balconies, urns, sculpture and reliefs,
roof and stage box shape, decorative details, colors. All textures are original
procedural PNGs generated with the Python standard library.

Palette from the Wikimedia Commons references (looked at only, never copied):
light gray-green rusticated cantera ground floor, white upper walls, warm
light pink cantera pilasters, cornices, frames and balustrades, dark teal
metal dome with ribs, oculi, lantern and mast, dark wood doors, light gray
metal hall roof (the INEGI recorte is a height model and does not define
material), warm light concrete azotea with slab joints and interior parapet.
Textures are drawn by code and kept lighter than the photos because the viewer
darkens the model.

Output:
  public/landmarks/teatro-macedonio-alcala/lod0.glb  (< 110 KB)
  public/landmarks/teatro-macedonio-alcala/lod1.glb  (< 250 KB)
  public/landmarks/teatro-macedonio-alcala/meta.json

Run from the repository root:
  python3 geometry/teatro-macedonio-alcala.py
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "landmarks" / "teatro-macedonio-alcala"

CENTER = (-96.7234094, 17.0614311)
HEADING_DEG = 11.68
R_EARTH = 6378137.0

# OSM way 253378452, closed ring (16 unique vertices), lon/lat order as in OSM.
HUELLA_LL = [
    (-96.7232526, 17.0612127),
    (-96.7232187, 17.0613697),
    (-96.7231753, 17.0615699),
    (-96.7234931, 17.0616324),
    (-96.7234997, 17.0616404),
    (-96.7235109, 17.0616485),
    (-96.7235230, 17.0616529),
    (-96.7235393, 17.0616539),
    (-96.7235546, 17.0616499),
    (-96.7235678, 17.0616413),
    (-96.7235756, 17.0616320),
    (-96.7235814, 17.0616183),
    (-96.7235826, 17.0616059),
    (-96.7235809, 17.0615957),
    (-96.7235770, 17.0615863),
    (-96.7236416, 17.0612896),
]

# Measured vertical dimensions (m). Only 22.0 stage box / 14-16 body / 19.3 NW
# are tied to the INEGI recorte; the rest are schematic splits.
BODY_H = 13.80
PLINTH_H = 1.15
STRING_Y0 = 6.30
STRING_Y1 = 6.55
CORNICE_Y0 = 13.80
CORNICE_Y1 = 14.75
BALUSTRADE_Y0 = 14.75
BALUSTRADE_Y1 = 15.95
HALL_EAVE = 16.40
HALL_RIDGE = 19.80
STAGE_TOP = 22.00
DOME_FINIAL = 22.00
DOME_DRUM_Y0 = 15.75
DOME_DRUM_Y1 = 16.05
DOME_APEX = 19.65

PANELS = {
    "0": "cantera_verde",
    "1": "cantera_rosa",
    "2": "cantera_rosa_lisa",
    "3": "cupula_metal",
    "4": "madera_puerta",
    "5": "vidrio",
    "6": "azotea_concreto",
    "7": "balaustrada",
    "8": "lamina_sala",
    "9": "muro_blanco",
    "10": "friso_rosa",
    "11": "barandilla",
    "12": "relieve_rosa",
}
TILE = {0: 3.6, 1: 3.0, 2: 1.5, 6: 2.4, 9: 3.6, 12: 1.5}
PBR = {
    0: (0.0, 0.92),
    1: (0.0, 0.86),
    2: (0.0, 0.80),
    3: (0.30, 0.48),
    4: (0.0, 0.72),
    5: (0.0, 0.18),
    6: (0.0, 0.85),
    7: (0.0, 0.85),
    8: (0.15, 0.50),
    9: (0.0, 0.90),
    10: (0.0, 0.80),
    11: (0.35, 0.55),
    12: (0.0, 0.82),
}
TEX_SIZE = {
    0: {0: 64, 1: 128},
    1: {0: 64, 1: 128},
    2: {0: 32, 1: 64},
    3: {0: 64, 1: 128},
    4: {0: 64, 1: 64},
    5: {0: 32, 1: 64},
    6: {0: 64, 1: 128},
    7: {0: 64, 1: 64},
    8: {0: 32, 1: 64},
    9: {0: 32, 1: 64},
    12: {0: 32, 1: 64},
}
SIZE_LIMITS = {0: 110_000, 1: 250_000}


# ---------------------------------------------------------------------------
# small vector / mesh helpers


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def unit(v):
    length = math.sqrt(dot(v, v))
    if length < 1e-12:
        raise ValueError("zero vector")
    return (v[0] / length, v[1] / length, v[2] / length)


def dist2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def clamp8(v):
    return max(0, min(255, int(round(v))))


def model_xy(lon, lat):
    lat0 = math.radians(CENTER[1])
    scale = R_EARTH * math.cos(lat0)
    east = math.radians(lon - CENTER[0]) * scale
    my = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    my0 = math.log(math.tan(math.pi / 4 + lat0 / 2))
    north = scale * (my - my0)
    h = math.radians(HEADING_DEG)
    x = east * math.cos(h) - north * math.sin(h)
    z = -east * math.sin(h) - north * math.cos(h)
    return (x, z)


FOOT = [model_xy(lon, lat) for lon, lat in HUELLA_LL]
FN = len(FOOT)
ARC = FOOT[3:15]


def poly_centroid(pts):
    area = 0.0
    cx = 0.0
    cz = 0.0
    for i in range(len(pts)):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % len(pts)]
        cr = x1 * z2 - x2 * z1
        area += cr
        cx += (x1 + x2) * cr
        cz += (z1 + z2) * cr
    area *= 0.5
    return (cx / (6.0 * area), cz / (6.0 * area))


FOOT_CENTROID = poly_centroid(FOOT)
EDGE_T = []
EDGE_N = []
EDGE_L = []
for _i in range(FN):
    _p = FOOT[_i]
    _q = FOOT[(_i + 1) % FN]
    _l = dist2(_p, _q)
    _tx, _tz = (_q[0] - _p[0]) / _l, (_q[1] - _p[1]) / _l
    _mid = ((_p[0] + _q[0]) * 0.5, (_p[1] + _q[1]) * 0.5)
    _n = (-_tz, _tx)
    if (_mid[0] - FOOT_CENTROID[0]) * _n[0] + (_mid[1] - FOOT_CENTROID[1]) * _n[1] < 0:
        _n = (_tz, -_tx)
    EDGE_T.append((_tx, _tz))
    EDGE_N.append(_n)
    EDGE_L.append(_l)


def solve3(a, b):
    m = [list(a[i]) + [b[i]] for i in range(3)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        p = m[col][col]
        for j in range(col, 4):
            m[col][j] /= p
        for r in range(3):
            if r == col:
                continue
            f = m[r][col]
            for j in range(col, 4):
                m[r][j] -= f * m[col][j]
    return [m[i][3] for i in range(3)]


def fit_circle(pts):
    a = [[0.0] * 3 for _ in range(3)]
    b = [0.0] * 3
    for x, z in pts:
        r2 = x * x + z * z
        row = (x, z, 1.0)
        for i in range(3):
            b[i] -= row[i] * r2
            for j in range(3):
                a[i][j] += row[i] * row[j]
    d, e, f = solve3(a, b)
    cx, cz = -d / 2.0, -e / 2.0
    r = math.sqrt(cx * cx + cz * cz - f)
    return cx, cz, r


ARC_CX, ARC_CZ, ARC_R = fit_circle(ARC)


class Facade:
    def __init__(self, a, b, n):
        self.a = a
        self.n = n
        self.length = dist2(a, b)
        self.t = ((b[0] - a[0]) / self.length, (b[1] - a[1]) / self.length)

    def pt(self, u, y, d=0.0):
        return (
            self.a[0] + self.t[0] * u + self.n[0] * d,
            y,
            self.a[1] + self.t[1] * u + self.n[1] * d,
        )


class TangentFrame:
    def __init__(self, angle_deg, radius):
        ang = math.radians(angle_deg)
        self.n = (math.cos(ang), math.sin(ang))
        self.t = (-math.sin(ang), math.cos(ang))
        self.o = (ARC_CX + radius * self.n[0], ARC_CZ + radius * self.n[1])

    def pt(self, u, y, d=0.0):
        return (
            self.o[0] + self.t[0] * u + self.n[0] * d,
            y,
            self.o[1] + self.t[1] * u + self.n[1] * d,
        )


N_FAC = Facade(FOOT[2], FOOT[3], EDGE_N[2])
W_FAC = Facade(FOOT[14], FOOT[15], EDGE_N[14])
S_FAC = Facade(FOOT[15], FOOT[0], EDGE_N[15])
E_FAC = Facade(FOOT[0], FOOT[2], EDGE_N[0])


def auto_uv(panel, p, n):
    if panel in (0, 1, 2, 9, 12):
        tile = TILE[panel]
        if abs(n[1]) > 0.7:
            return (p[0] / tile, -p[2] / tile)
        if abs(n[0]) > abs(n[2]):
            return (p[2] / tile, -p[1] / tile)
        return (p[0] / tile, -p[1] / tile)
    if panel in (6, 8):
        if abs(n[1]) > 0.5:
            return (p[0] / 2.4, p[2] / 2.4)
        return ((p[0] + p[2]) / 2.4, -p[1] / 2.4)
    if panel == 3:
        return (p[0] / 2.0, -p[1] / 2.0)
    return (p[0], p[1])


def auto_color(panel, p, n, mul=1.0):
    s = 1.0
    if p[1] < 1.8:
        s *= 0.88 + 0.12 * (max(0.0, p[1]) / 1.8)
    if panel != 3:
        if n[1] < -0.5:
            s *= 0.72
        elif n[1] < -0.08:
            s *= 0.86
    v = clamp8(255 * max(0.0, min(1.0, s * mul)))
    return (v, v, v, 255)


class Mesh:
    def __init__(self):
        self.pos = []
        self.nrm = []
        self.panel = []
        self.uv = []
        self.col = []
        self.tris = []

    def add_tri(self, a, b, c, panel, hint, uvs=None, shade=1.0, normals=None):
        g = cross(sub(b, a), sub(c, a))
        if dot(g, hint) < 0:
            b, c = c, b
            if uvs is not None:
                uvs = (uvs[0], uvs[2], uvs[1])
            if normals is not None:
                normals = (normals[0], normals[2], normals[1])
            if isinstance(shade, (list, tuple)):
                shade = (shade[0], shade[2], shade[1])
            g = cross(sub(b, a), sub(c, a))
        if dot(g, g) < 1e-16:
            return
        n = unit(g)
        if normals is None:
            normals = (n, n, n)
        if not isinstance(shade, (list, tuple)):
            shade = (shade, shade, shade)
        base = len(self.pos)
        for p, nv, uvv, sh in zip((a, b, c), normals, uvs or (None, None, None), shade):
            self.pos.append(p)
            self.nrm.append(unit(nv))
            self.panel.append(panel)
            self.uv.append(tuple(float(x) for x in (uvv if uvv is not None else auto_uv(panel, p, nv))))
            self.col.append(auto_color(panel, p, nv, sh))
        self.tris.append((base, base + 1, base + 2, panel))

    def quad(self, a, b, c, d, panel, hint, uvs=None, shade=1.0, normals=None):
        if uvs is None:
            self.add_tri(a, b, c, panel, hint, None, shade, None if normals is None else (normals[0], normals[1], normals[2]))
            self.add_tri(a, c, d, panel, hint, None, shade, None if normals is None else (normals[0], normals[2], normals[3]))
        else:
            self.add_tri(a, b, c, panel, hint, (uvs[0], uvs[1], uvs[2]), shade, None if normals is None else (normals[0], normals[1], normals[2]))
            self.add_tri(a, c, d, panel, hint, (uvs[0], uvs[2], uvs[3]), shade, None if normals is None else (normals[0], normals[2], normals[3]))

    def bounds(self):
        xs = [p[0] for p in self.pos]
        ys = [p[1] for p in self.pos]
        zs = [p[2] for p in self.pos]
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def miter(i, d):
    n_prev = EDGE_N[(i - 1) % FN]
    n_cur = EDGE_N[i]
    den = 1.0 + n_prev[0] * n_cur[0] + n_prev[1] * n_cur[1]
    return (
        FOOT[i][0] + d * (n_prev[0] + n_cur[0]) / den,
        FOOT[i][1] + d * (n_prev[1] + n_cur[1]) / den,
    )


def ring_vertical(mesh, edges, y0, y1, off, panel, shade=1.0, tile=None):
    cum = 0.0
    for idx in edges:
        i = idx
        j = (idx + 1) % FN
        p0 = miter(i, off)
        p1 = miter(j, off)
        seg_l = dist2(p0, p1)
        a = (p0[0], y0, p0[1])
        b = (p1[0], y0, p1[1])
        c = (p1[0], y1, p1[1])
        d = (p0[0], y1, p0[1])
        hint = (EDGE_N[i][0], 0.0, EDGE_N[i][1])
        if tile is None:
            mesh.quad(a, b, c, d, panel, hint, shade=shade)
        else:
            u0, u1 = cum / tile, (cum + seg_l) / tile
            v0, v1 = -y0 / tile, -y1 / tile
            mesh.quad(a, b, c, d, panel, hint, uvs=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=shade)
        cum += seg_l


def ring_horizontal(mesh, edges, off0, off1, y, up, panel, shade=1.0, tile=None):
    cum = 0.0
    for idx in edges:
        i = idx
        j = (idx + 1) % FN
        a = miter(i, off0)
        b = miter(j, off0)
        c = miter(j, off1)
        d = miter(i, off1)
        A = (a[0], y, a[1])
        B = (b[0], y, b[1])
        C = (c[0], y, c[1])
        D = (d[0], y, d[1])
        hint = (0.0, 1.0 if up else -1.0, 0.0)
        if tile is None:
            mesh.quad(A, B, C, D, panel, hint, shade=shade)
        else:
            seg_l = dist2(a, b)
            u0, u1 = cum / tile, (cum + seg_l) / tile
            mesh.quad(
                A, B, C, D, panel, hint,
                uvs=((u0, off0 / tile), (u1, off0 / tile), (u1, off1 / tile), (u0, off1 / tile)),
                shade=shade,
            )
            cum += seg_l


def arc_pt(vertex_index, off):
    p = FOOT[vertex_index]
    dx, dz = p[0] - ARC_CX, p[1] - ARC_CZ
    l = math.hypot(dx, dz)
    r = ARC_R + off
    return (ARC_CX + dx / l * r, ARC_CZ + dz / l * r)


def arc_ring_vertical(mesh, y0, y1, off, panel, shade=1.0, tile=None):
    cum = 0.0
    for k in range(3, 14):
        p0 = arc_pt(k, off)
        p1 = arc_pt(k + 1, off)
        seg_l = dist2(p0, p1)
        a = (p0[0], y0, p0[1])
        b = (p1[0], y0, p1[1])
        c = (p1[0], y1, p1[1])
        d = (p0[0], y1, p0[1])
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        hint = (mid[0] - ARC_CX, 0.0, mid[1] - ARC_CZ)
        if tile is None:
            mesh.quad(a, b, c, d, panel, hint, shade=shade)
        else:
            u0, u1 = cum / tile, (cum + seg_l) / tile
            v0, v1 = -y0 / tile, -y1 / tile
            mesh.quad(a, b, c, d, panel, hint, uvs=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=shade)
        cum += seg_l


def arc_ring_horizontal(mesh, off0, off1, y, up, panel, shade=1.0, tile=None):
    for k in range(3, 14):
        a = arc_pt(k, off0)
        b = arc_pt(k + 1, off0)
        c = arc_pt(k + 1, off1)
        d = arc_pt(k, off1)
        A = (a[0], y, a[1])
        B = (b[0], y, b[1])
        C = (c[0], y, c[1])
        D = (d[0], y, d[1])
        hint = (0.0, 1.0 if up else -1.0, 0.0)
        mesh.quad(A, B, C, D, panel, hint, shade=shade)


# ---------------------------------------------------------------------------
# procedural textures (stdlib PNG, no external resources)


def _palette_from_hist(hist, max_colors):
    items = list(hist.items())
    if len(items) <= max_colors:
        keys = [k for k, _ in items]
        pal = [((k[0] << 3) + 4, (k[1] << 3) + 4, (k[2] << 3) + 4) for k in keys]
        return pal, {k: i for i, k in enumerate(keys)}
    boxes = [items]
    while len(boxes) < max_colors:
        best = -1
        best_score = -1.0
        best_ch = 0
        for bi, box in enumerate(boxes):
            if len(box) < 2:
                continue
            rs = [k[0] for k, _ in box]
            gs = [k[1] for k, _ in box]
            bs = [k[2] for k, _ in box]
            ranges = (max(rs) - min(rs), max(gs) - min(gs), max(bs) - min(bs))
            ch = max(range(3), key=lambda c: ranges[c])
            total = sum(cnt for _, cnt in box)
            score = total * ranges[ch]
            if score > best_score:
                best_score = score
                best = bi
                best_ch = ch
        if best < 0:
            break
        box = boxes.pop(best)
        box.sort(key=lambda kc: kc[0][best_ch])
        total = sum(cnt for _, cnt in box)
        acc = 0
        cut = 1
        for j, (_, cnt) in enumerate(box):
            acc += cnt
            if acc >= total / 2 and j + 1 < len(box):
                cut = j + 1
                break
        boxes.append(box[:cut])
        boxes.append(box[cut:])
    pal = []
    for box in boxes:
        total = sum(cnt for _, cnt in box)
        r = sum(k[0] * cnt for k, cnt in box) / total
        g = sum(k[1] * cnt for k, cnt in box) / total
        b = sum(k[2] * cnt for k, cnt in box) / total
        pal.append((clamp8(r * 8 + 4), clamp8(g * 8 + 4), clamp8(b * 8 + 4)))
    mapping = {}
    for key, _cnt in items:
        kr, kg, kb = (key[0] << 3) + 4, (key[1] << 3) + 4, (key[2] << 3) + 4
        besti = 0
        bestd = 1 << 30
        for i, (pr, pg, pb) in enumerate(pal):
            d = (kr - pr) ** 2 + (kg - pg) ** 2 + (kb - pb) ** 2
            if d < bestd:
                bestd = d
                besti = i
        mapping[key] = besti
    return pal, mapping


def png_indexed(w, h, rgb, transparent=None):
    hist = {}
    for y in range(h):
        base = y * w
        for x in range(w):
            i = base + x
            if transparent is not None and transparent[i] == 0:
                continue
            r, g, b = rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]
            k = (r >> 3, g >> 3, b >> 3)
            hist[k] = hist.get(k, 0) + 1
    if not hist:
        hist[(0, 0, 0)] = 1
    pal, mapping = _palette_from_hist(hist, 255 if transparent is not None else 256)
    palette = list(pal)
    shift = 0
    if transparent is not None:
        palette = [(0, 0, 0)] + palette
        shift = 1
    table = bytes(c for p in palette for c in p)
    idx = bytearray()
    for y in range(h):
        row = bytearray()
        base = y * w
        for x in range(w):
            i = base + x
            if transparent is not None and transparent[i] == 0:
                row.append(0)
                continue
            r, g, b = rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]
            row.append(shift + mapping[(r >> 3, g >> 3, b >> 3)])
        idx.append(0)
        idx.extend(row)

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF
        )

    chunks = [
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0)),
        chunk(b"PLTE", table),
    ]
    if transparent is not None:
        chunks.append(chunk(b"tRNS", bytes([0] + [255] * len(pal))))
    chunks.append(chunk(b"IDAT", zlib.compress(bytes(idx), 9)))
    chunks.append(chunk(b"IEND", b""))
    return b"".join(chunks)


def hash01(x, y, seed):
    n = (int(x) * 374761393 + int(y) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def noise(x, y, seed):
    xi, yi = math.floor(x), math.floor(y)
    tx, ty = x - xi, y - yi
    tx = tx * tx * (3 - 2 * tx)
    ty = ty * ty * (3 - 2 * ty)
    a = hash01(xi, yi, seed)
    b = hash01(xi + 1, yi, seed)
    c = hash01(xi, yi + 1, seed)
    d = hash01(xi + 1, yi + 1, seed)
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


def mix(a, b, t):
    return (a[0] * (1 - t) + b[0] * t, a[1] * (1 - t) + b[1] * t, a[2] * (1 - t) + b[2] * t)


def tex_muro(size):
    """Cantera verde grisacea clara, sillar almohadillado rustico; tile 3.6 m."""
    out = bytearray()
    cols, rows = 4, 6
    base = (209, 236, 233)
    bw, bh = size // cols, size // rows
    for y in range(size):
        for x in range(size):
            row = y // bh
            ly = y % bh
            offset = bw // 2 if row & 1 else 0
            sx = (x + offset) % size
            col = sx // bw
            lx = sx % bw
            var = (hash01(col, row, 7) - 0.5) * 10.0
            if lx < 3 or ly < 3:
                g = (noise(x * 0.3, y * 0.3, 11) - 0.5) * 4.0
                rgb = (base[0] - 18 + g, base[1] - 21 + g, base[2] - 19 + g)
            else:
                sh = 0.0
                if ly < 6:
                    sh += 8.0
                elif ly > bh - 7:
                    sh -= 12.0
                if lx < 5:
                    sh += 4.0
                elif lx > bw - 6:
                    sh -= 8.0
                cx = (lx - bw / 2.0) / (bw / 2.0)
                cy = (ly - bh / 2.0) / (bh / 2.0)
                sh += 4.0 * (1.0 - min(1.0, cx * cx + cy * cy))
                g = (noise(x * 0.10, y * 0.10, 11) - 0.5) * 4.0
                g += (noise(x * 0.45, y * 0.45, 12) - 0.5) * 2.0
                rgb = (base[0] + var + sh + g, base[1] + var * 0.85 + sh + g, base[2] + var * 0.7 + sh + g)
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_cantera(size):
    """Cantera rosa clara en sillares; pilastras, frisos y entablamentos."""
    out = bytearray()
    cols, rows = 3, 5
    base = (238, 204, 203)
    bw, bh = size // cols, size // rows
    for y in range(size):
        for x in range(size):
            row = y // bh
            ly = y % bh
            offset = bw // 2 if row & 1 else 0
            sx = (x + offset) % size
            col = sx // bw
            lx = sx % bw
            var = (hash01(col, row, 17) - 0.5) * 10.0
            if lx < 2 or ly < 2:
                rgb = (base[0] - 26, base[1] - 17, base[2] - 19)
            else:
                sh = 0.0
                if ly < 4:
                    sh += 4.0
                elif ly > bh - 4:
                    sh -= 5.0
                if lx < 3:
                    sh += 3.0
                elif lx > bw - 4:
                    sh -= 4.0
                g = (noise(x * 0.13, y * 0.13, 21) - 0.5) * 4.0
                g += (noise(x * 0.55, y * 0.55, 22) - 0.5) * 1.8
                rgb = (base[0] + var + sh + g, base[1] + var * 0.9 + sh + g, base[2] + var * 0.85 + sh + g)
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_lisa(size):
    """Cantera rosa lisa y calida para cornisas, marcos, columnas y remates."""
    out = bytearray()
    base = (235, 201, 200)
    for y in range(size):
        for x in range(size):
            g = (noise(x * 0.14, y * 0.14, 31) - 0.5) * 3.5
            g += (noise(x * 0.55, y * 0.55, 32) - 0.5) * 1.5
            ve = (noise(x * 0.08, y * 0.30, 33) - 0.5) * 2.5
            rgb = (base[0] + g + ve, base[1] + g + ve * 0.8, base[2] + g * 0.9 + ve * 0.7)
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_cupula(size, paint_oculi=False):
    """Metal verde azulado con escamas suaves, 6 nervios marcados y oculi opcionales."""
    out = bytearray()
    base = (103, 163, 166)
    rib_hi = (128, 196, 190)
    rib_dk = (84, 146, 148)
    glass_dk = (134, 102, 99)
    frame_gr = (128, 196, 190)
    for y in range(size):
        for x in range(size):
            u = x / size
            v = y / size  # v=0 es la fila superior = base de la cupula
            # escamas de pez suaves, filas alternadas
            rows = 9.0
            vv = v * rows
            row = int(vv)
            fv = vv - row
            sx = (u * 12.0 + (0.5 if row & 1 else 0.0)) % 1.0
            arch = 0.16 + 0.64 * math.sqrt(max(0.0, 1.0 - (2.0 * (sx - 0.5)) ** 2))
            mod = 1.0
            if abs(fv - arch) < 0.038:
                mod = -2.8
            elif fv > arch:
                mod = -1.2
            g = (noise(x * 0.08, y * 0.08, 51) - 0.5) * 4.0
            rgb = [base[0] + g + mod, base[1] + g + mod * 0.95, base[2] + g + mod * 0.85]
            # 6 nervios marcados
            k = (u * 6.0) % 1.0
            d = min(k, 1.0 - k)
            if d < 0.050:
                if d < 0.018:
                    rgb = list(rib_hi)
                else:
                    rgb = list(rib_dk)
            # oculi pintados para lod0 (en lod1 van con volumen)
            if paint_oculi and 0.11 < v < 0.45:
                uc = (math.floor(u * 6.0) + 0.5) / 6.0
                rr = math.hypot((u - uc) / 0.019, (v - 0.273) / 0.122)
                if rr < 1.0:
                    if rr < 0.62:
                        rgb = list(glass_dk)
                        if (u - uc) < -0.004 and (v - 0.273) < 0.015:
                            rgb = [158, 123, 119]
                    else:
                        rgb = list(frame_gr)
            if 0.86 < v < 0.88:
                rgb = [min(255, rgb[0] + 9), min(255, rgb[1] + 9), min(255, rgb[2] + 8)]
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_madera(size):
    """Porton de madera cafe oscuro con paneles y montante gris azulado."""
    out = bytearray()
    w = h = size
    wood = (158, 123, 121)
    wood_d = (146, 112, 110)
    glass = (169, 194, 223)
    bar = (150, 170, 194)
    for y in range(h):
        for x in range(w):
            u = x / w
            v = y / h
            if v < 0.24:
                cx, cy = 0.5, 0.70
                ang = math.atan2((v - cy) * 0.9, u - cx)
                bar_cell = abs(((ang / math.pi) * 7.0) % 1.0 - 0.5) > 0.42
                if bar_cell or u < 0.045 or u > 0.955 or v < 0.035:
                    col = bar
                else:
                    ref = (noise(x * 0.07, y * 0.07, 71) - 0.5) * 5.0
                    col = (glass[0] + ref, glass[1] + ref, glass[2] + ref)
            elif u < 0.045 or u > 0.955 or v > 0.965:
                col = wood_d
            else:
                lu = (u * 2.0) % 1.0
                lv = (v - 0.24) / 0.73
                if lu < 0.06 or lu > 0.94:
                    col = wood_d
                else:
                    panel = 0 if lv < 0.30 else (1 if lv < 0.66 else 2)
                    py0 = (0.0, 0.30, 0.66)[panel]
                    py1 = (0.30, 0.66, 1.0)[panel]
                    lv2 = (lv - py0) / (py1 - py0)
                    if lu < 0.12 or lu > 0.88 or lv2 < 0.05 or lv2 > 0.95:
                        col = wood_d
                    else:
                        grain = (noise(x * 0.28, y * 0.10, 72) - 0.5) * 8.0
                        edge = 0.0
                        if lu < 0.18 or lv2 < 0.10:
                            edge = 5.0
                        elif lu > 0.82 or lv2 > 0.90:
                            edge = -5.0
                        col = (wood[0] + grain + edge, wood[1] + grain * 0.85 + edge, wood[2] + grain * 0.7 + edge)
                        if panel == 1 and (abs(lu - 0.25) < 0.025 or abs(lu - 0.75) < 0.025) and abs(lv2 - 0.5) < 0.045:
                            col = wood_d
            out.extend(clamp8(c) for c in col)
    return png_indexed(w, h, out)


def tex_vidrio(size):
    """Vidrio gris azulado medio con reflejo suave y parteluces."""
    out = bytearray()
    w = h = size
    base = (169, 194, 223)
    high = (195, 221, 248)
    bar = (150, 170, 194)
    for y in range(h):
        for x in range(w):
            u = x / w
            v = y / h
            band = max(0.0, 1.0 - abs((u * 0.8 + v * 0.55) - 0.55) / 0.45)
            col = mix(base, high, 0.55 * band)
            n = (noise(u * 4.0, v * 5.0, 81) - 0.5) * 4.0
            col = (col[0] + n, col[1] + n, col[2] + n)
            if u < 0.13 or u > 0.87 or v < 0.11 or v > 0.89:
                col = bar
            elif abs(u - 0.5) < 0.035 or abs(v - 0.5) < 0.035:
                col = bar
            out.extend(clamp8(c) for c in col)
    return png_indexed(w, h, out)


def tex_techo(size):
    """Azotea de concreto calido claro con juntas de losa; tile 2.4 m."""
    out = bytearray()
    base = (252, 244, 228)
    joint = (222, 214, 198)
    half = size // 2
    jw = max(2, size // 42)
    for y in range(size):
        for x in range(size):
            lx = x % half
            ly = y % half
            dx = min(lx, half - 1 - lx)
            dy = min(ly, half - 1 - ly)
            if dx < jw or dy < jw:
                g = (noise(x * 0.25, y * 0.25, 111) - 0.5) * 4.0
                rgb = (joint[0] + g, joint[1] + g, joint[2] + g * 0.8)
            else:
                patch = (noise(x * 0.035, y * 0.035, 112) - 0.5) * 16.0
                mott = (noise(x * 0.10, y * 0.10, 113) - 0.5) * 8.0
                fine = (noise(x * 0.5, y * 0.5, 114) - 0.5) * 2.5
                stain = noise(x * 0.055 + 7.3, y * 0.055 - 2.1, 115) - 0.5
                st = -10.0 if stain > 0.34 else 0.0
                var = patch * 0.8 + mott + fine + st
                rgb = (base[0] + var, base[1] + var * 0.95, base[2] + var * 0.8)
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_lamina(size):
    """Lamina gris clara discreta para la techumbre de la sala; tile 2.4 m."""
    out = bytearray()
    base = (212, 221, 233)
    seam = (180, 188, 198)
    for y in range(size):
        for x in range(size):
            u = x / size
            v = y / size
            k = (u * 4.0) % 1.0
            if k < 0.035 or k > 0.965:
                g = (noise(x * 0.3, y * 0.2, 121) - 0.5) * 4.0
                col = (seam[0] + g, seam[1] + g, seam[2] + g)
            else:
                g = (noise(x * 0.12, y * 0.18, 122) - 0.5) * 6.0
                g += (noise(x * 0.5, y * 0.45, 123) - 0.5) * 2.5
                hv = (v * 2.0) % 1.0
                line = -5.0 if (hv < 0.025 or hv > 0.975) else 0.0
                hi = 3.0 if k < 0.10 else 0.0
                col = (base[0] + g + line + hi, base[1] + g + line + hi, base[2] + g * 0.95 + line + hi)
            out.extend(clamp8(c) for c in col)
    return png_indexed(size, size, out)


def tex_blanco(size):
    """Muro blanco marfil #F7F5F1 con manchas muy suaves."""
    out = bytearray()
    base = (231, 241, 250)
    for y in range(size):
        for x in range(size):
            mott = (noise(x * 0.05, y * 0.05, 33) - 0.5) * 6.0
            fine = (noise(x * 0.35, y * 0.35, 34) - 0.5) * 2.0
            stain = noise(x * 0.035 + 3.0, y * 0.05 - 1.0, 35) - 0.5
            st = -6.0 if stain > 0.33 else 0.0
            rgb = (base[0] + mott + fine + st, base[1] + mott * 0.95 + fine + st * 0.9,
                   base[2] + mott * 0.9 + fine + st * 0.8)
            out.extend(clamp8(c) for c in rgb)
    return png_indexed(size, size, out)


def tex_balaustrada(size):
    """Modulo RGBA de balaustrada de cantera rosa con huecos transparentes."""
    rgb = bytearray()
    transp = bytearray()
    w = h = size
    for y in range(h):
        for x in range(w):
            u = x / w
            v = y / h
            if v < 0.07 or v > 0.93:
                hw = 0.46
            elif v < 0.15:
                hw = 0.12 + (v - 0.07) * 0.9
            elif v < 0.28:
                hw = 0.20
            elif v < 0.40:
                hw = 0.20 + (v - 0.28) * 2.0
            elif v < 0.56:
                hw = 0.44 - (v - 0.40) * 0.7
            elif v < 0.68:
                hw = 0.33 - (v - 0.56) * 1.2
            elif v < 0.82:
                hw = 0.19 + (v - 0.68) * 1.1
            elif v < 0.93:
                hw = 0.34 - (v - 0.82) * 0.9
            else:
                hw = 0.46
            inside = abs(u - 0.5) <= hw
            if not inside:
                rgb.extend((0, 0, 0))
                transp.append(0)
                continue
            t = (u - (0.5 - hw)) / max(1e-6, 2 * hw)
            base = (233, 199, 198)
            shade = 1.06 - 0.20 * t
            if v < 0.045 or v > 0.955:
                shade *= 0.86
            n = (noise(x * 0.25, y * 0.25, 101) - 0.5) * 5.0
            r = clamp8(base[0] * shade + n)
            g = clamp8(base[1] * shade + n)
            b = clamp8(base[2] * shade + n)
            rgb.extend((r, g, b))
            transp.append(1)
    return png_indexed(w, h, rgb, transparent=transp)


_FONT = {
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    " ": ["00000"] * 7,
}


def tex_friso(w, h):
    """Friso rosa con la inscripcion TEATRO MACEDONIO ALCALA."""
    text = "TEATRO MACEDONIO ALCALA"
    scale = max(1, min(h // 11, (w - 8) // (len(text) * 6)))
    tw = len(text) * 6 * scale - scale
    x0 = (w - tw) // 2
    y0 = (h - 7 * scale) // 2
    mask = bytearray(w * h)
    for i, ch in enumerate(text):
        rows = _FONT[ch]
        for ry, row in enumerate(rows):
            for rx, bit in enumerate(row):
                if bit != "1":
                    continue
                for sy in range(scale):
                    for sx in range(scale):
                        gx = x0 + i * 6 * scale + rx * scale + sx
                        gy = y0 + ry * scale + sy
                        if 0 <= gx < w and 0 <= gy < h:
                            mask[gy * w + gx] = 1
    off = max(1, scale - 1)
    shadow = bytearray(w * h)
    for yy in range(h):
        for xx in range(w):
            if mask[yy * w + xx]:
                sy, sx = yy + off, xx + off
                if 0 <= sx < w and 0 <= sy < h:
                    shadow[sy * w + sx] = 1
    bg = (235, 201, 200)
    letter = (255, 248, 236)
    shade = (172, 140, 130)
    out = bytearray()
    for y in range(h):
        for x in range(w):
            idx = y * w + x
            if mask[idx]:
                col = letter
            elif shadow[idx]:
                col = shade
            else:
                col = bg
            out.extend(clamp8(c) for c in col)
    return png_indexed(w, h, out)


def tex_barandilla(w, h):
    """Modulo RGBA de barandilla de herreria gris media."""
    rgb = bytearray()
    transp = bytearray()
    iron = (162, 165, 168)
    for y in range(h):
        for x in range(w):
            u = x / w
            v = y / h
            on = False
            if 0.05 <= v <= 0.16 or 0.84 <= v <= 0.95:
                on = True
            k = (u * 11.0) % 1.0
            if k < 0.22 and 0.10 <= v <= 0.90:
                on = True
            uc = (math.floor(u * 11.0) + 0.5) / 11.0
            du = (u - uc) * 11.0
            dv = (v - 0.45) * 2.2
            rr = du * du + dv * dv
            if 0.060 < rr < 0.13:
                on = True
            if on:
                shade = 1.0 - 0.12 * abs(u - 0.5)
                rgb.extend((clamp8(iron[0] * shade), clamp8(iron[1] * shade), clamp8(iron[2] * shade)))
                transp.append(1)
            else:
                rgb.extend((0, 0, 0))
                transp.append(0)
    return png_indexed(w, h, rgb, transparent=transp)


def tex_relieve(size):
    """Rosa calido con relieve tallado de roseta y volutas para copetes."""
    out = bytearray()
    bg = (235, 201, 200)
    for y in range(size):
        for x in range(size):
            u = x / size
            v = y / size
            val = 1.0
            # roseta central
            du, dv = u - 0.5, v - 0.50
            r = math.hypot(du * 1.12, dv)
            if r < 0.27:
                ang = math.atan2(dv, du)
                val += 0.05 * math.cos(ang * 8.0)
                if abs(r - 0.10) < 0.028:
                    val -= 0.17
                if abs(r - 0.21) < 0.035:
                    val -= 0.14
            # volutas laterales
            for cx in (0.23, 0.77):
                dx, dy = u - cx, v - 0.54
                rr = math.hypot(dx, dy)
                if rr < 0.24:
                    th = math.atan2(dy, dx)
                    spiral = abs(((th / (2.0 * math.pi)) % 1.0) + rr * 2.1 - 0.5)
                    if spiral < 0.15:
                        val -= 0.19
                    elif spiral > 0.65:
                        val += 0.05
                    if rr < 0.045:
                        val += 0.07
            # hojas en esquinas
            for cx, cy in ((0.14, 0.17), (0.86, 0.17), (0.14, 0.83), (0.86, 0.83)):
                rr = math.hypot((u - cx) * 1.25, v - cy)
                if rr < 0.20:
                    if abs(rr - 0.095) < 0.032:
                        val -= 0.15
                    else:
                        val += 0.04
            if u < 0.045 or u > 0.955 or v < 0.045 or v > 0.955:
                val -= 0.09
            val = max(0.72, min(1.10, val))
            out.extend(clamp8(c * val) for c in bg)
    return png_indexed(size, size, out)


def texture_set(lod):
    sizes = {k: TEX_SIZE[k][lod] for k in TEX_SIZE}
    return {
        0: ("cantera_verde", tex_muro(sizes[0])),
        1: ("cantera_rosa", tex_cantera(sizes[1])),
        2: ("cantera_rosa_lisa", tex_lisa(sizes[2])),
        3: ("cupula_metal", tex_cupula(sizes[3], paint_oculi=(not lod))),
        4: ("madera_puerta", tex_madera(sizes[4])),
        5: ("vidrio", tex_vidrio(sizes[5])),
        6: ("azotea_concreto", tex_techo(sizes[6])),
        7: ("balaustrada", tex_balaustrada(sizes[7])),
        8: ("lamina_sala", tex_lamina(sizes[8])),
        9: ("muro_blanco", tex_blanco(sizes[9])),
        10: ("friso_rosa", tex_friso(1024 if lod else 512, 48 if lod else 24)),
        11: ("barandilla", tex_barandilla(128 if lod else 64, 64 if lod else 32)),
        12: ("relieve_rosa", tex_relieve(sizes[12])),
    }


# ---------------------------------------------------------------------------
# geometry builders


def facade_box(mesh, fac, u0, u1, y0, y1, d0, d1, panel, shade=1.0, top=True, bottom=False, sides=True):
    n = (fac.n[0], 0.0, fac.n[1])
    mesh.quad(fac.pt(u0, y0, d1), fac.pt(u1, y0, d1), fac.pt(u1, y1, d1), fac.pt(u0, y1, d1), panel, n, shade=shade)
    if sides:
        mesh.quad(fac.pt(u0, y0, d0), fac.pt(u0, y0, d1), fac.pt(u0, y1, d1), fac.pt(u0, y1, d0), panel, (-fac.t[0], 0.0, -fac.t[1]), shade=shade)
        mesh.quad(fac.pt(u1, y0, d1), fac.pt(u1, y0, d0), fac.pt(u1, y1, d0), fac.pt(u1, y1, d1), panel, (fac.t[0], 0.0, fac.t[1]), shade=shade)
    if top:
        mesh.quad(fac.pt(u0, y1, d0), fac.pt(u1, y1, d0), fac.pt(u1, y1, d1), fac.pt(u0, y1, d1), panel, (0, 1, 0), shade=shade)
    if bottom:
        mesh.quad(fac.pt(u0, y0, d1), fac.pt(u1, y0, d1), fac.pt(u1, y0, d0), fac.pt(u0, y0, d0), panel, (0, -1, 0), shade=shade)


def add_window(mesh, surf, uc, y0, w, h, *, arch=False, rise=0.0, fw=0.28, frame_d=0.22,
               glass_d=0.03, sill_h=0.30, sill=True, nseg=4, pediment=None, keystone=False,
               panel_glass=5, panel_frame=2, shade=1.0, outer_returns=True, simple=False,
               pediment_h=0.55):
    u0, u1 = uc - w / 2.0, uc + w / 2.0
    ul, ur = u0 - fw, u1 + fw
    yt = y0 + h + fw
    yb = y0 - sill_h if sill else y0
    t3 = (surf.t[0], 0.0, surf.t[1])
    n3 = (surf.n[0], 0.0, surf.n[1])
    up = (0.0, 1.0, 0.0)
    fd, dg = frame_d, glass_d
    mesh.quad(
        surf.pt(u0, y0, dg), surf.pt(u1, y0, dg), surf.pt(u1, y0 + h, dg), surf.pt(u0, y0 + h, dg),
        panel_glass, n3,
        uvs=((0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)), shade=1.0,
    )
    mesh.quad(surf.pt(ul, yb, fd), surf.pt(u0, yb, fd), surf.pt(u0, yt, fd), surf.pt(ul, yt, fd), panel_frame, n3, shade=shade)
    mesh.quad(surf.pt(u1, yb, fd), surf.pt(ur, yb, fd), surf.pt(ur, yt, fd), surf.pt(u1, yt, fd), panel_frame, n3, shade=shade)
    if sill:
        mesh.quad(surf.pt(u0, yb, fd), surf.pt(u1, yb, fd), surf.pt(u1, y0, fd), surf.pt(u0, y0, fd), panel_frame, n3, shade=shade)
    spring = y0 + h - rise if arch else y0 + h

    def arch_y(tp):
        return spring + rise * math.sqrt(max(0.0, 1.0 - tp * tp))

    if arch:
        for k in range(nseg):
            t0 = -1.0 + 2.0 * k / nseg
            t1 = -1.0 + 2.0 * (k + 1) / nseg
            ax0, ay0 = uc + t0 * w / 2.0, arch_y(t0)
            ax1, ay1 = uc + t1 * w / 2.0, arch_y(t1)
            mesh.quad(surf.pt(ax0, ay0, fd), surf.pt(ax1, ay1, fd), surf.pt(ax1, yt, fd), surf.pt(ax0, yt, fd), panel_frame, n3, shade=shade)
    else:
        mesh.quad(surf.pt(u0, y0 + h, fd), surf.pt(u1, y0 + h, fd), surf.pt(u1, yt, fd), surf.pt(u0, yt, fd), panel_frame, n3, shade=shade)
    if simple:
        return
    if outer_returns:
        mesh.quad(surf.pt(ul, yb, 0.0), surf.pt(ul, yb, fd), surf.pt(ul, yt, fd), surf.pt(ul, yt, 0.0), panel_frame, (-t3[0], 0.0, -t3[2]), shade=0.86)
        mesh.quad(surf.pt(ur, yb, fd), surf.pt(ur, yb, 0.0), surf.pt(ur, yt, 0.0), surf.pt(ur, yt, fd), panel_frame, t3, shade=0.86)
        mesh.quad(surf.pt(ul, yt, 0.0), surf.pt(ur, yt, 0.0), surf.pt(ur, yt, fd), surf.pt(ul, yt, fd), panel_frame, up, shade=0.90)
    mesh.quad(surf.pt(u0, y0, dg), surf.pt(u0, spring, dg), surf.pt(u0, spring, fd), surf.pt(u0, y0, fd), panel_frame, t3, shade=0.68)
    mesh.quad(surf.pt(u1, y0, dg), surf.pt(u1, spring, dg), surf.pt(u1, spring, fd), surf.pt(u1, y0, fd), panel_frame, (-t3[0], 0.0, -t3[2]), shade=0.68)
    if arch:
        for k in range(nseg):
            t0 = -1.0 + 2.0 * k / nseg
            t1 = -1.0 + 2.0 * (k + 1) / nseg
            ax0, ay0 = uc + t0 * w / 2.0, arch_y(t0)
            ax1, ay1 = uc + t1 * w / 2.0, arch_y(t1)
            mx, my = (ax0 + ax1) * 0.5, (ay0 + ay1) * 0.5
            du, dy = uc - mx, spring - my
            hint = (t3[0] * du, dy, t3[2] * du)
            vax, vay = uc - ax0, spring - ay0
            vbx, vby = uc - ax1, spring - ay1
            la = math.hypot(vax, vay) or 1.0
            lb = math.hypot(vbx, vby) or 1.0
            na = unit((t3[0] * vax / la, vay / la, t3[2] * vax / la))
            nb = unit((t3[0] * vbx / lb, vby / lb, t3[2] * vbx / lb))
            mesh.quad(surf.pt(ax0, ay0, dg), surf.pt(ax1, ay1, dg), surf.pt(ax1, ay1, fd), surf.pt(ax0, ay0, fd), panel_frame, hint, shade=0.60, normals=(na, nb, nb, na))
    else:
        mesh.quad(surf.pt(u0, y0 + h, dg), surf.pt(u1, y0 + h, dg), surf.pt(u1, y0 + h, fd), surf.pt(u0, y0 + h, fd), panel_frame, (0, -1, 0), shade=0.60)
    if sill:
        mesh.quad(surf.pt(u0, y0, dg), surf.pt(u1, y0, dg), surf.pt(u1, y0, fd), surf.pt(u0, y0, fd), panel_frame, up, shade=0.82)
    if keystone:
        ku0, ku1 = uc - 0.14, uc + 0.14
        ky0, ky1 = spring + rise - 0.16, spring + rise + 0.30
        kd = fd + 0.09
        mesh.quad(surf.pt(ku0, ky0, kd), surf.pt(ku1, ky0, kd), surf.pt(ku1, ky1, kd), surf.pt(ku0, ky1, kd), panel_frame, n3, shade=1.05)
        mesh.quad(surf.pt(ku0, ky0, fd), surf.pt(ku0, ky0, kd), surf.pt(ku0, ky1, kd), surf.pt(ku0, ky1, fd), panel_frame, (-t3[0], 0.0, -t3[2]), shade=0.86)
        mesh.quad(surf.pt(ku1, ky0, kd), surf.pt(ku1, ky0, fd), surf.pt(ku1, ky1, fd), surf.pt(ku1, ky1, kd), panel_frame, t3, shade=0.86)
    if pediment:
        py = yt
        base_h = 0.15
        pl, pr = ul - 0.05, ur + 0.05
        pd = fd + 0.16
        # cornice underside (shadow) and front lip
        mesh.quad(surf.pt(pl, py, fd), surf.pt(pr, py, fd), surf.pt(pr, py, pd), surf.pt(pl, py, pd), panel_frame, (0, -1, 0), shade=0.55)
        mesh.quad(surf.pt(pl, py, pd), surf.pt(pr, py, pd), surf.pt(pr, py + base_h, pd), surf.pt(pl, py + base_h, pd), panel_frame, n3, shade=shade)
        mesh.quad(surf.pt(pl, py + base_h, fd), surf.pt(pr, py + base_h, fd), surf.pt(pr, py + base_h, pd), surf.pt(pl, py + base_h, pd), panel_frame, up, shade=0.92)
        base_y = py + base_h
        half = (pr - pl) / 2.0
        apex_y = base_y + pediment_h
        pface = pd - 0.02
        if pediment == "tri":
            mesh.add_tri(surf.pt(pl, base_y, pface), surf.pt(pr, base_y, pface), surf.pt(uc, apex_y, pface), panel_frame, n3, shade=0.80)
        elif pediment == "curve":
            segs = 4
            for k in range(segs):
                t0 = -1.0 + 2.0 * k / segs
                t1 = -1.0 + 2.0 * (k + 1) / segs
                x0 = uc + t0 * half
                x1 = uc + t1 * half
                y0c = base_y + pediment_h * math.sqrt(max(0.0, 1.0 - t0 * t0))
                y1c = base_y + pediment_h * math.sqrt(max(0.0, 1.0 - t1 * t1))
                mesh.add_tri(surf.pt(uc, base_y, pface), surf.pt(x0, y0c, pface), surf.pt(x1, y1c, pface), panel_frame, n3, shade=0.82)


def add_portal_door(mesh, frame, w, spring, rise, H, *, lod=True, nseg=6, panel_front=1, panel_trim=2, W=None):
    u0, u1 = -w / 2.0, w / 2.0
    if W is None:
        W = w + 0.72
    ul, ur = -W / 2.0, W / 2.0
    fd = 0.55
    back = -0.25
    dg = 0.12
    crown = spring + rise
    n3 = (frame.n[0], 0.0, frame.n[1])
    t3 = (frame.t[0], 0.0, frame.t[1])
    up = (0.0, 1.0, 0.0)

    def arch_y(tp):
        return spring + rise * math.sqrt(max(0.0, 1.0 - tp * tp))

    mesh.quad(
        frame.pt(u0, 0.02, dg), frame.pt(u1, 0.02, dg), frame.pt(u1, crown, dg), frame.pt(u0, crown, dg),
        4, n3, uvs=((0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)), shade=1.0,
    )
    mesh.quad(frame.pt(ul, 0.0, fd), frame.pt(u0, 0.0, fd), frame.pt(u0, H, fd), frame.pt(ul, H, fd), panel_front, n3, shade=1.0)
    mesh.quad(frame.pt(u1, 0.0, fd), frame.pt(ur, 0.0, fd), frame.pt(ur, H, fd), frame.pt(u1, H, fd), panel_front, n3, shade=1.0)
    for k in range(nseg):
        t0 = -1.0 + 2.0 * k / nseg
        t1 = -1.0 + 2.0 * (k + 1) / nseg
        ax0, ay0 = t0 * w / 2.0, arch_y(t0)
        ax1, ay1 = t1 * w / 2.0, arch_y(t1)
        mesh.quad(frame.pt(ax0, ay0, fd), frame.pt(ax1, ay1, fd), frame.pt(ax1, H, fd), frame.pt(ax0, H, fd), panel_front, n3, shade=1.0)
    if lod:
        vd = fd + 0.025
        for k in range(nseg):
            t0 = -1.0 + 2.0 * k / nseg
            t1 = -1.0 + 2.0 * (k + 1) / nseg
            ax0, ay0 = t0 * w / 2.0, arch_y(t0)
            ax1, ay1 = t1 * w / 2.0, arch_y(t1)
            e0 = (ax0, ay0 - spring)
            l0 = math.hypot(*e0) or 1.0
            e1 = (ax1, ay1 - spring)
            l1 = math.hypot(*e1) or 1.0
            ox0, oy0 = ax0 + e0[0] / l0 * 0.18, ay0 + e0[1] / l0 * 0.18
            ox1, oy1 = ax1 + e1[0] / l1 * 0.18, ay1 + e1[1] / l1 * 0.18
            mesh.quad(frame.pt(ax0, ay0, vd), frame.pt(ax1, ay1, vd), frame.pt(ox1, oy1, vd), frame.pt(ox0, oy0, vd), panel_front, n3, shade=1.02)
            mesh.quad(frame.pt(ox0, oy0, fd), frame.pt(ox1, oy1, fd), frame.pt(ox1, oy1, vd), frame.pt(ox0, oy0, vd), panel_front, (0.0, 1.0, 0.0), shade=0.85)
    mesh.quad(frame.pt(ul, 0.0, back), frame.pt(ul, 0.0, fd), frame.pt(ul, H, fd), frame.pt(ul, H, back), panel_front, (-t3[0], 0.0, -t3[2]), shade=0.86)
    mesh.quad(frame.pt(ur, 0.0, fd), frame.pt(ur, 0.0, back), frame.pt(ur, H, back), frame.pt(ur, H, fd), panel_front, t3, shade=0.86)
    mesh.quad(frame.pt(ul, H, back), frame.pt(ur, H, back), frame.pt(ur, H, fd), frame.pt(ul, H, fd), panel_trim, up, shade=0.92)
    mesh.quad(frame.pt(u0, 0.0, dg), frame.pt(u0, spring, dg), frame.pt(u0, spring, fd), frame.pt(u0, 0.0, fd), panel_front, t3, shade=0.68)
    mesh.quad(frame.pt(u1, 0.0, dg), frame.pt(u1, spring, dg), frame.pt(u1, spring, fd), frame.pt(u1, 0.0, fd), panel_front, (-t3[0], 0.0, -t3[2]), shade=0.68)
    for k in range(nseg):
        t0 = -1.0 + 2.0 * k / nseg
        t1 = -1.0 + 2.0 * (k + 1) / nseg
        ax0, ay0 = t0 * w / 2.0, arch_y(t0)
        ax1, ay1 = t1 * w / 2.0, arch_y(t1)
        mx, my = (ax0 + ax1) * 0.5, (ay0 + ay1) * 0.5
        hint = (t3[0] * (-mx), spring - my, t3[2] * (-mx))
        vax, vay = -ax0, spring - ay0
        vbx, vby = -ax1, spring - ay1
        la = math.hypot(vax, vay) or 1.0
        lb = math.hypot(vbx, vby) or 1.0
        na = unit((t3[0] * vax / la, vay / la, t3[2] * vax / la))
        nb = unit((t3[0] * vbx / lb, vby / lb, t3[2] * vbx / lb))
        mesh.quad(frame.pt(ax0, ay0, dg), frame.pt(ax1, ay1, dg), frame.pt(ax1, ay1, fd), frame.pt(ax0, ay0, fd), panel_front, hint, shade=0.60, normals=(na, nb, nb, na))
    if lod:
        ku0, ku1 = -0.17, 0.17
        ky0, ky1 = crown - 0.12, H - 0.35
        kd = fd + 0.10
        mesh.quad(frame.pt(ku0, ky0, kd), frame.pt(ku1, ky0, kd), frame.pt(ku1, ky1, kd), frame.pt(ku0, ky1, kd), panel_trim, n3, shade=1.05)
        mesh.quad(frame.pt(ku0, ky0, fd), frame.pt(ku0, ky0, kd), frame.pt(ku0, ky1, kd), frame.pt(ku0, ky1, fd), panel_trim, (-t3[0], 0.0, -t3[2]), shade=0.86)
        mesh.quad(frame.pt(ku1, ky0, kd), frame.pt(ku1, ky0, fd), frame.pt(ku1, ky1, fd), frame.pt(ku1, ky1, kd), panel_trim, t3, shade=0.86)
        cy0, cy1 = H, H + 0.16
        cl, cr = ul - 0.06, ur + 0.06
        cd = fd + 0.10
        mesh.quad(frame.pt(cl, cy0, cd), frame.pt(cr, cy0, cd), frame.pt(cr, cy1, cd), frame.pt(cl, cy1, cd), panel_trim, n3, shade=1.0)
        mesh.quad(frame.pt(cl, cy0, fd), frame.pt(cl, cy0, cd), frame.pt(cl, cy1, cd), frame.pt(cl, cy1, fd), panel_trim, (-t3[0], 0.0, -t3[2]), shade=0.86)
        mesh.quad(frame.pt(cr, cy0, cd), frame.pt(cr, cy0, fd), frame.pt(cr, cy1, fd), frame.pt(cr, cy1, cd), panel_trim, t3, shade=0.86)
        mesh.quad(frame.pt(cl, cy0, fd), frame.pt(cr, cy0, fd), frame.pt(cr, cy0, cd), frame.pt(cl, cy0, cd), panel_trim, (0, -1, 0), shade=0.72)


def add_frustum(mesh, cx, cz, y0, r0, y1, r1, seg, panel, shade=1.0, caps_top=False, caps_bottom=False, tile=None, phase=0.0):
    dr = r1 - r0
    dy = y1 - y0
    ny = -dr / dy if abs(dy) > 1e-9 else 0.0
    slope = 1.0 / math.hypot(1.0, ny)
    nrad = 1.0 * slope
    nvert = ny * slope
    for i in range(seg):
        a0 = phase + 2.0 * math.pi * i / seg
        a1 = phase + 2.0 * math.pi * (i + 1) / seg
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        p00 = (cx + r0 * c0, y0, cz + r0 * s0)
        p10 = (cx + r0 * c1, y0, cz + r0 * s1)
        p11 = (cx + r1 * c1, y1, cz + r1 * s1)
        p01 = (cx + r1 * c0, y1, cz + r1 * s0)
        n0 = (nrad * c0, nvert, nrad * s0)
        n1 = (nrad * c1, nvert, nrad * s1)
        hint = (c0 + c1, 0.2, s0 + s1)
        if tile is None:
            mesh.quad(p00, p10, p11, p01, panel, hint, shade=shade, normals=(n0, n1, n1, n0))
        else:
            u0, u1 = i / seg, (i + 1) / seg
            v0, v1 = -y0 / tile, -y1 / tile
            mesh.quad(p00, p10, p11, p01, panel, hint, uvs=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=shade, normals=(n0, n1, n1, n0))
    if caps_top:
        for i in range(seg):
            a0 = 2.0 * math.pi * i / seg
            a1 = 2.0 * math.pi * (i + 1) / seg
            p0 = (cx + r1 * math.cos(a0), y1, cz + r1 * math.sin(a0))
            p1 = (cx + r1 * math.cos(a1), y1, cz + r1 * math.sin(a1))
            mesh.add_tri((cx, y1, cz), p0, p1, panel, (0, 1, 0), shade=shade)
    if caps_bottom:
        for i in range(seg):
            a0 = 2.0 * math.pi * i / seg
            a1 = 2.0 * math.pi * (i + 1) / seg
            p0 = (cx + r0 * math.cos(a0), y0, cz + r0 * math.sin(a0))
            p1 = (cx + r0 * math.cos(a1), y0, cz + r0 * math.sin(a1))
            mesh.add_tri((cx, y0, cz), p0, p1, panel, (0, -1, 0), shade=shade)


def add_lathe(mesh, cx, cz, rings, seg, panel, shade=1.0, phase=0.0, cap_top=False):
    n = len(rings)
    ring_normals = []
    for k in range(n):
        y, r = rings[k]
        if k == 0:
            y_prev, r_prev = rings[1]
            dr, dy = r_prev - r, y_prev - y
        elif k == n - 1:
            y_prev, r_prev = rings[k - 1]
            dr, dy = r - r_prev, y - y_prev
        else:
            y0, r0 = rings[k - 1]
            y1, r1 = rings[k + 1]
            dr, dy = r1 - r0, y1 - y0
        l = math.hypot(dy, dr) or 1.0
        ring_normals.append((dy / l, -dr / l))
    for k in range(n - 1):
        y0, r0 = rings[k]
        y1, r1 = rings[k + 1]
        nr0, ny0 = ring_normals[k]
        nr1, ny1 = ring_normals[k + 1]
        for i in range(seg):
            a0 = phase + 2.0 * math.pi * i / seg
            a1 = phase + 2.0 * math.pi * (i + 1) / seg
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            p00 = (cx + r0 * c0, y0, cz + r0 * s0)
            p10 = (cx + r0 * c1, y0, cz + r0 * s1)
            p11 = (cx + r1 * c1, y1, cz + r1 * s1)
            p01 = (cx + r1 * c0, y1, cz + r1 * s0)
            n00 = (nr0 * c0, ny0, nr0 * s0)
            n10 = (nr0 * c1, ny0, nr0 * s1)
            n11 = (nr1 * c1, ny1, nr1 * s1)
            n01 = (nr1 * c0, ny1, nr1 * s0)
            hint = (c0 + c1, 0.2, s0 + s1)
            u0, u1 = i / seg, (i + 1) / seg
            v0, v1 = k / (n - 1), (k + 1) / (n - 1)
            mesh.quad(p00, p10, p11, p01, panel, hint, uvs=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), shade=shade, normals=(n00, n10, n11, n01))
    if cap_top:
        y, r = rings[-1]
        for i in range(seg):
            a0 = phase + 2.0 * math.pi * i / seg
            a1 = phase + 2.0 * math.pi * (i + 1) / seg
            p0 = (cx + r * math.cos(a0), y, cz + r * math.sin(a0))
            p1 = (cx + r * math.cos(a1), y, cz + r * math.sin(a1))
            mesh.add_tri((cx, y, cz), p0, p1, panel, (0, 1, 0), shade=shade)


# ---------------------------------------------------------------------------
# building assembly


def dome_surface(y, rings):
    for i in range(len(rings) - 1):
        y0, r0 = rings[i]
        y1, r1 = rings[i + 1]
        if y <= y1 + 1e-9 or i == len(rings) - 2:
            t = (y - y0) / (y1 - y0)
            return r0 + t * (r1 - r0), (r1 - r0) / (y1 - y0)
    raise ValueError("dome_surface out of range")


def add_oculus(mesh, theta, rings, y_c=16.95, half_w=0.62, half_h=0.74, protrude=0.25,
               seg=8, frame_panel=3, glass_panel=4):
    r, drdy = dome_surface(y_c, rings)
    ct, st = math.cos(theta), math.sin(theta)
    n = unit((ct, -drdy, st))
    tang = (-st, 0.0, ct)
    up = unit(cross(tang, n))
    S = (ARC_CX + ct * r, y_c, ARC_CZ + st * r)
    base = (S[0] - n[0] * 0.10, S[1] - n[1] * 0.10, S[2] - n[2] * 0.10)

    def P(phi, aw, ah, ext):
        ca, sa = math.cos(phi), math.sin(phi)
        return (
            base[0] + n[0] * ext + tang[0] * aw * ca + up[0] * ah * sa,
            base[1] + n[1] * ext + tang[1] * aw * ca + up[1] * ah * sa,
            base[2] + n[2] * ext + tang[2] * aw * ca + up[2] * ah * sa,
        )

    def side_n(phi):
        ca, sa = math.cos(phi), math.sin(phi)
        return unit((
            tang[0] * ca / half_w + up[0] * sa / half_h,
            tang[1] * ca / half_w + up[1] * sa / half_h,
            tang[2] * ca / half_w + up[2] * sa / half_h,
        ))

    for k in range(seg):
        a0 = 2.0 * math.pi * k / seg
        a1 = 2.0 * math.pi * (k + 1) / seg
        p0 = P(a0, half_w, half_h, 0.0)
        p1 = P(a1, half_w, half_h, 0.0)
        q0 = P(a0, half_w, half_h, protrude)
        q1 = P(a1, half_w, half_h, protrude)
        n0 = side_n(a0)
        n1 = side_n(a1)
        mesh.quad(p0, p1, q1, q0, frame_panel, n0, normals=(n0, n1, n1, n0),
                  uvs=((0.5, 0.5), (0.5, 0.5), (0.5, 0.5), (0.5, 0.5)), shade=1.0)
    Cb = P(0.0, 0.0, 0.0, protrude)
    for k in range(seg):
        a0 = 2.0 * math.pi * k / seg
        a1 = 2.0 * math.pi * (k + 1) / seg
        q0 = P(a0, half_w, half_h, protrude)
        q1 = P(a1, half_w, half_h, protrude)
        mesh.add_tri(Cb, q0, q1, frame_panel, n, uvs=((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)), shade=1.02)
    Cg = P(0.0, 0.0, 0.0, protrude + 0.028)
    ag, bg = half_w * 0.66, half_h * 0.68
    for k in range(seg):
        a0 = 2.0 * math.pi * k / seg
        a1 = 2.0 * math.pi * (k + 1) / seg
        g0 = P(a0, ag, bg, protrude + 0.028)
        g1 = P(a1, ag, bg, protrude + 0.028)
        mesh.add_tri(Cg, g0, g1, glass_panel, n, uvs=((0.02, 0.5), (0.02, 0.5), (0.02, 0.5)), shade=1.0, normals=(n, n, n))


def add_volute(mesh, ang_deg, path, half_w=0.065, r_plane=0.48):
    a = math.radians(ang_deg)
    rv = (math.cos(a), 0.0, math.sin(a))
    tv = (-math.sin(a), 0.0, math.cos(a))
    nn = unit((rv[0], 0.8, rv[2]))
    n = len(path)

    def P2(sv, yy):
        return (ARC_CX + rv[0] * r_plane + tv[0] * sv, yy, ARC_CZ + rv[2] * r_plane + tv[2] * sv)

    pts = []
    for i, (sv, yy) in enumerate(path):
        if i == 0:
            dx, dy = path[1][0] - sv, path[1][1] - yy
        elif i == n - 1:
            dx, dy = sv - path[i - 1][0], yy - path[i - 1][1]
        else:
            dx, dy = path[i + 1][0] - path[i - 1][0], path[i + 1][1] - path[i - 1][1]
        ll = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ll, dx / ll
        w = half_w * (1.0 - 0.40 * i / (n - 1))
        pts.append((P2(sv + nx * w, yy + ny * w), P2(sv - nx * w, yy - ny * w)))
    for i in range(n - 1):
        a0, b0 = pts[i]
        a1, b1 = pts[i + 1]
        mesh.quad(a0, b0, b1, a1, 3, rv,
                  uvs=((0.5, 0.5), (0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
                  normals=(nn, nn, nn, nn), shade=1.0)


def add_corner_crest(mesh, frame, uc, yt, half_open, lod):
    n3 = (frame.n[0], 0.0, frame.n[1])
    fd = 0.26
    hw = half_open + 0.10
    lip = fd + 0.30
    yb = yt + 0.13
    rise = 0.60 if lod else 0.55
    if lod:
        mesh.quad(frame.pt(uc - hw, yt, fd), frame.pt(uc + hw, yt, fd), frame.pt(uc + hw, yt, lip), frame.pt(uc - hw, yt, lip), 2, (0.0, -1.0, 0.0), shade=0.62)
        mesh.quad(frame.pt(uc - hw, yt, lip), frame.pt(uc + hw, yt, lip), frame.pt(uc + hw, yb, lip), frame.pt(uc - hw, yb, lip), 2, n3, shade=1.0)
        mesh.quad(frame.pt(uc - hw, yb, fd), frame.pt(uc + hw, yb, fd), frame.pt(uc + hw, yb, lip), frame.pt(uc - hw, yb, lip), 2, (0.0, 1.0, 0.0), shade=0.94)
    pface = lip - 0.025 if lod else fd + 0.14
    segs = 4 if lod else 2

    def arc_y(t):
        return yb + rise * math.sqrt(max(0.0, 1.0 - t * t))

    for k in range(segs):
        t0 = -1.0 + 2.0 * k / segs
        t1 = -1.0 + 2.0 * (k + 1) / segs
        x0 = uc + t0 * hw
        x1 = uc + t1 * hw
        y0a = arc_y(t0)
        y1a = arc_y(t1)
        u0 = 0.5 + 0.5 * t0
        u1 = 0.5 + 0.5 * t1
        v0 = 1.0 - 0.94 * math.sqrt(max(0.0, 1.0 - t0 * t0))
        v1 = 1.0 - 0.94 * math.sqrt(max(0.0, 1.0 - t1 * t1))
        mesh.quad(
            frame.pt(x0, yb, pface), frame.pt(x1, yb, pface), frame.pt(x1, y1a, pface), frame.pt(x0, y0a, pface),
            12, n3, uvs=((u0, 1.0), (u1, 1.0), (u1, v1), (u0, v0)), shade=1.0,
        )
    if not lod:
        return
    pborder = pface + 0.035
    for k in range(segs):
        t0 = -0.99 + 1.98 * k / segs
        t1 = -0.99 + 1.98 * (k + 1) / segs
        x0 = uc + t0 * hw
        x1 = uc + t1 * hw
        y0a = arc_y(t0)
        y1a = arc_y(t1)
        u0 = 0.5 + 0.5 * t0
        u1 = 0.5 + 0.5 * t1
        mesh.quad(
            frame.pt(x0, y0a, pborder), frame.pt(x1, y1a, pborder),
            frame.pt(x1, y1a + 0.085, pborder), frame.pt(x0, y0a + 0.085, pborder),
            12, n3, uvs=((u0, 0.10), (u1, 0.10), (u1, 0.0), (u0, 0.0)), shade=1.08,
        )
    yc = yb + rise * 0.48
    pd = pface + 0.065
    ring_n = 6
    rx, ry = hw * 0.20, 0.15
    for k in range(ring_n):
        a0 = 2.0 * math.pi * k / ring_n
        a1 = 2.0 * math.pi * (k + 1) / ring_n
        p0 = frame.pt(uc + rx * math.cos(a0), yc + ry * math.sin(a0), pd)
        p1 = frame.pt(uc + rx * math.cos(a1), yc + ry * math.sin(a1), pd)
        u0 = 0.5 + 0.38 * math.cos(a0)
        v0 = 0.5 + 0.38 * math.sin(a0)
        u1 = 0.5 + 0.38 * math.cos(a1)
        v1 = 0.5 + 0.38 * math.sin(a1)
        mesh.add_tri(frame.pt(uc, yc, pd), p0, p1, 12, n3, uvs=((0.5, 0.5), (u0, v0), (u1, v1)), shade=1.10, normals=(n3, n3, n3))
    for sgn in (-1.0, 1.0):
        cx = uc + sgn * hw * 0.62
        cy = yb + 0.23
        cd = pface + 0.045
        pts = [(0.0, 0.12), (0.12, 0.0), (0.0, -0.12), (-0.12, 0.0)]
        for k in range(4):
            a = pts[k]
            b = pts[(k + 1) % 4]
            mesh.add_tri(
                frame.pt(cx, cy, cd), frame.pt(cx + a[0], cy + a[1], cd), frame.pt(cx + b[0], cy + b[1], cd),
                12, n3,
                uvs=((0.5, 0.5), (0.5 + 0.35 * a[0] / 0.12, 0.5 + 0.35 * a[1] / 0.12),
                     (0.5 + 0.35 * b[0] / 0.12, 0.5 + 0.35 * b[1] / 0.12)),
                shade=1.05,
            )
    ty = yb + rise + 0.10
    td = pface + 0.02
    mesh.add_tri(frame.pt(uc, ty + 0.16, td), frame.pt(uc - 0.11, ty, td), frame.pt(uc, ty - 0.02, td), 12, n3,
                 uvs=((0.5, 0.0), (0.25, 0.5), (0.5, 0.5)), shade=1.06)
    mesh.add_tri(frame.pt(uc, ty + 0.16, td), frame.pt(uc, ty - 0.02, td), frame.pt(uc + 0.11, ty, td), 12, n3,
                 uvs=((0.5, 0.0), (0.5, 0.5), (0.75, 0.5)), shade=1.06)


def build(lod):
    mesh = Mesh()
    ry = 14.55

    # --- straight facades: green rusticated ground floor + white upper wall
    for fac in (N_FAC, W_FAC, S_FAC, E_FAC):
        hint = (fac.n[0], 0.0, fac.n[1])
        L = fac.length
        mesh.quad(
            fac.pt(0, 0, 0), fac.pt(L, 0, 0), fac.pt(L, STRING_Y0, 0), fac.pt(0, STRING_Y0, 0),
            0, hint,
            uvs=((0.0, 0.0), (L / TILE[0], 0.0), (L / TILE[0], -STRING_Y0 / TILE[0]), (0.0, -STRING_Y0 / TILE[0])),
        )
        mesh.quad(
            fac.pt(0, STRING_Y0, 0), fac.pt(L, STRING_Y0, 0), fac.pt(L, BODY_H, 0), fac.pt(0, BODY_H, 0),
            9, hint,
            uvs=((0.0, 0.0), (L / TILE[9], 0.0), (L / TILE[9], -(BODY_H - STRING_Y0) / TILE[9]),
                 (0.0, -(BODY_H - STRING_Y0) / TILE[9])),
        )

    # --- rounded corner wall, full height green cantera
    cum = 0.0
    arc_n = [unit((p[0] - ARC_CX, 0.0, p[1] - ARC_CZ)) for p in ARC]
    for k in range(len(ARC) - 1):
        p0, p1 = ARC[k], ARC[k + 1]
        seg_l = dist2(p0, p1)
        n0, n1 = arc_n[k], arc_n[k + 1]
        a0 = (p0[0], 0.0, p0[1])
        a1 = (p1[0], 0.0, p1[1])
        b1 = (p1[0], BODY_H, p1[1])
        b0 = (p0[0], BODY_H, p0[1])
        u0, u1 = cum / TILE[0], (cum + seg_l) / TILE[0]
        v0, v1 = 0.0, -BODY_H / TILE[0]
        hint = (n0[0] + n1[0], 0.0, n0[2] + n1[2])
        mesh.quad(a0, a1, b1, b0, 0, hint, uvs=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), normals=(n0, n1, n1, n0))
        cum += seg_l

    # --- plinth, string course and cornices (rose trim)
    all_edges = list(range(FN))
    ring_vertical(mesh, all_edges, 0.0, PLINTH_H, 0.09, 0, tile=TILE[0])
    if lod:
        ring_horizontal(mesh, all_edges, 0.09, 0.0, PLINTH_H, True, 0, tile=TILE[0])
    ring_vertical(mesh, all_edges, STRING_Y0, STRING_Y1, 0.14, 2, tile=TILE[2])
    if lod:
        ring_horizontal(mesh, all_edges, 0.0, 0.14, STRING_Y0, False, 2, tile=TILE[2])
        ring_horizontal(mesh, all_edges, 0.14, 0.0, STRING_Y1, True, 2, tile=TILE[2])
    if lod:
        ring_horizontal(mesh, all_edges, 0.0, 0.18, CORNICE_Y0, False, 2, tile=TILE[2])
        ring_vertical(mesh, all_edges, CORNICE_Y0, 14.25, 0.18, 2, tile=TILE[2])
        ring_horizontal(mesh, all_edges, 0.18, 0.42, 14.25, False, 2, tile=TILE[2])
        ring_vertical(mesh, all_edges, 14.25, CORNICE_Y1, 0.42, 2, tile=TILE[2])
        ring_horizontal(mesh, all_edges, 0.42, -0.25, CORNICE_Y1, True, 2, tile=TILE[2])
    else:
        ring_horizontal(mesh, all_edges, 0.0, 0.36, CORNICE_Y0, False, 2, tile=TILE[2])
        ring_vertical(mesh, all_edges, CORNICE_Y0, CORNICE_Y1, 0.36, 2, tile=TILE[2])
        ring_horizontal(mesh, all_edges, 0.36, -0.25, CORNICE_Y1, True, 2, tile=TILE[2])

    # --- flat concrete roof over the perimeter
    cx0, cz0 = FOOT_CENTROID
    for i in range(FN):
        p = FOOT[i]
        q = FOOT[(i + 1) % FN]
        A = (cx0, ry, cz0)
        B = (p[0], ry, p[1])
        C = (q[0], ry, q[1])
        mesh.add_tri(
            A, B, C, 6, (0, 1, 0),
            uvs=((A[0] / 2.4, A[2] / 2.4), (B[0] / 2.4, B[2] / 2.4), (C[0] / 2.4, C[2] / 2.4)),
            shade=0.92,
        )

    # --- rear parapet on south and east
    rear_edges = [15, 0, 1]
    ring_vertical(mesh, rear_edges, BALUSTRADE_Y0, 15.35, 0.05, 2, tile=TILE[2])
    ring_horizontal(mesh, rear_edges, 0.05, -0.10, 15.35, True, 2, tile=TILE[2])

    # --- balustrades on the two street facades (pink alpha cutout)
    for fac in (N_FAC, W_FAC):
        L = fac.length
        n3 = (fac.n[0], 0.0, fac.n[1])
        mesh.quad(fac.pt(0, BALUSTRADE_Y0, 0.02), fac.pt(L, BALUSTRADE_Y0, 0.02), fac.pt(L, 14.95, 0.02), fac.pt(0, 14.95, 0.02), 2, (-n3[0], 0.0, -n3[2]), shade=0.8)
        mesh.quad(fac.pt(0, BALUSTRADE_Y0, 0.24), fac.pt(L, BALUSTRADE_Y0, 0.24), fac.pt(L, 14.95, 0.24), fac.pt(0, 14.95, 0.24), 2, n3, shade=1.0)
        mesh.quad(fac.pt(0, 14.95, 0.02), fac.pt(L, 14.95, 0.02), fac.pt(L, 14.95, 0.24), fac.pt(0, 14.95, 0.24), 2, (0, 1, 0), shade=0.95)
        mod = 0.85
        mesh.quad(
            fac.pt(0, 15.75, 0.13), fac.pt(L, 15.75, 0.13), fac.pt(L, 14.95, 0.13), fac.pt(0, 14.95, 0.13),
            7, n3, uvs=((0.0, 0.0), (L / mod, 0.0), (L / mod, 1.0), (0.0, 1.0)),
        )
        mesh.quad(fac.pt(0, 15.75, 0.28), fac.pt(L, 15.75, 0.28), fac.pt(L, BALUSTRADE_Y1, 0.28), fac.pt(0, BALUSTRADE_Y1, 0.28), 2, n3, shade=1.0)
        mesh.quad(fac.pt(0, BALUSTRADE_Y1, 0.02), fac.pt(L, BALUSTRADE_Y1, 0.02), fac.pt(L, BALUSTRADE_Y1, 0.28), fac.pt(0, BALUSTRADE_Y1, 0.28), 2, (0, 1, 0), shade=0.95)
        mesh.quad(fac.pt(0, 15.75, 0.02), fac.pt(L, 15.75, 0.02), fac.pt(L, 15.75, 0.28), fac.pt(0, 15.75, 0.28), 2, (0, -1, 0), shade=0.72)

    def add_balcony(fac, uc, w):
        ytop = 7.30
        depth = 0.55
        half = w / 2.0 + 0.35
        facade_box(mesh, fac, uc - half, uc + half, ytop - 0.13, ytop, 0.0, depth, 2, shade=1.0, top=True, bottom=True, sides=False)
        wr = w + 0.55
        n3 = (fac.n[0], 0.0, fac.n[1])
        mesh.quad(
            fac.pt(uc - wr / 2.0, ytop + 0.85, depth), fac.pt(uc + wr / 2.0, ytop + 0.85, depth),
            fac.pt(uc + wr / 2.0, ytop, depth), fac.pt(uc - wr / 2.0, ytop, depth),
            11, n3, uvs=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),
        )
        if lod:
            for sgn in (-1.0, 1.0):
                ue = uc + sgn * wr / 2.0
                hint = (-fac.t[0] * sgn, 0.0, -fac.t[1] * sgn)
                mesh.quad(
                    fac.pt(ue, ytop + 0.85, 0.0), fac.pt(ue, ytop + 0.85, depth),
                    fac.pt(ue, ytop, depth), fac.pt(ue, ytop, 0.0),
                    11, hint, uvs=((0.0, 0.0), (0.22, 0.0), (0.22, 1.0), (0.0, 1.0)),
                )

    # --- street facades: white bay by the corner + arcade bays with iron balconies
    for fac, from_arc_end in ((N_FAC, True), (W_FAC, False)):
        L = fac.length

        def s2u(sv):
            return L - sv if from_arc_end else sv

        s_start = 0.35
        white_w = 3.60
        s_mid = s_start + white_w / 2.0
        s_arc = s_start + white_w
        arcade_end = L - 0.35
        bays = 5
        wb = (arcade_end - s_arc) / bays

        # white bay next to the corner: one upper window with copete
        uc = s2u(s_mid)
        add_window(
            mesh, fac, uc, 1.15, 1.85, 4.05, arch=True, rise=0.925, fw=0.32, frame_d=0.28,
            glass_d=0.03, sill_h=0.35, sill=True, nseg=(10 if lod else 3), keystone=lod,
            panel_glass=5, panel_frame=0, outer_returns=bool(lod),
        )
        add_window(
            mesh, fac, uc, 7.60, 2.05, 3.55, arch=False, fw=0.32, frame_d=0.26, glass_d=0.03,
            sill_h=0.30, sill=True, nseg=1, pediment=("curve" if lod else None), keystone=lod,
            panel_glass=5, panel_frame=2, outer_returns=bool(lod), pediment_h=0.65,
        )

        # arcade bays: large arches below, pedimented windows with iron balconies above
        for k in range(bays):
            uc = s2u(s_arc + (k + 0.5) * wb)
            add_window(
                mesh, fac, uc, 1.10, 2.15, 4.15, arch=True, rise=1.075, fw=0.36, frame_d=0.30,
                glass_d=0.03, sill_h=0.35, sill=True, nseg=(10 if lod else 3), keystone=lod,
                panel_glass=5, panel_frame=0, outer_returns=bool(lod),
            )
            ped = ("tri" if k % 2 == 0 else "curve") if lod else None
            add_window(
                mesh, fac, uc, 7.65, 2.00, 3.55, arch=False, fw=0.30, frame_d=0.24, glass_d=0.03,
                sill_h=0.30, sill=True, nseg=1, pediment=ped, keystone=lod,
                panel_glass=5, panel_frame=2, outer_returns=bool(lod), pediment_h=0.62,
            )
            add_balcony(fac, uc, 2.00)

        # pink pilasters at bay boundaries
        boundaries = [s_start, s_arc] + [s_arc + k * wb for k in range(1, bays)] + [arcade_end]
        for sv in boundaries:
            uc = s2u(sv)
            depth = 0.14
            hw = 0.22
            mesh.quad(fac.pt(uc - hw, STRING_Y1, depth), fac.pt(uc + hw, STRING_Y1, depth), fac.pt(uc + hw, 13.48, depth), fac.pt(uc - hw, 13.48, depth), 1, (fac.n[0], 0.0, fac.n[1]))
            if lod:
                mesh.quad(fac.pt(uc - hw, STRING_Y1, 0.0), fac.pt(uc - hw, STRING_Y1, depth), fac.pt(uc - hw, 13.48, depth), fac.pt(uc - hw, 13.48, 0.0), 2, (-fac.t[0], 0.0, -fac.t[1]), shade=0.86)
                mesh.quad(fac.pt(uc + hw, STRING_Y1, depth), fac.pt(uc + hw, STRING_Y1, 0.0), fac.pt(uc + hw, 13.48, 0.0), fac.pt(uc + hw, 13.48, depth), 2, (fac.t[0], 0.0, fac.t[1]), shade=0.86)
                chw = 0.29
                cd = 0.20
                mesh.quad(fac.pt(uc - chw, 13.48, cd), fac.pt(uc + chw, 13.48, cd), fac.pt(uc + chw, 13.78, cd), fac.pt(uc - chw, 13.78, cd), 2, (fac.n[0], 0.0, fac.n[1]))
                mesh.quad(fac.pt(uc - chw, 13.78, 0.0), fac.pt(uc + chw, 13.78, 0.0), fac.pt(uc + chw, 13.78, cd), fac.pt(uc - chw, 13.78, cd), 2, (0, 1, 0), shade=0.9)
                bhw = 0.28
                bd = 0.20
                mesh.quad(fac.pt(uc - bhw, STRING_Y1, bd), fac.pt(uc + bhw, STRING_Y1, bd), fac.pt(uc + bhw, STRING_Y1 + 0.22, bd), fac.pt(uc - bhw, STRING_Y1 + 0.22, bd), 2, (fac.n[0], 0.0, fac.n[1]))
            else:
                mesh.quad(fac.pt(uc - 0.19, STRING_Y1, depth), fac.pt(uc + 0.19, STRING_Y1, depth), fac.pt(uc + 0.19, 13.78, depth), fac.pt(uc - 0.19, 13.78, depth), 1, (fac.n[0], 0.0, fac.n[1]))

        # urns on roof pedestals at intervals
        for sv in (0.75, L * 0.5, L - 0.75):
            uc = s2u(sv)
            facade_box(mesh, fac, uc - 0.20, uc + 0.20, BALUSTRADE_Y0, 16.05, 0.04, 0.44, 2, shade=1.0, top=True, sides=True)
            px, _py, pz = fac.pt(uc, 16.05, 0.24)
            jar_rings = [(16.05, 0.14), (16.28, 0.36), (16.62, 0.36), (16.86, 0.16), (17.08, 0.04)]
            add_lathe(mesh, px, pz, jar_rings, 6 if lod else 4, 2, shade=1.0, cap_top=bool(lod))

    # --- rear facades: sin vanos (ahorro; no se ven en las camaras de revision)

    # --- corner portada: three rusticated arches with dark wood doors
    door_angles = (-105.0, -135.0, -165.0)
    for idx, ang in enumerate(door_angles):
        frame = TangentFrame(ang, ARC_R)
        w = 1.80 if idx == 1 else 1.52
        H = 5.05 if idx == 1 else 4.95
        rise = w / 2.0
        spring = 4.15 - rise
        add_portal_door(mesh, frame, w, spring, rise, H, lod=lod, nseg=(12 if lod else 3), panel_front=0, panel_trim=2)

    # balcony entablature and curved balustrade wrapping the corner
    arc_ring_vertical(mesh, 5.60, STRING_Y0, 0.60, 2, tile=TILE[2])
    arc_ring_horizontal(mesh, 0.0, 0.60, 5.60, False, 2, tile=TILE[2])
    arc_ring_horizontal(mesh, 0.60, 0.0, STRING_Y0, True, 2, tile=TILE[2])
    offb = 0.52
    arc_ring_vertical(mesh, STRING_Y0, 6.42, offb, 2, tile=TILE[2])
    arc_ring_vertical(mesh, 7.15, 7.30, offb, 2, tile=TILE[2])
    arc_ring_horizontal(mesh, offb, offb - 0.18, 7.30, True, 2, tile=TILE[2])
    cum = 0.0
    mod = 0.85
    for k in range(3, 14):
        p0 = arc_pt(k, offb)
        p1 = arc_pt(k + 1, offb)
        seg_l = dist2(p0, p1)
        u0, u1 = cum / mod, (cum + seg_l) / mod
        a0 = (p0[0], 7.15, p0[1])
        a1 = (p1[0], 7.15, p1[1])
        b1 = (p1[0], 6.42, p1[1])
        b0 = (p0[0], 6.42, p0[1])
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        hint = (mid[0] - ARC_CX, 0.0, mid[1] - ARC_CZ)
        mesh.quad(a0, a1, b1, b0, 7, hint, uvs=((u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)))
        cum += seg_l

    # three tall upper windows framed in pink cantera
    for k, ang in enumerate(door_angles):
        frame = TangentFrame(ang, ARC_R)
        w = 1.30 if k == 1 else 1.15
        add_window(
            mesh, frame, 0.0, 8.00, w, 3.35, arch=False, fw=0.22, frame_d=0.26, glass_d=0.05,
            sill_h=0.18, sill=True, nseg=1, pediment=None,
            panel_glass=5, panel_frame=2, outer_returns=True,
        )
        add_corner_crest(mesh, frame, 0.0, 11.57, w / 2.0 + 0.22, lod)

    # four pink Corinthian columns
    col_angles = (-90.0, -120.0, -150.0, -180.0)
    col_seg = 8 if lod else 6
    for ang in col_angles:
        frame = TangentFrame(ang, ARC_R + 0.26)
        cx, cz = frame.o
        if lod:
            facade_box(mesh, frame, -0.36, 0.36, 6.30, 6.48, -0.36, 0.36, 2, shade=0.95, bottom=False)
            add_frustum(mesh, cx, cz, 6.48, 0.38, 6.62, 0.33, col_seg, 2, shade=0.98)
        add_frustum(mesh, cx, cz, 6.62, 0.31, 12.05, 0.26, col_seg, 2, shade=1.0)
        add_frustum(mesh, cx, cz, 12.05, 0.26, 12.45, 0.39, col_seg, 2, shade=1.02)
        if lod:
            add_frustum(mesh, cx, cz, 12.45, 0.39, 12.53, 0.41, col_seg, 2, shade=1.0)
        facade_box(mesh, frame, -0.44, 0.44, 12.53, 12.61, -0.44, 0.44, 2, shade=1.0, top=True, bottom=False)
        if lod:
            for su, sd in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                kx, ky, kz = frame.pt(su * 0.38, 12.50, sd * 0.38)
                add_frustum(mesh, kx, kz, 12.42, 0.10, 12.60, 0.10, 4, 2, shade=1.06, caps_top=True)

    # entablature over the columns
    arc_ring_horizontal(mesh, 0.0, 0.66, 12.61, False, 2, tile=TILE[2])
    arc_ring_vertical(mesh, 12.61, 13.40, 0.66, 1, tile=TILE[1])
    arc_ring_horizontal(mesh, 0.66, 0.78, 13.40, False, 2, tile=TILE[2])
    arc_ring_vertical(mesh, 13.40, CORNICE_Y0, 0.78, 2, tile=TILE[2])
    arc_ring_horizontal(mesh, 0.78, 0.0, CORNICE_Y0, True, 2, tile=TILE[2])

    # frieze band with TEATRO MACEDONIO ALCALA under the dome
    arc_ring_horizontal(mesh, 0.10, 0.42, CORNICE_Y1, True, 2, tile=TILE[2])
    frieze_pts = [arc_pt(k, 0.10) for k in range(3, 15)]
    flen = sum(dist2(frieze_pts[i], frieze_pts[i + 1]) for i in range(len(frieze_pts) - 1))
    cum = 0.0
    for i in range(len(frieze_pts) - 1):
        p0 = frieze_pts[i]
        p1 = frieze_pts[i + 1]
        seg_l = dist2(p0, p1)
        u0, u1 = cum / flen, (cum + seg_l) / flen
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        hint = (mid[0] - ARC_CX, 0.0, mid[1] - ARC_CZ)
        mesh.quad(
            (p0[0], CORNICE_Y1, p0[1]), (p1[0], CORNICE_Y1, p1[1]),
            (p1[0], DOME_DRUM_Y0, p1[1]), (p0[0], DOME_DRUM_Y0, p0[1]),
            10, hint, uvs=((u0, 1.0), (u1, 1.0), (u1, 0.0), (u0, 0.0)),
        )
        cum += seg_l

    # circular pink ledge under the dome
    cap_seg = 24
    cap_r = ARC_R + 0.16
    cap_y = DOME_DRUM_Y0
    for i in range(cap_seg):
        a0 = 2.0 * math.pi * i / cap_seg
        a1 = 2.0 * math.pi * (i + 1) / cap_seg
        p0 = (ARC_CX + cap_r * math.cos(a0), cap_y, ARC_CZ + cap_r * math.sin(a0))
        p1 = (ARC_CX + cap_r * math.cos(a1), cap_y, ARC_CZ + cap_r * math.sin(a1))
        mesh.add_tri((ARC_CX, cap_y, ARC_CZ), p0, p1, 2, (0, 1, 0), shade=0.95)

    # large teal dome flush with the drum, lantern and mast
    drum_seg = 16 if lod else 12
    add_frustum(mesh, ARC_CX, ARC_CZ, DOME_DRUM_Y0, 5.00, DOME_DRUM_Y1, 4.92, drum_seg, 2, shade=1.0)
    if lod:
        dome_rings = [(16.05, 4.82), (16.35, 4.82), (16.85, 4.65), (17.40, 4.30), (17.95, 3.65),
                      (18.45, 2.80), (18.95, 1.80), (19.35, 0.95), (19.65, 0.48)]
    else:
        dome_rings = [(16.05, 4.82), (16.70, 4.70), (17.50, 4.22), (18.20, 3.30),
                      (18.85, 2.00), (19.35, 0.95), (19.65, 0.48)]
    add_lathe(mesh, ARC_CX, ARC_CZ, dome_rings, drum_seg, 3, shade=1.0)
    if lod:
        for j in range(6):
            theta = 2.0 * math.pi * (j + 0.5) / 6.0
            add_oculus(mesh, theta, dome_rings, y_c=16.95, half_w=0.55, half_h=0.76, protrude=0.18, seg=8)
        add_frustum(mesh, ARC_CX, ARC_CZ, 19.65, 0.46, 19.82, 0.46, 8, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 19.82, 0.44, 20.32, 0.34, 8, 3, shade=1.0)
        add_lathe(mesh, ARC_CX, ARC_CZ, [(20.32, 0.36), (20.48, 0.31), (20.66, 0.24), (20.82, 0.15), (20.95, 0.05)], 8, 3, shade=1.0)
        vpath = [(0.0, 19.82), (0.17, 19.84), (0.32, 19.94), (0.38, 20.09),
                 (0.33, 20.24), (0.20, 20.30), (0.10, 20.22), (0.17, 20.14)]
        for va in (0.0, 90.0, 180.0, 270.0):
            add_volute(mesh, va, vpath)
        add_frustum(mesh, ARC_CX, ARC_CZ, 20.95, 0.030, 22.00, 0.015, 6, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 21.66, 0.060, 21.78, 0.060, 6, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 21.78, 0.060, 21.86, 0.018, 6, 3, shade=1.0)
    else:
        add_frustum(mesh, ARC_CX, ARC_CZ, 19.65, 0.46, 19.82, 0.46, 6, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 19.82, 0.44, 20.32, 0.34, 6, 3, shade=1.0)
        add_lathe(mesh, ARC_CX, ARC_CZ, [(20.32, 0.36), (20.48, 0.31), (20.66, 0.24), (20.82, 0.15), (20.95, 0.05)], 6, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 20.95, 0.030, 22.00, 0.015, 4, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 21.66, 0.060, 21.78, 0.060, 4, 3, shade=1.0)
        add_frustum(mesh, ARC_CX, ARC_CZ, 21.78, 0.060, 21.86, 0.018, 4, 3, shade=1.0)

    # --- hall volume, interior parapet and light gray metal roof
    hx0, hx1, hz0, hz1 = -7.0, 12.5, -8.0, 14.5
    hall_walls = [
        ((hx0, hz1), (hx1, hz1), (0.0, 1.0)),
        ((hx1, hz1), (hx1, hz0), (1.0, 0.0)),
        ((hx1, hz0), (hx0, hz0), (0.0, -1.0)),
        ((hx0, hz0), (hx0, hz1), (-1.0, 0.0)),
    ]
    for (a, b, hint2) in hall_walls:
        mesh.quad(
            (a[0], ry, a[1]), (b[0], ry, b[1]), (b[0], HALL_EAVE, b[1]), (a[0], HALL_EAVE, a[1]),
            0, (hint2[0], 0.0, hint2[1]),
        )
    px0, px1, pz0, pz1 = hx0 - 0.55, hx1 + 0.55, hz0 - 0.55, hz1 + 0.55
    py0, py1 = ry, 15.20
    mesh.quad((px0, py0, pz0), (px0, py0, pz1), (px0, py1, pz1), (px0, py1, pz0), 1, (-1, 0, 0), shade=1.0)
    mesh.quad((px1, py0, pz1), (px1, py0, pz0), (px1, py1, pz0), (px1, py1, pz1), 1, (1, 0, 0), shade=1.0)
    mesh.quad((px0, py0, pz0), (px1, py0, pz0), (px1, py1, pz0), (px0, py1, pz0), 1, (0, 0, -1), shade=1.0)
    mesh.quad((px1, py0, pz1), (px0, py0, pz1), (px0, py1, pz1), (px1, py1, pz1), 1, (0, 0, 1), shade=1.0)
    mesh.quad((px0, py1, pz0), (px0, py1, pz1), (hx0, py1, pz1), (hx0, py1, pz0), 1, (0, 1, 0), shade=0.95)
    mesh.quad((hx1, py1, pz0), (px1, py1, pz0), (px1, py1, pz1), (hx1, py1, pz1), 1, (0, 1, 0), shade=0.95)
    mesh.quad((hx0, py1, hz1), (hx1, py1, hz1), (hx1, py1, pz1), (hx0, py1, pz1), 1, (0, 1, 0), shade=0.95)
    mesh.quad((hx0, py1, pz0), (hx1, py1, pz0), (hx1, py1, hz0), (hx0, py1, hz0), 1, (0, 1, 0), shade=0.95)
    ex0, ex1, ez0, ez1 = -7.5, 13.0, -8.5, 15.0
    rz = 3.0
    rx0, rx1 = -5.2, 11.2
    eA = (ex0, HALL_EAVE, ez0)
    eB = (ex1, HALL_EAVE, ez0)
    eC = (ex1, HALL_EAVE, ez1)
    eD = (ex0, HALL_EAVE, ez1)
    r1 = (rx0, HALL_RIDGE, rz)
    r2 = (rx1, HALL_RIDGE, rz)
    mesh.quad(eD, eC, r2, r1, 8, (0.0, 1.0, 0.55), shade=1.0)
    mesh.quad(eB, eA, r1, r2, 8, (0.0, 1.0, -0.55), shade=1.0)
    mesh.add_tri(eA, eD, r1, 8, (-0.4, 1.0, 0.0), shade=1.0)
    mesh.add_tri(eC, eB, r2, 8, (0.4, 1.0, 0.0), shade=1.0)

    # --- stage box (22 m) in the southeast
    sx0, sx1, sz0, sz1 = 2.0, 12.5, 2.5, 14.5
    sb_h = STAGE_TOP - 0.35
    stage_walls = [
        ((sx0, sz1), (sx1, sz1), (0.0, 1.0)),
        ((sx1, sz1), (sx1, sz0), (1.0, 0.0)),
        ((sx1, sz0), (sx0, sz0), (0.0, -1.0)),
        ((sx0, sz0), (sx0, sz1), (-1.0, 0.0)),
    ]
    for (a, b, hint2) in stage_walls:
        fac = Facade(a, b, hint2)
        mesh.quad(
            fac.pt(0, ry, 0), fac.pt(fac.length, ry, 0), fac.pt(fac.length, sb_h, 0), fac.pt(0, sb_h, 0),
            0, (hint2[0], 0.0, hint2[1]),
            uvs=((0.0, -ry / TILE[0]), (fac.length / TILE[0], -ry / TILE[0]),
                 (fac.length / TILE[0], -sb_h / TILE[0]), (0.0, -sb_h / TILE[0])),
        )
    ov = 0.20
    cap_x0, cap_x1, cap_z0, cap_z1 = sx0 - ov, sx1 + ov, sz0 - ov, sz1 + ov
    cap_y0 = sb_h
    mesh.quad((cap_x0, cap_y0, cap_z1), (cap_x1, cap_y0, cap_z1), (cap_x1, STAGE_TOP, cap_z1), (cap_x0, STAGE_TOP, cap_z1), 2, (0, 0, 1), shade=0.95)
    mesh.quad((cap_x1, cap_y0, cap_z0), (cap_x0, cap_y0, cap_z0), (cap_x0, STAGE_TOP, cap_z0), (cap_x1, STAGE_TOP, cap_z0), 2, (0, 0, -1), shade=0.95)
    mesh.quad((cap_x0, cap_y0, cap_z0), (cap_x0, cap_y0, cap_z1), (cap_x0, STAGE_TOP, cap_z1), (cap_x0, STAGE_TOP, cap_z0), 2, (-1, 0, 0), shade=0.95)
    mesh.quad((cap_x1, cap_y0, cap_z1), (cap_x1, cap_y0, cap_z0), (cap_x1, STAGE_TOP, cap_z0), (cap_x1, STAGE_TOP, cap_z1), 2, (1, 0, 0), shade=0.95)
    mesh.quad((cap_x0, STAGE_TOP, cap_z0), (cap_x1, STAGE_TOP, cap_z0), (cap_x1, STAGE_TOP, cap_z1), (cap_x0, STAGE_TOP, cap_z1), 6, (0, 1, 0), shade=0.95)
    mesh.quad((cap_x0, cap_y0, cap_z1), (cap_x1, cap_y0, cap_z1), (sx1, cap_y0, sz1), (sx0, cap_y0, sz1), 2, (0, -1, 0), shade=0.7)
    mesh.quad((cap_x1, cap_y0, cap_z0), (cap_x0, cap_y0, cap_z0), (sx0, cap_y0, sz0), (sx1, cap_y0, sz0), 2, (0, -1, 0), shade=0.7)
    mesh.quad((cap_x0, cap_y0, cap_z0), (cap_x0, cap_y0, cap_z1), (sx0, cap_y0, sz1), (sx0, cap_y0, sz0), 2, (0, -1, 0), shade=0.7)
    mesh.quad((cap_x1, cap_y0, cap_z1), (cap_x1, cap_y0, cap_z0), (sx1, cap_y0, sz0), (sx1, cap_y0, sz1), 2, (0, -1, 0), shade=0.7)
    return mesh


# ---------------------------------------------------------------------------
# GLB writer


def write_glb(path, mesh, lod, textures, use_color):
    used = sorted({p for *_, p in mesh.tris})
    if used != sorted(textures):
        raise SystemExit(f"panel/texture mismatch {used} vs {sorted(textures)}")
    index_map = {}
    verts = []
    remap = []
    for i in range(len(mesh.pos)):
        key = (
            mesh.pos[i], mesh.nrm[i], int(mesh.panel[i]), mesh.uv[i],
            mesh.col[i] if use_color else None,
        )
        vid = index_map.get(key)
        if vid is None:
            vid = len(verts)
            index_map[key] = vid
            verts.append(key)
        remap.append(vid)
    raw = bytearray()
    views = []
    accs = []

    def add_view(data, target=None):
        pad = (-len(raw)) % 4
        if pad:
            raw.extend(b"\x00" * pad)
        off = len(raw)
        raw.extend(data)
        item = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            item["target"] = target
        views.append(item)
        return len(views) - 1

    pos_blob = bytearray()
    xs = [v[0][0] for v in verts]
    ys = [v[0][1] for v in verts]
    zs = [v[0][2] for v in verts]
    for v in verts:
        pos_blob.extend(struct.pack("<3f", *v[0]))
    pos_acc = len(accs)
    accs.append({
        "bufferView": add_view(pos_blob, 34962),
        "componentType": 5126, "count": len(verts), "type": "VEC3",
        "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)],
    })
    nrm_blob = bytearray()
    for v in verts:
        q = [max(-127, min(127, int(round(c * 127.0)))) for c in v[1]]
        nrm_blob.extend(struct.pack("<3b", *q))
    nrm_acc = len(accs)
    accs.append({
        "bufferView": add_view(nrm_blob, 34962),
        "componentType": 5120, "normalized": True, "count": len(verts), "type": "VEC3",
    })
    uv_blob = bytearray()
    for v in verts:
        uv_blob.extend(struct.pack("<2f", v[3][0], v[3][1]))
    uv_acc = len(accs)
    accs.append({
        "bufferView": add_view(uv_blob, 34962),
        "componentType": 5126, "count": len(verts), "type": "VEC2",
    })
    col_acc = None
    if use_color:
        col_blob = bytearray()
        for v in verts:
            col_blob.extend(bytes(v[4]))
        col_acc = len(accs)
        accs.append({
            "bufferView": add_view(col_blob, 34962),
            "componentType": 5121, "normalized": True, "count": len(verts), "type": "VEC4",
        })
    pan_blob = bytearray()
    for v in verts:
        pan_blob.append(v[2])
    pan_acc = len(accs)
    accs.append({
        "bufferView": add_view(pan_blob, 34962),
        "componentType": 5121, "normalized": False, "count": len(verts), "type": "SCALAR",
    })
    index_comp = 5123 if len(verts) <= 65535 else 5125
    index_fmt = "H" if index_comp == 5123 else "I"
    prims = []
    tri_count = 0
    for panel in used:
        inds = [remap[i] for tri in mesh.tris if tri[3] == panel for i in tri[:3]]
        tri_count += len(inds) // 3
        blob = struct.pack("<" + index_fmt * len(inds), *inds)
        vidx = add_view(blob, 34963)
        iacc = len(accs)
        accs.append({
            "bufferView": vidx, "componentType": index_comp,
            "count": len(inds), "type": "SCALAR",
        })
        attrs = {
            "POSITION": pos_acc, "NORMAL": nrm_acc, "TEXCOORD_0": uv_acc,
            "_PANEL": pan_acc,
        }
        if use_color:
            attrs["COLOR_0"] = col_acc
        prims.append({
            "attributes": attrs,
            "indices": iacc, "material": panel, "mode": 4,
        })
    images = []
    for panel in used:
        name, png_data = textures[panel]
        images.append({
            "name": name, "mimeType": "image/png",
            "bufferView": add_view(png_data),
        })
    materials = []
    for panel in used:
        metal, rough = PBR[panel]
        mat = {
            "name": PANELS[str(panel)],
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": used.index(panel)},
                "metallicFactor": metal,
                "roughnessFactor": rough,
            },
        }
        if panel in (7, 11):
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = 0.5
            mat["doubleSided"] = True
        elif panel == 3:
            mat["doubleSided"] = True
        materials.append(mat)
    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca/geometry/teatro-macedonio-alcala.py",
            "copyright": "Oaxaca 3D. CC-BY-4.0. Original schematic geometry and procedural textures.",
        },
        "extensionsUsed": ["KHR_mesh_quantization"],
        "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "teatro-macedonio-alcala"}],
        "meshes": [{"primitives": prims}],
        "materials": materials,
        "textures": [{"sampler": 0, "source": n} for n in range(len(images))],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "images": images,
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": views,
        "accessors": accs,
    }
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    total = 12 + 8 + len(js) + 8 + len(raw)
    out = b"".join((
        b"glTF", struct.pack("<II", 2, total),
        struct.pack("<I4s", len(js), b"JSON"), js,
        struct.pack("<I4s", len(raw), b"BIN\x00"), bytes(raw),
    ))
    if len(out) != total:
        raise SystemExit("glb length mismatch")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return {
        "bytes": len(out), "verts": len(verts), "tris": tri_count,
        "images": [(im["name"], len(textures[p][1])) for p, im in zip(used, images)],
    }


def write_meta(path):
    doc = {
        "version": 1,
        "id": "teatro-macedonio-alcala",
        "name": "Teatro Macedonio Alcalá",
        "city_id": "oaxaca",
        "center": list(CENTER),
        "heading_deg": HEADING_DEG,
        "height_m": None,
        "height_source": None,
        "notes": "Sin altura publicada (height_m null). Huella OSM 43.4 x 42.2 m girada 11.68 grados; alturas medidas por este proyecto con el modelo de superficie de INEGI 1.5 m (2019-2021): cuerpo 14-16 m, sala 19.8 m, caja escénica 22.0 m. Cúpula, linterna (20.95 m) y asta (hasta 22.0 m), vanos, columnas, friso con inscripción, ojos de buey en volumen en lod1, copetes tallados, herrería, jarrones, azotea y colores son esquema de modelado; la techumbre de la sala se dibuja como lámina gris clara porque el modelo INEGI aporta alturas y no materiales.",
        "author": "Oaxaca 3D (proyecto local)",
        "license": "CC-BY-4.0",
        "units": "m",
        "up": "Y",
        "base_y": 0,
        "lod0": "lod0.glb",
        "lod1": "lod1.glb",
        "y_min": 0.0,
        "y_max": STAGE_TOP,
        "attributes": ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"],
        "panels": PANELS,
        "hide_ids": [179700],
        "osm_way_id": 253378452,
        "source": "OpenStreetMap contributors (ODbL 1.0), way 253378452; Overture Maps Foundation (ODbL), public/data/city.pmtiles building 179700; alturas propias con modelos INEGI 1.5 m (2019-2021)",
        "attribution": "(c) OpenStreetMap contributors (ODbL); Overture Maps Foundation (ODbL); INEGI (modelos digitales de elevación)",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tex_by_lod = {0: texture_set(0), 1: texture_set(1)}
    for lod in (0, 1):
        mesh = build(lod)
        b = mesh.bounds()
        if abs(b[2]) > 1e-5:
            raise SystemExit(f"lod{lod} base y={b[2]}")
        if abs(b[3] - STAGE_TOP) > 1e-5:
            raise SystemExit(f"lod{lod} top y={b[3]}")
        stats = write_glb(OUT / f"lod{lod}.glb", mesh, lod, tex_by_lod[lod], use_color=(lod == 1))
        limit = SIZE_LIMITS[lod]
        if stats["bytes"] >= limit:
            raise SystemExit(f"lod{lod} too large: {stats['bytes']} >= {limit}")
        print(
            f"wrote lod{lod} bytes={stats['bytes']} verts={stats['verts']} tris={stats['tris']} "
            f"y={b[2]:.4f}..{b[3]:.4f} x={b[0]:.3f}..{b[1]:.3f} z={b[4]:.3f}..{b[5]:.3f} "
            f"textures={stats['images']}"
        )
    write_meta(OUT / "meta.json")
    print("wrote meta.json")


if __name__ == "__main__":
    main()
