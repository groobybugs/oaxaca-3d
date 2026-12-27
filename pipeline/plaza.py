#!/usr/bin/env python3
"""Build static public/data/plaza.geojson and offline original textures.

Oaxaca 3D, centro histórico. Sin red cuando se pasa el JSON local de Overpass:

  - OSM way 30049804 (Zócalo) y way 30049809 (Alameda de León): piso de cantera
    con borde, inlay y kerb.
  - OSM ways 907563216, 907563218, 907563220, 907563221, 907563222, 1423690985
    (fuentes): espejos de agua y su kerb.
  - OSM way 467214667 (Calle de Macedonio Alcalá, highway=pedestrian): andador
    de losas de cantera verde, de fachada a fachada según las huellas z16 de
    public/data/city.pmtiles y recortado en las calles vehiculares que lo cruzan
    (caché local osm_highways.json).
  - OSM natural=tree: 9 árboles reales; no se inventan árboles ni jardineras.
  - Una sola consulta incluye landuse=grass, leisure=garden y barrier alrededor
    del Zócalo: en esta corrida no hay pasto ni jardines (0) y 8 barrier no se
    dibujan (mobiliario/cierres, no jardineras).
  - Explanada frente a la Catedral: contorno trazado por este proyecto desde
    huellas z16 de city.pmtiles, calles vehiculares OSM, andadores a su guarnición
    de 3.6 m, Alameda y Zócalo; se extiende hasta Alameda y andadores (kind="explanada").
  - Atrio de Santo Domingo (kind="atrio", part="field"): explanada que pasa bajo el
    modelo (hide_ids no recortan) menos DEMÁS edificios, calles y parques OSM.
  - Jardineras del atrio (kind="jardinera", part="field"/"kerb", source="recreacion"):
    3 camas aproximadas y no medidas del lado de Macedonio Alcalá con paso recto libre.
  - Soledad (kind="plaza_arena", part="field"): relleno arena del rectángulo frente a
    la fachada (sin los suelos square existentes; hide_ids no recortan).
  - Monte Albán (kind="pasto_seco"): huella XZ de lod0.glb (centro y heading_deg de
    meta.json) + 20 m, recortada contra calles y edificios ajenos al modelo (no recorta
    `edificiosTapados` de ciudad.json ni huellas que caen dentro de la huella); part="field" y "edge".
  - Quiosco: contorno de exclusión peatonal (planta baja ancha + escalera) como
    kind="quiosco", part="footprint"; lo usan las fuentes y trafficMath.ts.

Texturas originales deterministas (Pillow/NumPy): cantera_pavers.png (losa
cuadrada gris cálido claro ~#B4B2A8 para Zócalo/Alameda/explanada/atrio),
cantera_verde.png (losa de cantera verde clara para el andador Alcalá), grass.png
y tree_canopy_0..3.png.
Las copias WebP de cantera_pavers.webp y cantera_verde.webp se escriben junto a
sus PNG.

Run (offline once the Overpass JSON is saved):
  python3 -B pipeline/plaza.py --input /tmp/overpass_plaza_raw.json \
    --streets-cache /tmp/osm_highways.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import statistics
import struct
import subprocess
import time
from pathlib import Path
from typing import Any

import mapbox_vector_tile as mvt
import mercantile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pmtiles.reader import MmapSource, Reader
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
PLAZA_CFG = CIUDAD["plaza"]
ORIGIN_LON, ORIGIN_LAT = CIUDAD["origenes"]["plaza"]
ZOCALO_WAY_ID = int(PLAZA_CFG.get("osmWayId", 30049804))
ALAMEDA_WAY_ID = int(PLAZA_CFG.get("alamedaOsmWayId", 30049809))
FUENTE_WAY_IDS = tuple(
    int(x) for x in PLAZA_CFG.get(
        "fuentesOsmWayIds",
        [907563216, 907563218, 907563220, 907563221, 907563222, 1423690985],
    )
)
ANDADOR_WAY_ID = int(PLAZA_CFG.get("andadorOsmWayId", 467214667))
EARTH_RADIUS_M = 6371008.8
PMTILES_PATH = PROJECT_ROOT / "public" / "data" / "city.pmtiles"
OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API"
OVERPASS_URLS = (
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
OVERPASS_QUERY = (
    "[out:json][timeout:30];("
    f"way(id:{','.join(str(x) for x in (ZOCALO_WAY_ID, ALAMEDA_WAY_ID, *FUENTE_WAY_IDS))});"
    f'nwr(around:260,{ORIGIN_LAT},{ORIGIN_LON})["landuse"="grass"];'
    f'nwr(around:260,{ORIGIN_LAT},{ORIGIN_LON})["leisure"="garden"];'
    f'nwr(around:260,{ORIGIN_LAT},{ORIGIN_LON})["barrier"];'
    f'node(around:320,{ORIGIN_LAT},{ORIGIN_LON})["natural"="tree"];'
    f'node(around:280,{ORIGIN_LAT},{ORIGIN_LON})["highway"="street_lamp"];'
    ");out geom;"
)
CURL_UA = "generic-osm-script/1.0"

SPRITE_PX = 160
CANOPY_PX = 112  # nominal crown diameter inside the 160 px sprite (icon-size divisor)

# Clases no vehiculares: no recortan el andador; highway=pedestrian lateral se
# considera parte del continuo peatonal.
NON_VEHICULAR = {"footway", "path", "pedestrian", "steps", "corridor", "cycleway", "bridleway"}
# Mismos anchos de calzada por clase que src/streets.ts (ASPHALT_WIDTH_M).
STREET_WIDTH_M = {
    "motorway": 13.0, "trunk": 11.5, "primary": 10.5,
    "motorway_link": 7.0, "trunk_link": 7.0, "primary_link": 7.0,
    "secondary": 8.5, "tertiary": 7.5, "secondary_link": 6.5, "tertiary_link": 6.5,
    "residential": 6.2, "unclassified": 6.5, "living_street": 5.5,
    "service": 4.5, "road": 6.2, "busway": 7.4, "pedestrian": 5.5,
}
MAX_FACADE_HALF_M = 12.0
# Holgura para que, aun redondeando el GeoJSON a 7 decimales (~1 cm), no pise fachadas ni calles.
PAVING_CLEARANCE_M = 0.05
# Trazado propio de la explanada frente a la Catedral (no es polígono OSM):
# región local alrededor de Catedral/Alameda/Zócalo, semilla en el hueco y recorte contra
# huellas z16, calles OSM, Alameda y Zócalo. Se documenta en PLAZA.md.
EXPLANADA_REGION = (-120.0, -10.0, 120.0, 200.0)
EXPLANADA_SEED = (-20.0, 60.0)
# Guarnición real dibujada de los andadores highway=pedestrian: PEDESTRIAN_KERB_WIDTH_M=3.6
# en src/streets.ts (el ancho nominal 5.5 m de STREET_WIDTH_M dejaba 1 m de tierra por lado).
PEDESTRIAN_KERB_HALF_M = 1.8
NON_CUT_STREET_CLASSES = {
    "footway", "path", "steps", "corridor", "cycleway", "proposed", "construction",
}
# Atrio de Santo Domingo: polígono local cuyos bordes caen dentro de fachadas, calles y
# parques OSM (no cortan piso abierto); el contorno final sale del espacio abierto real.
ATRIO_REGION = (
    (158.0, 535.0), (248.0, 527.0), (238.0, 545.0),
    (236.0, 619.5), (183.0, 627.8), (158.0, 630.5),
)
ATRIO_SEED = (198.0, 588.0)
ATRIO_SEARCH_REGION = (140.0, 510.0, 275.0, 650.0)
# Banda de cantera junto al Zócalo para cerrar la franja entre andador peatonal y Zócalo (frente).
ZOCALO_BAND_M = 2.5
# Paso recto libre a la puerta principal de Santo Domingo (local m) y jardineras recreadas
# al lado de Macedonio Alcalá: forma aproximada y NO medida (source="recreacion").
PASO_SD_LINE = ((221.5, 575.0), (160.0, 584.9))
PASO_SD_HALF_M = 4.5
JARDINERA_BOXES_SD = (
    (178.0, 546.0, 192.0, 558.0),
    (182.0, 562.0, 198.0, 574.0),
    (194.0, 584.0, 210.0, 596.0),
)
SOLEDAD_SEARCH_REGION = (-555.0, 275.0, -465.0, 355.0)
SOLEDAD_ARENA_REGION = (-536.0, 296.0, -483.0, 344.0)
SOLEDAD_ARENA_SEED = (-495.0, 320.0)
SUPERFICIES_PATH = PROJECT_ROOT / "public" / "data" / "superficies.pmtiles"
MONTE_ALBAN_DIR = PROJECT_ROOT / "public" / "landmarks" / "monte-alban"
MONTE_ALBAN_BUFFER_M = 20.0
# Exclusión de peatones del quiosco (planta baja ancha medida ~139.5 m2 en INEGI >2 m):
# octágono de 6.80 m de circunradio + escalera sur de 2.20 m.
QUIOSCO_CENTER_LONLAT = (-96.7253456, 17.0605974)
QUIOSCO_WIDE_RADIUS_M = 6.80
QUIOSCO_STAIR_OUT_M = 2.20
QUIOSCO_STAIR_HALF_W_M = 1.50


def mercator_y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))


def to_local(lon: float, lat: float) -> tuple[float, float]:
    c0 = math.cos(math.radians(ORIGIN_LAT))
    x = EARTH_RADIUS_M * math.radians(lon - ORIGIN_LON) * c0
    y = EARTH_RADIUS_M * (mercator_y(lat) - mercator_y(ORIGIN_LAT)) * c0
    return (x, y)


def to_lonlat(x: float, y: float) -> list[float]:
    c0 = math.cos(math.radians(ORIGIN_LAT))
    lon = ORIGIN_LON + math.degrees(x / (EARTH_RADIUS_M * c0))
    my = mercator_y(ORIGIN_LAT) + y / (EARTH_RADIUS_M * c0)
    lat = math.degrees(2.0 * math.atan(math.exp(my)) - math.pi / 2.0)
    return [round(lon, 7), round(lat, 7)]


def ring_lonlat(ring: list[tuple[float, float]] | Any) -> list[list[float]]:
    coords = [to_lonlat(float(p[0]), float(p[1])) for p in ring]
    cleaned: list[list[float]] = []
    for c in coords:
        if not cleaned or c != cleaned[-1]:
            cleaned.append(c)
    if len(cleaned) >= 3 and cleaned[0] != cleaned[-1]:
        cleaned.append(cleaned[0])
    return cleaned


def poly_features(geom: Any, props: dict[str, Any]) -> list[dict[str, Any]]:
    if geom is None or geom.is_empty:
        return []
    geoms = []
    if geom.geom_type == "Polygon":
        geoms = [geom]
    elif geom.geom_type == "MultiPolygon":
        geoms = list(geom.geoms)
    out = []
    for g in geoms:
        if g.area < 2.0:
            continue
        rings = [ring_lonlat(g.exterior.coords)] + [ring_lonlat(h.coords) for h in g.interiors]
        out.append({
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "Polygon", "coordinates": rings},
        })
    return out


def add_paved_polygon(
    features: list[dict[str, Any]],
    poly: Polygon,
    kind: str,
    osm_id: int,
    extra: dict[str, Any] | None = None,
) -> None:
    base = {"kind": kind, "osm_id": int(osm_id), **(extra or {})}
    inner = poly.buffer(-2.6, join_style="mitre") if poly.area >= 120.0 else poly
    if inner.is_empty:
        inner = poly
    border = poly.difference(inner)
    feats = poly_features(inner, {**base, "part": "field", "area_m2": round(inner.area, 1)})
    bfeats = poly_features(border, {**base, "part": "border"})
    # Thin inner inlay accent band (0.45 m wide) framing the paved field.
    inner_inlay = inner.buffer(-0.45, join_style="mitre")
    inlay = inner.difference(inner_inlay) if not inner_inlay.is_empty else Polygon()
    ifeats = poly_features(inlay, {**base, "part": "inlay"})
    features.extend(feats)
    features.extend(bfeats)
    features.extend(ifeats)
    # Crisp outer kerb line (LineString) for a subtle architectural border.
    features.append({
        "type": "Feature",
        "properties": {**base, "part": "kerb"},
        "geometry": {
            "type": "LineString",
            "coordinates": ring_lonlat(poly.exterior.coords),
        },
    })


def add_fountain(features: list[dict[str, Any]], poly: Polygon, osm_id: int, tags: dict[str, Any]) -> None:
    base: dict[str, Any] = {"kind": "fountain", "osm_id": int(osm_id)}
    if tags.get("name"):
        base["name"] = tags["name"]
    for f in poly_features(poly, {**base, "part": "field", "area_m2": round(poly.area, 1)}):
        features.append(f)
    features.append({
        "type": "Feature",
        "properties": {**base, "part": "kerb"},
        "geometry": {"type": "LineString", "coordinates": ring_lonlat(poly.exterior.coords)},
    })


def way_local_polygon(e: dict[str, Any]) -> Polygon | None:
    pts = [to_local(p["lon"], p["lat"]) for p in e.get("geometry", []) if "lon" in p and "lat" in p]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return None
    poly = Polygon(pts)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon":
        return None
    return poly


def _overpass_way(elements: list[dict[str, Any]], way_id: int) -> dict[str, Any]:
    for e in elements:
        if e.get("type") == "way" and e.get("id") == way_id:
            return e
    raise ValueError(f"Falta el way OSM {way_id} en la respuesta Overpass")


def _decode_tile(reader: Reader, tile: mercantile.Tile) -> dict[str, Any]:
    raw = reader.get(16, tile.x, tile.y)
    if not raw:
        return {}
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return mvt.decode(raw)


def _tile_px_to_local(tile: mercantile.Tile, extent: int, px: float, py: float) -> tuple[float, float]:
    b = mercantile.xy_bounds(tile)
    mx = b.left + (px / extent) * (b.right - b.left)
    my = b.bottom + (py / extent) * (b.top - b.bottom)
    lon, lat = mercantile.lnglat(mx, my)
    return to_local(lon, lat)


def _mvt_polygons(geom: dict[str, Any], tile: mercantile.Tile, extent: int) -> list[Polygon]:
    coords = geom.get("coordinates", [])
    raw_polys = [coords] if geom.get("type") == "Polygon" else coords if geom.get("type") == "MultiPolygon" else []
    out: list[Polygon] = []
    for rings in raw_polys:
        local_rings = []
        for ring in rings:
            pts = [_tile_px_to_local(tile, extent, p[0], p[1]) for p in ring]
            if len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) >= 3:
                local_rings.append(pts)
        if not local_rings:
            continue
        pg = Polygon(local_rings[0], local_rings[1:])
        if not pg.is_valid:
            pg = shapely.make_valid(pg)
        if pg.is_empty or pg.area <= 0:
            continue
        if pg.geom_type == "Polygon":
            out.append(pg)
        elif pg.geom_type in ("MultiPolygon", "GeometryCollection"):
            out.extend(g for g in pg.geoms if g.geom_type == "Polygon" and g.area > 0)
    return out


def buildings_around(centerline: LineString, buildings_path: Path = PMTILES_PATH, margin: float = 0.0015) -> Any:
    """Huellas z16 de city.pmtiles alrededor del andador (unión en metros locales)."""
    # Convertir el bounding box local a lon/lat de forma directa usando vértices reales.
    ll = [to_lonlat(x, y) for x, y in centerline.coords]
    west = min(p[0] for p in ll) - margin
    east = max(p[0] for p in ll) + margin
    south = min(p[1] for p in ll) - margin
    north = max(p[1] for p in ll) + margin
    tiles = list(mercantile.tiles(west, south, east, north, [16]))
    parts: list[Polygon] = []
    with buildings_path.open("rb") as f:
        reader = Reader(MmapSource(f))
        for tile in tiles:
            dec = _decode_tile(reader, tile)
            bl = dec.get("buildings", {})
            ext = int(bl.get("extent", 4096))
            for feat in bl.get("features", []):
                for pg in _mvt_polygons(feat["geometry"], tile, ext):
                    if pg.distance(centerline) <= 100.0:
                        parts.append(pg)
    u = unary_union(parts)
    if not u.is_valid:
        u = shapely.make_valid(u)
    return u


def _centerline_info(line: LineString):
    pts = list(line.coords)
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.dist(pts[i - 1], pts[i]))
    return pts, cum


def _at_s(pts: list[tuple[float, float]], cum: list[float], s: float):
    s = max(0.0, min(cum[-1], s))
    for i in range(len(pts) - 1):
        if cum[i] <= s <= cum[i + 1] + 1e-9:
            seg = max(1e-9, cum[i + 1] - cum[i])
            t = (s - cum[i]) / seg
            x = pts[i][0] + t * (pts[i + 1][0] - pts[i][0])
            y = pts[i][1] + t * (pts[i + 1][1] - pts[i][1])
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            l = math.hypot(dx, dy) or 1.0
            return x, y, dx / l, dy / l
    x, y = pts[-1]
    return x, y, 0.0, 1.0


def _s_of_point(pts: list[tuple[float, float]], cum: list[float], pt: tuple[float, float]) -> float:
    best = (1e18, 0.0)
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        if l2 < 1e-12:
            continue
        t = max(0.0, min(1.0, ((pt[0] - ax) * vx + (pt[1] - ay) * vy) / l2))
        qx, qy = ax + t * vx, ay + t * vy
        d = math.hypot(pt[0] - qx, pt[1] - qy)
        if d < best[0]:
            best = (d, cum[i] + t * math.sqrt(l2))
    return best[1]


def _line_dir_at(line: LineString, pt: tuple[float, float]) -> tuple[float, float]:
    pts = list(line.coords)
    best = (1e18, 0.0, 1.0)
    for a, b in zip(pts, pts[1:]):
        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        d = math.hypot(mx - pt[0], my - pt[1])
        if d < best[0]:
            dx, dy = b[0] - a[0], b[1] - a[1]
            l = math.hypot(dx, dy) or 1.0
            best = (d, dx / l, dy / l)
    return best[1], best[2]


def _find_crossings(centerline: LineString, elements: list[dict[str, Any]], pts, cum):
    crossings: list[dict[str, Any]] = []
    for e in elements:
        if e.get("type") != "way" or e.get("id") == ANDADOR_WAY_ID or "geometry" not in e:
            continue
        tags = e.get("tags", {}) or {}
        cls = tags.get("highway")
        if not cls or cls in NON_VEHICULAR:
            continue
        loc = [to_local(p["lon"], p["lat"]) for p in e.get("geometry", []) if "lon" in p and "lat" in p]
        if len(loc) < 2:
            continue
        line = LineString(loc)
        if not line.intersects(centerline):
            continue
        inter = line.intersection(centerline)
        if inter.is_empty:
            continue
        if inter.geom_type == "Point":
            pt = (inter.x, inter.y)
        elif inter.geom_type == "MultiPoint":
            g = next(iter(inter.geoms))
            pt = (g.x, g.y)
        else:
            rp = inter.representative_point()
            pt = (rp.x, rp.y)
        s = _s_of_point(pts, cum, pt)
        _, _, ctx, cty = _at_s(pts, cum, s)
        ox, oy = _line_dir_at(line, pt)
        angle = math.degrees(math.acos(max(-1.0, min(1.0, abs(ctx * ox + cty * oy)))))
        if angle < 30.0:
            continue  # continuación de la misma calle (Valdivieso / Alcalá norte), no cruce
        width = STREET_WIDTH_M.get(cls, 6.2)
        crossings.append({
            "s": s, "id": int(e["id"]), "name": tags.get("name", ""), "class": cls,
            "width_m": width, "line": line, "angle_deg": round(angle, 1),
        })
    crossings.sort(key=lambda c: c["s"])
    merged: list[dict[str, Any]] = []
    for c in crossings:
        if merged and abs(c["s"] - merged[-1]["s"]) < 1.0:
            m = merged[-1]
            m["width_m"] = max(m["width_m"], c["width_m"])
            names = [n for n in (m["name"], c["name"]) if n]
            m["name"] = " / ".join(dict.fromkeys(names))
            m["lines"].append(c["line"])
            m["classes"].append(c["class"])
        else:
            c["lines"] = [c["line"]]
            c["classes"] = [c["class"]]
            merged.append(c)
    return merged


def _filled(values: list[float | None], fallback: float) -> list[float]:
    n = len(values)
    valid = [i for i, v in enumerate(values) if v is not None]
    if not valid:
        return [fallback] * n
    out: list[float | None] = [None] * n
    for i in valid:
        out[i] = values[i]
    for a, b in zip(valid, valid[1:]):
        if b - a > 1:
            va, vb = values[a], values[b]
            for k in range(a + 1, b):
                out[k] = va + (vb - va) * (k - a) / (b - a)
    for k in range(0, valid[0]):
        out[k] = values[valid[0]]
    for k in range(valid[-1] + 1, n):
        out[k] = values[valid[-1]]
    return [float(v) for v in out]


def build_andador(centerline: LineString, buildings: Any, elements: list[dict[str, Any]]):
    pts, cum = _centerline_info(centerline)
    total = cum[-1]
    crossings = _find_crossings(centerline, elements, pts, cum)

    gaps = []
    for c in crossings:
        a = max(0.0, c["s"] - c["width_m"] / 2.0)
        b = min(total, c["s"] + c["width_m"] / 2.0)
        if b > a:
            gaps.append((a, b))
    gaps.sort()
    merged_gaps: list[tuple[float, float]] = []
    for a, b in gaps:
        if merged_gaps and a <= merged_gaps[-1][1] + 1e-6:
            merged_gaps[-1] = (merged_gaps[-1][0], max(merged_gaps[-1][1], b))
        else:
            merged_gaps.append((a, b))
    blocks: list[tuple[float, float]] = []
    cur = 0.0
    for a, b in merged_gaps:
        if a - cur >= 1.0:
            blocks.append((cur, a))
        cur = max(cur, b)
    if total - cur >= 1.0:
        blocks.append((cur, total))

    def ray_dist(x: float, y: float, nx: float, ny: float, sign: float) -> float | None:
        far = MAX_FACADE_HALF_M * 2.0
        ray = LineString([(x, y), (x + nx * sign * far, y + ny * sign * far)])
        inter = buildings.intersection(ray)
        if inter.is_empty:
            return None
        candidates: list[Point] = []
        if inter.geom_type == "Point":
            candidates = [inter]
        elif inter.geom_type == "LineString":
            candidates = [Point(c) for c in inter.coords]
        elif hasattr(inter, "geoms"):
            for g in inter.geoms:
                if g.geom_type == "Point":
                    candidates.append(g)
                elif g.geom_type == "LineString":
                    candidates.extend(Point(c) for c in g.coords)
        if not candidates:
            return None
        return min(math.hypot(p.x - x, p.y - y) for p in candidates)

    step = 0.5
    raw_blocks = []
    all_pos: list[float] = []
    all_neg: list[float] = []
    for s0, s1 in blocks:
        stations = []
        s = s0
        while s <= s1 + 1e-9:
            stations.append(s)
            s += step
        if stations[-1] < s1 - 0.05:
            stations.append(s1)
        else:
            stations[-1] = s1
        pos_vals: list[float | None] = []
        neg_vals: list[float | None] = []
        for st in stations:
            x, y, tx, ty = _at_s(pts, cum, st)
            nx, ny = ty, -tx
            dp = ray_dist(x, y, nx, ny, 1.0)
            dn = ray_dist(x, y, nx, ny, -1.0)
            vp = dp if dp is not None and 0.2 <= dp <= MAX_FACADE_HALF_M else None
            vn = dn if dn is not None and 0.2 <= dn <= MAX_FACADE_HALF_M else None
            pos_vals.append(vp)
            neg_vals.append(vn)
            if vp is not None:
                all_pos.append(vp)
            if vn is not None:
                all_neg.append(vn)
        raw_blocks.append((s0, s1, stations, pos_vals, neg_vals))

    fallback_pos = statistics.median(all_pos) if all_pos else 4.5
    fallback_neg = statistics.median(all_neg) if all_neg else 4.5
    poly_list: list[Polygon] = []
    widths: list[float] = []
    for s0, s1, stations, pos_vals, neg_vals in raw_blocks:
        pfill = _filled(pos_vals, fallback_pos)
        nfill = _filled(neg_vals, fallback_neg)
        left, right = [], []
        for st, dp, dn in zip(stations, pfill, nfill):
            x, y, tx, ty = _at_s(pts, cum, st)
            nx, ny = ty, -tx
            left.append((x + nx * dp, y + ny * dp))
            right.append((x - nx * dn, y - ny * dn))
            widths.append(dp + dn)
        ring = left + list(reversed(right))
        pg = Polygon(ring)
        if not pg.is_valid:
            pg = pg.buffer(0)
        if pg.is_empty:
            continue
        pg = pg.simplify(0.12, preserve_topology=True)
        if pg.is_empty or pg.area < 2.0:
            continue
        poly_list.append(pg)

    andador = unary_union(poly_list) if poly_list else Polygon()
    andador = andador.difference(buildings.buffer(PAVING_CLEARANCE_M))
    street_parts = []
    for c in crossings:
        for line in c["lines"]:
            street_parts.append(
                line.buffer(c["width_m"] / 2.0 + PAVING_CLEARANCE_M, cap_style="flat", join_style="mitre")
            )
    if street_parts:
        andador = andador.difference(unary_union(street_parts))
    if not andador.is_valid:
        andador = andador.buffer(0)
    geoms = [andador] if andador.geom_type == "Polygon" else [g for g in getattr(andador, "geoms", []) if g.geom_type == "Polygon"]
    geoms = [g for g in geoms if g.area >= 2.0]
    andador = unary_union(geoms) if geoms else Polygon()
    paved_len = sum(b - a for a, b in blocks)
    info = {
        "osm_way_id": ANDADOR_WAY_ID,
        "centerline_length_m": round(total, 1),
        "paved_blocks": len(geoms),
        "paved_block_length_m": round(paved_len, 1),
        "area_m2": round(andador.area, 1),
        "width_m": {
            "min": round(min(widths), 2) if widths else None,
            "median": round(statistics.median(widths), 2) if widths else None,
            "max": round(max(widths), 2) if widths else None,
            "method": "rayos normales a las fachadas z16 de city.pmtiles; huecos >12 m interpolados",
        },
        "intersections": [
            {"name": c["name"], "class": c["class"], "width_m": c["width_m"], "s_m": round(c["s"], 1)}
            for c in crossings
        ],
    }
    return andador, info


def buildings_in_region(
    region: Polygon,
    buildings_path: Path = PMTILES_PATH,
    margin: float = 0.0015,
    ignore_ids: set[int] | None = None,
) -> Any:
    """Unión de huellas z16 de city.pmtiles que tocan la región local dada (menos ignore_ids)."""
    minx, miny, maxx, maxy = region.bounds
    ll = [to_lonlat(minx, miny), to_lonlat(maxx, maxy)]
    west = min(p[0] for p in ll) - margin
    east = max(p[0] for p in ll) + margin
    south = min(p[1] for p in ll) - margin
    north = max(p[1] for p in ll) + margin
    tiles = list(mercantile.tiles(west, south, east, north, [16]))
    near = region.buffer(10.0)
    parts: list[Polygon] = []
    with buildings_path.open("rb") as f:
        reader = Reader(MmapSource(f))
        for tile in tiles:
            dec = _decode_tile(reader, tile)
            bl = dec.get("buildings", {})
            ext = int(bl.get("extent", 4096))
            for feat in bl.get("features", []):
                fid = feat.get("id")
                if ignore_ids and fid is not None and int(fid) in ignore_ids:
                    continue
                for pg in _mvt_polygons(feat["geometry"], tile, ext):
                    if pg.bounds[2] < minx - 10 or pg.bounds[0] > maxx + 10 or pg.bounds[3] < miny - 10 or pg.bounds[1] > maxy + 10:
                        continue
                    if pg.intersects(near):
                        parts.append(pg)
    u = unary_union(parts)
    if not u.is_valid:
        u = shapely.make_valid(u)
    return u


def _street_masks(elements: list[dict[str, Any]], region: Any) -> tuple[Any, Any]:
    """Calles vehiculares (ancho por clase) y andadores peatonales (guarnición 3.6 m)."""
    c = PAVING_CLEARANCE_M
    veh_polys: list[Polygon] = []
    ped_polys: list[Polygon] = []
    near = region.buffer(25.0)
    for e in elements:
        if e.get("type") != "way" or not e.get("geometry"):
            continue
        cls = (e.get("tags", {}) or {}).get("highway")
        if not cls or cls in NON_CUT_STREET_CLASSES:
            continue
        pts = [to_local(p["lon"], p["lat"]) for p in e["geometry"] if "lon" in p and "lat" in p]
        if len(pts) < 2:
            continue
        line = LineString(pts)
        if not line.intersects(near):
            continue
        half = PEDESTRIAN_KERB_HALF_M if cls == "pedestrian" else STREET_WIDTH_M.get(cls, 6.2) / 2.0
        sp = line.buffer(half + c, cap_style="round", join_style="round")
        (ped_polys if cls == "pedestrian" else veh_polys).append(sp)
    veh = unary_union(veh_polys) if veh_polys else Polygon()
    ped = unary_union(ped_polys) if ped_polys else Polygon()
    return veh, ped


def _polygon_parts(geom: Any, min_area: float = 2.0) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    items = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    return [g for g in items if g.geom_type == "Polygon" and g.area >= min_area]


def _clean_paved(geom: Any, masks: list[Any]) -> Any:
    """Simplifica a 0.12 m y vuelve a recortar con las máscaras ya holgadas (0.05 m)."""
    u = unary_union(masks) if masks else Polygon()
    out = []
    for g in _polygon_parts(geom):
        pg = g.simplify(0.12, preserve_topology=True).difference(u)
        if not pg.is_valid:
            pg = shapely.make_valid(pg).difference(u)
        out.extend(_polygon_parts(pg))
    return unary_union(out) if out else Polygon()


def build_explanada(
    zocalo: Polygon,
    alameda: Polygon,
    elements: list[dict[str, Any]],
    buildings_path: Path = PMTILES_PATH,
    fountains: Any = None,
    andador: Any = None,
    ignore_ids: set[int] | None = None,
):
    """Traza la explanada frente a la Catedral y su continuidad con Alameda, Zócalo y andadores.

    No es un polígono OSM: sale del espacio abierto menos huellas z16 de edificios que NO
    están en ignore_ids (hide_ids de modelos 3D no recortan: el piso pasa bajo el modelo),
    calles vehiculares por ancho de clase, andadores peatonales a su guarnición de 3.6 m,
    Alameda, Zócalo, fuentes y andador Alcalá. Toma componentes de semilla o pegados a
    Alameda sin corte artificial y la banda de 2.5 m junto al Zócalo.
    """
    region = box(*EXPLANADA_REGION)
    bldgs = buildings_in_region(region, buildings_path, ignore_ids=ignore_ids)
    veh, ped = _street_masks(elements, region)
    base_masks = [bldgs.buffer(PAVING_CLEARANCE_M), veh, ped, alameda.buffer(PAVING_CLEARANCE_M), zocalo.buffer(PAVING_CLEARANCE_M)]
    extra_masks = [m.buffer(PAVING_CLEARANCE_M) for m in (fountains, andador) if m is not None and not m.is_empty]
    masks = base_masks + extra_masks
    opened = region.difference(unary_union(masks))
    seed = Point(*EXPLANADA_SEED)
    comps = [
        g for g in _polygon_parts(opened, 20.0)
        if (g.contains(seed) or g.distance(alameda) <= 1.0)
        and g.boundary.intersection(region.boundary).length < 1e-6
    ]
    zoc_band = opened.intersection(zocalo.buffer(ZOCALO_BAND_M))
    exp = _clean_paved(unary_union(comps + [zoc_band]), masks)
    parts = _polygon_parts(exp)
    info = {
        "area_m2": round(exp.area, 1),
        "fields": len(parts),
        "method": (
            "trazado propio: region local menos huellas z16 no reemplazadas por modelo (hide_ids no recortan), "
            "calles vehiculares por ancho de clase, andadores peatonales a guarnicion 3.6 m, Alameda, Zocalo, fuentes "
            "y andador Alcala; componentes de semilla o contiguos a Alameda sin cortes de borde de region y banda "
            "de 2.5 m junto al Zocalo; no es poligono OSM"
        ),
        "seed_local": list(EXPLANADA_SEED),
        "pedestrian_kerb_half_m": PEDESTRIAN_KERB_HALF_M,
    }
    return exp, info


def _park_polys_from_osm(atrio_elements: list[dict[str, Any]]) -> list[Polygon]:
    out = []
    for e in atrio_elements:
        if e.get("type") != "way":
            continue
        tags = e.get("tags", {}) or {}
        if tags.get("leisure") == "park" or tags.get("landuse") == "grass" or tags.get("leisure") == "garden":
            pg = way_local_polygon(e)
            if pg is not None:
                out.append(pg)
    return out


def build_atrio(
    atrio_elements: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    buildings_path: Path = PMTILES_PATH,
    andador: Any = None,
    ignore_ids: set[int] | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Explanada del atrio de Santo Domingo: open space sin recorte por hide_ids del modelo.

    Los ids de edificio reemplazados por el modelo 3D (hide_ids) no recortan el piso: la
    explanada sale del patio abierto y pasa bajo la huella del modelo, recortada solo por
    los DEMÁS edificios, calles, guarniciones peatonales, andador Alcalá y parques OSM.
    """
    breg = box(*ATRIO_SEARCH_REGION)
    bldgs = buildings_in_region(breg, buildings_path, ignore_ids=ignore_ids)
    veh, ped = _street_masks(elements, breg)
    parks = _park_polys_from_osm(atrio_elements)
    park_u = unary_union(parks).buffer(PAVING_CLEARANCE_M) if parks else Polygon()
    masks = [bldgs.buffer(PAVING_CLEARANCE_M), veh, ped, park_u]
    if andador is not None and not andador.is_empty:
        masks.append(andador.buffer(PAVING_CLEARANCE_M))
    opened = Polygon(ATRIO_REGION).difference(unary_union(masks))
    seed = Point(*ATRIO_SEED)
    comps = [g for g in _polygon_parts(opened, 20.0) if g.contains(seed)]
    old_at = _clean_paved(unary_union(comps) if comps else Polygon(), masks)
    under_model = santo_domingo_footprint().difference(unary_union(masks))
    atrio = _clean_paved(unary_union([old_at, under_model]), masks)
    parts = _polygon_parts(atrio)
    info = {
        "area_m2": round(atrio.area, 1),
        "fields": len(parts),
        "method": (
            "explanada trazada como espacio abierto menos DEMÁS huellas z16 (hide_ids del modelo no recortan: pasa "
            "bajo el modelo), calles por ancho, andadores a guarnicion 3.6 m y parques OSM de osm_atrio_sd.json"
        ),
        "seed_local": list(ATRIO_SEED),
    }
    return atrio, info


