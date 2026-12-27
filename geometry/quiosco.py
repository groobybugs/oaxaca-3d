#!/usr/bin/env python3
"""Quiosco del Zócalo de Oaxaca (modelo propio ligero, sin fotos como textura).

Contrato de hitos (LANDMARKS.md): glTF 2.0 binario, metros, +X este, +Y arriba,
-Z norte, nodo identidad, base en y=0 y punto más alto en y=height_m. Cada
primitiva trae NORMAL unitario y _PANEL escalar entero sin signo. Materiales
metallic-roughness embebidos y dibujados por código (sin texturas de fotos).
Solo biblioteca estándar.

Medido con INEGI 1.5 m (hoja E14D47F3, superficie 889463843740 menos terreno
889463847120): centro del componente central >4 m sobre el Zócalo
[-96.7253456, 17.0605974], máximo 9.44 m sobre el terreno. El componente >2 m
(139.5 m², caja 13.5 x 15.0 m) guía la planta baja ancha (~137 m² con la
escalera), y la huella 173075 de city.pmtiles (57.1 m², 8.74 x 8.66 m) guía el
basamento ochavado superior (8.5 m entre caras).

La reconstrucción sigue las fotos de referencia del quiosco (01, 02, 05, 06, 12,
20, 24, 27) solo para proporciones, partes y color: cúpula central alta de bulbo
alargado con gajos de lámina gris azulada, falda con cuatro medios domos
pequeños alternados con paneles bajos, crestería de hierro, guardamalleta
recortada en el alero, plafón claro, columnas delgadas de hierro con ménsulas
curvas, barandal de hierro y basamento de cantera clara de dos niveles (ancho y
bajo con barandal y escalera con pilares, y encima el del quiosco). Sin adornos
navideños. Los detalles finos son esquema de modelado, no levantamiento.
"""
from __future__ import annotations

import json
import math
import struct
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_ROOT / "public" / "landmarks" / "quiosco"

CENTER_LON, CENTER_LAT = -96.7253456, 17.0605974
HEIGHT_M = 9.44
HIDE_IDS = [173075]
PANELS = {
    0: "basamento_cantera",
    1: "hierro",
    2: "plafon_crema",
    3: "lamina_gris_azul",
    4: "lamina_gris_azul_rib",
    5: "piso_madera",
}
# Factores PBR lineales (metallic-roughness), claros a propósito: el visor
# oscurece los modelos; se verifican luminancias en las fotos del visor.
MATERIALS = {
    0: ([0.54, 0.52, 0.44, 1.0], 0.0, 0.82),    # cantera clara
    1: ([0.15, 0.17, 0.19, 1.0], 0.35, 0.55),   # hierro oscuro gris azulado (no negro)
    2: ([0.68, 0.63, 0.51, 1.0], 0.0, 0.85),    # plafón crema claro
    3: ([0.36, 0.42, 0.49, 1.0], 0.35, 0.55),   # lámina gris azulada
    4: ([0.27, 0.32, 0.38, 1.0], 0.40, 0.55),   # gajos/nervaduras y guardamalleta
    5: ([0.40, 0.29, 0.17, 1.0], 0.0, 0.78),    # piso de madera claro
}

# Dimensiones del modelo (m).
Y_LOW_WALL = 1.15
Y_LOW_TOP = 1.28
Y_DECK = 1.78
R_LOW = 6.80
R_UP = 4.55
R_COL = 4.15
R_RAIL_LOW = 6.68
Y_COL_TOP = 5.30
Y_FASCIA_BOTTOM = 5.54
Y_SOFFIT = 5.54
Y_EAVE_TOP = 5.74
Y_DOME_TOP = 9.12
R_EAVE = 5.45
R_SKIRT_MID = 4.00
Y_SKIRT_MID = 6.03
R_SKIRT_IN = 1.85
Y_SKIRT_IN = 6.45
STAIR_W = 2.80
STAIR_HALF = STAIR_W / 2.0
PHASE8 = math.pi / 8.0


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(v):
    l = math.sqrt(dot(v, v))
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (v[0] / l, v[1] / l, v[2] / l)


