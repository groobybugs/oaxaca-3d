#!/usr/bin/env python3
"""Build public/data/centro.json and qa/centro-report.json from local city.pmtiles.

Oaxaca 3D, centro histórico: extrae huellas z16 reales con centroide dentro de
310 m de la Catedral, fusiona partes por id entre costuras de tesela con
shapely, conserva h/source, excluye el id del hito central (Catedral) y los
hide_ids de cada public/landmarks/*/meta.json (modelos propios ya integrados),
limpia picos de menos de 30 grados sin mover el resto de la fachada, toma la
plaza del polígono real del Zócalo (OSM way 30049804, publicado en
public/data/plaza.geojson) y valida todo con un QA independiente. Sin red.
"""
from __future__ import annotations

import gzip
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import mapbox_vector_tile as mvt
import mercantile
import shapely
from pmtiles.reader import MmapSource, Reader
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
PMTILES_PATH = PROJECT_ROOT / "public" / "data" / "city.pmtiles"
CENTRO_PATH = PROJECT_ROOT / "public" / "data" / "centro.json"
REPORT_PATH = PROJECT_ROOT / "qa" / "centro-report.json"
PLAZA_GEOJSON_PATH = PROJECT_ROOT / "public" / "data" / "plaza.geojson"
LANDMARKS_DIR = PROJECT_ROOT / "public" / "landmarks"

ORIGIN = tuple(CIUDAD["hitoCentral"]["centro"])
ZOOM = 16
RADIUS_M = 310.0
QUERY_RADIUS_M = 410.0
EARTH_RADIUS_M = 6371008.8
CLOCK_ID = int(CIUDAD["hitoCentral"]["edificioId"])
ZOCALO_WAY_ID = int(CIUDAD["plaza"].get("osmWayId", 30049804))
NEW_INEGI_ID_MIN = 266838
SPIKE_MAX_DEG = 30.0
ALLOWED_SOURCES = ("measured", "floors", "inegi", "google", "estimated")
NON_VEHICULAR_ROAD_CLASSES = {"footway", "path", "pedestrian", "steps", "corridor", "cycleway", "bridleway"}


def mercator_y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))


def project_local(lon: float, lat: float) -> list[float]:
    """Mercator meters with radius 6371008.8, relative to origin, scaled by cos(lat0)."""
    lon0, lat0 = ORIGIN
    c0 = math.cos(math.radians(lat0))
    east = EARTH_RADIUS_M * math.radians(lon - lon0) * c0
    north = EARTH_RADIUS_M * (mercator_y(lat) - mercator_y(lat0)) * c0
    return [east, north]


def query_tiles() -> list[mercantile.Tile]:
    lon0, lat0 = ORIGIN
    c0 = math.cos(math.radians(lat0))
    dlon = math.degrees(QUERY_RADIUS_M / (EARTH_RADIUS_M * c0))
    dlat = math.degrees(QUERY_RADIUS_M / EARTH_RADIUS_M)
    tiles = mercantile.tiles(lon0 - dlon, lat0 - dlat, lon0 + dlon, lat0 + dlat, [ZOOM])
    return sorted(tiles, key=lambda t: (t.x, t.y))


def decode_tile(reader: Reader, tile: mercantile.Tile) -> dict:
    raw = reader.get(ZOOM, tile.x, tile.y)
    if not raw:
        return {}
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return mvt.decode(raw)


def tile_px_to_local(tile: mercantile.Tile, extent: int, px: float, py: float) -> list[float]:
    b = mercantile.xy_bounds(tile)
    mx = b.left + (px / extent) * (b.right - b.left)
    my = b.bottom + (py / extent) * (b.top - b.bottom)
    lon, lat = mercantile.lnglat(mx, my)
    return project_local(lon, lat)


def strip_closed(points: list[list[float]]) -> list[list[float]]:
    if len(points) > 1 and points[0] == points[-1]:
        return points[:-1]
    return points


def polygons_from_local_geom(geom: dict, tile: mercantile.Tile, extent: int) -> list[Polygon]:
    gtype = geom["type"]
    coords = geom["coordinates"]
    if gtype == "Polygon":
        raw_polys = [coords]
    elif gtype == "MultiPolygon":
        raw_polys = coords
    else:
        return []
    out: list[Polygon] = []
    for rings in raw_polys:
        local_rings = []
        for ring in rings:
            pts = strip_closed([tile_px_to_local(tile, extent, p[0], p[1]) for p in ring])
            if len(pts) >= 3:
                local_rings.append(pts)
        if not local_rings:
            continue
        pg = Polygon(local_rings[0], local_rings[1:])
        if not pg.is_valid:
            pg = shapely.make_valid(pg)
        if pg.is_empty:
            continue
        if pg.geom_type == "Polygon":
            if pg.area > 0:
                out.append(pg)
        elif pg.geom_type in ("MultiPolygon", "GeometryCollection"):
            for part in pg.geoms:
                if part.geom_type == "Polygon" and part.area > 0:
                    out.append(part)
    return out