def build_jardineras_sd(
    atrio_elements: list[dict[str, Any]],
    elements: list[dict[str, Any]],
    buildings_path: Path = PMTILES_PATH,
    andador: Any = None,
) -> tuple[int, dict[str, Any], list[dict[str, Any]]]:
    """2-4 jardineras aproximadas (recreación, no medidas) del lado de Macedonio Alcalá.

    Dejan libre el paso recto a la puerta principal y no pisan edificios (incluidas las
    huellas hide_ids, para que la tierra no quede bajo fachadas), calles ni andadores.
    Cada jardinera emite field (polígono) y kerb (línea) con source="recreacion".
    """
    breg = box(*ATRIO_SEARCH_REGION)
    b_all = buildings_in_region(breg, buildings_path)
    veh, ped = _street_masks(elements, breg)
    parks = _park_polys_from_osm(atrio_elements)
    park_u = unary_union(parks) if parks else Polygon()
    paso = LineString(list(PASO_SD_LINE)).buffer(PASO_SD_HALF_M, cap_style="flat")
    cuts = [b_all.buffer(0.5), veh.buffer(0.3), ped.buffer(0.2), paso]
    if not park_u.is_empty:
        cuts.append(park_u.buffer(0.2))
    if andador is not None and not andador.is_empty:
        cuts.append(andador.buffer(0.1))
    u = unary_union(cuts)
    feats: list[dict[str, Any]] = []
    total_area = 0.0
    n = 0
    for b in JARDINERA_BOXES_SD:
        parts = _polygon_parts(box(*b).difference(u), 10.0)
        if not parts:
            continue
        pg = max(parts, key=lambda g: g.area)
        for f in poly_features(pg, {"kind": "jardinera", "part": "field", "source": "recreacion", "area_m2": round(pg.area, 1)}):
            feats.append(f)
        feats.append({
            "type": "Feature",
            "properties": {"kind": "jardinera", "part": "kerb", "source": "recreacion"},
            "geometry": {"type": "LineString", "coordinates": ring_lonlat(pg.exterior.coords)},
        })
        total_area += pg.area
        n += 1
    info = {
        "fields": n,
        "area_m2": round(total_area, 1),
        "source": "recreacion",
        "note": "Forma aproximada y no medida (recreacion); OSM no trae las jardineras. Paso recto a la puerta principal libre.",
    }
    return n, info, feats