class Mesh:
    """Índices por panel; vértices con posición, normal y panel."""

    def __init__(self) -> None:
        self.pos: list[tuple[float, float, float]] = []
        self.nrm: list[tuple[float, float, float]] = []
        self.pan: list[int] = []
        self.idx: dict[int, list[int]] = {p: [] for p in PANELS}

    def _vert(self, p, n, panel):
        self.pos.append(p)
        self.nrm.append(norm(n))
        self.pan.append(panel)
        return len(self.pos) - 1

    def tri(self, a, b, c, normal, panel):
        n = norm(normal)
        fn = cross(sub(b, a), sub(c, a))
        if dot(fn, n) < 0:
            b, c = c, b
        i0 = self._vert(a, n, panel)
        i1 = self._vert(b, n, panel)
        i2 = self._vert(c, n, panel)
        self.idx[panel].extend((i0, i1, i2))

    def quad(self, a, b, c, d, normal, panel):
        n = norm(normal)
        fn = cross(sub(b, a), sub(c, a))
        if dot(fn, n) < 0:
            b, d = d, b
        i0 = self._vert(a, n, panel)
        i1 = self._vert(b, n, panel)
        i2 = self._vert(c, n, panel)
        i3 = self._vert(d, n, panel)
        self.idx[panel].extend((i0, i1, i2, i0, i2, i3))

    def tri_sep(self, a, b, c, face_normal, shade_normal, panel):
        """Winding según face_normal; normal de sombreado separate (plafones vistos desde abajo)."""
        fn = cross(sub(b, a), sub(c, a))
        if dot(fn, norm(face_normal)) < 0:
            b, c = c, b
        n = norm(shade_normal)
        i0 = self._vert(a, n, panel)
        i1 = self._vert(b, n, panel)
        i2 = self._vert(c, n, panel)
        self.idx[panel].extend((i0, i1, i2))

    def triangle_count(self) -> int:
        return sum(len(v) // 3 for v in self.idx.values())


def ring(radius: float, y: float, segs: int = 8, phase: float = PHASE8):
    return [
        (radius * math.cos(phase + 2 * math.pi * k / segs), y, radius * math.sin(phase + 2 * math.pi * k / segs))
        for k in range(segs)
    ]


def face_normal(angle: float):
    return (math.cos(angle), 0.0, math.sin(angle))


def octagon_wall(mesh: Mesh, radius: float, y0: float, y1: float, panel: int,
                 gap_side: int | None = None, gap_half: float = 0.0) -> None:
    """Pared ochavada de 8 caras; opcionalmente deja hueco en el lado sur (k=1)."""
    lo = ring(radius, y0, 8, PHASE8)
    hi = ring(radius, y1, 8, PHASE8)
    for k in range(8):
        a, b = lo[k], lo[(k + 1) % 8]
        d, e = hi[k], hi[(k + 1) % 8]
        mid_angle = PHASE8 + (k + 0.5) * math.pi / 4.0
        n = face_normal(mid_angle)
        if gap_side == k and gap_half > 0.0:
            z = a[2]
            # cara k=1 (sur): a.x > 0, b.x < 0; recorta el vano central de la escalera.
            p_left0 = (gap_half, y0, z)
            p_left1 = (gap_half, y1, z)
            p_right0 = (-gap_half, y0, z)
            p_right1 = (-gap_half, y1, z)
            mesh.quad(a, p_left0, p_left1, d, n, panel)
            mesh.quad(p_right0, b, e, p_right1, n, panel)
        else:
            mesh.quad(a, b, e, d, n, panel)


def cap_ring(mesh: Mesh, radius: float, y: float, panel: int, up: bool,
             segs: int = 8, phase: float = PHASE8, cx: float = 0.0, cz: float = 0.0,
             shade_up: bool = False) -> None:
    n = (0.0, 1.0, 0.0) if up else (0.0, -1.0, 0.0)
    shade = (0.0, 1.0, 0.0) if shade_up else n
    pts = [(cx + radius * math.cos(phase + 2 * math.pi * k / segs), y,
            cz + radius * math.sin(phase + 2 * math.pi * k / segs)) for k in range(segs)]
    c = (cx, y, cz)
    for k in range(segs):
        if shade_up:
            mesh.tri_sep(c, pts[k], pts[(k + 1) % segs], n, shade, panel)
        else:
            mesh.tri(c, pts[k], pts[(k + 1) % segs], n, panel)


def annulus(mesh: Mesh, r_out: float, r_in: float, y: float, panel: int, up: bool,
            segs: int = 8, phase: float = PHASE8) -> None:
    n = (0.0, 1.0, 0.0) if up else (0.0, -1.0, 0.0)
    o = ring(r_out, y, segs, phase)
    i = ring(r_in, y, segs, phase)
    for k in range(segs):
        mesh.quad(o[k], o[(k + 1) % segs], i[(k + 1) % segs], i[k], n, panel)


def box(mesh: Mesh, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, panel: int) -> None:
    """Caja alineada a ejes con 4 caras y tapa (sin cara inferior)."""
    if x1 < x0:
        x0, x1 = x1, x0
    if z1 < z0:
        z0, z1 = z1, z0
    mesh.quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1), panel)
    mesh.quad((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (0, 0, -1), panel)
    mesh.quad((x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (1, 0, 0), panel)
    mesh.quad((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0), panel)
    mesh.quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (0, 1, 0), panel)


def beam_between(mesh: Mesh, a, b, y0: float, thickness: float, height: float, panel: int) -> None:
    """Viga horizontal de sección rectangular entre dos puntos (x,z)."""
    dx, dz = b[0] - a[0], b[2] - a[2]
    l = math.hypot(dx, dz)
    if l < 1e-6:
        return
    ux, uz = dx / l, dz / l
    nx, nz = -uz, ux
    h = thickness / 2.0

    def p(base, ox, y):
        return (base[0] + nx * ox, y, base[2] + nz * ox)

    y0b, y1b = y0, y0 + height
    lo = [p(a, -h, y0b), p(a, h, y0b), p(b, h, y0b), p(b, -h, y0b)]
    hi = [p(a, -h, y1b), p(a, h, y1b), p(b, h, y1b), p(b, -h, y1b)]
    mesh.quad(lo[0], lo[1], hi[1], hi[0], (nx, 0, nz), panel)
    mesh.quad(lo[1], lo[2], hi[2], hi[1], (ux, 0, uz), panel)
    mesh.quad(lo[2], lo[3], hi[3], hi[2], (-nx, 0, -nz), panel)
    mesh.quad(lo[3], lo[0], hi[0], hi[3], (-ux, 0, -uz), panel)
    mesh.quad(hi[0], hi[1], hi[2], hi[3], (0, 1, 0), panel)


def bar3d(mesh: Mesh, a, b, width: float, thickness: float, panel: int, side_hint) -> None:
    """Barra de sección rectangular entre dos puntos 3D; side_hint da el ancho."""
    d = norm(sub(b, a))
    sh = (side_hint[0], side_hint[1], side_hint[2])
    proj = dot(sh, d)
    w = norm((sh[0] - d[0] * proj, sh[1] - d[1] * proj, sh[2] - d[2] * proj))
    n = norm(cross(d, w))
    hw, ht = width / 2.0, thickness / 2.0

    def corner(p, sw, sn):
        return (p[0] + w[0] * sw * hw + n[0] * sn * ht,
                p[1] + w[1] * sw * hw + n[1] * sn * ht,
                p[2] + w[2] * sw * hw + n[2] * sn * ht)

    ai = [corner(a, -1, -1), corner(a, 1, -1), corner(a, 1, 1), corner(a, -1, 1)]
    bi = [corner(b, -1, -1), corner(b, 1, -1), corner(b, 1, 1), corner(b, -1, 1)]
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5)
    for i in range(4):
        j = (i + 1) % 4
        fc = ((ai[i][0] + bi[i][0] + ai[j][0] + bi[j][0]) * 0.25,
              (ai[i][1] + bi[i][1] + ai[j][1] + bi[j][1]) * 0.25,
              (ai[i][2] + bi[i][2] + ai[j][2] + bi[j][2]) * 0.25)
        mesh.quad(ai[i], ai[j], bi[j], bi[i], sub(fc, mid), panel)


