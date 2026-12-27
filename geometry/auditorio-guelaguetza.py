#!/usr/bin/env python3
"""Auditorio Guelaguetza y su velaria (Oaxaca 3D).

Modelo ligero y determinista, solo biblioteca estandar de Python.

Datos citados y medidos:
  - Huella OSM way 71697237 (building=roof), identica al edificio 174857 de
    public/data/city.pmtiles (centroide a 0.013 m, Hausdorff 0.10 m). Rumbo
    del rectangulo minimo orientado 36.414 grados (lado largo); heading_deg
    = 36.414 - 90 = -53.59 grados para +X este / +Z sur del GLB.
  - Altura publicada: 55 m de los arcos de la velaria, 120 m de claro, dos
    arcos, zapatas de 2.40 x 2.50 m (Sinfra via Quadratin Oaxaca, 2016).
  - INEGI Modelo Digital de Elevacion de superficie y terreno 1.5 m (edicion
    2019-2021, imagenes de 2017-2018): superficie dentro de la huella hasta
    1690.09 m s. n. m.; terreno dentro de la huella 1637.65 a 1665.46 m. Los 55 m
    de los arcos desde su base mas baja son dato publicado de Sinfra (no de INEGI)
    y sobre el plano de anclaje y=0 el modelo sobresale 26.78 m. La forma de la
    velaria, sus tres partes, los arcos de celosia,
    las dos vigas curvas, las gradas, el escenario y el foro salen de las
    fotos de referencia (Wikimedia Commons, fuera de este repositorio, solo consultadas para proporciones, partes y color; ninguna
    imagen se copia ni se usa como textura).
  - Relieve del atlas (public/data/dem z13, terreno INEGI 1.5 m): con
    semianchoM=44 el 5x5 de highestGround da maximo 1662.911 m en (-44,+44)
    local; mas 0.4 m de holgura (STADIUM_CLEARANCE_M) el punto de apoyo queda
    a 1663.31 m. Maximo del atlas dentro de la huella 1662.60 m. Fondo de
    muros y cimentaciones en 1635.05 m, 2.60 m bajo el terreno mas bajo de
    INEGI (1637.65 m); cota superior 1690.09 m: canto total 55.04 m, height_m
    55.0 (dato de Sinfra).
  - La extension exacta de la lona es esquema: una silla central entre los
    dos arcos y dos alas que bajan a los mastiles inclinados, con bordes
    concavos entre puntos de amarre. Las gradas (12 filas con pasillo), las
    escaleras radiales, el escenario redondo, el foro semicircular, los muros
    de cantera verde, el numero y trazado de mastiles y tirantes son esquema
    de silueta.
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "landmarks" / "auditorio-guelaguetza"

CITY = "oaxaca"
AUTHOR = "Oaxaca 3D (proyecto local)"
LICENSE = "CC-BY-4.0"
HEIGHT_M = 55.0
ANCHOR_ELEV = 1663.31
MODEL_BOTTOM_ELEV = 1635.05
CENTER = [-96.7309682, 17.0687644]
HEADING_DEG = -53.59
PANELS = {
    0: "cantera_verde",
    1: "graderia",
    2: "concreto",
    3: "lona",
    4: "acero",
    5: "celosia",
}
MAT = {
    0: (0.0, 0.88, False),
    1: (0.0, 0.92, False),
    2: (0.0, 0.86, False),
    3: (0.0, 0.78, True),
    4: (0.20, 0.50, False),
    5: (0.10, 0.55, True),
}
# Factores baseColorFactor (lineales; >1 compensa el BRDF 1/pi del Lambert del visor) medidos en el visor.
MURO_COLOR_FACTOR = (6.50839, 4.79352, 7.04294)
MURO_SOMBRA_GAIN = (0.9602, 0.92342, 1.0)
GRADA_COLOR_FACTOR = (1.27221, 1.1, 1.09051)

SIMP = [[67.23, 21.49], [65.0, 15.17], [64.37, 8.57], [65.42, 0.89], [64.43, -7.12], [65.82, -13.29],
 [67.23, -16.53], [61.01, -25.76], [58.57, -33.23], [52.64, -43.42], [51.69, -47.27], [51.78, -51.58],
 [43.47, -51.79], [39.26, -52.91], [32.25, -56.69], [27.93, -54.82], [24.5, -54.19], [19.9, -54.02],
 [13.59, -55.44], [10.81, -53.7], [7.72, -52.79], [1.88, -54.82], [-2.66, -59.34], [-8.61, -55.39],
 [-12.23, -54.18], [-20.2, -53.18], [-25.78, -53.91], [-27.97, -48.64], [-34.71, -42.38], [-39.94, -40.58],
 [-45.78, -36.07], [-48.87, -34.63], [-54.48, -32.99], [-57.79, -32.95], [-60.12, -25.86], [-65.24, -21.1],
 [-67.71, -19.72], [-66.3, -11.79], [-67.3, -5.58], [-68.98, -1.39], [-66.09, 7.2], [-65.44, 11.01],
 [-66.14, 18.33], [-62.88, 21.68], [-60.16, 26.11], [-59.11, 33.16], [-51.26, 41.19], [-46.61, 50.81],
 [-40.58, 50.84], [-37.73, 51.54], [-35.14, 52.63], [-30.26, 56.44], [-22.11, 54.68], [-9.56, 54.69],
 [1.59, 56.74], [6.94, 60.14], [15.25, 56.44], [21.67, 56.69], [24.98, 50.96], [29.42, 46.67], [41.16, 39.54],
 [51.41, 36.27], [54.8, 30.4], [57.32, 27.86]]
TERR_SIMP = [1638.65, 1640.67, 1642.43, 1644.31, 1646.47, 1647.63, 1648.18, 1651.54, 1653.74, 1656.78, 1657.83, 1658.90, 1659.29, 1659.73, 1660.87,
 1660.59, 1660.56, 1660.69, 1661.26, 1660.95, 1660.84, 1661.54, 1662.79, 1662.06, 1661.90, 1661.96, 1662.36, 1661.20, 1660.09, 1660.13,
 1659.64, 1659.59, 1659.72, 1659.70, 1658.69, 1657.81, 1657.39, 1655.91, 1655.02, 1654.58, 1652.29, 1651.19, 1649.11, 1648.14, 1646.81,
 1644.83, 1642.16, 1639.09, 1638.75, 1638.41, 1637.97, 1636.67, 1636.57, 1636.76, 1636.32, 1635.77, 1636.36, 1636.17, 1636.79, 1637.15,
 1637.46, 1637.12, 1637.98, 1638.30]

ARCH_ALPHA = 0.13418873
ARCHES = [{'coef': [1688.8910266208, -0.0997333407, -0.0078528111, -3.82549e-05, -6.27e-07],
  'ends': [[-21.13, -59.06], [-5.08, 59.86]],
  'foot_elev': [1666.62, 1638.25],
  'name': 'L',
  'p': -13.0417,
  's0': -1.3541},
 {'coef': [1687.876913082, -0.2293319035, -0.007041425, 2.22e-08, -8.237e-07],
  'ends': [[2.73, -59.06], [18.78, 59.86]],
  'foot_elev': [1665.59, 1637.97],
  'name': 'R',
  'p': 10.6038,
  's0': 1.838}]

# Arcos y vigas de celosia blanca
ARCH_HALF = 60.0
ARCH_SECTION_W = 3.0          # ancho fuera del plano (x), +-1.2 m mas el radio de los cordones
ARCH_CHORD_OFFSET = 1.2
ARCH_CHORD_R = 0.30
ARCH_DIAG_R = 0.14
ARCH_TOP_OFFSET = 0.40 - ARCH_CHORD_R   # el borde superior queda a +0.40 sobre la polinomial (1690.09 m)
ARCH_BOTTOM_OFFSET = ARCH_TOP_OFFSET - 2.3
BEAM_Z = (-24.0, 12.0)
BEAM_TOP_OFFSET = 0.20
BEAM_SAG = 2.4
BEAM_DEPTH = 2.0
BEAM_CHORD_R = 0.20
BEAM_DIAG_R = 0.11

# Lona: silla central entre arcos y dos alas hacia mastiles inclinados
MEMBRANE_ATTACH_DROP = 2.7    # bajo la polinomial (el arco queda 3.0 m sobre el borde de lona)
SADDLE_ZB = -36.0
SADDLE_ZF = 10.0
SADDLE_BOW = 3.0
SADDLE_SAG = 4.2
WING_ZB = -34.0
WING_ZF = 20.0
WING_X = 43.0
WING_BOW_X = 4.0
WING_BOW_Z = 3.2
WING_SAG = 2.4
WING_SAG_OUTER = 1.6
WING_MAST_BACK = 1671.0
WING_MAST_FRONT = 1665.0
SHELL_THICKNESS = 0.06

# Graderio en abanico: 12 filas, pasillo horizontal en la fila 7
GRADA_CX = 0.0
GRADA_CZ = 8.0
GRADA_R_IN = 14.0
GRADA_R_OUT = 58.0
GRADA_ROWS = 12
GRADA_AISLE = 7
GRADA_E0 = 1654.7
GRADA_RISE_LOWER = 0.98
GRADA_RISE_UPPER = 0.88
GRADA_STAIRS = (-72.0, -36.0, 0.0, 36.0, 72.0)
GRADA_STAIR_HALF_DEG = 2.5

# Desplante en piedra oscura: cota de terreno del DEM del atlas (public/data/dem z13 Terrarium, 2017-2018 INEGI)
# muestreada en el punto de cada segmento con la formula exacta de arc_wall; banda de 1.45 m sobre terreno.
GRADA_BASE_N = 25
GRADA_GROUND = [1654.34, 1655.85, 1657.07, 1658.26, 1659.4, 1660.42, 1661.16, 1661.88, 1662.62, 1663.17, 1663.47, 1663.54, 1663.35, 1662.93, 1662.32, 1661.46, 1660.4, 1659.14, 1657.69, 1656.07, 1654.26, 1652.39, 1650.36, 1648.34, 1646.33]
FORO_BASE_N = 25
FORO_GROUND = [1644.34, 1643.92, 1643.53, 1643.18, 1642.84, 1642.54, 1642.28, 1642.07, 1641.91, 1641.81, 1641.76, 1641.77, 1641.84, 1641.95, 1642.13, 1642.35, 1642.63, 1642.95, 1643.3, 1643.69, 1644.09, 1644.51, 1644.92, 1645.33, 1645.75]
GRADA_SIDE_GROUND = [[1650.41, 1650.6, 1650.81, 1651.03, 1651.3, 1651.7, 1652.1, 1652.5, 1652.91, 1653.32, 1653.74, 1654.09], [1648.89, 1648.68, 1648.46, 1648.23, 1647.99, 1647.76, 1647.54, 1647.32, 1647.13, 1646.92, 1646.69, 1646.44]]
FORO_LAT_GROUND = [[1649.85, 1648.69, 1647.53, 1646.37], [1648.39, 1647.21, 1646.03, 1644.85]]
ZAPATA_GROUND = [1665.65, 1638.31, 1665.18, 1637.56]
DESPLANTE_ALTO = 1.45
DESPLANTE_COLOR_B = (172, 108, 62, 255)
DESPLANTE_COLOR_T = (206, 132, 78, 255)

# Escenario redondo y foro semicircular mas bajo, abierto a la ciudad
STAGE_CX = 0.0
STAGE_CZ = 10.0
STAGE_R = 11.5
STAGE_TOP = 1654.6
FORO_E = 1653.6
FORO_X = 14.0
FORO_Z0 = 8.0
FORO_Z1 = 28.0
FORO_APRON_R = 14.0
FORO_WALL_TOP = 1656.8

# Mastiles inclinados de celosia blanca en los extremos de las alas
MASTS = [
    {'name': 'LI', 'bx': -41.5, 'bz': -33.5, 'ground': 1659.42, 'tx': -43.0, 'tz': -34.0, 'top': 1671.0},
    {'name': 'LF', 'bx': -46.0, 'bz': 20.0,  'ground': 1653.66, 'tx': -43.0, 'tz': 20.0,  'top': 1665.0},
    {'name': 'RI', 'bx': 46.0,  'bz': -34.0, 'ground': 1650.74, 'tx': 43.0,  'tz': -34.0, 'top': 1671.0},
    {'name': 'RF', 'bx': 46.0,  'bz': 20.0,  'ground': 1638.44, 'tx': 43.0,  'tz': 20.0,  'top': 1665.0},
]
# Tirantes: dos por mastil, anclados a vertices de la huella simplificada
CABLES = [
    {'mast': 0, 'idx': 32}, {'mast': 0, 'idx': 39},
    {'mast': 1, 'idx': 46}, {'mast': 1, 'idx': 47},
    {'mast': 2, 'idx': 9},  {'mast': 2, 'idx': 10},
    {'mast': 3, 'idx': 0},  {'mast': 3, 'idx': 61},
]

# --------------------------------------------------------------------------
# Basic vector / mesh helpers

def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])

def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)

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

def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v

def Y(elev):
    return elev - ANCHOR_ELEV

def shade(v):
    n = max(0, min(255, int(round(255.0 * clamp(v, 0.0, 1.0)))))
    return (n, n, n, 255)

# Luces del visor (src/models3d.ts): hemi 1.35, dir 2.0 en (-0.6,0.5,1.4), relleno 0.5 en (0.8,-0.4,0.8).
def _lin_srgb(v):
    c = v / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

_LUZ_DIR1 = unit((-0.6, 0.5, 1.4))
_LUZ_DIR2 = unit((0.8, -0.4, 0.8))
_LUZ_HEMI = tuple(_lin_srgb(v) for v in (0xFD, 0xF7, 0xEC))
_LUZ_SUELO = tuple(_lin_srgb(v) for v in (0x8C, 0x7B, 0x63))
_LUZ_D1 = tuple(_lin_srgb(v) for v in (0xFF, 0xE7, 0xC7))
_LUZ_D2 = tuple(_lin_srgb(v) for v in (0xF4, 0xEF, 0xE6))
_OBJ_LUZ_LIN = tuple(_lin_srgb(v) for v in (185, 191, 174))     # #B9BFAE iluminado
_OBJ_SOMBRA_LIN = tuple(_lin_srgb(v) for v in (153, 160, 143))  # #99A08F en sombra
MURO_VREF = 0.95

def _muro_irradiancia(n):
    hy = 0.5 * n[1] + 0.5
    d1 = max(0.0, dot(n, _LUZ_DIR1))
    d2 = max(0.0, dot(n, _LUZ_DIR2))
    return [(_LUZ_SUELO[k] + (_LUZ_HEMI[k] - _LUZ_SUELO[k]) * hy) * 1.35
            + 2.0 * d1 * _LUZ_D1[k] + 0.5 * d2 * _LUZ_D2[k] for k in range(3)]

def muro_vertex_color(n):
    """COLOR_0 por normal que iguala #B9BFAE en luz y #99A08F en sombra en el visor."""
    n = unit(n)
    d1 = dot(n, _LUZ_DIR1)
    w = clamp((d1 + 0.05) / 0.15, 0.0, 1.0)
    w = w * w * (3.0 - 2.0 * w)
    e = _muro_irradiancia(n)
    rgb = []
    for k in range(3):
        t = (1.0 - w) * MURO_SOMBRA_GAIN[k] * _OBJ_SOMBRA_LIN[k] + w * _OBJ_LUZ_LIN[k]
        rgb.append(int(math.floor(255.0 * clamp(MURO_VREF * t / e[k], 0.0, 1.0) + 0.5)))
    return (rgb[0], rgb[1], rgb[2], 255)

