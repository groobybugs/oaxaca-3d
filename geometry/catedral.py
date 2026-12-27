#!/usr/bin/env python3
"""Genera los GLB y meta.json de la Catedral de Nuestra Senora de la Asuncion (Oaxaca).

Solo biblioteca estandar de Python. Datos locales y citas:
  - Huella: OSM way 121991412 (Catedral de Oaxaca), tomada de
    pipeline/source/osm_lugares.json; vertices en metros locales conformes de
    MapLibre (R*cos(lat0)) relativos al centroide de la huella
    [-96.725026, 17.061542]. Planta de 4 bloques escalonados, 4306.9 m2 en marco
    local (4285.8 m2 en UTM, propiedades de la huella).
  - Giro: lado largo de la huella en el marco local, azimut 101.889 grados desde
    el norte, heading_deg = 11.89 (verificado contra el edificio 173079 de
    public/data/city.pmtiles: MRR 78.763 x 68.242 m, azimut 101.827 grados,
    error de giro 0.06 grados y de centro 0.02 m).
  - Alturas del recorte INEGI 1.5 m (superficie menos terreno, imagenes
    2017-2018): dentro de la huella el maximo INEGI es 20.27 m (naves centrales
    15.2 a 16.0 m, laterales 8 a 12.5 m, alas este 12.1 a 12.9 m, cupula ~20 m).
    El punto mas alto del modelo, 25.7 m junto a las torres, NO es medida de
    INEGI: es altura estimada escalando la foto frontal con los 34.8 m que mide
    la fachada en OSM (barandal 18.7 m, cornisa de campanarios 24.2 m, punta del
    fronton 22.0 m). Wikipedia en aleman: cupula 20 m, nave central 12 m.
  - hide_ids: edificio 173079 de city.pmtiles (centroide dentro de la huella);
    el edificio 173078 del sureste queda fuera y no se modela.

Contrato: metros, +X este local, +Y arriba, +Z sur local; base y=0; origen en el
centroide de la huella; nodo identidad; NORMAL unitario y _PANEL entero sin
normalizar en cada primitiva; texturas PNG procedurales embebidas.

Run from repo root:
  python3 geometry/catedral.py
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "public" / "landmarks" / "catedral"

CENTER = [-96.725026, 17.061542]
HEADING_DEG = 11.89
OSM_WAY_ID = 121991412
HIDE_IDS = [173079]
HEIGHT_M = 25.7          # altura estimada (no medida): foto frontal escalada a fachada OSM de 34.8 m
DOME_TOP = 20.0
FACADE_TOP = 22.0        # punta del fronton, proporcion de foto frontal escalada

# Bloques de la huella en el marco local (x hacia el ESE, z hacia el SSO; z negativo al norte).
# x0, x1, z0, z1, cota de alero, cota de cumbrera, z de cumbrera
BLOCK_W = (-44.045, -37.390, -16.840, 18.072)
BLOCK_2 = (-37.390, -9.936, -20.970, 22.474)
BLOCK_3 = (-9.936, 9.989, -32.769, 27.305)
BLOCK_4 = (9.989, 34.699, -32.769, 35.420)
INSET = 0.55

# Ejes medidos en las fotos: fachada completa de 34.8 m al poniente
# (torre norte 7.4 + portada 20.5 + torre sur 6.9). La nave y el crucero
# comparten el eje de la huella (z ~ 0.8).
Z_AXIS = 0.80
Z_FACADE = 0.86
TOWER_X0, TOWER_X1 = -43.90, -36.50
TOWER_N_Z = (-16.79, -9.39)
TOWER_S_Z = (11.10, 18.00)
SCREEN_Z0, SCREEN_Z1 = TOWER_N_Z[1], TOWER_S_Z[0]
SCREEN_X0, SCREEN_X1 = -43.40, -42.50
FACADE_WALL_X = -43.40

NAVE_X0, NAVE_X1 = -42.50, 30.800
NAVE_Z0, NAVE_Z1 = -4.70, 6.30
NAVE_EAVE, NAVE_RIDGE = 14.9, 16.0
TRANSEPT_X0, TRANSEPT_X1 = -20.500, -10.000
TRANSEPT_Z0, TRANSEPT_Z1 = -20.420, 21.920
TRANSEPT_EAVE, TRANSEPT_RIDGE = 14.9, 15.9
DOME_CX, DOME_CZ = -15.25, Z_AXIS
DOME_R = 4.85

# Alturas sobre el piso estimadas de la foto frontal escalada a fachada OSM de 34.8 m
H_CORNICE1 = 8.3
H_CORNICE2 = 14.1
H_BALCONY = 18.7
H_TOWER_SHAFT = 18.7
H_BELFRY_WALL = 23.8
H_BELFRY_CORNICE = 24.2
FRONTON_BASE = 17.75
FRONTON_R = 4.25
FRONTON_PEAK = 22.0        # estimada de la misma escala
DOME_CAP_TOP = 20.0

PANELS = {
    "0": "cantera_verde",
    "1": "cantera_clara",
    "2": "piedra_labrada",
    "3": "puerta_roja",
    "4": "vano",
    "5": "techo_boveda",
    "6": "zocalo",
    "7": "campanario",
    "8": "relieve_cantera",
    "9": "azulejo",
    "10": "teja",
    "11": "hierro",
    "12": "sombra_piedra",
    "13": "relieve_claro",
    "14": "relieve_asuncion",
    "15": "marco_labrado",
    "16": "puerta_cafe",
    "17": "cupulin",
    "18": "bronce",
}
(P_WALL, P_LIGHT, P_SMOOTH, P_DOOR, P_VANO, P_ROOF, P_ZOCALO,
 P_BELF, P_RELIEF, P_AZULEJO, P_TEJA, P_IRON, P_SHADOW, P_REL_LIGHT,
 P_ASUNCION, P_MARCO, P_DOOR2, P_CUPULIN, P_BRONZE) = range(19)

# Rectangulos seguros (pixeles) dentro del atlas 512x512 y medida de tile en metros.
# (x0, y0, x1, y1, ancho_tile_m, alto_tile_m)
TILES = {
    P_WALL: (1, 1, 254, 254, 21.6, 19.8),
    P_LIGHT: (257, 1, 510, 254, 21.6, 19.8),
    P_SMOOTH: (1, 257, 62, 318, 1.6, 1.6),
    P_ZOCALO: (65, 257, 126, 318, 1.6, 0.9),
    P_DOOR: (129, 257, 190, 318, 1.0, 1.0),
    P_DOOR2: (193, 257, 254, 318, 1.0, 1.0),
    P_VANO: (257, 257, 318, 318, 1.0, 1.0),
    P_BELF: (321, 257, 382, 318, 1.0, 1.0),
    P_MARCO: (385, 257, 446, 318, 0.8, 0.8),
    P_BRONZE: (449, 257, 510, 318, 0.5, 0.5),
    P_ASUNCION: (1, 321, 126, 446, 1.0, 1.0),
    P_ROOF: (129, 321, 254, 446, 21.6, 21.6),
    P_RELIEF: (257, 321, 318, 382, 1.6, 1.6),
    P_REL_LIGHT: (321, 321, 382, 382, 1.6, 1.6),
    P_AZULEJO: (385, 321, 446, 382, 1.0, 1.0),
    P_CUPULIN: (449, 321, 510, 382, 1.0, 1.0),
    P_TEJA: (257, 385, 318, 446, 1.0, 1.0),
    P_SHADOW: (321, 385, 382, 446, 1.6, 1.6),
    P_IRON: (385, 385, 414, 414, 1.0, 1.0),
}
ZOCALO_H = 0.9

# ---------------------------------------------------------------------------
# Atlas procedural (PNG indexado, determinista, sin recursos externos)
# Colores claros a proposito: el visor oscurece los modelos.
# ---------------------------------------------------------------------------

ATLAS_W, ATLAS_H = 512, 512


def _clamp8(v):
    return max(0, min(255, int(round(v))))


def _h01(x, y, seed):
    n = (int(x) * 374761393 + int(y) * 668265263 + int(seed) * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _vnoise(x, y, seed):
    xi, yi = math.floor(x), math.floor(y)
    tx, ty = x - xi, y - yi
    tx = tx * tx * (3 - 2 * tx)
    ty = ty * ty * (3 - 2 * ty)
    a = _h01(xi, yi, seed)
    b = _h01(xi + 1, yi, seed)
    c = _h01(xi, yi + 1, seed)
    d = _h01(xi + 1, yi + 1, seed)
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


def _mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(3))


def _ramp(c0, c1, n):
    return [_mix(c0, c1, i / (n - 1)) if n > 1 else c0 for i in range(n)]


def _build_atlas():
    palette = []

    def add(c0, c1, n=8):
        start = len(palette)
        palette.extend(_ramp(c0, c1, n))
        return list(range(start, start + n))

    # Cantera: cuatro familias de tonos de foto (beige, crema, gris-verde, verde)
    wallA = add((216, 200, 180), (244, 232, 216), 5)
    wallB = add((232, 220, 201), (255, 250, 238), 5)
    wallC = add((208, 204, 186), (238, 236, 218), 5)
    wallD = add((198, 202, 182), (228, 232, 214), 5)
    wallJ = add((178, 172, 154), (198, 192, 174), 3)
    lightA = add((224, 211, 192), (248, 240, 224), 5)
    lightB = add((240, 232, 215), (255, 252, 242), 5)
    lightC = add((214, 212, 196), (240, 238, 222), 5)
    lightD = add((202, 208, 194), (228, 232, 220), 5)
    lightJ = add((188, 184, 168), (210, 206, 190), 3)
    smooth = add((224, 219, 206), (252, 247, 237), 8)
    roof = add((196, 190, 177), (226, 220, 205), 8)
    roofJ = add((178, 170, 156), (198, 190, 176), 3)
    zoc = add((166, 167, 154), (226, 223, 210), 10)
    door_r = add((134, 90, 78), (158, 120, 108), 8)
    door_b = add((118, 98, 84), (146, 124, 108), 8)
    vano = add((134, 149, 161), (194, 206, 214), 6)
    relief = add((102, 84, 64), (240, 216, 184), 16)
    ochre = add((198, 166, 112), (234, 208, 156), 6)
    grayred = add((150, 134, 128), (192, 176, 166), 6)
    grout = add((214, 202, 186), (236, 226, 214), 4)
    teja = add((170, 116, 92), (226, 178, 154), 8)
    belf = add((110, 100, 86), (168, 152, 128), 8)
    iron = add((110, 106, 100), (154, 149, 142), 6)
    shadow = add((104, 94, 80), (172, 156, 132), 8)
    marco = add((218, 212, 198), (246, 240, 228), 6)
    marcoD = add((162, 154, 140), (194, 186, 170), 5)
    cupb = add((116, 156, 192), (176, 204, 226), 6)
    cupw = add((220, 226, 226), (250, 248, 242), 5)
    bronze = add((158, 132, 96), (212, 184, 142), 6)

    img = [[0] * ATLAS_W for _ in range(ATLAS_H)]

    def put(x, y, idx):
        img[y][x] = idx

    def pick(ramp_ids, t):
        t = 0.0 if t < 0 else (0.9999 if t >= 1 else t)
        return ramp_ids[int(t * (len(ramp_ids) - 1) + 0.5)]

    def draw_wall_tile(xoff, yoff, groups, weights, joint, seed):
        size = 256
        rows = 44
        total_units = 144  # 21.6 m / 0.15 m
        for r in range(rows):
            y0 = int(round(r * size / rows))
            y1 = int(round((r + 1) * size / rows))
            units = []
            rem = total_units
            k = 0
            while rem > 0:
                if rem <= 8:
                    if rem >= 4:
                        units.append(rem)
                        rem = 0
                    else:
                        units[-1] += rem
                        rem = 0
                    break
                choices = [4, 5, 6, 7, 8]
                valid = [c for c in choices if rem - c == 0 or rem - c >= 4]
                c = valid[int(_h01(k, r, seed) * len(valid)) % len(valid)]
                units.append(c)
                rem -= c
                k += 1
            fixed = []
            for c in units:
                while c > 8:
                    fixed.append(8)
                    c -= 8
                if c < 4 and fixed:
                    fixed[-1] += c
                elif c >= 4:
                    fixed.append(c)
            bounds = [0]
            acc = 0
            for c in fixed:
                acc += c
                bounds.append(int(round(acc * size / total_units)))
            bounds[-1] = size
            for cidx in range(len(fixed)):
                xa, xb = bounds[cidx], bounds[cidx + 1]
                if xb <= xa:
                    continue
                wsel = _h01(cidx, r, seed + 1)
                accw = 0.0
                gi = 0
                for j, w in enumerate(weights):
                    accw += w
                    if wsel <= accw:
                        gi = j
                        break
                g = groups[gi]
                shade_base = int(_h01(cidx, r, seed + 2) * len(g)) % len(g)
                jidx = joint[int(_h01(cidx, r, seed + 3) * len(joint)) % len(joint)]
                for y in range(y0, y1):
                    jy = (y == y0)
                    for x in range(xa, xb):
                        if jy or x == xa:
                            put(xoff + x, yoff + y, jidx)
                        else:
                            put(xoff + x, yoff + y, g[shade_base])

    def draw_roof_tile(xoff, yoff):
        size = 128
        bays = 4
        cell = size // bays
        for by in range(bays):
            for bx in range(bays):
                base = pick(roof, 0.50 + 0.10 * (_h01(bx, by, 78) - 0.5))
                for yy in range(cell):
                    for xx in range(cell):
                        x = bx * cell + xx
                        y = by * cell + yy
                        gx = (xx + 0.5) / cell
                        gy = (yy + 0.5) / cell
                        arc = math.cos((gx - 0.5) * math.pi) * math.cos((gy - 0.5) * math.pi)
                        idx = base
                        if arc > 0.52:
                            idx = pick(roof, 0.60)
                        if xx == 0 or yy == 0:
                            idx = pick(roofJ, 0.40)
                        put(xoff + x, yoff + y, idx)

    def draw_door(xoff, yoff, ramp, seed):
        for y in range(64):
            for x in range(64):
                plank = x // 8
                t = 0.36 + 0.26 * _h01(plank, 0, seed)
                idx = pick(ramp, t)
                if x % 8 == 0:
                    idx = pick(ramp, 0.14)
                if y in (13, 46):
                    idx = pick(ramp, 0.24)
                if y in (12, 47):
                    idx = pick(ramp, 0.55)
                for cx in (6, 20, 34, 48, 58):
                    for cy in (12, 46):
                        if abs(x - cx) <= 1 and abs(y - cy) <= 1:
                            idx = pick(ramp, 0.95)
                put(xoff + x, yoff + y, idx)

    def draw_relief_asuncion(xoff, yoff):
        # 128x128: fondo cantera calida en sombra, marco labrado y Asuncion en bajorrelieve
        def P(x, y, v):
            put(xoff + x, yoff + y, pick(relief, max(0.0, min(1.0, v))))
        for y in range(128):
            for x in range(128):
                # campo de hornacina en sombra con leve luz cenital
                t0 = 0.20 + 0.08 * (1 - y / 127.0)
                # rayos de gloria radiales labrados
                ang = math.atan2(y - 44.0, x - 64.0)
                rad = math.hypot(x - 64.0, y - 44.0)
                if 18.0 < rad < 52.0 and 0.28 < abs(math.sin(ang * 11.0)):
                    t0 = 0.48 + 0.12 * math.sin(rad * 0.4)
                P(x, y, t0)
        for y in range(128):
            for x in range(128):
                d = min(x, y, 127 - x, 127 - y)
                if d < 4:
                    P(x, y, 0.55)
                elif d < 7:
                    P(x, y, 0.88)
                elif d < 10:
                    P(x, y, 0.30 + 0.25 * abs(math.sin((x + y) * 0.35)))
                elif d < 13:
                    P(x, y, 0.12)
        # nube y querubines
        for (qx, qy, qr) in ((34, 32, 9), (94, 32, 9), (24, 46, 8), (104, 46, 8), (46, 22, 7), (82, 22, 7)):
            for y in range(max(14, qy - qr - 2), min(114, qy + qr + 3)):
                for x in range(max(14, qx - qr - 2), min(114, qx + qr + 3)):
                    rr = math.hypot(x - qx, y - qy)
                    if qr <= rr <= qr + 1.4:
                        P(x, y, 0.10)
                    elif rr < qr:
                        P(x, y, 0.62 + 0.30 * (1 - rr / qr) + 0.05 * _h01(x, y, 211))
        # aureola y figura central de pie en bulto
        cx, cy = 64, 40
        for y in range(14, 114):
            for x in range(14, 114):
                dx, dy = x - cx, y - cy
                r = math.hypot(dx, dy)
                if 19.0 <= r <= 21.0:
                    P(x, y, 0.10)
                elif 16.0 <= r < 19.0:
                    P(x, y, 0.88 if dx < 0 else 0.70)
                if 36 <= y <= 98:
                    half = 7 + (y - 36) * 0.24
                    if abs(x - cx) <= half:
                        edge = half - abs(x - cx)
                        fold = math.sin((x - cx) * 0.85 + y * 0.10)
                        shade = 0.48 + 0.34 * (1 - abs(x - cx) / half) + 0.10 * fold
                        if edge < 1.3:
                            P(x, y, 0.08)
                        else:
                            P(x, y, shade)
                dd = math.hypot(x - cx, y - 33.0)
                if 5.5 <= dd <= 7.0:
                    P(x, y, 0.10)
                elif dd < 5.5:
                    P(x, y, 0.84 - 0.14 * (x - cx + 5.5) / 11.0)
        # multitud inferior de santos en capas (tallado con sombra entre figuras)
        for k, (fx, fy, fr) in enumerate(((22, 106, 5.5), (33, 102, 6.5), (44, 106, 6.0), (55, 103, 6.5),
                                          (65, 105, 6.0), (76, 102, 6.5), (87, 106, 6.0), (98, 102, 6.5), (107, 107, 5.5))):
            top = fy - fr
            for y in range(max(84, int(top - 2)), 114):
                for x in range(max(14, int(fx - 9)), min(114, int(fx + 10))):
                    rr = math.hypot(x - fx, y - fy)
                    if y <= fy + 1:
                        if fr <= rr <= fr + 1.2:
                            P(x, y, 0.10)
                        elif rr < fr:
                            P(x, y, 0.78 - 0.22 * (x - fx) / (2 * fr))
                    elif abs(x - fx) <= 6.5 - (y - fy - 1) * 0.25:
                        t = 0.42 + 0.22 * (1 - abs(x - fx) / 7.0) + 0.06 * (k % 3)
                        P(x, y, t)

    def draw_relief_generic(xoff, yoff, size=64, seed=301, kind='saint'):
        def P(x, y, v):
            put(xoff + x, yoff + y, pick(relief, max(0.0, min(1.0, v))))
        for y in range(size):
            for x in range(size):
                P(x, y, 0.20 + 0.08 * (1 - y / (size - 1)) + 0.04 * (_h01(x, y, seed) - 0.5))
        for y in range(size):
            for x in range(size):
                d = min(x, y, size - 1 - x, size - 1 - y)
                if d < 2:
                    P(x, y, 0.58)
                elif d < 4:
                    P(x, y, 0.88)
                elif d < 6:
                    P(x, y, 0.12)
        cx = size // 2
        cy = 22 * size // 64
        rr = 8 * size // 64
        for y in range(size):
            for x in range(size):
                dist = math.hypot(x - cx, y - cy)
                if rr <= dist <= rr + 1.6:
                    P(x, y, 0.10)
                elif dist < rr:
                    P(x, y, 0.85 - 0.15 * (x - cx) / (2 * rr))
                yb0, yb1 = 27 * size // 64, 56 * size // 64
                if yb0 <= y <= yb1:
                    half = 4.5 + (y - yb0) * 0.20
                    if abs(x - cx) <= half + 1.2:
                        edge = half + 1.2 - abs(x - cx)
                        fold = math.sin((x - cx) * 1.1)
                        P(x, y, 0.10 if edge < 1.1 else 0.48 + 0.32 * (1 - abs(x - cx) / half) + 0.08 * fold)
                hr = 4.5 * size // 64
                hd = math.hypot(x - cx, y - (cy + 2))
                if hr <= hd <= hr + 1.1:
                    P(x, y, 0.10)
                elif hd < hr:
                    P(x, y, 0.84 - 0.12 * (x - cx) / (2 * hr))
        for (rx, ry) in ((14, 34), (size - 15, 34)):
            for y in range(size):
                for x in range(size):
                    dist = math.hypot(x - rx, y - ry)
                    r0 = 4.5 * size // 64
                    if r0 <= dist <= r0 + 1.2:
                        P(x, y, 0.12)
                    elif dist < r0:
                        P(x, y, 0.70 + 0.2 * (1 - dist / r0))

    def draw_relief_light(xoff, yoff):
        for y in range(64):
            idx = pick(relief, 0.94 - 0.03 * (y / 63.0))
            for x in range(64):
                put(xoff + x, yoff + y, idx)

    def draw_dome_tiles(xoff, yoff, ramp_a, ramp_b, grout_ramp, seed, square=False):
        # 64x64 con 8 gajos verticales y hiladas de azulejo; uv de cupula 0..1
        for y in range(64):
            row = y // 8
            for x in range(64):
                gajo = x // 8
                lx = (x % 8) / 8.0
                if square:
                    gajo = (x // 8 + (y // 8) // 2) % 8
                ramp = ramp_a if gajo % 2 == 0 else ramp_b
                t = 0.34 + 0.32 * (1 - abs(lx - 0.5) * 2) + 0.12 * (_h01(gajo, row, seed) - 0.5)
                idx = pick(ramp, t)
                if y % 8 == 0 or x % 8 == 0:
                    idx = pick(grout_ramp, 0.40)
                if y % 8 == 1:
                    idx = pick(ramp, min(0.92, t + 0.15))
                if y % 8 == 7:
                    idx = pick(ramp, max(0.04, t - 0.12))
                put(xoff + x, yoff + y, idx)

    def draw_marco(xoff, yoff):
        for y in range(64):
            for x in range(64):
                t = 0.50 + 0.06 * math.sin(x * 0.4) * math.cos(y * 0.4)
                cx, cy = x % 16, y % 16
                dd = (cx - 8) ** 2 + (cy - 8) ** 2
                use_dark = False
                if dd <= 9:
                    t = 0.04
                    use_dark = True
                elif 16 <= dd <= 25:
                    t = 0.84
                elif dd <= 4:
                    t = 0.98
                if cx == 0 or cy == 0:
                    t = 0.08
                    use_dark = True
                put(xoff + x, yoff + y, pick(marcoD if use_dark else marco, max(0.0, min(1.0, t))))

    # --- Tiles ---
    draw_wall_tile(0, 0, [wallA, wallB, wallC, wallD], [0.38, 0.38, 0.18, 0.06], wallJ, 11)
    draw_wall_tile(256, 0, [lightA, lightB, lightC, lightD], [0.32, 0.32, 0.24, 0.12], lightJ, 23)
    for y in range(64):
        for x in range(64):
            t = 0.54 + 0.08 * math.sin(y * 0.22 + x * 0.03)
            put(0 + x, 256 + y, pick(smooth, t))
    for y in range(64):
        idx = pick(zoc, max(0.0, min(1.0, 0.88 * (1 - y / 63.0) + 0.10)))
        for x in range(64):
            put(64 + x, 256 + y, idx)
    draw_door(128, 256, door_r, 51)
    draw_door(192, 256, door_b, 61)
    for y in range(64):
        for x in range(64):
            edge = min(1.0, min(x, 63 - x, y, 63 - y) / 10.0)
            t = 0.52 + 0.26 * (1 - edge)
            idx = pick(vano, t)
            if x % 21 in (0, 1) or y in (0, 1, 62, 63):
                idx = pick(vano, 0.22)
            put(256 + x, 256 + y, idx)
    for y in range(64):
        row = y // 8
        for x in range(64):
            sx = (x + (16 if row % 2 else 0)) % 64
            col = sx // 16
            t = 0.44 + 0.26 * _h01(col, row, 71)
            idx = pick(belf, t)
            if y % 8 == 0 or sx % 16 == 0:
                idx = pick(belf, 0.20)
            put(320 + x, 256 + y, idx)
    draw_marco(384, 256)
    for y in range(64):
        idx = pick(bronze, 0.40 + 0.16 * math.sin(y * 0.3))
        for x in range(64):
            put(448 + x, 256 + y, idx)
    draw_relief_asuncion(0, 320)
    draw_roof_tile(128, 320)
    draw_relief_generic(256, 320, 64, 301, 'saint')
    draw_relief_light(320, 320)
    draw_dome_tiles(384, 320, ochre, grayred, grout, 701, square=False)
    draw_dome_tiles(448, 320, cupb, cupw, cupw, 711, square=True)
    draw_dome_tiles(256, 384, teja, teja, grout, 721, square=False)
    for y in range(64):
        idx = pick(shadow, max(0.0, min(1.0, 0.44 + 0.16 * (1 - y / 63.0))))
        for x in range(64):
            put(320 + x, 384 + y, idx)
    idx_iron = pick(iron, 0.42)
    for y in range(32):
        for x in range(32):
            put(384 + x, 384 + y, idx_iron)

    raw = bytearray()
    for y in range(ATLAS_H):
        raw.append(0)
        raw.extend(bytes(img[y]))

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF
        )

    plte = bytearray()
    for r, g, b in palette:
        plte.extend((_clamp8(r), _clamp8(g), _clamp8(b)))
    return b"".join((
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack(">IIBBBBB", ATLAS_W, ATLAS_H, 8, 3, 0, 0, 0)),
        chunk(b"PLTE", bytes(plte)),
        chunk(b"IDAT", zlib.compress(bytes(raw), 9)),
        chunk(b"IEND", b""),
    ))


# ---------------------------------------------------------------------------
# Utilidades de vectores
# ---------------------------------------------------------------------------

def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vmul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vnorm(a):
    l = math.sqrt(vdot(a, a))
    if l < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / l, a[1] / l, a[2] / l)


def tile_uv(panel, fu, fv):
    x0, y0, x1, y1, _tw, _th = TILES[panel]
    fu = 0.0 if fu < 0 else (0.9999 if fu >= 1 else fu)
    fv = 0.0 if fv < 0 else (0.9999 if fv >= 1 else fv)
    px = x0 + fu * (x1 - x0)
    py = y0 + fv * (y1 - y0)
    return (px / ATLAS_W, py / ATLAS_H)


def uv_auto(panel, p, n):
    x0, y0, x1, y1, tw, th = TILES[panel]
    if panel == P_ZOCALO:
        if abs(n[1]) > 0.7:
            fu = (p[0] / tw) % 1.0
            fv = (p[2] / th) % 1.0
        else:
            s = p[2] if abs(n[0]) >= abs(n[2]) else p[0]
            fu = (s / tw) % 1.0
            fv = 1.0 - max(0.0, min(1.0, p[1] / ZOCALO_H))
        return tile_uv(panel, fu, fv)
    if panel in (P_ROOF, P_AZULEJO, P_TEJA):
        return tile_uv(panel, (p[0] / tw) % 1.0, (p[2] / th) % 1.0)
    if abs(n[1]) > 0.7:
        return tile_uv(panel, (p[0] / tw) % 1.0, (p[2] / th) % 1.0)
    s = p[2] if abs(n[0]) >= abs(n[2]) else p[0]
    fu = (s / tw) % 1.0
    fv = 1.0 - ((p[1] / th) % 1.0)
    return tile_uv(panel, fu, fv)

class Builder:
    def __init__(self):
        self.tris = []

    def add_tri(self, panel, p0, p1, p2, hint=None, uvs=None, nrms=None):
        g = vcross(vsub(p1, p0), vsub(p2, p0))
        if vdot(g, g) < 1e-12:
            return
        if nrms is None:
            n = vnorm(g)
            if hint is not None and vdot(n, hint) < 0:
                p1, p2 = p2, p1
                if uvs is not None:
                    uvs = (uvs[0], uvs[2], uvs[1])
                n = vnorm(vcross(vsub(p1, p0), vsub(p2, p0)))
            if uvs is None:
                uvs = (uv_auto(panel, p0, n), uv_auto(panel, p1, n), uv_auto(panel, p2, n))
            nrms = (n, n, n)
        else:
            if hint is not None and vdot(g, hint) < 0:
                p1, p2 = p2, p1
                nrms = (nrms[0], nrms[2], nrms[1])
                if uvs is not None:
                    uvs = (uvs[0], uvs[2], uvs[1])
            if uvs is None:
                n0, n1, n2 = nrms
                uvs = (uv_auto(panel, p0, n0), uv_auto(panel, p1, n1), uv_auto(panel, p2, n2))
        self.tris.append((panel, p0, p1, p2, nrms[0], nrms[1], nrms[2], uvs[0], uvs[1], uvs[2]))

    def quad(self, panel, p0, p1, p2, p3, hint=None, uvs=None, nrms=None):
        if uvs is None and nrms is None:
            self.add_tri(panel, p0, p1, p2, hint)
            self.add_tri(panel, p0, p2, p3, hint)
        else:
            u0, u1, u2, u3 = uvs if uvs is not None else (None, None, None, None)
            n0, n1, n2, n3 = nrms if nrms is not None else (None, None, None, None)
            self.add_tri(panel, p0, p1, p2, hint,
                         (u0, u1, u2) if uvs is not None else None,
                         (n0, n1, n2) if nrms is not None else None)
            self.add_tri(panel, p0, p2, p3, hint,
                         (u0, u2, u3) if uvs is not None else None,
                         (n0, n2, n3) if nrms is not None else None)


# ---------------------------------------------------------------------------
# Primitivas de albanileria
# ---------------------------------------------------------------------------

def _wall_uv_chunks(b, panel, axis, plane, sign, lo, hi, ylo, yhi):
    tw, th = TILES[panel][4], TILES[panel][5]
    k0 = int(math.floor(ylo / th))
    k1 = int(math.floor((yhi - 1e-9) / th))
    for k in range(k0, k1 + 1):
        ya = max(ylo, k * th)
        yb = min(yhi, (k + 1) * th)
        if yb - ya < 1e-6:
            continue
        v0 = max(0.0, min(0.9999, 1.0 - (ya - k * th) / th))
        v1 = max(0.0, min(0.9999, 1.0 - (yb - k * th) / th))
        c = lo
        while c < hi - 1e-9:
            c2 = min(hi, c + tw)
            u0 = 0.0
            u1 = max(0.0, min(0.9999, (c2 - c) / tw))
            uvs = (tile_uv(panel, u0, v0), tile_uv(panel, u1, v0),
                   tile_uv(panel, u1, v1), tile_uv(panel, u0, v1))
            if axis == 'x':
                b.quad(panel, (plane, ya, c), (plane, ya, c2),
                       (plane, yb, c2), (plane, yb, c), (sign, 0, 0), uvs=uvs)
            else:
                b.quad(panel, (c, ya, plane), (c2, ya, plane),
                       (c2, yb, plane), (c, yb, plane), (0, 0, sign), uvs=uvs)
            c = c2


def wall_x(b, panel, x, z0, z1, y0, y1, sign):
    if y1 - y0 < 1e-6:
        return
    if panel in (P_WALL, P_LIGHT):
        lo, hi = sorted((z0, z1))
        ylo, yhi = sorted((y0, y1))
        _wall_uv_chunks(b, panel, 'x', x, sign, lo, hi, ylo, yhi)
        return
    b.quad(panel, (x, y0, z0), (x, y0, z1), (x, y1, z1), (x, y1, z0), (sign, 0, 0))


def wall_z(b, panel, z, x0, x1, y0, y1, sign):
    if y1 - y0 < 1e-6:
        return
    if panel in (P_WALL, P_LIGHT):
        lo, hi = sorted((x0, x1))
        ylo, yhi = sorted((y0, y1))
        _wall_uv_chunks(b, panel, 'z', z, sign, lo, hi, ylo, yhi)
        return
    b.quad(panel, (x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z), (0, 0, sign))


def wall_with_zocalo(b, axis, plane, sign, a0, a1, y0, y1, panel, zoch=ZOCALO_H):
    if y1 - y0 < 1e-6:
        return
    if zoch > 0 and y0 < zoch < y1:
        if axis == "x":
            wall_x(b, P_ZOCALO, plane, a0, a1, y0, zoch, sign)
            wall_x(b, panel, plane, a0, a1, zoch, y1, sign)
        else:
            wall_z(b, P_ZOCALO, plane, a0, a1, y0, zoch, sign)
            wall_z(b, panel, plane, a0, a1, zoch, y1, sign)
    else:
        if axis == "x":
            wall_x(b, panel, plane, a0, a1, y0, y1, sign)
        else:
            wall_z(b, panel, plane, a0, a1, y0, y1, sign)


def box_walls(b, x0, x1, z0, z1, y0, y1, panel=P_WALL, zoch=ZOCALO_H,
              faces="NSEW", top_panel=None):
    if "N" in faces:
        wall_with_zocalo(b, "z", z0, -1, x0, x1, y0, y1, panel, zoch)
    if "S" in faces:
        wall_with_zocalo(b, "z", z1, 1, x0, x1, y0, y1, panel, zoch)
    if "W" in faces:
        wall_with_zocalo(b, "x", x0, -1, z0, z1, y0, y1, panel, zoch)
    if "E" in faces:
        wall_with_zocalo(b, "x", x1, 1, z0, z1, y0, y1, panel, zoch)
    if top_panel is not None:
        b.quad(top_panel, (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (0, 1, 0))


def cornice_band(b, x0, x1, z0, z1, y_top, h=0.30, over=0.14, panel=P_SMOOTH,
                 top=True, bottom=False, overrides=None):
    y0 = y_top - h
    ov = {"N": over, "S": over, "E": over, "W": over}
    if overrides:
        ov.update(overrides)
    ox0, ox1 = x0 - ov["W"], x1 + ov["E"]
    oz0, oz1 = z0 - ov["N"], z1 + ov["S"]
    if ov["N"] > 1e-4:
        wall_z(b, panel, oz0, ox0, ox1, y0, y_top, -1)
    if ov["S"] > 1e-4:
        wall_z(b, panel, oz1, ox0, ox1, y0, y_top, 1)
    if ov["W"] > 1e-4:
        wall_x(b, panel, ox0, oz0, oz1, y0, y_top, -1)
    if ov["E"] > 1e-4:
        wall_x(b, panel, ox1, oz0, oz1, y0, y_top, 1)
    if top:
        b.quad(panel, (ox0, y_top, oz0), (ox1, y_top, oz0), (ox1, y_top, oz1), (ox0, y_top, oz1), (0, 1, 0))
    if bottom:
        b.quad(panel, (ox0, y0, oz0), (ox1, y0, oz0), (ox1, y0, oz1), (ox0, y0, oz1), (0, -1, 0))


def _roof_x_slope(b, x0, x1, z_eave, z_ridge, y_eave, y_ridge):
    tw, th = TILES[P_ROOF][4], TILES[P_ROOF][5]
    v_e = 0.0
    v_r = max(0.0, min(0.9999, abs(z_ridge - z_eave) / th))
    x = x0
    while x < x1 - 1e-9:
        x2 = min(x1, x + tw)
        u0 = 0.0
        u1 = max(0.0, min(0.9999, (x2 - x) / tw))
        uvs = (tile_uv(P_ROOF, u0, v_e), tile_uv(P_ROOF, u1, v_e),
               tile_uv(P_ROOF, u1, v_r), tile_uv(P_ROOF, u0, v_r))
        b.quad(P_ROOF, (x, y_eave, z_eave), (x2, y_eave, z_eave),
               (x2, y_ridge, z_ridge), (x, y_ridge, z_ridge), (0, 1, 0), uvs=uvs)
        x = x2


def gable_roof_x(b, x0, x1, z0, z1, y_e, y_r, z_ridge, gable_panel=P_SMOOTH,
                 ends=(True, True)):
    zr = max(z0 + 0.05, min(z1 - 0.05, z_ridge))
    _roof_x_slope(b, x0, x1, z0, zr, y_e, y_r)
    _roof_x_slope(b, x0, x1, z1, zr, y_e, y_r)
    if ends[0]:
        b.add_tri(gable_panel, (x0, y_e, z0), (x0, y_e, z1), (x0, y_r, zr), (-1, 0, 0))
    if ends[1]:
        b.add_tri(gable_panel, (x1, y_e, z0), (x1, y_e, z1), (x1, y_r, zr), (1, 0, 0))


def gable_roof_z(b, x0, x1, z0, z1, y_e, y_r, x_ridge, gable_panel=P_SMOOTH,
                 ends=(True, True)):
    xr = max(x0 + 0.05, min(x1 - 0.05, x_ridge))
    tw, th = TILES[P_ROOF][4], TILES[P_ROOF][5]
    for x_eave, v_span in ((x0, abs(xr - x0) / th), (x1, abs(x1 - xr) / th)):
        v0 = 0.0
        v1 = max(0.0, min(0.9999, v_span))
        z = z0
        while z < z1 - 1e-9:
            z2 = min(z1, z + tw)
            u0 = 0.0
            u1 = max(0.0, min(0.9999, (z2 - z) / tw))
            uvs = (tile_uv(P_ROOF, u0, v0), tile_uv(P_ROOF, u1, v0),
                   tile_uv(P_ROOF, u1, v1), tile_uv(P_ROOF, u0, v1))
            b.quad(P_ROOF, (x_eave, y_e, z), (x_eave, y_e, z2),
                   (xr, y_r, z2), (xr, y_r, z), (0, 1, 0), uvs=uvs)
            z = z2
    if ends[0]:
        b.add_tri(gable_panel, (x0, y_e, z0), (x1, y_e, z0), (xr, y_r, z0), (0, 0, -1))
    if ends[1]:
        b.add_tri(gable_panel, (x0, y_e, z1), (x1, y_e, z1), (xr, y_r, z1), (0, 0, 1))


def strip_x(b, x, sign, za, zb, y0, y1, proj, panel=P_SMOOTH):
    """Pilastra bajorrelieve sobre muro x=cte: frente + dos costados."""
    xf = x + sign * proj
    wall_x(b, panel, xf, za, zb, y0, y1, sign)
    wall_z(b, panel, za, x, xf, y0, y1, -1 if za < zb else 1)
    wall_z(b, panel, zb, x, xf, y0, y1, 1 if za < zb else -1)


def strip_z(b, z, sign, xa, xb, y0, y1, proj, panel=P_SMOOTH):
    zf = z + sign * proj
    wall_z(b, panel, zf, xa, xb, y0, y1, sign)
    wall_x(b, panel, xa, z, zf, y0, y1, -1 if xa < xb else 1)
    wall_x(b, panel, xb, z, zf, y0, y1, 1 if xa < xb else -1)


def add_box(b, x0, x1, y0, y1, z0, z1, panel, top=True, bottom=False, zoch=0.0):
    box_walls(b, x0, x1, z0, z1, y0, y1, panel=panel, zoch=zoch, top_panel=panel if top else None)
    if bottom:
        b.quad(panel, (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0, -1, 0))


def buttress_z(b, xc, z_wall, sign, y_top, w=1.0, depth=0.50, panel=P_WALL):
    """Contrafuerte sobre muro z=cte; sign=-1 norte, +1 sur."""
    x0, x1 = xc - w / 2, xc + w / 2
    zo = z_wall + sign * depth
    zs = z_wall + sign * 0.02
    y0 = 0.0
    yf = max(y_top - depth, 1.0)
    wall_z(b, panel, zo, x0, x1, y0, yf, sign)
    b.quad(panel, (x0, yf, zo), (x1, yf, zo), (x1, y_top, zs), (x0, y_top, zs), (0, 1, sign * 0.6))
    wall_x(b, panel, x0, min(z_wall, zo), max(z_wall, zo), y0, y_top, -1)
    wall_x(b, panel, x1, min(z_wall, zo), max(z_wall, zo), y0, y_top, 1)


def buttress_x(b, zc, x_wall, sign, y_top, w=1.0, depth=0.50, panel=P_WALL):
    z0, z1 = zc - w / 2, zc + w / 2
    xo = x_wall + sign * depth
    xs = x_wall + sign * 0.02
    yf = max(y_top - depth, 1.0)
    wall_x(b, panel, xo, z0, z1, 0.0, yf, sign)
    b.quad(panel, (xo, yf, z0), (xo, yf, z1), (xs, y_top, z1), (xs, y_top, z0), (0, 1, sign * 0.6))
    wall_z(b, panel, z0, min(x_wall, xo), max(x_wall, xo), 0.0, y_top, -1)
    wall_z(b, panel, z1, min(x_wall, xo), max(x_wall, xo), 0.0, y_top, 1)


def column(b, cx, cz, y0, y1, r, seg, panel=P_SMOOTH, caps=True):
    yb = y0 + (0.38 if caps else 0.0)
    yt = y1 - (0.42 if caps else 0.0)
    ring = [(cx + r * math.cos(2 * math.pi * i / seg),
             cz + r * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    for i in range(seg):
        x0, z0 = ring[i]
        x1, z1 = ring[(i + 1) % seg]
        n0 = vnorm((x0 - cx, 0.0, z0 - cz))
        n1 = vnorm((x1 - cx, 0.0, z1 - cz))
        p0, p1 = (x0, yb, z0), (x1, yb, z1)
        p2, p3 = (x1, yt, z1), (x0, yt, z0)
        b.quad(panel, p0, p1, p2, p3, (n0[0] + n1[0], 0, n0[2] + n1[2]),
               nrms=(n0, n1, n1, n0))
    if caps:
        d = r + 0.06
        add_box(b, cx - d, cx + d, y0, yb, cz - d, cz + d, panel, top=True, bottom=False)
        e = r + 0.10
        add_box(b, cx - e, cx + e, yt, yt + 0.22, cz - e, cz + e, panel, top=True, bottom=False)
        add_box(b, cx - e, cx + e, yt + 0.22, y1, cz - e, cz + e, panel, top=True, bottom=False)


def vec_sy(axis, vs, vy):
    return (0.0, vy, vs) if axis == "x" else (vs, vy, 0.0)


def opening(b, axis, plane, out_sign, s_c, y0, w, h, panel_dark=P_VANO,
            panel_frame=P_SMOOTH, arch=True, frame=0.20, depth=0.22, seg=6,
            rich=True, door=False):
    """Vano con profundidad: panel oscuro al fondo y marco de piedra saliente."""
    def P(s, y, out):
        if axis == "x":
            return (plane + out_sign * out, y, s)
        return (s, y, plane + out_sign * out)

    hint_front = (out_sign, 0.0, 0.0) if axis == "x" else (0.0, 0.0, out_sign)
    s0, s1 = s_c - w / 2, s_c + w / 2
    y_top = y0 + h
    r = w / 2 if arch else 0.0
    y_s = y_top - r if arch else y_top

    def duv(s, y):
        fu = (s - s0) / w
        fv = 1.0 - (y - y0) / h
        return tile_uv(panel_dark, max(0.0, min(1.0, fu)), max(0.0, min(1.0, fv)))

    out_back = 0.02
    # panel oscuro al fondo
    if arch:
        b.quad(panel_dark, P(s0, y0, out_back), P(s1, y0, out_back),
               P(s1, y_s, out_back), P(s0, y_s, out_back), hint_front,
               uvs=(duv(s0, y0), duv(s1, y0), duv(s1, y_s), duv(s0, y_s)))
        prev = P(s1, y_s, out_back)
        prev_uv = duv(s1, y_s)
        for i in range(1, seg + 1):
            ang = math.pi * i / seg
            sx = s_c + r * math.cos(ang) if i < seg else s0
            # ang=0 -> s1 (right), ang=pi -> s0 (left)
            if i == seg:
                sx = s0
            sy = y_s + r * math.sin(ang)
            cur = P(sx, sy, out_back)
            cur_uv = duv(sx, sy)
            b.add_tri(panel_dark, P(s_c, y_s, out_back), prev, cur, hint_front,
                      uvs=(duv(s_c, y_s), prev_uv, cur_uv))
            prev, prev_uv = cur, cur_uv
    else:
        b.quad(panel_dark, P(s0, y0, out_back), P(s1, y0, out_back),
               P(s1, y_top, out_back), P(s0, y_top, out_back), hint_front,
               uvs=(duv(s0, y0), duv(s1, y0), duv(s1, y_top), duv(s0, y_top)))

    # marco frontal
    out_f = depth
    sf0, sf1 = s0 - frame, s1 + frame
    yf_top = y_top + frame
    yf_bot = max(0.0, y0 - frame) if not door else 0.0
    k = out_f
    # jambas
    b.quad(panel_frame, P(sf0, yf_bot, k), P(s0, yf_bot, k), P(s0, yf_top, k), P(sf0, yf_top, k), hint_front)
    b.quad(panel_frame, P(s1, yf_bot, k), P(sf1, yf_bot, k), P(sf1, yf_top, k), P(s1, yf_top, k), hint_front)
    # dintel / tiras sobre el arco
    if arch:
        ns = max(2, seg)
        prev_s = s0
        prev_y = y_top
        for i in range(1, ns + 1):
            cur_s = s_c + r * math.cos(math.pi * (1.0 - i / ns)) if i < ns else s1
            if i == ns:
                cur_s = s1
            dy = r * math.sin(math.pi * (1.0 - i / ns))
            cur_y = y_s + (dy if i < ns else 0.0)
            # tira entre el arco interior (prev_s,prev_y)-(cur_s,cur_y) y el borde superior yf_top
            b.quad(panel_frame, P(prev_s, prev_y, k), P(cur_s, cur_y, k),
                   P(cur_s, yf_top, k), P(prev_s, yf_top, k), hint_front)
            prev_s, prev_y = cur_s, cur_y
    else:
        b.quad(panel_frame, P(s0, y_top, k), P(s1, y_top, k),
               P(s1, yf_top, k), P(s0, yf_top, k), hint_front)
    if yf_bot < y0:
        b.quad(panel_frame, P(s0, yf_bot, k), P(s1, yf_bot, k),
               P(s1, y0, k), P(s0, y0, k), hint_front)
    # dinteles/alfeizares revelados (vanos hacia el interior)
    in_hint_l = vec_sy(axis, 1.0, 0.0)
    in_hint_r = vec_sy(axis, -1.0, 0.0)
    b.quad(panel_frame, P(s0, y0, out_back), P(s0, y_s if arch else y_top, out_back),
           P(s0, y_s if arch else y_top, k), P(s0, y0, k), in_hint_l)
    b.quad(panel_frame, P(s1, y_s if arch else y_top, out_back), P(s1, y0, out_back),
           P(s1, y0, k), P(s1, y_s if arch else y_top, k), in_hint_r)
    if arch:
        for i in range(seg):
            a0 = math.pi * i / seg
            a1 = math.pi * (i + 1) / seg
            pa = (s_c + r * math.cos(a0), y_s + r * math.sin(a0))
            pb = (s_c + r * math.cos(a1), y_s + r * math.sin(a1))
            am = 0.5 * (a0 + a1)
            nh = vec_sy(axis, -math.cos(am), -math.sin(am))
            b.quad(panel_frame, P(pa[0], pa[1], out_back), P(pb[0], pb[1], out_back),
                   P(pb[0], pb[1], k), P(pa[0], pa[1], k), nh)
    else:
        b.quad(panel_frame, P(s0, y_top, out_back), P(s1, y_top, out_back),
               P(s1, y_top, k), P(s0, y_top, k), vec_sy(axis, 0.0, -1.0))
    if y0 > 0:
        b.quad(panel_frame, P(s0, y0, out_back), P(s1, y0, out_back),
               P(s1, y0, k), P(s0, y0, k), vec_sy(axis, 0.0, 1.0))
    if rich:
        # cantos exteriores del marco
        b.quad(panel_frame, P(sf0, yf_bot, 0.0), P(sf0, yf_bot, k),
               P(sf0, yf_top, k), P(sf0, yf_top, 0.0), vec_sy(axis, -1.0, 0.0))
        b.quad(panel_frame, P(sf1, yf_bot, k), P(sf1, yf_bot, 0.0),
               P(sf1, yf_top, 0.0), P(sf1, yf_top, k), vec_sy(axis, 1.0, 0.0))
        b.quad(panel_frame, P(sf0, yf_top, 0.0), P(sf0, yf_top, k),
               P(sf1, yf_top, k), P(sf1, yf_top, 0.0), vec_sy(axis, 0.0, 1.0))
        if yf_bot > 0:
            b.quad(panel_frame, P(sf0, yf_bot, k), P(sf0, yf_bot, 0.0),
                   P(sf1, yf_bot, 0.0), P(sf1, yf_bot, k), vec_sy(axis, 0.0, -1.0))


def opening_flat(b, axis, plane, out_sign, s_c, y0, w, h, panel_dark=P_VANO,
                 arch=True, seg=3):
    """Vano plano (fondo oscuro) para LOD0: sin marco saliente, solo el hueco."""
    def P(s, y, out):
        if axis == "x":
            return (plane + out_sign * out, y, s)
        return (s, y, plane + out_sign * out)

    hint = (out_sign, 0.0, 0.0) if axis == "x" else (0.0, 0.0, out_sign)
    s0, s1 = s_c - w / 2, s_c + w / 2
    y_top = y0 + h
    r = w / 2 if arch else 0.0
    y_s = y_top - r if arch else y_top
    out = 0.025

    def duv(s, y):
        return tile_uv(panel_dark, max(0.0, min(1.0, (s - s0) / w)),
                       max(0.0, min(1.0, 1.0 - (y - y0) / h)))

    b.quad(panel_dark, P(s0, y0, out), P(s1, y0, out), P(s1, y_s, out), P(s0, y_s, out),
           hint, uvs=(duv(s0, y0), duv(s1, y0), duv(s1, y_s), duv(s0, y_s)))
    if arch:
        prev = P(s1, y_s, out)
        prev_uv = duv(s1, y_s)
        for i in range(1, seg + 1):
            ang = math.pi * i / seg
            sx = s_c + r * math.cos(ang) if i < seg else s0
            sy = y_s + r * math.sin(ang)
            cur = P(sx, sy, out)
            cur_uv = duv(sx, sy)
            b.add_tri(panel_dark, P(s_c, y_s, out), prev, cur, hint,
                      uvs=(duv(s_c, y_s), prev_uv, cur_uv))
            prev, prev_uv = cur, cur_uv


def low_dome(b, cx, cz, y_base, r0, y_top, panel=P_ROOF, seg=8, rings=2, uv_ring=False):
    verts = []
    for j in range(rings + 1):
        t = j / rings
        rr = r0 * math.cos(t * math.pi * 0.5)
        yy = y_base + (y_top - y_base) * math.sin(t * math.pi * 0.5)
        verts.append((rr, yy))
    verts[-1] = (0.0, y_top)
    for j in range(rings):
        r_a, y_a = verts[j]
        r_b, y_b = verts[j + 1]
        for i in range(seg):
            a0 = 2 * math.pi * i / seg
            a1 = 2 * math.pi * (i + 1) / seg
            p0 = (cx + r_a * math.cos(a0), y_a, cz + r_a * math.sin(a0))
            p1 = (cx + r_a * math.cos(a1), y_a, cz + r_a * math.sin(a1))
            u0, u1 = i / seg, (i + 1) / seg
            va = 1.0 - j / rings
            vb = 1.0 - (j + 1) / rings
            if uv_ring:
                uv00 = tile_uv(panel, u0, va)
                uv10 = tile_uv(panel, u1, va)
                uv11 = tile_uv(panel, u1, vb)
                uv01 = tile_uv(panel, u0, vb)
                uva = tile_uv(panel, (u0 + u1) * 0.5, vb)
            if r_b < 1e-6:
                pt = (cx, y_b, cz)
                if uv_ring:
                    b.add_tri(panel, p0, p1, pt, (0, 1, 0), uvs=(uv00, uv10, uva))
                else:
                    b.add_tri(panel, p0, p1, pt, (0, 1, 0))
            else:
                p2 = (cx + r_b * math.cos(a1), y_b, cz + r_b * math.sin(a1))
                p3 = (cx + r_b * math.cos(a0), y_b, cz + r_b * math.sin(a0))
                if uv_ring:
                    b.quad(panel, p0, p1, p2, p3, (0, 1, 0), uvs=(uv00, uv10, uv11, uv01))
                else:
                    b.quad(panel, p0, p1, p2, p3, (0, 1, 0))


def engaged_column(b, axis, plane, sign, sc, y0, y1, r=0.30, seg=4, panel=P_SMOOTH, bands=True):
    """Media columna adosada a un muro (x=cte o z=cte)."""
    def pt(a, y, rr):
        if axis == 'x':
            return (plane + sign * rr * math.cos(a), y, sc + rr * math.sin(a))
        return (sc + rr * math.sin(a), y, plane + sign * rr * math.cos(a))

    def nrm(a):
        if axis == 'x':
            return (sign * math.cos(a), 0.0, math.sin(a))
        return (math.sin(a), 0.0, sign * math.cos(a))

    def arc(ya, yb, rr):
        for i in range(seg):
            a0 = -math.pi / 2 + math.pi * i / seg
            a1 = -math.pi / 2 + math.pi * (i + 1) / seg
            p0 = pt(a0, ya, rr)
            p1 = pt(a1, ya, rr)
            p2 = pt(a1, yb, rr)
            p3 = pt(a0, yb, rr)
            n0, n1 = nrm(a0), nrm(a1)
            b.quad(panel, p0, p1, p2, p3, n0, nrms=(n0, n1, n1, n0))

    if bands and y1 - y0 > 0.8:
        bb = min(0.24, (y1 - y0) * 0.22)
        cb = min(0.28, (y1 - y0) * 0.22)
        arc(y0, y0 + bb, r + 0.055)
        arc(y1 - cb, y1, r + 0.075)
        arc(y0 + bb, y1 - cb, r)
    else:
        arc(y0, y1, r)


def add_spire(b, cx, cz, y0, y1, w, panel=P_SMOOTH):
    """Pinaculo simple de cuatro caras."""
    d = w / 2
    p0 = (cx - d, y0, cz - d)
    p1 = (cx + d, y0, cz - d)
    p2 = (cx + d, y0, cz + d)
    p3 = (cx - d, y0, cz + d)
    tip = (cx, y1, cz)
    b.add_tri(panel, p0, p1, tip, (0, 0, -1))
    b.add_tri(panel, p1, p2, tip, (1, 0, 0))
    b.add_tri(panel, p2, p3, tip, (0, 0, 1))
    b.add_tri(panel, p3, p0, tip, (-1, 0, 0))


def cylinder_walls(b, cx, cz, y0, y1, r, seg=8, panel=P_SMOOTH, cap=False):
    for i in range(seg):
        a0 = 2 * math.pi * i / seg
        a1 = 2 * math.pi * (i + 1) / seg
        p0 = (cx + r * math.cos(a0), y0, cz + r * math.sin(a0))
        p1 = (cx + r * math.cos(a1), y0, cz + r * math.sin(a1))
        p2 = (cx + r * math.cos(a1), y1, cz + r * math.sin(a1))
        p3 = (cx + r * math.cos(a0), y1, cz + r * math.sin(a0))
        n0 = (math.cos(a0), 0.0, math.sin(a0))
        n1 = (math.cos(a1), 0.0, math.sin(a1))
        b.quad(panel, p0, p1, p2, p3, n0, nrms=(n0, n1, n1, n0))
    if cap:
        for i in range(seg):
            a0 = 2 * math.pi * i / seg
            a1 = 2 * math.pi * (i + 1) / seg
            p0 = (cx, y1, cz)
            p1 = (cx + r * math.cos(a0), y1, cz + r * math.sin(a0))
            p2 = (cx + r * math.cos(a1), y1, cz + r * math.sin(a1))
            b.add_tri(panel, p0, p1, p2, (0, 1, 0))


def figure(b, zc, x_front, y0, h, w, panel=P_RELIEF, depth=0.14):
    """Figura humana muy simple en relieve, mirando al poniente (-x)."""
    xb = x_front + depth
    yb = y0 + 0.68 * h
    wt = w * 0.62
    # cuerpo (frente y costados)
    b.quad(panel, (x_front, y0, zc - w / 2), (x_front, y0, zc + w / 2),
           (x_front, yb, zc + wt / 2), (x_front, yb, zc - wt / 2), (-1, 0, 0))
    b.quad(panel, (x_front, y0, zc - w / 2), (x_front, yb, zc - wt / 2),
           (xb, yb, zc - wt / 2), (xb, y0, zc - w / 2), (0, 0, -1))
    b.quad(panel, (x_front, yb, zc + wt / 2), (x_front, y0, zc + w / 2),
           (xb, y0, zc + w / 2), (xb, yb, zc + wt / 2), (0, 0, 1))
    # cabeza
    hw = w * 0.25
    add_box(b, x_front, x_front + depth * 0.8, yb, y0 + h, zc - hw, zc + hw, panel, top=True)


def figure_z(b, xc, z_front, y0, h, w, panel=P_SMOOTH, depth=0.13):
    """Figura simple en nicho del muro sur (mira hacia +z)."""
    zb = z_front - depth
    yb = y0 + 0.68 * h
    wt = w * 0.62
    b.quad(panel, (xc - w / 2, y0, z_front), (xc + w / 2, y0, z_front),
           (xc + wt / 2, yb, z_front), (xc - wt / 2, yb, z_front), (0, 0, 1))
    b.quad(panel, (xc - w / 2, y0, z_front), (xc - wt / 2, yb, z_front),
           (xc - wt / 2, yb, zb), (xc - w / 2, y0, zb), (-1, 0, 0))
    b.quad(panel, (xc + wt / 2, yb, z_front), (xc + w / 2, y0, z_front),
           (xc + w / 2, y0, zb), (xc + wt / 2, yb, zb), (1, 0, 0))
    hw = w * 0.25
    add_box(b, xc - hw, xc + hw, yb, y0 + h, zb, z_front, panel, top=True)


def oval_window(b, plane, out_sign, sc, yc, w, h, seg=12, frame=0.16, depth=0.12,
                panel_dark=P_VANO, panel_frame=P_SMOOTH, rich=True):
    rx, ry = w / 2, h / 2

    def P(s, y, out):
        return (plane + out_sign * out, y, s)

    hint = (out_sign, 0.0, 0.0)
    out_glass = 0.015
    out_frame = depth
    c_glass = P(sc, yc, out_glass)
    for i in range(seg):
        t0 = 2 * math.pi * i / seg
        t1 = 2 * math.pi * (i + 1) / seg
        s0 = sc + rx * math.cos(t0)
        y0 = yc + ry * math.sin(t0)
        s1 = sc + rx * math.cos(t1)
        y1 = yc + ry * math.sin(t1)
        u0 = (s0 - (sc - rx)) / w
        v0 = 1.0 - (y0 - (yc - ry)) / h
        u1 = (s1 - (sc - rx)) / w
        v1 = 1.0 - (y1 - (yc - ry)) / h
        b.add_tri(panel_dark, c_glass, P(s0, y0, out_glass), P(s1, y1, out_glass), hint,
                  uvs=(tile_uv(panel_dark, 0.5, 0.5), tile_uv(panel_dark, u0, v0),
                       tile_uv(panel_dark, u1, v1)))
        # marco frontal
        os0 = sc + (rx + frame) * math.cos(t0)
        oy0 = yc + (ry + frame) * math.sin(t0)
        os1 = sc + (rx + frame) * math.cos(t1)
        oy1 = yc + (ry + frame) * math.sin(t1)
        b.quad(panel_frame, P(os0, oy0, out_frame), P(os1, oy1, out_frame),
               P(s1, y1, out_frame), P(s0, y0, out_frame), hint)
        if rich:
            # revelado interior
            b.quad(panel_frame, P(s0, y0, out_glass), P(s1, y1, out_glass),
                   P(s1, y1, out_frame), P(s0, y0, out_frame), (-out_sign, 0, 0))
            b.quad(panel_frame, P(os0, oy0, 0.0), P(os0, oy0, out_frame),
                   P(os1, oy1, out_frame), P(os1, oy1, 0.0), hint)


def rail_rect(b, x0, x1, z0, z1, y0, y1, lod, panel=P_IRON):
    if lod == 0:
        wall_x(b, panel, x0, z0, z1, y0, y1, -1)
        wall_x(b, panel, x1, z0, z1, y0, y1, 1)
        wall_z(b, panel, z0, x0, x1, y0, y1, -1)
        wall_z(b, panel, z1, x0, x1, y0, y1, 1)
        return
    t = 0.055
    rh = 0.10
    add_box(b, x0 - t / 2, x1 + t / 2, y1 - rh, y1, z0 - t / 2, z0 + t / 2, panel)
    add_box(b, x0 - t / 2, x1 + t / 2, y1 - rh, y1, z1 - t / 2, z1 + t / 2, panel)
    add_box(b, x0 - t / 2, x0 + t / 2, y1 - rh, y1, z0 + t / 2, z1 - t / 2, panel)
    add_box(b, x1 - t / 2, x1 + t / 2, y1 - rh, y1, z0 + t / 2, z1 - t / 2, panel)
    if lod == 1:
        ps = [(x0, z0), (x1, z0), (x0, z1), (x1, z1)]
        for px, pz in ps:
            add_box(b, px - t / 2, px + t / 2, y0, y1 - rh,
                    pz - t / 2, pz + t / 2, panel, top=False)


def _P_ax(axis, plane, out_sign, s, y, out):
    if axis == 'x':
        return (plane + out_sign * out, y, s)
    return (s, y, plane + out_sign * out)


def box_out(b, axis, plane, out_sign, sa, sb, ya, yb, o0, o1, panel,
            s_lo=True, s_hi=True, top=True, bot=False, front=True):
    """Caja entre out=o0 y out=o1 hacia fuera del muro; omite la cara trasera en o0."""
    P = lambda s, y, o: _P_ax(axis, plane, out_sign, s, y, o)
    hint = (out_sign, 0, 0) if axis == 'x' else (0, 0, out_sign)
    if front and o1 > o0 + 1e-6:
        b.quad(panel, P(sa, ya, o1), P(sb, ya, o1), P(sb, yb, o1), P(sa, yb, o1), hint)
    if s_lo and sb > sa + 1e-6 and yb > ya + 1e-6:
        h = (0, 0, -1) if axis == 'x' else (-1, 0, 0)
        b.quad(panel, P(sa, ya, o0), P(sa, ya, o1), P(sa, yb, o1), P(sa, yb, o0), h)
    if s_hi and sb > sa + 1e-6 and yb > ya + 1e-6:
        h = (0, 0, 1) if axis == 'x' else (1, 0, 0)
        b.quad(panel, P(sb, ya, o0), P(sb, yb, o0), P(sb, yb, o1), P(sb, ya, o1), h)
    if top and yb > ya + 1e-6 and o1 > o0 + 1e-6:
        b.quad(panel, P(sa, yb, o0), P(sb, yb, o0), P(sb, yb, o1), P(sa, yb, o1), (0, 1, 0))
    if bot and yb > ya + 1e-6 and o1 > o0 + 1e-6:
        b.quad(panel, P(sa, ya, o0), P(sa, ya, o1), P(sb, ya, o1), P(sb, ya, o0), (0, -1, 0))


def _wall_quad_cont(b, panel, axis, plane, out_sign, sa, sb, ya, yb, s_ref, y_ref):
    """Quad de muro con UV continuas en el mundo, partidas por periodo de loseta."""
    if sb - sa < 1e-4 or yb - ya < 1e-4:
        return
    if panel == P_ZOCALO:
        wall = wall_x if axis == 'x' else wall_z
        wall(b, panel, plane, sa, sb, ya, yb, out_sign)
        return
    tw, th = TILES[panel][4], TILES[panel][5]
    ks0 = math.floor((sa - s_ref) / tw)
    ks1 = math.floor((sb - s_ref - 1e-6) / tw)
    P = lambda s, y: _P_ax(axis, plane, out_sign, s, y, 0.0)
    hint = (out_sign, 0, 0) if axis == 'x' else (0, 0, out_sign)
    for ks in range(ks0, ks1 + 1):
        ua0 = s_ref + ks * tw
        xa, xb = max(sa, ua0), min(sb, s_ref + (ks + 1) * tw)
        if xb - xa < 1e-5:
            continue
        ky0 = math.floor((ya - y_ref) / th)
        ky1 = math.floor((yb - y_ref - 1e-6) / th)
        for ky in range(ky0, ky1 + 1):
            ya0 = y_ref + ky * th
            y0c, y1c = max(ya, ya0), min(yb, ya0 + th)
            if y1c - y0c < 1e-5:
                continue
            u0, u1 = (xa - ua0) / tw, (xb - ua0) / tw
            v0, v1 = 1.0 - (y1c - ya0) / th, 1.0 - (y0c - ya0) / th
            uvs = (tile_uv(panel, u0, v0), tile_uv(panel, u1, v0),
                   tile_uv(panel, u1, v1), tile_uv(panel, u0, v1))
            b.quad(panel, P(xa, y0c), P(xb, y0c), P(xb, y1c), P(xa, y1c), hint, uvs=uvs)


def cutout_wall(b, axis, plane, out_sign, a_lo, a_hi, y0, y1, holes, panel=P_LIGHT, zoch=ZOCALO_H, seg=6):
    """Muro frontal con huecos reales (s_c, y0_h, w, h, arch) sin solaparse en (s, y)."""
    cuts = {a_lo, a_hi}
    for s_c, y0_h, w, h, arch in holes:
        cuts.add(max(a_lo, s_c - w / 2))
        cuts.add(min(a_hi, s_c + w / 2))
    ss = sorted(cuts)
    hint = (out_sign, 0, 0) if axis == 'x' else (0, 0, out_sign)
    P = lambda s, y: _P_ax(axis, plane, out_sign, s, y, 0.0)
    for i in range(len(ss) - 1):
        sa, sb = ss[i], ss[i + 1]
        if sb - sa < 1e-4:
            continue
        omits = sorted((h[1], h[1] + h[3]) for h in holes
                       if h[0] - h[2] / 2 - 1e-4 <= sa and sb <= h[0] + h[2] / 2 + 1e-4)
        cur = y0
        segs = []
        for oy0, oy1 in omits:
            if oy0 > cur + 1e-4:
                segs.append((cur, oy0))
            cur = max(cur, oy1)
        if y1 > cur + 1e-4:
            segs.append((cur, y1))
        for ya, yb in segs:
            if zoch > ya + 1e-4 and zoch < yb - 1e-4:
                _wall_quad_cont(b, P_ZOCALO, axis, plane, out_sign, sa, sb, ya, zoch, a_lo, 0.0)
                _wall_quad_cont(b, panel, axis, plane, out_sign, sa, sb, zoch, yb, a_lo, 0.0)
            elif yb <= zoch + 1e-4:
                _wall_quad_cont(b, P_ZOCALO, axis, plane, out_sign, sa, sb, ya, yb, a_lo, 0.0)
            else:
                _wall_quad_cont(b, panel, axis, plane, out_sign, sa, sb, ya, yb, a_lo, 0.0)
    for s_c, y0_h, w, h, arch in holes:
        if not arch:
            continue
        r = w / 2
        y_s = y0_h + h - r
        y_top = y0_h + h
        s0, s1 = s_c - r, s_c + r
        pts = [(s_c + r * math.cos(math.pi * (1.0 - k / seg)),
                y_s + r * math.sin(math.pi * (1.0 - k / seg))) for k in range(seg + 1)]
        for k in range(seg):
            p0, p1 = pts[k], pts[k + 1]
            corner = (s0, y_top) if k < seg / 2.0 else (s1, y_top)
            b.add_tri(panel, P(corner[0], corner[1]), P(p0[0], p0[1]), P(p1[0], p1[1]), hint)


def recess_opening(b, axis, plane, out_sign, s_c, y0, w, h, depth_in, panel_back,
                   panel_reveal=P_SMOOTH, arch=True, seg=6, frame=0.0, frame_out=0.10,
                   panel_frame=P_SMOOTH):
    """Vano remetido dentro del muro (hueco previo en cutout_wall) con marco biselado y fondo a -depth_in."""
    P = lambda s, y, o: _P_ax(axis, plane, out_sign, s, y, o)
    hint = (out_sign, 0, 0) if axis == 'x' else (0, 0, out_sign)
    s0, s1 = s_c - w / 2, s_c + w / 2
    y_top = y0 + h
    r = w / 2 if arch else 0.0
    y_s = y_top - r if arch else y_top
    ob = -depth_in
    of = frame_out if frame > 0 else 0.0

    def duv(s, y):
        return tile_uv(panel_back, max(0.0, min(1.0, (s - s0) / w)),
                       max(0.0, min(1.0, 1.0 - (y - y0) / h)))

    b.quad(panel_back, P(s0, y0, ob), P(s1, y0, ob), P(s1, y_s, ob), P(s0, y_s, ob), hint,
           uvs=(duv(s0, y0), duv(s1, y0), duv(s1, y_s), duv(s0, y_s)))
    if arch:
        arc_pts = [(s_c + r * math.cos(math.pi * (1.0 - k / seg)),
                    y_s + r * math.sin(math.pi * (1.0 - k / seg))) for k in range(seg + 1)]
        for k in range(seg):
            pa, pb = arc_pts[k], arc_pts[k + 1]
            b.add_tri(panel_back, P(s_c, y_s, ob), P(pa[0], pa[1], ob), P(pb[0], pb[1], ob), hint,
                      uvs=(duv(s_c, y_s), duv(pa[0], pa[1]), duv(pb[0], pb[1])))
    in_l = (0, 0, 1) if axis == 'x' else (1, 0, 0)
    in_r = (0, 0, -1) if axis == 'x' else (-1, 0, 0)
    b.quad(panel_reveal, P(s0, y0, of), P(s0, y_s, of), P(s0, y_s, ob), P(s0, y0, ob), in_l)
    b.quad(panel_reveal, P(s1, y0, of), P(s1, y_s, of), P(s1, y_s, ob), P(s1, y0, ob), in_r)
    if arch:
        for k in range(seg):
            pa, pb = arc_pts[k], arc_pts[k + 1]
            am = math.pi * (1.0 - (k + 0.5) / seg)
            nh_s, nh_y = -math.cos(am), -math.sin(am)
            nh = (0.0, nh_y, nh_s) if axis == 'x' else (nh_s, nh_y, 0.0)
            b.quad(panel_reveal, P(pa[0], pa[1], of), P(pb[0], pb[1], of),
                   P(pb[0], pb[1], ob), P(pa[0], pa[1], ob), nh)
    else:
        b.quad(panel_reveal, P(s0, y_top, of), P(s1, y_top, of),
               P(s1, y_top, ob), P(s0, y_top, ob), (0, -1, 0))
    if y0 > 0.05:
        b.quad(panel_reveal, P(s0, y0, ob), P(s1, y0, ob),
               P(s1, y0, of), P(s0, y0, of), (0, 1, 0))

    if frame > 0:
        sf0, sf1 = s0 - frame, s1 + frame
        if arch:
            b.quad(panel_frame, P(sf0, y0, 0.0), P(s0, y0, of), P(s0, y_s, of), P(sf0, y_s, 0.0), hint)
            b.quad(panel_frame, P(sf1, y0, 0.0), P(s1, y0, of), P(s1, y_s, of), P(sf1, y_s, 0.0), hint)
            for k in range(seg):
                a0 = math.pi * (1.0 - k / seg)
                a1 = math.pi * (1.0 - (k + 1) / seg)
                ia = (s_c + r * math.cos(a0), y_s + r * math.sin(a0))
                ib = (s_c + r * math.cos(a1), y_s + r * math.sin(a1))
                oa = (s_c + (r + frame) * math.cos(a0), y_s + (r + frame) * math.sin(a0))
                ob2 = (s_c + (r + frame) * math.cos(a1), y_s + (r + frame) * math.sin(a1))
                b.quad(panel_frame, P(oa[0], oa[1], 0.0), P(ob2[0], ob2[1], 0.0),
                       P(ib[0], ib[1], of), P(ia[0], ia[1], of), hint)
        else:
            yf_top = y_top + frame
            b.quad(panel_frame, P(sf0, y0, 0.0), P(s0, y0, of), P(s0, y_top, of), P(sf0, y_top, 0.0), hint)
            b.quad(panel_frame, P(sf1, y0, 0.0), P(s1, y0, of), P(s1, y_top, of), P(sf1, y_top, 0.0), hint)
            b.quad(panel_frame, P(s0, y_top, of), P(s1, y_top, of), P(s1, yf_top, 0.0), P(s0, yf_top, 0.0), hint)


def bulto_column(b, axis, plane, out_sign, s_c, y0, y1, r=0.22, seg=4, stand_off=0.14, h_base=0.24, h_cap=0.24):
    """Columna de bulto (semicilindro torno de 4 anillos con base y capitel moldurados, normales suaves)."""
    hb = min(h_base, (y1 - y0) * 0.2)
    hc = min(h_cap, (y1 - y0) * 0.2)
    ys = (y0, y0 + hb, y1 - hc, y1)
    rs = (r * 1.24, r, r, r * 1.26)
    # normales 2D (out, y) por anillo a partir de los tramos adyacentes
    seg_n = []
    for j in range(3):
        dy = ys[j + 1] - ys[j]
        dr = rs[j + 1] - rs[j]
        ln = math.hypot(dy, dr)
        seg_n.append((dy / ln, -dr / ln))
    ring_n = [seg_n[0],
              ((seg_n[0][0] + seg_n[1][0]) * 0.5, (seg_n[0][1] + seg_n[1][1]) * 0.5),
              ((seg_n[1][0] + seg_n[2][0]) * 0.5, (seg_n[1][1] + seg_n[2][1]) * 0.5),
              seg_n[2]]

    def pt(j, i):
        a = -math.pi / 2 + math.pi * i / seg
        rr = rs[j]
        return _P_ax(axis, plane, out_sign, s_c + rr * math.sin(a), ys[j], stand_off + rr * math.cos(a))

    def nrm(j, i):
        a = -math.pi / 2 + math.pi * i / seg
        # vector unitario: componente radial en (out, s) y vertical n_y
        n_out = ring_n[j][0] * math.cos(a)
        n_s = ring_n[j][0] * math.sin(a)
        n_y = ring_n[j][1]
        l3 = math.sqrt(n_out * n_out + n_s * n_s + n_y * n_y)
        return (out_sign * n_out / l3, n_y / l3, n_s / l3) if axis == 'x' else (n_s / l3, n_y / l3, out_sign * n_out / l3)

    for j in range(3):
        for i in range(seg):
            p0, p1 = pt(j, i), pt(j, i + 1)
            p2, p3 = pt(j + 1, i + 1), pt(j + 1, i)
            n0, n1 = nrm(j, i), nrm(j, i + 1)
            n2, n3 = nrm(j + 1, i + 1), nrm(j + 1, i)
            hint = (out_sign * (n0[0] + n1[0]), 0.0, n0[2] + n1[2]) if axis == 'x' else (n0[0] + n1[0], 0.0, out_sign * (n0[2] + n1[2]))
            b.quad(P_SMOOTH, p0, p1, p2, p3, hint,
                   nrms=(n0, n1, nrm(j + 1, i + 1), nrm(j + 1, i)))


def relief_figure(b, s_c, y0, h, w, out_base, depth, panel=P_REL_LIGHT):
    """Bulto escultorico simplificado en tres caras y cabeza a distinto plano (mira a -x)."""
    x_front = FACADE_WALL_X - (out_base + depth)
    x_back = FACADE_WALL_X - out_base
    wt = w * 0.62
    yb = y0 + 0.70 * h
    b.quad(panel, (x_front, y0, s_c - w / 2), (x_front, y0, s_c + w / 2),
           (x_front, yb, s_c + wt / 2), (x_front, yb, s_c - wt / 2), (-1, 0, 0))
    b.quad(panel, (x_front, y0, s_c - w / 2), (x_front, yb, s_c - wt / 2),
           (x_back, yb, s_c - wt / 2), (x_back, y0, s_c - w / 2), (0, 0, -1))
    b.quad(panel, (x_front, yb, s_c + wt / 2), (x_front, y0, s_c + w / 2),
           (x_back, y0, s_c + w / 2), (x_back, yb, s_c + wt / 2), (0, 0, 1))
    hw = w * 0.23
    xh = x_front - 0.03
    b.quad(panel, (xh, yb - 0.02 * h, s_c - hw), (xh, yb - 0.02 * h, s_c + hw),
           (xh, y0 + h, s_c + hw), (xh, y0 + h, s_c - hw), (-1, 0, 0))


def relief_panel(b, zc, y0, w, h, lod, kind='large', depth=0.20, figs=0, seg=6):
    panel = P_ASUNCION if kind == 'large' else P_RELIEF
    frame = 0.13 if kind == 'large' else 0.11
    if lod == 0:
        xf = FACADE_WALL_X - 0.03
        uvs = (tile_uv(panel, 0, 1), tile_uv(panel, 1, 1),
               tile_uv(panel, 1, 0), tile_uv(panel, 0, 0))
        b.quad(panel, (xf, y0, zc - w / 2), (xf, y0, zc + w / 2),
               (xf, y0 + h, zc + w / 2), (xf, y0 + h, zc - w / 2), (-1, 0, 0), uvs=uvs)
        return
    recess_opening(b, 'x', FACADE_WALL_X, -1, zc, y0, w, h, depth, panel,
                   panel_reveal=P_SMOOTH, arch=False, frame=frame, frame_out=0.12, seg=seg)
    ob = -depth + 0.025
    if kind == 'large':
        relief_figure(b, zc, y0 + 0.24 * h, 0.52 * h, 0.21 * w, ob, 0.17, P_REL_LIGHT)
        for sgn in (-1, 1):
            relief_figure(b, zc + sgn * 0.24 * w, y0 + 0.24 * h, 0.40 * h,
                          0.15 * w, ob, 0.12, P_REL_LIGHT)
        if figs >= 3:
            for s_off in (-0.33, -0.17, 0.17, 0.33):
                relief_figure(b, zc + s_off * w, y0 + 0.07 * h, 0.17 * h,
                              0.11 * w, ob, 0.10, P_SMOOTH)
    else:
        relief_figure(b, zc, y0 + 0.18 * h, 0.62 * h, 0.28 * w, ob, 0.14, P_REL_LIGHT)


def niche_with_saint(b, zc, y0, w, h, lod, depth_in=0.42, seg=5):
    if lod == 0:
        recess_opening(b, 'x', FACADE_WALL_X, -1, zc, y0, w, h, 0.34, P_SHADOW,
                       panel_reveal=P_SMOOTH, arch=True, seg=seg, frame=0.0)
        xf = FACADE_WALL_X + 0.12
        b.quad(P_SMOOTH, (xf, y0 + 0.22 * h, zc - 0.22 * w), (xf, y0 + 0.22 * h, zc + 0.22 * w),
               (xf, y0 + 0.84 * h, zc + 0.16 * w), (xf, y0 + 0.84 * h, zc - 0.16 * w), (-1, 0, 0))
        return
    recess_opening(b, 'x', FACADE_WALL_X, -1, zc, y0, w, h, depth_in, P_SHADOW,
                   panel_reveal=P_SMOOTH, arch=True, seg=seg,
                   frame=0.10, frame_out=0.08)
    # peana y santo de bulto dentro del nicho sombreado
    ob = -depth_in + 0.02
    box_out(b, 'x', FACADE_WALL_X, -1, zc - 0.30 * w, zc + 0.30 * w, y0, y0 + 0.09 * h,
            ob, 0.10, P_SMOOTH, s_lo=False, s_hi=False, top=True, bot=False, front=True)
    relief_figure(b, zc, y0 + 0.09 * h, 0.70 * h, 0.50 * w, ob + 0.06, 0.14, P_SMOOTH)


def build_fronton(b, lod):
    zc = Z_FACADE
    base = FRONTON_BASE
    R = FRONTON_R
    xf = FACADE_WALL_X - 0.18
    xb = xf + 0.50
    nseg = 16 if lod == 1 else 6
    center = (xf, base, zc)
    # cara frontal semicircular
    for i in range(nseg):
        t0 = -math.pi / 2 + math.pi * i / nseg
        t1 = -math.pi / 2 + math.pi * (i + 1) / nseg
        p0 = (xf, base + R * math.cos(t0), zc + R * math.sin(t0))
        p1 = (xf, base + R * math.cos(t1), zc + R * math.sin(t1))
        b.add_tri(P_SMOOTH, center, p0, p1, (-1, 0, 0))
        # cara trasera (y canto superior en LOD1)
        q0 = (xb, base + R * math.cos(t0), zc + R * math.sin(t0))
        q1 = (xb, base + R * math.cos(t1), zc + R * math.sin(t1))
        b.add_tri(P_SMOOTH, (xb, base, zc), q1, q0, (1, 0, 0))
        if lod == 1:
            b.quad(P_SMOOTH, p0, p1, q1, q0, (0, 1, 0))
    # moldura de arco (banda hacia dentro, para no pasar de 22.0)
    r_in = R - 0.26
    for i in range(nseg):
        t0 = -math.pi / 2 + math.pi * i / nseg
        t1 = -math.pi / 2 + math.pi * (i + 1) / nseg
        p0 = (xf - 0.035, base + R * math.cos(t0), zc + R * math.sin(t0))
        p1 = (xf - 0.035, base + R * math.cos(t1), zc + R * math.sin(t1))
        q0 = (xf - 0.035, base + r_in * math.cos(t0), zc + r_in * math.sin(t0))
        q1 = (xf - 0.035, base + r_in * math.cos(t1), zc + r_in * math.sin(t1))
        b.quad(P_SMOOTH, p0, p1, q1, q0, (-1, 0, 0))
    # abanico de rayos
    rays = 9 if lod == 1 else 3
    xr = xf - 0.05
    for k in range(rays):
        t = -1.15 + 2.30 * k / (rays - 1)
        # rayo radial desde el centro del disco hasta cerca del arco
        dz, dy = math.sin(t), math.cos(t)
        r0, r1 = 0.55, R - 0.42
        wz = 0.035
        p0 = (xr, base + r0 * dy, zc + r0 * dz - wz)
        p1 = (xr, base + r0 * dy, zc + r0 * dz + wz)
        p2 = (xr, base + r1 * dy, zc + r1 * dz + wz)
        p3 = (xr, base + r1 * dy, zc + r1 * dz - wz)
        b.quad(P_SHADOW, p0, p1, p2, p3, (-1, 0, 0))
    # paloma central en relieve
    yd = base + 2.45
    xd = xf - 0.09
    add_box(b, xd, xd + 0.16, yd - 0.14, yd + 0.24, zc - 0.16, zc + 0.16, P_REL_LIGHT, top=True)
    add_box(b, xd - 0.02, xd + 0.12, yd + 0.24, yd + 0.40, zc - 0.07, zc + 0.07, P_REL_LIGHT, top=True)
    if lod == 1:
        for sgn in (-1, 1):
            za, zb = (zc + 0.18, zc + 0.66) if sgn > 0 else (zc - 0.66, zc - 0.18)
            add_box(b, xd + 0.00, xd + 0.10, yd + 0.05, yd + 0.28, za,
                    zb, P_REL_LIGHT, top=True)
            add_box(b, xd + 0.02, xd + 0.10, yd - 0.10, yd + 0.02, zc + sgn * 0.18,
                    zc + sgn * 0.54, P_REL_LIGHT, top=True)
    else:
        add_box(b, xd - 0.03, xd + 0.10, yd + 0.05, yd + 0.26, zc - 0.52, zc + 0.52,
                P_REL_LIGHT, top=True)
    # barandal de hierro delante del fronton
    xr0, xr1 = xf - 0.14, xf - 0.07
    add_box(b, xr0, xr1, H_BALCONY + 0.78, H_BALCONY + 0.88,
            SCREEN_Z0 + 0.35, SCREEN_Z1 - 0.35, P_IRON)
    posts = 4 if lod == 1 else 0
    for k in range(posts):
        z = SCREEN_Z0 + 0.45 + (SCREEN_Z1 - SCREEN_Z0 - 0.9) * k / (posts - 1)
        add_box(b, xr0 + 0.01, xr1 - 0.01, H_BALCONY, H_BALCONY + 0.80,
                z - 0.035, z + 0.035, P_IRON, top=False)
    # pinaculos en las esquinas del remate
    for z in (SCREEN_Z0 + 0.55, SCREEN_Z1 - 0.55):
        if lod == 1:
            add_box(b, FACADE_WALL_X - 0.28, FACADE_WALL_X - 0.06, H_BALCONY,
                    H_BALCONY + 0.30, z - 0.14, z + 0.14, P_REL_LIGHT, top=True)
            add_spire(b, FACADE_WALL_X - 0.17, z, H_BALCONY + 0.30, H_BALCONY + 0.72, 0.24, P_SMOOTH)
        else:
            add_spire(b, FACADE_WALL_X - 0.17, z, H_BALCONY, H_BALCONY + 0.55, 0.24, P_SMOOTH)


def _add_bell_at(b, cx, cz, axis, sign, lod):
    y0, h, r = 20.08, 0.88, 0.27
    if lod == 0:
        if axis == 'x':
            b.quad(P_BRONZE, (cx, y0, cz - r), (cx, y0, cz + r),
                   (cx, y0 + h, cz + r * 0.45), (cx, y0 + h, cz - r * 0.45), (-1 if sign < 0 else 1, 0, 0))
        else:
            b.quad(P_BRONZE, (cx - r, y0, cz), (cx + r, y0, cz),
                   (cx + r * 0.45, y0 + h, cz), (cx - r * 0.45, y0 + h, cz), (0, 0, sign))
        return
    seg = 6
    rings = [(y0, r), (y0 + 0.28 * h, r * 0.80), (y0 + h, r * 0.32)]
    for j in range(len(rings) - 1):
        ya, ra = rings[j]
        yb, rb = rings[j + 1]
        for i in range(seg):
            a0 = 2 * math.pi * i / seg
            a1 = 2 * math.pi * (i + 1) / seg
            p0 = (cx + ra * math.cos(a0), ya, cz + ra * math.sin(a0))
            p1 = (cx + ra * math.cos(a1), ya, cz + ra * math.sin(a1))
            p2 = (cx + rb * math.cos(a1), yb, cz + rb * math.sin(a1))
            p3 = (cx + rb * math.cos(a0), yb, cz + rb * math.sin(a0))
            am = 0.5 * (a0 + a1)
            b.quad(P_BRONZE, p0, p1, p2, p3, (math.cos(am), 0, math.sin(am)))


def _belfry_columns(b, lod, bx0, bx1, bz0, bz1):
    r = 0.16
    y0 = H_BALCONY + 0.28 if lod == 1 else H_BALCONY
    y1 = H_BELFRY_WALL
    xc = 0.5 * (bx0 + bx1)
    zc = 0.5 * (bz0 + bz1)
    for axis, plane, sign, sc in (('x', bx0, -1, zc), ('x', bx1, 1, zc), ('z', bz0, -1, xc), ('z', bz1, 1, xc)):
        for off in (-2.12, -1.62, 1.62, 2.12):
            if lod == 1:
                bulto_column(b, axis, plane, sign, sc + off, y0, y1, r=r, seg=4,
                             stand_off=0.16, h_base=0.20, h_cap=0.24)
            elif axis == 'x':
                wall_x(b, P_SMOOTH, plane + sign * 0.34, sc + off - 0.14, sc + off + 0.14, y0, y1, sign)
            else:
                wall_z(b, P_SMOOTH, plane + sign * 0.34, sc + off - 0.14, sc + off + 0.14, y0, y1, sign)


def build_tower(b, lod, zt0, zt1, south=False):
    xa, xb = TOWER_X0, TOWER_X1
    zc = 0.5 * (zt0 + zt1)
    outer_z = 0.02
    ov_out = {"N": outer_z if not south else 0.0,
              "S": outer_z if south else 0.0}
    # cuerpo de sillar liso (cantera clara) con cornisas delgadas propias de la torre
    box_walls(b, xa, xb, zt0, zt1, 0.0, H_TOWER_SHAFT, zoch=ZOCALO_H,
              faces="NSEW", panel=P_LIGHT)
    ov1 = dict(ov_out, W=0.11, E=0.0)
    cornice_band(b, xa, xb, zt0, zt1, 12.95, h=0.26, over=0.20,
                 panel=P_SMOOTH, top=True, bottom=(lod == 1), overrides=ov1)
    ov2 = dict(ov_out, W=0.11, E=0.0)
    cornice_band(b, xa, xb, zt0, zt1, 15.85, h=0.14, over=0.11,
                 panel=P_SMOOTH, top=True, bottom=(lod == 1), overrides=ov2)
    ov_bal = dict(ov_out, W=0.12, E=0.10)
    cornice_band(b, xa, xb, zt0, zt1, H_BALCONY, h=0.32, over=0.12,
                 panel=P_SMOOTH, top=True, bottom=(lod == 1), overrides=ov_bal)
    rail_rect(b, xa - 0.04, xb + 0.04, zt0 + 0.035, zt1 - 0.035,
              H_BALCONY, H_BALCONY + 1.05, lod)

    # campanario tras el barandal: un arco remetido por lado y columnas pareadas
    bz0, bz1 = zt0 + 0.85, zt1 - 0.85
    bx0, bx1 = xa + 0.78, xb - 0.65
    bw = bz1 - bz0
    aw = 2.45
    ay0, ah = 19.15, 3.25
    xc = 0.5 * (bx0 + bx1)
    aseg = 5 if lod == 1 else 3
    faces = (('x', bx0, -1, zc, bz0, bz1), ('x', bx1, 1, zc, bz0, bz1),
             ('z', bz0, -1, xc, bx0, bx1), ('z', bz1, 1, xc, bx0, bx1))
    for axis, plane, sign, sc, a_lo, a_hi in faces:
        hole = (sc, ay0, aw, ah, True)
        cutout_wall(b, axis, plane, sign, a_lo, a_hi, H_BALCONY, H_BELFRY_WALL,
                    [hole], panel=P_LIGHT, zoch=0.0, seg=aseg)
        recess_opening(b, axis, plane, sign, sc, ay0, aw, ah, 0.70 if lod == 1 else 0.45, P_BELF,
                       panel_reveal=P_SMOOTH, arch=True, seg=aseg, frame=0.0)
        if axis == 'x':
            bcx, bcz = plane - sign * 0.34, sc
        else:
            bcx, bcz = sc, plane - sign * 0.34
        _add_bell_at(b, bcx, bcz, axis, sign, lod)
    if lod == 1:
        cornice_band(b, bx0, bx1, bz0, bz1, H_BALCONY + 0.28, h=0.28, over=0.05,
                     panel=P_SMOOTH, top=True, bottom=False)
    _belfry_columns(b, lod, bx0, bx1, bz0, bz1)
    # cornisa volada del campanario
    cornice_band(b, bx0, bx1, bz0, bz1, H_BELFRY_CORNICE, h=0.40, over=0.34,
                 panel=P_SMOOTH, top=True, bottom=True)
    for px in (bx0 + 0.26, bx1 - 0.26):
        for pz in (bz0 + 0.26, bz1 - 0.26):
            if lod == 1:
                add_box(b, px - 0.14, px + 0.14, H_BELFRY_CORNICE,
                        H_BELFRY_CORNICE + 0.26, pz - 0.14, pz + 0.14, P_SMOOTH, top=True)
                add_spire(b, px, pz, H_BELFRY_CORNICE + 0.26,
                          H_BELFRY_CORNICE + 0.62, 0.22, P_SMOOTH)
            else:
                add_spire(b, px, pz, H_BELFRY_CORNICE, H_BELFRY_CORNICE + 0.58,
                          0.22, P_SMOOTH)
    rd = bw * 0.36
    y_d0 = H_BELFRY_CORNICE
    y_d1 = 25.38
    low_dome(b, xc, zc, y_d0, rd, y_d1, P_AZULEJO, seg=8,
             rings=3 if lod == 1 else 2, uv_ring=True)
    add_box(b, xc - 0.030, xc + 0.030, y_d1, HEIGHT_M, zc - 0.030, zc + 0.030,
            P_IRON, top=True)
    add_box(b, xc - 0.16, xc + 0.16, HEIGHT_M - 0.085, HEIGHT_M - 0.040,
            zc - 0.028, zc + 0.028, P_IRON, top=True)
    if not south:
        opening_flat(b, 'x', xa, -1, zc, 15.15, 0.72, 1.0, panel_dark=P_VANO, arch=False)
    if south:
        zc_clock = zt1 + 0.005
        cx = 0.5 * (xa + xb)
        cy = 15.7
        R = 0.95
        nseg = 12 if lod == 1 else 8
        for i in range(nseg):
            a0 = 2 * math.pi * i / nseg
            a1 = 2 * math.pi * (i + 1) / nseg
            r0, r1 = R, R + 0.16
            p0 = (cx + r0 * math.cos(a0), cy + r0 * math.sin(a0), zc_clock)
            p1 = (cx + r0 * math.cos(a1), cy + r0 * math.sin(a1), zc_clock)
            p2 = (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1), zc_clock)
            p3 = (cx + r1 * math.cos(a0), cy + r1 * math.sin(a0), zc_clock)
            b.quad(P_IRON, p0, p1, p2, p3, (0, 0, 1))
            q0 = (cx, cy, zc_clock + 0.032)
            q1 = (cx + R * math.cos(a0), cy + R * math.sin(a0), zc_clock + 0.032)
            q2 = (cx + R * math.cos(a1), cy + R * math.sin(a1), zc_clock + 0.032)
            b.add_tri(P_SMOOTH, q0, q1, q2, (0, 0, 1))
        z0h, z1h = zc_clock + 0.045, zc_clock + 0.057
        add_box(b, cx - 0.035, cx + 0.035, cy - 0.03, cy + 0.58, z0h, z1h, P_IRON, top=True)
        add_box(b, cx - 0.45, cx - 0.04, cy - 0.035, cy + 0.035, z0h, z1h, P_IRON, top=True)
        add_box(b, cx + 0.04, cx + 0.42, cy - 0.035, cy + 0.035, z0h, z1h, P_IRON, top=True)
        if lod == 1:
            for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                tx, ty = cx + dx * 0.72, cy + dy * 0.72
                add_box(b, tx - 0.05, tx + 0.05, ty - 0.05, ty + 0.05, z0h, z1h,
                        P_IRON, top=True)


def build_side_portal(b, lod):
    # Portada lateral en el testero sur del crucero, bajo la cupula, visible desde el sur.
    xc = -13.0
    zw = TRANSEPT_Z1
    if lod == 0:
        opening_flat(b, 'z', zw, 1, xc, 0.0, 2.1, 4.4, panel_dark=P_DOOR2, arch=True, seg=4)
        opening_flat(b, 'z', zw, 1, xc, 5.2, 1.15, 2.0, panel_dark=P_SHADOW, arch=True, seg=3)
        opening_flat(b, 'z', zw, 1, xc, 8.05, 1.4, 1.7, panel_dark=P_VANO, arch=True, seg=3)
    else:
        opening(b, 'z', zw, 1, xc, 0.0, 2.1, 4.4, panel_dark=P_DOOR2,
                panel_frame=P_MARCO, arch=True, frame=0.26, depth=0.30,
                seg=8, rich=True, door=True)
        opening(b, 'z', zw, 1, xc, 5.2, 1.15, 2.0, panel_dark=P_SHADOW,
                panel_frame=P_SMOOTH, arch=True, frame=0.12, depth=0.20,
                seg=6, rich=True, door=False)
        figure_z(b, xc, zw + 0.17, 5.36, 1.5, 0.55, P_SMOOTH, 0.12)
        opening(b, 'z', zw, 1, xc, 8.05, 1.4, 1.7, panel_dark=P_VANO,
                panel_frame=P_SMOOTH, arch=True, frame=0.13, depth=0.15,
                seg=6, rich=True, door=False)
    yb, w, h = 10.2, 3.6, 1.15
    zf = zw + 0.18
    nseg = 12 if lod == 1 else 6
    center = (xc, yb, zf)
    for i in range(nseg):
        t0 = math.pi * i / nseg
        t1 = math.pi * (i + 1) / nseg
        p0 = (xc + (w / 2) * math.cos(t0), yb + h * math.sin(t0), zf)
        p1 = (xc + (w / 2) * math.cos(t1), yb + h * math.sin(t1), zf)
        b.add_tri(P_SMOOTH, center, p0, p1, (0, 0, 1))
    if lod == 1:
        add_box(b, xc - w / 2 - 0.16, xc + w / 2 + 0.16, yb - 0.22, yb,
                zw + 0.02, zf + 0.05, P_SMOOTH, top=True)
    for i in range(nseg):
        t0 = math.pi * i / nseg
        t1 = math.pi * (i + 1) / nseg
        p0 = (xc + (w / 2 + 0.16) * math.cos(t0), yb + (h + 0.10) * math.sin(t0), zf + 0.04)
        p1 = (xc + (w / 2 + 0.16) * math.cos(t1), yb + (h + 0.10) * math.sin(t1), zf + 0.04)
        q0 = (xc + (w / 2 - 0.05) * math.cos(t0), yb + (h - 0.06) * math.sin(t0), zf + 0.04)
        q1 = (xc + (w / 2 - 0.05) * math.cos(t1), yb + (h - 0.06) * math.sin(t1), zf + 0.04)
        b.quad(P_SMOOTH, p0, p1, q1, q0, (0, 0, 1))
    if lod == 1:
        rmed = 0.34
        cm = (xc, yb + 0.58 * h, zf + 0.045)
        for i in range(8):
            a0 = 2 * math.pi * i / 8
            a1 = 2 * math.pi * (i + 1) / 8
            p0 = (cm[0] + rmed * math.cos(a0), cm[1] + rmed * math.sin(a0), cm[2])
            p1 = (cm[0] + rmed * math.cos(a1), cm[1] + rmed * math.sin(a1), cm[2])
            b.add_tri(P_RELIEF, cm, p0, p1, (0, 0, 1))


def build_chapel_dome(b, cx, cz, y_base, r=1.25, lod=1):
    cylinder_walls(b, cx, cz, y_base, y_base + 1.05, r * 0.82,
                   seg=8 if lod == 1 else 6, panel=P_LIGHT, cap=False)
    low_dome(b, cx, cz, y_base + 1.05, r, y_base + 2.0, P_TEJA,
             seg=8 if lod == 1 else 6, rings=2)
    if lod == 0:
        add_spire(b, cx, cz, y_base + 2.0, y_base + 2.55, 0.35, P_SMOOTH)
        return
    cylinder_walls(b, cx, cz, y_base + 2.0, y_base + 2.30, 0.30,
                   seg=6, panel=P_SMOOTH, cap=False)
    low_dome(b, cx, cz, y_base + 2.30, 0.34, y_base + 2.50, P_SMOOTH, seg=6, rings=1)
    add_box(b, cx - 0.025, cx + 0.025, y_base + 2.50, y_base + 2.78,
            cz - 0.025, cz + 0.025, P_SMOOTH, top=True)
    add_box(b, cx - 0.12, cx + 0.12, y_base + 2.59, y_base + 2.64,
            cz - 0.02, cz + 0.02, P_SMOOTH, top=True)


def build(lod):
    b = Builder()

    # ===== Cuerpos bajos, alas y techos crema =====
    x0, x1 = BLOCK_2[0], BLOCK_2[1]
    z0, z1 = BLOCK_2[2] + INSET, BLOCK_2[3] - INSET
    box_walls(b, x0, x1, z0, z1, 0.0, 9.8, zoch=ZOCALO_H, faces="NS")
    # muros poniente de los dos tramos exteriores del bloque B2
    wall_with_zocalo(b, "x", x0, -1, z0, BLOCK_W[2], 0.0, 9.8, P_WALL)
    wall_with_zocalo(b, "x", x0, -1, BLOCK_W[3], z1, 0.0, 9.8, P_WALL)
    cornice_band(b, x0, x1, z0, z1, 9.8, h=0.26, over=0.12, overrides={"W": 0.0})
    gable_roof_x(b, x0, x1, z0, z1, 9.8, 11.0, Z_AXIS, ends=(True, False))
    add_box(b, x0 + 0.3, x1 - 0.3, 10.86, 11.15, Z_AXIS - 0.16, Z_AXIS + 0.16,
            P_SMOOTH, top=True)

    # Extension poniente detras de la portada, con el mismo perfil de techo que B2
    gable_roof_x(b, -42.50, -37.39, SCREEN_Z0, SCREEN_Z1, 9.8, 11.0, Z_AXIS,
                 ends=(False, False))
    add_box(b, -42.2, -37.69, 10.86, 11.15, Z_AXIS - 0.16, Z_AXIS + 0.16,
            P_SMOOTH, top=True)

    # B3 norte
    bx0, bx1 = BLOCK_3[0], BLOCK_3[1]
    bz0, bz1 = BLOCK_3[2] + INSET, NAVE_Z0
    box_walls(b, bx0, bx1, bz0, bz1, 0.0, 9.8, zoch=ZOCALO_H, faces="N")
    wall_with_zocalo(b, "x", bx0, -1, bz0, z0, 0.0, 9.8, P_WALL)
    cornice_band(b, bx0, bx1, bz0, bz1, 9.8, h=0.26, over=0.12, overrides={"W": 0.0})
    gable_roof_x(b, bx0, bx1, bz0, bz1, 9.8, 11.0, -19.6, ends=(True, True))
    add_box(b, bx0 + 0.3, bx1 - 0.3, 10.86, 11.15, -19.76, -19.44, P_SMOOTH, top=True)

    # B3 sur
    b3s_z0, b3s_z1 = NAVE_Z1, BLOCK_3[3] - INSET
    box_walls(b, bx0, bx1, b3s_z0, b3s_z1, 0.0, 10.3, zoch=ZOCALO_H, faces="S")
    wall_with_zocalo(b, "x", bx0, -1, z1, b3s_z1, 0.0, 10.3, P_WALL)
    cornice_band(b, bx0, bx1, b3s_z0, b3s_z1, 10.3, h=0.26, over=0.12, overrides={"W": 0.0})
    gable_roof_x(b, bx0, bx1, b3s_z0, b3s_z1, 10.3, 11.7, 15.4, ends=(True, True))
    add_box(b, bx0 + 0.3, bx1 - 0.3, 11.56, 11.85, 15.24, 15.56, P_SMOOTH, top=True)

    # B4 norte
    c4x0, c4x1 = BLOCK_4[0], 30.90
    c4n_z0, c4n_z1 = BLOCK_4[2] + INSET, NAVE_Z0
    box_walls(b, c4x0, c4x1, c4n_z0, c4n_z1, 0.0, 11.7, zoch=ZOCALO_H, faces="NE")
    cornice_band(b, c4x0, c4x1, c4n_z0, c4n_z1, 11.7, h=0.28, over=0.13)
    gable_roof_x(b, c4x0, c4x1, c4n_z0, c4n_z1, 11.7, 13.0, -19.6, ends=(True, True))
    add_box(b, c4x0 + 0.3, c4x1 - 0.3, 12.86, 13.15, -19.78, -19.42, P_SMOOTH, top=True)

    # B4 sur
    c4s_z0, c4s_z1 = NAVE_Z1, BLOCK_4[3] - INSET
    box_walls(b, c4x0, c4x1, c4s_z0, c4s_z1, 0.0, 11.5, zoch=ZOCALO_H, faces="SE")
    wall_with_zocalo(b, "x", c4x0, -1, b3s_z1, c4s_z1, 0.0, 11.5, P_WALL)
    cornice_band(b, c4x0, c4x1, c4s_z0, c4s_z1, 11.5, h=0.28, over=0.13, overrides={"W": 0.0})
    gable_roof_x(b, c4x0, c4x1, c4s_z0, c4s_z1, 11.5, 12.8, 19.4, ends=(True, True))
    add_box(b, c4x0 + 0.3, c4x1 - 0.3, 12.66, 12.95, 19.24, 19.56, P_SMOOTH, top=True)

    # Terraza baja del extremo este (recorte INEGI ~0 m)
    add_box(b, 30.90, 34.66, 0.0, 0.35, BLOCK_4[2] + 0.05, BLOCK_4[3] - 0.05,
            P_WALL, top=False, zoch=0.0)
    b.quad(P_SMOOTH, (30.90, 0.35, BLOCK_4[2] + 0.05), (34.66, 0.35, BLOCK_4[2] + 0.05),
           (34.66, 0.35, BLOCK_4[3] - 0.05), (30.90, 0.35, BLOCK_4[3] - 0.05), (0, 1, 0))

    # ===== Nave central (sin ventanas; muro alto) =====
    box_walls(b, NAVE_X0, NAVE_X1, NAVE_Z0, NAVE_Z1, 9.2, NAVE_EAVE,
              zoch=0.0, faces="NS", panel=P_WALL)
    cornice_band(b, NAVE_X0, NAVE_X1, NAVE_Z0, NAVE_Z1, NAVE_EAVE, h=0.30, over=0.14)
    gable_roof_x(b, NAVE_X0, NAVE_X1, NAVE_Z0, NAVE_Z1, NAVE_EAVE, NAVE_RIDGE, Z_AXIS,
                 ends=(False, True))
    add_box(b, NAVE_X0 + 0.3, NAVE_X1 - 0.3, NAVE_RIDGE - 0.14, NAVE_RIDGE + 0.16,
            Z_AXIS - 0.18, Z_AXIS + 0.18, P_SMOOTH, top=True)
    wall_x(b, P_WALL, NAVE_X1, NAVE_Z0, NAVE_Z1, 0.35, NAVE_EAVE, 1)
    if lod == 1:
        opening(b, 'x', NAVE_X1, 1, Z_AXIS, 11.75, 1.5, 2.35, panel_dark=P_VANO,
                panel_frame=P_SMOOTH, arch=True, frame=0.16, depth=0.14, seg=8,
                rich=True, door=False)
    else:
        opening_flat(b, 'x', NAVE_X1, 1, Z_AXIS, 11.75, 1.5, 2.35,
                     panel_dark=P_VANO, arch=True, seg=4)

    # ===== Crucero =====
    box_walls(b, TRANSEPT_X0, TRANSEPT_X1, TRANSEPT_Z0, TRANSEPT_Z1, 10.2, TRANSEPT_EAVE,
              zoch=0.0, faces="NSEW", panel=P_WALL)
    cornice_band(b, TRANSEPT_X0, TRANSEPT_X1, TRANSEPT_Z0, TRANSEPT_Z1, TRANSEPT_EAVE + 0.02,
                 h=0.32, over=0.14)
    gable_roof_z(b, TRANSEPT_X0, TRANSEPT_X1, TRANSEPT_Z0, TRANSEPT_Z1,
                 TRANSEPT_EAVE, TRANSEPT_RIDGE, DOME_CX, ends=(True, True))
    add_box(b, DOME_CX - 0.18, DOME_CX + 0.18, TRANSEPT_RIDGE - 0.14, TRANSEPT_RIDGE + 0.16,
            TRANSEPT_Z0 + 0.3, TRANSEPT_Z1 - 0.3, P_SMOOTH, top=True)

    # ===== Cimborrio y cupula crema alta con cupulin azul y blanco (20.0 m) =====
    R_oct = DOME_R / math.cos(math.pi / 8)
    ang0 = math.pi / 8
    oct_pts = [(DOME_CX + R_oct * math.cos(ang0 + i * math.pi / 4),
                DOME_CZ + R_oct * math.sin(ang0 + i * math.pi / 4)) for i in range(8)]
    y_drum0, y_drum1 = 16.05, 16.75
    for i in range(8):
        xa, za = oct_pts[i]
        xb, zb = oct_pts[(i + 1) % 8]
        mx, mz = 0.5 * (xa + xb) - DOME_CX, 0.5 * (za + zb) - DOME_CZ
        nl = math.hypot(mx, mz)
        nx, nz = mx / nl, mz / nl
        b.quad(P_SMOOTH, (xa, y_drum0, za), (xb, y_drum0, zb),
               (xb, y_drum1, zb), (xa, y_drum1, za), (nx, 0, nz))
        ox = DOME_CX + (xa - DOME_CX) * 1.06
        oz = DOME_CZ + (za - DOME_CZ) * 1.06
        wx = DOME_CX + (xb - DOME_CX) * 1.06
        wz = DOME_CZ + (zb - DOME_CZ) * 1.06
        b.quad(P_SMOOTH, (ox, y_drum1, oz), (wx, y_drum1, wz),
               (wx, y_drum1 + 0.25, wz), (ox, y_drum1 + 0.25, oz), (nx, 0, nz))
        b.quad(P_SMOOTH, (xa, y_drum1 + 0.25, za), (ox, y_drum1 + 0.25, oz),
               (wx, y_drum1 + 0.25, wz), (xb, y_drum1 + 0.25, zb), (0, 1, 0))
    y_dome0 = y_drum1 + 0.25
    y_dome1 = 18.85
    R_top = 0.86
    ts = (0.0, 0.5, 1.0)
    for j in range(2):
        t0, t1 = ts[j], ts[j + 1]
        ra = (R_top + (R_oct - R_top) * math.cos(t0 * math.pi * 0.5)) / R_oct
        rb = (R_top + (R_oct - R_top) * math.cos(t1 * math.pi * 0.5)) / R_oct
        ya = y_dome0 + (y_dome1 - y_dome0) * math.sin(t0 * math.pi * 0.5)
        yb = y_dome0 + (y_dome1 - y_dome0) * math.sin(t1 * math.pi * 0.5)
        for i in range(8):
            xa, za = oct_pts[i]
            xb, zb = oct_pts[(i + 1) % 8]
            mx, mz = 0.5 * (xa + xb) - DOME_CX, 0.5 * (za + zb) - DOME_CZ
            nl = math.hypot(mx, mz)
            nx, nz = mx / nl, mz / nl
            p0 = (DOME_CX + (xa - DOME_CX) * ra, ya, DOME_CZ + (za - DOME_CZ) * ra)
            p1 = (DOME_CX + (xb - DOME_CX) * ra, ya, DOME_CZ + (zb - DOME_CZ) * ra)
            p2 = (DOME_CX + (xb - DOME_CX) * rb, yb, DOME_CZ + (zb - DOME_CZ) * rb)
            p3 = (DOME_CX + (xa - DOME_CX) * rb, yb, DOME_CZ + (za - DOME_CZ) * rb)
            b.quad(P_SMOOTH, p0, p1, p2, p3, (nx, 1, nz))
    y_l0, y_l1 = y_dome1, 19.25
    cylinder_walls(b, DOME_CX, DOME_CZ, y_l0, y_l1, 0.82, seg=8,
                   panel=P_SMOOTH, cap=False)
    low_dome(b, DOME_CX, DOME_CZ, 19.25, 0.95, 19.72, P_CUPULIN, seg=8, rings=2,
             uv_ring=True)
    add_box(b, DOME_CX - 0.032, DOME_CX + 0.032, 19.72, DOME_TOP,
            DOME_CZ - 0.032, DOME_CZ + 0.032, P_IRON, top=True)
    add_box(b, DOME_CX - 0.20, DOME_CX + 0.20, DOME_TOP - 0.09, DOME_TOP - 0.04,
            DOME_CZ - 0.028, DOME_CZ + 0.028, P_IRON, top=True)

    # ===== Torres =====
    build_tower(b, lod, TOWER_N_Z[0], TOWER_N_Z[1], south=False)
    build_tower(b, lod, TOWER_S_Z[0], TOWER_S_Z[1], south=True)

    # ===== Portada completa entre las dos torres (20.5 m): vanos remetidos y columnas de bulto =====
    zc = Z_FACADE
    box_walls(b, SCREEN_X0, SCREEN_X1, SCREEN_Z0, SCREEN_Z1, 0.0, H_BALCONY,
              zoch=ZOCALO_H, faces="NSE", panel=P_LIGHT)
    for yc, hc in ((H_CORNICE1, 0.34), (H_CORNICE2, 0.34), (H_BALCONY, 0.40)):
        cornice_band(b, SCREEN_X0, SCREEN_X1, SCREEN_Z0, SCREEN_Z1, yc, h=hc,
                     over=0.16, panel=P_SMOOTH, top=True, bottom=(lod == 1),
                     overrides={"N": 0.0, "S": 0.0, "W": 0.56, "E": 0.05})
    # salientes de cornisa entre cuerpos sobre cada eje de columnas (labio saliente de 3 caras)
    col_bnds = (-5.05, -2.30, 2.30, 5.05)
    salientes = [(off, 1.36) for off in col_bnds] + [(-8.62, 0.66), (8.62, 0.66)]
    for yc, hc in ((H_CORNICE1, 0.38), (H_CORNICE2, 0.38), (H_BALCONY, 0.44)):
        for s_off, w_sal in salientes:
            if lod == 0:
                continue
            s0s, s1s = zc + s_off - w_sal / 2, zc + s_off + w_sal / 2
            ya, yb = yc - hc, yc
            box_out(b, 'x', FACADE_WALL_X, -1, s0s, s1s, ya, yb, 0.56, 0.62, P_SMOOTH,
                    s_lo=False, s_hi=False, top=True, bot=True, front=True)

    doors = ((0.0, 2.8, 6.5, P_DOOR), (-6.98, 2.05, 4.9, P_DOOR2), (6.98, 2.05, 4.9, P_DOOR2))
    niches = []
    for s in (-3.675, 3.675):
        niches.append((s, 2.80, 1.00, 2.60))
        niches.append((s, 9.55, 1.00, 2.75))
        niches.append((s, 14.85, 1.00, 2.75))
    reliefs = ((0.0, 8.85, 3.20, 4.35, 'large', 3), (0.0, 14.55, 3.20, 3.50, 'large', 1),
               (-6.98, 9.75, 2.15, 2.45, 'small', 0), (6.98, 9.75, 2.15, 2.45, 'small', 0),
               (-6.98, 14.90, 2.15, 2.35, 'small', 0), (6.98, 14.90, 2.15, 2.35, 'small', 0))
    wins = ((-6.98, 6.10, 1.25, 1.50), (6.98, 6.10, 1.25, 1.50))

    holes = []
    for s, w, h, _pd in doors:
        holes.append((zc + s, 0.0, w, h, True))
    for s, y0_n, w, h in niches:
        holes.append((zc + s, y0_n, w, h, True))
    if lod == 1:
        for s, y0_r, w, h, _k, _f in reliefs:
            holes.append((zc + s, y0_r, w, h, False))
        for s, y0_w, w, h in wins:
            holes.append((zc + s, y0_w, w, h, True))
    pseg = 6 if lod == 1 else 4
    cutout_wall(b, 'x', FACADE_WALL_X, -1, SCREEN_Z0, SCREEN_Z1, 0.0, H_BALCONY,
                holes, panel=P_LIGHT, zoch=ZOCALO_H, seg=pseg)

    for s, w, h, pdoor in doors:
        recess_opening(b, 'x', FACADE_WALL_X, -1, zc + s, 0.0, w, h, 0.78 if s == 0.0 else 0.70,
                       pdoor, panel_reveal=P_SMOOTH, arch=True, seg=pseg,
                       frame=(0.24 if s == 0.0 else 0.20) if lod == 1 else (0.14 if s == 0.0 else 0.0),
                       frame_out=0.14 if lod == 1 else 0.06,
                       panel_frame=P_SMOOTH if lod == 1 else P_MARCO)
        if lod == 1:
            # montante central y herrajes de hierro sobre la madera, a planos distintos del fondo
            xbar = FACADE_WALL_X + (0.78 if s == 0.0 else 0.70) - 0.012
            b.quad(P_IRON, (xbar, 0.0, zc + s - 0.025), (xbar, 0.0, zc + s + 0.025),
                   (xbar, h * 0.72, zc + s + 0.025), (xbar, h * 0.72, zc + s - 0.025), (-1, 0, 0))
            for ys in (1.2, 2.5, 3.8):
                b.quad(P_IRON, (xbar - 0.006, ys, zc + s - w / 2 + 0.08),
                       (xbar - 0.006, ys, zc + s + w / 2 - 0.08),
                       (xbar - 0.006, ys + 0.05, zc + s + w / 2 - 0.08),
                       (xbar - 0.006, ys + 0.05, zc + s - w / 2 + 0.08), (-1, 0, 0))

    for s, y0_n, w, h in niches:
        niche_with_saint(b, zc + s, y0_n, w, h, lod, depth_in=0.42, seg=(5 if lod == 1 else 4))
    for s, y0_r, w, h, kind, figs in reliefs:
        relief_panel(b, zc + s, y0_r, w, h, lod, kind, depth=0.20, figs=figs, seg=pseg)
    for s, y0_w, w, h in wins:
        if lod == 0:
            opening_flat(b, 'x', FACADE_WALL_X, -1, zc + s, y0_w, w, h,
                         panel_dark=P_SHADOW, arch=True, seg=3)
            continue
        recess_opening(b, 'x', FACADE_WALL_X, -1, zc + s, y0_w, w, h, 0.32, P_SHADOW,
                       panel_reveal=P_SMOOTH, arch=True, seg=pseg,
                       frame=0.12, frame_out=0.09, panel_frame=P_MARCO)
        if lod == 1:
            xg = FACADE_WALL_X + 0.06
            for zbar in (zc + s - 0.22, zc + s + 0.22):
                b.quad(P_IRON, (xg, y0_w, zbar - 0.018), (xg, y0_w, zbar + 0.018),
                       (xg, y0_w + h - 0.20, zbar + 0.018), (xg, y0_w + h - 0.20, zbar - 0.018), (-1, 0, 0))

    col_y = ((0.0, H_CORNICE1 - 0.34), (H_CORNICE1, H_CORNICE2 - 0.34), (H_CORNICE2, H_BALCONY - 0.40))
    for off in col_bnds:
        for sgn in (-1, 1):
            zcol = zc + off + sgn * 0.30
            for y0c, y1c in col_y:
                if lod == 1:
                    bulto_column(b, 'x', FACADE_WALL_X, -1, zcol, y0c, y1c,
                                 r=0.21, seg=5, stand_off=0.14)
                else:
                    wall_x(b, P_SMOOTH, FACADE_WALL_X - 0.32, zcol - 0.20, zcol + 0.20, y0c, y1c, -1)
    for off in (-8.62, 8.62):
        for y0c, y1c in col_y:
            if lod == 1:
                bulto_column(b, 'x', FACADE_WALL_X, -1, zc + off, y0c, y1c,
                             r=0.21, seg=5, stand_off=0.14)
            else:
                wall_x(b, P_SMOOTH, FACADE_WALL_X - 0.32, zc + off - 0.20, zc + off + 0.20, y0c, y1c, -1)

    # fronton semicircular de 8.5 m con abanico, paloma y barandal
    build_fronton(b, lod)

    # ===== Costado sur: portada lateral, cupulitas de capilla y contrafuertes =====
    build_side_portal(b, lod)
    build_chapel_dome(b, 1.0, 13.0, 11.0, r=1.30, lod=lod)
    build_chapel_dome(b, 13.0, 21.0, 12.30, r=1.30, lod=lod)
    build_chapel_dome(b, 20.0, 27.0, 11.85, r=1.25, lod=lod)

    # contrafuertes: muros altos sin ventanas
    if lod == 1:
        for xc_b in (-30.0, -22.0, -14.0):
            buttress_z(b, xc_b, z0, -1, 9.55, panel=P_WALL)
        for xc_b in (-30.0, -22.0, -17.5):
            buttress_z(b, xc_b, z1, 1, 9.55, panel=P_WALL)
        for xc_b in (-5.0, 0.0, 5.0):
            buttress_z(b, xc_b, bz0, -1, 9.55, panel=P_WALL)
            buttress_z(b, xc_b, b3s_z1, 1, 10.05, panel=P_WALL)
        for xc_b in (14.0, 19.5, 28.5):
            buttress_z(b, xc_b, c4n_z0, -1, 11.45, panel=P_WALL)
        for xc_b in (14.0, 29.0):
            buttress_z(b, xc_b, c4s_z1, 1, 11.25, panel=P_WALL)
        for zc_b in (-26.0, -18.0, -10.0):
            buttress_x(b, zc_b, c4x1, 1, 11.45, panel=P_WALL)
        for zc_b in (12.0, 20.0, 29.0):
            buttress_x(b, zc_b, c4x1, 1, 11.25, panel=P_WALL)
        for xc_b in (-18.0, -12.0):
            buttress_z(b, xc_b, TRANSEPT_Z0, -1, TRANSEPT_EAVE - 0.3, panel=P_WALL)
        buttress_z(b, -19.2, TRANSEPT_Z1, 1, TRANSEPT_EAVE - 0.3, panel=P_WALL)
        buttress_x(b, 24.0, 30.80, 1, 14.5, panel=P_WALL)
    else:
        buttress_z(b, -22.0, z0, -1, 9.55, panel=P_WALL)
        buttress_z(b, -22.0, z1, 1, 9.55, panel=P_WALL)
        for xc_b in (0.0,):
            buttress_z(b, xc_b, bz0, -1, 9.55, panel=P_WALL)
            buttress_z(b, xc_b, b3s_z1, 1, 10.05, panel=P_WALL)
        buttress_z(b, 19.5, c4n_z0, -1, 11.45, panel=P_WALL)
        for xc_b in (14.0, 29.0):
            buttress_z(b, xc_b, c4s_z1, 1, 11.25, panel=P_WALL)
        for zc_b in (-18.0, 20.0):
            buttress_x(b, zc_b, c4x1, 1, 11.45, panel=P_WALL)
        buttress_z(b, -15.0, TRANSEPT_Z0, -1, TRANSEPT_EAVE - 0.3, panel=P_WALL)
        buttress_z(b, -19.2, TRANSEPT_Z1, 1, TRANSEPT_EAVE - 0.3, panel=P_WALL)
        buttress_x(b, 24.0, 30.80, 1, 14.5, panel=P_WALL)

    return b


# ---------------------------------------------------------------------------
# Escritura GLB (atributos compartidos, indices por panel)
# ---------------------------------------------------------------------------

def _vertex_shade(panel, pos, nrm):
    """Color por vertice (COLOR_0): contraste de juntas y oclusion ambiental en remetidos."""
    base = {
        P_WALL: 0.93, P_LIGHT: 0.93, P_SMOOTH: 1.0, P_DOOR: 0.97, P_DOOR2: 0.97,
        P_VANO: 0.95, P_ROOF: 0.92, P_ZOCALO: 0.82, P_BELF: 0.80, P_RELIEF: 0.97,
        P_AZULEJO: 0.95, P_TEJA: 0.94, P_IRON: 0.88, P_SHADOW: 0.80,
        P_REL_LIGHT: 1.0, P_ASUNCION: 0.97, P_MARCO: 0.98, P_CUPULIN: 0.97,
        P_BRONZE: 0.95,
    }.get(panel, 0.95)
    y = pos[1]
    if panel in (P_WALL, P_LIGHT):
        if y < 1.2:
            base *= 0.78 + 0.22 * max(0.0, y / 1.2)
    elif panel == P_ZOCALO:
        base *= 0.80 + 0.20 * max(0.0, min(1.0, y / ZOCALO_H))
    elif panel in (P_SMOOTH, P_MARCO):
        if nrm[1] < -0.25:
            base *= 0.78
    # oclusion por profundidad en los vanos remetidos de la portada (x dentro del muro)
    din = pos[0] - FACADE_WALL_X
    if din > 0.03 and SCREEN_Z0 - 0.2 <= pos[2] <= SCREEN_Z1 + 0.2 and y < H_BALCONY:
        ao = max(0.58, 1.0 - 0.45 * din)
        base *= ao
        if panel in (P_DOOR, P_DOOR2):
            base *= 0.90
    base = max(0.56, min(1.0, base))
    return (base, base, base)


def write_glb(path, b, atlas_png):
    # Dedupe global de vertices
    vmap = {}
    verts = []  # (pos, nrm, uv, panel, color)
    panel_indices = {p: [] for p in range(len(PANELS))}
    used_panels = set()
    tri_total = 0
    for panel, p0, p1, p2, n0, n1, n2, u0, u1, u2 in b.tris:
        used_panels.add(panel)
        tris = ((p0, n0, u0), (p1, n1, u1), (p2, n2, u2))
        n_tri_ids = []
        for pos, nrm, uv in tris:
            nx, ny, nz = vnorm(nrm)
            col = _vertex_shade(panel, pos, (nx, ny, nz))
            key = (
                panel,
                round(pos[0], 4), round(pos[1], 4), round(pos[2], 4),
                round(nx, 4), round(ny, 4), round(nz, 4),
                round(uv[0], 6), round(uv[1], 6),
                round(col[0], 3),
            )
            vid = vmap.get(key)
            if vid is None:
                vid = len(verts)
                vmap[key] = vid
                verts.append((pos, (nx, ny, nz), uv, panel, col))
            n_tri_ids.append(vid)
        panel_indices[panel].extend(n_tri_ids)
        tri_total += 1

    if len(verts) > 65535:
        raise SystemExit(f"demasiados vertices: {len(verts)}")

    raw = bytearray()
    views = []
    accessors = []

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

    xs = [v[0][0] for v in verts]
    ys = [v[0][1] for v in verts]
    zs = [v[0][2] for v in verts]

    pos_blob = bytearray()
    nrm_blob = bytearray()
    uv_blob = bytearray()
    pan_blob = bytearray()
    col_blob = bytearray()
    for pos, nrm, uv, panel, col in verts:
        pos_blob.extend(struct.pack("<3f", pos[0], pos[1], pos[2]))
        nrm_blob.extend(struct.pack("<3b", *[
            max(-127, min(127, int(round(c * 127.0)))) for c in nrm
        ]))
        u = max(0.0, min(1.0, uv[0]))
        v = max(0.0, min(1.0, uv[1]))
        uv_blob.extend(struct.pack("<2B", int(round(u * 255)), int(round(v * 255))))
        pan_blob.append(panel)
        col_blob.extend(struct.pack("<4B",
                                    int(round(col[0] * 255)), int(round(col[1] * 255)),
                                    int(round(col[2] * 255)), 255))

    view_pos = add_view(pos_blob, 34962)
    view_nrm = add_view(nrm_blob, 34962)
    view_uv = add_view(uv_blob, 34962)
    view_pan = add_view(pan_blob, 34962)
    view_col = add_view(col_blob, 34962)

    acc_pos = len(accessors)
    accessors.append({
        "bufferView": view_pos, "componentType": 5126, "count": len(verts), "type": "VEC3",
        "min": [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)],
        "max": [round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)],
    })
    acc_nrm = len(accessors)
    accessors.append({
        "bufferView": view_nrm, "componentType": 5120, "normalized": True,
        "count": len(verts), "type": "VEC3",
    })
    acc_uv = len(accessors)
    accessors.append({
        "bufferView": view_uv, "componentType": 5121, "normalized": True,
        "count": len(verts), "type": "VEC2",
    })
    acc_pan = len(accessors)
    accessors.append({
        "bufferView": view_pan, "componentType": 5121, "normalized": False,
        "count": len(verts), "type": "SCALAR",
    })
    acc_col = len(accessors)
    accessors.append({
        "bufferView": view_col, "componentType": 5121, "normalized": True,
        "count": len(verts), "type": "VEC4",
    })

    primitives = []
    for p in range(len(PANELS)):
        inds = panel_indices[p]
        if not inds:
            continue
        idx_blob = struct.pack("<" + "H" * len(inds), *inds)
        view_idx = add_view(idx_blob, 34963)
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": view_idx, "componentType": 5123, "count": len(inds), "type": "SCALAR",
        })
        primitives.append({
            "attributes": {
                "POSITION": acc_pos,
                "NORMAL": acc_nrm,
                "TEXCOORD_0": acc_uv,
                "COLOR_0": acc_col,
                "_PANEL": acc_pan,
            },
            "indices": acc_idx,
            "material": 0,
            "mode": 4,
        })

    img_view = add_view(atlas_png)
    if len(raw) % 4:
        raw.extend(b"\x00" * (4 - len(raw) % 4))
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "oaxaca-3d/geometry/catedral.py",
            "copyright": "Modelo CC-BY-4.0; huella (c) OpenStreetMap contributors ODbL; alturas INEGI",
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "catedral"}],
        "meshes": [{"name": "catedral", "primitives": primitives}],
        "materials": [{
            "name": "cantera_atlas",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": 0},
                "metallicFactor": 0.0,
                "roughnessFactor": 0.9,
            },
        }],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "textures": [{"sampler": 0, "source": 0}],
        "images": [{"name": "atlas_catedral", "mimeType": "image/png", "bufferView": img_view}],
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": views,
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
    assert len(out) == total
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    bounds = ((round(min(xs), 3), round(max(xs), 3)),
              (round(min(ys), 3), round(max(ys), 3)),
              (round(min(zs), 3), round(max(zs), 3)))
    return len(out), tri_total, len(verts), bounds, len(atlas_png), ([int(k) for k in sorted(used_panels)])


def main():
    atlas = _build_atlas()
    print(f"atlas png bytes={len(atlas)}")
    meta = {
        "version": 1,
        "id": "catedral",
        "name": "Catedral de Oaxaca",
        "city_id": "oaxaca",
        "center": CENTER,
        "heading_deg": HEADING_DEG,
        "height_m": None,
        "height_source": None,
        "height_note": "Altura estimada, no medida: 25.7 m salen de escalar la foto frontal con los 34.8 m que mide la fachada en OSM (barandal 18.7 m, cornisa de campanarios 24.2 m, punta del fronton ~22.0 m). Dentro de la huella INEGI mide como maximo 20.27 m (Modelo Digital de Elevacion de Superficie 1.5 m, 2017-2018); la cupula del crucero (~20 m) y las naves (12 a 16 m) si se midieron con INEGI",
        "author": "Oaxaca 3D (proyecto local)",
        "license": "CC-BY-4.0",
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
        "source": "OpenStreetMap contributors (ODbL 1.0), way 121991412 en pipeline/source/osm_lugares.json (fachada frontal de 34.8 m); INEGI Modelo de Superficie 1.5 m (imagenes 2017-2018, maximo dentro de la huella 20.27 m); Wikipedia en espanol y aleman (catedral metropolitana de Oaxaca); foto frontal de Wikimedia Commons 54.jpg solo consultada para proporciones y color (altura por escala estimada, no medida; ninguna foto copiada ni usada como textura)",
        "attribution": "(c) OpenStreetMap contributors (ODbL); INEGI, Modelo Digital de Elevacion de Superficie 1.5 m; Wikipedia CC BY-SA 4.0",
    }
    for lod in (0, 1):
        mesh = build(lod)
        size, tris, nverts, bounds, texbytes, panels = write_glb(
            OUT_DIR / f"lod{lod}.glb", mesh, atlas)
        limit = 110 * 1024 if lod == 0 else 250 * 1024
        print(f"lod{lod} bytes={size} (limite {limit}) tris={tris} verts={nverts} "
              f"bounds={bounds} tex={texbytes} panels={panels}")
        if size >= limit:
            raise SystemExit(f"lod{lod} excede presupuesto: {size} >= {limit}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    print("meta escrito")


if __name__ == "__main__":
    main()