def post(mesh: Mesh, x: float, z: float, t: float, y0: float, y1: float, panel: int) -> None:
    h = t / 2.0
    lo = [(x - h, y0, z - h), (x + h, y0, z - h), (x + h, y0, z + h), (x - h, y0, z + h)]
    hi = [(x - h, y1, z - h), (x + h, y1, z - h), (x + h, y1, z + h), (x - h, y1, z + h)]
    mesh.quad(lo[0], lo[1], hi[1], hi[0], (0, 0, -1), panel)
    mesh.quad(lo[1], lo[2], hi[2], hi[1], (1, 0, 0), panel)
    mesh.quad(lo[2], lo[3], hi[3], hi[2], (0, 0, 1), panel)
    mesh.quad(lo[3], lo[0], hi[0], hi[3], (-1, 0, 0), panel)


def column(mesh: Mesh, x: float, z: float, y0: float, y1: float, r0: float, r1: float,
           panel: int, segs: int) -> None:
    for k in range(segs):
        a0 = 2 * math.pi * k / segs
        a1 = 2 * math.pi * (k + 1) / segs
        am = (a0 + a1) * 0.5
        p0 = (x + r0 * math.cos(a0), y0, z + r0 * math.sin(a0))
        p1 = (x + r0 * math.cos(a1), y0, z + r0 * math.sin(a1))
        p2 = (x + r1 * math.cos(a1), y1, z + r1 * math.sin(a1))
        p3 = (x + r1 * math.cos(a0), y1, z + r1 * math.sin(a0))
        mesh.quad(p0, p1, p2, p3, (math.cos(am), 0.0, math.sin(am)), panel)