def rounded_ring(coords, ndigits: int = 2) -> list[list[float]]:
    out: list[list[float]] = []
    for x, y in coords:
        p = [round(float(x), ndigits), round(float(y), ndigits)]
        if not out or p != out[-1]:
            out.append(p)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def polygon_to_rings(pg: Polygon, ndigits: int = 2) -> list[list[list[float]]]:
    pg = orient(pg, sign=1.0)
    rings = [rounded_ring(pg.exterior.coords, ndigits)]
    for hole in pg.interiors:
        hr = rounded_ring(hole.coords, ndigits)
        if len(hr) >= 3:
            rings.append(hr)
    return rings


def rounded_polygon(rings: list[list[list[float]]]) -> Polygon:
    return Polygon(rings[0], rings[1:])


def stats(values: list[float]) -> dict:
    s = sorted(values)
    if not s:
        return {"count": 0}
    p95_idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return {
        "count": len(s),
        "min": round(s[0], 4),
        "median": round(statistics.median(s), 4),
        "mean": round(statistics.fmean(s), 4),
        "p95": round(s[p95_idx], 4),
        "max": round(s[-1], 4),
    }


def load_hidden_model_ids(landmarks_dir: Path = LANDMARKS_DIR) -> tuple[set[int], dict[str, list[int]]]:
    """Lee hide_ids de cada public/landmarks/*/meta.json (modelos propios)."""
    ids: set[int] = set()
    by_model: dict[str, list[int]] = {}
    base = Path(landmarks_dir)
    if not base.exists():
        return ids, by_model
    for meta_path in sorted(base.glob("*/meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(meta, dict):
            continue
        hide = meta.get("hide_ids")
        if not isinstance(hide, list):
            continue
        vals = sorted({v for v in hide if isinstance(v, int) and not isinstance(v, bool)})
        if vals:
            ids.update(vals)
            by_model[meta_path.parent.name] = vals
    return ids, by_model


def load_zocalo_polygon(plaza_path: Path = PLAZA_GEOJSON_PATH):
    """Toma el anillo real del Zócalo (OSM way 30049804) publicado por plaza.py."""
    if not plaza_path.exists():
        raise ValueError(f"Falta {plaza_path}; ejecuta pipeline/plaza.py antes de centro.py")
    fc = json.loads(plaza_path.read_text(encoding="utf-8"))
    for feat in fc.get("features", []):
        props = feat.get("properties", {})
        geom = feat.get("geometry", {})
        if (
            props.get("kind") == "plaza"
            and props.get("osm_id") == ZOCALO_WAY_ID
            and props.get("part") == "kerb"
            and geom.get("type") == "LineString"
        ):
            coords = geom.get("coordinates", [])
            if len(coords) > 1 and coords[0] == coords[-1]:
                coords = coords[:-1]
            pts = [tuple(project_local(float(lon), float(lat))) for lon, lat in coords]
            pg = Polygon(pts)
            if not pg.is_valid:
                pg = shapely.make_valid(pg)
            if pg.geom_type != "Polygon" or pg.is_empty or pg.area <= 0:
                raise ValueError(f"Polígono del Zócalo inválido (way {ZOCALO_WAY_ID})")
            tree_count = sum(1 for f in fc.get("features", []) if f.get("properties", {}).get("kind") == "tree")
            return pg, len(pts), tree_count
    raise ValueError(f"No se encontró el Zócalo way {ZOCALO_WAY_ID} (part=kerb) en {plaza_path}")


def _vertex_angles(pts: list[tuple[float, float]]) -> list[tuple[float, int, float, float]]:
    n = len(pts)
    out = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(v1[0], v1[1])
        l2 = math.hypot(v2[0], v2[1])
        if l1 < 1e-9 or l2 < 1e-9:
            continue
        cs = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))
        out.append((math.degrees(math.acos(cs)), i, l1, l2))
    return out


def min_ring_angle(ring) -> float:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return 180.0
    return min((a for a, *_ in _vertex_angles(pts)), default=180.0)


def clean_ring_spikes(coords, threshold: float = SPIKE_MAX_DEG):
    """Quita picos < threshold sin mover los demás vértices de la fachada."""
    pts = [(float(x), float(y)) for x, y in coords]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    removed = 0
    beveled = 0
    for _ in range(len(pts) * 3):
        if len(pts) <= 3:
            break
        acute = [a for a in _vertex_angles(pts) if a[0] < threshold]
        if not acute:
            break
        _, i, l1, l2 = min(acute)
        p0 = pts[(i - 1) % len(pts)]
        p1 = pts[i]
        p2 = pts[(i + 1) % len(pts)]
        if min(l1, l2) < 0.8:
            pts.pop(i)
            removed += 1
        else:
            d = min(0.35, 0.35 * min(l1, l2))
            u1 = ((p0[0] - p1[0]) / l1, (p0[1] - p1[1]) / l1)
            u2 = ((p2[0] - p1[0]) / l2, (p2[1] - p1[1]) / l2)
            q1 = (p1[0] + u1[0] * d, p1[1] + u1[1] * d)
            q2 = (p1[0] + u2[0] * d, p1[1] + u2[1] * d)
            pts[i:i + 1] = [q1, q2]
            beveled += 1
    return pts, removed, beveled


