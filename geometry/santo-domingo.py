#!/usr/bin/env python3
"""Genera lod0.glb, lod1.glb y meta.json del Templo y Exconvento de Santo Domingo (Oaxaca).

Solo biblioteca estandar. Geometria original esquematica a partir de la huella OSM
(way 121991411 en pipeline/source/osm_lugares.json y relation 2084422, mas los
edificios 176895 y 177051 de public/data/city.pmtiles), las alturas publicadas de
Oaxaca Mio (torres 35 m, portada 26 m) y medidas propias con los modelos digitales
de elevacion de superficie y terreno de INEGI 1.5 m (2019-2021). Texturas PNG
dibujadas por codigo. Sin fotos ni recursos de terceros.
"""
from __future__ import annotations

import json
import math
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "landmarks" / "santo-domingo"

# ---------------------------------------------------------------------------
# Huellas lon/lat del templo (way OSM 121991411) y del exconvento (relation OSM 2084422) (WGS84).
# ---------------------------------------------------------------------------
CHURCH_LL = [
    (-96.7230147, 17.0654079), (-96.7229810, 17.0656049),
    (-96.7227113, 17.0655627), (-96.7226973, 17.0656443),
    (-96.7226736, 17.0657824), (-96.7232575, 17.0658738),
    (-96.7233289, 17.0654571), (-96.7230147, 17.0654079),
]
EXCONVENTO_OUTER_LL = [
    (-96.7224137, 17.0655161), (-96.7227113, 17.0655627),
    (-96.7226973, 17.0656443), (-96.7225524, 17.0656216),
    (-96.7225287, 17.0657597), (-96.7226736, 17.0657824),
    (-96.7232575, 17.0658738), (-96.7232528, 17.0659015),
    (-96.7232413, 17.0659686), (-96.7231826, 17.0659595),
    (-96.7231453, 17.0661775), (-96.7236130, 17.0662507),
    (-96.7235965, 17.0663470), (-96.7234755, 17.0663281),
    (-96.7233901, 17.0668263), (-96.7235111, 17.0668453),
    (-96.7234975, 17.0669247), (-96.7232300, 17.0668828),
    (-96.7232437, 17.0668034), (-96.7231768, 17.0667929),
    (-96.7231714, 17.0668242), (-96.7228227, 17.0667696),
    (-96.7229134, 17.0662401), (-96.7224656, 17.0661700),
    (-96.7224537, 17.0662396), (-96.7222940, 17.0662146),
    (-96.7224137, 17.0655161),
]
EXCONVENTO_HOLES_LL = [
    [
        (-96.7230559, 17.0658839), (-96.7228085, 17.0658424),
        (-96.7227615, 17.0660865), (-96.7230089, 17.0661279),
        (-96.7230559, 17.0658839),
    ],
    [
        (-96.7226479, 17.0659328), (-96.7224460, 17.0659012),
        (-96.7224181, 17.0660636), (-96.7226200, 17.0660952),
        (-96.7226479, 17.0659328),
    ],
    [
        (-96.7233290, 17.0663052), (-96.7230708, 17.0662647),
        (-96.7229949, 17.0667078), (-96.7232531, 17.0667482),
        (-96.7233290, 17.0663052),
    ],
]

HEIGHT_M = 35.0
PORTAL_H = 26.0
NAVE_RIDGE_H = 19.8
CROSS_DOME_H = 22.0
CAPILLA_TOP_H = 20.0
EXCONV_TOP_H = 13.5
EXCONV_EAST_H = 15.1
LOD0_LIMIT = 110_000  # 110 KB estrictos
LOD1_LIMIT = 250_000  # 250 KB estrictos
CITY = "oaxaca"
AUTHOR = "Oaxaca 3D (proyecto local)"
LICENSE = "CC-BY-4.0"
HEIGHT_SOURCE = "https://www.oaxaca-mio.com/atrac_turisticos/santo_domingo.htm"


# ---------------------------------------------------------------------------
# WGS84 -> UTM 14N (EPSG:32614), formulas de Snyder. Error < 1 cm en el sitio.
# ---------------------------------------------------------------------------
A = 6378137.0
F = 1.0 / 298.257223563
E2 = F * (2.0 - F)
EP2 = E2 / (1.0 - E2)
K0 = 0.9996
LON0 = math.radians(-99.0)


def lonlat_to_utm(lon: float, lat: float) -> tuple[float, float]:
    phi = math.radians(lat)
    lam = math.radians(lon)
    sp, cp = math.sin(phi), math.cos(phi)
    n = A / math.sqrt(1.0 - E2 * sp * sp)
    t = math.tan(phi) ** 2
    c = EP2 * cp * cp
    aa = cp * (lam - LON0)
    m = A * (
        (1.0 - E2 / 4.0 - 3.0 * E2 ** 2 / 64.0 - 5.0 * E2 ** 3 / 256.0) * phi
        - (3.0 * E2 / 8.0 + 3.0 * E2 ** 2 / 32.0 + 45.0 * E2 ** 3 / 1024.0) * math.sin(2.0 * phi)
        + (15.0 * E2 ** 2 / 256.0 + 45.0 * E2 ** 3 / 1024.0) * math.sin(4.0 * phi)
        - (35.0 * E2 ** 3 / 3072.0) * math.sin(6.0 * phi)
    )
    x = 500000.0 + K0 * n * (
        aa + (1.0 - t + c) * aa ** 3 / 6.0
        + (5.0 - 18.0 * t + t ** 2 + 72.0 * c - 58.0 * EP2) * aa ** 5 / 120.0
    )
    y = K0 * (
        m + n * math.tan(phi) * (
            aa ** 2 / 2.0 + (5.0 - t + 9.0 * c + 4.0 * c * c) * aa ** 4 / 24.0
            + (61.0 - 58.0 * t + t ** 2 + 600.0 * c - 330.0 * EP2) * aa ** 6 / 720.0
        )
    )
    return x, y