def revolve(mesh: Mesh, profile, segs: int, panel_fn, phase: float = 0.0,
            cx: float = 0.0, cz: float = 0.0, top_cap_panel: int | None = None) -> None:
    """Superficie de revolución alrededor de (cx, y, cz). profile=[(r,y),...] de abajo arriba."""
    for j in range(len(profile) - 1):
        r0, y0 = profile[j]
        r1, y1 = profile[j + 1]
        dr, dy = r1 - r0, y1 - y0
        ll = math.hypot(dr, dy) or 1.0
        nr, ny = dy / ll, -dr / ll
        for k in range(segs):
            a0 = phase + 2 * math.pi * k / segs
            a1 = phase + 2 * math.pi * (k + 1) / segs
            p0 = (cx + r0 * math.cos(a0), y0, cz + r0 * math.sin(a0))
            p1 = (cx + r0 * math.cos(a1), y0, cz + r0 * math.sin(a1))
            p2 = (cx + r1 * math.cos(a1), y1, cz + r1 * math.sin(a1))
            p3 = (cx + r1 * math.cos(a0), y1, cz + r1 * math.sin(a0))
            am = (a0 + a1) * 0.5
            mesh.quad(p0, p1, p2, p3, (nr * math.cos(am), ny, nr * math.sin(am)), panel_fn(k, j))
    if top_cap_panel is not None:
        r_top, y_top = profile[-1]
        if r_top > 1e-4:
            cap_ring(mesh, r_top, y_top, top_cap_panel, True, segs, phase, cx, cz)


def railing_ring(mesh: Mesh, radius: float, y0: float, height: float, panel: int,
                 gap_side: int | None, gap_half: float, lod: int,
                 post_at_vertices: bool = True, bottom_rail: bool = True) -> None:
    """Barandal octagonal de hierro con hueco opcional en el lado sur (k=1)."""
    pts = [(radius * math.cos(PHASE8 + k * math.pi / 4.0),
            radius * math.sin(PHASE8 + k * math.pi / 4.0)) for k in range(8)]
    max_spacing = 5.5 if lod == 0 else 0.82
    do_bottom = bottom_rail and lod == 1
    y_top = y0 + height
    for k in range(8):
        a, b = pts[k], pts[(k + 1) % 8]
        segs_xy = [(a, b)]
        if gap_side == k and gap_half > 0.0:
            # lado sur: z constante; recorta el centro x in [-gap_half, gap_half]
            z = a[1]
            # b[0] < 0 < a[0] en el lado sur (k=1)
            edge_pos = (gap_half, z)
            edge_neg = (-gap_half, z)
            segs_xy = [(a, edge_pos), (edge_neg, b)]
        for p0, p1 in segs_xy:
            span = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if span < 0.15:
                continue
            mesh_a = (p0[0], 0.0, p0[1])
            mesh_b = (p1[0], 0.0, p1[1])
            beam_between(mesh, mesh_a, mesh_b, y_top - 0.065, 0.055, 0.065, panel)
            if do_bottom:
                beam_between(mesh, mesh_a, mesh_b, y0 + 0.10, 0.045, 0.055, panel)
            if post_at_vertices:
                n_post = max(2, int(math.ceil(span / max_spacing)) + 1)
                ts = [j / (n_post - 1) for j in range(n_post)]
            else:
                n_mid = max(1, int(math.ceil(span / max_spacing)) - 1)
                ts = [(j + 1) / (n_mid + 1) for j in range(n_mid)]
            for t in ts:
                px = p0[0] + (p1[0] - p0[0]) * t
                pz = p0[1] + (p1[1] - p0[1]) * t
                post(mesh, px, pz, 0.034, y0, y_top - 0.03, panel)


def pillar(mesh: Mesh, x: float, z: float, y0: float, y1: float, w: float, d: float,
           panel: int, cap: float = 0.20) -> None:
    box(mesh, x - w / 2, x + w / 2, y0, y1, z - d / 2, z + d / 2, panel)
    box(mesh, x - w / 2 - 0.06, x + w / 2 + 0.06, y1, y1 + 0.08, z - d / 2 - 0.06, z + d / 2 + 0.06, panel)
    yb = y1 + 0.08
    apex = (x, yb + cap, z)
    x0, x1, z0, z1 = x - w / 2 - 0.06, x + w / 2 + 0.06, z - d / 2 - 0.06, z + d / 2 + 0.06
    corners = [(x0, yb, z1), (x1, yb, z1), (x1, yb, z0), (x0, yb, z0)]
    mids = [(0, 0, 1), (1, 0, 0), (0, 0, -1), (-1, 0, 0)]
    for i in range(4):
        mesh.tri(corners[i], corners[(i + 1) % 4], apex, mids[i], panel)