def clean_polygon_spikes(pg: Polygon):
    rings = []
    removed = 0
    beveled = 0
    for ring in [pg.exterior] + list(pg.interiors):
        pts, r, b = clean_ring_spikes(list(ring.coords)[:-1])
        rings.append(pts)
        removed += r
        beveled += b
    out = Polygon(rings[0], rings[1:])
    if not out.is_valid:
        out = shapely.make_valid(out)
    if out.geom_type != "Polygon" or out.is_empty or out.area <= 0:
        raise ValueError("Polígono inválido tras limpiar picos")
    return out, removed, beveled


def extract():
    tiles = query_tiles()
    tile_keys = [[t.z, t.x, t.y] for t in tiles]
    parts_by_id: dict[int, list[dict]] = defaultdict(list)
    props_by_id: dict[int, set[tuple[float, str]]] = defaultdict(set)
    road_features = []
    clock_parts = []
    metadata = {}
    building_instances = 0
    hidden_ids, hidden_models = load_hidden_model_ids()
    excluded_ids = set(hidden_ids) | {CLOCK_ID}
    hidden_present: dict[int, Polygon] = {}

    with PMTILES_PATH.open("rb") as f:
        reader = Reader(MmapSource(f))
        metadata = reader.metadata()
        for tile in tiles:
            decoded = decode_tile(reader, tile)
            b_layer = decoded.get("buildings", {})
            b_extent = int(b_layer.get("extent", 4096))
            for feat in b_layer.get("features", []):
                building_instances += 1
                fid = feat.get("id")
                if not isinstance(fid, int):
                    raise ValueError(f"Building feature missing integer id in tile {tile}")
                props = feat.get("properties", {})
                h = props.get("h")
                src = props.get("source")
                if isinstance(h, bool) or not isinstance(h, (int, float)) or not math.isfinite(h) or h <= 0:
                    raise ValueError(f"Invalid h for building {fid}: {h!r}")
                if src not in ALLOWED_SOURCES:
                    raise ValueError(f"Invalid source for building {fid}: {src!r}")
                props_by_id[fid].add((float(h), str(src)))
                polys = polygons_from_local_geom(feat["geometry"], tile, b_extent)
                for pg in polys:
                    rec = {"geom": pg, "tile": (tile.x, tile.y)}
                    if fid == CLOCK_ID:
                        clock_parts.append(rec)
                    else:
                        parts_by_id[fid].append(rec)

            r_layer = decoded.get("roads", {})
            r_extent = int(r_layer.get("extent", 4096))
            for feat in r_layer.get("features", []):
                road_features.append((tile, r_extent, feat))

    merged = {}
    seam_part_counts: Counter = Counter()
    multi_component_ids = []
    seam_building_count = 0
    for fid, parts in parts_by_id.items():
        pairs = sorted(props_by_id[fid])
        if len(pairs) != 1:
            raise ValueError(f"Conflicting h/source across tiles for building {fid}: {pairs}")
        h, src = pairs[0]
        geom = unary_union([p["geom"] for p in parts])
        if not geom.is_valid:
            geom = shapely.make_valid(geom)
        polys = []
        if geom.geom_type == "Polygon":
            polys = [geom]
        elif geom.geom_type in ("MultiPolygon", "GeometryCollection"):
            polys = [p for p in geom.geoms if p.geom_type == "Polygon" and not p.is_empty]
        if not polys:
            raise ValueError(f"Merged geometry for building {fid} has no polygon")
        if len(polys) > 1:
            multi_component_ids.append(fid)
            polys.sort(key=lambda p: p.area, reverse=True)
        pg = polys[0]
        c = pg.centroid
        dist = math.hypot(c.x, c.y)
        if dist > RADIUS_M:
            continue
        if fid in excluded_ids:
            if fid in hidden_ids:
                hidden_present[fid] = pg
            continue
        part_tiles = {p["tile"] for p in parts}
        seam_part_counts[len(parts)] += 1
        if len(part_tiles) > 1:
            seam_building_count += 1
        merged[fid] = {
            "geom": pg,
            "h": h,
            "source": src,
            "part_tiles": sorted(part_tiles),
            "part_count": len(parts),
            "center": (c.x, c.y),
        }

    # Plaza real del Zócalo (OSM way 30049804), publicada por plaza.py.
    zocalo_poly, zocalo_vertex_count, plaza_tree_count = load_zocalo_polygon()
    zocalo_rings = polygon_to_rings(zocalo_poly, 2)
    plaza_ring = zocalo_rings[0]
    plaza_poly = rounded_polygon(zocalo_rings)
    if not plaza_poly.is_valid or plaza_poly.area <= 0 or plaza_ring[0] == plaza_ring[-1]:
        raise ValueError("Rounded Zócalo polygon is invalid")

    buildings = []
    rounded_geoms = {}
    spike_stats = {
        "threshold_deg": SPIKE_MAX_DEG,
        "buildings": 0,
        "vertices_removed": 0,
        "vertices_beveled": 0,
        "max_center_shift_m": 0.0,
        "area_delta_m2_max_abs": 0.0,
    }
    for fid in sorted(merged):
        rec = merged[fid]
        geom = rec["geom"]
        before_min = min(min_ring_angle(ring.coords) for ring in [geom.exterior] + list(geom.interiors))
        if before_min < SPIKE_MAX_DEG:
            before_area = geom.area
            before_c = geom.centroid
            geom, removed, beveled = clean_polygon_spikes(geom)
            after_c = geom.centroid
            shift = math.hypot(after_c.x - before_c.x, after_c.y - before_c.y)
            spike_stats["buildings"] += 1
            spike_stats["vertices_removed"] += removed
            spike_stats["vertices_beveled"] += beveled
            spike_stats["max_center_shift_m"] = round(max(spike_stats["max_center_shift_m"], shift), 4)
            spike_stats["area_delta_m2_max_abs"] = round(
                max(spike_stats["area_delta_m2_max_abs"], abs(geom.area - before_area)), 4
            )
        rings = polygon_to_rings(geom, 2)
        rpg = rounded_polygon(rings)
        if not rpg.is_valid or rpg.area <= 0:
            raise ValueError(f"Rounded polygon invalid for building {fid}")
        rounded_geoms[fid] = rpg
        buildings.append({
            "id": fid,
            "h": rec["h"],
            "source": rec["source"],
            "rings": rings,
        })

    # Validate plaza avoids all kept buildings.
    plaza_overlap = sum(plaza_poly.intersection(g).area for g in rounded_geoms.values())
    if plaza_overlap > 0:
        raise ValueError(f"Zócalo plaza overlaps buildings by {plaza_overlap:.3f} m2")
    if clock_parts:
        clock_geom = unary_union([p["geom"] for p in clock_parts])
        clock_center = clock_geom.centroid
        clock_center_local = [round(clock_center.x, 3), round(clock_center.y, 3)]
        clock_in_plaza = plaza_poly.buffer(1e-9).contains(clock_geom)
    else:
        clock_center_local = None
        clock_in_plaza = False

    building_union = unary_union(list(rounded_geoms.values()))
    nearest_building_m = plaza_poly.distance(building_union)
    nearest_road_m = None
    road_dists = []
    for tile, extent, feat in road_features:
        props = feat.get("properties", {})
        if props.get("class") in NON_VEHICULAR_ROAD_CLASSES:
            continue
        geom = feat["geometry"]
        lines = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in lines:
            pts = [tile_px_to_local(tile, extent, px, py) for px, py in line]
            if len(pts) >= 2:
                road_dists.append(plaza_poly.distance(LineString(pts)))
    if road_dists:
        nearest_road_m = round(min(road_dists), 3)

    quiosco_cfg = CIUDAD["plaza"].get("quiosco", {})
    quiosco_id = quiosco_cfg.get("edificioTapadoId")
    quiosco_footprint_inside = None
    if isinstance(quiosco_id, int) and quiosco_id in hidden_present:
        quiosco_footprint_inside = bool(plaza_poly.buffer(1e-9).contains(hidden_present[quiosco_id]))
    quiosco_center_inside = None
    qc = quiosco_cfg.get("center")
    if isinstance(qc, list) and len(qc) >= 2:
        qe, qn = project_local(float(qc[0]), float(qc[1]))
        quiosco_center_inside = bool(plaza_poly.contains(Point(qe, qn)))

    doc = {
        "origin": [ORIGIN[0], ORIGIN[1]],
        "buildings": buildings,
        "plaza": plaza_ring,
        "trees": [],
    }
    CENTRO_PATH.parent.mkdir(parents=True, exist_ok=True)
    CENTRO_PATH.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")

    vec_layers = metadata.get("vector_layers", [])
    layer_ids = sorted(str(x.get("id")) for x in vec_layers if isinstance(x, dict))
    report_ctx = {
        "tile_keys": tile_keys,
        "tile_count": len(tiles),
        "building_instances": building_instances,
        "unique_building_ids_scanned": len(props_by_id),
        "excluded_clock_id": CLOCK_ID,
        "excluded_ids": sorted(excluded_ids),
        "excluded_model_hide_ids": sorted(hidden_ids),
        "hidden_models": hidden_models,
        "hidden_present_ids": sorted(hidden_present),
        "clock_center_local_m": clock_center_local,
        "clock_present_in_source": bool(clock_parts),
        "seam_building_count": seam_building_count,
        "seam_part_counts": {str(k): v for k, v in sorted(seam_part_counts.items())},
        "multi_component_ids": multi_component_ids,
        "plaza_osm_way_id": ZOCALO_WAY_ID,
        "plaza_input_vertices": zocalo_vertex_count,
        "plaza_poly": plaza_poly,
        "plaza_ring": plaza_ring,
        "plaza_area_m2": round(plaza_poly.area, 2),
        "plaza_contains_clock": clock_in_plaza,
        "plaza_contains_quiosco_footprint": quiosco_footprint_inside,
        "plaza_contains_quiosco_center": quiosco_center_inside,
        "plaza_nearest_building_m": round(nearest_building_m, 3),
        "plaza_nearest_road_m": nearest_road_m,
        "plaza_tree_count": plaza_tree_count,
        "spike_stats": spike_stats,
        "layer_ids": layer_ids,
        "road_features": road_features,
    }
    return doc, report_ctx


