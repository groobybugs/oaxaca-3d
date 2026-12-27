#!/usr/bin/env python3
"""Genera public/data/vuelos.json: pista, rodaje, posiciones y helipuertos reales de OSM.

Entradas locales (sin red):
  - pipeline/source/osm_aeropuerto.json: Overpass "out tags geom", OpenStreetMap contributors (ODbL).
  - public/data/dem: relieve Copernicus GLO-30, para comprobar que el circuito libra los cerros.
El circuito aéreo, la flota y las maniobras de rodaje son representativos; no son tráfico real.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import mercantile
import numpy as np
from PIL import Image
from shapely.geometry import Point, Polygon

ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
SOURCE = ROOT / "pipeline" / "source" / "osm_aeropuerto.json"
OUT = ROOT / "public" / "data" / "vuelos.json"
DEM = ROOT / "public" / "data" / "dem"

LON0, LAT0 = CIUDAD["origenes"]["vuelos"]
KX = 111320.0 * math.cos(math.radians(LAT0))
KY = 110540.0

RUNWAY = 26560969
# Ruta real de salida por el rodaje B hasta la posición 3 (OSM ways, en orden).
TAXI_ROUTE = [26560972, 913817263]
PARKED_REFS = ["7", "8", "9"]
ACTIVE_REF = "3"
HELIPADS = [("node", 4336406392), ("way", 662292682), ("way", 662292683)]
HELI_ROUTES = [[0, 1], [1, 2], [2, 0]]
# Circuito representativo por la derecha (este), en metros a lo largo y a la derecha de la pista.
CIRCUIT = {"upwind": 5400, "offset": 1800, "base": -6000, "height": 300}
MIN_CLEARANCE_M = 100.0
TURN_RADIUS_M = 6.0
MERGE_M = 30.0
# Respaldo del centro del avión desde el extremo de la línea OSM de posición (nariz en el tope).
# Orden alineado con PARKED_REFS (7, 8, 9) y los modelos de src/flights.ts (regional, turboprop, airliner).
PARKED_BACK_M = [18.1, 6.35, 18.8]
ACTIVE_BACK_M = 18.8
# Alturas del perfil de vuelo (m sobre la pista); el mismo perfil usa src/flightMath.ts.
CLIMB_EXIT_HEIGHT_M = 150.0
UPWIND_HEIGHT_M = 230.0
BASE_HEIGHT_M = 215.0
FINAL_BASE_HEIGHT_M = 172.0
FINAL_250_HEIGHT_M = 24.0


def to_local(lon: float, lat: float) -> tuple[float, float]:
    return ((lon - LON0) * KX, (lat - LAT0) * KY)


def to_lonlat(x: float, y: float) -> tuple[float, float]:
    return (LON0 + x / KX, LAT0 + y / KY)


def elevation(lng: float, lat: float) -> float:
    t = mercantile.tile(lng, lat, 13)
    b = mercantile.bounds(t)
    px = np.asarray(Image.open(DEM / "13" / str(t.x) / f"{t.y}.webp").convert("RGB")).astype(float)
    col = min(255, int((lng - b.west) / (b.east - b.west) * 256))
    row = min(255, int((b.north - lat) / (b.north - b.south) * 256))
    r, g, bl = px[row, col]
    return float(r * 256 + g + bl / 256 - 32768)


def element_line(el: dict) -> list[tuple[float, float]]:
    return [to_local(p["lon"], p["lat"]) for p in el["geometry"]]


def append_route(route: list[tuple[float, float]], pts: list[tuple[float, float]]) -> None:
    for p in pts:
        if not route or math.hypot(route[-1][0] - p[0], route[-1][1] - p[1]) > 0.05:
            route.append(p)


def smooth(x: float) -> float:
    v = max(0.0, min(1.0, x))
    return v * v * (3.0 - 2.0 * v)


def build_taxi(elements: dict[tuple[str, int], dict]) -> tuple[list[tuple[float, float]], int]:
    out: list[tuple[float, float]] = []
    for way_id in TAXI_ROUTE:
        pts = element_line(elements[("way", way_id)])
        while len(out) >= 2 and math.hypot(out[-2][0] - pts[0][0], out[-2][1] - pts[0][1]) < math.hypot(out[-1][0] - pts[0][0], out[-1][1] - pts[0][1]) - 1e-4:
            out.pop()
        append_route(out, pts)
    if len(out) < 2:
        raise RuntimeError("Ruta de rodaje vacía")
    # El centro del avión se detiene con la nariz en el tope real de la posición.
    p_end, p_prev = out[-1], out[-2]
    bx, by = p_end[0] - p_prev[0], p_end[1] - p_prev[1]
    bl = math.hypot(bx, by)
    out[-1] = (p_end[0] - bx / bl * ACTIVE_BACK_M, p_end[1] - by / bl * ACTIVE_BACK_M)
    hold_index = len(out) - 1
    p = out[-1]
    q = out[-2]
    hx, hy = p[0] - q[0], p[1] - q[1]
    hl = math.hypot(hx, hy)
    hx, hy = hx / hl, hy / hl
    # Giro suave de 180° al final de la posición, sobre la plataforma, y regreso por el mismo eje.
    nx, ny = -hy, hx
    r = TURN_RADIUS_M
    cx, cy = p[0] + nx * r, p[1] + ny * r
    arc: list[tuple[float, float]] = []
    steps = 12
    for k in range(1, steps + 1):
        a = math.pi * k / steps
        rx = -nx * r
        ry = -ny * r
        arc.append((cx + rx * math.cos(a) - ry * math.sin(a), cy + rx * math.sin(a) + ry * math.cos(a)))
    ret: list[tuple[float, float]] = []
    dist = 0.0
    for i in range(len(out) - 1, -1, -1):
        if i < len(out) - 1:
            dist += math.hypot(out[i + 1][0] - out[i][0], out[i + 1][1] - out[i][1])
        off = 2.0 * r * (1.0 - smooth(dist / MERGE_M)) if dist < MERGE_M else 0.0
        ret.append((out[i][0] + nx * off, out[i][1] + ny * off))
    taxi = out + arc + ret[1:]
    return taxi, hold_index


def parking_ways(elements: dict[tuple[str, int], dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for el in elements.values():
        tags = el.get("tags", {})
        if el["type"] == "way" and tags.get("aeroway") == "parking_position" and tags.get("ref") in {str(i) for i in range(1, 10)}:
            out[tags["ref"]] = el
    return out


def position_point(el: dict, back_m: float) -> tuple[list[float], float]:
    pts = element_line(el)
    p, q = pts[-1], pts[-2]
    dx, dy = p[0] - q[0], p[1] - q[1]
    l = math.hypot(dx, dy)
    hx, hy = dx / l, dy / l
    cx, cy = p[0] - hx * back_m, p[1] - hy * back_m
    heading = math.degrees(math.atan2(hx, hy)) % 360.0
    lng, lat = to_lonlat(cx, cy)
    return [round(lng, 7), round(lat, 7), round(heading, 1)], heading


def pad_center(el: dict) -> tuple[float, float]:
    if el["type"] == "node":
        return el["lon"], el["lat"]
    ring = [(g["lon"], g["lat"]) for g in el["geometry"]]
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    c = Polygon(ring).centroid
    return c.x, c.y


def main() -> None:
    elements = {(e["type"], e["id"]): e for e in json.loads(SOURCE.read_text(encoding="utf-8"))["elements"]}
    rw_pts = element_line(elements[("way", RUNWAY)])
    p0 = rw_pts[-1]  # umbral 01 (SO)
    p1 = rw_pts[0]   # umbral 19 (NE)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    u = (dx / length, dy / length)
    v = (u[1], -u[0])
    heading = math.degrees(math.atan2(dx, dy)) % 360.0

    taxi_local, hold_index = build_taxi(elements)
    def along(p: tuple[float, float]) -> float:
        return (p[0] - p0[0]) * u[0] + (p[1] - p0[1]) * u[1]

    spos = parking_ways(elements)
    parked = []
    for ref, back in zip(PARKED_REFS, PARKED_BACK_M):
        if ref not in spos:
            raise RuntimeError(f"Falta posición OSM ref {ref}")
        arr, _ = position_point(spos[ref], back)
        parked.append(arr)

    pads = []
    for kind, osm_id in HELIPADS:
        lng, lat = pad_center(elements[(kind, osm_id)])
        pads.append([round(lng, 7), round(lat, 7), 0.0])

    # Cota de referencia: la más alta del eje de pista (el relieve sube ~7 m de SO a NE).
    airport = max(
        elevation(*to_lonlat(p0[0] + u[0] * s, p0[1] + u[1] * s))
        for s in (0.0, length / 4, length / 2, 3 * length / 4, length)
    )
    entry = along(taxi_local[-1])
    exit_s = along(taxi_local[0])
    c = CIRCUIT
    # Perfil representativo de src/flightMath.ts: (s, lateral, altura).
    nodes = [
        (entry, 0.0, 0.0), (entry + 30, 0.0, 0.0), (entry + 560, 0.0, 0.0),
        (entry + 1500, 0.0, CLIMB_EXIT_HEIGHT_M), (c["upwind"], 0.0, UPWIND_HEIGHT_M),
        (c["upwind"], c["offset"], c["height"]),
        ((c["upwind"] + c["base"]) / 2, c["offset"], c["height"]),
        (c["base"], c["offset"], BASE_HEIGHT_M), (c["base"], 0.0, FINAL_BASE_HEIGHT_M),
        (-250.0, 0.0, FINAL_250_HEIGHT_M), (180.0, 0.0, 1.2), (300.0, 0.0, 0.0),
        (exit_s - 30, 0.0, 0.0), (exit_s, 0.0, 0.0),
    ]
    worst = math.inf
    worst_at = None
    worst_air = math.inf
    worst_air_at = None
    for (s0, l0, h0), (s1, l1, h1) in zip(nodes, nodes[1:]):
        steps = max(2, int(math.hypot(s1 - s0, l1 - l0) / 20))
        for i in range(steps + 1):
            f = i / steps
            s, lateral, z = s0 + (s1 - s0) * f, l0 + (l1 - l0) * f, h0 + (h1 - h0) * f
            lng, lat = to_lonlat(p0[0] + u[0] * s + v[0] * lateral, p0[1] + u[1] * s + v[1] * lateral)
            clearance = airport + z - elevation(lng, lat)
            if lateral != 0.0 and z > 0.0 and clearance < worst:
                worst, worst_at = clearance, (s, lateral, z, lng, lat)
            if z >= MIN_CLEARANCE_M and clearance < worst_air:
                worst_air, worst_air_at = clearance, (s, lateral, z, lng, lat)
    if worst < MIN_CLEARANCE_M:
        raise SystemExit(f"El circuito pasa a {worst:.0f} m del terreno en {worst_at}")
    if worst_air < MIN_CLEARANCE_M:
        raise SystemExit(f"El circuito vuela a {worst_air:.0f} m del terreno en {worst_air_at}")

    heli_worst = math.inf
    heli_cruise_min = math.inf
    for i, j in HELI_ROUTES:
        a = to_local(pads[i][0], pads[i][1])
        b = to_local(pads[j][0], pads[j][1])
        pa = elevation(pads[i][0], pads[i][1])
        pb = elevation(pads[j][0], pads[j][1])
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        cruise = dist / 50.0 + 16.0
        ramp = min(16.0, cruise / 2.0)
        v = dist / (cruise - ramp)
        top = max(pa, pb) + 180.0
        for t in np.linspace(0.0, 18.0 + cruise, 240):
            fly = t - 9.0
            x = min(cruise, max(0.0, fly))
            if x < ramp:
                done = v * x * x / (2.0 * ramp)
            elif x > cruise - ramp:
                y = cruise - x
                done = dist - v * y * y / (2.0 * ramp)
            else:
                done = v * (x - ramp / 2.0)
            f = min(1.0, max(0.0, done / dist))
            if fly <= 0.0:
                z = pa + 30.0 * smooth(t / 9.0)
            elif fly >= cruise:
                z = pb + 30.0 * smooth((9.0 + cruise - fly) / 9.0)
            elif x < cruise / 2.0:
                z = pa + 30.0 + (top - pa - 30.0) * smooth(x / (cruise * 0.35))
            else:
                z = pb + 30.0 + (top - pb - 30.0) * smooth((cruise - x) / (cruise * 0.35))
            lng, lat = to_lonlat(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            clearance = z - elevation(lng, lat)
            if 0.25 < f < 0.75:
                heli_worst = min(heli_worst, clearance)
            heli_cruise_min = min(heli_cruise_min, top - elevation(lng, lat))
    if heli_worst < MIN_CLEARANCE_M or heli_cruise_min < MIN_CLEARANCE_M:
        raise SystemExit(f"Ruta de helicóptero pasa a {heli_worst:.0f} m (crucero {heli_cruise_min:.0f} m) del terreno")

    data = {
        "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
        "note": "Pista 01/19, rodajes, posiciones 1-9 y helipuertos reales; vuelos y flota representativos.",
        "runway": [[round(v, 7) for v in to_lonlat(*p0)], [round(v, 7) for v in to_lonlat(*p1)]],
        "taxi": [[round(v, 7) for v in to_lonlat(*p)] for p in taxi_local],
        "taxiHoldIndex": hold_index,
        "parked": parked,
        "pads": pads,
        "heliRoutes": HELI_ROUTES,
        "circuit": CIRCUIT,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(
        f"pista {length:.0f} m, rumbo {heading:.1f}, aeropuerto {airport:.0f} m, "
        f"margen minimo circuito {worst:.0f} m (z>={MIN_CLEARANCE_M:.0f}: {worst_air:.0f} m), "
        f"helicopteros {heli_worst:.0f} m (crucero {heli_cruise_min:.0f} m), {OUT.stat().st_size} B"
    )
    print(f"rodaje: {len(taxi_local)} puntos, posicion activa ref {ACTIVE_REF}, estacionados refs {PARKED_REFS}")


if __name__ == "__main__":
    main()
