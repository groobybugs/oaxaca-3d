#!/usr/bin/env python3
"""Basílica de Nuestra Señora de la Soledad (Oaxaca), modelo propio.

Solo biblioteca estándar. Toma de Pachuca 3D las funciones de malla, PNG procedural y
escritura GLB cuantizada, adaptadas a un nodo identidad con POSITION float32.

Datos locales usados:
  - Huella OSM way 155296070 (10 vértices, incluida en este script).
  - Centroide de la huella en [-96.7301915, 17.0635006], WGS84.
  - Giro calculado con los lados largos de la huella en ENU local (Mercator conforme):
    heading = 9.5549° horario desde el norte. Fachada al oriente (+X), cúpula al poniente.
  - Alturas de referencia INEGI (modelo de superficie menos terreno, 1.5 m):
    nave 15-17 m, punto más alto 24.6 m en la cúpula. No hay altura publicada.
  - La distribución de vanos, columnas, nichos, relieves y campanarios es esquema de
    modelado, no un levantamiento. Las texturas son procedurales y propias.

Salida:
  public/landmarks/soledad/lod0.glb  (< 110 KB)
  public/landmarks/soledad/lod1.glb  (< 250 KB)
  public/landmarks/soledad/meta.json

Ejecutar desde la raíz del repo:
  python3 -B geometry/soledad.py
"""
from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "public" / "landmarks" / "soledad"
META_PATH = OUT_DIR / "meta.json"

CENTER = (-96.7301915, 17.0635006)
OSM_WAY_ID = 155296070
HIDE_IDS = [174106]
CITY_ID = "oaxaca"
AUTHOR = "Oaxaca 3D (proyecto local)"
LICENSE = "CC-BY-4.0"
HEIGHT_M = 24.6
DESCRIPTION = (
    "Basílica de Nuestra Señora de la Soledad, barroca y de cruz latina, con portada "
    "de color crema en biombo al oriente, torres de cantera verde y cúpula de "
    "azulejo al poniente. La nave (15 a 17 m) y el punto más alto (24.6 m) quedan como "
    "medida por este proyecto con el modelo de superficie de INEGI. Nichos y relieves "
    "son esquema."
)
SOURCE = "https://es.wikipedia.org/wiki/Bas%C3%ADlica_de_Nuestra_Se%C3%B1ora_de_la_Soledad_(Oaxaca)"

# OSM way 155296070 (closed ring, last coord equals first)
FOOTPRINT_LL = [
    (-96.7302049, 17.06344),
    (-96.7299366, 17.0633968),
    (-96.729908, 17.0635597),
    (-96.7301728, 17.0636023),
    (-96.7301666, 17.0636374),
    (-96.7303615, 17.0636688),
    (-96.7303717, 17.0636109),
    (-96.7304045, 17.0634249),
    (-96.7304152, 17.063364),
    (-96.7302237, 17.0633332),
]

R_EARTH = 6378137.0
SIZE_LIMITS = {0: 110 * 1024, 1: 250 * 1024}

PANELS = {
    "0": "cantera_verde",
    "1": "cantera_crema",
    "2": "madera",
    "3": "ventana",
    "4": "azulejo",
    "5": "boveda",
    "6": "metal",
    "7": "ladrillo",
    "8": "encalado",
    "9": "azulejo_torre",
    "10": "campanario",
    "11": "nicho_fondo",
}

# Nominal single-surface colours used to design the procedural textures.
# Albedo slightly lighter than the photo hex values because the viewer darkens models.
PALETTE = {
    0: (182, 178, 154),   # sillar gris verdoso #B1AA93, #C4BFA8, #A9AD94 con manchas ocres
    1: (253, 231, 187),   # cantera crema calida tres tonos calibrados a visor cerca
    2: (192, 150, 108),   # madera café clara (en sombra del visor queda sobre 60)
    3: (142, 156, 166),   # vidrio gris azulado claro, nunca negro
    4: (110, 123, 131),   # azulejo gastado de la cúpula (tono bajado del #4E6F8A citado)
    5: (230, 224, 210),   # bóveda encalada crema
    6: (156, 136, 100),   # metal bronce cálido claro (rejas y cruces sobre 60 de luminancia)
    7: (184, 122, 98),    # ladrillo rojo apagado para filos
    8: (240, 236, 226),   # muro encalado blanco
    9: (201, 169, 78),    # cupulita zigzag #C9A94E, #4F6F8F y blanco
    10: (154, 146, 130),  # fondo campanario aclarado (se ve ~#7D7668 y >60 lum)
    11: (241, 217, 179),  # fondo de nicho #A08A6C en visor (con COLOR_0 ao 0.85)
}


def _clamp8(v):
    return max(0, min(255, int(round(v))))


def _hash01(x, y, seed):
    n = (int(x) * 374761393 + int(y) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _noise(x, y, seed):
    xi, yi = math.floor(x), math.floor(y)
    tx, ty = x - xi, y - yi
    tx = tx * tx * (3 - 2 * tx)
    ty = ty * ty * (3 - 2 * ty)
    a = _hash01(xi, yi, seed)
    b = _hash01(xi + 1, yi, seed)
    c = _hash01(xi, yi + 1, seed)
    d = _hash01(xi + 1, yi + 1, seed)
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


def _mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(3))


def _png_bytes(width, height, rgb):
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF
        )

    return b"".join((
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)),
        chunk(b"IDAT", zlib.compress(bytes(raw), 9)),
        chunk(b"IEND", b""),
    ))


# ---------------------------------------------------------------------------
# Local frame and footprint

def lonlat_to_local(lon, lat):
    """East and south metres in conformal Mercator at CENTER latitude."""
    lat0 = CENTER[1]
    scale = R_EARTH * math.cos(math.radians(lat0))
    x0 = math.radians(CENTER[0])
    y0 = math.log(math.tan(math.pi / 4.0 + math.radians(lat0) / 2.0))
    x = math.radians(lon)
    y = math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))
    return scale * (x - x0), -scale * (y - y0)


def footprint_local():
    """OSM ring in local unrotated (east, south) metres relative to CENTER."""
    pts = [lonlat_to_local(lon, lat) for lon, lat in FOOTPRINT_LL]
    area = cx = cz = 0.0
    n = len(pts)
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        cr = x1 * z2 - x2 * z1
        area += cr
        cx += (x1 + x2) * cr
        cz += (z1 + z2) * cr
    area *= 0.5
    cx /= 6.0 * area
    cz /= 6.0 * area
    return [(x - cx, z - cz) for x, z in pts]


def calculate_heading(pts):
    """Long-wall compass heading in degrees, folded modulo 90 with length weights."""
    sw = cw = 0.0
    n = len(pts)
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        dx, dz = x2 - x1, z2 - z1
        length = math.hypot(dx, dz)
        bearing = math.degrees(math.atan2(dx, -dz))  # clockwise from north
        h = (bearing - 90.0) % 90.0
        r = math.radians(h * 4.0)
        sw += length * math.sin(r)
        cw += length * math.cos(r)
    return (math.degrees(math.atan2(sw, cw)) / 4.0) % 90.0


def to_model(pts, heading_deg):
    """Unrotated local (east,south) -> model (x along nave, z south), heading removed."""
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    out = []
    for x, z in pts:
        # ENU north = -z; model +X points compass 90+h: E=c, N=-s
        en = x * c + z * s
        zz = -x * s + z * c
        out.append((en, zz))
    return out


# ---------------------------------------------------------------------------
# Mesh

def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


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
        return (0.0, 1.0, 0.0)
    return (v[0] / length, v[1] / length, v[2] / length)


class Mesh:
    def __init__(self):
        self.pos = []
        self.nrm = []
        self.panel = []
        self.dressed = []
        self.uvs = []
        self.ao = []
        self.ao_scale = 1.0
        self.surface = False
        self.tris = []

    def add_tri(self, a, b, c, panel, hint, uv=None):
        n = cross(sub(b, a), sub(c, a))
        if dot(n, n) < 1e-16:
            return
        if dot(n, hint) < 0:
            b, c = c, b
            if uv is not None:
                uv = (uv[0], uv[2], uv[1])
        base = len(self.pos)
        for p in (a, b, c):
            self.pos.append(p)
            self.nrm.append(unit(cross(sub(b, a), sub(c, a))))
            self.panel.append(panel)
            self.dressed.append(self.surface)
            self.ao.append(self.ao_scale)
        if uv is not None:
            self.uvs.extend(uv)
        else:
            self.uvs.extend([None, None, None])
        self.tris.append((base, base + 1, base + 2, panel))

    def add_smooth(self, a, b, c, na, nb, nc, panel, hint, uv=None):
        n = cross(sub(b, a), sub(c, a))
        if dot(n, n) < 1e-16:
            return
        if dot(n, hint) < 0:
            b, c = c, b
            nb, nc = nc, nb
            if uv is not None:
                uv = (uv[0], uv[2], uv[1])
        base = len(self.pos)
        for p, nv in ((a, na), (b, nb), (c, nc)):
            self.pos.append(p)
            self.nrm.append(unit(nv))
            self.panel.append(panel)
            self.dressed.append(self.surface)
            self.ao.append(self.ao_scale)
        self.uvs.extend(list(uv) if uv is not None else [None, None, None])
        self.tris.append((base, base + 1, base + 2, panel))

    def quad(self, a, b, c, d, panel, hint, uv=None):
        if uv is None:
            self.add_tri(a, b, c, panel, hint)
            self.add_tri(a, c, d, panel, hint)
        else:
            self.add_tri(a, b, c, panel, hint, (uv[0], uv[1], uv[2]))
            self.add_tri(a, c, d, panel, hint, (uv[0], uv[2], uv[3]))

    def bounds(self):
        xs = [p[0] for p in self.pos]
        ys = [p[1] for p in self.pos]
        zs = [p[2] for p in self.pos]
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def add_oriented_box(mesh, center, ex, ey, ez, hx, hy, hz, panel):
    corners = []
    for sz in (-1, 1):
        for sy in (-1, 1):
            for sx in (-1, 1):
                p = center
                p = add(p, mul(ex, sx * hx))
                p = add(p, mul(ey, sy * hy))
                p = add(p, mul(ez, sz * hz))
                corners.append(p)
    # index = sx + 2*sy + 4*sz with sx,sy,sz in {0,1}
    def idx(ix, iy, iz):
        return ix + 2 * iy + 4 * iz

    # faces: -z, +z, -x, +x, -y, +y
    faces = (
        ((0, 2, 3, 1), mul(ez, -1)),
        ((4, 5, 7, 6), ez),
        ((0, 4, 6, 2), mul(ex, -1)),
        ((1, 3, 7, 5), ex),
        ((0, 1, 5, 4), mul(ey, -1)),
        ((2, 6, 7, 3), ey),
    )
    for ids, hint in faces:
        mesh.quad(*(corners[i] for i in ids), panel, hint)


def add_box(mesh, x0, y0, z0, x1, y1, z1, panel):
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0
    add_oriented_box(
        mesh,
        ((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
        (1, 0, 0), (0, 1, 0), (0, 0, 1),
        (x1 - x0) * 0.5, (y1 - y0) * 0.5, (z1 - z0) * 0.5,
        panel,
    )


def add_box_up(mesh, x0, y0, z0, x1, y1, z1, panel):
    """Axis-aligned box without bottom face (rests on ground or slab)."""
    mesh.quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), panel, (0, 0, 1))
    mesh.quad((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), panel, (0, 0, -1))
    mesh.quad((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), panel, (-1, 0, 0))
    mesh.quad((x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), panel, (1, 0, 0))
    mesh.quad((x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0), panel, (0, 1, 0))


def add_cylinder(mesh, cx, cz, y0, y1, radius, seg, panel, caps=False, r_top=None, slope_normal=False):
    if r_top is None:
        r_top = radius
    ring = []
    for i in range(seg):
        a = 2.0 * math.pi * i / seg
        ring.append((math.cos(a), math.sin(a)))
    for i in range(seg):
        c0, s0 = ring[i]
        c1, s1 = ring[(i + 1) % seg]
        p0 = (cx + radius * c0, y0, cz + radius * s0)
        p1 = (cx + radius * c1, y0, cz + radius * s1)
        p2 = (cx + r_top * c1, y1, cz + r_top * s1)
        p3 = (cx + r_top * c0, y1, cz + r_top * s0)
        if slope_normal:
            dy = y1 - y0
            dr = max(0.02, radius - r_top)
            nl = math.hypot(dy, dr)
            n0 = (c0 * dy / nl, dr / nl, s0 * dy / nl)
            n1 = (c1 * dy / nl, dr / nl, s1 * dy / nl)
        else:
            n0 = (c0, 0.0, s0)
            n1 = (c1, 0.0, s1)
        mesh.add_smooth(p0, p1, p2, n0, n1, n1, panel, n0)
        mesh.add_smooth(p0, p2, p3, n0, n1, n0, panel, n0)
        if caps:
            mesh.add_tri(p1, p0, (cx, y0, cz), panel, (0, -1, 0))
            mesh.add_tri(p3, p2, (cx, y1, cz), panel, (0, 1, 0))