class Mesh:
    def __init__(self):
        self.pos = []
        self.nrm = []
        self.uv = []
        self.col = []
        self.panel = []
        self.tris = []

    def addv(self, p, n, uv, col, panel):
        self.pos.append(p)
        n = unit(n)
        self.nrm.append(n)
        self.uv.append(uv)
        self.col.append(muro_vertex_color(n) if panel == 0 else col)
        self.panel.append(panel)
        return len(self.pos) - 1

    def tri(self, a, b, c, panel):
        self.tris.append((a, b, c, panel))

    def bounds(self):
        xs = [p[0] for p in self.pos]
        ys = [p[1] for p in self.pos]
        zs = [p[2] for p in self.pos]
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)

def quad(mesh, pts, n, panel, uvs, cols):
    """Planar quad with outward normal n; winding fixed automatically."""
    p0, p1, p2, p3 = pts
    geo = cross(sub(p1, p0), sub(p2, p0))
    if dot(geo, n) < 0:
        p1, p3 = p3, p1
        uvs = (uvs[0], uvs[3], uvs[2], uvs[1])
        cols = (cols[0], cols[3], cols[2], cols[1])
    n = unit(n)
    a = mesh.addv(p0, n, uvs[0], cols[0], panel)
    b = mesh.addv(p1, n, uvs[1], cols[1], panel)
    c = mesh.addv(p2, n, uvs[2], cols[2], panel)
    d = mesh.addv(p3, n, uvs[3], cols[3], panel)
    mesh.tri(a, b, c, panel)
    mesh.tri(a, c, d, panel)

def flat_tri(mesh, pts, n, panel, uvs, cols):
    p0, p1, p2 = pts
    geo = cross(sub(p1, p0), sub(p2, p0))
    if dot(geo, n) < 0:
        p1, p2 = p2, p1
        uvs = (uvs[0], uvs[2], uvs[1])
        cols = (cols[0], cols[2], cols[1])
    n = unit(n)
    a = mesh.addv(p0, n, uvs[0], cols[0], panel)
    b = mesh.addv(p1, n, uvs[1], cols[1], panel)
    c = mesh.addv(p2, n, uvs[2], cols[2], panel)
    mesh.tri(a, b, c, panel)

def stri(mesh, entries, panel):
    """Smooth-shaded triangle; entries = [(p, n, uv, col), ...]."""
    e0, e1, e2 = entries
    geo = cross(sub(e1[0], e0[0]), sub(e2[0], e0[0]))
    avg = add(add(e0[1], e1[1]), e2[1])
    if dot(geo, avg) < 0:
        e1, e2 = e2, e1
    a = mesh.addv(e0[0], e0[1], e0[2], e0[3], panel)
    b = mesh.addv(e1[0], e1[1], e1[2], e1[3], panel)
    c = mesh.addv(e2[0], e2[1], e2[2], e2[3], panel)
    mesh.tri(a, b, c, panel)

def smooth_quad(mesh, pts, nrm, uvs, cols, panel):
    e = [(pts[i], nrm[i], uvs[i], cols[i]) for i in range(4)]
    stri(mesh, [e[0], e[1], e[2]], panel)
    stri(mesh, [e[0], e[2], e[3]], panel)

def add_box(mesh, cx, cz, sx, sz, elev0, elev1, panel, uv_scale, col_b, col_t):
    x0, x1 = cx - sx / 2.0, cx + sx / 2.0
    z0, z1 = cz - sz / 2.0, cz + sz / 2.0
    yb, yt = Y(elev0), Y(elev1)

    def col(y):
        t = clamp((y - yb) / (yt - yb), 0.0, 1.0) if yt > yb else 1.0
        return shade(col_b + (col_t - col_b) * t)

    pts = [(x0, yb, z0), (x0, yb, z1), (x1, yb, z1), (x1, yb, z0)]
    quad(mesh, pts, (0, -1, 0), panel,
         [(x0 / uv_scale, z0 / uv_scale), (x0 / uv_scale, z1 / uv_scale),
          (x1 / uv_scale, z1 / uv_scale), (x1 / uv_scale, z0 / uv_scale)],
         [col(yb)] * 4)
    pts = [(x0, yt, z0), (x1, yt, z0), (x1, yt, z1), (x0, yt, z1)]
    quad(mesh, pts, (0, 1, 0), panel,
         [(x0 / uv_scale, z0 / uv_scale), (x1 / uv_scale, z0 / uv_scale),
          (x1 / uv_scale, z1 / uv_scale), (x0 / uv_scale, z1 / uv_scale)],
         [col(yt)] * 4)
    pts = [(x0, yb, z0), (x0, yb, z1), (x0, yt, z1), (x0, yt, z0)]
    quad(mesh, pts, (-1, 0, 0), panel,
         [(z0 / uv_scale, yb / uv_scale), (z1 / uv_scale, yb / uv_scale),
          (z1 / uv_scale, yt / uv_scale), (z0 / uv_scale, yt / uv_scale)],
         [col(yb), col(yb), col(yt), col(yt)])
    pts = [(x1, yb, z0), (x1, yb, z1), (x1, yt, z1), (x1, yt, z0)]
    quad(mesh, pts, (1, 0, 0), panel,
         [(z0 / uv_scale, yb / uv_scale), (z1 / uv_scale, yb / uv_scale),
          (z1 / uv_scale, yt / uv_scale), (z0 / uv_scale, yt / uv_scale)],
         [col(yb), col(yb), col(yt), col(yt)])
    pts = [(x0, yb, z0), (x0, yt, z0), (x1, yt, z0), (x1, yb, z0)]
    quad(mesh, pts, (0, 0, -1), panel,
         [(x0 / uv_scale, yb / uv_scale), (x0 / uv_scale, yt / uv_scale),
          (x1 / uv_scale, yt / uv_scale), (x1 / uv_scale, yb / uv_scale)],
         [col(yb), col(yt), col(yt), col(yb)])
    pts = [(x0, yb, z1), (x1, yb, z1), (x1, yt, z1), (x0, yt, z1)]
    quad(mesh, pts, (0, 0, 1), panel,
         [(x0 / uv_scale, yb / uv_scale), (x1 / uv_scale, yb / uv_scale),
          (x1 / uv_scale, yt / uv_scale), (x0 / uv_scale, yt / uv_scale)],
         [col(yb), col(yb), col(yt), col(yt)])


# --------------------------------------------------------------------------
# Procedural textures (drawn in code; no photo is copied or used)

def _clamp8(v):
    return max(0, min(255, int(round(v))))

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

def _png_rgba(width, height, rgba):
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF
        )

    return b"".join((
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)),
        chunk(b"IDAT", zlib.compress(bytes(raw), 9)),
        chunk(b"IEND", b""),
    ))

def _hash01(x, y, seed):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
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

def _tex_cantera(size):
    """Cantera verde clara en sillares, 5 hiladas por loseta de 2.2 m."""
    out = bytearray()
    rows = 5
    cols = 3
    for y in range(size):
        row = y * rows // size
        fy = (y * rows / size) - row
        offset = 0.5 if row % 2 else 0.0
        for x in range(size):
            fx = ((x * cols / size) + offset) % 1.0
            col = int((x * cols / size + offset)) % cols
            var = (_hash01(col + row * 3, row, 11) - 0.5) * 16.0
            blot = (_noise(x / 18.0, y / 14.0, 12) - 0.5) * 12.0
            fine = (_noise(x / 3.1, y / 3.1, 13) - 0.5) * 5.0
            r = 170 + var + blot + fine
            g = 198 + var + blot + fine
            b = 160 + var * 0.85 + blot * 0.85 + fine * 0.9
            joint = min(fx, 1.0 - fx) < 0.035 or min(fy, 1.0 - fy) < 0.05
            if joint:
                r -= 18; g -= 17; b -= 16
            if _noise(x / 9.0, y / 4.0, 14) > 0.72:
                r -= 5; g -= 5; b -= 5
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(size, size, out)