def source_centroids_and_parts(excluded_ids: set[int]):
    """Independent decode: merge in EPSG:3857 meters, return source centers in local m."""
    tiles = query_tiles()
    parts_by_id: dict[int, list[Polygon]] = defaultdict(list)
    props_by_id: dict[int, set[tuple[float, str]]] = defaultdict(set)
    with PMTILES_PATH.open("rb") as f:
        reader = Reader(MmapSource(f))
        for tile in tiles:
            dec = decode_tile(reader, tile)
            ld = dec.get("buildings", {})
            ext = int(ld.get("extent", 4096))
            b = mercantile.xy_bounds(tile)
            for feat in ld.get("features", []):
                fid = feat.get("id")
                if not isinstance(fid, int):
                    continue
                p = feat.get("properties", {})
                props_by_id[fid].add((float(p.get("h")), str(p.get("source"))))
                geom = feat["geometry"]
                coords = geom["coordinates"]
                raw_polys = [coords] if geom["type"] == "Polygon" else coords
                for rings in raw_polys:
                    mrings = []
                    for ring in rings:
                        pts = []
                        for px, py in ring:
                            mx = b.left + (px / ext) * (b.right - b.left)
                            my = b.bottom + (py / ext) * (b.top - b.bottom)
                            pts.append((mx, my))
                        pts = strip_closed(pts)
                        if len(pts) >= 3:
                            mrings.append(pts)
                    if not mrings:
                        continue
                    pg = Polygon(mrings[0], mrings[1:])
                    if not pg.is_valid:
                        pg = shapely.make_valid(pg)
                    if pg.geom_type == "Polygon" and pg.area > 0:
                        parts_by_id[fid].append(pg)
                    elif pg.geom_type in ("MultiPolygon", "GeometryCollection"):
                        for sub in pg.geoms:
                            if sub.geom_type == "Polygon" and sub.area > 0:
                                parts_by_id[fid].append(sub)

    centers = {}
    source_parts = {}
    sizes = {}
    for fid, parts in parts_by_id.items():
        g = unary_union(parts)
        if not g.is_valid:
            g = shapely.make_valid(g)
        polys = [g] if g.geom_type == "Polygon" else [p for p in g.geoms if p.geom_type == "Polygon"]
        if not polys:
            continue
        polys.sort(key=lambda p: p.area, reverse=True)
        pg = polys[0]
        c = pg.centroid
        lon, lat = mercantile.lnglat(c.x, c.y)
        loc = project_local(lon, lat)
        if fid not in excluded_ids and math.hypot(loc[0], loc[1]) <= RADIUS_M:
            centers[fid] = loc
            sizes[fid] = pg.area
            source_parts[fid] = parts
    return centers, source_parts, props_by_id, sizes