def add_frustum(mesh, cx, cz, y0, y1, r0, r1, seg, panel, phase=0.0, caps=True):
    def ring_pt(r, a):
        return (cx + r * math.cos(a), 0.0, cz + r * math.sin(a))

    for i in range(seg):
        a0 = phase + 2.0 * math.pi * i / seg
        a1 = phase + 2.0 * math.pi * (i + 1) / seg
        b0 = ring_pt(r0, a0)
        b1 = ring_pt(r0, a1)
        t0 = ring_pt(r1, a0)
        t1 = ring_pt(r1, a1)
        p0 = (b0[0], y0, b0[2])
        p1 = (b1[0], y0, b1[2])
        p2 = (t1[0], y1, t1[2])
        p3 = (t0[0], y1, t0[2])
        am = (a0 + a1) * 0.5
        hint = (math.cos(am), 0.25 if r1 < r0 else 0.05, math.sin(am))
        mesh.quad(p0, p1, p2, p3, panel, hint)
        if caps:
            mesh.add_tri(
                (cx, y0, cz), (b1[0], y0, b1[2]), (b0[0], y0, b0[2]), panel, (0, -1, 0)
            )
            mesh.add_tri(
                (cx, y1, cz), (t0[0], y1, t0[2]), (t1[0], y1, t1[2]), panel, (0, 1, 0)
            )


def add_vault(mesh, axis, fixed, half_span, start, end, y_spring, y_crown, panel,
              seg_arc, seg_along, ribs=(), rib_panel=1, uv_tile=2.6):
    """Barrel vault (half ellipse) along x or z. fixed = centre of cross span."""
    rise = y_crown - y_spring

    # cumulative arc length (relative units in metres, exact from endpoints at 2 points)
    def section(u):
        a = math.pi * u  # 0..pi
        s = half_span * math.cos(a)
        y = y_spring + rise * math.sin(a)
        return s, y

    arc_len = [0.0]
    prev = section(0.0)
    for j in range(1, seg_arc + 1):
        p = section(j / seg_arc)
        arc_len.append(arc_len[-1] + math.hypot(p[0] - prev[0], p[1] - prev[1]))
        prev = p

    def point(station, s, y):
        if axis == "x":
            return (station, y, fixed + s)
        return (fixed + s, y, station)

    def uv(station, u_arc, j):
        # texture: tiles run along axis and across arch
        return (station / uv_tile, arc_len[j] / uv_tile)

    stations = [start + (end - start) * i / seg_along for i in range(seg_along + 1)]
    for i in range(seg_along):
        x0, x1 = stations[i], stations[i + 1]
        for j in range(seg_arc):
            s0, yy0 = section(j / seg_arc)
            s1, yy1 = section((j + 1) / seg_arc)
            p00 = point(x0, s0, yy0)
            p10 = point(x1, s0, yy0)
            p11 = point(x1, s1, yy1)
            p01 = point(x0, s1, yy1)
            am = math.pi * (j + 0.5) / seg_arc
            sm = half_span * math.cos(am)
            ym = math.sin(am)
            if axis == "x":
                hint = (0.0, 0.3 + ym, sm / half_span)
            else:
                hint = (sm / half_span, 0.3 + ym, 0.0)
            uvq = (
                uv(x0, 0, j), uv(x1, 0, j), uv(x1, 0, j + 1), uv(x0, 0, j + 1),
            )
            mesh.quad(p00, p10, p11, p01, panel, hint, uvq)

    # Raised transverse ribs (geometry gives real volume and joints)
    for station in ribs:
        rw = 0.17
        hout = 0.14
        for j in range(seg_arc):
            s0, yy0 = section(j / seg_arc)
            s1, yy1 = section((j + 1) / seg_arc)
            # outward radial scale approximation from ellipse normals
            def out_pt(st, s, y):
                # offset radially in (s, y) plane from vault centre y_spring
                dy = y - y_spring
                length = math.hypot(s / max(half_span, 1e-6), dy / max(rise, 1e-6))
                if length < 1e-6:
                    return point(st, s, y + hout)
                ns = (s / (half_span * half_span)) / length
                ny = (dy / (rise * rise)) / length
                nl = math.hypot(ns, ny)
                return point(st, s + ns / nl * hout, y + ny / nl * hout)

            a0 = point(station - rw, s0, yy0)
            a1 = point(station + rw, s0, yy0)
            a2 = point(station + rw, s1, yy1)
            a3 = point(station - rw, s1, yy1)
            b0 = out_pt(station - rw, s0, yy0)
            b1 = out_pt(station + rw, s0, yy0)
            b2 = out_pt(station + rw, s1, yy1)
            b3 = out_pt(station - rw, s1, yy1)
            am = math.pi * (j + 0.5) / seg_arc
            sm = half_span * math.cos(am)
            ym = math.sin(am)
            if axis == "x":
                out_hint = (0.0, 0.3 + ym, sm / half_span)
                side0 = (-1.0, 0.0, 0.0)
                side1 = (1.0, 0.0, 0.0)
            else:
                out_hint = (sm / half_span, 0.3 + ym, 0.0)
                side0 = (0.0, 0.0, -1.0)
                side1 = (0.0, 0.0, 1.0)
            mesh.quad(b0, b1, b2, b3, rib_panel, out_hint)
            mesh.quad(a0, b0, b3, a3, rib_panel, side0)
            mesh.quad(a1, a2, b2, b1, rib_panel, side1)


def add_opening(mesh, origin, ex, ey, ez, width, y0, y1, depth, frame_w,
                panel_back, panel_frame, sill=True, lod=1, mullion=False):
    """Recessed opening: backing plane, reveal walls, outer frame faces and ring."""
    if y1 <= y0 or width <= 0:
        return

    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    il, ir = -width * 0.5, width * 0.5
    ib = y0 - (frame_w * 0.65 if sill else 0.0)
    it = y1 + frame_w * 0.85
    ol, orr = il - frame_w, ir + frame_w
    ob = ib - frame_w * 0.65
    ot = it + frame_w * 0.75
    back_z = 0.02

    # opening backing
    mesh.quad(pt(il, y0, back_z), pt(ir, y0, back_z), pt(ir, y1, back_z),
              pt(il, y1, back_z), panel_back, ez)
    # inner reveals (four walls of the recess, from frame front to backing)
    mesh.quad(pt(il, ib, depth), pt(il, it, depth), pt(il, y1, back_z),
              pt(il, y0, back_z), panel_frame, ex)
    mesh.quad(pt(ir, it, depth), pt(ir, ib, depth), pt(ir, y0, back_z),
              pt(ir, y1, back_z), panel_frame, mul(ex, -1))
    mesh.quad(pt(il, it, depth), pt(ir, it, depth), pt(ir, y1, back_z),
              pt(il, y1, back_z), panel_frame, mul(ey, -1))
    mesh.quad(pt(ir, ib, depth), pt(il, ib, depth), pt(il, y0, back_z),
              pt(ir, y0, back_z), panel_frame, ey)
    # front ring (four faces at depth)
    mesh.quad(pt(ol, ob, depth), pt(il, ob, depth), pt(il, ot, depth),
              pt(ol, ot, depth), panel_frame, ez)
    mesh.quad(pt(ir, ob, depth), pt(orr, ob, depth), pt(orr, ot, depth),
              pt(ir, ot, depth), panel_frame, ez)
    mesh.quad(pt(il, it, depth), pt(ir, it, depth), pt(ir, ot, depth),
              pt(il, ot, depth), panel_frame, ez)
    mesh.quad(pt(il, ob, depth), pt(ir, ob, depth), pt(ir, ib, depth),
              pt(il, ib, depth), panel_frame, ez)
    # outer cheeks are omitted to stay light; the ring sits proud of the wall face
    if mullion:
        mw = max(0.05, width * 0.045)
        add_oriented_box(
            mesh, pt(0.0, (y0 + y1) * 0.5, 0.07), ex, ey, ez,
            mw * 0.5, (y1 - y0) * 0.48, 0.04, panel_frame,
        )
        add_oriented_box(
            mesh, pt(0.0, (y0 + y1) * 0.5, 0.07), ex, ey, ez,
            width * 0.48, mw * 0.5, 0.04, panel_frame,
        )


def add_opening_simple(mesh, origin, ex, ey, ez, width, y0, y1, panel_back=3, sill=True):
    a = add(add(add(origin, mul(ex, -width * 0.5)), mul(ey, y0)), mul(ez, 0.02))
    b = add(add(add(origin, mul(ex, width * 0.5)), mul(ey, y0)), mul(ez, 0.02))
    c = add(add(add(origin, mul(ex, width * 0.5)), mul(ey, y1)), mul(ez, 0.02))
    d = add(add(add(origin, mul(ex, -width * 0.5)), mul(ey, y1)), mul(ez, 0.02))
    mesh.quad(a, b, c, d, panel_back, ez)
    if sill:
        add_oriented_box(
            mesh, add(add(origin, mul(ey, y0 - 0.08)), mul(ez, 0.08)),
            ex, ey, ez, width * 0.5 + 0.12, 0.08, 0.08, 1,
        )


def add_poly_prism(mesh, origin, ex, ey, ez, pts, thick, panel):
    """Extrude a convex polygon pts=[(x,y)] from wall z=0 to z=thick (back omitted)."""
    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    x0, y0 = pts[0]
    for i in range(1, len(pts) - 1):
        mesh.add_tri(pt(x0, y0, thick), pt(pts[i][0], pts[i][1], thick),
                     pt(pts[i + 1][0], pts[i + 1][1], thick), panel, ez)
    for i in range(len(pts)):
        xa, ya = pts[i]
        xb, yb = pts[(i + 1) % len(pts)]
        mx, my = (xa + xb) * 0.5 - cx, (ya + yb) * 0.5 - cy
        hint = add(mul(ex, mx), mul(ey, my))
        mesh.quad(pt(xa, ya, 0.0), pt(xb, yb, 0.0), pt(xb, yb, thick),
                  pt(xa, ya, thick), panel, hint)


def add_relief_box(mesh, center, ex, ey, ez, hx, hy, hz, panel):
    """Wall-mounted block: front, two cheeks and top faces only (no back or bottom)."""
    def pt(x, y, z):
        return add(add(add(center, mul(ex, x)), mul(ey, y)), mul(ez, z))

    mesh.quad(pt(-hx, -hy, hz), pt(hx, -hy, hz), pt(hx, hy, hz), pt(-hx, hy, hz), panel, ez)
    mesh.quad(pt(-hx, -hy, -hz), pt(-hx, -hy, hz), pt(-hx, hy, hz), pt(-hx, hy, -hz), panel, mul(ex, -1))
    mesh.quad(pt(hx, -hy, hz), pt(hx, -hy, -hz), pt(hx, hy, -hz), pt(hx, hy, hz), panel, ex)
    mesh.quad(pt(-hx, hy, hz), pt(hx, hy, hz), pt(hx, hy, -hz), pt(-hx, hy, -hz), panel, ey)


def _arch_points(width, rise, seg):
    pts = []
    for k in range(seg + 1):
        a = math.pi * k / seg
        pts.append((width * 0.5 * math.cos(a), rise * math.sin(a)))
    return pts