def sloped_wall(mesh: Mesh, x0: float, x1: float, z0: float, z1: float,
                yt0: float, yt1: float, panel: int) -> None:
    """Muro lateral de escalera con remate inclinado (z0<z1; yt0 en z0, yt1 en z1)."""
    mesh.quad((x0, 0, z1), (x0, 0, z0), (x0, yt0, z0), (x0, yt1, z1), (-1, 0, 0), panel)
    mesh.quad((x1, 0, z0), (x1, 0, z1), (x1, yt1, z1), (x1, yt0, z0), (1, 0, 0), panel)
    mesh.quad((x0, yt0, z0), (x1, yt0, z0), (x1, yt1, z1), (x0, yt1, z1), (0, 1, 0), panel)
    mesh.quad((x0, 0, z1), (x1, 0, z1), (x1, yt1, z1), (x0, yt1, z1), (0, 0, 1), panel)
    mesh.quad((x1, 0, z0), (x0, 0, z0), (x0, yt0, z0), (x1, yt0, z0), (0, 0, -1), panel)


def build_mesh(lod: int) -> Mesh:
    m = Mesh()
    segs_dome = 10 if lod == 0 else 12
    segs_lobe = 6 if lod == 0 else 8
    segs_col = 6 if lod == 0 else 8
    n_teeth = 5 if lod == 0 else 9
    n_crest = 6 if lod == 0 else 12
    ribs = 4 if lod == 0 else 8

    # ------------------------------------------------------------------ basamento bajo ancho
    # Muro octagonal de cantera clara con plinto, moldura y vano al sur para la escalera.
    octagon_wall(m, R_LOW + 0.06, 0.0, 0.16, 0, gap_side=1, gap_half=STAIR_HALF)
    octagon_wall(m, R_LOW, 0.16, Y_LOW_WALL, 0, gap_side=1, gap_half=STAIR_HALF)
    octagon_wall(m, R_LOW + 0.10, Y_LOW_WALL, Y_LOW_TOP, 0, gap_side=1, gap_half=STAIR_HALF)
    annulus(m, R_LOW + 0.10, R_UP + 0.08, Y_LOW_TOP, 0, True)
    # pilastras esquineras sencillas sobre el muro ancho
    if lod == 1:
        for k in range(8):
            a = PHASE8 + k * math.pi / 4.0
            px, pz = (R_LOW + 0.02) * math.cos(a), (R_LOW + 0.02) * math.sin(a)
            box(m, px - 0.18, px + 0.18, 0.16, Y_LOW_WALL, pz - 0.18, pz + 0.18, 0)

    # Escalera exterior de 7 pasos hasta la terraza baja, con muros laterales y pilares.
    n_steps = 7
    z_front = R_LOW * math.cos(PHASE8) + 2.10
    z_back = R_LOW * math.cos(PHASE8)
    tread = (z_front - z_back) / n_steps
    rise = Y_LOW_TOP / n_steps
    for i in range(n_steps):
        zf = z_front - i * tread
        yt = (i + 1) * rise
        box(m, -STAIR_HALF, STAIR_HALF, 0.0, yt, z_back, zf, 0)
    # muros laterales inclinados
    for sx in (-1.0, 1.0):
        xa = sx * (STAIR_HALF + 0.02)
        xb = sx * (STAIR_HALF + 0.30)
        x0, x1 = (min(xa, xb), max(xa, xb))
        sloped_wall(m, x0, x1, z_back - 0.08, z_front + 0.06, 1.92, 0.86, 0)
    # pilares de la escalera (dos abajo y dos arriba), con remate piramidal
    for sx in (-1.0, 1.0):
        pillar(m, sx * (STAIR_HALF + 0.16), z_front + 0.03, 0.0, 1.58, 0.44, 0.44, 0, 0.18)
        pillar(m, sx * (STAIR_HALF + 0.16), z_back - 0.04, 0.0, 1.95, 0.44, 0.44, 0, 0.18)

    # Barandal perimetral de la terraza baja (hueco al sur en la escalera).
    railing_ring(m, R_RAIL_LOW, Y_LOW_TOP, 0.94, 1, gap_side=1, gap_half=STAIR_HALF + 0.34, lod=lod, post_at_vertices=True)

    # ------------------------------------------------------------------ basamento del quiosco
    octagon_wall(m, R_UP + 0.06, Y_LOW_TOP, Y_LOW_TOP + 0.10, 0)
    octagon_wall(m, R_UP, Y_LOW_TOP + 0.10, 1.68, 0)
    octagon_wall(m, R_UP + 0.08, 1.68, Y_DECK, 0)
    # piso de la terraza alta (madera clara)
    cap_ring(m, R_UP + 0.08, Y_DECK, 5, True, 8, PHASE8)
    # tres escalones cortos al sur para subir del ancho al piso del quiosco
    z_up_flat = R_UP * math.cos(PHASE8)
    for i in range(3):
        zt = 1.28 + (i + 1) * (Y_DECK - Y_LOW_TOP) / 3.0
        zf = z_up_flat + (3 - i) * 0.34
        box(m, -1.00, 1.00, Y_LOW_TOP, zt, z_up_flat, zf, 0)

    # ------------------------------------------------------------------ columnas de hierro
    col_positions = []
    for k in range(8):
        a = PHASE8 + k * math.pi / 4.0
        cx, cz = R_COL * math.cos(a), R_COL * math.sin(a)
        col_positions.append((cx, cz, a))
        column(m, cx, cz, Y_DECK, Y_COL_TOP, 0.105, 0.082, 1, segs_col)
        # basa y capitel
        if lod == 0:
            box(m, cx - 0.16, cx + 0.16, Y_DECK, Y_DECK + 0.12, cz - 0.16, cz + 0.16, 1)
            box(m, cx - 0.17, cx + 0.17, Y_COL_TOP - 0.14, Y_COL_TOP, cz - 0.17, cz + 0.17, 1)
        else:
            column(m, cx, cz, Y_DECK, Y_DECK + 0.12, 0.17, 0.15, 1, segs_col)
            box(m, cx - 0.14, cx + 0.14, Y_DECK + 0.12, Y_DECK + 0.20, cz - 0.14, cz + 0.14, 1)
            column(m, cx, cz, Y_COL_TOP - 0.15, Y_COL_TOP, 0.16, 0.19, 1, segs_col)
            box(m, cx - 0.19, cx + 0.19, Y_COL_TOP - 0.05, Y_COL_TOP, cz - 0.19, cz + 0.19, 1)
        # ménsulas curvas en dos direcciones tangentes, hacia el alero
        tx, tz = -math.sin(a), math.cos(a)
        rx, rz = math.cos(a), math.sin(a)
        bsegs = 1 if lod == 0 else 3
        for sign in (-1.0, 1.0):
            pts = []
            for j in range(bsegs + 1):
                t = j / bsegs
                off = sign * 0.60 * (1.0 - math.cos(t * math.pi / 2.0))
                yy = 4.94 + 0.48 * math.sin(t * math.pi / 2.0)
                pts.append((cx + tx * off, yy, cz + tz * off))
            for j in range(bsegs):
                bar3d(m, pts[j], pts[j + 1], 0.055, 0.040, 1, (rx, 0.0, rz))

    # Barandal de la terraza alta entre columnas (hueco al sur para los escalones).
    railing_ring(m, R_COL, Y_DECK, 0.92, 1, gap_side=1, gap_half=1.20, lod=lod,
                 post_at_vertices=False, bottom_rail=True)

    # ------------------------------------------------------------------ entablamento, plafón y alero
    octagon_wall(m, 4.32, Y_COL_TOP, Y_COL_TOP + 0.20, 1)
    # plafón claro bajo el alero
    cap_ring(m, R_EAVE - 0.12, Y_SOFFIT, 2, False, 8, PHASE8, shade_up=True)
    # nervios radiales de hierro bajo el plafón
    for k in range(8):
        a = PHASE8 + k * math.pi / 4.0
        a_pt = (0.65 * math.cos(a), 0.0, 0.65 * math.sin(a))
        b_pt = ((R_EAVE - 0.55) * math.cos(a), 0.0, (R_EAVE - 0.55) * math.sin(a))
        beam_between(m, a_pt, b_pt, Y_SOFFIT - 0.075, 0.055, 0.065, 1)
    # banda vertical del alero
    octagon_wall(m, R_EAVE, Y_FASCIA_BOTTOM, Y_EAVE_TOP, 4)
    # guardamalleta recortada (puntas colgantes) alrededor del alero
    outer = ring(R_EAVE + 0.015, 0.0, 8, PHASE8)
    band_top = Y_FASCIA_BOTTOM
    band_bot = band_top - 0.09
    for k in range(8):
        a, b = outer[k], outer[(k + 1) % 8]
        mid = PHASE8 + (k + 0.5) * math.pi / 4.0
        n = face_normal(mid)
        m.quad(
            (a[0], band_top, a[2]), (b[0], band_top, b[2]),
            (b[0], band_bot, b[2]), (a[0], band_bot, a[2]), n, 4,
        )
        for j in range(n_teeth):
            t0 = (j + 0.5) / n_teeth
            half_t = 0.28 / n_teeth
            ta, tb = max(0.0, t0 - half_t), min(1.0, t0 + half_t)
            p_l = (a[0] + (b[0] - a[0]) * ta, band_bot, a[2] + (b[2] - a[2]) * ta)
            p_r = (a[0] + (b[0] - a[0]) * tb, band_bot, a[2] + (b[2] - a[2]) * tb)
            apex = (a[0] + (b[0] - a[0]) * t0, band_bot - 0.24, a[2] + (b[2] - a[2]) * t0)
            m.tri(p_l, p_r, apex, n, 4)

    # ------------------------------------------------------------------ falda y medios domos
    skirt_profile = [(R_EAVE, Y_EAVE_TOP), (R_SKIRT_MID, Y_SKIRT_MID), (R_SKIRT_IN, Y_SKIRT_IN)]
    revolve(m, skirt_profile, 8, lambda k, j: 3, phase=PHASE8)

    # Cuatro medios domos pequeños en los lados diagonales (k pares: 45,135,225,315 grados)
    lobe_r = 1.45
    lobe_c = 4.05
    lobe_y0 = 5.62
    lobe_h = 1.28
    n_rings = 2 if lod == 0 else 3
    for deg in (45.0, 135.0, 225.0, 315.0):
        ang = math.radians(deg)
        lx, lz = lobe_c * math.cos(ang), lobe_c * math.sin(ang)
        prof = []
        for j in range(n_rings + 1):
            t = j / n_rings
            rr = max(0.04, lobe_r * math.cos(t * math.pi / 2.0))
            yy = lobe_y0 + lobe_h * math.sin(t * math.pi / 2.0)
            prof.append((rr, yy))
        revolve(
            m, prof, segs_lobe,
            lambda k, j: 3 if (k % 2 == 0) else 4,
            phase=PHASE8, cx=lx, cz=lz, top_cap_panel=4,
        )

    # ------------------------------------------------------------------ cúpula central de bulbo alargado
    dome_profile = [
        (1.78, 6.20),
        (1.86, 6.55),
        (1.86, 6.95),
        (1.72, 7.45),
        (1.45, 7.95),
        (1.05, 8.40),
        (0.62, 8.78),
        (0.28, 9.00),
        (0.10, Y_DOME_TOP),
    ]
    if lod == 0:
        dome_profile = [dome_profile[i] for i in (0, 1, 2, 3, 5, 7, 8)]
    revolve(
        m, dome_profile, segs_dome,
        lambda k, j: 3 if (k % 2 == 0) else 4,
        phase=0.0, top_cap_panel=4,
    )
    # nervaduras/gajos resaltados a lo largo de 8 meridianos
    prof = dome_profile
    for r_i in range(ribs):
        ang = 2 * math.pi * r_i / ribs
        da = 0.032
        for j in range(len(prof) - 1):
            r0, y0 = prof[j]
            r1, y1 = prof[j + 1]
            off = 0.035
            p0 = ((r0 + off) * math.cos(ang - da), y0, (r0 + off) * math.sin(ang - da))
            p1 = ((r0 + off) * math.cos(ang + da), y0, (r0 + off) * math.sin(ang + da))
            p2 = ((r1 + off) * math.cos(ang + da), y1, (r1 + off) * math.sin(ang + da))
            p3 = ((r1 + off) * math.cos(ang - da), y1, (r1 + off) * math.sin(ang - da))
            m.quad(p0, p1, p2, p3, (math.cos(ang), 0.15, math.sin(ang)), 4)

    # remate superior: perilla y puntilla hasta 9.44 m
    finial_profile = [(0.16, Y_DOME_TOP - 0.02), (0.20, Y_DOME_TOP + 0.06), (0.20, Y_DOME_TOP + 0.13),
                      (0.10, Y_DOME_TOP + 0.20), (0.035, Y_DOME_TOP + 0.26), (0.018, HEIGHT_M)]
    revolve(m, finial_profile, 8, lambda k, j: 1, phase=0.0, top_cap_panel=1)

    # ------------------------------------------------------------------ crestería de hierro
    crest_r = 2.28
    crest_y0 = 6.32
    crest_h = 0.72
    crest_pts = [(crest_r * math.cos(2 * math.pi * k / n_crest), crest_r * math.sin(2 * math.pi * k / n_crest))
                 for k in range(n_crest)]
    for k in range(n_crest):
        px, pz = crest_pts[k]
        h = crest_h if (k % 2 == 0) else crest_h * 0.78
        post(m, px, pz, 0.036, crest_y0, crest_y0 + h, 1)
        nxt = crest_pts[(k + 1) % n_crest]
        beam_between(m, (px, 0.0, pz), (nxt[0], 0.0, nxt[1]), crest_y0 + crest_h * 0.46, 0.030, 0.042, 1)

    return m