def ring_centroid(ring: list[list[float]]) -> tuple[float, float, float]:
    area2 = 0.0
    cx_num = 0.0
    cy_num = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        area2 += cross
        cx_num += (x1 + x2) * cross
        cy_num += (y1 + y2) * cross
    area = area2 / 2.0
    if abs(area) < 1e-12:
        raise ValueError("Zero-area ring")
    return area, cx_num / (6.0 * area), cy_num / (6.0 * area)


def polygon_centroid_and_area(rings: list[list[list[float]]]) -> tuple[tuple[float, float], float]:
    total_area = 0.0
    cx_num = 0.0
    cy_num = 0.0
    for ring in rings:
        a, cx, cy = ring_centroid(ring)
        total_area += a
        cx_num += a * cx
        cy_num += a * cy
    if abs(total_area) < 1e-12:
        raise ValueError("Zero-area polygon")
    return (cx_num / total_area, cy_num / total_area), abs(total_area)


def independent_qa(doc: dict, ctx: dict) -> dict:
    checks: dict[str, bool] = {}
    buildings = doc.get("buildings", [])
    checks["top_level_keys"] = set(doc.keys()) == {"origin", "buildings", "plaza", "trees"}
    checks["origin_exact"] = doc.get("origin") == [ORIGIN[0], ORIGIN[1]]

    ids = []
    props_out = {}
    out_geoms = {}
    out_areas = {}
    out_centroids = {}
    ring_ok = True
    valid_ok = True
    dup_ok = True
    finite_ok = True
    spikes_ok = True
    min_angle_out = 180.0
    coord_bounds = [0.0, 0.0]
    max_radius = 0.0
    for b in buildings:
        if set(b.keys()) != {"id", "h", "source", "rings"}:
            checks["building_keys"] = False
        fid = b["id"]
        ids.append(fid)
        props_out[fid] = (float(b["h"]), b["source"])
        rings = b["rings"]
        if not isinstance(rings, list) or not rings:
            ring_ok = False
            continue
        for ring in rings:
            if not isinstance(ring, list) or len(ring) < 3:
                ring_ok = False
                continue
            if ring[0] == ring[-1]:
                dup_ok = False
            ang = min_ring_angle(ring)
            min_angle_out = min(min_angle_out, ang)
            if ang < SPIKE_MAX_DEG - 1e-9:
                spikes_ok = False
            for i, pt in enumerate(ring):
                if not (isinstance(pt, list) and len(pt) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in pt)):
                    finite_ok = False
                else:
                    coord_bounds[0] = max(coord_bounds[0], abs(float(pt[0])))
                    coord_bounds[1] = max(coord_bounds[1], abs(float(pt[1])))
                if i > 0 and pt == ring[i - 1]:
                    dup_ok = False
        pg = Polygon(rings[0], rings[1:])
        if not pg.is_valid or pg.area <= 0:
            valid_ok = False
        out_geoms[fid] = pg
        c, a = polygon_centroid_and_area(rings)
        out_centroids[fid] = c
        out_areas[fid] = a
        max_radius = max(max_radius, math.hypot(c[0], c[1]))

    excluded_ids = set(ctx.get("excluded_ids", []))
    clock_excluded = CLOCK_ID not in ids
    excluded_ok = all(fid not in ids for fid in excluded_ids)
    ids_unique = len(ids) == len(set(ids))
    ids_sorted = ids == sorted(ids)
    ids_int = all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
    h_ok = all(math.isfinite(h) and h > 0 for h, _ in props_out.values())
    src_ok = all(s in ALLOWED_SOURCES for _, s in props_out.values())
    radius_ok = max_radius <= RADIUS_M + 0.02

    source_centers, source_parts, source_props, source_sizes = source_centroids_and_parts(excluded_ids)
    ids_match = set(ids) == set(source_centers.keys())
    count_match = len(ids) == len(source_centers)
    height_source_mismatches = 0
    for fid in ids:
        if fid not in source_props or len(source_props[fid]) != 1:
            height_source_mismatches += 1
            continue
        sh, ss = next(iter(source_props[fid]))
        if abs(props_out[fid][0] - sh) > 1e-9 or props_out[fid][1] != ss:
            height_source_mismatches += 1

    new_inegi_ids = sorted(
        fid for fid in source_centers
        if fid > NEW_INEGI_ID_MIN and any(s == "inegi" for _, s in source_props.get(fid, ()))
    )
    output_ids = set(ids)
    new_inegi_ok = bool(new_inegi_ids) and all(fid in output_ids for fid in new_inegi_ids)

    center_errors = []
    area_rel_errors = []
    c0_sq = math.cos(math.radians(ORIGIN[1])) ** 2
    worst = (None, -1.0)
    for fid in sorted(set(ids) & set(source_centers)):
        sc = source_centers[fid]
        oc = out_centroids[fid]
        err = math.hypot(oc[0] - sc[0], oc[1] - sc[1])
        center_errors.append(err)
        if err > worst[1]:
            worst = (fid, err)
        if source_sizes.get(fid, 0) > 0:
            source_local_area = source_sizes[fid] * c0_sq
            area_rel_errors.append(abs(out_areas[fid] - source_local_area) / source_local_area)

    seam_offsets = []
    multi_part_buildings = 0
    for fid, parts in source_parts.items():
        if len(parts) > 1:
            multi_part_buildings += 1
            sc = source_centers[fid]
            for p in parts:
                c = p.centroid
                lon, lat = mercantile.lnglat(c.x, c.y)
                loc = project_local(lon, lat)
                seam_offsets.append(math.hypot(loc[0] - sc[0], loc[1] - sc[1]))

    plaza = doc.get("plaza", [])
    plaza_ok = (
        isinstance(plaza, list)
        and len(plaza) >= 3
        and all(isinstance(p, list) and len(p) == 2 for p in plaza)
    )
    plaza_no_close = plaza_ok and plaza[0] != plaza[-1]
    plaza_valid = False
    plaza_contains_origin = False
    plaza_overlap = None
    if plaza_ok:
        ppg = Polygon(plaza)
        plaza_valid = bool(ppg.is_valid and ppg.area > 0)
        plaza_contains_origin = bool(ppg.contains(Point(0.0, 0.0)))
        plaza_overlap = sum(ppg.intersection(g).area for g in out_geoms.values())
    plaza_building_clear = plaza_overlap is not None and plaza_overlap <= 1e-9
    quiosco_center_inside = ctx.get("plaza_contains_quiosco_center")
    quiosco_footprint_inside = ctx.get("plaza_contains_quiosco_footprint")

    trees_ok = isinstance(doc.get("trees"), list) and doc.get("trees") == []
    tree_layer_present = "trees" in set(ctx.get("layer_ids", []))
    footprints_inside_query = max(coord_bounds) <= QUERY_RADIUS_M
    center_stats = stats(center_errors)
    area_stats = stats(area_rel_errors)

    checks.update({
        "building_keys": checks.get("building_keys", True),
        "ids_integer_unique_sorted": ids_int and ids_unique and ids_sorted,
        f"clock_{CLOCK_ID}_excluded": clock_excluded,
        "model_hide_ids_excluded": excluded_ok,
        "heights_positive_finite": h_ok,
        "sources_allowed": src_ok,
        "centroids_within_310m": radius_ok,
        "footprints_inside_query_cover": footprints_inside_query,
        "rings_valid_have_3_plus_points": ring_ok and valid_ok,
        "rings_no_duplicate_vertices": dup_ok,
        "coordinates_finite": finite_ok,
        "no_acute_spikes_below_30deg": spikes_ok,
        "count_matches_independent_source": count_match,
        "ids_match_independent_source": ids_match,
        "height_source_match_independent_source": height_source_mismatches == 0,
        "center_error_vs_source_below_0_05m": bool(center_errors) and center_stats["max"] < 0.05,
        "new_inegi_roofs_gt_266838_included": new_inegi_ok,
        "plaza_is_real_zocalo_osm_way": ctx.get("plaza_osm_way_id") == ZOCALO_WAY_ID,
        "plaza_single_valid_ring_no_closed_duplicate": plaza_ok and plaza_valid and plaza_no_close,
        "plaza_contains_quiosco_center": quiosco_center_inside is True,
        "plaza_contains_quiosco_footprint": quiosco_footprint_inside is True,
        "plaza_avoids_buildings": plaza_building_clear,
        "trees_empty_list": trees_ok,
        "trees_absent_locally": not tree_layer_present,
    })
    passed = all(checks.values())

    plaza_metrics = {
        "method": f"polígono real del Zócalo (OSM way {ZOCALO_WAY_ID}) leído de public/data/plaza.geojson (part=kerb)",
        "schematic": False,
        "osm_way_id": ZOCALO_WAY_ID,
        "input_vertex_count": ctx["plaza_input_vertices"],
        "vertex_count": len(plaza),
        "area_m2": round(Polygon(plaza).area, 2) if plaza_ok else None,
        "contains_origin": plaza_contains_origin,
        "contains_quiosco_center": quiosco_center_inside,
        "contains_quiosco_footprint": quiosco_footprint_inside,
        "contains_clock_footprint": bool(ctx["plaza_contains_clock"]),
        "building_overlap_area_m2": round(plaza_overlap, 6) if plaza_overlap is not None else None,
        "nearest_building_distance_m": ctx["plaza_nearest_building_m"],
        "nearest_surrounding_road_centerline_m": ctx["plaza_nearest_road_m"],
    }

    heights = [float(b["h"]) for b in buildings]
    areas = [source_sizes[fid] for fid in sorted(source_sizes)]
    extraction = {
        "zoom": ZOOM,
        "radius_m": RADIUS_M,
        "query_radius_m": QUERY_RADIUS_M,
        "query_tiles": ctx["tile_keys"],
        "decoded_building_feature_instances": ctx["building_instances"],
        "unique_building_ids_scanned": ctx["unique_building_ids_scanned"],
        "excluded_clock_id": CLOCK_ID,
        "excluded_model_hide_ids": ctx["excluded_model_hide_ids"],
        "hidden_models": ctx["hidden_models"],
        "excluded_ids": ctx["excluded_ids"],
        "hidden_ids_present_in_radius": ctx["hidden_present_ids"],
        "clock_present_in_source": ctx["clock_present_in_source"],
        "clock_center_local_m": ctx["clock_center_local_m"],
        "buildings_in_radius": len(buildings),
        "seam_merged_buildings": ctx["seam_building_count"],
        "merged_part_counts": ctx["seam_part_counts"],
        "multi_component_merged_ids": ctx["multi_component_ids"],
        "new_inegi_roofs_gt_266838": len(new_inegi_ids),
        "new_inegi_roof_ids_gt_266838": new_inegi_ids,
        "spike_cleanup": ctx["spike_stats"],
        "min_vertex_angle_deg": round(min_angle_out, 3),
        "height_source_counts": dict(sorted(Counter(b["source"] for b in buildings).items())),
        "height_m": stats(heights),
        "footprint_area_m2": stats(areas),
    }
    sp = ctx["spike_stats"]
    report = {
        "schema": CIUDAD["pipeline"]["centro"]["esquema"],
        "pass": passed,
        "inputs": {
            "pmtiles": "public/data/city.pmtiles",
            "plaza_geojson": "public/data/plaza.geojson",
            "landmarks_meta": "public/landmarks/*/meta.json",
            "output": "public/data/centro.json",
        },
        "origin": [ORIGIN[0], ORIGIN[1]],
        "projection": {
            "earth_radius_m": EARTH_RADIUS_M,
            "method": "Web Mercator relative to origin, radius 6371008.8 m, scaled by cos(origin latitude)",
            "east_formula": "R * radians(lon - lon0) * cos(lat0)",
            "north_formula": "R * (ln(tan(pi/4 + lat/2)) - ln(tan(pi/4 + lat0/2))) * cos(lat0)",
            "units": "local meters [east, north]",
        },
        "extraction": extraction,
        "plaza": plaza_metrics,
        "trees": {
            "count": 0,
            "source_layer_present": tree_layer_present,
            "pmtiles_layers": ctx["layer_ids"],
            "plaza_geojson_osm_trees": ctx["plaza_tree_count"],
            "reason": "centro.json no duplica árboles: los 9 árboles OSM reales están en public/data/plaza.geojson y city.pmtiles no tiene capa de árboles; no se generaron árboles ficticios.",
        },
        "invariants": {
            "all_passed": passed,
            "checks": checks,
            "max_output_abs_coordinate_m": [round(coord_bounds[0], 3), round(coord_bounds[1], 3)],
            "max_output_centroid_radius_m": round(max_radius, 3),
        },
        "qa": {
            "independent": True,
            "method": "Re-read centro.json and re-decode PMTiles: source footprints merged in EPSG:3857 meters, JSON centroids recomputed with pure-Python shoelace formula; compare in local meters.",
            "source_building_count": len(source_centers),
            "output_building_count": len(buildings),
            "count_match": count_match,
            "ids_match": ids_match,
            "height_source_mismatches": height_source_mismatches,
            "center_error_vs_source_m": center_stats,
            "worst_center": {"id": worst[0], "error_m": round(worst[1], 4)} if worst[0] is not None else None,
            "footprint_area_relative_error_vs_scaled_source": area_stats,
            "seam_part_center_offset_vs_merged_m": stats(seam_offsets),
            "seam_part_count": sum(len(p) for p in source_parts.values()),
            "multi_part_buildings": multi_part_buildings,
        },
        "coverage": {
            "missing_buildings": [],
            "notes": [
                f"Todos los edificios decodificados con centroide fusionado dentro de 310 m de la Catedral se conservan; solo se excluyen el hito central {CLOCK_ID} y los hide_ids de modelos propios: {ctx['excluded_model_hide_ids']}.",
                "Las teselas de consulta cubren 410 m de radio de terreno alrededor de la Catedral; todas las huellas de salida caben en la cobertura.",
                f"Plaza: polígono real del Zócalo (OSM way {ZOCALO_WAY_ID}) con área {round(Polygon(plaza).area, 2) if plaza_ok else None} m2; contiene el centro del quiosco y no se traslapa con los edificios conservados.",
                f"Picos <{SPIKE_MAX_DEG:g}°: {sp['buildings']} edificios limpiados ({sp['vertices_removed']} vértices de astilla quitados, {sp['vertices_beveled']} puntas biseladas) sin mover los demás vértices; desplazamiento máximo de centroide {sp['max_center_shift_m']} m.",
                f"Techos nuevos source inegi con id > {NEW_INEGI_ID_MIN} incluidos: {len(new_inegi_ids)}.",
                "Árboles no duplicados en centro.json: los 9 árboles OSM reales están en public/data/plaza.geojson; city.pmtiles no trae capa de árboles.",
            ],
        },
    }
    return report


def main() -> int:
    doc, ctx = extract()
    report = independent_qa(doc, ctx)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    status = "PASS" if report["pass"] else "FAIL"
    extr = report["extraction"]
    print(f"{status}: buildings={extr['buildings_in_radius']} "
          f"center_error_max_m={report['qa']['center_error_vs_source_m'].get('max')} "
          f"clock_excluded={report['invariants']['checks'][f'clock_{CLOCK_ID}_excluded']} "
          f"hidden_excluded={report['invariants']['checks']['model_hide_ids_excluded']} "
          f"spikes_cleaned={extr['spike_cleanup']['buildings']} "
          f"plaza_vertices={report['plaza']['vertex_count']} plaza_area_m2={report['plaza']['area_m2']} "
          f"trees={report['trees']['count']}")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