def _tex_graderia(size):
    """Concreto lavado gris azulado claro para las gradas."""
    out = bytearray()
    for y in range(size):
        for x in range(size):
            broad = (_noise(x / 16.0, y / 12.0, 21) - 0.5) * 12.0
            fine = (_noise(x / 2.7, y / 2.7, 22) - 0.5) * 6.0
            r = 128 + broad + fine
            g = 158 + broad + fine
            b = 186 + broad * 0.95 + fine
            if _noise(x / 4.0, y / 4.0, 23) > 0.76:
                r -= 6; g -= 5; b -= 4
            if (_noise(x / 7.0, y / 7.0, 24) - 0.5) * 8 > 2.6:
                r += 7; g += 6; b += 5
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(size, size, out)

def _tex_concreto(size):
    """Concreto claro para escaleras, pasillo, escenario y foro."""
    out = bytearray()
    for y in range(size):
        for x in range(size):
            broad = (_noise(x / 15.0, y / 13.0, 31) - 0.5) * 11.0
            fine = (_noise(x / 2.6, y / 2.6, 32) - 0.5) * 4.5
            r = 236 + broad + fine
            g = 234 + broad + fine
            b = 225 + broad * 0.92 + fine * 0.92
            if x % max(8, size // 2) < max(1, size // 64) or y % max(8, size // 2) < max(1, size // 64):
                r -= 10; g -= 10; b -= 9
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(size, size, out)

def _tex_lona(size):
    """Membrana textil blanca con costuras tenues (loseta de 15 m)."""
    out = bytearray()
    for y in range(size):
        for x in range(size):
            u = x / size
            v = y / size
            broad = (_noise(x / 24.0, y / 21.0, 41) - 0.5) * 5.0
            fine = (_noise(x / 3.2, y / 3.2, 42) - 0.5) * 1.8
            r = 238 + broad + fine
            g = 235 + broad + fine
            b = 226 + broad * 0.9 + fine * 0.9
            if abs(u - 0.5) < 0.006 or abs(v - 0.5) < 0.006:
                r -= 11; g -= 11; b -= 10
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(size, size, out)

def _tex_acero(size):
    """Acero pintado blanco para arcos, vigas, mastiles y tirantes."""
    out = bytearray()
    for y in range(size):
        for x in range(size):
            broad = (_noise(x / 11.0, y / 15.0, 51) - 0.5) * 7.0
            fine = (_noise(x / 2.4, y / 2.4, 52) - 0.5) * 2.5
            streak = _noise(x / 1.8, y / 16.0, 53)
            r = 248 + broad + fine + (streak - 0.5) * 4.0
            g = 248 + broad + fine + (streak - 0.5) * 4.0
            b = 246 + broad * 0.95 + fine + (streak - 0.5) * 3.5
            out.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return _png_bytes(size, size, out)

def _tex_celocia(size):
    """Celosia blanca de arcos y mastiles, con transparencia (RGBA, PNG tipo 6)."""
    out = bytearray()
    for y in range(size):
        v = (y + 0.5) / size
        for x in range(size):
            u = (x + 0.5) / size
            u2 = (u * 2.0) % 1.0
            chord = v < 0.18 or v > 0.82
            diag = min(abs(v - u2), abs(v - (1.0 - u2))) < 0.13
            post = u2 < 0.055 or u2 > 0.945
            opaque = chord or diag or post
            if opaque:
                out.extend((244, 244, 241, 255))
            else:
                out.extend((244, 244, 241, 0))
    return _png_rgba(size, size, out)

def texture_set(lod):
    if lod == 1:
        sizes = {0: 128, 1: 128, 2: 80, 3: 128, 4: 80, 5: 128}
    else:
        sizes = {0: 64, 1: 64, 2: 40, 3: 64, 4: 40, 5: 64}
    funcs = {
        0: ("cantera_verde", _tex_cantera),
        1: ("graderia", _tex_graderia),
        2: ("concreto", _tex_concreto),
        3: ("lona", _tex_lona),
        4: ("acero", _tex_acero),
        5: ("celosia", _tex_celocia),
    }
    out = {}
    for panel, size in sizes.items():
        name, fn = funcs[panel]
        out[panel] = (name, fn(size), size)
    return out

# --------------------------------------------------------------------------
# Geometry helpers specific to the auditorio

def arch_poly(arch, u):
    c = arch["coef"]
    return c[0] + c[1] * u + c[2] * u * u + c[3] * u ** 3 + c[4] * u ** 4

def arch_plan(arch, u):
    p = arch["p"]
    s = arch["s0"] + u
    x = p * math.cos(ARCH_ALPHA) + s * math.sin(ARCH_ALPHA)
    z = -p * math.sin(ARCH_ALPHA) + s * math.cos(ARCH_ALPHA)
    return x, z

def arch_u_at_z(arch, z):
    s = (z + arch["p"] * math.sin(ARCH_ALPHA)) / math.cos(ARCH_ALPHA)
    return s - arch["s0"]

def arch_x_at_z(arch, z):
    u = arch_u_at_z(arch, z)
    x, _z = arch_plan(arch, u)
    return x, u

def arch_node(arch, u, xoff, top):
    x, z = arch_plan(arch, u)
    e = arch_poly(arch, u) + (ARCH_TOP_OFFSET if top else ARCH_BOTTOM_OFFSET)
    return (x + xoff, Y(e), z)

def arch_tube_fixed(arch):
    return (math.cos(ARCH_ALPHA), 0.0, -math.sin(ARCH_ALPHA))

def add_tube(mesh, points, radius, sides, panel, len_scale, rad_scale,
             col_floor, col_top, caps=True, e1_fixed=None):
    n = len(points)
    if n < 2:
        return
    tans = []
    for i in range(n):
        if i == 0:
            t = sub(points[1], points[0])
        elif i == n - 1:
            t = sub(points[-1], points[-2])
        else:
            t = sub(points[i + 1], points[i - 1])
        tans.append(unit(t))
    frames = []
    prev = e1_fixed
    for i in range(n):
        t = tans[i]
        if prev is not None:
            e1 = sub(prev, mul(t, dot(prev, t)))
            if dot(e1, e1) < 1e-10:
                ref = (0.0, 1.0, 0.0) if abs(t[1]) < 0.85 else (1.0, 0.0, 0.0)
                e1 = cross(t, ref)
        else:
            ref = (0.0, 1.0, 0.0) if abs(t[1]) < 0.85 else (1.0, 0.0, 0.0)
            e1 = cross(t, ref)
        e1 = unit(e1)
        e2 = unit(cross(t, e1))
        frames.append((e1, e2))
        prev = e1
    cum = [0.0]
    for i in range(1, n):
        d = sub(points[i], points[i - 1])
        cum.append(cum[-1] + math.sqrt(dot(d, d)))
    rings = []
    for i in range(n):
        e1, e2 = frames[i]
        ring = []
        for k in range(sides):
            ph = 2.0 * math.pi * k / sides + math.pi / 2.0
            nv = add(mul(e1, math.cos(ph)), mul(e2, math.sin(ph)))
            nv = unit(nv)
            p = add(points[i], mul(nv, radius))
            sh = col_floor + (col_top - col_floor) * (0.5 + 0.5 * nv[1])
            u = ph / (2.0 * math.pi) * (2.0 * math.pi * radius / rad_scale)
            v = cum[i] / len_scale
            ring.append((p, nv, (u, v), shade(sh)))
        rings.append(ring)
    for i in range(n - 1):
        for k in range(sides):
            k2 = (k + 1) % sides
            a = rings[i][k]; b = rings[i][k2]
            c = rings[i + 1][k2]; d = rings[i + 1][k]
            stri(mesh, [a, b, c], panel)
            stri(mesh, [a, c, d], panel)
    if caps:
        for end, sign in ((0, -1.0), (n - 1, 1.0)):
            t = tans[end]
            nv = mul(t, sign)
            center = (points[end], nv, (0.0, cum[end] / len_scale),
                      shade((col_floor + col_top) * 0.5))
            ring = rings[end]
            for k in range(sides):
                a = ring[k]
                b = ring[(k + 1) % sides]
                if sign > 0:
                    stri(mesh, [center, a, b], panel)
                else:
                    stri(mesh, [center, b, a], panel)

def add_sheet(mesh, surf, nu, ns, panel, thickness, uv_scale, col_top, col_bot, col_fn=None):
    """Double-sided thin shell from a parametric surface surf(u, s) -> (x, elev, z)."""
    h = 1e-3
    P = [[None] * (ns + 1) for _ in range(nu + 1)]
    N = [[None] * (ns + 1) for _ in range(nu + 1)]
    UV = [[None] * (ns + 1) for _ in range(nu + 1)]
    for i in range(nu + 1):
        u = i / nu
        u0 = max(0.0, u - h)
        u1 = min(1.0, u + h)
        for j in range(ns + 1):
            s = j / ns
            s0 = max(0.0, s - h)
            s1 = min(1.0, s + h)
            def wp(uu, ss):
                x, e, z = surf(uu, ss)
                return (x, Y(e), z)
            p = wp(u, s)
            pu = sub(wp(u1, s), wp(u0, s))
            ps = sub(wp(u, s1), wp(u, s0))
            n = cross(pu, ps)
            if dot(n, n) < 1e-12:
                n = (0.0, 1.0, 0.0)
            n = unit(n)
            if n[1] < 0.0:
                n = mul(n, -1.0)
            P[i][j] = p
            N[i][j] = n
            UV[i][j] = (p[0] / uv_scale, p[2] / uv_scale)
    ht = thickness * 0.5
    top = [[(add(P[i][j], mul(N[i][j], ht)), N[i][j], UV[i][j],
             shade(col_fn(i / nu, j / ns) if col_fn else col_top))
            for j in range(ns + 1)] for i in range(nu + 1)]
    bot = [[(sub(P[i][j], mul(N[i][j], ht)), mul(N[i][j], -1.0), UV[i][j], shade(col_bot))
            for j in range(ns + 1)] for i in range(nu + 1)]
    for i in range(nu):
        for j in range(ns):
            stri(mesh, [top[i][j], top[i + 1][j], top[i + 1][j + 1]], panel)
            stri(mesh, [top[i][j], top[i + 1][j + 1], top[i][j + 1]], panel)
            stri(mesh, [bot[i][j], bot[i + 1][j], bot[i + 1][j + 1]], panel)
            stri(mesh, [bot[i][j], bot[i + 1][j + 1], bot[i][j + 1]], panel)
    # rim
    col_rim = shade((col_top + col_bot) * 0.5)
    def rim_edge(pa, pb, na, nb):
        pa_t = add(pa, mul(na, ht)); pa_b = sub(pa, mul(na, ht))
        pb_t = add(pb, mul(nb, ht)); pb_b = sub(pb, mul(nb, ht))
        out = unit(cross(sub(pb_t, pa_t), (0.0, 1.0, 0.0)))
        nrim = unit(cross(sub(pb_t, pa_t), na))
        if nrim[1] < 0:
            nrim = mul(nrim, -1.0) if False else nrim
        quad(mesh, [pa_t, pb_t, pb_b, pa_b], nrim, panel,
             [(pa_t[0] / uv_scale, pa_t[2] / uv_scale), (pb_t[0] / uv_scale, pb_t[2] / uv_scale),
              (pb_b[0] / uv_scale, pb_b[2] / uv_scale), (pa_b[0] / uv_scale, pa_b[2] / uv_scale)],
             [col_rim] * 4)
    for i in range(nu):
        rim_edge(P[i][0], P[i + 1][0], N[i][0], N[i + 1][0])
        rim_edge(P[i][ns], P[i + 1][ns], N[i][ns], N[i + 1][ns])
    for j in range(ns):
        rim_edge(P[0][j], P[0][j + 1], N[0][j], N[0][j + 1])
        rim_edge(P[nu][j], P[nu][j + 1], N[nu][j], N[nu][j + 1])

def add_ribbon(mesh, centers, half_widths, normals, panel, urep, col=0.99):
    """Double-sided ribbon strip with a repeated lattice texture (UV v across)."""
    n = len(centers)
    if n < 2:
        return
    c = shade(col)
    for i in range(n - 1):
        c0, c1 = centers[i], centers[i + 1]
        w0, w1 = half_widths[i], half_widths[i + 1]
        n0, n1 = normals[i], normals[i + 1]
        l0 = add(c0, w0); r0 = sub(c0, w0)
        l1 = add(c1, w1); r1 = sub(c1, w1)
        u0 = i / (n - 1) * urep
        u1 = (i + 1) / (n - 1) * urep
        e = [
            (l0, n0, (u0, 0.0), c), (r0, n0, (u0, 1.0), c),
            (r1, n1, (u1, 1.0), c), (l1, n1, (u1, 0.0), c),
        ]
        stri(mesh, [e[0], e[1], e[2]], panel)
        stri(mesh, [e[0], e[2], e[3]], panel)

def desplante_arc(mesh, cx, cz, r_wall, r_out, a0, a1, n_seg, e_bot, ground_tbl, alto, e_max, cap=True):
    """Franja de piedra oscura al pie de muro curvo (textura graderia panel 1, sin caras sobre el muro)."""
    def g_at(a):
        t = (a - a0) / (a1 - a0) * (len(ground_tbl) - 1)
        i = min(len(ground_tbl) - 2, max(0, int(math.floor(t))))
        f = min(1.0, max(0.0, t - i))
        return ground_tbl[i] * (1.0 - f) + ground_tbl[i + 1] * f
    def pt(a, r, e):
        return (cx + r * math.sin(a), Y(e), cz - r * math.cos(a))
    for k in range(n_seg):
        ta = a0 + (a1 - a0) * k / n_seg
        tb = a0 + (a1 - a0) * (k + 1) / n_seg
        ta_t, tb_t = min(e_max, g_at(ta) + alto), min(e_max, g_at(tb) + alto)
        am = 0.5 * (ta + tb)
        quad(mesh, [pt(ta, r_out, e_bot), pt(tb, r_out, e_bot), pt(tb, r_out, tb_t), pt(ta, r_out, ta_t)],
             (math.sin(am), 0.0, -math.cos(am)), 1,
             [(0.0, 0.0), (0.4, 0.0), (0.4, 0.6), (0.0, 0.6)],
             [DESPLANTE_COLOR_B, DESPLANTE_COLOR_B, DESPLANTE_COLOR_T, DESPLANTE_COLOR_T])
        if cap and min(ta_t, tb_t) > e_bot + 0.5:
            quad(mesh, [pt(ta, r_wall, ta_t), pt(tb, r_wall, tb_t), pt(tb, r_out, tb_t), pt(ta, r_out, ta_t)],
                 (0.0, 1.0, 0.0), 1,
                 [(0.0, 0.0), (0.4, 0.0), (0.4, 0.05), (0.0, 0.05)], [DESPLANTE_COLOR_T] * 4)


def desplante_box(mesh, cx, cz, sx, sz, e0, e1, cap=True):
    """Zapata de desplante rectangular (panel 1 con tinte piedra oscura), tapa siempre por encima de la caja interna."""
    x0, x1 = cx - sx / 2.0, cx + sx / 2.0
    z0, z1 = cz - sz / 2.0, cz + sz / 2.0
    yb, yt = Y(e0), Y(e1)
    cb, ct = DESPLANTE_COLOR_B, DESPLANTE_COLOR_T
    uv = [(0.0, 0.0), (sx / 2.4, 0.0), (sx / 2.4, 0.6), (0.0, 0.6)]
    quad(mesh, [(x0, yb, z0), (x1, yb, z0), (x1, yt, z0), (x0, yt, z0)], (0, 0, -1), 1, uv, [cb, cb, ct, ct])
    quad(mesh, [(x0, yb, z1), (x1, yb, z1), (x1, yt, z1), (x0, yt, z1)], (0, 0, 1), 1, uv, [cb, cb, ct, ct])
    quad(mesh, [(x0, yb, z0), (x0, yb, z1), (x0, yt, z1), (x0, yt, z0)], (-1, 0, 0), 1, uv, [cb, cb, ct, ct])
    quad(mesh, [(x1, yb, z0), (x1, yb, z1), (x1, yt, z1), (x1, yt, z0)], (1, 0, 0), 1, uv, [cb, cb, ct, ct])
    if cap:
        quad(mesh, [(x0, yt, z0), (x1, yt, z0), (x1, yt, z1), (x0, yt, z1)], (0, 1, 0), 1,
             [(0.0, 0.0), (sx / 2.4, 0.0), (sx / 2.4, sz / 2.4), (0.0, sz / 2.4)], [ct] * 4)


def build_desplante(mesh, lod):
    """Franjas de piedra oscura al pie de gradas (muro exterior y lados), foro y zapatas."""
    if lod == 0:
        desplante_arc(mesh, GRADA_CX, GRADA_CZ, GRADA_R_OUT + 0.25, GRADA_R_OUT + 0.39,
                      -math.pi / 2, math.pi / 2, 10, MODEL_BOTTOM_ELEV, GRADA_GROUND,
                      DESPLANTE_ALTO, 1664.30, cap=False)
        desplante_arc(mesh, 0.0, FORO_Z1, FORO_APRON_R + 0.05, FORO_APRON_R + 0.60,
                      math.pi / 2, 1.5 * math.pi, 10, MODEL_BOTTOM_ELEV, FORO_GROUND,
                      DESPLANTE_ALTO, FORO_E - 0.10, cap=False)
        for arch in ARCHES:
            for (x, z), foot in zip(arch["ends"], arch["foot_elev"]):
                e1 = max(foot + 0.32, ground_foot(x, z) + DESPLANTE_ALTO)
                desplante_box(mesh, x, z, 2.50 + 0.09, 2.40 + 0.09, MODEL_BOTTOM_ELEV, e1, cap=False)
        return
    seg_g = 20
    desplante_arc(mesh, GRADA_CX, GRADA_CZ, GRADA_R_OUT + 0.25, GRADA_R_OUT + 0.39,
                  -math.pi / 2, math.pi / 2, seg_g, MODEL_BOTTOM_ELEV, GRADA_GROUND,
                  DESPLANTE_ALTO, 1664.30)
    seg_f = 20
    desplante_arc(mesh, 0.0, FORO_Z1, FORO_APRON_R + 0.05, FORO_APRON_R + 0.60,
                  math.pi / 2, 1.5 * math.pi, seg_f, MODEL_BOTTOM_ELEV, FORO_GROUND,
                  DESPLANTE_ALTO, FORO_E - 0.10)
    # faldon interior al pie de las gradas en el piso del foro
    seg_i = 18
    for k in range(seg_i):
        a0 = -math.pi / 2 + math.pi * k / seg_i
        a1 = -math.pi / 2 + math.pi * (k + 1) / seg_i
        r0 = GRADA_R_IN - 0.07
        def ip(a, e):
            return (GRADA_CX + r0 * math.sin(a), Y(e), GRADA_CZ - r0 * math.cos(a))
        quad(mesh, [ip(a0, FORO_E), ip(a1, FORO_E), ip(a1, FORO_E + 0.55), ip(a0, FORO_E + 0.55)],
             (-math.sin(0.5 * (a0 + a1)), 0.0, math.cos(0.5 * (a0 + a1))), 1,
             [(0.0, 0.0), (0.5, 0.0), (0.5, 0.2), (0.0, 0.2)], [DESPLANTE_COLOR_T] * 4)
    # lados escalonados de gradas que miran al foro/ciudad (z = GRADA_CZ + 0.12), bandas no solapadas en x
    tread = (GRADA_R_OUT - GRADA_R_IN) / GRADA_ROWS
    for s_idx, sgn in enumerate((-1, 1)):
        zf = GRADA_CZ + 0.22
        for i in range(GRADA_ROWS):
            xa = sgn * (GRADA_R_IN + i * tread)
            xb = sgn * (GRADA_R_IN + (i + 1) * tread)
            x0, x1 = min(xa, xb), max(xa, xb)
            gt = GRADA_SIDE_GROUND[s_idx][i] + DESPLANTE_ALTO
            top = min(floors_top(i) - 0.1, gt)
            if top <= MODEL_BOTTOM_ELEV + 0.5:
                continue
            quad(mesh, [(x0, Y(MODEL_BOTTOM_ELEV), zf), (x1, Y(MODEL_BOTTOM_ELEV), zf),
                        (x1, Y(top), zf), (x0, Y(top), zf)], (0.0, 0.0, 1.0), 1,
                 [(0.0, 0.0), (0.6, 0.0), (0.6, 0.5), (0.0, 0.5)],
                 [DESPLANTE_COLOR_B, DESPLANTE_COLOR_B, DESPLANTE_COLOR_T, DESPLANTE_COLOR_T])
    # muros laterales del foro (caras exteriores en x = +-(FORO_X + 0.45 + 0.65))
    for s_idx, sgn in enumerate((-1, 1)):
        xw = sgn * (FORO_X + 0.45 + 0.65 + 0.10)
        nrm = (sgn, 0.0, 0.0)
        for k in range(4):
            za = FORO_Z0 + k * 5.0
            zb = za + 5.0
            ga = ground_lin(FORO_LAT_GROUND[s_idx], k, 4)
            gb = ground_lin(FORO_LAT_GROUND[s_idx], k + 1, 4)
            ta = min(FORO_WALL_TOP - 0.1, ga + DESPLANTE_ALTO)
            tb = min(FORO_WALL_TOP - 0.1, gb + DESPLANTE_ALTO)
            quad(mesh, [(xw, Y(MODEL_BOTTOM_ELEV), za), (xw, Y(MODEL_BOTTOM_ELEV), zb),
                        (xw, Y(tb), zb), (xw, Y(ta), za)], nrm, 1,
                 [(0.0, 0.0), (0.8, 0.0), (0.8, 0.5), (0.0, 0.5)],
                 [DESPLANTE_COLOR_B, DESPLANTE_COLOR_B, DESPLANTE_COLOR_T, DESPLANTE_COLOR_T])
    # zapatas de los arcos y bloques de anclaje de tirantes (faldon por encima de la caja interna)
    for arch in ARCHES:
        for (x, z), foot in zip(arch["ends"], arch["foot_elev"]):
            e1 = max(foot + 0.32, ground_foot(x, z) + DESPLANTE_ALTO)
            desplante_box(mesh, x, z, 2.50 + 0.09, 2.40 + 0.09, MODEL_BOTTOM_ELEV, e1)
    seen = set()
    for rec in CABLES:
        idx = rec["idx"]
        if idx in seen:
            continue
        seen.add(idx)
        ax, az = SIMP[idx]
        ag = TERR_SIMP[idx]
        desplante_box(mesh, ax, az, 1.25 + 0.09, 1.25 + 0.09, MODEL_BOTTOM_ELEV, ag + 0.32)


def ground_lin(tbl, pos, nseg):
    t = pos / nseg * (len(tbl) - 1)
    i = min(len(tbl) - 2, max(0, int(math.floor(t))))
    f = min(1.0, max(0.0, t - i))
    return tbl[i] * (1.0 - f) + tbl[i + 1] * f


def floors_top(i):
    fl = grada_floors()
    return fl[i] + 0.20


def ground_foot(x, z):
    for i, arch in enumerate(ARCHES):
        for j, (ax, az) in enumerate(arch["ends"]):
            if abs(ax - x) < 0.01 and abs(az - z) < 0.01:
                return ZAPATA_GROUND[2 * i + j]
    return MODEL_BOTTOM_ELEV + 2.0

# --------------------------------------------------------------------------
# Membrane: saddle between arches + two wings to inclined masts

def build_membrane(mesh, lod):
    nu = 12 if lod == 1 else 8
    ns = 6 if lod == 1 else 4
    uv_scale = 15.0

    def saddle(u, s):
        zb = SADDLE_ZB + SADDLE_BOW * math.sin(math.pi * u)
        zf = SADDLE_ZF - SADDLE_BOW * math.sin(math.pi * u)
        z = zb + (zf - zb) * s
        xl, _ = arch_x_at_z(ARCHES[0], z)
        xr, _ = arch_x_at_z(ARCHES[1], z)
        xl += 1.05
        xr -= 1.05
        x = xl + (xr - xl) * u
        ul = arch_u_at_z(ARCHES[0], z)
        ur = arch_u_at_z(ARCHES[1], z)
        el = arch_poly(ARCHES[0], ul) - MEMBRANE_ATTACH_DROP
        er = arch_poly(ARCHES[1], ur) - MEMBRANE_ATTACH_DROP
        e = el * (1.0 - u) + er * u - SADDLE_SAG * math.sin(math.pi * u)
        return x, e, z

    def lona_col(u, s):
        return 0.90 + 0.08 * math.sin(math.pi * u) * (0.92 + 0.08 * math.sin(math.pi * s))

    add_sheet(mesh, saddle, nu, ns, 3, SHELL_THICKNESS, uv_scale, 0.98, 0.90, col_fn=lona_col)

    for sign, arch in ((-1.0, ARCHES[0]), (1.0, ARCHES[1])):
        def wing(u, s, sign=sign, arch=arch):
            zb = WING_ZB + WING_BOW_Z * math.sin(math.pi * u)
            zf = WING_ZF - WING_BOW_Z * math.sin(math.pi * u)
            z = zb + (zf - zb) * s
            xa, _ = arch_x_at_z(arch, z)
            x_in = xa + sign * 1.05
            x_out = sign * (WING_X - WING_BOW_X * math.sin(math.pi * s))
            x = x_in * (1.0 - u) + x_out * u
            z_inner = WING_ZB + (WING_ZF - WING_ZB) * s
            u_in = arch_u_at_z(arch, z_inner)
            e_in = arch_poly(arch, u_in) - MEMBRANE_ATTACH_DROP
            e_out = (WING_MAST_BACK + (WING_MAST_FRONT - WING_MAST_BACK) * s
                     - WING_SAG_OUTER * math.sin(math.pi * s))
            e = e_in * (1.0 - u) + e_out * u - WING_SAG * math.sin(math.pi * u)
            return x, e, z
        nuw = 10 if lod == 1 else 6
        add_sheet(mesh, wing, nuw, ns, 3, SHELL_THICKNESS, uv_scale, 0.98, 0.90, col_fn=lona_col)

# --------------------------------------------------------------------------
# Graderio en abanico (bloques gris azulado, escaleras claras, pasillo, muros)

def grada_floors():
    fl = [GRADA_E0]
    for i in range(1, GRADA_ROWS):
        if i < GRADA_AISLE:
            fl.append(GRADA_E0 + GRADA_RISE_LOWER * i)
        elif i == GRADA_AISLE:
            fl.append(fl[GRADA_AISLE - 1])
        else:
            fl.append(fl[GRADA_AISLE] + GRADA_RISE_UPPER * (i - GRADA_AISLE))
    return fl

def grada_strips():
    edges = [-90.0]
    strips = []
    for c in GRADA_STAIRS:
        a0 = c - GRADA_STAIR_HALF_DEG
        a1 = c + GRADA_STAIR_HALF_DEG
        strips.append((edges[-1], a0, "block"))
        strips.append((a0, a1, "stair"))
        edges.append(a1)
    strips.append((edges[-1], 90.0, "block"))
    return strips

def grada_point(theta, r, elev):
    return (GRADA_CX + r * math.sin(theta), Y(elev), GRADA_CZ - r * math.cos(theta))

def grada_normal_riser(theta):
    return (-math.sin(theta), 0.0, math.cos(theta))

def arc_wall(mesh, cx, cz, radius, ang0, ang1, e0, e1, seg, panel, uv_scale,
             col0, col1, inward=False):
    for k in range(seg):
        a0 = ang0 + (ang1 - ang0) * k / seg
        a1 = ang0 + (ang1 - ang0) * (k + 1) / seg
        def pt(a, e):
            return (cx + radius * math.sin(a), Y(e), cz - radius * math.cos(a))
        z0 = (cx + radius * math.sin(a0), Y(e0), cz - radius * math.cos(a0))
        z1 = (cx + radius * math.sin(a1), Y(e0), cz - radius * math.cos(a1))
        z2 = (cx + radius * math.sin(a1), Y(e1), cz - radius * math.cos(a1))
        z3 = (cx + radius * math.sin(a0), Y(e1), cz - radius * math.cos(a0))
        sgn = -1.0 if inward else 1.0
        n0 = (sgn * math.sin(a0), 0.0, -sgn * math.cos(a0))
        n1 = (sgn * math.sin(a1), 0.0, -sgn * math.cos(a1))
        c0 = shade(col0); c1 = shade(col1)
        smooth_quad(mesh, [z0, z1, z2, z3], [n0, n1, n1, n0],
                    [(a0 * radius / uv_scale, e0 / uv_scale), (a1 * radius / uv_scale, e0 / uv_scale),
                     (a1 * radius / uv_scale, e1 / uv_scale), (a0 * radius / uv_scale, e1 / uv_scale)],
                    [c0, c0, c1, c1], panel)

def arc_ring(mesh, cx, cz, r0, r1, elev, ang0, ang1, seg, panel, uv_scale, col, up=True):
    for k in range(seg):
        a0 = ang0 + (ang1 - ang0) * k / seg
        a1 = ang0 + (ang1 - ang0) * (k + 1) / seg
        def pt(a, r):
            return (cx + r * math.sin(a), Y(elev), cz - r * math.cos(a))
        p0 = pt(a0, r0); p1 = pt(a1, r0); p2 = pt(a1, r1); p3 = pt(a0, r1)
        n = (0.0, 1.0, 0.0) if up else (0.0, -1.0, 0.0)
        c = shade(col)
        quad(mesh, [p0, p1, p2, p3], n, panel,
             [(a0 * r0 / uv_scale, r0 / uv_scale), (a1 * r0 / uv_scale, r0 / uv_scale),
              (a1 * r1 / uv_scale, r1 / uv_scale), (a0 * r1 / uv_scale, r1 / uv_scale)],
             [c, c, c, c])

def add_oriented_box(mesh, cx, cz, ang, rcenter, wt, dr, e0, e1, panel, uv_scale, col_b, col_t):
    """Caja vertical girada radialmente alrededor de (cx, cz), sin cara inferior."""
    rad = (math.sin(ang), 0.0, -math.cos(ang))
    tan = (math.cos(ang), 0.0, math.sin(ang))
    def P(s, t, e):
        return (cx + (rcenter + s) * rad[0] + t * tan[0], Y(e),
                cz + (rcenter + s) * rad[2] + t * tan[2])
    def col(e):
        t = clamp((e - e0) / (e1 - e0), 0.0, 1.0) if e1 > e0 else 1.0
        return shade(col_b + (col_t - col_b) * t)
    for sgn in (-1.0, 1.0):
        s = sgn * dr * 0.5
        pts = [P(s, -wt * 0.5, e0), P(s, wt * 0.5, e0),
               P(s, wt * 0.5, e1), P(s, -wt * 0.5, e1)]
        n = (rad[0] * sgn, 0.0, rad[2] * sgn)
        quad(mesh, pts, n, panel,
             [(-wt * 0.5 / uv_scale, e0 / uv_scale), (wt * 0.5 / uv_scale, e0 / uv_scale),
              (wt * 0.5 / uv_scale, e1 / uv_scale), (-wt * 0.5 / uv_scale, e1 / uv_scale)],
             [col(e0), col(e0), col(e1), col(e1)])
    for tsgn in (-1.0, 1.0):
        t = tsgn * wt * 0.5
        pts = [P(-dr * 0.5, t, e0), P(dr * 0.5, t, e0),
               P(dr * 0.5, t, e1), P(-dr * 0.5, t, e1)]
        n = (tan[0] * tsgn, 0.0, tan[2] * tsgn)
        quad(mesh, pts, n, panel,
             [(-dr * 0.5 / uv_scale, e0 / uv_scale), (dr * 0.5 / uv_scale, e0 / uv_scale),
              (dr * 0.5 / uv_scale, e1 / uv_scale), (-dr * 0.5 / uv_scale, e1 / uv_scale)],
             [col(e0), col(e0), col(e1), col(e1)])
    pts = [P(-dr * 0.5, -wt * 0.5, e1), P(dr * 0.5, -wt * 0.5, e1),
           P(dr * 0.5, wt * 0.5, e1), P(-dr * 0.5, wt * 0.5, e1)]
    quad(mesh, pts, (0.0, 1.0, 0.0), panel,
         [(-dr * 0.5 / uv_scale, -wt * 0.5 / uv_scale), (dr * 0.5 / uv_scale, -wt * 0.5 / uv_scale),
          (dr * 0.5 / uv_scale, wt * 0.5 / uv_scale), (-dr * 0.5 / uv_scale, wt * 0.5 / uv_scale)],
         [col(e1)] * 4)

def build_grada(mesh, lod):
    floors = grada_floors()
    tread = (GRADA_R_OUT - GRADA_R_IN) / GRADA_ROWS
    radii = [GRADA_R_IN + i * tread for i in range(GRADA_ROWS + 1)]
    uv_scale = 4.0
    uvw = 2.2
    seg_block = 3 if lod == 1 else 2
    strips = grada_strips()
    for (a0, a1, kind) in strips:
        nseg = 1 if kind == "stair" else seg_block
        angs = [math.radians(a0 + (a1 - a0) * k / nseg) for k in range(nseg + 1)]
        for i in range(GRADA_ROWS):
            r0 = radii[i]; r1 = radii[i + 1]
            e0 = floors[i]
            e1 = floors[i + 1] if i + 1 < GRADA_ROWS else floors[i]
            is_stair = kind == "stair"
            tread_panel = 2 if (is_stair or i == GRADA_AISLE) else 1
            riser_panel = 2 if (is_stair or i == GRADA_AISLE) else 1
            ct = 1.0 if tread_panel == 2 else 0.96
            cr = 0.94 if riser_panel == 2 else 0.86
            for j in range(nseg):
                ta = angs[j]; tb = angs[j + 1]
                # tread
                p0 = grada_point(ta, r0, e0); p1 = grada_point(tb, r0, e0)
                p2 = grada_point(tb, r1, e0); p3 = grada_point(ta, r1, e0)
                nrm = [(0.0, 1.0, 0.0)] * 4
                uvs = [(ta * r0 / uv_scale, r0 / uv_scale), (tb * r0 / uv_scale, r0 / uv_scale),
                       (tb * r1 / uv_scale, r1 / uv_scale), (ta * r1 / uv_scale, r1 / uv_scale)]
                smooth_quad(mesh, [p0, p1, p2, p3], nrm, uvs, [shade(ct)] * 4, tread_panel)
                # riser at outer edge of this row
                if i + 1 < GRADA_ROWS and e1 > e0 + 1e-9:
                    q0 = grada_point(ta, r1, e0); q1 = grada_point(tb, r1, e0)
                    q2 = grada_point(tb, r1, e1); q3 = grada_point(ta, r1, e1)
                    nr = [grada_normal_riser(ta), grada_normal_riser(tb),
                          grada_normal_riser(tb), grada_normal_riser(ta)]
                    uv2 = [(ta * r1 / uv_scale, e0 / uv_scale), (tb * r1 / uv_scale, e0 / uv_scale),
                           (tb * r1 / uv_scale, e1 / uv_scale), (ta * r1 / uv_scale, e1 / uv_scale)]
                    smooth_quad(mesh, [q0, q1, q2, q3], nr, uv2, [shade(cr)] * 4, riser_panel)
        # inner riser down to foro/base at r_in for front-facing boundary
        if kind == "block":
            for j in range(nseg):
                ta = angs[j]; tb = angs[j + 1]
                p0 = grada_point(ta, GRADA_R_IN, FORO_E); p1 = grada_point(tb, GRADA_R_IN, FORO_E)
                p2 = grada_point(tb, GRADA_R_IN, floors[0]); p3 = grada_point(ta, GRADA_R_IN, floors[0])
                nr = [grada_normal_riser(ta), grada_normal_riser(tb),
                      grada_normal_riser(tb), grada_normal_riser(ta)]
                smooth_quad(mesh, [p0, p1, p2, p3], nr,
                            [(ta * GRADA_R_IN / uv_scale, FORO_E / uv_scale),
                             (tb * GRADA_R_IN / uv_scale, FORO_E / uv_scale),
                             (tb * GRADA_R_IN / uv_scale, floors[0] / uv_scale),
                             (ta * GRADA_R_IN / uv_scale, floors[0] / uv_scale)],
                            [shade(0.82)] * 4, 2)
    # outer retaining wall arc + top cap
    top_cap = floors[-1] + 0.35
    seg = 28 if lod == 1 else 16
    arc_wall(mesh, GRADA_CX, GRADA_CZ, GRADA_R_OUT + 0.25, -math.pi / 2, math.pi / 2,
             MODEL_BOTTOM_ELEV, top_cap, seg, 0, uvw, 0.76, 0.98)
    arc_ring(mesh, GRADA_CX, GRADA_CZ, GRADA_R_OUT - 0.1, GRADA_R_OUT + 0.55, top_cap,
             -math.pi / 2, math.pi / 2, seg, 2, 2.8, 0.90, up=True)
    arc_wall(mesh, GRADA_CX, GRADA_CZ, GRADA_R_OUT - 0.1, -math.pi / 2, math.pi / 2,
             floors[-1], top_cap, seg, 0, uvw, 0.90, 0.98, inward=True)
    # white lattice railing on top of the outer wall (alpha-cut celosia)
    rrail = GRADA_R_OUT + 0.25
    nrail = 24 if lod == 1 else 14
    c_rail = []
    w_rail = []
    n_rail = []
    for k in range(nrail + 1):
        a = -math.pi / 2 + math.pi * k / nrail
        c_rail.append((GRADA_CX + rrail * math.sin(a), Y(top_cap + 0.40),
                       GRADA_CZ - rrail * math.cos(a)))
        w_rail.append((0.0, 0.40, 0.0))
        n_rail.append((math.sin(a), 0.0, -math.cos(a)))
    add_ribbon(mesh, c_rail, w_rail, n_rail, 5, 70.0 if lod == 1 else 44.0, 0.99)
    # stepped side walls facing the city at z = GRADA_CZ (+ slight offset)
    zface = GRADA_CZ + 0.12
    for sgn in (-1.0, 1.0):
        for i in range(GRADA_ROWS):
            xa = sgn * radii[i]
            xb = sgn * radii[i + 1]
            x0, x1 = (xa, xb) if xa < xb else (xb, xa)
            top = floors[i] + 0.20
            p0 = (x0, Y(MODEL_BOTTOM_ELEV), zface); p1 = (x1, Y(MODEL_BOTTOM_ELEV), zface)
            p2 = (x1, Y(top), zface); p3 = (x0, Y(top), zface)
            n = (0.0, 0.0, 1.0)
            quad(mesh, [p0, p1, p2, p3], n, 0,
                 [(x0 / uvw, MODEL_BOTTOM_ELEV / uvw), (x1 / uvw, MODEL_BOTTOM_ELEV / uvw),
                  (x1 / uvw, top / uvw), (x0 / uvw, top / uvw)],
                 [shade(0.74), shade(0.74), shade(0.97), shade(0.97)])
            # small top cap of the stepped wall
            q0 = (x0, Y(top), zface); q1 = (x1, Y(top), zface)
            q2 = (x1, Y(top), zface + 0.42); q3 = (x0, Y(top), zface + 0.42)
            quad(mesh, [q0, q1, q2, q3], (0.0, 1.0, 0.0), 2,
                 [(x0 / uvw, zface / uvw), (x1 / uvw, zface / uvw),
                  (x1 / uvw, (zface + 0.42) / uvw), (x0 / uvw, (zface + 0.42) / uvw)],
                 [shade(0.90)] * 4)

# --------------------------------------------------------------------------
# Stage and lower semicircular foro

def build_stage_foro(mesh, lod):
    seg = 28 if lod == 1 else 16
    uv_scale = 4.0
    uvw = 2.2
    # main foro floor rectangle
    x0, x1 = -FORO_X, FORO_X
    z0, z1 = FORO_Z0, FORO_Z1
    quad(mesh, [(x0, Y(FORO_E), z0), (x1, Y(FORO_E), z0), (x1, Y(FORO_E), z1), (x0, Y(FORO_E), z1)],
         (0.0, 1.0, 0.0), 2,
         [(x0 / uv_scale, z0 / uv_scale), (x1 / uv_scale, z0 / uv_scale),
          (x1 / uv_scale, z1 / uv_scale), (x0 / uv_scale, z1 / uv_scale)],
         [shade(0.68)] * 4)
    # piso del semicirculo interior de la grada (bajo la mitad trasera del escenario)
    for k in range(seg):
        a0 = -math.pi / 2 + math.pi * k / seg
        a1 = -math.pi / 2 + math.pi * (k + 1) / seg
        c = (GRADA_CX, Y(FORO_E), GRADA_CZ)
        p0 = (GRADA_CX + GRADA_R_IN * math.sin(a0), Y(FORO_E),
              GRADA_CZ - GRADA_R_IN * math.cos(a0))
        p1 = (GRADA_CX + GRADA_R_IN * math.sin(a1), Y(FORO_E),
              GRADA_CZ - GRADA_R_IN * math.cos(a1))
        entries = [
            (c, (0.0, 1.0, 0.0), (c[0] / uv_scale, c[2] / uv_scale), shade(0.68)),
            (p0, (0.0, 1.0, 0.0), (p0[0] / uv_scale, p0[2] / uv_scale), shade(0.68)),
            (p1, (0.0, 1.0, 0.0), (p1[0] / uv_scale, p1[2] / uv_scale), shade(0.68)),
        ]
        stri(mesh, entries, 2)
    # semicircular apron at front, open to city
    cz = FORO_Z1
    ang0, ang1 = -math.pi / 2, math.pi / 2
    arc0, arc1 = math.pi / 2, 3.0 * math.pi / 2
    cx = 0.0
    for k in range(seg):
        a0 = ang0 + (ang1 - ang0) * k / seg
        a1 = ang0 + (ang1 - ang0) * (k + 1) / seg
        c = (cx, Y(FORO_E), cz)
        p0 = (cx + FORO_APRON_R * math.sin(a0), Y(FORO_E), cz + FORO_APRON_R * math.cos(a0))
        p1 = (cx + FORO_APRON_R * math.sin(a1), Y(FORO_E), cz + FORO_APRON_R * math.cos(a1))
        entries = []
        for p, a in ((c, (a0 + a1) * 0.5), (p0, a0), (p1, a1)):
            entries.append((p, (0.0, 1.0, 0.0), (p[0] / uv_scale, p[2] / uv_scale), shade(0.68)))
        stri(mesh, entries, 2)
    # low curb around apron arc
    arc_wall(mesh, cx, cz, FORO_APRON_R + 0.05, arc0, arc1, FORO_E, FORO_E + 0.32,
             seg, 0, uvw, 0.86, 0.98)
    arc_ring(mesh, cx, cz, FORO_APRON_R - 0.30, FORO_APRON_R + 0.05, FORO_E + 0.32,
             arc0, arc1, seg, 2, 2.8, 0.90)
    # curved retaining wall under apron (facing city)
    arc_wall(mesh, cx, cz, FORO_APRON_R + 0.05, arc0, arc1, MODEL_BOTTOM_ELEV, FORO_E,
             seg, 0, uvw, 0.74, 0.96)
    if lod == 1:
        # pilastras de cantera que articulan el muro curvo del foro
        for deg in (-58.0, 0.0, 58.0):
            a = math.pi + math.radians(deg)
            add_oriented_box(mesh, cx, cz, a, FORO_APRON_R + 0.27, 1.45, 0.62,
                             MODEL_BOTTOM_ELEV, FORO_E - 0.12, 0, uvw, 0.74, 0.98)
    # green stone lateral walls flanking stage/foro with light caps and buttresses
    wall_x = FORO_X + 0.45
    wall_t = 1.30
    zc = (FORO_Z0 + FORO_Z1) * 0.5
    zlen = FORO_Z1 - FORO_Z0
    for sgn in (-1.0, 1.0):
        add_box(mesh, sgn * wall_x, zc, wall_t, zlen, MODEL_BOTTOM_ELEV, FORO_WALL_TOP,
                0, uvw, 0.74, 0.98)
        add_box(mesh, sgn * wall_x, zc, wall_t + 0.35, zlen + 0.35,
                FORO_WALL_TOP, FORO_WALL_TOP + 0.22, 2, 2.8, 0.90, 0.98)
    # stage drum and white circular top
    for k in range(seg):
        a0 = 2.0 * math.pi * k / seg
        a1 = 2.0 * math.pi * (k + 1) / seg
        p0 = (STAGE_CX + STAGE_R * math.sin(a0), Y(FORO_E), STAGE_CZ - STAGE_R * math.cos(a0))
        p1 = (STAGE_CX + STAGE_R * math.sin(a1), Y(FORO_E), STAGE_CZ - STAGE_R * math.cos(a1))
        p2 = (STAGE_CX + STAGE_R * math.sin(a1), Y(STAGE_TOP), STAGE_CZ - STAGE_R * math.cos(a1))
        p3 = (STAGE_CX + STAGE_R * math.sin(a0), Y(STAGE_TOP), STAGE_CZ - STAGE_R * math.cos(a0))
        am = (a0 + a1) * 0.5
        n = (math.sin(am), 0.0, -math.cos(am))
        quad(mesh, [p0, p1, p2, p3], n, 2,
             [(a0 * STAGE_R / uv_scale, FORO_E / uv_scale), (a1 * STAGE_R / uv_scale, FORO_E / uv_scale),
              (a1 * STAGE_R / uv_scale, STAGE_TOP / uv_scale), (a0 * STAGE_R / uv_scale, STAGE_TOP / uv_scale)],
             [shade(0.84), shade(0.84), shade(0.95), shade(0.95)])
    center = (STAGE_CX, Y(STAGE_TOP), STAGE_CZ)
    for k in range(seg):
        a0 = 2.0 * math.pi * k / seg
        a1 = 2.0 * math.pi * (k + 1) / seg
        p0 = (STAGE_CX + STAGE_R * math.sin(a0), Y(STAGE_TOP), STAGE_CZ - STAGE_R * math.cos(a0))
        p1 = (STAGE_CX + STAGE_R * math.sin(a1), Y(STAGE_TOP), STAGE_CZ - STAGE_R * math.cos(a1))
        entries = [
            (center, (0, 1, 0), (STAGE_CX / uv_scale, STAGE_CZ / uv_scale), shade(1.0)),
            (p0, (0, 1, 0), (p0[0] / uv_scale, p0[2] / uv_scale), shade(1.0)),
            (p1, (0, 1, 0), (p1[0] / uv_scale, p1[2] / uv_scale), shade(1.0)),
        ]
        stri(mesh, entries, 2)

# --------------------------------------------------------------------------
# White lattice arches, two curved lattice beams, inclined masts, cables, footings

def arch_stations(arch, step):
    us = []
    k = -ARCH_HALF
    while k <= ARCH_HALF + 1e-6:
        us.append(round(k, 6))
        k += step
    if us[-1] < ARCH_HALF - 1e-6:
        us.append(ARCH_HALF)
    peak = max(
        ((arch_poly(arch, -ARCH_HALF + i * 0.1), -ARCH_HALF + i * 0.1)
         for i in range(int(2 * ARCH_HALF / 0.1) + 1))
    )[1]
    us.append(round(peak, 4))
    out = sorted(set(us))
    # remove near-duplicate rounds
    clean = []
    for u in out:
        if not clean or abs(u - clean[-1]) > 1e-4:
            clean.append(u)
    return clean

def build_arches(mesh, lod):
    step = 12.0 if lod == 1 else 15.0
    for arch in ARCHES:
        stations = arch_stations(arch, step)
        fixed = arch_tube_fixed(arch)
        if lod == 0:
            # lod0: celosia como textura con transparencia sobre dos bandas cruzadas
            centers = []
            for u in stations:
                x, z = arch_plan(arch, u)
                ecenter = arch_poly(arch, u) + 0.5 * (ARCH_TOP_OFFSET + ARCH_BOTTOM_OFFSET)
                centers.append((x, Y(ecenter), z))
            half_v = 0.5 * (ARCH_TOP_OFFSET - ARCH_BOTTOM_OFFSET + 2.0 * ARCH_CHORD_R)
            half_w = ARCH_CHORD_OFFSET + ARCH_CHORD_R
            add_ribbon(mesh, centers, [(0.0, half_v, 0.0)] * len(centers),
                       [fixed] * len(centers), 5, 10.0, 0.99)
            nrm = []
            for i in range(len(centers)):
                if i == 0:
                    tang = sub(centers[1], centers[0])
                elif i == len(centers) - 1:
                    tang = sub(centers[-1], centers[-2])
                else:
                    tang = sub(centers[i + 1], centers[i - 1])
                tang = unit(tang)
                n = cross(tang, fixed)
                if dot(n, n) < 1e-12:
                    n = (0.0, 1.0, 0.0)
                nrm.append(unit(n))
            add_ribbon(mesh, centers, [mul(fixed, half_w)] * len(centers),
                       nrm, 5, 10.0, 0.99)
        else:
            # lod1: cordones principales y diagonales de tubo blanco
            for xoff in (-ARCH_CHORD_OFFSET, ARCH_CHORD_OFFSET):
                for top in (True, False):
                    pts = [arch_node(arch, u, xoff, top) for u in stations]
                    add_tube(mesh, pts, ARCH_CHORD_R, 3, 4, 2.5, 0.6, 0.82, 1.0,
                             caps=True, e1_fixed=fixed)
            # marcos de atado en cada estacion (caras superior e inferior)
            for u in stations:
                for top in (True, False):
                    pa = arch_node(arch, u, -ARCH_CHORD_OFFSET, top)
                    pb = arch_node(arch, u, ARCH_CHORD_OFFSET, top)
                    add_tube(mesh, [pa, pb], 0.12, 3, 4, 1.5, 0.4, 0.80, 0.96, caps=False)
            # celosia en X en las dos caras laterales del cajon
            for i in range(len(stations) - 1):
                u0, u1 = stations[i], stations[i + 1]
                for xoff in (-ARCH_CHORD_OFFSET, ARCH_CHORD_OFFSET):
                    for pa, pb in (
                        (arch_node(arch, u0, xoff, True), arch_node(arch, u1, xoff, False)),
                        (arch_node(arch, u0, xoff, False), arch_node(arch, u1, xoff, True)),
                    ):
                        add_tube(mesh, [pa, pb], ARCH_DIAG_R, 3, 4, 1.5, 0.35, 0.80, 0.96, caps=False)
                if i % 2:
                    ua, ub = u1, u0
                else:
                    ua, ub = u0, u1
                for top in (True, False):
                    pa = arch_node(arch, ua, -ARCH_CHORD_OFFSET, top)
                    pb = arch_node(arch, ub, ARCH_CHORD_OFFSET, top)
                    add_tube(mesh, [pa, pb], 0.12, 3, 4, 1.5, 0.35, 0.80, 0.96, caps=False)

def build_crossbeams(mesh, lod):
    bay = 5 if lod == 1 else 4
    for zb in BEAM_Z:
        _xl, ul = arch_x_at_z(ARCHES[0], zb)
        _xr, ur = arch_x_at_z(ARCHES[1], zb)
        xl, _ = arch_x_at_z(ARCHES[0], zb)
        xr, _ = arch_x_at_z(ARCHES[1], zb)
        top_l = arch_poly(ARCHES[0], ul) + BEAM_TOP_OFFSET
        top_r = arch_poly(ARCHES[1], ur) + BEAM_TOP_OFFSET
        def node(t, top=True):
            x = xl + (xr - xl) * t
            base = top_l + (top_r - top_l) * t
            ytop = base - BEAM_SAG * math.sin(math.pi * t)
            ybot = ytop - BEAM_DEPTH
            e = ytop if top else ybot
            return (x, Y(e), zb)
        ts = [i / bay for i in range(bay + 1)]
        if lod == 0:
            centers = []
            half_v = BEAM_DEPTH * 0.5 + BEAM_CHORD_R
            for t in ts:
                xt = xl + (xr - xl) * t
                base = top_l + (top_r - top_l) * t
                ytop = base - BEAM_SAG * math.sin(math.pi * t)
                centers.append((xt, Y(ytop - BEAM_DEPTH * 0.5), zb))
            add_ribbon(mesh, centers, [(0.0, half_v, 0.0)] * len(centers),
                       [(0.0, 0.0, 1.0)] * len(centers), 5, 4.0, 0.99)
        else:
            for top in (True, False):
                pts = [node(t, top) for t in ts]
                add_tube(mesh, pts, BEAM_CHORD_R, 3, 4, 2.0, 0.5, 0.82, 1.0,
                         caps=True, e1_fixed=(0.0, 0.0, 1.0))
            for i in range(bay):
                t0, t1 = ts[i], ts[i + 1]
                for pa, pb in ((node(t0, True), node(t1, False)),
                               (node(t0, False), node(t1, True))):
                    add_tube(mesh, [pa, pb], BEAM_DIAG_R, 3, 4, 1.5, 0.35, 0.80, 0.96, caps=False)
            for t in (0.0, 1.0):
                add_tube(mesh, [node(t, True), node(t, False)], 0.095, 3, 4, 1.5, 0.4,
                         0.80, 0.96, caps=False, e1_fixed=(0.0, 0.0, 1.0))

def add_lattice_mast(mesh, base, top, lod):
    b = (base[0], Y(base[1]), base[2])
    t = (top[0], Y(top[1]), top[2])
    axis = sub(t, b)
    L = math.sqrt(dot(axis, axis))
    ax = unit(axis)
    ref = (0.0, 1.0, 0.0) if abs(ax[1]) < 0.85 else (1.0, 0.0, 0.0)
    e1 = unit(cross(ax, ref))
    e2 = unit(cross(ax, e1))
    if lod == 0:
        centers = [add(b, mul(ax, L * j / 3.0)) for j in range(4)]
        hw = 0.68
        add_ribbon(mesh, centers, [mul(e1, hw)] * len(centers),
                   [e2] * len(centers), 5, 4.0, 0.99)
        add_ribbon(mesh, centers, [mul(e2, hw)] * len(centers),
                   [e1] * len(centers), 5, 4.0, 0.99)
    else:
        rad = 0.95
        stations = 3
        def corner(k, j):
            a = 2.0 * math.pi * k / 3.0 + math.pi / 2.0
            off = add(mul(e1, rad * math.cos(a)), mul(e2, rad * math.sin(a)))
            c = add(b, mul(ax, L * j / (stations - 1)))
            return add(c, off)
        for k in range(3):
            pts = [corner(k, j) for j in range(stations)]
            add_tube(mesh, pts, 0.14, 3, 4, 1.5, 0.4, 0.82, 1.0, caps=True)
        for j in range(stations - 1):
            for k in range(3):
                k2 = (k + 1) % 3
                if (j + k) % 2:
                    pa, pb = corner(k, j), corner(k2, j + 1)
                else:
                    pa, pb = corner(k2, j), corner(k, j + 1)
                add_tube(mesh, [pa, pb], 0.075, 3, 4, 1.2, 0.3, 0.78, 0.94, caps=False)

def build_arches_and_steel(mesh, lod):
    build_arches(mesh, lod)
    build_crossbeams(mesh, lod)
    # inclined lattice masts and cables
    for m in MASTS:
        base = (m['bx'], m['ground'] - 1.2, m['bz'])
        top = (m['tx'], m['top'], m['tz'])
        add_lattice_mast(mesh, base, top, lod)
    seen = set()
    for rec in CABLES:
        idx = rec['idx']
        ax, az = SIMP[idx]
        ag = TERR_SIMP[idx]
        if idx not in seen:
            seen.add(idx)
            add_box(mesh, ax, az, 1.25, 1.25, ag - 1.2, ag + 0.25, 2, 2.4, 0.74, 0.96)
        m = MASTS[rec['mast']]
        p0 = (m['tx'], Y(m['top'] - 0.20), m['tz'])
        p1 = (ax, Y(ag + 0.25), az)
        add_tube(mesh, [p0, p1], 0.035, 3, 4, 2.0, 0.4, 0.85, 0.98, caps=False)
    # four concrete footings 2.40 x 2.50 m under the arch feet
    for arch in ARCHES:
        for (x, z), foot in zip(arch["ends"], arch["foot_elev"]):
            add_box(mesh, x, z, 2.50, 2.40, foot - 2.55, foot + 0.25, 2, 2.4, 0.70, 0.95)

def build_model(lod):
    mesh = Mesh()
    build_membrane(mesh, lod)
    build_grada(mesh, lod)
    build_stage_foro(mesh, lod)
    build_desplante(mesh, lod)
    build_arches_and_steel(mesh, lod)
    return mesh

# --------------------------------------------------------------------------
# GLB writer (identity node, procedural PNG textures embedded)

def write_glb(path, mesh, panels, textures):
    used = sorted({p for *_, p in mesh.tris})
    if used != sorted(textures):
        raise SystemExit(f"texture/panel mismatch {used} {sorted(textures)}")
    index_map = {}
    verts = []
    remap = []
    for i in range(len(mesh.pos)):
        key = (
            tuple(round(v, 5) for v in mesh.pos[i]),
            tuple(round(v, 5) for v in mesh.nrm[i]),
            int(mesh.panel[i]),
            tuple(round(v, 5) for v in mesh.uv[i]),
            tuple(mesh.col[i]),
        )
        vid = index_map.get(key)
        if vid is None:
            vid = len(verts)
            index_map[key] = vid
            verts.append((
                mesh.pos[i], mesh.nrm[i], int(mesh.panel[i]), mesh.uv[i], mesh.col[i]
            ))
        remap.append(vid)
    n_verts = len(verts)
    pos_blob = bytearray()
    nrm_blob = bytearray()
    uv_blob = bytearray()
    col_blob = bytearray()
    pan_blob = bytearray()
    for p, n, panel, uv, col in verts:
        pos_blob.extend(struct.pack("<3f", p[0], p[1], p[2]))
        nq = [max(-127, min(127, int(round(clamp(c, -1.0, 1.0) * 127.0)))) for c in n]
        nrm_blob.extend(struct.pack("<3b", *nq))
        uv_blob.extend(struct.pack("<2f", uv[0], uv[1]))
        col_blob.extend(bytes(max(0, min(255, int(c))) for c in col))
        pan_blob.append(int(panel))
    idx_comp = 5123 if n_verts <= 65535 else 5125
    idx_fmt = "H" if idx_comp == 5123 else "I"
    index_blobs = []
    for panel in used:
        inds = [remap[i] for tri in mesh.tris if tri[3] == panel for i in tri[:3]]
        index_blobs.append(struct.pack("<" + idx_fmt * len(inds), *inds))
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
        if target is not None:
            item["target"] = target
        buffer_views.append(item)
        return len(buffer_views) - 1
    xs = [v[0][0] for v in verts]
    ys = [v[0][1] for v in verts]
    zs = [v[0][2] for v in verts]
    pos_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(pos_blob, 34962),
        "componentType": 5126, "normalized": False, "count": n_verts,
        "type": "VEC3",
        "min": [min(xs), min(ys), min(zs)],
        "max": [max(xs), max(ys), max(zs)],
    })
    nrm_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(nrm_blob, 34962),
        "componentType": 5120, "normalized": True, "count": n_verts,
        "type": "VEC3",
    })
    uv_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(uv_blob, 34962),
        "componentType": 5126, "normalized": False, "count": n_verts,
        "type": "VEC2",
    })
    col_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(col_blob, 34962),
        "componentType": 5121, "normalized": True, "count": n_verts,
        "type": "VEC4",
    })
    pan_acc = len(accessors)
    accessors.append({
        "bufferView": add_view(pan_blob, 34962),
        "componentType": 5121, "normalized": False, "count": n_verts,
        "type": "SCALAR",
    })
    primitives = []
    for i, panel in enumerate(used):
        blob = index_blobs[i]
        v_idx = add_view(blob, 34963)
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": v_idx, "componentType": idx_comp,
            "count": len(blob) // (2 if idx_comp == 5123 else 4),
            "type": "SCALAR",
        })
        primitives.append({
            "attributes": {
                "POSITION": pos_acc, "NORMAL": nrm_acc, "TEXCOORD_0": uv_acc,
                "COLOR_0": col_acc, "_PANEL": pan_acc,
            },
            "indices": acc_idx,
            "material": i,
            "mode": 4,
        })
    images = []
    materials = []
    textures_json = []
    for i, panel in enumerate(used):
        name, png, _size = textures[panel]
        images.append({
            "name": name, "mimeType": "image/png",
            "bufferView": add_view(png),
        })
        metal, rough, double_sided = MAT[panel]
        factor = MURO_COLOR_FACTOR if panel == 0 else (GRADA_COLOR_FACTOR if panel == 1 else (1.0, 1.0, 1.0))
        pbr = {
            "baseColorFactor": [float(v) for v in factor] + [1.0],
            "baseColorTexture": {"index": i},
            "metallicFactor": metal,
            "roughnessFactor": rough,
        }
        m = {
            "name": panels[panel],
            "pbrMetallicRoughness": pbr,
        }
        if double_sided:
            m["doubleSided"] = True
        if panel == 5:
            m["alphaMode"] = "MASK"
            m["alphaCutoff"] = 0.30
        materials.append(m)
        textures_json.append({"sampler": 0, "source": i})
    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca/geometry/auditorio-guelaguetza.py",
            "copyright": "Oaxaca 3D. CC-BY-4.0. Original schematic geometry and procedural textures.",
        },
        "extensionsUsed": ["KHR_mesh_quantization"],
        "extensionsRequired": ["KHR_mesh_quantization"],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": path.parent.name}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "textures": textures_json,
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
    return len(out), n_verts, len(mesh.tris)