def write_glb(path: Path, mesh: Mesh) -> int:
    raw = bytearray()
    views = []
    accessors = []

    def add_view(data: bytes, target: int | None = None) -> int:
        pad = (-len(raw)) % 4
        if pad:
            raw.extend(b"\x00" * pad)
        off = len(raw)
        raw.extend(data)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            v["target"] = target
        views.append(v)
        return len(views) - 1

    n = len(mesh.pos)
    pos_blob = bytearray()
    nrm_blob = bytearray()
    pan_blob = bytearray()
    for (x, y, z), (nx, ny, nz), panel in zip(mesh.pos, mesh.nrm, mesh.pan):
        pos_blob.extend(struct.pack("<3f", x, y, z))
        nrm_blob.extend(struct.pack("<3f", nx, ny, nz))
        pan_blob.append(panel)
    pos_min = [min(p[k] for p in mesh.pos) for k in range(3)]
    pos_max = [max(p[k] for p in mesh.pos) for k in range(3)]
    accessors.append({
        "bufferView": add_view(bytes(pos_blob), 34962),
        "componentType": 5126, "count": n, "type": "VEC3",
        "min": pos_min, "max": pos_max,
    })
    accessors.append({
        "bufferView": add_view(bytes(nrm_blob), 34962),
        "componentType": 5126, "count": n, "type": "VEC3",
    })
    accessors.append({
        "bufferView": add_view(bytes(pan_blob), 34962),
        "componentType": 5121, "normalized": False, "count": n, "type": "SCALAR",
    })
    prims = []
    used = [p for p in sorted(mesh.idx) if mesh.idx[p]]
    use16 = n <= 65535
    for p in used:
        inds = mesh.idx[p]
        blob = struct.pack("<" + ("H" if use16 else "I") * len(inds), *inds)
        acc = len(accessors)
        accessors.append({
            "bufferView": add_view(blob, 34963),
            "componentType": 5123 if use16 else 5125,
            "count": len(inds), "type": "SCALAR",
        })
        prims.append({
            "attributes": {"POSITION": 0, "NORMAL": 1, "_PANEL": 2},
            "indices": acc, "material": p, "mode": 4,
        })
    materials = []
    for p in range(max(used) + 1):
        color, metal, rough = MATERIALS[p]
        materials.append({
            "name": PANELS[p],
            "pbrMetallicRoughness": {
                "baseColorFactor": color,
                "metallicFactor": metal,
                "roughnessFactor": rough,
            },
        })
    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca/geometry/quiosco.py",
            "copyright": "Oaxaca 3D. CC-BY-4.0. Geometría original esquemática.",
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "quiosco"}],
        "meshes": [{"primitives": prims}],
        "materials": materials,
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": views,
        "accessors": accessors,
    }
    js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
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