def _ring_utm(ll_ring):
    pts = [lonlat_to_utm(lon, lat) for lon, lat in ll_ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _ring_area_centroid(pts):
    s = 0.0
    cx = 0.0
    cy = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        cr = x1 * y2 - x2 * y1
        s += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    if abs(s) < 1e-12:
        return 0.0, (pts[0][0], pts[0][1])
    area = abs(s) * 0.5
    sign = 1.0 if s > 0 else -1.0
    return area, (cx * sign / (3.0 * s * sign), cy * sign / (3.0 * s * sign))


def _convex_hull(pts):
    pts = sorted(set((round(x, 6), round(y, 6)) for x, y in pts))
    if len(pts) <= 1:
        return pts

    def cross2(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross2(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross2(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _mrr_heading(pts):
    """Rumbo (grados horario desde el norte) del eje largo del rectangulo minimo."""
    hull = _convex_hull(pts)
    best = None
    for i in range(len(hull)):
        x1, y1 = hull[i]
        x2, y2 = hull[(i + 1) % len(hull)]
        ang = math.atan2(x2 - x1, y2 - y1)
        ca, sa = math.cos(ang), math.sin(ang)
        us = [x * ca + y * sa for x, y in hull]
        vs = [-x * sa + y * ca for x, y in hull]
        w, h = max(us) - min(us), max(vs) - min(vs)
        area = w * h
        if best is None or area < best[0] - 1e-9:
            if w >= h:
                az = math.degrees(ang)
            else:
                az = math.degrees(ang) + 90.0
            best = (area, az)
    heading = (best[1] - 90.0) % 90.0
    return heading


# ---------------------------------------------------------------------------
# Marco local del modelo: origen = centroide de area de la union de huellas
# (templo + exconvento), +X = eje largo del templo hacia el oriente, +Y arriba,
# +Z = sur. heading_deg = 8.58 (lado largo de la huella del templo; comprobado
# contra edificios 176895 y 177051 de city.pmtiles).
# ---------------------------------------------------------------------------
CH_UTM = _ring_utm(CHURCH_LL)
EX_OUTER_UTM = _ring_utm(EXCONVENTO_OUTER_LL)
EX_HOLES_UTM = [_ring_utm(r) for r in EXCONVENTO_HOLES_LL]

CH_AREA, CH_CENT = _ring_area_centroid(CH_UTM)
EX_OUTER_AREA, EX_OUTER_CENT = _ring_area_centroid(EX_OUTER_UTM)
EX_HOLE_DATA = [_ring_area_centroid(r) for r in EX_HOLES_UTM]
EX_AREA = EX_OUTER_AREA - sum(a for a, _ in EX_HOLE_DATA)
EX_CENT_XY = (
    (EX_OUTER_AREA * EX_OUTER_CENT[0] - sum(a * c[0] for a, c in EX_HOLE_DATA)) / EX_AREA,
    (EX_OUTER_AREA * EX_OUTER_CENT[1] - sum(a * c[1] for a, c in EX_HOLE_DATA)) / EX_AREA,
)
UNION_AREA = CH_AREA + EX_AREA
ORIGIN_X = (CH_AREA * CH_CENT[0] + EX_AREA * EX_CENT_XY[0]) / UNION_AREA
ORIGIN_Y = (CH_AREA * CH_CENT[1] + EX_AREA * EX_CENT_XY[1]) / UNION_AREA
HEADING_EXACT = _mrr_heading(CH_UTM)
HEADING_DEG = round(HEADING_EXACT, 2)
AZ_LONG = math.radians(90.0 + HEADING_DEG)
AZ_SHORT = math.radians(HEADING_DEG)
UX = (math.sin(AZ_LONG), math.cos(AZ_LONG))  # +X del modelo en (este, norte)
VZ = (math.sin(AZ_SHORT), math.cos(AZ_SHORT))  # norte del modelo en (este, norte)


def utm_to_model(x: float, y: float) -> tuple[float, float]:
    de, dn = x - ORIGIN_X, y - ORIGIN_Y
    return (de * UX[0] + dn * UX[1], -(de * VZ[0] + dn * VZ[1]))


def ll_to_model(lon: float, lat: float) -> tuple[float, float]:
    return utm_to_model(*lonlat_to_utm(lon, lat))


def _ring_model(ll_ring):
    pts = [ll_to_model(lon, lat) for lon, lat in ll_ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


CHURCH = _ring_model(CHURCH_LL)
EX_OUTER = _ring_model(EXCONVENTO_OUTER_LL)
EX_HOLES = [_ring_model(r) for r in EXCONVENTO_HOLES_LL]

# Centroides de area exactos en lon/lat para meta/index
# UTM inversa iterativa para publicar center con 7 decimales
def _utm_to_lonlat(x: float, y: float) -> tuple[float, float]:
    def utm(lon, lat):
        return lonlat_to_utm(lon, lat)
    lon, lat = -96.7230, 17.0660
    for _ in range(8):
        xx, yy = utm(lon, lat)
        # derivadas numericas
        d = 1e-6
        x_lon, y_lon = utm(lon + d, lat)
        x_lat, y_lat = utm(lon, lat + d)
        a, b = (x_lon - xx) / d, (x_lat - xx) / d
        c, e = (y_lon - yy) / d, (y_lat - yy) / d
        det = a * e - b * c
        dx, dy = x - xx, y - yy
        lon += (dx * e - dy * b) / det
        lat += (-dx * c + dy * a) / det
    return lon, lat


CENTER_LONLAT = tuple(round(v, 7) for v in _utm_to_lonlat(ORIGIN_X, ORIGIN_Y))

# Limites de la huella del templo en el marco del modelo
CH_X0 = min(x for x, z in CHURCH)
CH_X1 = max(x for x, z in CHURCH)
CH_Z0 = min(z for x, z in CHURCH)
CH_Z1 = max(z for x, z in CHURCH)
# P1/P2: pared sur de la nave / arranque del ala sur
CH_ZN = CHURCH[1][1]
CH_XS = CHURCH[1][0]
# asegura el orden conocido de la huella
assert abs(CHURCH[2][1] - CH_ZN) < 0.2 and abs(CHURCH[4][1] - CH_Z0) < 0.2
assert CH_X0 < -25 and CH_X1 > 34 and CH_Z1 > 73

EX_XMIN = min(x for x, z in EX_OUTER)
EX_XMAX = max(x for x, z in EX_OUTER)
EX_ZMIN = min(z for x, z in EX_OUTER)
EX_ZMAX = max(z for x, z in EX_OUTER)


# ---------------------------------------------------------------------------
# Malla y utilidades geometricas
# ---------------------------------------------------------------------------
def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def unit(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n < 1e-12:
        return (0.0, 1.0, 0.0)
    return (v[0] / n, v[1] / n, v[2] / n)


class Mesh:
    def __init__(self):
        self.pos = []
        self.nrm = []
        self.panel = []
        self.uv = []
        self.tint = []
        self.tris = []
        self.current_tint = (1.0, 1.0, 1.0)

    def add_tri(self, a, b, c, panel, hint, uva=None, uvb=None, uvc=None):
        n = cross(sub(b, a), sub(c, a))
        if dot(n, n) < 1e-18:
            return
        n = unit(n)
        if dot(n, hint) < 0:
            b, c = c, b
            n = (-n[0], -n[1], -n[2])
            uvb, uvc = uvc, uvb
        base = len(self.pos)
        for p, uv in ((a, uva), (b, uvb), (c, uvc)):
            self.pos.append(p)
            self.nrm.append(n)
            self.panel.append(panel)
            self.uv.append(uv)
            self.tint.append(self.current_tint)
        self.tris.append((base, base + 1, base + 2, panel))

    def add_tri_smooth(self, a, b, c, na, nb, nc, panel, hint, uva=None, uvb=None, uvc=None):
        g = cross(sub(b, a), sub(c, a))
        if dot(g, g) < 1e-18:
            return
        if dot(g, hint) < 0:
            b, c = c, b
            nb, nc = nc, nb
            uvb, uvc = uvc, uvb
        base = len(self.pos)
        for p, n, uv in ((a, na, uva), (b, nb, uvb), (c, nc, uvc)):
            self.pos.append(p)
            self.nrm.append(unit(n))
            self.panel.append(panel)
            self.uv.append(uv)
            self.tint.append(self.current_tint)
        self.tris.append((base, base + 1, base + 2, panel))

    def quad(self, a, b, c, d, panel, hint, uvs=None):
        if uvs is None:
            self.add_tri(a, b, c, panel, hint)
            self.add_tri(a, c, d, panel, hint)
        else:
            self.add_tri(a, b, c, panel, hint, uvs[0], uvs[1], uvs[2])
            self.add_tri(a, c, d, panel, hint, uvs[0], uvs[2], uvs[3])

    def quad_smooth(self, a, b, c, d, na, nb, nc, nd, panel, hint, uvs=None):
        if uvs is None:
            self.add_tri_smooth(a, b, c, na, nb, nc, panel, hint)
            self.add_tri_smooth(a, c, d, na, nc, nd, panel, hint)
        else:
            self.add_tri_smooth(a, b, c, na, nb, nc, panel, hint, uvs[0], uvs[1], uvs[2])
            self.add_tri_smooth(a, c, d, na, nc, nd, panel, hint, uvs[0], uvs[2], uvs[3])


def add_box(mesh, x0, y0, z0, x1, y1, z1, panel, bottom=None, top=True, sides=True):
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0
    if bottom is None:
        bottom = y0 > 1e-6
    if bottom:
        mesh.quad((x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0), panel, (0, -1, 0))
    if top:
        mesh.quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), panel, (0, 1, 0))
    if sides:
        mesh.quad((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), panel, (0, 0, -1))
        mesh.quad((x1, y0, z1), (x0, y0, z1), (x0, y1, z1), (x1, y1, z1), panel, (0, 0, 1))
        mesh.quad((x0, y0, z1), (x0, y0, z0), (x0, y1, z0), (x0, y1, z1), panel, (-1, 0, 0))
        mesh.quad((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0), panel, (1, 0, 0))


def add_cornice_rect(mesh, x0, z0, x1, z1, y0, y1, d, panel):
    """Cornisa perimetral hueca: cara exterior, fondo y tapa en cada lado."""
    for side in ("N", "S", "W", "E"):
        if side == "S":
            a, b = x0 - d, x1 + d
            zo, zi = z1 + d, z1
            hint = (0.0, 0.0, 1.0)
            mesh.quad((a, y0, zo), (b, y0, zo), (b, y1, zo), (a, y1, zo), panel, hint)
            mesh.quad((a, y0, zo), (b, y0, zo), (b, y0, zi), (a, y0, zi), panel, (0, -1, 0))
            mesh.quad((a, y1, zi), (b, y1, zi), (b, y1, zo), (a, y1, zo), panel, (0, 1, 0))
        elif side == "N":
            a, b = x0 - d, x1 + d
            zo, zi = z0 - d, z0
            hint = (0.0, 0.0, -1.0)
            mesh.quad((b, y0, zo), (a, y0, zo), (a, y1, zo), (b, y1, zo), panel, hint)
            mesh.quad((b, y0, zo), (a, y0, zo), (a, y0, zi), (b, y0, zi), panel, (0, -1, 0))
            mesh.quad((b, y1, zi), (a, y1, zi), (a, y1, zo), (b, y1, zo), panel, (0, 1, 0))
        elif side == "E":
            a, b = z0, z1
            xo, xi = x1 + d, x1
            hint = (1.0, 0.0, 0.0)
            mesh.quad((xo, y0, a), (xo, y0, b), (xo, y1, b), (xo, y1, a), panel, hint)
            mesh.quad((xo, y0, a), (xo, y0, b), (xi, y0, b), (xi, y0, a), panel, (0, -1, 0))
            mesh.quad((xi, y1, a), (xi, y1, b), (xo, y1, b), (xo, y1, a), panel, (0, 1, 0))
        else:
            a, b = z0, z1
            xo, xi = x0 - d, x0
            hint = (-1.0, 0.0, 0.0)
            mesh.quad((xo, y0, b), (xo, y0, a), (xo, y1, a), (xo, y1, b), panel, hint)
            mesh.quad((xo, y0, b), (xo, y0, a), (xi, y0, a), (xi, y0, b), panel, (0, -1, 0))
            mesh.quad((xi, y1, b), (xi, y1, a), (xo, y1, a), (xo, y1, b), panel, (0, 1, 0))


def add_engaged_column(mesh, cx, cz, y0, y1, r, n, panel, seg=3, cap=None):
    """Semicilindro adosado; n=(nx,nz) es la normal horizontal hacia afuera."""
    nx, nz = n
    ang0 = math.atan2(nz, nx)
    for i in range(seg):
        t0 = ang0 - math.pi / 2.0 + math.pi * i / seg
        t1 = ang0 - math.pi / 2.0 + math.pi * (i + 1) / seg
        c0, s0 = math.cos(t0), math.sin(t0)
        c1, s1 = math.cos(t1), math.sin(t1)
        n0 = (c0, 0.0, s0)
        n1 = (c1, 0.0, s1)
        p00 = (cx + r * c0, y0, cz + r * s0)
        p01 = (cx + r * c1, y0, cz + r * s1)
        p11 = (cx + r * c1, y1, cz + r * s1)
        p10 = (cx + r * c0, y1, cz + r * s0)
        hint = (c0 + c1, 0.0, s0 + s1)
        mesh.quad_smooth(p00, p01, p11, p10, n0, n1, n1, n0, panel, hint)
    if cap is not None:
        add_box(mesh, cx - 0.34, y1, cz - 0.34, cx + 0.34, cap, cz + 0.34, panel)


def add_disk(mesh, cx, cz, y, r, seg, panel, up=True, phase=0.0):
    n = (0.0, 1.0 if up else -1.0, 0.0)
    center = (cx, y, cz)
    pts = []
    for i in range(seg):
        a = phase + 2.0 * math.pi * i / seg
        pts.append((cx + r * math.cos(a), y, cz + r * math.sin(a)))
    for i in range(seg):
        a, b = pts[i], pts[(i + 1) % seg]
        if up:
            mesh.add_tri(center, a, b, panel, n)
        else:
            mesh.add_tri(center, b, a, panel, n)


def add_lathe(mesh, cx, cz, profile, seg, panel, phase=0.0, uv_tile=2.0,
              cap_bottom=False, cap_top=False, repeat_u=None):
    """Superficie de revolucion con normales suaves; perfil [(r,y),...] de abajo a arriba."""
    n = len(profile)
    ring_norm = []
    for i, (r, y) in enumerate(profile):
        if i == 0:
            dr, dy = profile[1][0] - r, profile[1][1] - y
        elif i == n - 1:
            dr, dy = r - profile[i - 1][0], y - profile[i - 1][1]
        else:
            dr = profile[i + 1][0] - profile[i - 1][0]
            dy = profile[i + 1][1] - profile[i - 1][1]
        nr, ny = dy, -dr
        ln = math.hypot(nr, ny) or 1.0
        ring_norm.append((nr / ln, ny / ln))
    dist = [0.0]
    for i in range(1, n):
        dist.append(dist[-1] + math.hypot(profile[i][0] - profile[i - 1][0],
                                          profile[i][1] - profile[i - 1][1]))
    rmax = max(r for r, _ in profile) or 1.0
    rep = repeat_u if repeat_u is not None else max(1, round(2.0 * math.pi * rmax / uv_tile))
    for i in range(n - 1):
        r0, y0 = profile[i]
        r1, y1 = profile[i + 1]
        nr0, ny0 = ring_norm[i]
        nr1, ny1 = ring_norm[i + 1]
        v0, v1 = dist[i] / uv_tile, dist[i + 1] / uv_tile
        for j in range(seg):
            a0 = phase + 2.0 * math.pi * j / seg
            a1 = phase + 2.0 * math.pi * (j + 1) / seg
            c0, s0 = math.cos(a0), math.sin(a0)
            c1, s1 = math.cos(a1), math.sin(a1)
            u0, u1 = rep * j / seg, rep * (j + 1) / seg
            if r0 < 1e-6 or r1 < 1e-6:
                # triangulo al apice
                if r0 < 1e-6:
                    apex = (cx, y0, cz)
                    na = (0.0, ring_norm[0][1], 0.0)
                    p1 = (cx + r1 * c1, y1, cz + r1 * s1)
                    p0 = (cx + r1 * c0, y1, cz + r1 * s0)
                    n1 = (nr1 * c1, ny1, nr1 * s1)
                    n0 = (nr1 * c0, ny1, nr1 * s0)
                    hint = (n0[0] + n1[0], 1.0, n0[2] + n1[2])
                    mesh.add_tri_smooth(apex, p1, p0, na, n1, n0, panel, hint,
                                        ((u0 + u1) / 2, v0), (u1, v1), (u0, v1))
                else:
                    apex = (cx, y1, cz)
                    na = (0.0, ring_norm[n - 1][1], 0.0)
                    p0 = (cx + r0 * c0, y0, cz + r0 * s0)
                    p1 = (cx + r0 * c1, y0, cz + r0 * s1)
                    n0 = (nr0 * c0, ny0, nr0 * s0)
                    n1 = (nr0 * c1, ny0, nr0 * s1)
                    hint = (n0[0] + n1[0], 1.0, n0[2] + n1[2])
                    mesh.add_tri_smooth(p0, p1, apex, n0, n1, na, panel, hint,
                                        (u0, v0), (u1, v0), ((u0 + u1) / 2, v1))
                continue
            p00 = (cx + r0 * c0, y0, cz + r0 * s0)
            p01 = (cx + r0 * c1, y0, cz + r0 * s1)
            p11 = (cx + r1 * c1, y1, cz + r1 * s1)
            p10 = (cx + r1 * c0, y1, cz + r1 * s0)
            n00 = (nr0 * c0, ny0, nr0 * s0)
            n01 = (nr0 * c1, ny0, nr0 * s1)
            n11 = (nr1 * c1, ny1, nr1 * s1)
            n10 = (nr1 * c0, ny1, nr1 * s0)
            hint = (n00[0] + n01[0] + n10[0] + n11[0], 1.0, n00[2] + n01[2] + n10[2] + n11[2])
            mesh.quad_smooth(p00, p01, p11, p10, n00, n01, n11, n10, panel, hint,
                             ((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
    if cap_bottom:
        add_disk(mesh, cx, cz, profile[0][1], profile[0][0], seg, panel, up=False, phase=phase)
    if cap_top:
        add_disk(mesh, cx, cz, profile[-1][1], profile[-1][0], seg, panel, up=True, phase=phase)


def add_pinnacle(mesh, cx, cz, y0, y1, half, panel, neck_ratio=0.35, neck_pos=0.45, lod=1):
    ym = y0 + (y1 - y0) * neck_pos
    if lod == 0:
        corners = [
            (cx - half, y0, cz - half), (cx + half, y0, cz - half),
            (cx + half, y0, cz + half), (cx - half, y0, cz + half),
        ]
        apex = (cx, y1, cz)
        hints = [(0, 1, -1), (1, 1, 0), (0, 1, 1), (-1, 1, 0)]
        for i in range(4):
            mesh.add_tri(corners[i], corners[(i + 1) % 4], apex, panel, hints[i])
        return
    h2 = half * neck_ratio
    c0 = [
        (cx - half, y0, cz - half), (cx + half, y0, cz - half),
        (cx + half, y0, cz + half), (cx - half, y0, cz + half),
    ]
    c1 = [
        (cx - h2, ym, cz - h2), (cx + h2, ym, cz - h2),
        (cx + h2, ym, cz + h2), (cx - h2, ym, cz + h2),
    ]
    apex = (cx, y1, cz)
    ns = [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]
    for i in range(4):
        j = (i + 1) % 4
        mesh.quad(c0[i], c0[j], c1[j], c1[i], panel, ns[i])
        mesh.add_tri(c1[i], c1[j], apex, panel, (ns[i][0], 1.0, ns[i][2]))


def add_cross(mesh, cx, cz, y_base, y_top, size, panel):
    """Cruz de dos planos verticales cruzados (material de piedra a doble cara)."""
    t = size * 0.5
    h = y_top - y_base
    arm_y = y_top - h * 0.32
    ta = t * 0.65
    arm_w = size * 2.1
    y0, y1 = y_base, y_top
    yl0, yl1 = y0, arm_y - ta
    yu0, yu1 = arm_y + ta, y1
    # plano z-y (x = cx)
    for a, b in ((yl0, yl1), (yu0, yu1)):
        mesh.quad((cx, a, cz - t), (cx, a, cz + t), (cx, b, cz + t), (cx, b, cz - t),
                  panel, (1, 0, 0))
    mesh.quad((cx, arm_y - ta, cz - arm_w * 0.5), (cx, arm_y - ta, cz + arm_w * 0.5),
              (cx, arm_y + ta, cz + arm_w * 0.5), (cx, arm_y + ta, cz - arm_w * 0.5),
              panel, (1, 0, 0))
    # plano x-y (z = cz)
    for a, b in ((yl0, yl1), (yu0, yu1)):
        mesh.quad((cx - t, a, cz), (cx + t, a, cz), (cx + t, b, cz), (cx - t, b, cz),
                  panel, (0, 0, 1))
    mesh.quad((cx - arm_w * 0.5, arm_y - ta, cz), (cx + arm_w * 0.5, arm_y - ta, cz),
              (cx + arm_w * 0.5, arm_y + ta, cz), (cx - arm_w * 0.5, arm_y + ta, cz),
              panel, (0, 0, 1))


def add_decal(mesh, cx, cz, y0, w, h, n, panel, offset=0.06):
    """Quad con textura de ventana/puerta/arco, normal n horizontal (unitaria)."""
    nx, nz = n
    rx, rz = nz, -nx  # derecha del observador exterior
    ox, oz = cx + nx * offset, cz + nz * offset
    p0 = (ox - rx * w * 0.5, y0, oz - rz * w * 0.5)
    p1 = (ox + rx * w * 0.5, y0, oz + rz * w * 0.5)
    p2 = (ox + rx * w * 0.5, y0 + h, oz + rz * w * 0.5)
    p3 = (ox - rx * w * 0.5, y0 + h, oz - rz * w * 0.5)
    mesh.quad(p0, p1, p2, p3, panel, (nx, 0.0, nz),
              ((0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)))


def add_arch_panel(mesh, cx, cz, y0, w, h, n, panel, offset=0.05, seg=4):
    """Panel oscuro en arco de medio punto; n=(nx,nz) horizontal."""
    nx, nz = n
    rx, rz = nz, -nx
    r = w * 0.5
    spring = y0 + h - r
    ox, oz = cx + nx * offset, cz + nz * offset

    def pt(s, y):
        return (ox + rx * s, y, oz + rz * s)

    # rectangulo inferior
    mesh.quad(pt(-r, y0), pt(r, y0), pt(r, spring), pt(-r, spring), panel, (nx, 0.0, nz))
    # semicirculo
    center = pt(0.0, spring)
    prev = None
    for i in range(seg + 1):
        a = math.pi * i / seg
        p = pt(r * math.cos(a), spring + r * math.sin(a))
        if prev is not None:
            mesh.add_tri(center, prev, p, panel, (nx, 0.0, nz))
        prev = p


def add_figure(mesh, cx, cz, y0, height, n, panel):
    """Silueta esquematica de santo: pedestal, cuerpo troncoconico y cabeza."""
    nx, nz = n
    r = 0.22
    ox, oz = cx + nx * 0.19, cz + nz * 0.19
    # cuerpo: prisma de 4 caras en cruz alineado a la fachada
    hb = height * 0.72
    yb0, yb1 = y0 + height * 0.16, y0 + height * 0.86
    # usar 4 caras con bases en x/z
    if abs(nx) > abs(nz):
        x0, x1 = ox - 0.02, ox + 0.02
        z0, z1 = oz - r, oz + r
    else:
        x0, x1 = ox - r, ox + r
        z0, z1 = oz - 0.02, oz + 0.02
    add_box(mesh, x0, yb0, z0, x1, yb1, z1, panel, bottom=False, top=True)
    # cabeza esfera baja (octaedro simple)
    hy = y0 + height * 0.90
    hr = height * 0.075
    c = (ox, hy, oz)
    pts = [(ox + hr, hy, oz), (ox - hr, hy, oz), (ox, hy + hr, oz), (ox, hy - hr, oz),
           (ox, hy, oz + hr), (ox, hy, oz - hr)]
    for a, b, c2 in ((0, 2, 4), (4, 2, 1), (1, 2, 5), (5, 2, 0),
                     (0, 3, 4), (4, 3, 1), (1, 3, 5), (5, 3, 0)):
        mesh.add_tri(pts[a], pts[b], pts[c2], panel, (pts[a][0] - ox, pts[a][1] - hy, pts[a][2] - oz))


# ---------------------------------------------------------------------------
# Texturas PNG procedurales (RGBA opcional)
# ---------------------------------------------------------------------------
def _clamp8(v):
    return max(0, min(255, int(round(v))))


def _png_bytes(width, height, rgb, alpha=None, channels=3):
    stride = width * channels
    plain = []
    for y in range(height):
        if channels == 3:
            plain.append(bytes(rgb[y * stride:(y + 1) * stride]))
        else:
            row = bytearray()
            for x in range(width):
                i3 = (y * width + x) * 3
                row.extend(rgb[i3:i3 + 3])
                row.append(alpha[y * width + x])
            plain.append(bytes(row))
    # Filtros PNG sin perdida (0..4) y estrategias zlib; elige el menor IDAT determinista.
    best = None
    for ftype in (0, 1, 2, 3, 4):
        raw = bytearray()
        prev = bytes(stride)
        for row in plain:
            raw.append(ftype)
            if ftype == 0:
                raw.extend(row)
            elif ftype == 1:
                raw.extend((row[i] - (row[i - channels] if i >= channels else 0)) & 255
                           for i in range(stride))
            elif ftype == 2:
                raw.extend((row[i] - prev[i]) & 255 for i in range(stride))
            elif ftype == 3:
                raw.extend((row[i] - (((row[i - channels] if i >= channels else 0) + prev[i]) >> 1)) & 255
                           for i in range(stride))
            else:
                for i in range(stride):
                    a = row[i - channels] if i >= channels else 0
                    b = prev[i]
                    c = prev[i - channels] if i >= channels else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    raw.append((row[i] - pr) & 255)
            prev = row
        for strategy in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED, zlib.Z_RLE, zlib.Z_FIXED):
            co = zlib.compressobj(9, zlib.DEFLATED, 15, 9, strategy)
            comp = co.compress(bytes(raw)) + co.flush()
            if best is None or len(comp) < len(best):
                best = comp
    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF
        )
    ctype = 2 if channels == 3 else 6
    return b"".join((
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, ctype, 0, 0, 0)),
        chunk(b"IDAT", best),
        chunk(b"IEND", b""),
    ))


def _hash01(x, y, seed):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _noise(x, y, seed):
    xi, yi = math.floor(x), math.floor(y)
    tx, ty = x - xi, y - yi
    tx = tx * tx * (3.0 - 2.0 * tx)
    ty = ty * ty * (3.0 - 2.0 * ty)
    a = _hash01(xi, yi, seed)
    b = _hash01(xi + 1, yi, seed)
    c = _hash01(xi, yi + 1, seed)
    d = _hash01(xi + 1, yi + 1, seed)
    return (a * (1.0 - tx) + b * tx) * (1.0 - ty) + (c * (1.0 - tx) + d * tx) * ty


def _mix(a, b, t):
    return (a[0] * (1.0 - t) + b[0] * t,
            a[1] * (1.0 - t) + b[1] * t,
            a[2] * (1.0 - t) + b[2] * t)


def _q4(v):
    return int(round(max(0.0, min(255.0, v)) / 4.0) * 4)


def _stone_texture():
    """Cantera crema rosada clara; sillar grande 1.6 x 0.8 m, junta fina y poco contraste."""
    w = h = 128
    out = bytearray()
    tones = [
        (253, 237, 225), (251, 235, 222), (255, 240, 229),
        (253, 236, 224), (250, 233, 220), (254, 238, 227),
    ]
    mortar = (236, 220, 206)
    for y in range(h):
        for x in range(w):
            row = y // 16
            shifted = (x + (16 if row & 1 else 0)) % w
            col = shifted // 32
            ly = y % 16
            lx = shifted % 32
            var = _hash01(col, row, 3)
            base = tones[int(var * len(tones)) % len(tones)]
            p = _noise(x / 38.0, y / 32.0, 31)
            if p < 0.36:
                base = _mix(base, (240, 230, 218), 0.10)
            elif p > 0.66:
                base = _mix(base, (255, 246, 238), 0.10)
            shade = (1.0 - (lx / 31.0 * 0.5 + ly / 15.0 * 0.5)) * 2.0 - 1.0
            if lx == 0 or lx == 31 or ly == 0 or ly == 15:
                base = mortar
                shade = 0.0
            else:
                if ly <= 2:
                    shade += 1.5
                if ly >= 13:
                    shade -= 1.5
                if lx <= 2:
                    shade += 1.0
                if lx >= 29:
                    shade -= 1.0
            out.extend(min(255, max(0, int(round(max(0.0, min(255.0, c + shade)) / 2.0) * 2))) for c in base)
    return _png_bytes(w, h, out)


def _dressed_texture():
    w = h = 64
    out = bytearray()
    base = (251, 241, 229)
    for y in range(h):
        for x in range(w):
            p = _noise(x / 16.0, y / 16.0, 51)
            c = _mix(base, (238, 227, 212), max(0.0, (p - 0.55) * 0.35))
            sh = (_noise(x / 6.0, y / 6.0, 52) - 0.5) * 3.0
            out.extend(int(round(max(0.0, min(255.0, v + sh)) / 2.0) * 2) for v in c)
    return _png_bytes(w, h, out)


def _azulejo_texture():
    """Azulejo blanco grisaceo con dibujo azul gris (rombos alternados)."""
    w = h = 64
    out = bytearray()
    light = (238, 235, 238)
    blue = (162, 154, 162)
    grout = (204, 197, 203)
    for y in range(h):
        for x in range(w):
            s = (x + y) % 64
            d = (x - y) % 64
            cell = ((s // 16) + (d // 16)) % 2
            c = light if cell == 0 else blue
            if s % 16 == 0 or d % 16 == 0:
                c = grout
            out.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, out)


def _teja_texture():
    """Teja terracota clara, tono de las tejas vecinas del mapa."""
    w = h = 64
    out = bytearray()
    for y in range(h):
        for x in range(w):
            col = x // 8
            lx = x % 8
            row = y // 8
            ly = y % 8
            v = _hash01(col, row, 71)
            base = _mix((236, 204, 186), (224, 190, 172), 0.15 + 0.45 * v)
            shade = 0.0
            if lx == 0 or lx == 7:
                shade -= 5.0
            elif lx < 4:
                shade += 2.5
            if ly >= 6:
                shade -= 3.5
            if (col + row) % 2:
                shade -= 1.5
            out.extend(int(round(max(0.0, min(255.0, c + shade)) / 4.0) * 4) for c in base)
    return _png_bytes(w, h, out)


def _madera_texture():
    """Madera rojiza clara de puertas y portones (sin tonos bajo 60 al renderizar)."""
    w = h = 32
    out = bytearray()
    base = (196, 132, 96)
    for y in range(h):
        for x in range(w):
            plank = x // 8
            lx = x % 8
            v = _hash01(plank, 0, 81)
            b = _mix(base, (218, 156, 116), v * 0.45)
            if lx in (0, 7):
                b = (170, 112, 82)
            if y % 11 == 2 and lx not in (0, 7):
                b = _mix(b, (178, 120, 88), 0.5)
            if (x % 8, y % 16) in ((3, 5), (4, 5), (3, 21)):
                b = (160, 116, 88)
            out.extend(int(round(v / 4.0) * 4) for v in b)
    return _png_bytes(w, h, out)


def _ventana_texture():
    """Ventana rectangular con marco de piedra y postigos de madera."""
    w = h = 64
    out = bytearray()
    frame = (243, 231, 216)
    frame_d = (208, 194, 176)
    wood = (188, 128, 94)
    wood_d = (162, 110, 82)
    wood_l = (208, 150, 112)
    for y in range(h):
        for x in range(w):
            b = 8
            if x < b or x >= w - b or y < b or y >= h - b:
                c = frame if (x < 3 or y < 3) else frame_d
            else:
                lx = x - b
                ly = y - b
                if lx in (0, 1) or lx == w - 2 * b - 1 or ly in (0, 1):
                    c = wood_d
                elif lx == (w - 2 * b) // 2 or lx == (w - 2 * b) // 2 + 1:
                    c = frame_d
                else:
                    c = wood_l if (ly % 12) < 3 else wood
                    if ly % 12 in (8, 9, 10):
                        c = wood_d
                    if y > h - b - 5:
                        c = wood_d
            out.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, out)


def _ventana_arco_texture():
    """Ventana en arco con marco de cantera y vidrio gris azulado (sin negro)."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    cx0 = 31.5
    ro, ri = 27.0, 20.0
    spring, sill = 29.0, 59.0
    frame = (246, 234, 220)
    frame_d = (208, 193, 175)
    for y in range(h):
        for x in range(w):
            dx = x - cx0
            inf = (abs(dx) <= ro and spring <= y <= sill) or (dx * dx + (y - spring) ** 2 <= ro * ro)
            ino = (abs(dx) <= ri and spring <= y <= sill - 5) or (dx * dx + (y - spring) ** 2 <= ri * ri)
            if not inf:
                rgba.extend(frame)
                alpha.append(0)
                continue
            alpha.append(255)
            if ino:
                t = max(0.0, min(1.0, (x - 12) / 40.0))
                u = max(0.0, min(1.0, (y - 10) / 44.0))
                c = _mix((152, 168, 184), (116, 131, 148), 0.55 * u + 0.25 * (1 - t))
                if abs(x - cx0) <= 1 or abs(y - 33) <= 1:
                    c = (212, 199, 181)
                if abs(dx) <= ri and y >= sill - 4:
                    c = (196, 181, 163)
            else:
                c = frame if (x < 12 or (y - spring) < -19 or x > 51) else frame_d
                if abs(y - sill) <= 2 or abs(y - spring) <= 1:
                    c = frame_d
            rgba.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _puerta_texture():
    """Porton en arco de madera rojiza con marco de cantera."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    cx0 = 31.5
    ro, ri = 28.0, 21.0
    spring, bottom = 29.0, 63.0
    frame = (242, 229, 213)
    frame_d = (205, 190, 172)
    wood = (196, 132, 96)
    for y in range(h):
        for x in range(w):
            dx = x - cx0
            inf = (abs(dx) <= ro and spring <= y <= bottom) or (dx * dx + (y - spring) ** 2 <= ro * ro)
            ino = (abs(dx) <= ri and spring <= y <= bottom - 2) or (dx * dx + (y - spring) ** 2 <= ri * ri)
            if not inf:
                rgba.extend(frame)
                alpha.append(0)
                continue
            alpha.append(255)
            if ino:
                plank = int((x - 10) // 8)
                lx = (x - 10) % 8
                v = _hash01(plank, 0, 95)
                c = _mix(wood, (218, 156, 116), 0.15 + 0.40 * v)
                if lx in (0, 7):
                    c = (172, 114, 84)
                if abs(x - cx0) <= 1:
                    c = (172, 114, 84)
                if abs(y - 26) <= 1:
                    c = (220, 160, 122)
                if y >= bottom - 6:
                    c = _mix(c, (176, 120, 90), 0.5)
                if (x % 8, y % 16) in ((3, 31), (3, 47)):
                    c = (160, 116, 88)
            else:
                c = frame if (x < 13 or (y - spring) < -18 or x > 51) else frame_d
            rgba.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _arcada_texture():
    """Banda de claustro: dos arcos por modulo de 6 m; sombra tivia, sin negro."""
    w, h = 128, 64
    out = bytearray()
    wall = (224, 211, 193)
    wall_d = (196, 182, 164)
    for y in range(h):
        for x in range(w):
            lx = x % 64
            dx = lx - 32.0
            radius = 21.0
            spring = 22.0
            in_arch = (dx * dx + (y - spring) ** 2) <= radius * radius and y <= spring
            in_open = (abs(dx) <= radius and spring <= y <= 58) or in_arch
            col = abs(lx - 2) <= 3 or abs(lx - 61) <= 3
            c = wall
            if y < 4:
                c = wall_d
            elif col:
                c = (240, 227, 210)
                if lx <= 1 or lx >= 62:
                    c = (196, 181, 162)
            elif in_open:
                t = max(0.0, min(1.0, (y - 4) / 54.0))
                c = _mix((200, 184, 166), (222, 206, 188), 0.55 * t)
            elif y > 56:
                c = wall_d
            rr = math.hypot(dx, y - spring)
            if not in_open and not col and 21.0 <= rr <= 25.5:
                c = _mix(wall, wall_d, 0.55)
            out.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, out)


def _piso_texture():
    w = h = 32
    out = bytearray()
    base = (206, 196, 180)
    for y in range(h):
        for x in range(w):
            row = y // 8
            col = (x + (4 if row & 1 else 0)) // 16
            v = _hash01(col, row, 111)
            b = _mix(base, (184, 174, 158), 0.2 + 0.5 * v)
            if y % 8 == 0 or (x + (4 if row & 1 else 0)) % 16 == 0:
                b = (168, 157, 142)
            out.extend(int(round(c / 4.0) * 4) for c in b)
    return _png_bytes(w, h, out)


def _bifora_texture():
    """Ventana doble de arco con parteluz, repisa y vidrio gris azulado."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    frame = (246, 234, 220)
    frame_d = (207, 192, 174)
    for y in range(h):
        for x in range(w):
            inside_outer = 5 <= x <= 58 and 6 <= y <= 57
            in_sill = 2 <= x <= 61 and 55 <= y <= 61
            if not (inside_outer or in_sill):
                rgba.extend(frame)
                alpha.append(0)
                continue
            alpha.append(255)
            if in_sill:
                c = frame if (y < 58 or x < 6) else frame_d
            else:
                # dos luces en arco, centros x=20 y 43, radio 11, arranque y=27
                in_light = False
                for cx in (20.0, 43.0):
                    dx = x - cx
                    if (abs(dx) <= 10 and 27 <= y <= 52) or (dx * dx + (y - 27) ** 2 <= 10.5 * 10.5):
                        in_light = True
                if in_light and y <= 52:
                    t = max(0.0, min(1.0, (x - 10) / 44.0))
                    u = max(0.0, min(1.0, (y - 12) / 40.0))
                    c = _mix((150, 166, 182), (116, 131, 148), 0.55 * u + 0.25 * (1 - t))
                    if abs(x - 31.5) <= 1 or abs(y - 38) <= 1:
                        c = (212, 199, 181)
                else:
                    c = frame if (x < 11 or y < 12 or x > 51) else frame_d
                    if 4 <= y <= 8:
                        c = frame
            rgba.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _relieve_texture():
    """Panel cuadrado de relieve labrado, piedra clara, lleno y con contraste para leerse lejos."""
    w = h = 64
    out = bytearray()
    base = (236, 223, 205)
    light = (251, 241, 228)
    dark = (154, 140, 123)
    mid = (198, 184, 166)
    for y in range(h):
        for x in range(w):
            c = base
            if x < 5 or x > 58 or y < 5 or y > 58:
                c = light if (x < 3 or y < 3) else dark
            elif x < 8 or x > 55 or y < 8 or y > 55:
                c = dark
            else:
                dx, dy = x - 31.5, y - 31.5
                r = math.hypot(dx, dy)
                # marco interior y escena densa: cruz central, roleos, figuras y rosetas
                if r < 4.0:
                    c = light if r < 2.2 else dark
                elif r < 12.5:
                    ang = math.atan2(dy, dx)
                    c = _mix(dark, light, 0.25 + 0.6 * (0.5 + 0.5 * math.cos(8.0 * ang)))
                elif r < 14.5:
                    c = dark
                else:
                    # cuatro roleos en las esquinas y dos figuras esquematicas a los lados
                    for sx, sy in ((-15.5, -15.5), (15.5, -15.5), (-15.5, 15.5), (15.5, 15.5)):
                        rr = math.hypot(x - 31.5 - sx, y - 31.5 - sy)
                        if 3.0 < rr < 8.5:
                            c = dark if rr > 7.0 else _mix(mid, light, 0.45)
                    for fx in (19.0, 44.0):
                        # cuerpo de figura esquematica
                        if abs(x - fx) <= 3.2 + max(0.0, (y - 28) * 0.10) and 26 <= y <= 52:
                            c = light if x < fx else mid
                        if math.hypot(x - fx, y - 21.5) <= 3.2:
                            c = light if x < fx else mid
                    if 16 <= y <= 24 and 19 <= x <= 44:
                        # doselete horizontal
                        c = dark if y % 4 < 2 else mid
                    if y < 13 or y > 51:
                        c = _mix(c, light, 0.35)
            n = (_noise(x / 9.0, y / 9.0, 121) - 0.5) * 4.0
            out.extend(int(round(max(0.0, min(255.0, v + n)) / 4.0) * 4) for v in c)
    return _png_bytes(w, h, out)


def _relieve_arco_texture():
    """Arco rebajado lleno de relieve para el remate; esquinas transparentes."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    base = (236, 223, 205)
    light = (251, 241, 228)
    dark = (152, 138, 121)
    mid = (196, 182, 164)
    for y in range(h):
        for x in range(w):
            # contorno de arco rebajado: lados rectos y arco segmental bajo
            dx = x - 31.5
            inf = (abs(dx) <= 29.0 and 26 <= y <= 62) or (y <= 26 and dx * dx / (29.0 * 29.0) + (y - 26.0) ** 2 / (16.0 * 16.0) <= 1.0)
            if not inf:
                rgba.extend(base)
                alpha.append(0)
                continue
            alpha.append(255)
            ino = (abs(dx) <= 24.0 and 30 <= y <= 58) or (y <= 30 and dx * dx / (24.0 * 24.0) + (y - 30.0) ** 2 / (13.0 * 13.0) <= 1.0)
            if not ino:
                c = light if (abs(dx) < 25.5 or y < 29) else dark
                if y > 58 and abs(dx) > 25.0:
                    c = dark
            else:
                # relieve lleno: cruz radiada central, roleos, figuras y nubes
                cx, cy = 31.5, 43.0
                rx, ry = x - cx, y - cy
                if abs(rx) <= 1.7 or abs(ry) <= 1.7:
                    c = light
                elif abs(rx) <= 3.2 or abs(ry) <= 3.2:
                    c = dark
                else:
                    dd = math.hypot(rx * 0.85, ry)
                    if 8.0 < dd < 12.5:
                        ang = math.atan2(ry, rx)
                        c = _mix(dark, light, 0.25 + 0.55 * (0.5 + 0.5 * math.cos(8.0 * ang)))
                    elif dd <= 8.0:
                        c = base
                    elif abs(x - 18.5) <= 4.0 and 30 <= y <= 54:
                        c = light if x < 18.5 else mid
                    elif abs(x - 44.5) <= 4.0 and 30 <= y <= 54:
                        c = light if x < 44.5 else mid
                    elif 28 <= y <= 32:
                        c = _mix(dark, mid, 0.5)
                    elif y < 28 or y > 54:
                        c = _mix(mid, light, 0.5)
                    else:
                        ang = math.atan2(ry, rx)
                        c = _mix(mid, dark, 0.35 + 0.25 * (0.5 + 0.5 * math.cos(4.0 * ang)))
            n = (_noise(x / 9.0, y / 9.0, 131) - 0.5) * 4.0
            rgba.extend(int(round(max(0.0, min(255.0, v + n)) / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _nicho_texture():
    """Nicho en arco con santo esquematico en piedra clara."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    frame = (247, 235, 220)
    frame_d = (203, 188, 170)
    for y in range(h):
        for x in range(w):
            dx = x - 31.5
            inf = abs(dx) <= 28.0 and 28 <= y <= 62 or (dx * dx + (y - 28) ** 2 <= 28.0 * 28.0)
            if not inf:
                rgba.extend(frame)
                alpha.append(0)
                continue
            alpha.append(255)
            rr = math.hypot(dx, y - 28.0)
            ino = (abs(dx) <= 20.5 and 28 <= y <= 58) or (dx * dx + (y - 28) ** 2 <= 20.5 * 20.5)
            if not ino:
                c = frame if (x < 9 or y < 7 or x > 53) else frame_d
                if abs(y - 61) <= 2:
                    c = frame_d
            else:
                t = max(0.0, min(1.0, (y - 10) / 48.0))
                c = _mix((136, 124, 110), (164, 150, 133), 0.55 * t)
                # santo: cabeza, halo y cuerpo con manto
                hx, hy = x - 31.5, y - 22.5
                if hx * hx + hy * hy <= 30.0:
                    c = (232, 219, 200)
                elif hx * hx + hy * hy <= 58.0 and math.hypot(hx, hy) > 5.5:
                    c = (204, 189, 169)
                elif 29 <= y <= 56 and abs(x - 31.5) <= (5.5 + (y - 29) * 0.16):
                    c = (232, 219, 200) if x < 31.5 else (198, 183, 163)
                    if abs(x - 31.5) <= 1:
                        c = (166, 151, 132)
                if y >= 57:
                    c = (186, 171, 151)
            rgba.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _campana_texture():
    """Vano de campanario en arco con campana pequena y fondo calido (sin pixeles <60)."""
    w = h = 64
    rgba = bytearray()
    alpha = bytearray()
    frame = (232, 212, 185)
    frame_d = (184, 158, 130)
    for y in range(h):
        for x in range(w):
            dx = x - 31.5
            inf = (abs(dx) <= 28.0 and 32 <= y <= 62) or (dx * dx + (y - 32) ** 2 <= 28.0 * 28.0)
            if not inf:
                rgba.extend(frame)
                alpha.append(0)
                continue
            alpha.append(255)
            ino = (abs(dx) <= 21.5 and 32 <= y <= 57) or (dx * dx + (y - 32) ** 2 <= 21.5 * 21.5)
            if not ino:
                c = frame if (x < 10 or y < 7 or x > 53) else frame_d
            else:
                t = max(0.0, min(1.0, (y - 10) / 47.0))
                c = _mix((140, 124, 108), (164, 148, 130), 0.55 * t)
                # campana chica calida
                if 27 <= y <= 43:
                    half = 1.8 + (y - 27) * 0.28
                    if abs(x - 31.5) <= half:
                        c = (126, 108, 90) if x >= 30 else (142, 124, 104)
                if 43 < y <= 46 and abs(x - 31.5) <= 1:
                    c = (126, 108, 90)
            rgba.extend(int(round(v / 4.0) * 4) for v in c)
    return _png_bytes(w, h, rgba, alpha, channels=4)


def _cantera_campanario_texture():
    """Cantera clara calida de campanarios; objetivo medido en visor cercano a #CBB094."""
    w = h = 64
    out = bytearray()
    tones = [
        (234, 210, 188), (230, 206, 184), (232, 208, 186),
        (226, 202, 180), (222, 198, 176), (233, 209, 187),
    ]
    mortar = (212, 190, 168)
    for y in range(h):
        for x in range(w):
            row = y // 8
            shifted = (x + (8 if row & 1 else 0)) % w
            col = shifted // 16
            lx = shifted % 16
            ly = y % 8
            var = _hash01(col, row, 141)
            base = tones[int(var * len(tones)) % len(tones)]
            shade = 0.0
            if lx == 0 or ly == 0:
                base = mortar
            else:
                if ly <= 1:
                    shade += 1.5
                if ly >= 6:
                    shade -= 1.5
                if lx <= 1:
                    shade += 1.0
                if lx >= 14:
                    shade -= 1.0
            out.extend(int(round(max(0.0, min(255.0, v + shade)) / 4.0) * 4) for v in base)
    return _png_bytes(w, h, out)


def _azotea_texture():
    """Azotea de ladrillo terracota claro con junta suave, no rosa plano."""
    w = h = 64
    out = bytearray()
    tones = [
        (230, 196, 168), (218, 184, 156), (224, 190, 162),
        (212, 177, 149), (226, 192, 164),
    ]
    joint = (192, 158, 131)
    for y in range(h):
        for x in range(w):
            row = y // 8
            shifted = (x + (8 if row & 1 else 0)) % w
            col = shifted // 16
            lx = shifted % 16
            ly = y % 8
            v = _hash01(col, row, 151)
            c = tones[int(v * len(tones)) % len(tones)]
            if lx == 0 or ly == 0:
                c = joint
            else:
                if ly == 1 or lx == 1:
                    c = _mix(c, (242, 212, 186), 0.35)
                if ly >= 6:
                    c = _mix(c, (202, 168, 140), 0.35)
            out.extend(int(round(max(0.0, min(255.0, v2)) / 4.0) * 4) for v2 in c)
    return _png_bytes(w, h, out)


def _campanario_texture():
    """Cara de campanario para lod0: dos vanos angostos en medio punto, sin negros."""
    w = h = 64
    out = bytearray()
    tones = [
        (236, 214, 190), (232, 209, 185), (234, 211, 187),
        (228, 205, 181), (224, 201, 177), (235, 212, 188),
    ]
    mortar = (208, 186, 162)
    for y in range(h):
        for x in range(w):
            row = y // 8
            shifted = (x + (8 if row & 1 else 0)) % w
            col = shifted // 16
            lx = shifted % 16
            ly = y % 8
            base = tones[int(_hash01(col, row, 161) * len(tones)) % len(tones)]
            if lx == 0 or ly == 0:
                base = mortar
            # molduras superior e inferior
            if y < 5:
                base = (242, 224, 202) if y > 1 else (212, 190, 166)
            if y > 58:
                base = (232, 210, 186) if y < 62 else (204, 182, 158)
            # vanos angostos en arco (dos por cara)
            for cx_arch in (18.0, 46.0):
                dx = x - cx_arch
                def inside(rad):
                    return (abs(dx) <= rad and 24 <= y <= 55) or (dx * dx + (y - 24) ** 2 <= rad * rad)
                if inside(8.0):
                    base = (244, 226, 204) if (abs(dx) > 6.0 or y < 22) else (222, 200, 176)
                if inside(6.0):
                    t = max(0.0, min(1.0, (y - 20) / 36.0))
                    base = _mix((160, 144, 126), (184, 166, 146), 0.55 * t)
                    if cx_arch > 30 and 29 <= y <= 45:
                        half = 1.8 + max(0.0, (y - 29)) * 0.20
                        if abs(x - cx_arch) <= half:
                            base = (156, 140, 122) if x >= cx_arch else (170, 152, 132)
            # columnas: par central y dos extremas
            for cx_col in (6.0, 27.0, 37.0, 58.0):
                ddx = x - cx_col
                if abs(ddx) <= 2.4 and 15 <= y <= 57:
                    if abs(ddx) <= 1.0:
                        base = (246, 228, 206) if ddx < 0 else (222, 200, 176)
                    elif ddx > 0:
                        base = (200, 178, 154)
                    else:
                        base = (240, 222, 200)
                    if 15 <= y <= 18 or 53 <= y <= 57:
                        base = (228, 208, 184) if y < 17 or y > 55 else (204, 182, 158)
                # sombra de columna
                if 2.6 < ddx <= 4.2 and 18 <= y <= 57:
                    base = (196, 174, 150)
            # sombra bajo moldura superior
            if 5 <= y <= 8:
                base = _mix(base, (190, 168, 144), 0.30)
            out.extend(int(round(v / 4.0) * 4) for v in base)
    return _png_bytes(w, h, out)


PANELS = {
    0: ("cantera", "stone", 0.0, 0.90, False),
    1: ("cantera_lisa", "dressed", 0.0, 0.80, False),
    2: ("azulejo", "azulejo", 0.0, 0.55, False),
    3: ("teja", "teja", 0.0, 0.75, False),
    4: ("madera", "madera", 0.0, 0.85, False),
    5: ("hueco", None, 0.0, 1.0, False),
    6: ("ventana", "ventana", 0.0, 0.85, False),
    7: ("ventana_arco", "ventana_arco", 0.0, 0.85, True),
    8: ("puerta", "puerta", 0.0, 0.80, True),
    9: ("arcada", "arcada", 0.0, 0.90, False),
    10: ("piso", "piso", 0.0, 0.90, False),
    11: ("bifora", "bifora", 0.0, 0.85, True),
    12: ("relieve", "relieve", 0.0, 0.90, False),
    13: ("relieve_arco", "relieve_arco", 0.0, 0.90, True),
    14: ("nicho", "nicho", 0.0, 0.85, True),
    15: ("campana", "campana", 0.0, 0.80, True),
    16: ("cantera_campanario", "cantera_campanario", 0.0, 0.85, False),
    17: ("azotea", "azotea", 0.0, 0.85, False),
    18: ("campanario", "campanario", 0.0, 0.85, False),
    19: ("bronce", None, 0.9, 0.4, False),
}
TEXTURE_FUNCS = {
    "stone": _stone_texture,
    "dressed": _dressed_texture,
    "azulejo": _azulejo_texture,
    "teja": _teja_texture,
    "madera": _madera_texture,
    "ventana": _ventana_texture,
    "ventana_arco": _ventana_arco_texture,
    "puerta": _puerta_texture,
    "arcada": _arcada_texture,
    "piso": _piso_texture,
    "bifora": _bifora_texture,
    "relieve": _relieve_texture,
    "relieve_arco": _relieve_arco_texture,
    "nicho": _nicho_texture,
    "campana": _campana_texture,
    "cantera_campanario": _cantera_campanario_texture,
    "azotea": _azotea_texture,
    "campanario": _campanario_texture,
}
# Factores baseColorFactor (RGB lineal) calibrados contra color medido en el visor (#CBB094).
TEX_FACTOR = {
    16: (1.29919, 1.22301, 1.2603),
    18: (1.39876, 1.31805, 1.39429),
}


PANEL_TILE = {
    "stone": 6.4, "dressed": 1.5, "azulejo": 2.0, "teja": 1.8, "madera": 0.8,
    "ventana": 1.0, "ventana_arco": 1.0, "puerta": 1.0, "arcada": 6.0, "piso": 2.0,
    "bifora": 1.0, "relieve": 1.0, "relieve_arco": 1.0, "nicho": 1.0, "campana": 1.0,
    "cantera_campanario": 3.2, "azotea": 3.2, "campanario": 1.0,
}
PANEL_REPEAT = {
    "stone": True, "dressed": True, "azulejo": True, "teja": True, "madera": True,
    "ventana": False, "ventana_arco": False, "puerta": False, "arcada": True, "piso": True,
    "bifora": False, "relieve": False, "relieve_arco": False, "nicho": False, "campana": False,
    "cantera_campanario": True, "azotea": True, "campanario": False,
}
DECAL_PANELS = {5, 6, 7, 8, 11, 12, 13, 14, 15, 18}


def _auto_uv(panel, p, n):
    label, tex, metal, rough, cut = PANELS[panel]
    if tex is None:
        return (0.0, 0.0)
    if panel in DECAL_PANELS:
        return (0.0, 0.0)
    tile = PANEL_TILE[tex]
    if tex == "arcada":
        return (p[0] / tile, p[2] / tile)
    if abs(n[1]) > 0.70:
        return (p[0] / tile, p[2] / tile)
    if abs(n[0]) > abs(n[2]):
        return (p[2] / tile, p[1] / tile)
    return (p[0] / tile, p[1] / tile)


def _vertex_color(panel, p, n, tint=(1.0, 1.0, 1.0)):
    if panel in DECAL_PANELS or panel == 19:
        return (255, 255, 255, 255)
    shade = 1.0
    if panel == 10:
        shade = 0.92
    else:
        # sombra de contacto suave en la base (sin oscurecer de mas)
        if p[1] < 1.6:
            t = max(0.0, p[1] / 1.6)
            shade *= 0.72 + 0.28 * t
        if n[1] < -0.55:
            shade *= 0.84
        elif n[1] < -0.05:
            shade *= 0.93
        if panel == 9:
            shade *= 0.97
        if panel == 4:
            shade *= 0.95
    hsh = ((int(abs(p[0]) * 73 + abs(p[2]) * 37 + abs(p[1]) * 19)) % 5) - 2
    rgb = []
    for k in range(3):
        v = _clamp8(255.0 * max(0.55, min(1.0, shade)) * tint[k] + hsh * 0.6)
        rgb.append(v)
    return (rgb[0], rgb[1], rgb[2], 255)


def _texture_set():
    return {name: fn() for name, fn in TEXTURE_FUNCS.items()}


# ---------------------------------------------------------------------------
# Generador de GLB 2.0 (nodo identidad, posiciones float32, normales int8 norm.)
# ---------------------------------------------------------------------------
def write_glb(path: Path, mesh: Mesh, textures: dict) -> int:
    used = sorted({p for *_, p in mesh.tris})
    # weld global
    index_map = {}
    verts = []
    remap = []
    for i in range(len(mesh.pos)):
        p = mesh.pos[i]
        n = mesh.nrm[i]
        panel = int(mesh.panel[i])
        uv = mesh.uv[i]
        if uv is None:
            uv = _auto_uv(panel, p, n)
        uv = (float(uv[0]), float(uv[1]))
        tint = mesh.tint[i] if i < len(mesh.tint) else (1.0, 1.0, 1.0)
        col = _vertex_color(panel, p, n, tint)
        # Clave igual a lo que se escribe en el buffer (float32 / int8): weld sin perdida.
        pf = struct.unpack("<3f", struct.pack("<3f", *p))
        qn = tuple(max(-127, min(127, int(round(max(-1.0, min(1.0, c)) * 127.0)))) for c in n)
        uvf = struct.unpack("<2f", struct.pack("<2f", uv[0], uv[1]))
        key = (pf, qn, panel, uvf, col)
        vid = index_map.get(key)
        if vid is None:
            vid = len(verts)
            index_map[key] = vid
            verts.append((pf, qn, panel, uvf, col))
        remap.append(vid)

    raw = bytearray()
    views = []
    accessors = []

    def add_view(data):
        pad = (-len(raw)) % 4
        if pad:
            raw.extend(b"\x00" * pad)
        off = len(raw)
        raw.extend(data)
        item = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        views.append(item)
        return len(views) - 1

    parts = []
    for panel in used:
        vids = [i for i, v in enumerate(verts) if v[2] == panel]
        local = {gid: k for k, gid in enumerate(vids)}
        pos_blob = bytearray()
        nrm_blob = bytearray()
        uv_blob = bytearray()
        col_blob = bytearray()
        pan_blob = bytearray()
        for gid in vids:
            p, q, _pan, uv, col = verts[gid]
            pos_blob.extend(struct.pack("<3f", *p))
            nrm_blob.extend(struct.pack("<3b", *q))
            uv_blob.extend(struct.pack("<2f", uv[0], uv[1]))
            col_blob.extend(struct.pack("<4B", *[max(0, min(255, int(c))) for c in col]))
            pan_blob.append(max(0, min(255, _pan)))
        inds = [local[remap[i]] for tri in mesh.tris if tri[3] == panel for i in tri[:3]]
        idx_comp = 5123 if len(vids) <= 65535 else 5125
        idx_fmt = "H" if idx_comp == 5123 else "I"
        parts.append((panel, vids, [pos_blob, nrm_blob, uv_blob, col_blob, pan_blob,
                                    bytearray(struct.pack("<" + idx_fmt * len(inds), *inds))], idx_comp, len(inds)))

    # Una bufferView por tipo de atributo compartida por las primitivas (byteOffset por accessor).
    shared_bufs = [bytearray() for _ in range(6)]
    part_offs = []
    for _, _, blobs, _, _ in parts:
        offs = []
        for k, blob in enumerate(blobs):
            buf = shared_bufs[k]
            pad = (-len(buf)) % 4
            if pad:
                buf.extend(b"\x00" * pad)
            offs.append(len(buf))
            buf.extend(blob)
        part_offs.append(offs)
    shared_bv = [add_view(b) for b in shared_bufs]

    def make_acc(bv, byte_offset, ctype, count, typ, norm=None):
        acc = {"bufferView": bv, "componentType": ctype, "count": count, "type": typ}
        if byte_offset:
            acc["byteOffset"] = byte_offset
        if norm is not None:
            acc["normalized"] = norm
        accessors.append(acc)
        return len(accessors) - 1

    primitives = []
    for i, (panel, vids, blobs, idx_comp, n_ind) in enumerate(parts):
        offs = part_offs[i]
        pos_acc = make_acc(shared_bv[0], offs[0], 5126, len(vids), "VEC3")
        pos_vals = struct.unpack("<" + "3f" * len(vids), blobs[0])
        accessors[pos_acc]["min"] = [math.floor(min(pos_vals[k::3]) * 1000) / 1000 + 0.0 for k in range(3)]
        accessors[pos_acc]["max"] = [math.ceil(max(pos_vals[k::3]) * 1000) / 1000 + 0.0 for k in range(3)]
        nrm_acc = make_acc(shared_bv[1], offs[1], 5120, len(vids), "VEC3", norm=True)
        uv_acc = make_acc(shared_bv[2], offs[2], 5126, len(vids), "VEC2")
        col_acc = make_acc(shared_bv[3], offs[3], 5121, len(vids), "VEC4", norm=True)
        pan_acc = make_acc(shared_bv[4], offs[4], 5121, len(vids), "SCALAR")
        acc_idx = make_acc(shared_bv[5], offs[5], idx_comp, n_ind, "SCALAR")
        primitives.append({
            "attributes": {
                "POSITION": pos_acc, "NORMAL": nrm_acc, "_PANEL": pan_acc,
                "TEXCOORD_0": uv_acc, "COLOR_0": col_acc,
            },
            "indices": acc_idx, "material": panel,
        })

    # images/textures/samplers: una textura por panel texturizado
    images = []
    textures_gltf = []
    samplers = []
    sampler_repeat = {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}
    sampler_clamp = {"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}
    tex_to_panel = {}
    for panel in range(max(PANELS) + 1):
        label, tex, metal, rough, cut = PANELS[panel]
        if tex is None:
            continue
        png = textures[tex]
        images.append({"name": tex, "mimeType": "image/png", "bufferView": add_view(png)})
        idx_img = len(images) - 1
        wrap_repeat = PANEL_REPEAT[tex]
        samp_idx = 0 if wrap_repeat else 1
        textures_gltf.append({"sampler": samp_idx, "source": idx_img})
        tex_to_panel[panel] = len(textures_gltf) - 1
    samplers.append(sampler_repeat)
    samplers.append(sampler_clamp)

    materials = []
    for panel in range(max(PANELS) + 1):
        label, tex, metal, rough, cut = PANELS[panel]
        if tex is None:
            # sombreado calido sin negros (en el visor ningun pixel baja de 60 de luminancia)
            base_factor = [0.19, 0.17, 0.145, 1.0]
            if panel == 19:
                base_factor = [0.19, 0.165, 0.135, 1.0]
            materials.append({
                "name": label,
                "pbrMetallicRoughness": {
                    "baseColorFactor": base_factor,
                    "metallicFactor": metal, "roughnessFactor": rough,
                },
            })
        else:
            mat = {
                "name": label,
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": tex_to_panel[panel]},
                    "metallicFactor": metal, "roughnessFactor": rough,
                },
            }
            if panel in TEX_FACTOR:
                mat["pbrMetallicRoughness"]["baseColorFactor"] = list(TEX_FACTOR[panel]) + [1.0]
            if cut:
                mat["alphaMode"] = "MASK"
                mat["alphaCutoff"] = 0.5
            if panel == 1:
                mat["doubleSided"] = True
            materials.append(mat)

    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca/geometry/santo-domingo.py",
            "copyright": "Oaxaca 3D. CC-BY-4.0. Geometria esquematica original y texturas PNG procedurales.",
        },
        "extensionsUsed": ["KHR_mesh_quantization"],
        "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "santo-domingo"}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "textures": textures_gltf,
        "samplers": samplers,
        "images": images,
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": views,
        "accessors": accessors,
    }
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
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
    return len(out)


# ---------------------------------------------------------------------------
# Templo de Santo Domingo
# ---------------------------------------------------------------------------
TINT_CAPILLA = (0.79, 0.92, 0.95)
TINT_CONVENTO = (0.77, 0.90, 0.93)
TINT_TEJA_NAVE = (1.0, 1.0, 1.0)
TINT_TEJA_CAPILLA = (0.94, 0.88, 0.86)
TINT_TEJA_CONV = (0.99, 0.97, 0.95)
TINT_TEJA_CONV_ALA = (0.90, 0.86, 0.84)
TINT_TEJA_CRUCE = (0.78, 0.72, 0.72)
TINT_TEJA_CAPILLA_CUP = (0.455, 0.40, 0.53)
TINT_BELFORTE = (0.88, 0.82, 0.74)


def _face_rn(n):
    """Para normal horizontal n=(nx,nz): derecha R y normal N."""
    nx, nz = n
    return (nz, -nx), (nx, nz)


def add_arch_face(mesh, C, R, half, y0, y1, openings, panel, seg_arch=4):
    """Cara de muro en un plano vertical con vanos en arco (solo frente)."""
    rx, rz = R
    nx, nz = -rz, rx
    cx, cz = C

    def pt(s, y, out=0.0):
        return (cx + rx * s + nx * out, y, cz + rz * s + nz * out)

    hint = (nx, 0.0, nz)
    ops = sorted(openings, key=lambda o: o["s"])
    cursor = -half
    for o in ops:
        s0 = o["s"] - o["r"]
        s1 = o["s"] + o["r"]
        if s0 - cursor > 1e-6:
            mesh.quad(pt(cursor, y0), pt(s0, y0), pt(s0, y1), pt(cursor, y1), panel, hint)
        cursor = s1
    if half - cursor > 1e-6:
        mesh.quad(pt(cursor, y0), pt(half, y0), pt(half, y1), pt(cursor, y1), panel, hint)
    for o in ops:
        sc, r = o["s"], o["r"]
        yb, ys = o["y_bottom"], o["spring"]
        ya = ys + r
        s0, s1 = sc - r, sc + r
        if yb > y0 + 1e-6:
            mesh.quad(pt(s0, y0), pt(s1, y0), pt(s1, yb), pt(s0, yb), panel, hint)
        if ya < y1 - 1e-6:
            mesh.quad(pt(s0, ya), pt(s1, ya), pt(s1, y1), pt(s0, y1), panel, hint)
        for i in range(seg_arch):
            a0 = math.pi * i / seg_arch
            a1 = math.pi * (i + 1) / seg_arch
            p0s = sc + r * math.cos(a0)
            p0y = ys + r * math.sin(a0)
            p1s = sc + r * math.cos(a1)
            p1y = ys + r * math.sin(a1)
            mesh.quad(pt(p0s, p0y), pt(p1s, p1y), pt(p1s, ya), pt(p0s, ya), panel, hint)


def add_arch_fill(mesh, C, R, s_c, r, y_bottom, spring, panel, recess, seg=4,
                  reveal_panel=1, fill_tint=(1.0, 1.0, 1.0),
                  reveal_tint=(0.88, 0.85, 0.82), uv_fn=None):
    """Tapa en arco rehundida (puerta/porton) y revestimientos del vano."""
    rx, rz = R
    nx, nz = -rz, rx
    cx, cz = C

    def P(s, y, out):
        return (cx + rx * s + nx * out, y, cz + rz * s + nz * out)

    old = mesh.current_tint
    hint = (nx, 0.0, nz)
    mesh.current_tint = fill_tint
    uvs = None
    if uv_fn is not None:
        uvs = (uv_fn(s_c - r, y_bottom), uv_fn(s_c + r, y_bottom),
               uv_fn(s_c + r, spring), uv_fn(s_c - r, spring))
    mesh.quad(P(s_c - r, y_bottom, -recess), P(s_c + r, y_bottom, -recess),
              P(s_c + r, spring, -recess), P(s_c - r, spring, -recess), panel, hint, uvs)
    center = P(s_c, spring, -recess)
    uvc = uv_fn(s_c, spring) if uv_fn is not None else None
    prev = None
    uv_prev = None
    for i in range(seg + 1):
        a = math.pi * i / seg
        s = s_c + r * math.cos(a)
        y = spring + r * math.sin(a)
        p = P(s, y, -recess)
        if prev is not None:
            mesh.add_tri(center, prev, p, panel, hint, uvc, uv_prev,
                         uv_fn(s, y) if uv_fn is not None else None)
        prev = p
        uv_prev = uv_fn(s, y) if uv_fn is not None else None
    mesh.current_tint = reveal_tint
    for sgn in (-1, 1):
        s = s_c + sgn * r
        nrev = (-sgn * rx, 0.0, -sgn * rz)
        mesh.quad(P(s, y_bottom, 0.0), P(s, spring, 0.0),
                  P(s, spring, -recess), P(s, y_bottom, -recess), reveal_panel, nrev)
    for i in range(seg):
        a0 = math.pi * i / seg
        a1 = math.pi * (i + 1) / seg
        p0f = P(s_c + r * math.cos(a0), spring + r * math.sin(a0), 0.0)
        p1f = P(s_c + r * math.cos(a1), spring + r * math.sin(a1), 0.0)
        p1b = P(s_c + r * math.cos(a1), spring + r * math.sin(a1), -recess)
        p0b = P(s_c + r * math.cos(a0), spring + r * math.sin(a0), -recess)
        n0 = (-math.cos(a0) * rx, -math.sin(a0), -math.cos(a0) * rz)
        n1 = (-math.cos(a1) * rx, -math.sin(a1), -math.cos(a1) * rz)
        am = (a0 + a1) * 0.5
        nrev = (-math.cos(am) * rx, -math.sin(am), -math.cos(am) * rz)
        mesh.quad_smooth(p0f, p1f, p1b, p0b, n0, n1, n1, n0, reveal_panel, nrev)
    mesh.current_tint = old


def add_arch_ring(mesh, C, R, s_c, r, y_bottom, spring, thick, panel,
                  out_off=0.04, seg=4):
    """Arquivolto de piedra que sobresale delante del vano en arco."""
    rx, rz = R
    nx, nz = -rz, rx
    cx, cz = C

    def P(s, y):
        return (cx + rx * s + nx * out_off, y, cz + rz * s + nz * out_off)

    hint = (nx, 0.0, nz)
    for sgn in (-1, 1):
        s0, s1 = sgn * r, sgn * (r + thick)
        mesh.quad(P(s0, y_bottom), P(s1, y_bottom), P(s1, spring), P(s0, spring), panel, hint)
    for i in range(seg):
        a0 = math.pi * i / seg
        a1 = math.pi * (i + 1) / seg
        s0i, y0i = s_c + r * math.cos(a0), spring + r * math.sin(a0)
        s1i, y1i = s_c + r * math.cos(a1), spring + r * math.sin(a1)
        rs = r + thick
        s0o, y0o = s_c + rs * math.cos(a0), spring + rs * math.sin(a0)
        s1o, y1o = s_c + rs * math.cos(a1), spring + rs * math.sin(a1)
        mesh.quad(P(s0i, y0i), P(s1i, y1i), P(s1o, y1o), P(s0o, y0o), panel, hint)


def add_sill(mesh, C, R, s_c, y0, y1, half_w, depth, panel):
    """Repisa horizontal que sobresale de la fachada hacia afuera."""
    rx, rz = R
    nx, nz = -rz, rx
    cx, cz = C

    def P(s, y, out):
        return (cx + rx * s + nx * out, y, cz + rz * s + nz * out)

    hint = (nx, 0.0, nz)
    mesh.quad(P(s_c - half_w, y0, depth), P(s_c + half_w, y0, depth),
              P(s_c + half_w, y1, depth), P(s_c - half_w, y1, depth), panel, hint)
    mesh.quad(P(s_c - half_w, y1, 0.0), P(s_c + half_w, y1, 0.0),
              P(s_c + half_w, y1, depth), P(s_c - half_w, y1, depth), panel, (0, 1, 0))
    mesh.quad(P(s_c - half_w, y0, 0.0), P(s_c + half_w, y0, 0.0),
              P(s_c + half_w, y0, depth), P(s_c - half_w, y0, depth), panel, (0, -1, 0))


def build_temple(mesh: Mesh, lod: int):
    mesh.current_tint = (1.0, 1.0, 1.0)
    x0, x1, z0, z1, zn, xs = CH_X0, CH_X1, CH_Z0, CH_Z1, CH_ZN, CH_XS
    zc = 0.5 * (z0 + zn)
    nave_h = 17.4
    # --- Nave: cuerpo liso, zocalo, cornisas ---
    add_box(mesh, x0 - 0.10, 0.0, z0 - 0.10, x1 + 0.10, 1.0, zn + 0.10, 0, bottom=False)
    add_box(mesh, x0, 1.0, z0, x1, nave_h, zn, 0, bottom=False)
    add_cornice_rect(mesh, x0, z0, x1, zn, nave_h, nave_h + 0.65, 0.36, 1)
    # cubierta de teja clara
    eave_y = nave_h + 0.65
    ridge_y = NAVE_RIDGE_H
    ex0 = x0 + 8.0
    ex1 = x1
    ez0, ez1 = z0, zn
    mesh.current_tint = TINT_TEJA_NAVE
    mesh.quad((ex0, eave_y, ez0), (ex1, eave_y, ez0), (ex1, ridge_y, zc), (ex0, ridge_y, zc), 3, (0, 1, -1))
    mesh.quad((ex0, eave_y, ez1), (ex1, eave_y, ez1), (ex1, ridge_y, zc), (ex0, ridge_y, zc), 3, (0, 1, 1))
    mesh.current_tint = (1.0, 1.0, 1.0)
    mesh.add_tri((x1, eave_y, z0), (x1, eave_y, zn), (x1, ridge_y, zc), 0, (1, 0, 0))
    add_box(mesh, ex0, ridge_y - 0.02, zc - 0.16, ex1, ridge_y + 0.10, zc + 0.16, 1, bottom=True)
    # ventanas altas de la nave (vidrio gris azulado, sin negro)
    for wx in (xs + 8.0, xs + 16.5, xs + 25.0):
        if wx < x1 - 1.0:
            add_decal(mesh, wx, zn, 8.8, 1.55, 3.6, (0, 1), 7)
    add_decal(mesh, x1, z0 + 5.4, 8.8, 1.4, 3.2, (1, 0), 7)
    add_decal(mesh, x1, zn - 5.4, 8.8, 1.4, 3.2, (1, 0), 7)

    # --- Capilla del Rosario (ala sur) ---
    cap_x0 = CH_X0 + 8.75
    cap_x1 = xs
    cap_top = 15.4
    mesh.current_tint = TINT_CAPILLA
    add_box(mesh, cap_x0 - 0.08, 0.0, zn - 0.05, cap_x1 + 0.08, 0.95, z1 + 0.08, 0, bottom=False)
    add_box(mesh, cap_x0, 0.95, zn, cap_x1, cap_top, z1, 0, bottom=False)
    add_cornice_rect(mesh, cap_x0, zn, cap_x1, z1, cap_top, cap_top + 0.55, 0.30, 1)
    mesh.current_tint = TINT_TEJA_CAPILLA
    mesh.quad((cap_x0, cap_top + 0.55, zn), (cap_x1, cap_top + 0.55, zn),
              (cap_x1, cap_top + 0.55, z1), (cap_x0, cap_top + 0.55, z1), 3, (0, 1, 0))
    mesh.current_tint = (1.0, 1.0, 1.0)
    # ventanas de la capilla, vidrio gris azulado
    add_decal(mesh, cap_x0 + 5.2, z1, 7.4, 1.55, 3.4, (0, 1), 7)
    add_decal(mesh, cap_x1 - 4.6, z1, 7.4, 1.55, 3.4, (0, 1), 7)
    add_decal(mesh, cap_x1, zc + 22.0, 8.0, 1.4, 3.0, (1, 0), 7)
    # --- Portada propia de la capilla del Rosario (muro poniente) ---
    CPZ = 62.4
    mesh.current_tint = TINT_CAPILLA
    add_decal(mesh, cap_x0, CPZ, 0.12, 2.55, 4.55, (-1, 0), 8, offset=0.06)
    for sz in (-2.10, -1.55, 1.55, 2.10):
        add_engaged_column(mesh, cap_x0, CPZ + sz, 0.65, 5.0, 0.17, (-1, 0), 1,
                           seg=(3 if lod == 1 else 2))
    add_ledge_front(mesh, cap_x0 - 0.20, cap_x0 + 0.08, CPZ - 2.55, CPZ + 2.55, 5.15, 5.60, 1)
    add_decal(mesh, cap_x0, CPZ, 6.0, 2.75, 2.55, (-1, 0), 12, offset=0.04)
    add_ledge_front(mesh, cap_x0 - 0.16, cap_x0 + 0.06, CPZ - 2.95, CPZ + 2.95, 8.85, 9.25, 1)
    ped_y0, ped_y1 = 9.25, 12.65
    ped_hw = 3.05
    ped_xf = cap_x0 - 0.14
    ped_xb = cap_x0 + 0.02
    mesh.current_tint = TINT_CAPILLA
    mesh.add_tri((ped_xf, ped_y0, CPZ - ped_hw), (ped_xf, ped_y0, CPZ + ped_hw),
                 (ped_xf, ped_y1, CPZ), 0, (-1, 0, 0))
    for sgn in (-1, 1):
        zA, yA = CPZ + sgn * ped_hw, ped_y0
        zB, yB = CPZ, ped_y1
        dz, dy = zB - zA, yB - yA
        ln = math.hypot(dz, dy)
        pz, py = sgn * ped_hw / ln * 0.28, dy / ln * 0.28
        mesh.quad((ped_xf - 0.03, yA, zA), (ped_xf - 0.03, yB, zB),
                  (ped_xf - 0.03, yB + py, zB + pz), (ped_xf - 0.03, yA + py, zA + pz),
                  1, (-1, 0, 0))
        mesh.quad((ped_xf, yA, zA), (ped_xf, yB, zB),
                  (ped_xb, yB, zB), (ped_xb, yA, zA), 1, (0, 1, sgn * 0.5))
    add_decal(mesh, ped_xf, CPZ, ped_y0 + 0.18, 1.9, 1.15, (-1, 0), 12, offset=0.04)
    add_cross(mesh, cap_x0 - 0.06, CPZ, ped_y1 - 0.12, ped_y1 + 0.55, 0.07, 1)
    mesh.current_tint = (1.0, 1.0, 1.0)
    # --- Cuerpo bajo entre la torre sur y la capilla, con puerta chica ---
    LOW_Z0 = zn
    LOW_Z1 = zn + 5.2
    LOW_H = 8.4
    mesh.current_tint = TINT_CAPILLA
    add_box(mesh, x0, 0.0, LOW_Z0, cap_x0, LOW_H, LOW_Z1, 0, bottom=False, top=False)
    add_cornice_rect(mesh, x0, LOW_Z0, cap_x0, LOW_Z1, LOW_H - 0.30, LOW_H, 0.10, 1)
    add_decal(mesh, x0, LOW_Z0 + 2.5, 0.12, 1.25, 2.65, (-1, 0), 8, offset=0.06)
    mesh.current_tint = TINT_TEJA_CAPILLA
    mesh.quad((x0, LOW_H, LOW_Z0), (cap_x0, LOW_H, LOW_Z0),
              (cap_x0, LOW_H, LOW_Z1), (x0, LOW_H, LOW_Z1), 3, (0, 1, 0))
    mesh.current_tint = (1.0, 1.0, 1.0)
    # --- Torrecita campanario en la esquina suroeste de la capilla ---
    tx0, tx1 = cap_x0, cap_x0 + 2.70
    tz0, tz1 = z1 - 2.75, z1
    tcx, tcz = 0.5 * (tx0 + tx1), 0.5 * (tz0 + tz1)
    mesh.current_tint = TINT_CAPILLA
    add_box(mesh, tx0, 15.5, tz0, tx1, 18.5, tz1, 0, bottom=False, top=False)
    add_box(mesh, tx0 - 0.12, 18.5, tz0 - 0.12, tx1 + 0.12, 18.95, tz1 + 0.12, 1, bottom=True)
    add_decal(mesh, tx0, tcz, 16.15, 0.80, 1.55, (-1, 0), 15, offset=0.05)
    add_decal(mesh, tcx, tz1, 16.15, 0.80, 1.55, (0, 1), 15, offset=0.05)
    mesh.current_tint = TINT_TEJA_CAPILLA
    add_pinnacle(mesh, tcx, tcz, 18.95, 19.65, 1.50, 3, neck_ratio=0.06, neck_pos=0.45, lod=1)
    mesh.current_tint = (1.0, 1.0, 1.0)
    add_cross(mesh, tcx, tcz, 19.55, 19.95, 0.06, 1)

    # --- Cupula de la capilla del Rosario ---
    dcx, dcz = -1.70, 61.90
    phase8 = math.pi / 8.0
    mesh.current_tint = TINT_CAPILLA
    add_lathe(mesh, dcx, dcz, [(4.85, 15.55), (4.85, 17.65)], 8, 0, phase=phase8,
              uv_tile=6.4, repeat_u=4)
    add_lathe(mesh, dcx, dcz, [(4.85, 17.55), (5.05, 17.75), (5.05, 18.05), (4.78, 18.05)],
              8, 1, phase=phase8, uv_tile=1.5, repeat_u=4)
    ap = 4.85 * math.cos(math.pi / 8.0)
    for i in (range(8) if lod == 1 else range(0, 8, 2)):
        a = i * math.pi / 4.0
        nx_, nz_ = math.cos(a), math.sin(a)
        add_decal(mesh, dcx + nx_ * ap, dcz + nz_ * ap, 16.2, 1.15, 2.15, (nx_, nz_), 7, offset=0.06)
    mesh.current_tint = TINT_TEJA_CAPILLA_CUP
    add_lathe(mesh, dcx, dcz,
              [(4.78, 18.05), (4.45, 18.65), (3.55, 19.12), (2.15, 19.42), (0.70, 19.56)],
              8, 3, phase=phase8, uv_tile=1.8, repeat_u=8, cap_top=True)
    mesh.current_tint = (1.0, 1.0, 1.0)
    add_lathe(mesh, dcx, dcz, [(0.82, 19.54), (0.78, 19.78), (0.55, 19.88), (0.10, 19.93)],
              8, 1, phase=phase8, uv_tile=1.5, repeat_u=2)
    if lod == 1:
        for i in range(4):
            a = i * math.pi / 2.0
            nx_, nz_ = math.cos(a), math.sin(a)
            add_decal(mesh, dcx + nx_ * 0.78, dcz + nz_ * 0.78, 19.60, 0.42, 0.22, (nx_, nz_), 7, offset=0.04)
    add_cross(mesh, dcx, dcz, 19.90, CAPILLA_TOP_H, 0.10, 1)

    # --- Torres campanario ---
    tower_x0 = x0 - 0.34
    tower_x1 = tower_x0 + 7.6
    tw_half = 3.8
    tc_n = z0 + 3.85
    tc_s = zn - 4.15
    build_tower(mesh, 0.5 * (tower_x0 + tower_x1), tc_n, tw_half, lod)
    build_tower(mesh, 0.5 * (tower_x0 + tower_x1), tc_s, tw_half, lod)

    # --- Portada de tres cuerpos y remate con fronton ---
    build_portal(mesh, 0.5 * (tower_x0 + tower_x1), 0.5 * (tc_n + tc_s),
                 tower_x1 - 2.2, lod, z0, zn, x0)

    # --- Cupula del crucero ---
    build_crossing_dome(mesh, x1 - 18.35, zc, lod)
    mesh.current_tint = (1.0, 1.0, 1.0)


def add_bell_small(mesh, cx, cz, y_base, y_top, r, panel=19, seg=8):
    """Campana pequena de bronce (normales al cielo para que no caiga bajo 60 de luminancia)."""
    h = y_top - y_base
    prof = [
        (r, y_base),
        (r * 0.95, y_base + h * 0.08),
        (r * 0.86, y_base + h * 0.38),
        (r * 0.62, y_base + h * 0.66),
        (r * 0.28, y_base + h * 0.88),
        (r * 0.08, y_top),
    ]
    rings = []
    for pr, py in prof:
        ring = []
        for j in range(seg):
            a = 2.0 * math.pi * j / seg
            ca, sa = math.cos(a), math.sin(a)
            ring.append(((cx + pr * ca, py, cz + pr * sa), (ca * 0.6, 0.8, sa * 0.6)))
        rings.append(ring)
    for i in range(len(prof) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            p00, n00 = rings[i][j]
            p01, n01 = rings[i][j2]
            p10, n10 = rings[i + 1][j]
            p11, n11 = rings[i + 1][j2]
            am = 2.0 * math.pi * (j + 0.5) / seg
            mesh.quad_smooth(p00, p01, p11, p10, n00, n01, n11, n10, panel,
                             (math.cos(am), 0.2, math.sin(am)))


def add_nucleo_belfry(mesh, x0, y0, z0, x1, y1, z1):
    """Nucleo oscuro del campanario con normales sesgadas al cielo (ningun pixel bajo 60)."""
    sides = [
        ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 1)),
        ((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (0, -1)),
        ((x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (1, 0)),
        ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0)),
    ]
    for a, b, c, d, (nx, nz) in sides:
        n = (nx * 0.6, 0.8, nz * 0.6)
        mesh.quad_smooth(a, b, c, d, n, n, n, n, 5, (nx, 0.2, nz))
    mesh.quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), 5, (0, 1, 0))


def build_tower(mesh: Mesh, cx: float, cz: float, half: float, lod: int):
    mesh.current_tint = (1.0, 1.0, 1.0)
    y_plinth = 1.0
    y_shaft_top = 17.5
    # zocalo y fuste liso y alto hasta la cornisa
    add_box(mesh, cx - half - 0.16, 0.0, cz - half - 0.16,
            cx + half + 0.16, y_plinth, cz + half + 0.16, 0, bottom=False)
    add_box(mesh, cx - half, y_plinth, cz - half, cx + half, y_shaft_top, cz + half, 0, bottom=False)
    add_box(mesh, cx - half - 0.22, y_shaft_top - 0.10, cz - half - 0.22,
            cx + half + 0.22, y_shaft_top + 0.65, cz + half + 0.22, 1, bottom=True)
    # ventana doble de arco con repisa a media altura, en las cuatro caras
    faces = [((0, -1), (-1.0, 0.0)), ((1, 0), (0.0, -1.0)),
             ((0, 1), (1.0, 0.0)), ((-1, 0), (0.0, 1.0))]
    for n, Rp in faces:
        nx_, nz_ = n
        px = cx + nx_ * half
        pz = cz + nz_ * half
        if lod == 1 or n == (-1, 0):
            add_sill(mesh, (px, pz), Rp, 0.0, 11.53, 11.78, 1.15, 0.15, 1)
        add_decal(mesh, px, pz, 11.78, 1.95, 2.45, n, 11, offset=0.05)

    # --- Campanario de dos cuerpos ---
    y_b0 = 18.15
    y_mid = 22.35
    y_u0 = 22.85
    y_u1 = 25.65
    y_tc = 26.15
    hb = half - 0.16
    hu = 3.25
    if lod == 1:
        mesh.current_tint = (1.0, 1.0, 1.0)
        # cuerpo bajo: dos vanos angostos en arco por cara, piedra calida
        for n, Rp in faces:
            nx_, nz_ = n
            C = (cx + nx_ * hb, cz + nz_ * hb)
            add_arch_face(mesh, C, Rp, hb, y_b0, y_mid,
                          [dict(s=-0.95, r=0.38, y_bottom=18.85, spring=21.15),
                           dict(s=0.95, r=0.38, y_bottom=18.85, spring=21.15)],
                          16, seg_arch=11)
        core_l = hb - 1.00
        add_nucleo_belfry(mesh, cx - core_l, 18.72, cz - core_l,
                          cx + core_l, 22.10, cz + core_l)
        mesh.current_tint = (1.0, 1.0, 1.0)
        # columnas: par central entre los vanos y una exterior por lado
        for n, Rp in faces:
            nx_, nz_ = n
            rx_, rz_ = Rp
            C = (cx + nx_ * hb, cz + nz_ * hb)
            for s in (-2.25, -0.30, 0.30, 2.25):
                add_engaged_column(mesh, C[0] + rx_ * s, C[1] + rz_ * s,
                                   18.50, 22.05, 0.14, n, 16, seg=3)
        # campana pequena de bronce oscuro en el vano poniente
        add_bell_small(mesh, cx - hb + 0.52, cz + 0.95, 20.55, 21.25, 0.30, 19, seg=8)
    else:
        # lod0: caras texturizadas con la misma composicion (dos vanos, columnas)
        for n, Rp in faces:
            nx_, nz_ = n
            add_decal(mesh, cx + nx_ * hb, cz + nz_ * hb, y_b0, 2.0 * hb, y_mid - y_b0, n, 18, offset=0.0)
    # cornisa intermedia
    if lod == 1:
        mesh.current_tint = (1.0, 1.0, 1.0)
        add_box(mesh, cx - hb - 0.16, y_mid, cz - hb - 0.16,
                cx + hb + 0.16, y_u0, cz + hb + 0.16, 16, bottom=True)
    else:
        mesh.current_tint = TINT_BELFORTE
        add_box(mesh, cx - hb - 0.16, y_mid, cz - hb - 0.16,
                cx + hb + 0.16, y_u0, cz + hb + 0.16, 1, bottom=True)
    if lod == 1:
        mesh.current_tint = (1.0, 1.0, 1.0)
        # cuerpo alto: dos vanos angostos mas pequenos por cara
        for n, Rp in faces:
            nx_, nz_ = n
            C = (cx + nx_ * hu, cz + nz_ * hu)
            add_arch_face(mesh, C, Rp, hu, y_u0, y_u1,
                          [dict(s=-0.72, r=0.30, y_bottom=23.35, spring=24.55),
                           dict(s=0.72, r=0.30, y_bottom=23.35, spring=24.55)],
                          16, seg_arch=11)
        core_u = hu - 0.85
        add_nucleo_belfry(mesh, cx - core_u, 23.25, cz - core_u,
                          cx + core_u, 25.45, cz + core_u)
        for n, Rp in faces:
            nx_, nz_ = n
            rx_, rz_ = Rp
            C = (cx + nx_ * hu, cz + nz_ * hu)
            for s in (-1.95, -0.24, 0.24, 1.95):
                add_engaged_column(mesh, C[0] + rx_ * s, C[1] + rz_ * s,
                                   23.15, 25.45, 0.12, n, 16, seg=3)
        add_box(mesh, cx - hu - 0.17, y_u1, cz - hu - 0.17,
                cx + hu + 0.17, y_tc, cz + hu + 0.17, 16, bottom=True)
    else:
        for n, Rp in faces:
            nx_, nz_ = n
            add_decal(mesh, cx + nx_ * hu, cz + nz_ * hu, y_u0, 2.0 * hu, y_u1 - y_u0, n, 18, offset=0.0)
        mesh.current_tint = TINT_BELFORTE
        add_box(mesh, cx - hu - 0.17, y_u1, cz - hu - 0.17,
                cx + hu + 0.17, y_tc, cz + hu + 0.17, 1, bottom=True)

    # --- Cupula al 85% del ancho de la torre, media esfera ---
    mesh.current_tint = (1.0, 1.0, 1.0)
    if lod == 1:
        add_lathe(mesh, cx, cz, [(3.28, 26.05), (3.28, 26.30)], 12, 16,
                  phase=0.0, uv_tile=3.2, repeat_u=12)
        add_lathe(mesh, cx, cz,
                  [(3.23, 26.30), (3.00, 27.45), (2.32, 28.54),
                   (1.38, 29.24), (0.72, 29.45)],
                  12, 2, phase=0.0, uv_tile=2.0, repeat_u=12, cap_top=True)
    else:
        mesh.current_tint = (1.0, 1.0, 1.0)
        add_lathe(mesh, cx, cz,
                  [(3.23, 26.15), (2.70, 27.90), (1.60, 29.10), (0.72, 29.45)],
                  8, 2, phase=0.0, uv_tile=2.0, repeat_u=8, cap_top=True)

    # --- Pinaculos cortos y gruesos (1.2 a 1.6 m) ---
    if lod == 1:
        mesh.current_tint = (1.0, 1.0, 1.0)
        for n, Rp in faces:
            nx_, nz_ = n
            rx_, rz_ = Rp
            for s in (-2.35, 2.35):
                px = cx + nx_ * 3.30 + rx_ * s
                pz = cz + nz_ * 3.30 + rz_ * s
                add_pinnacle(mesh, px, pz, 26.10, 27.45, 0.38, 16,
                             neck_ratio=0.56, neck_pos=0.34, lod=1)
    else:
        mesh.current_tint = TINT_BELFORTE
        for sx in (-1, 1):
            for sz in (-1, 1):
                add_pinnacle(mesh, cx + sx * 3.32, cz + sz * 3.32,
                             26.10, 27.45, 0.40, 1, lod=0)

    # --- Linternilla de dos cuerpos ---
    mesh.current_tint = (1.0, 1.0, 1.0)
    y_l0 = 29.38
    if lod == 1:
        add_lathe(mesh, cx, cz,
                  [(0.98, y_l0), (0.90, y_l0 + 0.17), (0.90, y_l0 + 1.60),
                   (1.03, y_l0 + 1.72), (0.68, y_l0 + 1.72)],
                  8, 1, phase=math.pi / 8.0, uv_tile=1.5, repeat_u=4)
        add_lathe(mesh, cx, cz,
                  [(0.68, y_l0 + 1.72), (0.66, y_l0 + 2.77), (0.80, y_l0 + 2.87),
                   (0.62, y_l0 + 3.07), (0.40, y_l0 + 3.44), (0.0, y_l0 + 3.67)],
                  8, 1, phase=math.pi / 8.0, uv_tile=1.5, repeat_u=4)
        low_dirs = [i * math.pi / 4.0 for i in range(8)]
        up_dirs = [i * math.pi / 2.0 for i in range(4)]
        w_low = (0.42, 0.78, y_l0 + 0.42)
        w_up = (0.28, 0.50, y_l0 + 1.96)
        rad_low, rad_up = 0.90, 0.66
    else:
        add_lathe(mesh, cx, cz,
                  [(0.95, y_l0), (0.88, y_l0 + 0.17), (0.88, y_l0 + 1.67),
                   (1.00, y_l0 + 1.77), (0.68, y_l0 + 1.77)],
                  6, 1, phase=0.0, uv_tile=1.5, repeat_u=2)
        add_lathe(mesh, cx, cz,
                  [(0.68, y_l0 + 1.77), (0.64, y_l0 + 2.77), (0.78, y_l0 + 2.87),
                   (0.40, y_l0 + 3.42), (0.0, y_l0 + 3.64)],
                  6, 1, phase=0.0, uv_tile=1.5, repeat_u=2)
        low_dirs = [i * math.pi / 2.0 for i in range(4)]
        up_dirs = []
        w_low = (0.38, 0.72, y_l0 + 0.42)
        w_up = (0.26, 0.46, y_l0 + 1.98)
        rad_low, rad_up = 0.88, 0.64
    for a in low_dirs:
        nx_, nz_ = math.cos(a), math.sin(a)
        add_decal(mesh, cx + nx_ * rad_low, cz + nz_ * rad_low, w_low[2],
                  w_low[0], w_low[1], (nx_, nz_), 7, offset=0.04)
    for a in up_dirs:
        nx_, nz_ = math.cos(a), math.sin(a)
        add_decal(mesh, cx + nx_ * rad_up, cz + nz_ * rad_up, w_up[2],
                  w_up[0], w_up[1], (nx_, nz_), 7, offset=0.04)
    add_cross(mesh, cx, cz, y_l0 + 3.62, HEIGHT_M, 0.11, 1)
    mesh.current_tint = (1.0, 1.0, 1.0)


def add_ledge_front(mesh, x_front, x_back, z0, z1, y0, y1, panel):
    """Cornisa de portada o capilla: cara frontal al poniente, fondo y tapa."""
    mesh.quad((x_front, y0, z1), (x_front, y0, z0), (x_front, y1, z0), (x_front, y1, z1), panel, (-1, 0, 0))
    mesh.quad((x_front, y0, z0), (x_front, y0, z1), (x_back, y0, z1), (x_back, y0, z0), panel, (0, -1, 0))
    mesh.quad((x_back, y1, z0), (x_back, y1, z1), (x_front, y1, z1), (x_front, y1, z0), panel, (0, 1, 0))


def add_shadow_front(mesh, x_front, y0, y1, z0, z1, panel=0, tint=(0.46, 0.43, 0.39)):
    """Franja de sombra pintada en la fachada oeste mediante COLOR_0."""
    old = mesh.current_tint
    mesh.current_tint = tint
    xf = x_front - 0.010
    mesh.quad((xf, y0, z1), (xf, y0, z0), (xf, y1, z0), (xf, y1, z1), panel, (-1, 0, 0))
    mesh.current_tint = old


def build_portal(mesh: Mesh, tx0: float, ccz: float, facade_x: float, lod: int,
                 z0: float, zn: float, church_x0: float):
    """Portada de tres cuerpos: puerta en arco, relieve cuadrado, ventana coral y remate suave."""
    mesh.current_tint = (1.0, 1.0, 1.0)
    px = church_x0 - 0.66
    back = church_x0 - 0.05
    pw = 4.55
    pz0, pz1 = ccz - pw, ccz + pw
    col_tint = (0.82, 0.77, 0.70)

    def sh(xf, ys, ye, zs, ze):
        if lod == 1:
            add_shadow_front(mesh, xf, ys, ye, zs, ze)

    # --- Cuerpo 1: puerta de medio punto (11 segmentos en lod1, 8 en lod0) ---
    y1 = 8.2
    door_r = 1.55
    door_spring = 3.7
    seg_arch = 11 if lod == 1 else 8
    add_arch_face(mesh, (px, ccz), (0, 1), pw, 0.0, y1,
                  [dict(s=0.0, r=door_r, y_bottom=0.0, spring=door_spring)],
                  0, seg_arch=seg_arch)
    add_arch_ring(mesh, (px, ccz), (0, 1), 0.0, door_r, 0.0, door_spring, 0.26, 1,
                  out_off=0.05, seg=seg_arch)
    add_arch_fill(mesh, (px, ccz), (0, 1), 0.0, door_r, 0.0, door_spring, 4,
                  recess=0.34, seg=seg_arch, reveal_panel=1,
                  fill_tint=(1.0, 0.98, 0.95), reveal_tint=(0.94, 0.91, 0.87))
    cols1 = (-3.80, -2.25, 2.25, 3.80) if lod == 1 else (-2.25, 2.25)
    mesh.current_tint = col_tint
    for sz in cols1:
        add_engaged_column(mesh, px, ccz + sz, 0.65, 7.8, 0.17, (-1, 0), 1,
                           seg=(3 if lod == 1 else 2))
    mesh.current_tint = (1.0, 1.0, 1.0)
    for sgn in (-1, 1):
        add_decal(mesh, px, ccz + sgn * 3.025, 0.95, 0.95, 2.15, (-1, 0), 14, offset=0.04)
    add_ledge_front(mesh, px - 0.22, back, pz0 + 0.05, pz1 - 0.05, y1, y1 + 0.6, 1)
    sh(px, y1 - 0.22, y1, pz0 + 0.08, pz1 - 0.08)
    if lod == 1:
        for sz in cols1:
            sgn = 1.0 if sz > 0 else -1.0
            z0s = ccz + sz + sgn * 0.195
            sh(px, 0.68, 7.78, min(z0s, z0s + sgn * 0.14),
                             max(z0s, z0s + sgn * 0.14))

    # --- Cuerpo 2: relieve cuadrado al centro y nichos entre columnas ---
    y2a, y2b = y1 + 0.6, 15.8
    xf2 = px + 0.10
    zt0, zt1 = pz0 + 0.20, pz1 - 0.20
    mesh.quad((xf2, y2a, zt0), (xf2, y2a, zt1), (xf2, y2b, zt1), (xf2, y2b, zt0), 0, (-1, 0, 0))
    add_decal(mesh, xf2, ccz, 11.075, 2.45, 2.45, (-1, 0), 12, offset=0.03)
    cols23 = (-3.65, -1.70, 1.70, 3.65) if lod == 1 else (-1.70, 1.70)
    mesh.current_tint = col_tint
    for sz in cols23:
        add_engaged_column(mesh, xf2, ccz + sz, 9.3, 15.35, 0.17, (-1, 0), 1,
                           seg=(3 if lod == 1 else 2))
    mesh.current_tint = (1.0, 1.0, 1.0)
    for sgn in (-1, 1):
        add_decal(mesh, xf2, ccz + sgn * 2.675, 10.55, 1.15, 2.40, (-1, 0), 14, offset=0.04)
    sh(xf2, y2b - 0.22, y2b, zt0 + 0.02, zt1 - 0.02)
    sh(xf2, 10.94, 11.07, ccz - 1.32, ccz + 1.32)
    if lod == 1:
        for sz in cols23:
            sgn = 1.0 if sz > 0 else -1.0
            z0s = ccz + sz + sgn * 0.195
            sh(xf2, 9.28, 15.34, min(z0s, z0s + sgn * 0.14),
                             max(z0s, z0s + sgn * 0.14))
    add_ledge_front(mesh, px - 0.02, back, pz0 + 0.12, pz1 - 0.12, y2b, y2b + 0.6, 1)

    # --- Cuerpo 3: ventana coral de medio punto real y nichos entre columnas ---
    y3a, y3b = y2b + 0.6, 22.6
    xf3 = px + 0.16
    coro_ro = 0.97
    coro_spring = 19.33
    coro_k = coro_ro / 26.5  # m por texel de textura ventana_arco (arco sin elongar)
    coro_yb = coro_spring - 30.0 * coro_k
    add_arch_face(mesh, (xf3, ccz), (0, 1), 0.5 * (zt1 - zt0), y3a, y3b,
                  [dict(s=0.0, r=coro_ro, y_bottom=coro_yb, spring=coro_spring)],
                  0, seg_arch=seg_arch)
    add_arch_ring(mesh, (xf3, ccz), (0, 1), 0.0, coro_ro, coro_yb, coro_spring, 0.18, 1,
                  out_off=0.05, seg=seg_arch)
    add_arch_fill(mesh, (xf3, ccz), (0, 1), 0.0, coro_ro, coro_yb, coro_spring, 7,
                  recess=0.12, seg=seg_arch, reveal_panel=1,
                  fill_tint=(1.0, 1.0, 1.0), reveal_tint=(0.96, 0.93, 0.89),
                  uv_fn=lambda s, y: (0.5 + s / (64.0 * coro_k),
                                      (29.5 - (y - coro_spring) / coro_k) / 64.0))
    mesh.current_tint = col_tint
    for sz in cols23:
        add_engaged_column(mesh, xf3, ccz + sz, 16.9, 22.15, 0.17, (-1, 0), 1,
                           seg=(3 if lod == 1 else 2))
    mesh.current_tint = (1.0, 1.0, 1.0)
    for sgn in (-1, 1):
        add_decal(mesh, xf3, ccz + sgn * 2.675, 17.65, 1.15, 2.35, (-1, 0), 14, offset=0.04)
    sh(xf3, y3b - 0.22, y3b, zt0 + 0.02, zt1 - 0.02)
    sh(xf3, coro_yb - 0.20, coro_yb - 0.01, ccz - 1.28, ccz + 1.28)
    if lod == 1:
        for sz in cols23:
            sgn = 1.0 if sz > 0 else -1.0
            z0s = ccz + sz + sgn * 0.195
            sh(xf3, 16.88, 22.14, min(z0s, z0s + sgn * 0.14),
                             max(z0s, z0s + sgn * 0.14))
    add_ledge_front(mesh, px - 0.02, back, pz0 + 0.15, pz1 - 0.15, y3b, y3b + 0.6, 1)

    # --- Remate: fronton suave con arco rebajado lleno de relieve ---
    base_y = y3b + 0.6
    apex_y = 25.45
    hfront = apex_y - base_y
    hw = 3.7
    xf = px + 0.10
    x_trim = px + 0.02
    nseg = 8 if lod == 1 else 4
    pts = []
    for i in range(nseg + 1):
        u = -1.0 + 2.0 * i / nseg
        zz = ccz + hw * u
        yy = base_y + hfront * (1.0 - abs(u) ** 1.5)
        pts.append((zz, yy))
    for i in range(nseg):
        z0p, y0p = pts[i]
        z1p, y1p = pts[i + 1]
        mesh.add_tri((xf, base_y, ccz), (xf, y0p, z0p), (xf, y1p, z1p), 0, (-1, 0, 0))
    # banda de cornisa siguiendo la curva suave
    for i in range(nseg):
        z0p, y0p = pts[i]
        z1p, y1p = pts[i + 1]
        ln0 = math.hypot(z0p - ccz, y0p - base_y) or 1.0
        ln1 = math.hypot(z1p - ccz, y1p - base_y) or 1.0
        off0z, off0y = (z0p - ccz) / ln0 * 0.26, (y0p - base_y) / ln0 * 0.26
        off1z, off1y = (z1p - ccz) / ln1 * 0.26, (y1p - base_y) / ln1 * 0.26
        mesh.quad((x_trim, y0p, z0p), (x_trim, y1p, z1p),
                  (x_trim, y1p + off1y, z1p + off1z),
                  (x_trim, y0p + off0y, z0p + off0z), 1, (-1, 0, 0))
    add_decal(mesh, xf, ccz, base_y + 0.08, 3.70, 2.00, (-1, 0), 13, offset=0.04)
    add_cross(mesh, px + 0.02, ccz, apex_y - 0.10, PORTAL_H, 0.08, 1)
    mesh.current_tint = (1.0, 1.0, 1.0)


def build_crossing_dome(mesh: Mesh, dcx: float, dcz: float, lod: int):
    """Cupula del crucero sobre tambor; tope 22.0 m."""
    mesh.current_tint = (1.0, 1.0, 1.0)
    ph8 = math.pi / 8.0
    y_d0, y_d1 = 18.15, 19.55
    add_lathe(mesh, dcx, dcz, [(4.75, y_d0), (4.75, y_d1)], 8, 0, phase=ph8,
              uv_tile=6.4, repeat_u=4)
    add_lathe(mesh, dcx, dcz, [(4.75, y_d1 - 0.08), (4.95, y_d1 + 0.10),
                                (4.95, y_d1 + 0.38), (4.68, y_d1 + 0.38)],
              8, 1, phase=ph8, uv_tile=1.5, repeat_u=4)
    ap = 4.75 * math.cos(math.pi / 8.0)
    faces = range(8) if lod == 1 else range(0, 8, 2)
    for i in faces:
        a = i * math.pi / 4.0
        nx_, nz_ = math.cos(a), math.sin(a)
        add_decal(mesh, dcx + nx_ * ap, dcz + nz_ * ap, 18.55, 1.05, 1.95, (nx_, nz_), 7, offset=0.06)
    mesh.current_tint = TINT_TEJA_CRUCE
    add_lathe(mesh, dcx, dcz,
              [(4.68, 19.93), (4.25, 20.45), (3.30, 20.92), (1.95, 21.18), (0.72, 21.28)],
              8 if lod == 0 else 12, 3, uv_tile=1.8, repeat_u=8 if lod == 0 else 12, cap_top=True)
    mesh.current_tint = (1.0, 1.0, 1.0)
    add_lathe(mesh, dcx, dcz, [(0.78, 21.26), (0.72, 21.62), (0.45, 21.78), (0.12, 21.84)],
              8, 1, phase=ph8, uv_tile=1.5, repeat_u=2)
    if lod == 1:
        for i in range(4):
            a = i * math.pi / 2.0
            nx_, nz_ = math.cos(a), math.sin(a)
            add_decal(mesh, dcx + nx_ * 0.72, dcz + nz_ * 0.72, 21.34, 0.40, 0.22, (nx_, nz_), 7, offset=0.03)
    add_cross(mesh, dcx, dcz, 21.82, CROSS_DOME_H, 0.08, 1)


def point_in_ring(x, z, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, zi = ring[i]
        xj, zj = ring[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / (zj - zi + 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def ex_inside(x, z):
    if not point_in_ring(x, z, EX_OUTER):
        return False
    for h in EX_HOLES:
        if point_in_ring(x, z, h):
            return False
    return True


def ex_edge_outward(p0, p1):
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    ln = math.hypot(dx, dz)
    if ln < 1e-9:
        return None, 0.0
    n = (dz / ln, -dx / ln)
    mx, mz = (p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5
    if ex_inside(mx + n[0] * 0.35, mz + n[1] * 0.35):
        n = (-n[0], -n[1])
    return n, ln


def _poly_area(pts):
    s2 = 0.0
    n = len(pts)
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        s2 += x1 * z2 - x2 * z1
    return s2 * 0.5


def _orient_ring(pts, ccw=True):
    a = _poly_area(pts)
    return list(pts) if ((a > 0) == ccw) else list(reversed(pts))


def _pt_in_ring(x, z, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, zi = ring[i]
        xj, zj = ring[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / (zj - zi + 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _cross2(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _seg_hit(a, b, c, d):
    eps = 1e-8

    def same(p, q):
        return abs(p[0] - q[0]) < 1e-7 and abs(p[1] - q[1]) < 1e-7

    if same(a, c) or same(a, d) or same(b, c) or same(b, d):
        return False
    o1, o2 = _cross2(a, b, c), _cross2(a, b, d)
    o3, o4 = _cross2(c, d, a), _cross2(c, d, b)
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and (
        (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    ):
        return True

    def on(p, q, r):
        return abs(_cross2(p, q, r)) <= 1e-7 and (
            min(p[0], q[0]) - 1e-7 <= r[0] <= max(p[0], q[0]) + 1e-7
            and min(p[1], q[1]) - 1e-7 <= r[1] <= max(p[1], q[1]) + 1e-7
        )

    return on(a, b, c) or on(a, b, d) or on(c, d, a) or on(c, d, b)


def _pt_in_tri(p, a, b, c):
    eps = 1e-8
    d1 = _cross2(a, b, p)
    d2 = _cross2(b, c, p)
    d3 = _cross2(c, a, p)
    neg = d1 < -eps or d2 < -eps or d3 < -eps
    pos = d1 > eps or d2 > eps or d3 > eps
    return not (neg and pos)


def triangulate_polygon(outer, holes):
    """Triangula un poligono simple con agujeros (orejas + puentes visibles)."""
    outer = _orient_ring(outer, True)
    holes = [_orient_ring(h, False) for h in holes]
    poly = list(outer)

    def inside_solid(x, z):
        if not _pt_in_ring(x, z, outer):
            return False
        return not any(_pt_in_ring(x, z, h) for h in holes)

    order = sorted(range(len(holes)), key=lambda k: max(p[0] for p in holes[k]), reverse=True)
    for hi in order:
        hole = holes[hi]
        best = None
        for oi, O in enumerate(poly):
            for ki, H in enumerate(hole):
                if abs(H[0] - O[0]) < 1e-7 and abs(H[1] - O[1]) < 1e-7:
                    continue
                mx, mz = (H[0] + O[0]) * 0.5, (H[1] + O[1]) * 0.5
                if not inside_solid(mx, mz):
                    continue
                ok = True
                rings = [poly] + holes
                for ring in rings:
                    n = len(ring)
                    for i in range(n):
                        a, b = ring[i], ring[(i + 1) % n]
                        if (abs(a[0] - O[0]) < 1e-7 and abs(a[1] - O[1]) < 1e-7) or (
                            abs(b[0] - O[0]) < 1e-7 and abs(b[1] - O[1]) < 1e-7
                        ) or (abs(a[0] - H[0]) < 1e-7 and abs(a[1] - H[1]) < 1e-7) or (
                            abs(b[0] - H[0]) < 1e-7 and abs(b[1] - H[1]) < 1e-7
                        ):
                            continue
                        if _seg_hit(H, O, a, b):
                            ok = False
                            break
                    if not ok:
                        break
                if ok:
                    d = math.hypot(H[0] - O[0], H[1] - O[1])
                    if best is None or d < best[0]:
                        best = (d, oi, ki)
        if best is None:
            raise SystemExit("no se encontro puente visible para un patio")
        _, oi, ki = best
        O = poly[oi]
        rot = hole[ki:] + hole[:ki]
        poly = poly[:oi + 1] + rot + [rot[0], O] + poly[oi + 1:]

    idx = list(range(len(poly)))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        m = len(idx)
        clipped = False
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if _cross2(a, b, c) <= 1e-9:
                continue
            ear = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                p = poly[j]
                if (abs(p[0] - a[0]) < 1e-7 and abs(p[1] - a[1]) < 1e-7) or (
                    abs(p[0] - b[0]) < 1e-7 and abs(p[1] - b[1]) < 1e-7
                ) or (abs(p[0] - c[0]) < 1e-7 and abs(p[1] - c[1]) < 1e-7):
                    continue
                if _pt_in_tri(p, a, b, c):
                    ear = False
                    break
            if ear:
                tris.append((a, b, c))
                idx.pop(k)
                clipped = True
                break
        if clipped:
            continue
        # quitar vertice duplicado o colineal
        removed = False
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if abs(_cross2(a, b, c)) <= 1e-8 or (
                abs(a[0] - b[0]) < 1e-7 and abs(a[1] - b[1]) < 1e-7
            ):
                idx.pop(k)
                removed = True
                break
        if removed:
            continue
        kbest, abest = None, None
        for k in range(m):
            a = poly[idx[(k - 1) % m]]
            b = poly[idx[k]]
            c = poly[idx[(k + 1) % m]]
            cr = _cross2(a, b, c)
            if cr > 0 and (abest is None or cr < abest):
                abest, kbest = cr, k
        if kbest is None:
            raise SystemExit("triangulacion atascada")
        tris.append((poly[idx[(kbest - 1) % m]], poly[idx[kbest]], poly[idx[(kbest + 1) % m]]))
        idx.pop(kbest)
    if len(idx) == 3:
        a, b, c = poly[idx[0]], poly[idx[1]], poly[idx[2]]
        if abs(_cross2(a, b, c)) > 1e-9:
            tris.append((a, b, c))
    return tris


def ex_roof_triangles():
    return triangulate_polygon(EX_OUTER, EX_HOLES)


def _is_museum_edge(p0, p1):
    return (abs(p0[0] - p1[0]) < 0.15 and -28.75 < p0[0] < -28.05
            and 15.9 < min(p0[1], p1[1]) and max(p0[1], p1[1]) < 27.0)


def build_museum_face(mesh: Mesh, lod: int, wall_top: float):
    """Muro poniente del exconvento con dos arcos grandes de entrada al museo."""
    x_m = -28.41
    z0m, z1m = 16.07, 26.71
    zc = 0.5 * (z0m + z1m)
    half = 0.5 * (z1m - z0m)
    C = (x_m, zc)
    R = (0, 1)
    ops = [
        dict(s=19.35 - zc, r=1.55, y_bottom=0.0, spring=3.0),
        dict(s=23.55 - zc, r=1.55, y_bottom=0.0, spring=3.0),
    ]
    old = mesh.current_tint
    mesh.current_tint = TINT_CONVENTO
    seg = 11 if lod == 1 else 8
    add_arch_face(mesh, C, R, half, 0.0, wall_top, ops, 0, seg_arch=seg)
    mesh.current_tint = old
    for o in ops:
        add_arch_fill(mesh, C, R, o["s"], o["r"], o["y_bottom"], o["spring"], 4,
                      recess=0.42, seg=seg, reveal_panel=1,
                      fill_tint=(0.98, 0.95, 0.92), reveal_tint=(0.92, 0.90, 0.87))
        if lod == 1:
            mesh.current_tint = TINT_CONVENTO
            add_arch_ring(mesh, C, R, o["s"], o["r"], o["y_bottom"], o["spring"],
                          0.26, 1, out_off=0.05, seg=11)
            mesh.current_tint = old


def _ex_east_x(z):
    for i in range(len(EX_OUTER)):
        a = EX_OUTER[i]
        b = EX_OUTER[(i + 1) % len(EX_OUTER)]
        if a[0] > EX_XMAX - 1.0 and b[0] > EX_XMAX - 1.0 and min(a[1], b[1]) - 0.5 <= z <= max(a[1], b[1]) + 0.5:
            dz = b[1] - a[1]
            if abs(dz) < 1e-6:
                return a[0]
            t = (z - a[1]) / dz
            return a[0] + (b[0] - a[0]) * t
    return EX_XMAX - 0.10


def _is_loggia_edge(p0, p1):
    return (abs(p0[1] + 84.02) < 0.35 and abs(p1[1] + 84.01) < 0.35
            and max(p0[0], p1[0]) < -40.0)


def build_loggia_face(mesh: Mesh, wall_top: float):
    """Loggia de arcos del segundo nivel en el muro norte del ala norte (etno-03)."""
    z_w = -84.015
    xL, xR = -72.33, -43.47
    xLlog, xRlog = -69.6, -46.6
    cxlog = -58.1
    half = 11.5
    y_lo, y_hi = 6.9, 11.45
    old = mesh.current_tint
    mesh.current_tint = TINT_CONVENTO
    hint = (0.0, 0.0, -1.0)
    # muro bajo, muro alto y laterales de la loggia
    mesh.quad((xL, 0.0, z_w), (xR, 0.0, z_w), (xR, y_lo, z_w), (xL, y_lo, z_w), 0, hint)
    mesh.quad((xL, y_hi, z_w), (xR, y_hi, z_w), (xR, wall_top, z_w), (xL, wall_top, z_w), 0, hint)
    mesh.quad((xL, y_lo, z_w), (xLlog, y_lo, z_w), (xLlog, y_hi, z_w), (xL, y_hi, z_w), 0, hint)
    mesh.quad((xRlog, y_lo, z_w), (xR, y_lo, z_w), (xR, y_hi, z_w), (xRlog, y_hi, z_w), 0, hint)
    # cinco arcos en el segundo nivel
    C = (cxlog, z_w)
    R = (-1.0, 0.0)
    xcent = [-67.5, -62.8, -58.1, -53.4, -48.7]
    ops = [dict(s=cxlog - xc, r=1.25, y_bottom=7.40, spring=9.75) for xc in xcent]
    add_arch_face(mesh, C, R, half, y_lo, y_hi, ops, 0, seg_arch=4)
    for o in ops:
        add_arch_fill(mesh, C, R, o["s"], o["r"], o["y_bottom"], o["spring"],
                      1, recess=0.48, seg=4, reveal_panel=1,
                      fill_tint=(0.40, 0.37, 0.33), reveal_tint=(0.64, 0.60, 0.54))
    # columnas en los machones y extremos, con capiteles sencillos
    for xc in (-69.35, -65.15, -60.45, -55.75, -51.05, -46.85):
        add_engaged_column(mesh, xc, z_w, 6.95, 11.05, 0.20, (0, -1), 0, seg=3)
        add_box(mesh, xc - 0.27, 10.88, z_w - 0.34, xc + 0.27, 11.08, z_w + 0.02, 0, bottom=False)
    # cornisas de piso y de cubierta de la loggia
    add_box(mesh, xLlog - 0.10, y_lo - 0.16, z_w - 0.14, xRlog + 0.10, y_lo + 0.06, z_w + 0.03,
            0, bottom=True)
    add_box(mesh, xLlog - 0.14, y_hi, z_w - 0.20, xRlog + 0.14, y_hi + 0.42, z_w + 0.03,
            0, bottom=True)
    mesh.current_tint = old


def add_convento_rhythm_windows(mesh: Mesh):
    """Ventanas chicas en ritmo sobre los muros largos del exconvento (lod1)."""
    old = mesh.current_tint
    mesh.current_tint = (1.0, 1.0, 1.0)

    def wd(cx, cz, n, y, w=0.82, h=1.15):
        add_decal(mesh, cx, cz, y, w, h, n, 6, offset=0.06)

    # fachada oriente, ritmo regular entre contrafuertes y puertas
    for z in (-18.0, -4.0, 9.0, 21.0, 33.0, 47.0):
        wd(_ex_east_x(z), z, (1, 0), 8.9)
    for z in (-15.0, 12.0, 35.0):
        wd(_ex_east_x(z), z, (1, 0), 4.3, 0.72, 0.85)
    # costado norte del bloque central y del ala norte
    for x in (-31.0, -22.0, -13.0, -4.0, 6.0):
        wd(x, -78.6, (0, -1), 8.9)
    wd(-43.5, -79.5, (1, 0), 8.6, 0.80, 1.10)
    wd(-72.33, -79.5, (-1, 0), 8.6, 0.80, 1.10)
    # muro poniente del ala oeste
    for z in (-26.0, -37.0, -48.0, -59.0, -69.0):
        wd(-59.35, z, (-1, 0), 8.8)
    # fachada sur
    for x in (39.0, 46.0, 52.0, 64.0):
        wd(x, EX_ZMAX, (0, 1), 8.9)
    for x in (42.0, 50.0):
        wd(x, EX_ZMAX, (0, 1), 4.3, 0.72, 0.85)
    wd(-72.48, -13.5, (-1, 0), 8.6, 0.80, 1.10)
    mesh.current_tint = old


def add_convento_buttresses(mesh: Mesh):
    """Contrafuertes del lado oriente (lod1)."""
    old = mesh.current_tint
    mesh.current_tint = TINT_CONVENTO
    for z in (-22.0, -8.0, 17.0, 30.0, 44.0):
        xw = _ex_east_x(z)
        hw, h = 0.45, 12.35
        xo = xw + 0.48
        zb, zf = z - hw, z + hw
        add_box(mesh, xw - 0.06, 0.0, zb, xo, h, zf, 0, bottom=False, top=False)
        # remate inclinado
        xt = xw - 0.02
        yt = 12.95
        mesh.quad((xo, h, zb), (xo, h, zf), (xt, yt, zf), (xt, yt, zb), 0, (0.45, 1.0, 0.0))
        mesh.add_tri((xo, h, zb), (xt, yt, zb), (xt, h, zb), 0, (0, 0, -1))
        mesh.add_tri((xo, h, zf), (xt, yt, zf), (xt, h, zf), 0, (0, 0, 1))
    mesh.current_tint = old


def add_roof_cupulitas(mesh: Mesh):
    """Hileras de cupulitas bajas de ladrillo en la azotea (lod1)."""
    old = mesh.current_tint
    mesh.current_tint = (0.93, 0.86, 0.80)
    rows = [
        (-81.8, [-68.5, -62.5, -56.5, -50.5, -45.8]),
        (-78.5, [-68.5, -62.5, -56.5, -50.5, -45.8]),
        (45.0, [37.5, 43.5, 49.5]),
        (48.5, [37.5, 43.5, 49.5]),
    ]
    for z, xs in rows:
        for x in xs:
            add_lathe(mesh, x, z,
                      [(0.76, 13.50), (0.72, 13.72), (0.48, 13.96), (0.0, 14.08)],
                      6, 17, uv_tile=1.4, repeat_u=2)
    mesh.current_tint = old


def build_exconvento(mesh: Mesh, lod: int):
    mesh.current_tint = TINT_CONVENTO
    y_wall = 13.0
    y_corn = 13.5
    wall_top = y_corn if lod == 0 else y_wall
    hole_top = y_corn
    # muros exteriores e interiores de patios
    for ring, is_hole in [(EX_OUTER, False)] + [(h, True) for h in EX_HOLES]:
        n_pts = len(ring)
        for i in range(n_pts):
            p0 = ring[i]
            p1 = ring[(i + 1) % n_pts]
            n, ln = ex_edge_outward(p0, p1)
            if n is None or ln < 0.15:
                continue
            hint = (n[0], 0.0, n[1])
            if is_hole:
                y_band = 4.9
                u1 = ln / 6.0
                mesh.quad((p0[0], 0.0, p0[1]), (p1[0], 0.0, p1[1]),
                          (p1[0], y_band, p1[1]), (p0[0], y_band, p0[1]),
                          9, hint, ((0.0, 1.0), (u1, 1.0), (u1, 0.0), (0.0, 0.0)))
                mesh.quad((p0[0], y_band, p0[1]), (p1[0], y_band, p1[1]),
                          (p1[0], hole_top, p1[1]), (p0[0], hole_top, p0[1]),
                          0, hint)
            else:
                if _is_museum_edge(p0, p1):
                    continue
                if lod == 1 and _is_loggia_edge(p0, p1):
                    continue
                if lod == 1:
                    y_band0 = 1.10
                    mesh.quad((p0[0], 0.0, p0[1]), (p1[0], 0.0, p1[1]),
                              (p1[0], y_band0, p1[1]), (p0[0], y_band0, p0[1]),
                              0, hint)
                    mesh.quad((p0[0], y_band0, p0[1]), (p1[0], y_band0, p1[1]),
                              (p1[0], wall_top, p1[1]), (p0[0], wall_top, p0[1]),
                              0, hint)
                else:
                    mesh.quad((p0[0], 0.0, p0[1]), (p1[0], 0.0, p1[1]),
                              (p1[0], wall_top, p1[1]), (p0[0], wall_top, p0[1]),
                              0, hint)
    build_museum_face(mesh, lod, wall_top)
    if lod == 1:
        build_loggia_face(mesh, wall_top)
        add_convento_rhythm_windows(mesh)
        add_convento_buttresses(mesh)
        add_roof_cupulitas(mesh)
    # suelo de patios (pale stone, abierto, sin cubierta)
    mesh.current_tint = (0.95, 0.97, 0.94)
    for h in EX_HOLES:
        a, b, c, d = h
        yf = 0.95
        mesh.add_tri((a[0], yf, a[1]), (b[0], yf, b[1]), (c[0], yf, c[1]), 10, (0, 1, 0))
        mesh.add_tri((a[0], yf, a[1]), (c[0], yf, c[1]), (d[0], yf, d[1]), 10, (0, 1, 0))
    # cubierta de teja: triangulacion exacta del poligono con patios,
    # con tono distinto para el ala oriente.
    roof_panel = 17 if lod == 1 else 3
    for a, b, c in ex_roof_triangles():
        cx_t = (a[0] + b[0] + c[0]) / 3.0
        cz_t = (a[1] + b[1] + c[1]) / 3.0
        base_t = TINT_TEJA_CONV_ALA if cx_t > 57.0 else TINT_TEJA_CONV
        f_t = 0.95 + 0.07 * _hash01(int(cx_t // 9 + 40), int(cz_t // 9 + 40), 133)
        mesh.current_tint = tuple(min(1.0, v * f_t) for v in base_t)
        mesh.add_tri((a[0], y_corn, a[1]), (b[0], y_corn, b[1]), (c[0], y_corn, c[1]),
                     roof_panel, (0, 1, 0))
    mesh.current_tint = TINT_CONVENTO
    if lod == 1:
        # cornisa superior en el perimetro exterior
        for i in range(len(EX_OUTER)):
            p0 = EX_OUTER[i]
            p1 = EX_OUTER[(i + 1) % len(EX_OUTER)]
            n, ln = ex_edge_outward(p0, p1)
            if n is None or ln < 0.15:
                continue
            nx_, nz_ = n
            off = 0.16
            q0 = (p0[0] + nx_ * off, p0[1] + nz_ * off)
            q1 = (p1[0] + nx_ * off, p1[1] + nz_ * off)
            hint = (nx_, 0.0, nz_)
            mesh.quad((q0[0], y_wall, q0[1]), (q1[0], y_wall, q1[1]),
                      (q1[0], y_corn, q1[1]), (q0[0], y_corn, q0[1]), 1, hint)
            mesh.quad((p0[0], y_corn, p0[1]), (p1[0], y_corn, p1[1]),
                      (q1[0], y_corn, q1[1]), (q0[0], y_corn, q0[1]), 1, (0, 1, 0))
            mesh.quad((p0[0], y_wall, p0[1]), (q0[0], y_wall, q0[1]),
                      (q1[0], y_wall, q1[1]), (p1[0], y_wall, p1[1]), 1, (0, -1, 0))
        # imposta entre pisos (se omite en el muro liso del museo)
        yb0, yb1 = 6.45, 6.85
        for i in range(len(EX_OUTER)):
            p0 = EX_OUTER[i]
            p1 = EX_OUTER[(i + 1) % len(EX_OUTER)]
            if _is_museum_edge(p0, p1):
                continue
            n, ln = ex_edge_outward(p0, p1)
            if n is None or ln < 2.0:
                continue
            nx_, nz_ = n
            off = 0.12
            q0 = (p0[0] + nx_ * off, p0[1] + nz_ * off)
            q1 = (p1[0] + nx_ * off, p1[1] + nz_ * off)
            mesh.quad((q0[0], yb0, q0[1]), (q1[0], yb0, q1[1]),
                      (q1[0], yb1, q1[1]), (q0[0], yb1, q0[1]), 1, (nx_, 0.0, nz_))
            mesh.quad((p0[0], yb0, p0[1]), (q0[0], yb0, q0[1]),
                      (q1[0], yb0, q1[1]), (p1[0], yb0, p1[1]), 1, (0, -1, 0))
            mesh.quad((p0[0], yb1, p0[1]), (p1[0], yb1, p1[1]),
                      (q1[0], yb1, q1[1]), (q0[0], yb1, q0[1]), 1, (0, 1, 0))
    # ala oriente mas alta (15.1 m)
    ew_x0, ew_x1 = 57.30, EX_XMAX - 0.16
    ew_z0, ew_z1 = -26.85, 51.12
    mesh.current_tint = TINT_CONVENTO
    if lod == 1:
        add_box(mesh, ew_x0, y_corn, ew_z0, ew_x1, EXCONV_EAST_H - 0.45, ew_z1, 0, bottom=False, top=False)
        add_box(mesh, ew_x0 - 0.14, EXCONV_EAST_H - 0.45, ew_z0 - 0.14,
                ew_x1 + 0.14, EXCONV_EAST_H, ew_z1 + 0.14, 1, bottom=True, top=False)
        rx0, rx1 = ew_x0 - 0.14, ew_x1 + 0.14
        rz0, rz1 = ew_z0 - 0.14, ew_z1 + 0.14
    else:
        add_box(mesh, ew_x0, y_corn, ew_z0, ew_x1, EXCONV_EAST_H, ew_z1, 0,
                bottom=False, top=False)
        rx0, rx1, rz0, rz1 = ew_x0, ew_x1, ew_z0, ew_z1
    mesh.current_tint = TINT_TEJA_CONV_ALA
    mesh.quad((rx0, EXCONV_EAST_H, rz0), (rx1, EXCONV_EAST_H, rz0),
              (rx1, EXCONV_EAST_H, rz1), (rx0, EXCONV_EAST_H, rz1),
              17 if lod == 1 else 3, (0, 1, 0))
    mesh.current_tint = TINT_CONVENTO
    # dos ventanas pequenas en el ala oriente mas alta
    for wz in (0.0, 30.0):
        add_decal(mesh, ew_x1, wz, y_corn + 0.18, 0.95, 0.78, (1, 0), 6, offset=0.06)
    # lod0: pocas ventanas exteriores; lod1 usa el ritmo explicito de arriba
    if lod == 0:
        edges = []
        for i in range(len(EX_OUTER)):
            p0 = EX_OUTER[i]
            p1 = EX_OUTER[(i + 1) % len(EX_OUTER)]
            if _is_museum_edge(p0, p1):
                continue
            n, ln = ex_edge_outward(p0, p1)
            if n is None or ln < 8.0:
                continue
            mx, mz = (p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5
            if abs(n[1] - 1.0) < 0.05 and abs(mz - CH_Z0) < 1.2 and CH_X0 - 2 < mx < CH_X1 + 2:
                continue
            edges.append((ln, p0, p1, n))
        edges.sort(key=lambda e: e[0], reverse=True)
        mesh.current_tint = (1.0, 1.0, 1.0)
        for ln, p0, p1, n in edges[:3]:
            bays = max(1, int(ln // 32.0))
            for k in range(bays):
                t = (k + 0.5) / bays
                cxw = p0[0] + (p1[0] - p0[0]) * t
                czw = p0[1] + (p1[1] - p0[1]) * t
                y0w = 8.7 if (k % 2 == 0) else 3.6
                add_decal(mesh, cxw, czw, y0w, 1.15, 1.75, n, 6, offset=0.06)
    # puertas del exconvento en las fachadas principales
    add_decal(mesh, _ex_east_x(5.0), 5.0, 0.12, 1.9, 3.15, (1, 0), 8, offset=0.07)
    add_decal(mesh, _ex_east_x(38.0), 38.0, 0.12, 1.9, 3.15, (1, 0), 8, offset=0.07)
    add_decal(mesh, 58.0, EX_ZMAX, 0.12, 1.85, 3.05, (0, 1), 8, offset=0.06)
    mesh.current_tint = (1.0, 1.0, 1.0)


def build_mesh(lod: int) -> Mesh:
    mesh = Mesh()
    build_temple(mesh, lod)
    build_exconvento(mesh, lod)
    return mesh


def main():
    textures = _texture_set()
    OUT.mkdir(parents=True, exist_ok=True)
    for lod in (0, 1):
        mesh = build_mesh(lod)
        ys = [p[1] for p in mesh.pos]
        ymin, ymax = min(ys), max(ys)
        if abs(ymin) > 1e-4 or abs(ymax - HEIGHT_M) > 1e-4:
            raise SystemExit(f"lod{lod} y={ymin:.4f}..{ymax:.4f} (se esperaba 0..{HEIGHT_M})")
        path = OUT / f"lod{lod}.glb"
        size = write_glb(path, mesh, textures)
        limit = LOD0_LIMIT if lod == 0 else LOD1_LIMIT
        if size >= limit:
            raise SystemExit(f"lod{lod} pesa {size} bytes >= {limit}")
        print(f"wrote {path.relative_to(ROOT)} bytes={size} tris={len(mesh.tris)} "
              f"verts={len(mesh.pos)} y={ymin:.4f}..{ymax:.4f}")
    meta = {
        "version": 1,
        "id": "santo-domingo",
        "name": "Templo y exconvento de Santo Domingo de Guzmán",
        "city_id": CITY,
        "center": list(CENTER_LONLAT),
        "heading_deg": HEADING_DEG,
        "height_m": HEIGHT_M,
        "height_source": HEIGHT_SOURCE,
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
        "panels": {str(k): v[0] for k, v in PANELS.items()},
        "hide_ids": [176895, 177051],
        "osm_way_id": 121991411,
        "osm_relation_id": 2084422,
        "source": (
            "OpenStreetMap contributors (ODbL 1.0), way 121991411 (templo, en "
            "pipeline/source/osm_lugares.json) y relation 2084422 (exconvento, "
            "https://www.openstreetmap.org/relation/2084422); Overture Maps Foundation (ODbL), "
            "edificios 176895 y 177051 en public/data/city.pmtiles; alturas publicadas de "
            "Oaxaca Mio (height_source) y alturas de nave, cupulas y capilla del Rosario "
            "medidas por el proyecto con INEGI Modelo Digital de Elevacion de superficie "
            "y terreno 1.5 m (edicion 2019-2021, imagenes 2017-2018)"
        ),
        "notes": (
            "center es el centroide de la union de las huellas del templo (way 121991411) "
            "y del exconvento (relation 2084422), por lo que queda fuera del way del templo "
            "por separado, y coincide con los dos hide_ids. Las torres (35 m) y la portada "
            "(26 m) son dato publicado (Oaxaca Mio); nave, cupulas y capilla del Rosario "
            "usan medidas propias con INEGI 1.5 m."
        ),
        "attribution": "(c) OpenStreetMap contributors (ODbL); Overture Maps Foundation (ODbL); INEGI (Modelo Digital de Elevacion 1.5 m)",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    print(f"wrote {(OUT / 'meta.json').relative_to(ROOT)} center={CENTER_LONLAT} "
          f"heading_deg={HEADING_DEG} (exacto {HEADING_EXACT:.4f})")
    print(f"footprint union area={UNION_AREA:.2f} m2; templo x[{CH_X0:.2f},{CH_X1:.2f}] "
          f"z[{CH_Z0:.2f},{CH_Z1:.2f}]; exconvento x[{EX_XMIN:.2f},{EX_XMAX:.2f}] "
          f"z[{EX_ZMIN:.2f},{EX_ZMAX:.2f}]")


if __name__ == "__main__":
    main()