def _read_glb(glb_path: Path) -> tuple[dict[str, Any], bytes]:
    buf = glb_path.read_bytes()
    if buf[:4] != b"glTF":
        raise ValueError(f"GLB invalido: {glb_path}")
    jlen, jtype = struct.unpack_from("<II", buf, 12)
    if jtype != 0x4E4F534A:
        raise ValueError("Primer chunk GLB no es JSON")
    gltf = json.loads(buf[20:20 + jlen].decode("utf-8"))
    boff = 20 + jlen
    blen, btype = struct.unpack_from("<II", buf, boff)
    if btype != 0x004E4942:
        raise ValueError("Segundo chunk GLB no es BIN")
    return gltf, buf[boff + 8:boff + 8 + blen]


def _glb_accessor(gltf: dict[str, Any], bin_data: bytes, idx: int) -> np.ndarray:
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[acc["componentType"]]
    item = np.dtype(dt).itemsize * ncomp
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or item
    if stride == item:
        return np.frombuffer(bin_data, dtype=dt, count=acc["count"] * ncomp, offset=off).reshape(acc["count"], ncomp)
    return np.stack([np.frombuffer(bin_data, dtype=dt, count=ncomp, offset=off + i * stride) for i in range(acc["count"])])


def model_hide_ids() -> set[int]:
    """Todos los hide_ids de public/landmarks/*/meta.json (huellas reemplazadas por modelos 3D)."""
    ids: set[int] = set()
    for meta_path in sorted((PROJECT_ROOT / "public" / "landmarks").glob("*/meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        ids.update(int(x) for x in meta.get("hide_ids", []))
    return ids


def _glb_ground_geom(glb_path: Path, meta_path: Path, simplify_m: float) -> Any:
    """Proyección XZ de los triángulos del GLB aplicando centro y heading_deg de meta.json."""
    gltf, bin_data = _read_glb(glb_path)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    lon0, lat0 = meta["center"]
    h = math.radians(float(meta.get("heading_deg", 0.0)))
    ch, sh = math.cos(h), math.sin(h)
    cos0 = math.cos(math.radians(lat0))
    my0 = mercator_y(lat0)
    verts_cache: dict[int, list[tuple[float, float]]] = {}
    polys: list[Polygon] = []
    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            pidx = prim["attributes"]["POSITION"]
            if pidx not in verts_cache:
                local_pts = []
                for vx, _vy, vz in _glb_accessor(gltf, bin_data, pidx):
                    e = float(vx) * ch - float(vz) * sh
                    n = -(float(vx) * sh + float(vz) * ch)
                    lon = lon0 + math.degrees(e / (EARTH_RADIUS_M * cos0))
                    lat = math.degrees(2.0 * math.atan(math.exp(my0 + n / (EARTH_RADIUS_M * cos0))) - math.pi / 2.0)
                    local_pts.append(to_local(lon, lat))
                verts_cache[pidx] = local_pts
            lp = verts_cache[pidx]
            idx = _glb_accessor(gltf, bin_data, prim["indices"]).reshape(-1) if "indices" in prim else np.arange(len(lp))
            for tri in np.asarray(lp)[idx].reshape(-1, 3, 2):
                pg = Polygon(tri)
                if not pg.is_valid:
                    pg = pg.buffer(0)
                if not pg.is_empty and pg.area > 0.01:
                    polys.append(pg)
    return unary_union(polys).simplify(simplify_m, preserve_topology=True)


def monte_alban_footprint(glb_path: Path = MONTE_ALBAN_DIR / "lod0.glb", meta_path: Path = MONTE_ALBAN_DIR / "meta.json") -> Polygon:
    """Huella 2D del GLB de Monte Albán (tolerancia 0.25 m); el +20 m va aparte en `buffer`."""
    foot = _glb_ground_geom(glb_path, meta_path, 0.25)
    if foot.geom_type != "Polygon":
        foot = max(_polygon_parts(foot, 1.0), key=lambda g: g.area)
    return foot


def santo_domingo_footprint() -> Any:
    """Huella XZ del modelo 3D de Santo Domingo (lod0.glb + meta.json) en metros locales."""
    sd_dir = PROJECT_ROOT / "public" / "landmarks" / "santo-domingo"
    return _glb_ground_geom(sd_dir / "lod0.glb", sd_dir / "meta.json", 0.5)


def _square_polys_in_region(region: Any) -> list[Polygon]:
    minx, miny, maxx, maxy = region.bounds
    ll = [to_lonlat(minx, miny), to_lonlat(maxx, maxy)]
    west, south = min(p[0] for p in ll) - 0.0015, min(p[1] for p in ll) - 0.0015
    east, north = max(p[0] for p in ll) + 0.0015, max(p[1] for p in ll) + 0.0015
    out: list[Polygon] = []
    with SUPERFICIES_PATH.open("rb") as f:
        reader = Reader(MmapSource(f))
        for tile in mercantile.tiles(west, south, east, north, [16]):
            dec = _decode_tile(reader, tile)
            sl = dec.get("suelos", {})
            ext = int(sl.get("extent", 4096))
            for feat in sl.get("features", []):
                if (feat.get("properties", {}) or {}).get("kind") != "square":
                    continue
                for pg in _mvt_polygons(feat["geometry"], tile, ext):
                    if pg.intersects(region):
                        out.append(pg)
    return out


def build_soledad_arena(elements: list[dict[str, Any]], buildings_path: Path = PMTILES_PATH, ignore_ids: set[int] | None = None) -> tuple[Any, dict[str, Any]]:
    """Relleno arena del rectángulo frente a la Soledad (dentro del hueco de las plazas cuadradas).

    Cubre la franja rectangular sin piso junto a la fachada y pasa bajo el modelo (174106
    está en ignore_ids); no pisa los cuadrados arena ya existentes, DEMÁS edificios ni calles.
    """
    sreg = box(*SOLEDAD_SEARCH_REGION)
    b_nh = buildings_in_region(sreg, buildings_path, ignore_ids=ignore_ids)
    veh, ped = _street_masks(elements, sreg)
    sq_u = unary_union(_square_polys_in_region(sreg))
    masks = [b_nh.buffer(PAVING_CLEARANCE_M), veh, ped, sq_u.buffer(PAVING_CLEARANCE_M)]
    opened = box(*SOLEDAD_ARENA_REGION).difference(unary_union(masks))
    seed = Point(*SOLEDAD_ARENA_SEED)
    comps = [g for g in _polygon_parts(opened, 5.0) if g.contains(seed)]
    sol = _clean_paved(unary_union(comps) if comps else Polygon(), masks)
    info = {
        "area_m2": round(sol.area, 1),
        "fields": len(_polygon_parts(sol)),
        "method": "hueco rectangular frente a Soledad sin los suelos kind=square existentes; hide_ids no recorta; arena #d6c6a6",
    }
    return sol, info


def build_pasto_seco(
    elements: list[dict[str, Any]],
    buildings_path: Path = PMTILES_PATH,
) -> tuple[Any, dict[str, Any]]:
    """Polígono `pasto_seco`: huella del GLB +20 m sin pisar calles ni edificios ajenos.

    No recorta los `edificiosTapados` de ciudad.json (los tapa el modelo) ni los edificios que
    caen dentro de la huella del modelo; calles y demás edificios sí recortan.
    """
    foot = monte_alban_footprint()
    foot20 = foot.buffer(MONTE_ALBAN_BUFFER_M, join_style="round", resolution=8)
    region = box(*foot20.bounds)
    tap_ids = {int(x) for mod in CIUDAD["modelos"].values() for x in mod.get("edificiosTapados", [])}
    bldgs_other = buildings_in_region(region, buildings_path, ignore_ids=tap_ids)
    parts_other = [g for g in getattr(bldgs_other, "geoms", [bldgs_other]) if not g.is_empty]
    bldgs = unary_union([g for g in parts_other if not foot.buffer(0.05).covers(g)])
    veh, ped = _street_masks(elements, region)
    masks = [bldgs.buffer(PAVING_CLEARANCE_M), veh, ped]
    cut = _clean_paved(foot20.difference(unary_union(masks)), masks)
    info = {
        "area_m2": round(cut.area, 1),
        "fields": len(_polygon_parts(cut)),
        "footprint_area_m2": round(foot.area, 1),
        "buffer_m": MONTE_ALBAN_BUFFER_M,
        "method": (
            "huella XZ de public/landmarks/monte-alban/lod0.glb con centro y heading_deg de meta.json, buffer +20 m; "
            "recorte 0.05 m contra calles OSM y huellas z16 ajenas (no recorta edificiosTapados de ciudad.json "
            "ni edificios dentro de la huella del modelo)"
        ),
    }
    return cut, info


def quiosco_footprint_polygon() -> Polygon:
    """Contorno de exclusión del quiosco (planta baja ancha + escalera sur)."""
    cx, cy = to_local(*QUIOSCO_CENTER_LONLAT)
    r = QUIOSCO_WIDE_RADIUS_M
    phase = math.pi / 8.0
    pts = [(cx + r * math.cos(phase + k * math.pi / 4.0), cy - r * math.sin(phase + k * math.pi / 4.0)) for k in range(8)]
    oct_poly = Polygon(pts)
    south = cy - r * math.cos(math.pi / 8.0)
    stair = box(cx - QUIOSCO_STAIR_HALF_W_M, south - QUIOSCO_STAIR_OUT_M, cx + QUIOSCO_STAIR_HALF_W_M, south + 0.1)
    out = unary_union([oct_poly, stair])
    if not out.is_valid:
        out = out.buffer(0)
    return out


def build_geojson(
    overpass: dict[str, Any],
    streets_cache: Path | None,
    buildings_path: Path = PMTILES_PATH,
    atrio_overpass: dict[str, Any] | None = None,
) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    elements = overpass.get("elements", [])
    by_id = {e.get("id"): e for e in elements if e.get("type") == "way"}
    fountain_polys: list[Polygon] = []

    # 1) Zócalo (OSM way 30049804) y Alameda de León (OSM way 30049809).
    for way_id, label, kind in (
        (ZOCALO_WAY_ID, "zocalo", "plaza"),
        (ALAMEDA_WAY_ID, "alameda", "alameda"),
    ):
        e = by_id.get(way_id)
        if e is None:
            raise ValueError(f"Falta el way OSM {way_id} ({label}) en la respuesta Overpass")
        poly = way_local_polygon(e)
        if poly is None:
            raise ValueError(f"Polígono inválido para el way OSM {way_id} ({label})")
        tags = e.get("tags", {}) or {}
        add_paved_polygon(
            features, poly, kind, way_id,
            {"osm_square": tags.get("place") == "square", "name": tags.get("name", label)},
        )

    # 2) Fuentes reales (OSM ways dados).
    fountain_count = 0
    for fid in FUENTE_WAY_IDS:
        e = by_id.get(fid)
        if e is None:
            raise ValueError(f"Falta la fuente OSM way {fid} en la respuesta Overpass")
        poly = way_local_polygon(e)
        if poly is None or poly.area < 1.0:
            raise ValueError(f"Polígono inválido para la fuente OSM way {fid}")
        fountain_polys.append(poly)
        add_fountain(features, poly, fid, e.get("tags", {}) or {})
        fountain_count += 1

    # 3) Andador Macedonio Alcalá (OSM highway=pedestrian) de fachada a fachada.
    if not (streets_cache and streets_cache.exists()):
        raise ValueError("Falta --streets-cache (osm_highways.json) para el andador/explanada")
    hw = json.loads(streets_cache.read_text(encoding="utf-8")).get("elements", [])
    hw_by_id = {e.get("id"): e for e in hw if e.get("type") == "way"}
    al = hw_by_id.get(ANDADOR_WAY_ID)
    if al is None:
        raise ValueError(f"Falta el way {ANDADOR_WAY_ID} (andador) en {streets_cache}")
    centerline = LineString([to_local(p["lon"], p["lat"]) for p in al["geometry"] if "lon" in p and "lat" in p])
    bldgs = buildings_around(centerline, buildings_path)
    andador, andador_info = build_andador(centerline, bldgs, hw)
    if not andador.is_empty:
        for f in poly_features(andador, {
            "kind": "andador", "part": "field", "osm_id": ANDADOR_WAY_ID,
            "name": al.get("tags", {}).get("name", "Calle de Macedonio Alcalá"),
        }):
            features.append(f)

    # 3b) Explanada frente a la Catedral y pegada a Alameda/Zócalo: hide_ids de modelos no recortan.
    ignore_ids = model_hide_ids()
    zocalo_poly = way_local_polygon(by_id[ZOCALO_WAY_ID])
    alameda_poly = way_local_polygon(by_id[ALAMEDA_WAY_ID])
    fountains_u = unary_union(fountain_polys)
    explanada, explanada_info = build_explanada(
        zocalo_poly, alameda_poly, hw, buildings_path, fountains=fountains_u, andador=andador, ignore_ids=ignore_ids,
    )
    for g in _polygon_parts(explanada):
        features.extend(poly_features(g, {
            "kind": "explanada", "part": "field", "area_m2": round(g.area, 1),
        }))

    # 3d) Atrio de Santo Domingo: explanada bajo el modelo (hide_ids no recortan) + jardineras recreadas.
    atrio_info: dict[str, Any] = {"area_m2": 0.0, "fields": 0}
    atrio_elements = atrio_overpass.get("elements", []) if atrio_overpass is not None else []
    if atrio_overpass is not None:
        atrio, atrio_info = build_atrio(
            atrio_elements, hw, buildings_path, andador=andador, ignore_ids=ignore_ids,
        )
        for g in _polygon_parts(atrio):
            features.extend(poly_features(g, {
                "kind": "atrio", "part": "field", "area_m2": round(g.area, 1),
            }))
    jardinera_count, jardinera_info, jardinera_feats = build_jardineras_sd(
        atrio_elements, hw, buildings_path, andador=andador,
    )
    features.extend(jardinera_feats)

    # 3e) Rectángulo frente a la Soledad con el piso arena de su plaza (kind="plaza_arena").
    sol_arena, sol_arena_info = build_soledad_arena(hw, buildings_path, ignore_ids=ignore_ids)
    for g in _polygon_parts(sol_arena):
        features.extend(poly_features(g, {
            "kind": "plaza_arena", "part": "field", "area_m2": round(g.area, 1),
        }))
    pasto_seco, pasto_seco_info = build_pasto_seco(hw, buildings_path)
    for g in _polygon_parts(pasto_seco):
        features.extend(poly_features(g, {
            "kind": "pasto_seco", "part": "field", "area_m2": round(g.area, 1),
        }))
        for part in _polygon_parts(g):
            features.append({
                "type": "Feature",
                "properties": {"kind": "pasto_seco", "part": "edge"},
                "geometry": {"type": "LineString", "coordinates": ring_lonlat(part.exterior.coords)},
            })

    # 3c) Exclusión de peatones en el quiosco (la usan las fuentes igual en trafficMath.ts).
    quiosco_fp = quiosco_footprint_polygon()
    for f in poly_features(quiosco_fp, {
        "kind": "quiosco", "part": "footprint", "area_m2": round(quiosco_fp.area, 1),
    }):
        features.append(f)

    # 4) Árboles reales OSM (posiciones exactas; crown_m/tone son estilo gráfico).
    tree_count = 0
    lamp_count = 0
    seen_nodes: set[int] = set()
    for e in elements:
        if e.get("type") != "node" or e["id"] in seen_nodes:
            continue
        if "lon" not in e or "lat" not in e:
            continue
        tags = e.get("tags", {}) or {}
        if tags.get("natural") == "tree":
            seen_nodes.add(e["id"])
            tree_count += 1
            oid = int(e["id"])
            leaf_type = tags.get("leaf_type")
            leaf_cycle = tags.get("leaf_cycle")
            if leaf_cycle == "evergreen":
                tone = (oid % 2)
            else:
                tone = ((oid * 2654435761) % 997) % 4
            crown_m = round(8.8 + ((oid * 7919) % 29) / 10.0, 1)
            features.append({
                "type": "Feature",
                "properties": {
                    "kind": "tree",
                    "osm_id": oid,
                    "tone": int(tone),
                    "crown_m": crown_m,
                    "leaf_type": leaf_type,
                    "leaf_cycle": leaf_cycle,
                },
                "geometry": {"type": "Point", "coordinates": to_lonlat(*to_local(e["lon"], e["lat"]))},
            })
        elif tags.get("highway") == "street_lamp":
            seen_nodes.add(e["id"])
            lamp_count += 1
            features.append({
                "type": "Feature",
                "properties": {"kind": "lamp", "osm_id": int(e["id"])},
                "geometry": {"type": "Point", "coordinates": [round(e["lon"], 7), round(e["lat"], 7)]},
            })

    # 5) Una sola consulta de pasto/jardines/barriers: se cuenta lo que hay, sin inventar.
    grass_count = sum(1 for e in elements if (e.get("tags") or {}).get("landuse") == "grass")
    garden_count = sum(1 for e in elements if (e.get("tags") or {}).get("leisure") == "garden")
    barrier_count = sum(1 for e in elements if (e.get("tags") or {}).get("barrier"))

    return {
        "type": "FeatureCollection",
        "name": f"{CIUDAD['nombre']} · {CIUDAD['plaza']['nombreLugar']}, Alameda y andador Macedonio Alcalá",
        "attribution": OSM_ATTRIBUTION,
        "license": "ODbL-1.0",
        "metadata": {
            "origin": [ORIGIN_LON, ORIGIN_LAT],
            "local_crs": "metros locales de terreno [este, norte] respecto a origin; GeoJSON en WGS84 [lon, lat]",
            "timestamp_osm_base": overpass.get("osm3s", {}).get("timestamp_osm_base"),
            "source": OSM_ATTRIBUTION,
            "overpass_url": OVERPASS_URLS[0],
            "counts": {
                "trees": tree_count,
                "pedestrian_ways": 0,
                "square_ways": sum(1 for e in elements if e.get("id") == ZOCALO_WAY_ID),
                "plaza_ways": 2,
                "alameda_ways": 1,
                "fountain_ways": fountain_count,
                "andador_ways": 1 if andador_info else 0,
                "explanada_fields": explanada_info.get("fields", 0),
                "quiosco_footprints": 1,
                "street_lamps": lamp_count,
                "grass_ways": grass_count,
                "garden_ways": garden_count,
                "barrier_elements": barrier_count,
                "atrio_fields": atrio_info.get("fields", 0),
                "jardinera_fields": jardinera_count,
                "pasto_seco_fields": pasto_seco_info.get("fields", 0),
                "plaza_arena_fields": sol_arena_info.get("fields", 0),
            },
            "andador": andador_info,
            "explanada": explanada_info,
            "atrio": atrio_info,
            "jardinera": jardinera_info,
            "soledad_arena": sol_arena_info,
            "pasto_seco": pasto_seco_info,
            "note": (
                "Zócalo y Alameda: polígonos reales OSM (ways 30049804 y 30049809). "
                "Fuentes: polígonos reales OSM. Andador Alcalá: centro real OSM way 467214667 y fachadas z16. "
                "Explanada (Catedral) y atrio (Santo Domingo): trazado propio desde huellas z16 sin recorte por los "
                "hide_ids de public/landmarks/*/meta.json (pasan bajo el modelo), recortadas por DEMÁS edificios, "
                "calles vehiculares y andadores a su guarnición de 3.6 m; no son polígonos OSM. "
                "Jardineras del atrio (3, source=recreacion): forma aproximada y no medida, lado de Macedonio Alcalá, "
                "paso recto libre a la puerta principal. Plaza_arena frente a la Soledad: hueco sin suelos square "
                "existentes, piso arena de la plaza. Monte Albán: pasto_seco huella lod0.glb +20 m sin pisar calles "
                "ni edificios ajenos (no recorta edificiosTapados de ciudad.json ni los de dentro de la huella). "
                "Quiosco: exclusión peatonal medida. Árboles: posiciones reales OSM."
            ),
        },
        "features": features,
    }


def _periodic_value_noise(size: int, cells: int, seed: int) -> np.ndarray:
    """Smooth value noise periodic over `size` pixels with `cells` lattice cells per side."""
    r = np.random.default_rng(seed)
    lat = r.normal(0.0, 1.0, size=(cells, cells)).astype(np.float32)
    coords = np.linspace(0.0, cells, size, endpoint=False, dtype=np.float32)
    fl = np.floor(coords)
    i0 = fl.astype(np.int32) % cells
    i1 = (i0 + 1) % cells
    f = (coords - fl).astype(np.float32)
    w = (f * f * (3.0 - 2.0 * f)).astype(np.float32)
    wx = w[None, :]
    wy = w[:, None]
    v00 = lat[i0[:, None], i0[None, :]]
    v01 = lat[i0[:, None], i1[None, :]]
    v10 = lat[i1[:, None], i0[None, :]]
    v11 = lat[i1[:, None], i1[None, :]]
    return (v00 * (1.0 - wx) + v01 * wx) * (1.0 - wy) + (v10 * (1.0 - wx) + v11 * wx) * wy


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _seamless_slab_paving(
    path: Path,
    base_rgb: tuple[float, float, float],
    seed: int,
    slab_w: int = 64,
    slab_h: int = 32,
    joint_px: int = 3,
    joint_scale: float = 0.78,
    rim_scale: float = 0.94,
    tone_amp: float = 0.020,
    mottle_amp: float = 0.008,
    grain_amp: float = 0.005,
    running_bond: bool = True,
    mineral_amp: float = 0.0045,
) -> None:
    """256x256 losa rectangular en hileras (o cuadrícula si running_bond=False), sin costuras.

    Todas las modulaciones son multiplicativas sobre la familia base; las juntas
    (joint_px texeles) y su bisel interior (rim_scale) se repiten exactos al
    envolver la textura, de modo que el mosaico es seamless.
    """
    size = 256
    rng = np.random.default_rng(seed)
    base = np.array(base_rgb, dtype=np.float32)
    rows = size // slab_h
    cols = size // slab_w
    tone = rng.uniform(-tone_amp, tone_amp, size=(rows, cols)).astype(np.float32)
    yy, xx = np.mgrid[0:size, 0:size]
    row = (yy // slab_h) % rows
    shift = (row % 2) * (slab_w // 2) if running_bond else 0
    local_x = (xx - shift) % size
    col = (local_x // slab_w) % cols
    dx = local_x % slab_w
    dy = yy % slab_h
    slab_tone = tone[row, col]
    mottle = mottle_amp * (
        0.55 * _periodic_value_noise(size, 8, seed + 11)
        + 0.45 * _periodic_value_noise(size, 16, seed + 12)
    )
    grain = rng.normal(0.0, grain_amp, size=(size, size)).astype(np.float32)
    joint = (dx < joint_px) | (dy < joint_px)
    rim = ((dx == joint_px) | (dy == joint_px)) | ((dx == joint_px + 1) | (dy == joint_px + 1))
    scale = 1.0 + slab_tone + mottle + grain
    scale = np.where(rim, (1.0 + slab_tone * 0.7 + mottle) * rim_scale, scale)
    scale = np.where(joint, (1.0 + slab_tone * 0.35) * joint_scale + grain * 0.4, scale)
    # Variación mineral muy leve dentro de la familia base.
    mineral = _periodic_value_noise(size, 12, seed + 13) * mineral_amp
    r = base[0] * scale * (1.0 + mineral * 0.8)
    g = base[1] * scale * (1.0 + mineral * 1.0)
    b = base[2] * scale * (1.0 + mineral * 0.78)
    rgb = np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8)
    alpha = np.full((size, size, 1), 255, dtype=np.uint8)
    Image.fromarray(np.concatenate([rgb, alpha], axis=-1), "RGBA").save(path, optimize=True)


def _seamless_cantera(path: Path) -> None:
    """256x256 seamless losa cuadrada gris cálido claro (~#B4B2A8) para Zócalo/Alameda/explanada.

    Referencia 24.jpg: piezas de ~60 cm en cuadrícula alineada, gris cálido desaturado
    (R≈G>B levemente, media #B4B2A8) y juntas de muy bajo contraste (2 texeles, 0.92).
    """
    _seamless_slab_paving(
        path,
        base_rgb=(182.0, 180.0, 170.0),
        seed=20261224,
        slab_w=64,
        slab_h=64,
        joint_px=2,
        joint_scale=0.92,
        rim_scale=0.975,
        tone_amp=0.012,
        mottle_amp=0.004,
        grain_amp=0.003,
        running_bond=False,
        mineral_amp=0.002,
    )


def _seamless_grass(path: Path) -> None:
    """256x256 original seamless Mexican highland grass texture.

    Muted olive-meadow greens with soft dry straw-olive patches and gentle mowing
    bands. Uses coprime lattice periods (3, 5, 7, 11) and non-axis-aligned integer
    wavenumbers on the 256 px torus so the tile is seamless without grid-aligned
    repetition. Opaque RGBA.
    """
    size = 256
    rng = np.random.default_rng(20261225)

    base_green = np.array([141.0, 161.0, 110.0], dtype=np.float32)   # muted highland olive-meadow
    lush_green = np.array([121.0, 146.0, 97.0], dtype=np.float32)    # deeper irrigated turf
    sage_green = np.array([154.0, 171.0, 119.0], dtype=np.float32)   # sunlit sage olive
    dry_olive = np.array([166.0, 168.0, 116.0], dtype=np.float32)    # soft dry highland straw-olive

    patch = (
        0.55 * _periodic_value_noise(size, 3, 9101)
        + 0.30 * _periodic_value_noise(size, 5, 9102)
        + 0.15 * _periodic_value_noise(size, 11, 9103)
    )
    patch = patch / (np.std(patch) + 1e-6)

    dry = (
        0.60 * _periodic_value_noise(size, 3, 9201)
        + 0.28 * _periodic_value_noise(size, 7, 9202)
        + 0.12 * _periodic_value_noise(size, 11, 9203)
    )
    dry = dry / (np.std(dry) + 1e-6)

    # Base turf blend: deeper green in hollows, lighter sage on crowns.
    t_sage = _smoothstep(-0.9, 1.3, patch)[..., None]
    t_lush = _smoothstep(0.2, -1.3, patch)[..., None]
    col = base_green[None, None, :] * (1.0 - 0.55 * t_sage - 0.45 * t_lush)
    col += sage_green[None, None, :] * (0.55 * t_sage) + lush_green[None, None, :] * (0.45 * t_lush)

    # Soft dry patches (low contrast, max ~0.6 blend in patch cores, never neon or brown).
    dry_mask = _smoothstep(0.75, 2.1, dry)[..., None]
    col = col * (1.0 - 0.60 * dry_mask) + dry_olive[None, None, :] * (0.60 * dry_mask)

    # Soft mowing bands along a non-axis-aligned torus direction (wavenumber 3, 2 -> ~71 px period),
    # with gentle organic phase warp so bands never form a rigid grid.
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    warp = 0.55 * _periodic_value_noise(size, 4, 9301) + 0.25 * _periodic_value_noise(size, 7, 9302)
    phase = (2.0 * math.pi * (3.0 * xx + 2.0 * yy) / size) + warp
    mow = np.sin(phase)[..., None]
    col += mow * np.array([3.0, 3.8, 2.6], dtype=np.float32)[None, None, :]

    # Fine turf blade texture: multi-scale periodic speckle (2 px and 4 px clusters) + micro grain.
    blade = (
        0.55 * _periodic_value_noise(size, 128, 9401)
        + 0.45 * _periodic_value_noise(size, 64, 9402)
    )
    blade = blade / (np.std(blade) + 1e-6)
    micro = rng.normal(0.0, 1.0, size=(size, size)).astype(np.float32)
    grain = (2.8 * blade + 2.0 * micro)[..., None]
    col += grain * np.array([0.92, 1.0, 0.85], dtype=np.float32)[None, None, :]

    rgb = np.clip(np.round(col), 0, 255).astype(np.uint8)
    alpha = np.full((size, size, 1), 255, dtype=np.uint8)
    Image.fromarray(np.concatenate([rgb, alpha], axis=-1), "RGBA").save(path, optimize=True)


def _tree_canopy(path: Path, seed: int, palette: dict[str, tuple[int, int, int]]) -> None:
    """160x160 multi-lobed leafy canopy with sunlit SW side and soft NE drop shadow."""
    S = SPRITE_PX
    cx, cy = 80.0, 80.0
    rng = random.Random(seed)

    # Ground drop shadow cast toward NE (screen +x, -y), consistent with azimuth ~215-225 light.
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.ellipse((cx - 52 + 14, cy - 50 - 11, cx + 52 + 14, cy + 50 - 11), fill=(64, 50, 32, 96))
    sd.ellipse((cx - 40 + 12, cy - 38 - 9, cx + 40 + 12, cy + 38 - 9), fill=(58, 45, 28, 78))
    shadow = shadow.filter(ImageFilter.GaussianBlur(10.5))

    crown = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crown)

    # Outer silhouette lobes (ring of irregular foliage masses, max radius <= 55 px).
    blobs: list[tuple[float, float, float, tuple[int, int, int]]] = []
    for i in range(26):
        ang = (2.0 * math.pi * i / 26.0) + rng.uniform(-0.08, 0.08)
        dist = rng.uniform(33.0, 41.0)
        bx = cx + dist * math.cos(ang)
        by = cy + dist * math.sin(ang)
        rad = rng.uniform(14.5, 18.0)
        blobs.append((bx, by, rad, palette["mid"]))
    # Mid and inner lobes
    for i in range(18):
        ang = rng.uniform(0, 2.0 * math.pi)
        dist = rng.uniform(8.0, 27.0)
        bx = cx + dist * math.cos(ang)
        by = cy + dist * math.sin(ang)
        rad = rng.uniform(13.0, 19.0)
        # Light from SW (left-down in screen coords): x<0, y>0 is sunlit.
        lit = max(0.0, min(1.0, ((cx - bx) * 0.78 + (by - cy) * 0.62) / 34.0 + 0.25))
        col = _mix(palette["mid"], palette["sun"], lit * 0.85) if lit > 0.45 else _mix(palette["deep"], palette["mid"], lit / 0.45)
        blobs.append((bx, by, rad, col))

    # Draw outer-to-inner: sort by distance descending so outer frame sits behind inner clusters.
    blobs.sort(key=lambda b: (b[0] - cx) ** 2 + (b[1] - cy) ** 2, reverse=True)
    for bx, by, rad, col in blobs:
        pts = []
        for k in range(14):
            a = 2.0 * math.pi * k / 14.0
            rr = rad * rng.uniform(0.84, 1.1)
            pts.append((bx + rr * math.cos(a), by + rr * math.sin(a)))
        cd.polygon(pts, fill=(*col, 255))

    # Leaf highlight flecks on sunlit SW sector and mid crown, dark crevices on NE side.
    for _ in range(210):
        a = rng.uniform(0, 2.0 * math.pi)
        r = math.sqrt(rng.uniform(0.0, 1.0)) * 49.0
        fx, fy = cx + r * math.cos(a), cy + r * math.sin(a)
        sun_score = ((cx - fx) * 0.78 + (fy - cy) * 0.62) / 50.0
        if sun_score + rng.uniform(-0.25, 0.35) > 0.12:
            col = _mix(palette["sun"], palette["spark"], rng.uniform(0.0, 0.7))
            rad = rng.uniform(1.5, 3.1)
        elif sun_score < -0.18:
            col = _mix(palette["deep"], palette["mid"], rng.uniform(0.0, 0.4))
            rad = rng.uniform(1.8, 3.4)
        else:
            col = palette["mid"]
            rad = rng.uniform(1.4, 2.6)
        cd.ellipse((fx - rad, fy - rad * 0.8, fx + rad, fy + rad * 0.8), fill=(*col, 255))

    # Ensure canopy pixels never exceed radius 57 px from sprite center.
    arr = np.array(crown, dtype=np.uint8)
    yy, xx = np.mgrid[0:S, 0:S]
    rr = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    arr[rr > 57.0, 3] = 0
    crown = Image.fromarray(arr, "RGBA")

    merged = Image.alpha_composite(shadow, crown)
    m = np.array(merged, dtype=np.uint8)
    # Eliminar cola gaussiana ínfima (alpha < 10) y forzar margen exterior de 6 px en alpha=0:
    # así nunca hay halo cuadrado ni sprite recortado en el borde de la imagen.
    m[m[:, :, 3] < 10, 3] = 0
    m[:6, :, 3] = 0
    m[-6:, :, 3] = 0
    m[:, :6, 3] = 0
    m[:, -6:, 3] = 0
    # Color-bleed into fully transparent pixels so premultiplied sampling never creates dark halos.
    solid = m[:, :, 3] > 40
    bleed_rgb = m[:, :, :3].astype(np.float32)
    for _ in range(12):
        cnt = solid.astype(np.float32)
        acc = bleed_rgb * solid[:, :, None].astype(np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
            s_shift = np.roll(solid, (dy, dx), (0, 1))
            c_shift = np.roll(bleed_rgb, (dy, dx), (0, 1))
            acc += c_shift * s_shift[:, :, None].astype(np.float32)
            cnt += s_shift.astype(np.float32)
        fill = ~solid & (cnt > 0)
        avg = acc / np.maximum(cnt[:, :, None], 1.0)
        bleed_rgb[fill] = avg[fill]
        solid[fill] = True
    m[:, :, :3] = np.clip(bleed_rgb, 0, 255).astype(np.uint8)
    Image.fromarray(m, "RGBA").save(path, optimize=True)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


TREE_PALETTES = [
    {"deep": (52, 78, 44), "mid": (86, 117, 64), "sun": (128, 152, 84), "spark": (164, 178, 108)},   # olive laurel
    {"deep": (40, 68, 50), "mid": (64, 102, 72), "sun": (102, 136, 92), "spark": (140, 164, 114)},   # deep jade evergreen
    {"deep": (62, 82, 40), "mid": (102, 124, 58), "sun": (146, 160, 86), "spark": (182, 186, 112)},  # warm sunlit sage
    {"deep": (46, 72, 60), "mid": (74, 108, 88), "sun": (116, 144, 110), "spark": (152, 172, 136)},  # blue-green cypress
]


def _seamless_cantera_verde(path: Path) -> None:
    """256x256 seamless losa de cantera verde clara para el andador, ~#9aa596.

    En el visor debe leerse gris verdosa clara (media ~#9aa596), con juntas
    visibles; losa rectangular 64x32 texeles a soga, sin costuras.
    """
    _seamless_slab_paving(
        path,
        base_rgb=(161.0, 172.0, 157.0),
        seed=20261227,
        slab_w=64,
        slab_h=32,
        joint_px=3,
        joint_scale=0.74,
        rim_scale=0.92,
        tone_amp=0.020,
        mottle_amp=0.008,
        grain_amp=0.005,
    )


def build_textures(out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = ["cantera_pavers.png", "cantera_verde.png", "grass.png"]
    _seamless_cantera(out_dir / names[0])
    _seamless_cantera_verde(out_dir / names[1])
    _seamless_grass(out_dir / names[2])
    for i, pal in enumerate(TREE_PALETTES):
        name = f"tree_canopy_{i}.png"
        _tree_canopy(out_dir / name, 8800 + i * 131, pal)
        names.append(name)
    return names




def _fetch_overpass(out_path: Path) -> None:
    for attempt in range(len(OVERPASS_URLS) * 2):
        url = OVERPASS_URLS[attempt % len(OVERPASS_URLS)]
        cmd = [
            "curl", "-sS", "-f", "-G", "-A", CURL_UA, "--max-time", "50",
            "--data-urlencode", f"data={OVERPASS_QUERY}", url, "-o", str(out_path),
        ]
        ok = subprocess.run(cmd, check=False).returncode == 0
        if ok:
            return
        time.sleep(min(30, 3 * (attempt + 1) ** 2))
    raise RuntimeError("Overpass no respondió tras varios intentos")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=Path("/tmp/overpass_plaza_raw.json"))
    ap.add_argument("--fetch", action="store_true", help="Run the permitted curl -G Overpass GET first")
    ap.add_argument("--streets-cache", type=Path, default=Path("/tmp/osm_highways.json"))
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "public" / "data" / "plaza.geojson")
    ap.add_argument("--textures-dir", type=Path, default=PROJECT_ROOT / "pipeline" / "textures")
    ap.add_argument("--atrio-input", type=Path, default=None, help="JSON Overpass del atrio (o WORKDIR/osm_atrio_sd.json)")
    args = ap.parse_args()

    atrio_path = args.atrio_input
    if atrio_path is None and os.environ.get("WORKDIR"):
        atrio_path = Path(os.environ["WORKDIR"]) / "osm_atrio_sd.json"
    if atrio_path is None or not atrio_path.exists():
        raise ValueError("Falta --atrio-input (o WORKDIR/osm_atrio_sd.json) para el atrio de Santo Domingo")

    if args.fetch or not args.input.exists():
        _fetch_overpass(args.input)

    overpass = json.loads(args.input.read_text(encoding="utf-8"))
    atrio_overpass = json.loads(atrio_path.read_text(encoding="utf-8"))
    fc = build_geojson(overpass, args.streets_cache, atrio_overpass=atrio_overpass)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tex = build_textures(args.textures_dir)
    # Copias publicadas en WebP de las dos texturas de piso de plaza.
    webp_dir = PROJECT_ROOT / "public" / "textures"
    webp_dir.mkdir(parents=True, exist_ok=True)
    for name in ("cantera_pavers", "cantera_verde"):
        Image.open(args.textures_dir / f"{name}.png").convert("RGB").save(
            webp_dir / f"{name}.webp", format="WEBP", quality=90, method=6
        )
    print(json.dumps({
        "geojson": str(args.out),
        "features": len(fc["features"]),
        "counts": fc["metadata"]["counts"],
        "andador": fc["metadata"]["andador"],
        "textures": tex,
        "attribution": fc["attribution"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