def add_arch_panel(mesh, origin, ex, ey, ez, width, y0, y_spring, arch_rise,
                   depth, frame_w, panel_back, panel_frame, sill=False,
                   ring_seg=4, reveals=False):
    """Light arched opening: backing, front frame ring and jambs, optional sill."""
    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    # rectangular lower backing and semicircular/segmental fan above spring
    mesh.quad(pt(-width * 0.5, y0, 0.02), pt(width * 0.5, y0, 0.02),
              pt(width * 0.5, y_spring, 0.02), pt(-width * 0.5, y_spring, 0.02),
              panel_back, ez)
    arc = _arch_points(width, arch_rise, ring_seg)
    c_top = pt(0.0, y_spring, 0.02)
    for k in range(ring_seg):
        a0 = arc[k]; a1 = arc[k + 1]
        mesh.add_tri(c_top, pt(a0[0], y_spring + a0[1], 0.02),
                     pt(a1[0], y_spring + a1[1], 0.02), panel_back, ez)
    # front ring at depth
    fw = frame_w
    for k in range(ring_seg):
        a0 = arc[k]; a1 = arc[k + 1]
        i0 = pt(a0[0], y_spring + a0[1], depth)
        i1 = pt(a1[0], y_spring + a1[1], depth)
        o0 = pt((width * 0.5 + fw) * math.cos(math.pi * k / ring_seg),
                y_spring + (arch_rise + fw) * math.sin(math.pi * k / ring_seg), depth)
        o1 = pt((width * 0.5 + fw) * math.cos(math.pi * (k + 1) / ring_seg),
                y_spring + (arch_rise + fw) * math.sin(math.pi * (k + 1) / ring_seg), depth)
        mesh.quad(i0, o0, o1, i1, panel_frame, ez)
        if reveals:
            b0 = pt(a0[0], y_spring + a0[1], 0.02)
            b1 = pt(a1[0], y_spring + a1[1], 0.02)
            am = math.pi * (k + 0.5) / ring_seg
            hint = add(mul(mul(ex, math.cos(am)), -1.0), mul(ey, -math.sin(am)))
            mesh.quad(i0, i1, b1, b0, panel_frame, hint)
    # front jamb strips
    for sx in (-1.0, 1.0):
        x0 = sx * width * 0.5
        x1 = sx * (width * 0.5 + fw)
        mesh.quad(pt(x0, y0, depth), pt(x1, y0, depth), pt(x1, y_spring, depth),
                  pt(x0, y_spring, depth), panel_frame, ez)
        if reveals:
            hint = add(mul(ex, -sx), mul(ey, 0.0))
            mesh.quad(pt(x0, y0, depth), pt(x0, y_spring, depth),
                      pt(x0, y_spring, 0.02), pt(x0, y0, 0.02),
                      panel_frame, hint)
    if sill:
        mesh.quad(pt(-(hw_s := width * 0.5 + fw * 1.2), y0 - fw * 0.9, depth),
                  pt(hw_s, y0 - fw * 0.9, depth), pt(hw_s, y0, depth),
                  pt(-hw_s, y0, depth), panel_frame, ez)


def add_arch_portal(mesh, origin, ex, ey, ez, width, y0, y_spring, arch_rise,
                    depth, frame_w, panel_back, panel_frame, lod=1, ring_seg=5):
    """Full arched portal: jambs, ring, reveals, backing and keystone."""
    add_arch_panel(mesh, origin, ex, ey, ez, width, y0, y_spring, arch_rise,
                   depth, frame_w, panel_back, panel_frame, sill=False,
                   ring_seg=ring_seg, reveals=(lod >= 1))

    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    if lod >= 1:
        fw = frame_w
        for sx in (-1.0, 1.0):
            c = pt(sx * (width * 0.5 + fw * 0.5), (y0 + y_spring) * 0.5, depth * 0.5)
            add_relief_box(mesh, c, ex, ey, ez,
                           fw * 0.5, (y_spring - y0) * 0.5, depth * 0.5, panel_frame)



def add_volute(mesh, center, ex, ey, ez, r_in, r_out, a0_deg, a1_deg, thick, panel, seg=10):
    """Roleo en C con ojo central y sombra en COLOR_0 en su canto para leer el giro."""
    def pt(x, y, z):
        return add(add(add(center, mul(ex, x)), mul(ey, y)), mul(ez, z))

    a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
    inner, outer = [], []
    for k in range(seg + 1):
        a = a0 + (a1 - a0) * k / seg
        inner.append((r_in * math.cos(a), r_in * math.sin(a)))
        outer.append((r_out * math.cos(a), r_out * math.sin(a)))
    prev_ao = mesh.ao_scale
    for k in range(seg):
        q0 = pt(inner[k][0], inner[k][1], thick)
        q1 = pt(outer[k][0], outer[k][1], thick)
        q2 = pt(outer[k + 1][0], outer[k + 1][1], thick)
        q3 = pt(inner[k + 1][0], inner[k + 1][1], thick)
        mesh.ao_scale = prev_ao
        mesh.quad(q0, q1, q2, q3, panel, ez)
        am = a0 + (a1 - a0) * (k + 0.5) / seg
        hint = add(mul(ex, math.cos(am)), mul(ey, math.sin(am)))
        o0 = pt(outer[k][0], outer[k][1], 0.0)
        o1 = pt(outer[k + 1][0], outer[k + 1][1], 0.0)
        mesh.ao_scale = 0.78 * prev_ao
        mesh.quad(o0, o1, q2, q1, panel, hint)
    mesh.ao_scale = prev_ao
    r_eye = r_in + 0.04
    ez_front = thick + 0.02
    c_eye = pt(0.0, 0.0, ez_front)
    for k in range(8):
        b0 = 2.0 * math.pi * k / 8
        b1 = 2.0 * math.pi * (k + 1) / 8
        mesh.add_tri(c_eye, pt(r_eye * math.cos(b0), r_eye * math.sin(b0), ez_front),
                     pt(r_eye * math.cos(b1), r_eye * math.sin(b1), ez_front), panel, ez)


def add_arch_niche(mesh, origin, ex, ey, ez, width, y0, y_spring, arch_rise,
                   depth, panel_back, panel_frame, lod, figure=True):
    """Arched stone niche with dressed frame and saint; far LOD uses relief quads."""
    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    hw = width * 0.5
    if lod == 0:
        prev_l0_ao = mesh.ao_scale
        mesh.ao_scale = 0.85 if panel_back == 11 else prev_l0_ao
        mesh.quad(pt(-hw, y0, 0.03), pt(hw, y0, 0.03), pt(hw, y_spring + arch_rise * 0.6, 0.03),
                  pt(-hw, y_spring + arch_rise * 0.6, 0.03), panel_back, ez)
        mesh.ao_scale = 0.90
        if figure:
            fy = y0 + 0.10
            fh = (y_spring - y0) * 0.72
            mesh.quad(pt(-width * 0.17, fy, 0.08), pt(width * 0.17, fy, 0.08),
                      pt(width * 0.14, fy + fh, 0.08), pt(-width * 0.14, fy + fh, 0.08),
                      panel_frame, ez)
            mesh.quad(pt(-width * 0.09, fy + fh + 0.04, 0.08), pt(width * 0.09, fy + fh + 0.04, 0.08),
                      pt(width * 0.09, fy + fh + 0.24, 0.08), pt(-width * 0.09, fy + fh + 0.24, 0.08),
                      panel_frame, ez)
        mesh.ao_scale = prev_l0_ao
        return

    seg = 8 if lod >= 1 else 3
    fw = 0.12
    back_z = 0.03
    prev_ao = mesh.ao_scale
    mesh.ao_scale = 0.85 if panel_back == 11 else 0.80  # sombra en COLOR_0, gris >=150
    mesh.quad(pt(-hw, y0, back_z), pt(hw, y0, back_z), pt(hw, y_spring, back_z),
              pt(-hw, y_spring, back_z), panel_back, ez)
    c_back = pt(0.0, y_spring, back_z)
    for k in range(seg):
        a0 = math.pi * k / seg
        a1 = math.pi * (k + 1) / seg
        p0 = pt(hw * math.cos(a0), y_spring + arch_rise * math.sin(a0), back_z)
        p1 = pt(hw * math.cos(a1), y_spring + arch_rise * math.sin(a1), back_z)
        mesh.add_tri(c_back, p0, p1, panel_back, ez)
    mesh.ao_scale = prev_ao
    for k in range(seg):
        a0 = math.pi * k / seg
        a1 = math.pi * (k + 1) / seg
        i0 = pt(hw * math.cos(a0), y_spring + arch_rise * math.sin(a0), depth)
        i1 = pt(hw * math.cos(a1), y_spring + arch_rise * math.sin(a1), depth)
        o0 = pt((hw + fw) * math.cos(a0), y_spring + (arch_rise + fw) * math.sin(a0), depth)
        o1 = pt((hw + fw) * math.cos(a1), y_spring + (arch_rise + fw) * math.sin(a1), depth)
        mesh.quad(i0, o0, o1, i1, panel_frame, ez)
    for sx in (-1.0, 1.0):
        xa, xb = sx * hw, sx * (hw + fw)
        mesh.quad(pt(xa, y0, depth), pt(xb, y0, depth), pt(xb, y_spring, depth),
                  pt(xa, y_spring, depth), panel_frame, ez)
    if figure:
        prev_fig_ao = mesh.ao_scale
        mesh.ao_scale = 0.90  # figura un poco mas clara que el fondo del nicho
        fy = y0 + 0.10
        fh = (y_spring - y0) * 0.88
        wb, wt = width * 0.19, width * 0.13
        zf = back_z + 0.11
        mesh.quad(pt(-wb, fy, zf), pt(wb, fy, zf), pt(wt, fy + fh * 0.82, zf),
                  pt(-wt, fy + fh * 0.82, zf), panel_frame, ez)
        mesh.quad(pt(-wb, fy, zf - 0.07), pt(-wb, fy, zf), pt(-wt, fy + fh * 0.82, zf),
                  pt(-wt, fy + fh * 0.82, zf - 0.07), panel_frame, mul(ex, -1.0))
        mesh.quad(pt(wb, fy, zf), pt(wb, fy, zf - 0.07), pt(wt, fy + fh * 0.82, zf - 0.07),
                  pt(wt, fy + fh * 0.82, zf), panel_frame, ex)
        hr = width * 0.10
        mesh.quad(pt(-hr, fy + fh * 0.85, zf), pt(hr, fy + fh * 0.85, zf),
                  pt(hr, fy + fh * 1.02, zf), pt(-hr, fy + fh * 1.02, zf), panel_frame, ez)
        mesh.ao_scale = prev_fig_ao


def add_cornice_profile(mesh, p0, d, n, length, y, h, out, panel, lod):
    """Thick stepped cornice following one facade segment; overlaps at folds."""
    ey = (0.0, 1.0, 0.0)
    u0, u1 = -0.05, length + 0.05
    a0 = add(p0, mul(d, u0))
    if lod == 0:
        prof = [(out, 0.0), (out, h)]
        hints = [n]
    else:
        prof = [(0.0, 0.0), (out * 0.55, 0.0), (out * 0.55, h * 0.42),
                (out, h * 0.70), (out * 0.92, h), (0.0, h)]
        hints = [(0.0, -1.0, 0.0), n, n, n, (0.0, 1.0, 0.0)]
    for k in range(len(hints)):
        oa, ya = prof[k]
        ob, yb = prof[k + 1]
        q0 = add(a0, add(mul(n, oa), mul(ey, y + ya)))
        q1 = add(a0, add(mul(n, ob), mul(ey, y + yb)))
        q2 = add(q1, mul(d, u1 - u0))
        q3 = add(q0, mul(d, u1 - u0))
        mesh.quad(q0, q3, q2, q1, panel, hints[k])


def add_column_order(mesh, x, z, ez, y0, y1, r, panel, lod):
    """Engaged baroque column swept over 3 facets (lod1) or flat strip (lod0)."""
    ey = (0.0, 1.0, 0.0)
    ex = (ez[2], 0.0, -ez[0])  # horizontal tangent perpendicular to ez
    if lod == 0:
        c = add(add((x, 0.0, z), mul(ey, (y0 + y1) * 0.5)), mul(ez, r * 0.95))
        add_oriented_quad(mesh, c, ex, ey, ez, r * 0.95, (y1 - y0) * 0.5, panel)
        return
    n_col_v0 = len(mesh.pos)
    # Four height rings: base flare, shaft base, necking, capital top
    rings_y = (y0, y1 - 0.30, y1)
    rings_r = (r * 1.18, r * 0.92, r * 1.32)
    n_ang = 4  # 3 facets across half circle (-pi/2 .. +pi/2)
    grid = []
    for ry, rr in zip(rings_y, rings_r):
        row = []
        for j in range(n_ang):
            a = -math.pi * 0.5 + math.pi * j / (n_ang - 1)
            # angle 0 points along ez (outward), +/-pi/2 along +/-ex
            pos = add((x, ry, z), add(mul(ez, math.cos(a) * rr * 0.92 + 0.04),
                                    mul(ex, math.sin(a) * rr)))
            row.append(pos)
        grid.append(row)
    norms = []
    for j in range(n_ang):
        a = -math.pi * 0.5 + math.pi * j / (n_ang - 1)
        norms.append(unit(add(mul(ez, math.cos(a)), mul(ex, math.sin(a)))))
    for i in range(len(grid) - 1):
        for j in range(n_ang - 1):
            p00, p10 = grid[i][j], grid[i][j + 1]
            p11, p01 = grid[i + 1][j + 1], grid[i + 1][j]
            na, nb = norms[j], norms[j + 1]
            hint = unit(add(na, nb))
            mesh.add_smooth(p00, p10, p11, na, nb, nb, panel, hint)
            mesh.add_smooth(p00, p11, p01, na, nb, na, panel, hint)
    for vi in range(n_col_v0, len(mesh.pos)):
        nv = mesh.nrm[vi]
        facing = max(0.0, nv[0] * ez[0] + nv[2] * ez[2])
        mesh.ao[vi] = 0.70 + 0.30 * facing