def write_meta(path):
    doc = {
        "version": 1,
        "id": "auditorio-guelaguetza",
        "name": "Auditorio Guelaguetza y su velaria",
        "city_id": CITY,
        "center": CENTER,
        "heading_deg": HEADING_DEG,
        "height_m": HEIGHT_M,
        "height_source": "https://oaxaca.quadratin.com.mx/Colocaran-velaria-en-el-auditorio-Guelaguetza-el-29-de-febrero-Sinfra/",
        "author": AUTHOR,
        "license": LICENSE,
        "units": "m",
        "up": "Y",
        "base_y": 0,
        "lod0": "lod0.glb",
        "lod1": "lod1.glb",
        "y_min": -28.26,
        "y_max": 26.7823,
        "attributes": ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"],
        "panels": {str(k): v for k, v in sorted(PANELS.items())},
        "hide_ids": [174857],
        "osm_way_id": 71697237,
        "dataset_edificio_id": 174857,
        "source": (
            "OpenStreetMap way 71697237 (ODbL 1.0, huella); INEGI Modelo Digital de Elevacion "
            "de superficie y terreno 1.5 m (edicion 2019-2021, imagenes 2017-2018) para la "
            "cota de superficie 1690.09 m s. n. m.; relieve del atlas z13 (public/data/dem, "
            "terreno INEGI) para el punto de apoyo; Sinfra via Quadratin Oaxaca (2016) para "
            "los arcos de 120 m de claro, 55 m de alto desde su base mas baja y zapatas de "
            "2.40 x 2.50 m; Overture Maps Foundation (ODbL) edificio 174857 en "
            "public/data/city.pmtiles; forma de velaria, arcos de celosia, vigas curvas, "
            "gradas, escenario, foro y mastiles interpretada de fotos de Wikimedia Commons "
            "(solo consulta de proporciones y color, sin copiar imagenes)."
        ),
        "attribution": (
            "(c) OpenStreetMap contributors (ODbL 1.0); (c) Overture Maps Foundation (ODbL); "
            "INEGI Modelos Digitales de Elevacion 1.5 m (2019-2021); Copernicus DEM GLO-30 "
            "(COP-DEM GLO-30); Secretaria de las Infraestructuras y el Ordenamiento Territorial "
            "Sustentable (Sinfra), declaraciones a Quadratin Oaxaca (2016). Fotos de referencia de "
            "Wikimedia Commons (CC BY-SA 3.0 y CC BY-SA 4.0) solo consultadas; no se "
            "incluyen en el modelo ni en las texturas."
        ),
        "support": {
            "semiancho_m": 44.0,
            "clearance_m": 0.4,
            "atlas_sample_max_elevation_m": 1662.91,
            "datum_elevation_m": 1663.31,
            "atlas_max_inside_footprint_m": 1662.6,
            "model_top_elevation_m": 1690.09,
            "model_bottom_elevation_m": 1635.05,
            "height_span_m": 55.04,
            "note": (
                "y=0 es el plano de apoyo en el punto mas alto muestreado por highestGround "
                "(5x5 con semianchoM=44 en ciudad.json, maximo en (-44,+44) ENU a 1662.91 m) "
                "mas 0.4 m. Muros de cantera, foro, zapatas y cimentaciones bajan hasta 1635.05 m, "
                "por debajo del terreno mas bajo del atlas y de INEGI (1637.65 m); gradas, escenario, "
                "foro y lona quedan por encima del relieve del atlas y de INEGI. La cota superior "
                "1690.09 m es la altura maxima de los arcos y coincide con el maximo INEGI."
            ),
        },
        "schematic": (
            "La extension exacta de la lona es esquema: la silla central entre los dos arcos y las "
            "dos alas hacia los mastiles se definen con funciones analiticas entre arcos y puntos "
            "de amarre, con bordes concavos; no sigue el contorno de la superficie INEGI. INEGI da "
            "la cota maxima de superficie 1690.09 m s. n. m.; los 55 m de los arcos desde su base "
            "mas baja son dato de Sinfra. Las gradas (12 filas "
            "con pasillo horizontal en la fila 7 y escaleras radiales), el escenario redondo, el foro semicircular, "
            "los muros de cantera verde, el numero y trazado de mastiles y tirantes son esquema de "
            "silueta. Los dos arcos de 120 m de claro y 55 m de alto y las zapatas de 2.40 x 2.50 m "
            "son datos de Sinfra; su forma de celosia, seccion de 3.0 x 2.9 m, dos vigas curvas y cuatro "
            "mastiles inclinados se interpretan de las fotos de referencia. En lod0 la celosia de "
            "arcos, vigas y mastiles se dibuja con textura de celosia con transparencia; en lod1 "
            "arcos y vigas usan tubos principales y diagonales, y los mastiles tubos de celosia."
        ),
        "measurements": {
            "model_top_elevation_m": 1690.09,
            "model_bottom_elevation_m": 1635.05,
            "y_min": -28.26,
            "y_max": 26.782,
            "footprint_local_bounds_m": [round(v, 3) for v in (min(p[0] for p in SIMP), min(p[1] for p in SIMP), max(p[0] for p in SIMP), max(p[1] for p in SIMP))],
            "az_long_mrr_deg": 36.414,
            "heading_deg": HEADING_DEG,
            "arch_clear_span_m": 120.0,
            "arch_separation_m": round(abs(ARCHES[1]["p"] - ARCHES[0]["p"]), 2),
            "arch_clearance_to_lowest_ground_m": 52.2,
            "grada_rows": GRADA_ROWS,
            "grada_aisle_row": GRADA_AISLE,
            "grada_floor_range_m": [GRADA_E0, round(grada_floors()[-1], 2)],
            "stage_floor_elevation_m": STAGE_TOP,
            "stage_radius_m": STAGE_R,
            "foro_floor_elevation_m": FORO_E,
            "foro_half_width_m": FORO_X,
            "foro_semicircle_radius_m": FORO_APRON_R,
            "grada_radius_m": [GRADA_R_IN, GRADA_R_OUT],
            "membrane_extent": "esquema de silueta: silla central entre arcos y dos alas a mastiles; no sigue INEGI",
            "membrane_thickness_m": SHELL_THICKNESS,
            "arches_lattice_section_m": [ARCH_SECTION_W, round(ARCH_TOP_OFFSET - ARCH_BOTTOM_OFFSET + 2 * ARCH_CHORD_R, 2)],
            "curved_crossbeams": len(BEAM_Z),
            "inclined_masts": len(MASTS),
            "cables": len(CABLES),
            "grada_min_clearance_to_terrain_m": 0.60,
            "foro_min_clearance_to_terrain_m": 2.52,
            "stage_min_clearance_to_terrain_m": 2.64,
            "inner_bowl_min_clearance_to_terrain_m": 0.61,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def main():
    sizes = {}
    for lod in (0, 1):
        mesh = build_model(lod)
        textures = texture_set(lod)
        path = OUT / f"lod{lod}.glb"
        size, nverts, ntris = write_glb(path, mesh, PANELS, textures)
        sizes[lod] = (size, nverts, ntris)
        print(f"wrote {path} bytes={size} verts={nverts} tris={ntris} "
              f"bounds={tuple(round(v, 3) for v in mesh.bounds())}")
    assert sizes[0][0] < 110 * 1024, sizes[0]
    assert sizes[1][0] < 250 * 1024, sizes[1]
    write_meta(OUT / "meta.json")
    print("wrote", OUT / "meta.json")

if __name__ == "__main__":
    main()