def write_meta(out_dir: Path) -> None:
    meta = {
        "version": 1,
        "id": "quiosco",
        "name": "Quiosco del Zócalo",
        "city_id": "oaxaca",
        "center": [CENTER_LON, CENTER_LAT],
        "heading_deg": 0,
        "height_m": None,
        "height_source": None,
        "height_note": (
            "Sin altura publicada; 9.44 m medidos por este proyecto con INEGI superficie menos terreno 1.5 m "
            "(2019-2021), hoja E14D47F3, maximo del componente central del Zocalo."
        ),
        "author": "Oaxaca 3D (proyecto local)",
        "license": "CC-BY-4.0",
        "units": "m",
        "up": "Y",
        "base_y": 0,
        "lod0": "lod0.glb",
        "lod1": "lod1.glb",
        "y_min": 0.0,
        "y_max": HEIGHT_M,
        "attributes": ["NORMAL", "_PANEL"],
        "panels": {str(k): v for k, v in PANELS.items()},
        "hide_ids": HIDE_IDS,
        "plaza_osm_way_id": 30049804,
        "source": (
            "OpenStreetMap contributors (ODbL 1.0), way 30049804 (Zócalo); "
            "Overture Maps Foundation (ODbL), public/data/city.pmtiles building 173075; "
            "Oaxaca 3D con INEGI 1.5 m superficie menos terreno (hoja E14D47F3). "
            "Proporciones, partes y color observados en fotografías de referencia del "
            "quiosco del Zócalo en Wikimedia Commons (solo consulta), sin copiar ni "
            "recortar fotos a texturas: "
            "cúpula de bulbo, falda con medios domos, crestería, guardamalleta, plafón, "
            "columnas con ménsulas, barandales y basamento de dos niveles son esquema de "
            "modelado, no levantamiento."
        ),
        "attribution": "(c) OpenStreetMap contributors (ODbL); Overture Maps Foundation (ODbL); INEGI (modelos digitales de elevación)",
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for lod in (0, 1):
        mesh = build_mesh(lod)
        size = write_glb(out / f"lod{lod}.glb", mesh)
        sizes[lod] = (size, mesh.triangle_count(), len(mesh.pos))
        print(f"lod{lod}.glb: {size} B, {mesh.triangle_count()} triángulos, {len(mesh.pos)} vértices")
    write_meta(out)
    if sizes[0][0] >= 110 * 1024:
        raise SystemExit(f"lod0 excede 110 KB: {sizes[0][0]} B")
    if sizes[1][0] >= 250 * 1024:
        raise SystemExit(f"lod1 excede 250 KB: {sizes[1][0]} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