def add_oriented_quad(mesh, center, ex, ey, ez, hx, hy, panel):
    def pt(x, y):
        return add(add(center, mul(ex, x)), mul(ey, y))
    mesh.quad(pt(-hx, -hy), pt(hx, -hy), pt(hx, hy), pt(-hx, hy), panel, ez)


def add_screen_wall(mesh, p0, d, n, length, y0, y1, panel, d_back):
    """Front and top quads of a portada wall segment (sides meet adjacent segments)."""
    ey = (0.0, 1.0, 0.0)
    a = add(p0, mul(ey, y0))
    b = add(a, mul(d, length))
    at = add(p0, mul(ey, y1))
    bt = add(at, mul(d, length))
    mesh.quad(a, b, bt, at, panel, n)
    mesh.quad(at, bt, add(bt, mul(n, -d_back)), add(at, mul(n, -d_back)), panel, ey)


def add_ochavado_relief(mesh, origin, ex, ey, ez, half_w, y0, y1, lod):
    """Rectangular outer molding, chamfered (ochavado) inner frame, cross relief."""
    def pt(x, y, z):
        return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))

    ym = (y0 + y1) * 0.5
    hh = (y1 - y0) * 0.5
    c = 0.36

    def oct_pts(w, h, ch):
        return [(-w + ch, -h), (w - ch, -h), (w, -h + ch), (w, h - ch),
                (w - ch, h), (-w + ch, h), (-w, h - ch), (-w, -h + ch)]

    # Outer square ring at z=0.12
    ow, oh = half_w + 0.14, hh + 0.12
    sq_in = [(-half_w, -hh), (half_w, -hh), (half_w, hh), (-half_w, hh)]
    sq_out = [(-ow, -oh), (ow, -oh), (ow, oh), (-ow, oh)]
    for k in range(4):
        kn = (k + 1) % 4
        mesh.quad(pt(sq_in[k][0], ym + sq_in[k][1], 0.12),
                  pt(sq_out[k][0], ym + sq_out[k][1], 0.12),
                  pt(sq_out[kn][0], ym + sq_out[kn][1], 0.12),
                  pt(sq_in[kn][0], ym + sq_in[kn][1], 0.12), 1, ez)
    # Stone backing covers full rectangle; ochavado ring sits proud at z=0.20
    mesh.quad(pt(-half_w, y0, 0.03), pt(half_w, y0, 0.03), pt(half_w, y1, 0.03),
              pt(-half_w, y1, 0.03), 0, ez)
    o_out = oct_pts(half_w, hh, c)
    o_in = oct_pts(half_w - 0.15, hh - 0.15, c * 0.85)
    back_z = 0.03
    for i in range(8):
        j = (i + 1) % 8
        mesh.quad(pt(o_in[i][0], ym + o_in[i][1], 0.20),
                  pt(o_out[i][0], ym + o_out[i][1], 0.20),
                  pt(o_out[j][0], ym + o_out[j][1], 0.20),
                  pt(o_in[j][0], ym + o_in[j][1], 0.20), 1, ez)
        if lod >= 1:
            mx = (o_in[i][0] + o_in[j][0]) * 0.5
            my = (o_in[i][1] + o_in[j][1]) * 0.5
            hint = add(mul(ex, -mx), mul(ey, -my))
            mesh.quad(pt(o_in[i][0], ym + o_in[i][1], 0.20),
                      pt(o_in[i][0], ym + o_in[i][1], back_z),
                      pt(o_in[j][0], ym + o_in[j][1], back_z),
                      pt(o_in[j][0], ym + o_in[j][1], 0.20), 1, hint)
    # Carved relief inside: cross on left, kneeling figure on right (cream stone)
    if lod == 0:
        mesh.quad(pt(-0.48, ym - 0.56, 0.10), pt(-0.36, ym - 0.56, 0.10),
                  pt(-0.36, ym + 0.50, 0.10), pt(-0.48, ym + 0.50, 0.10), 1, ez)
        return
    cross_c = pt(-0.42, ym - 0.05, 0.09)
    add_relief_box(mesh, cross_c, ex, ey, ez, 0.055, 0.56, 0.07, 1)
    arm_c = pt(-0.42, ym + 0.30, 0.09)
    add_relief_box(mesh, arm_c, ex, ey, ez, 0.30, 0.055, 0.07, 1)
    body_pts = [(0.16, ym - 0.58), (0.70, ym - 0.58), (0.56, ym + 0.12), (0.28, ym + 0.18)]
    add_poly_prism(mesh, origin, ex, ey, ez, body_pts, 0.17, 1)
    add_relief_box(mesh, pt(0.38, ym + 0.34, 0.10), ex, ey, ez, 0.12, 0.13, 0.07, 1)


def add_broken_pediment(mesh, origin, ex, ey, ez, half_w, y_base, height, thick, panel):
    """Fronton partido: two raking triangles forming a central V notch."""
    for sign in (-1.0, 1.0):
        a = (sign * half_w, y_base)
        b = (sign * 0.08, y_base + height * 0.36)
        c = (sign * half_w * 0.38, y_base + height)

        def pt(x, y, z):
            return add(add(add(origin, mul(ex, x)), mul(ey, y)), mul(ez, z))
        mesh.add_tri(pt(a[0], a[1], thick), pt(b[0], b[1], thick),
                     pt(c[0], c[1], thick), panel, ez)
        for p0, p1 in ((b, c), (c, a)):
            mx = (p0[0] + p1[0]) * 0.5 - sign * half_w * 0.4
            my = (p0[1] + p1[1]) * 0.5 - (y_base + height * 0.3)
            hint = add(mul(ex, mx), mul(ey, my))
            mesh.quad(pt(p0[0], p0[1], 0.0), pt(p1[0], p1[1], 0.0),
                      pt(p1[0], p1[1], thick), pt(p0[0], p0[1], thick), panel, hint)


# ---------------------------------------------------------------------------
# Procedural textures (stdlib only)

def _stone_texture(size, rows, cols, tones, seed, mortar_delta=10.0, ochre_every=0):
    """Hiladas horizontales de sillar en bloques de color liso con junta fina."""
    w = h = size
    rp = h / float(rows)
    cp = w / float(cols)
    out = bytearray()
    # Fila 1, columna 1 reservada al tono base para UV de superficies lisas
    for y in range(h):
        row = int(y / rp)
        ly = y - row * rp
        shift = (cp * 0.5) if (row & 1) else 0.0
        for x in range(w):
            sx = (x + shift) % w
            col = int(sx / cp) % cols
            lx = sx - col * cp
            if row == 1 and col == 1:
                r, g, b = tones[0]
            else:
                hsh = _hash01((col + 7) % cols, (row + 5) % rows, seed)
                idx = int(hsh * len(tones)) % len(tones)
                r, g, b = tones[idx]
                if ochre_every and _hash01(col, row, seed + 77) < 0.16:
                    r, g, b = (192, 178, 142)  # mancha ocre suave sobre piedra gris verdosa
            if lx < 1.0 or ly < 1.0:
                r -= mortar_delta
                g -= mortar_delta
                b -= mortar_delta - 1
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _azulejo_texture():
    """Azulejo gastado 64x64, azul grisáceo desaturado con motivos pálidos."""
    w = h = 64
    tile = 8
    base = (110, 123, 131)
    out = bytearray()
    for y in range(h):
        ty = y // tile
        ly = y % tile
        for x in range(w):
            tx = x // tile
            lx = x % tile
            var = _hash01(tx, ty, 401) - 0.5
            if lx < 1 or ly < 1:
                r, g, b = 82, 96, 106
            else:
                r = base[0] + var * 14
                g = base[1] + var * 14
                b = base[2] + var * 12
                motif = abs(lx - 3.5) + abs(ly - 3.5)
                if motif < 1.8:
                    r, g, b = 178, 190, 192
                elif 2.6 < motif < 3.6:
                    r, g, b = 130, 146, 156
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _boveda_texture():
    """Bóveda encalada crema clara con juntas muy suaves (64x64)."""
    w = h = 64
    out = bytearray()
    for y in range(h):
        for x in range(w):
            var = _hash01(x // 32, y // 32, 501) - 0.5
            grain = (_noise(x * 0.09, y * 0.09, 502) - 0.5) * 2.5
            r, g, b = 232, 226, 212
            r += var * 6 + grain
            g += var * 6 + grain
            b += var * 5 + grain
            if x % 32 == 0 or y % 32 == 0:
                r -= 18
                g -= 17
                b -= 15
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _ventana_texture():
    """Vidrio gris azulado claro con cruz de reja media, sin pixeles bajo 60 (64x64)."""
    w = h = 64
    out = bytearray()
    for y in range(h):
        for x in range(w):
            grain = (_noise(x * 0.45, y * 0.45, 601) - 0.5) * 6.0
            r, g, b = 142, 156, 166
            band = 6.0 * math.sin(x * 0.42 + y * 0.08)
            r += band + grain
            g += band + grain
            b += band + grain
            if x < 2 or y < 2 or abs(x - w // 2) < 1 or abs(y - h // 2) < 1:
                r, g, b = 124, 136, 146
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _madera_texture():
    """Madera cafe clara para portones (en sombra en el visor queda sobre 60)."""
    w = h = 64
    out = bytearray()
    for y in range(h):
        for x in range(w):
            grain = (_noise(x * 1.7, y * 0.16, 701) - 0.5) * 10.0
            r, g, b = 192, 150, 108
            r += grain
            g += grain * 0.85
            b += grain * 0.7
            if x % 16 < 1 or y in (6, 58):
                r, g, b = 164, 126, 92
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _metal_texture():
    w = h = 32
    out = bytearray()
    for y in range(h):
        for x in range(w):
            grain = (_noise(x * 0.35, y * 0.35, 801) - 0.5) * 8.0
            r, g, b = 156, 136, 100
            out.extend((_clamp8(r + grain), _clamp8(g + grain * 0.9), _clamp8(b + grain * 0.7)))
    return _png_bytes(w, h, out)


def _ladrillo_texture():
    """Filo rojo ladrillo apagado para cornisas y bordes del crucero (32x32)."""
    w = h = 32
    out = bytearray()
    for y in range(h):
        for x in range(w):
            var = _hash01(x // 16, y // 8, 901) - 0.5
            r, g, b = 190, 122, 96
            r += var * 12
            g += var * 10
            b += var * 8
            if x % 16 == 0 or y % 8 == 0:
                r, g, b = 154, 94, 74
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(w, h, out)


def _encalado_texture():
    """Muro encalado blanco cálido con manchas mínimas (32x32)."""
    w = h = 32
    out = bytearray()
    for y in range(h):
        for x in range(w):
            n = (_noise(x * 0.18, y * 0.18, 911) - 0.5) * 4.0
            r, g, b = 240, 236, 226
            out.extend((_clamp8(r + n), _clamp8(g + n), _clamp8(b + n * 0.9)))
    return _png_bytes(w, h, out)


def _azulejo_torre_texture():
    """Azulejo en zigzag grueso: 4 bandas de 16 px por vuelta, #C9A94E, #4F6F8F y blanco."""
    w = h = 64
    amarillo = (201, 169, 78)    # #C9A94E
    azul = (112, 144, 180)      # tinte claro de #4F6F8F (en sombra >=60 lum)
    blanco = (246, 244, 238)     # blanco azulejo brillante
    out = bytearray()
    for y in range(h):
        # diente de sierra triangular vertical: 4 dientes por textura
        dy = abs(((y % 16) / 16.0) - 0.5) * 2.0  # 0..1
        for x in range(w):
            band = int(x * 4 / 64)  # 4 franjas exactas de 16 px
            fx = x * 4.0 / 64.0 - band  # 0..1 dentro de la franja
            # chevron dentro de cada banda: amarillo, blanco, azul, blanco
            ph = (fx + 0.55 * dy) % 1.0
            if ph < 0.42:
                r, g, b = amarillo
            elif ph < 0.54:
                r, g, b = blanco
            elif ph < 0.90:
                r, g, b = azul
            else:
                r, g, b = blanco
            out.extend((r, g, b))
    return _png_bytes(w, h, out)


def _campanario_texture():
    """Fondo de campanario gris cafe (#7D7668 en visor, luminancia sobre 60) (32x32)."""
    w = h = 32
    out = bytearray()
    for y in range(h):
        for x in range(w):
            n = (_noise(x * 0.25, y * 0.25, 931) - 0.5) * 4.0
            r, g, b = 154, 146, 130
            out.extend((_clamp8(r + n), _clamp8(g + n), _clamp8(b + n * 0.9)))
    return _png_bytes(w, h, out)


def _nicho_fondo_texture():
    """Fondo calido de nicho sombreado para medir #A08A6C en visor (32x32 liso)."""
    w = h = 32
    out = bytearray()
    for y in range(h):
        for x in range(w):
            n = (_noise(x * 0.2, y * 0.2, 971) - 0.5) * 3.0
            r, g, b = 241, 217, 179
            out.extend((_clamp8(r + n), _clamp8(g + n), _clamp8(b + n)))
    return _png_bytes(w, h, out)


def texture_set():
    # Tonos indicados para sillar: #B1AA93, #C4BFA8, #A9AD94 (horneado a 0.45 x 0.80 m)
    t_verde = ((177, 170, 147), (196, 191, 168), (169, 173, 148))
    # Tres tonos calidos de crema cantera calibrados para renderizar #DCC9AB/#CDB592/#C3B49A en visor
    t_crema = ((255, 238, 192), (255, 230, 184), (248, 224, 186))
    return {
        0: ("cantera_verde", _stone_texture(128, 4, 4, t_verde, 101, 11.0, ochre_every=1), 128),
        1: ("cantera_crema", _stone_texture(128, 4, 4, t_crema, 201, 6.0), 128),
        2: ("madera", _madera_texture(), 64),
        3: ("ventana", _ventana_texture(), 64),
        4: ("azulejo", _azulejo_texture(), 64),
        5: ("boveda", _boveda_texture(), 64),
        6: ("metal", _metal_texture(), 32),
        7: ("ladrillo", _ladrillo_texture(), 32),
        8: ("encalado", _encalado_texture(), 32),
        9: ("azulejo_torre", _azulejo_torre_texture(), 64),
        10: ("campanario", _campanario_texture(), 32),
        11: ("nicho_fondo", _nicho_fondo_texture(), 32),
    }


TILE_M = {0: 3.2, 1: 3.2, 2: 1.6, 3: 1.6, 4: 2.0, 5: 2.6, 6: 1.2, 7: 1.0, 8: 2.5, 9: 1.0, 10: 1.0, 11: 1.8}
TILE_V = {0: 1.8, 1: 1.8}  # 4 hiladas por repeticion -> 0.45 m de alto por bloque


def _uv_for(panel, p, n, dressed):
    if panel in (0, 1):
        if dressed:
            # centro exacto del bloque (col 1, fila 1): texel liso sin juntas
            return (48.0 / 128.0, 48.0 / 128.0)
        if abs(n[1]) > 0.72:
            return (p[0] / TILE_M[panel], p[2] / TILE_V[panel])
        if abs(n[0]) > abs(n[2]):
            return (p[2] / TILE_M[panel], p[1] / TILE_V[panel])
        return (p[0] / TILE_M[panel], p[1] / TILE_V[panel])
    tile = TILE_M[panel]
    if panel == 4:
        if abs(n[1]) > 0.72:
            return (p[0] / tile, p[2] / tile)
        t = (-n[2], 0.0, n[0])
        tl = math.hypot(t[0], t[2])
        if tl < 1e-6:
            t = (1.0, 0.0, 0.0)
        else:
            t = (t[0] / tl, 0.0, t[2] / tl)
        return ((p[0] * t[0] + p[2] * t[2]) / tile, p[1] / tile)
    if abs(n[1]) > 0.72:
        return (p[0] / tile, p[2] / tile)
    if abs(n[0]) > abs(n[2]):
        return (p[2] / tile, p[1] / tile)
    return (p[0] / tile, p[1] / tile)


def _vertex_color(panel, p, n, ao=1.0):
    if panel in (3, 6, 10):
        return (255, 255, 255, 255)
    shade = ao
    if n[1] < -0.35:
        shade -= 0.10
    if p[1] < 1.2:
        shade -= 0.16 * (1.0 - max(0.0, p[1]) / 1.2)
    if panel == 4 and p[1] < 19.5:
        shade -= 0.03
    if panel == 2:
        shade -= 0.02
    val = _clamp8(255.0 * max(0.62, shade))
    return (val, val, val, 255)


# ---------------------------------------------------------------------------
# Building geometry

FACADE_X = 26.55  # central (recessed) portada plane; outer piers advance to x=28.45


def portada_segments(zc):
    """Seven north-to-south segments of the concave biombo: (p0, d, n, length)."""
    verts_xz = [
        (28.45, zc - 8.80),
        (28.45, zc - 6.35),
        (27.00, zc - 4.05),
        (FACADE_X, zc - 1.90),
        (FACADE_X, zc + 1.90),
        (27.00, zc + 4.05),
        (28.45, zc + 6.35),
        (28.45, zc + 8.80),
    ]
    segs = []
    for i in range(len(verts_xz) - 1):
        x0, z0 = verts_xz[i]
        x1, z1 = verts_xz[i + 1]
        length = math.hypot(x1 - x0, z1 - z0)
        d = ((x1 - x0) / length, 0.0, (z1 - z0) / length)
        # outward normal for north-to-south tangent: (dz, 0, -dx), always +x
        n = (d[2], 0.0, -d[0])
        segs.append(((x0, 0.0, z0), d, n, length))
    return segs, verts_xz


def build_soledad(lod):
    mesh = Mesh()
    zc = -2.30
    # Footprint dimensions measured from OSM ring in model frame:
    nave_x0, nave_x1 = 0.08, 26.2
    nave_z0, nave_z1 = -10.95, 6.35
    west_x0, west_x1 = -20.45, 0.08
    west_z0, west_z1 = -14.95, 18.45
    wall_h = 10.6
    west_wall_h = 11.4
    vault_crown = 15.9
    west_crown = 16.0

    def boxv(x0, y0, z0, x1, y1, z1, panel):
        if lod >= 1:
            add_box_up(mesh, x0, y0, z0, x1, y1, z1, panel)
        else:
            add_box(mesh, x0, y0, z0, x1, y1, z1, panel)

    # ---- Cuerpo de la iglesia: sillar verde beige claro (panel 0) ----
    boxv(nave_x0, 0.0, nave_z0, nave_x1, wall_h, nave_z1, 0)
    boxv(west_x0, 0.0, west_z0, west_x1, west_wall_h, west_z1, 0)

    mesh.surface = True
    add_box(mesh, nave_x0 - 0.10, wall_h - 0.16, nave_z0 - 0.16,
            nave_x1 + 0.02, wall_h + 0.18, nave_z1 + 0.16, 0)
    add_box(mesh, west_x0 - 0.14, west_wall_h - 0.16, west_z0 - 0.16,
            west_x1 + 0.02, west_wall_h + 0.18, west_z1 + 0.16, 0)

    # ---- Contrafuertes (mismos en ambos LOD; no tocan vanos ni portada lateral) ----
    buttresses = []
    for x in (2.8, 11.8, 21.0):
        buttresses.append((x - 0.55, 0.0, nave_z0 - 0.50, x + 0.55,
                           9.9, nave_z0 + 0.04))
    for x in (2.4, 8.1, 13.8, 21.0):
        buttresses.append((x - 0.55, 0.0, nave_z1 - 0.04, x + 0.55,
                           9.9, nave_z1 + 0.50))
    for x in (-14.0, -4.0):
        buttresses.append((x - 0.6, 0.0, west_z0 - 0.50, x + 0.6,
                           10.4, west_z0 + 0.04))
        buttresses.append((x - 0.6, 0.0, west_z1 - 0.04, x + 0.6,
                           10.4, west_z1 + 0.50))
    buttresses.append((west_x0 - 0.50, 0.0, -0.6, west_x0 + 0.04, 10.4, 0.6))
    mesh.surface = False
    for (x0, y0, z0, x1, y1, z1) in buttresses:
        add_box_up(mesh, x0, y0, z0, x1, y1, z1, 0)

    # ---- Bovedas encaladas crema (panel 5, sin naranja) y nervios crema ----
    if lod == 0:
        nave_arc, nave_len = 3, 4
        west_arc, west_len = 3, 4
        nave_ribs = (8.0, 19.0)
        west_ribs = (-9.0, 8.0)
    else:
        nave_arc, nave_len = 4, 4
        west_arc, west_len = 4, 4
        nave_ribs = ()
        west_ribs = ()

    def add_vault_ribs(axis, fixed, half, start, end, yspring, ycrown, stations, panel):
        rise = ycrown - yspring
        seg = 4 if lod == 1 else 2

        def section(u):
            a = math.pi * u
            return half * math.cos(a), yspring + rise * math.sin(a)

        def pt(st, s, y):
            if axis == "x":
                return (st, y, fixed + s)
            return (fixed + s, y, st)

        for station in stations:
            for j in range(seg):
                s0, yy0 = section(j / seg)
                s1, yy1 = section((j + 1) / seg)

                def outp(s, y):
                    return pt(station, s * 1.012 + 0.03,
                              y + 0.20 * max(0.40, math.sin(math.pi * (j + 0.5) / seg)))
                rw0, rw1 = station - 0.28, station + 0.28
                b0 = outp(s0, yy0)
                b1 = outp(s0, yy0)
                b2 = outp(s1, yy1)
                b3 = outp(s1, yy1)
                if axis == "x":
                    b0 = (rw0, b0[1], b0[2]); b1 = (rw1, b1[1], b1[2])
                    b2 = (rw1, b2[1], b2[2]); b3 = (rw0, b3[1], b3[2])
                    am = math.pi * (j + 0.5) / seg
                    out_hint = (0.0, 0.3 + math.sin(am), math.cos(am))
                else:
                    b0 = (b0[0], b0[1], rw0); b1 = (b1[0], b1[1], rw1)
                    b2 = (b2[0], b2[1], rw1); b3 = (b3[0], b3[1], rw0)
                    am = math.pi * (j + 0.5) / seg
                    out_hint = (math.cos(am), 0.3 + math.sin(am), 0.0)
                mesh.quad(b0, b1, b2, b3, panel, out_hint)

    add_vault(mesh, "x", zc, (nave_z1 - nave_z0) * 0.5, nave_x0, nave_x1,
              wall_h, vault_crown, 5, nave_arc, nave_len, ribs=(),
              rib_panel=5, uv_tile=2.6)
    add_vault(mesh, "z", (west_x0 + west_x1) * 0.5, (west_x1 - west_x0) * 0.5,
              west_z0, west_z1, west_wall_h, west_crown, 5, west_arc, west_len,
              ribs=(), rib_panel=5, uv_tile=2.6)
    add_vault_ribs("x", zc, (nave_z1 - nave_z0) * 0.5, nave_x0, nave_x1,
                   wall_h, vault_crown, nave_ribs, 5)
    add_vault_ribs("z", (west_x0 + west_x1) * 0.5, (west_x1 - west_x0) * 0.5,
                   west_z0, west_z1, west_wall_h, west_crown, west_ribs, 5)
    mesh.surface = True
    add_box(mesh, nave_x0 + 0.3, vault_crown - 0.02, zc - 0.24,
            nave_x1 - 0.3, vault_crown + 0.20, zc + 0.24, 5)
    add_box(mesh, (west_x0 + west_x1) * 0.5 - 0.24, west_crown - 0.02, west_z0 + 0.3,
            (west_x0 + west_x1) * 0.5 + 0.24, west_crown + 0.20, west_z1 - 0.3, 5)

    # ---- Crucero: muros encalados blancos (8) con filo rojo ladrillo (7) ----
    mesh.surface = False
    for station, hint in ((west_z0, (0, 0, -1)), (west_z1, (0, 0, 1))):
        rise = west_crown - west_wall_h
        base = ((west_x0 + west_x1) * 0.5, west_wall_h, station)
        seg = 4 if lod == 0 else 6
        pts = []
        for j in range(seg + 1):
            a = math.pi * j / seg
            s = (west_x1 - west_x0) * 0.5 * math.cos(a)
            yy = west_wall_h + rise * math.sin(a)
            pts.append(((west_x0 + west_x1) * 0.5 + s, yy, station))
        for j in range(seg):
            mesh.add_tri(base, pts[j], pts[j + 1], 8, hint)
            x0_, y0_ = pts[j][0], pts[j][1]
            x1_, y1_ = pts[j + 1][0], pts[j + 1][1]
            off_z = 0.05 if hint[2] > 0 else -0.05
            q0 = (x0_, y0_ + 0.04, station + off_z)
            q1 = (x1_, y1_ + 0.04, station + off_z)
            q2 = (x1_ * 0.985 + base[0] * 0.015, y1_ + 0.30, station + off_z)
            q3 = (x0_ * 0.985 + base[0] * 0.015, y0_ + 0.30, station + off_z)
            mesh.quad(q0, q1, q2, q3, 7, hint)
        add_box(mesh, west_x0 - 0.08, west_wall_h - 0.05, station - 0.10,
                west_x1 + 0.08, west_wall_h + 0.24, station + 0.10, 7)
    add_box(mesh, west_x0 - 0.10, west_wall_h, west_z0,
            west_x0 + 0.24, west_wall_h + 0.78, west_z1, 8)
    add_box(mesh, west_x0 - 0.16, west_wall_h + 0.78, west_z0 - 0.05,
            west_x0 + 0.30, west_wall_h + 0.94, west_z1 + 0.05, 7)
    # Pretiles encalados blancos con filo rojo ladrillo sobre los aleros del crucero
    for station, oz in ((west_z0, -1.0), (west_z1, 1.0)):
        g_ez = (0.0, 0.0, oz)
        zf = station + oz * 0.20
        add_screen_wall(mesh, (west_x0, 0.0, zf), (1.0, 0.0, 0.0), g_ez,
                        west_x1 - west_x0, west_wall_h - 0.15, west_wall_h + 1.45, 8, 0.42)
        zf_r = station + oz * 0.26
        add_screen_wall(mesh, (west_x0 - 0.08, 0.0, zf_r), (1.0, 0.0, 0.0), g_ez,
                        west_x1 - west_x0 + 0.16, west_wall_h + 1.45,
                        west_wall_h + 1.64, 7, 0.50)
    # Muro encalado blanco escalonado con filo rojo ladrillo sobre el alero sur (22.jpg)
    zw = nave_z1 + 0.16
    add_relief_box(mesh, (17.1, wall_h + 0.60, zw - 0.22), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                   3.75, 0.80, 0.22, 8)
    add_relief_box(mesh, (17.1, wall_h + 1.75, zw - 0.22), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                   2.15, 0.45, 0.22, 8)
    zr = nave_z1 + 0.26
    for xc_r, hx_r, yc_r in ((14.15, 0.82, wall_h + 1.47), (20.05, 0.82, wall_h + 1.47),
                             (17.1, 2.22, wall_h + 2.27)):
        add_relief_box(mesh, (xc_r, yc_r, zr - 0.22), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                       hx_r, 0.07, 0.24, 7)
    if lod >= 1:
        for bx in (-16.2, -10.2, -4.2):
            for station, oz in ((west_z0, -1.0), (west_z1, 1.0)):
                bzp = station + oz * 0.24
                add_box(mesh, bx - 0.55, west_wall_h + 1.64, bzp - 0.20,
                        bx + 0.55, west_wall_h + 2.55, bzp + 0.20, 8)
                add_box(mesh, bx - 0.64, west_wall_h + 2.55, bzp - 0.24,
                        bx + 0.64, west_wall_h + 2.74, bzp + 0.24, 7)
        for zp in (-12.5, -5.5, 2.0, 9.0, 16.0):
            add_box(mesh, west_x0 - 0.06, west_wall_h + 0.94, zp - 0.20,
                    west_x0 + 0.20, west_wall_h + 1.75, zp + 0.20, 8)
            add_cylinder(mesh, west_x0 + 0.07, zp, west_wall_h + 1.75,
                         west_wall_h + 2.15, 0.22, 4, 7, caps=False, r_top=0.03)

    for station, hint in ((nave_x0, (-1, 0, 0)), (nave_x1, (1, 0, 0))):
        rise = vault_crown - wall_h
        base = (station, wall_h, zc)
        seg = 4 if lod == 0 else 6
        pts = []
        for j in range(seg + 1):
            a = math.pi * j / seg
            s = (nave_z1 - nave_z0) * 0.5 * math.cos(a)
            yy = wall_h + rise * math.sin(a)
            pts.append((station, yy, zc + s))
        for j in range(seg):
            mesh.add_tri(base, pts[j], pts[j + 1], 0, hint)

    # ---- Ventanas de arco pocas y grandes en el cuerpo (panel 3 vidrio) ----
    win_ring = 3 if lod == 0 else 4
    for x in (7.0, 16.5):
        add_arch_panel(mesh, (x, 0.0, nave_z0), (1, 0, 0), (0, 1, 0), (0, 0, -1),
                       1.70, 5.6, 8.2, 0.85, 0.20, 0.18, 3, 1,
                       sill=True, ring_seg=win_ring, reveals=(lod >= 1))
    for x in (5.4, 10.8):
        add_arch_panel(mesh, (x, 0.0, nave_z1), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                       1.70, 5.6, 8.2, 0.85, 0.20, 0.18, 3, 1,
                       sill=True, ring_seg=win_ring, reveals=(lod >= 1))
    for z in (-8.0, 10.0):
        add_arch_panel(mesh, (west_x0, 0.0, z), (0, 0, 1), (0, 1, 0), (-1, 0, 0),
                       1.70, 5.9, 8.4, 0.85, 0.20, 0.18, 3, 1,
                       sill=True, ring_seg=win_ring, reveals=(lod >= 1))

    # ---- Portada lateral al sur (22.jpg, 40.jpg) con porton de arco ----
    sx_lat = 17.2
    lat_ex, lat_ey, lat_ez = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    lat_p0 = (sx_lat - 2.30, 0.0, nave_z1 + 0.36)
    add_screen_wall(mesh, lat_p0, lat_ex, lat_ez, 4.60, 0.0, 8.85, 1, 0.72)
    mesh.surface = True
    add_cornice_profile(mesh, lat_p0, lat_ex, lat_ez, 4.60, 0.0, 0.38, 0.22, 1, lod)
    add_cornice_profile(mesh, lat_p0, lat_ex, lat_ez, 4.60, 4.35, 0.50, 0.34, 1, lod)
    add_cornice_profile(mesh, lat_p0, lat_ex, lat_ez, 4.60, 8.35, 0.50, 0.36, 1, lod)
    mesh.surface = False
    add_arch_portal(mesh, (sx_lat, 0.0, nave_z1 + 0.36), lat_ex, lat_ey, lat_ez,
                    1.80, 0.18, 2.70, 0.90, 0.22, 0.24, 2, 1,
                    lod=lod, ring_seg=9 if lod >= 1 else 3)
    if lod >= 1:
        add_arch_niche(mesh, (sx_lat, 0.0, nave_z1 + 0.36), lat_ex, lat_ey, lat_ez,
                       1.05, 5.35, 6.95, 0.525, 0.18, 11, 1, lod, figure=True)
        for dx in (-1.45, 1.45):
            add_column_order(mesh, sx_lat + dx, nave_z1 + 0.36, lat_ez, 0.38, 4.35,
                             0.18, 1, lod)
            add_column_order(mesh, sx_lat + dx, nave_z1 + 0.36, lat_ez, 4.85, 8.35,
                             0.17, 1, lod)
        mesh.surface = True
        for sgn in (-1.0, 1.0):
            c_v = (sx_lat + sgn * 1.88, 6.25, nave_z1 + 0.36)
            add_volute(mesh, c_v, lat_ex, lat_ey, lat_ez, 0.24, 0.44,
                       -30.0 if sgn > 0 else 210.0, 190.0 if sgn > 0 else 30.0,
                       0.14, 1, seg=8)
        mesh.surface = False
    else:
        add_opening_simple(mesh, (sx_lat, 0.0, nave_z1 + 0.39), lat_ex, lat_ey, lat_ez,
                           1.0, 5.5, 7.6, 0, sill=False)
    add_broken_pediment(mesh, (sx_lat, 0.0, nave_z1 + 0.36), lat_ex, lat_ey, lat_ez,
                        2.05, 8.85, 1.25, 0.32, 1)

    # ---- Torres: dos, anchas y robustas, a los lados y algo atras de la portada ----
    tower_front = 26.85
    tower_depth = 4.40
    t_x0 = tower_front - tower_depth
    tower_zc = (zc - 7.10, zc + 7.10)
    t_hz = 2.40
    for tzc in tower_zc:
        z0, z1 = tzc - t_hz, tzc + t_hz
        mesh.surface = False
        add_box(mesh, t_x0, 0.0, z0, tower_front, 12.85, z1, 0)
        mesh.surface = True
        add_box(mesh, t_x0 - 0.10, 12.85, z0 - 0.10, tower_front + 0.12, 13.45,
                z1 + 0.10, 0)
        mesh.surface = False
        # Campanario: nucleo macizo y un arco con fondo cafe en cada uno de los 4 lados
        inset = 0.14
        bx0, bx1 = t_x0 + inset, tower_front - inset
        bz0, bz1 = z0 + inset, z1 - inset
        b_cx, b_cz = (bx0 + bx1) * 0.5, (bz0 + bz1) * 0.5
        b_hx, b_hz = (bx1 - bx0) * 0.5, (bz1 - bz0) * 0.5
        boxv(bx0, 13.45, bz0, bx1, 17.65, bz1, 0)
        b_sides = (
            ((bx1, 0.0, bz0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
            ((bx1, 0.0, bz1), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            ((bx0, 0.0, bz1), (0.0, 0.0, -1.0), (-1.0, 0.0, 0.0)),
            ((bx0, 0.0, bz0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
        )
        mesh.surface = True
        for f_p0, ds, ns in b_sides:
            slen = 2.0 * b_hz if abs(ns[0]) > 0.5 else 2.0 * b_hx
            origin = add(f_p0, mul(ds, slen * 0.5))
            origin = (origin[0], 0.0, origin[2])
            add_arch_panel(mesh, origin, ds, (0.0, 1.0, 0.0), ns,
                           2.05, 14.02, 16.15, 1.025 if lod >= 1 else 1.05, 0.14, 0.16, 10, 0,
                           sill=False, ring_seg=8 if lod >= 1 else 3,
                           reveals=False)
        # Columnas cilindricas en las cuatro esquinas del campanario
        if lod >= 1:
            for sx in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    add_cylinder(mesh, b_cx + sx * (b_hx - 0.08), b_cz + sz * (b_hz - 0.08),
                                 13.45, 17.65, 0.26, 6, 0, caps=False)
        # Cornisa superior gruesa del campanario
        add_box(mesh, bx0 - 0.24, 17.65, bz0 - 0.24, bx1 + 0.24, 18.25,
                bz1 + 0.24, 0)
        mesh.surface = False
        # Cupula baja de azulejo amarillo y azul (panel 9, frustos suaves)
        if lod == 0:
            cup_rings = ((18.25, 2.08, 19.00, 1.86), (19.00, 1.86, 19.85, 0.56))
        else:
            cup_rings = ((18.25, 2.08, 18.65, 2.02), (18.65, 2.02, 19.12, 1.76),
                         (19.12, 1.76, 19.58, 1.24), (19.58, 1.24, 19.85, 0.56))
        for ya, ra, yb, rb in cup_rings:
            i_cup0 = len(mesh.pos)
            add_cylinder(mesh, b_cx, b_cz, ya, yb, ra, 10, 9, caps=False, r_top=rb, slope_normal=True)
            # UV cilindricas continuas u=0..1 alrededor de la cupula: 4 franjas zigzag por vuelta
            for sseg in range(10):
                am = 2.0 * math.pi * (sseg + 0.5) / 10.0
                for vi in range(i_cup0 + 6 * sseg, i_cup0 + 6 * (sseg + 1)):
                    px, py, pz = mesh.pos[vi]
                    ang = math.atan2(pz - b_cz, px - b_cx)
                    da = (ang - am + math.pi) % (2.0 * math.pi) - math.pi
                    uu = (am + da) / (2.0 * math.pi)
                    mesh.uvs[vi] = (uu, (py - 18.25) / 3.6)
        mesh.surface = True
        add_cylinder(mesh, b_cx, b_cz, 19.82, 20.62, 0.58, 8, 1, caps=False, r_top=0.56)
        add_cylinder(mesh, b_cx, b_cz, 20.62, 20.95, 0.64, 8, 1, caps=False, r_top=0.14)
        if lod >= 1:
            for sx in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    add_cylinder(mesh, b_cx + sx * (b_hx + 0.06), b_cz + sz * (b_hz + 0.06),
                                 18.25, 18.88, 0.22, 4, 0, caps=False, r_top=0.03)
        add_box(mesh, b_cx - 0.045, 20.92, b_cz - 0.045, b_cx + 0.045, 22.05,
                b_cz + 0.045, 6)
        add_box(mesh, b_cx - 0.28, 21.66, b_cz - 0.045, b_cx + 0.28, 21.75,
                b_cz + 0.045, 6)
        mesh.surface = False

    # ---- Portada concava en biombo (cantera crema rosada, base #DCCDB8) ----
    segs, verts_xz = portada_segments(zc)
    for i, (p0, d, n, length) in enumerate(segs):
        central = (i == 3)
        d_back = 0.65 if central else 2.50
        y_top = 17.20 if central else 13.15
        add_screen_wall(mesh, p0, d, n, length, 0.0, y_top, 1, d_back)
    mesh.surface = True
    for p0, d, n, length in segs:
        add_cornice_profile(mesh, p0, d, n, length, 0.0, 0.40, 0.24, 1, lod)
        out12 = 0.54 if lod >= 1 else 0.42
        out13 = 0.62 if lod >= 1 else 0.48
        add_cornice_profile(mesh, p0, d, n, length, 5.50, 0.55, out12, 1, lod)
        add_cornice_profile(mesh, p0, d, n, length, 9.05, 0.50, out12, 1, lod)
        add_cornice_profile(mesh, p0, d, n, length, 13.15, 0.60, out13, 1, lod)

    # ---- Columnas muy marcadas entre nichos, por cuerpo ----
    col_bodies = ((1.50, 5.50, 0.21), (6.05, 9.05, 0.20), (9.55, 13.15, 0.20))
    col_points = []
    for k in range(1, 7):
        px, pz = verts_xz[k]
        n_prev = segs[k - 1][2]
        n_next = segs[k][2]
        nx, nz = n_prev[0] + n_next[0], n_prev[2] + n_next[2]
        nl = math.hypot(nx, nz)
        col_points.append((px, pz, (nx / nl, 0.0, nz / nl)))
    p0s, _, n0s, _ = segs[0]
    col_points.append((p0s[0], p0s[2] + 0.26, n0s))
    p06, _, n06, l6 = segs[6]
    col_points.append((p06[0], p06[2] + l6 - 0.26, n06))

    niche_bands = (
        (2.15, 4.15, 0.50),
        (6.55, 8.05, 0.46),
        (10.05, 11.55, 0.44),
    )
    for y0, y1, r in col_bodies:
        for (px, pz, en) in col_points:
            add_column_order(mesh, px, pz, en, y0, y1, r, 1, lod)

    # ---- Nichos con santo entre columnas (6 calles laterales x 3 cuerpos) ----
    for bi, (ny0, nys, nr) in enumerate(niche_bands):
        for si in (0, 1, 2, 4, 5, 6):
            p0, d, n, length = segs[si]
            origin = add(p0, mul(d, length * 0.5))
            origin = (origin[0], 0.0, origin[2])
            add_arch_niche(mesh, origin, d, (0.0, 1.0, 0.0), n,
                           0.86, ny0, nys, 0.43 if lod >= 1 else nr, 0.22, 11, 1, lod, figure=True)
    mesh.surface = False

    # ---- Remate inclinado de las alas con volutas (solo lod1, pocos triangulos) ----
    if lod >= 1:
        mesh.surface = True
        # Alturas en extremos de segmentos: continua en diagonal desde s=1.9 (14.10) hasta s=6.35 (17.10)
        wing_tops = {2: (13.90, 15.15), 1: (16.40, 15.15), 4: (13.90, 15.15), 5: (15.15, 16.40)}
        ey = (0.0, 1.0, 0.0)
        for si, (yt0, yt1) in wing_tops.items():
            p0, d, n, length = segs[si]
            base_p = add(p0, mul(n, 0.10))
            a = add(base_p, mul(ey, 13.60))
            b = add(add(base_p, mul(d, length)), mul(ey, 13.60))
            ta = add(base_p, mul(ey, yt0))
            tb = add(add(base_p, mul(d, length)), mul(ey, yt1))
            mesh.quad(a, b, tb, ta, 1, n)
            mesh.quad(ta, tb, add(tb, mul(n, -0.30)), add(ta, mul(n, -0.30)), 1, ey)
        # Volutas coronando el perfil diagonal (el tercio alto rompe el cielo y se lee la espiral)
        for si, frac_u in ((2, 0.50), (1, 0.45), (4, 0.50), (5, 0.45)):
            yt0, yt1 = wing_tops[si]
            yt_local = yt0 + (yt1 - yt0) * frac_u
            r_out = 0.78 if si in (1, 5) else 0.68
            p0, d, n, length = segs[si]
            c_u = add(add(p0, mul(d, length * frac_u)), mul(n, 0.10))
            c_v = (c_u[0], yt_local + 0.10, c_u[2])
            add_volute(mesh, c_v, d, ey, n, r_out * 0.54, r_out, -95.0, 155.0,
                       0.22, 1, seg=8)
        mesh.surface = False

    # ---- Al centro: porton de arco, relieve ochavado, ventana rebajada con reja ----
    c_ex, c_ey, c_ez = (0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)
    c_origin = (FACADE_X, 0.0, zc)
    add_arch_portal(mesh, c_origin, c_ex, c_ey, c_ez,
                    2.30, 0.25, 3.55, 1.15, 0.30, 0.28, 2, 1,
                    lod=lod, ring_seg=10 if lod >= 1 else 4)
    if lod >= 1:
        for dy0, dy1 in ((0.55, 1.65), (1.90, 3.10)):
            for dx in (-0.50, 0.50):
                cpan = add((FACADE_X, (dy0 + dy1) * 0.5, zc + dx), mul(c_ez, 0.05))
                add_relief_box(mesh, cpan, c_ex, c_ey, c_ez, 0.36, (dy1 - dy0) * 0.5, 0.04, 2)

    add_ochavado_relief(mesh, c_origin, c_ex, c_ey, c_ez, 1.32, 6.42, 8.62, lod)

    add_arch_panel(mesh, c_origin, c_ex, c_ey, c_ez,
                   1.30, 9.80, 11.35, 0.36, 0.22, 0.18, 3, 1,
                   sill=True, ring_seg=6 if lod >= 1 else 3, reveals=(lod >= 1))
    mesh.surface = True
    add_cornice_profile(mesh, (FACADE_X, 0.0, zc - 1.12), c_ex, c_ez, 2.24,
                        11.88, 0.24, 0.18, 1, lod)
    add_relief_box(mesh, (FACADE_X + 0.04, 12.42, zc), c_ex, c_ey, c_ez, 0.26, 0.17, 0.05, 1)
    mesh.surface = False
    if lod >= 1:
        for dz in (-0.30, 0.0, 0.30):
            add_relief_box(mesh, (FACADE_X + 0.06, 10.70, zc + dz), c_ex, c_ey, c_ez,
                           0.022, 0.86, 0.025, 6)

    # ---- Remate: nicho de la Virgen entre roleos y fronton partido ----
    add_arch_niche(mesh, c_origin, c_ex, c_ey, c_ez,
                   1.30, 14.30, 16.05, 0.65 if lod >= 1 else 0.62, 0.24, 11, 1, lod, figure=True)
    mesh.surface = True
    for dz in (-0.98, 0.98):
        add_relief_box(mesh, (FACADE_X + 0.06, 15.40, zc + dz), c_ex, c_ey, c_ez,
                       0.13, 1.42, 0.08, 1)
    # Hombros inclinados del remate y roleos grandes con ojo central (19.jpg)
    mesh.surface = True
    for sgn in (-1.0, 1.0):
        sh_pts = [(sgn * 1.02, 13.75), (sgn * 2.42, 13.75),
                  (sgn * 2.42, 15.45), (sgn * 1.02, 17.18)]
        add_poly_prism(mesh, c_origin, c_ex, c_ey, c_ez, sh_pts, 0.18, 1)
        c_v = (FACADE_X + 0.18, 15.30, zc + sgn * 1.58)
        if sgn > 0:
            add_volute(mesh, c_v, c_ex, c_ey, c_ez, 0.55, 0.86, -125.0, 105.0,
                       0.20, 1, seg=11 if lod >= 1 else 7)
        else:
            add_volute(mesh, c_v, c_ex, c_ey, c_ez, 0.55, 0.86, 305.0, 75.0,
                       0.20, 1, seg=11 if lod >= 1 else 7)
    mesh.surface = False
    add_cornice_profile(mesh, (FACADE_X, 0.0, zc - 2.42), c_ex, c_ez, 4.84,
                        17.20, 0.52, 0.34, 1, lod)
    add_broken_pediment(mesh, (FACADE_X + 0.04, 0.0, zc), c_ex, c_ey, c_ez,
                        2.15, 17.72, 1.48, 0.36, 1)
    if lod >= 1:
        for dz in (-2.02, 2.02):
            add_relief_box(mesh, (FACADE_X + 0.08, 17.92, zc + dz), c_ex, c_ey, c_ez,
                           0.16, 0.20, 0.12, 1)
            add_cylinder(mesh, FACADE_X + 0.08, zc + dz, 18.12, 18.52, 0.15, 4, 1,
                         caps=False, r_top=0.03)
    mesh.surface = False

    # ---- Cupula sobre el crucero (posicion y altura citadas INEGI; azulejo gastado) ----
    cx, cz = -11.92, -4.15
    drum_y0 = 15.55
    drum_y1 = 18.85
    sides = 8
    phase = math.pi / 8.0
    r_drum = 4.05
    mesh.surface = True
    add_frustum(mesh, cx, cz, drum_y0 - 0.25, drum_y0 + 0.25, 4.30, 4.15,
                sides, 1, phase=phase, caps=False)
    add_frustum(mesh, cx, cz, drum_y1 - 0.30, drum_y1 + 0.18, 4.20, 4.30,
                sides, 1, phase=phase, caps=False)
    mesh.surface = False
    add_frustum(mesh, cx, cz, drum_y0 + 0.25, drum_y1 - 0.30, r_drum, r_drum,
                sides, 0, phase=phase, caps=False)
    for i in range(sides):
        a = phase + 2.0 * math.pi * (i + 0.5) / sides
        nx, nz = math.cos(a), math.sin(a)
        tx, tz = -nz, nx
        apo = r_drum * math.cos(math.pi / sides)
        px = cx + nx * apo
        pz = cz + nz * apo
        if lod == 0:
            add_opening_simple(mesh, (px, 0.0, pz), (tx, 0.0, tz), (0, 1, 0),
                               (nx, 0.0, nz), 1.12, 16.30, 18.10, 3, sill=False)
        else:
            add_opening(mesh, (px, 0.0, pz), (tx, 0.0, tz), (0, 1, 0), (nx, 0.0, nz),
                        1.12, 16.30, 18.10, 0.18, 0.14, 3, 1,
                        sill=True, lod=lod, mullion=False)
    dome_rings = (
        (18.85, 4.05), (19.85, 4.10), (20.85, 3.85), (21.65, 3.15),
        (22.25, 2.10), (22.55, 1.15), (22.68, 0.95),
    )
    if lod == 0:
        dome_rings = (dome_rings[0], dome_rings[3], dome_rings[6])
    rings_n = len(dome_rings)
    for i in range(sides):
        a0 = phase + 2.0 * math.pi * i / sides
        a1 = phase + 2.0 * math.pi * (i + 1) / sides
        for j in range(rings_n - 1):
            y0_, r0 = dome_rings[j]
            y1_, r1 = dome_rings[j + 1]
            p00 = (cx + r0 * math.cos(a0), y0_, cz + r0 * math.sin(a0))
            p10 = (cx + r0 * math.cos(a1), y0_, cz + r0 * math.sin(a1))
            p11 = (cx + r1 * math.cos(a1), y1_, cz + r1 * math.sin(a1))
            p01 = (cx + r1 * math.cos(a0), y1_, cz + r1 * math.sin(a0))
            am = (a0 + a1) * 0.5
            hint = (math.cos(am), 0.35 + 0.2 * j / rings_n, math.sin(am))
            width0 = 2.0 * r0 * math.sin(math.pi / sides)
            width1 = 2.0 * r1 * math.sin(math.pi / sides)
            v0 = (y0_ - 18.85) / 2.0
            v1 = (y1_ - 18.85) / 2.0
            uvq = (
                (0.0, v0), (width0 / 2.0, v0),
                (width1 / 2.0, v1), (0.0, v1),
            )
            mesh.quad(p00, p10, p11, p01, 4, hint, uvq)
    if lod >= 1:
        for i in range(sides):
            a = phase + 2.0 * math.pi * i / sides
            ca, sa = math.cos(a), math.sin(a)
            for j in range(rings_n - 1):
                y0_, r0 = dome_rings[j]
                y1_, r1 = dome_rings[j + 1]

                def rp(r, y, off=0.0, tang=0.0):
                    rr = r + off
                    return (cx + rr * ca - tang * sa, y, cz + rr * sa + tang * ca)
                a0_ = rp(r0, y0_, 0.02, -0.07); b0_ = rp(r0, y0_, 0.15, -0.07)
                a1_ = rp(r0, y0_, 0.02, 0.07); b1_ = rp(r0, y0_, 0.15, 0.07)
                a2_ = rp(r1, y1_, 0.02, -0.07); b2_ = rp(r1, y1_, 0.15, -0.07)
                a3_ = rp(r1, y1_, 0.02, 0.07); b3_ = rp(r1, y1_, 0.15, 0.07)
                radial = (ca, 0.15, sa)
                mesh.quad(b0_, b1_, b3_, b2_, 1, radial)
                mesh.quad(a0_, b0_, b2_, a2_, 1, (-sa, 0, ca))
                mesh.quad(b1_, a1_, a3_, b3_, 1, (sa, 0, -ca))
    mesh.surface = True
    add_frustum(mesh, cx, cz, 22.58, 22.80, 1.30, 1.15, sides, 1,
                phase=phase, caps=False)
    mesh.surface = False
    add_frustum(mesh, cx, cz, 22.80, 24.05, 0.98, 0.88, sides, 1,
                phase=phase, caps=False)
    for i in range(sides):
        if lod == 0 and i % 2:
            continue
        a = phase + 2.0 * math.pi * (i + 0.5) / sides
        nx, nz = math.cos(a), math.sin(a)
        tx, tz = -nz, nx
        apo = 0.98 * math.cos(math.pi / sides)
        px = cx + nx * apo
        pz = cz + nz * apo
        add_opening_simple(mesh, (px, 0.0, pz), (tx, 0.0, tz), (0, 1, 0),
                           (nx, 0.0, nz), 0.32, 23.10, 23.75, 3, sill=False)
    mesh.surface = True
    add_frustum(mesh, cx, cz, 24.05, 24.22, 1.02, 0.55, sides, 1,
                phase=phase, caps=True)
    add_frustum(mesh, cx, cz, 24.22, 24.42, 0.55, 0.12, sides, 4,
                phase=phase, caps=True)
    add_box(mesh, cx - 0.035, 24.42, cz - 0.035, cx + 0.035, HEIGHT_M, cz + 0.035, 6)
    add_box(mesh, cx - 0.16, 24.44, cz - 0.035, cx + 0.16, 24.51, cz + 0.035, 6)
    mesh.surface = False

    return mesh


# ---------------------------------------------------------------------------
# Texture and GLB writing

def _uv_for_mesh(mesh):
    out = []
    for p, n, panel, dressed, uv in zip(mesh.pos, mesh.nrm, mesh.panel, mesh.dressed, mesh.uvs):
        if uv is not None:
            out.append((float(uv[0]), float(uv[1])))
        else:
            out.append(_uv_for(panel, p, n, dressed))
    return out


def write_glb(path, mesh, panels, textures):
    """Write glTF 2.0 with identity node, float32 positions, embedded PNG textures."""
    used = sorted({p for *_, p in mesh.tris})
    if used != sorted(textures):
        raise SystemExit(f"texture/panel mismatch: used={used} textures={sorted(textures)}")
    n_orig = len(mesh.pos)
    uv_list = _uv_for_mesh(mesh)
    col_list = [_vertex_color(mesh.panel[i], mesh.pos[i], mesh.nrm[i], mesh.ao[i]) for i in range(n_orig)]

    # Weld identical vertices (position, normal, panel, uv, color).
    index_map = {}
    verts = []
    remap = []
    for i in range(n_orig):
        key = (
            tuple(round(c, 5) for c in mesh.pos[i]),
            tuple(round(c, 4) for c in mesh.nrm[i]),
            int(mesh.panel[i]),
            tuple(round(c, 5) for c in uv_list[i]), col_list[i],
        )
        vid = index_map.get(key)
        if vid is None:
            vid = len(verts)
            index_map[key] = vid
            verts.append((
                mesh.pos[i], mesh.nrm[i], int(mesh.panel[i]),
                uv_list[i], col_list[i],
            ))
        remap.append(vid)
    n_verts = len(verts)
    if n_verts > 65535:
        raise SystemExit("too many vertices for uint16")

    pos_blob = bytearray()
    nrm_blob = bytearray()
    uv_blob = bytearray()
    col_blob = bytearray()
    pan_blob = bytearray()
    mins = [1e30, 1e30, 1e30]
    maxs = [-1e30, -1e30, -1e30]
    for p, n, panel, uv, col in verts:
        for k in range(3):
            mins[k] = min(mins[k], p[k])
            maxs[k] = max(maxs[k], p[k])
        pos_blob.extend(struct.pack("<3f", *p))
        nq = [max(-127, min(127, int(round(max(-1.0, min(1.0, c)) * 127.0)))) for c in n]
        nrm_blob.extend(struct.pack("<3b", *nq))
        uv_blob.extend(struct.pack("<2f", *uv))
        col_blob.extend(max(0, min(255, int(c))) for c in col)
        pan_blob.append(panel)

    idx_blob = bytearray()
    index_blobs = []
    for panel in used:
        inds = [remap[i] for tri in mesh.tris if tri[3] == panel for i in tri[:3]]
        b = struct.pack("<" + "H" * len(inds), *inds)
        index_blobs.append(b)

    raw = bytearray()
    buffer_views = []
    accessors = []

    def add_view(data, target=None):
        pad = (-len(raw)) % 4
        if pad:
            raw.extend(b"\x00" * pad)
        offset = len(raw)
        raw.extend(data)
        item = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target:
            item["target"] = target
        buffer_views.append(item)
        return len(buffer_views) - 1

    pos_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(pos_blob, 34962),
        "componentType": 5126, "count": n_verts, "type": "VEC3",
        "min": mins, "max": maxs,
    })
    nrm_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(nrm_blob, 34962),
        "componentType": 5120, "normalized": True, "count": n_verts, "type": "VEC3",
    })
    uv_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(uv_blob, 34962),
        "componentType": 5126, "count": n_verts, "type": "VEC2",
    })
    col_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(col_blob, 34962),
        "componentType": 5121, "normalized": True, "count": n_verts, "type": "VEC4",
    })
    pan_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(pan_blob, 34962),
        "componentType": 5121, "normalized": False, "count": n_verts, "type": "SCALAR",
    })

    primitives = []
    for n, panel in enumerate(used):
        blob = index_blobs[n]
        v_idx = add_view(blob, 34963)
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": v_idx, "componentType": 5123,
            "count": len(blob) // 2, "type": "SCALAR",
        })
        primitives.append({
            "attributes": {
                "POSITION": pos_acc, "NORMAL": nrm_acc, "TEXCOORD_0": uv_acc,
                "COLOR_0": col_acc, "_PANEL": pan_acc,
            },
            "indices": acc_idx, "material": panel, "mode": 4,
        })

    pbr = {
        0: (0.0, 0.88),
        1: (0.0, 0.84),
        2: (0.0, 0.82),
        3: (0.0, 0.55),
        4: (0.0, 0.58),
        5: (0.0, 0.86),
        6: (0.15, 0.55),
    }
    materials = []
    for panel in range(max(used) + 1):
        metal, rough = pbr.get(panel, (0.0, 0.84))
        materials.append({
            "name": panels.get(str(panel), "material"),
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": panel},
                "metallicFactor": metal,
                "roughnessFactor": rough,
            },
        })

    images = []
    for panel in used:
        name, png, _size = textures[panel]
        images.append({
            "name": name, "mimeType": "image/png",
            "bufferView": add_view(png),
        })
    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))

    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca/geometry/soledad.py",
            "copyright": "Oaxaca 3D. CC-BY-4.0. Original schematic geometry and procedural textures.",
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "soledad"}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "textures": [{"sampler": 0, "source": n} for n in range(len(images))],
        "samplers": [{
            "magFilter": 9729, "minFilter": 9987,
            "wrapS": 10497, "wrapT": 10497,
        }],
        "images": images,
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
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
    return len(out), n_verts, sum(len(b) // 6 for b in index_blobs)


def write_meta(path, heading):
    doc = {
        "version": 1,
        "id": "soledad",
        "name": "Basílica de Nuestra Señora de la Soledad",
        "city_id": CITY_ID,
        "center": [CENTER[0], CENTER[1]],
        "heading_deg": round(heading, 4),
        "height_m": None,
        "height_source": None,
        "height_note": "Sin altura publicada; 24.6 m como punto más alto y nave de 15 a 17 m, medidos por este proyecto con el modelo de superficie de INEGI 2019-2021; el GLB mide de y=0 a y=24.6 m.",
        "author": AUTHOR,
        "license": LICENSE,
        "units": "m",
        "up": "Y",
        "base_y": 0,
        "lod0": "lod0.glb",
        "lod1": "lod1.glb",
        "y_min": 0.0,
        "y_max": HEIGHT_M,
        "attributes": ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"],
        "panels": PANELS,
        "hide_ids": HIDE_IDS,
        "osm_way_id": OSM_WAY_ID,
        "source": "OpenStreetMap contributors (ODbL 1.0), way 155296070; Overture Maps Foundation building 174106 in public/data/city.pmtiles (ODbL); INEGI Modelos Digitales de Elevación 1.5 m (2019-2021); texturas procedurales propias.",
        "attribution": "(c) OpenStreetMap contributors (ODbL 1.0); Overture Maps Foundation (ODbL); INEGI (modelos de elevación); Oaxaca 3D CC-BY-4.0 en geometría y texturas.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    fp = footprint_local()
    heading = calculate_heading(fp)
    model_fp = to_model(fp, heading)
    # sanity: model frame footprint should be axis-aligned along long walls
    xs = [p[0] for p in model_fp]
    zs = [p[1] for p in model_fp]
    print(f"heading={heading:.4f} deg  footprint x={min(xs):.2f}..{max(xs):.2f}  z={min(zs):.2f}..{max(zs):.2f}")
    textures = texture_set()
    for lod in (0, 1):
        mesh = build_soledad(lod)
        path = OUT_DIR / f"lod{lod}.glb"
        size, nverts, ntris = write_glb(path, mesh, PANELS, textures)
        b = mesh.bounds()
        print(f"lod{lod}: {size} bytes (< {SIZE_LIMITS[lod]}), verts={nverts}, tris={ntris}, "
              f"bounds x={b[0]:.2f}..{b[1]:.2f} y={b[2]:.2f}..{b[3]:.2f} z={b[4]:.2f}..{b[5]:.2f}")
        if size >= SIZE_LIMITS[lod]:
            raise SystemExit(f"lod{lod} exceeds size limit")
    write_meta(META_PATH, heading)
    print(f"wrote {META_PATH}")


if __name__ == "__main__":
    main()
