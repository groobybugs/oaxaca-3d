"""Build public/data/city.pmtiles (vector MVT layers) and info.json relative to project root.

Layers:
  - buildings: numeric `h` (meters) and `source` in {measured, floors, inegi, google, estimated}
    (`measured` = explicit height attribute reported in source data (Overture `height`
    or OSM `height` tag), NOT a guarantee of field surveying)
  - roads: `name` (string), `class` (OSM highway class); at z16 only, `w` (number, metres):
    drawable asphalt width where the measured gap between building walls is narrower than
    the class default. At z16 the OSM axis is also centred between walls (2 m at most) and
    ways are split where the width changes (same feature id).
  - parks: `name` (string)
  - park_labels: `name` (string), same feature `id` as `parks`; one interior point
    (`representative_point`) per named park, only in the tile containing it, z13-z16

Sources (all real open data, no synthetic geometry):
  - Overture Maps `building` footprints (release 2026-12-16.0) via overture_range.py
  - OSM Overpass `highway` ways (roads) and `height`/`building:levels` (height tags)
  - OSM Overpass `leisure=park` ways + Overture `land_use` subtype=park (deduplicated)

Tiles are quantized to extent=4096, zooms z12-z16, gzip-compressed in a PMTiles v3
archive via the pure-Python `pmtiles` and `mapbox-vector-tile` libraries.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import re
from collections import Counter
from pathlib import Path

import mapbox_vector_tile as mvt
from mapbox_vector_tile.encoder import on_invalid_geometry_make_valid
import mercantile
import numpy as np
import shapely
import shapely.ops
from shapely.geometry import LineString, MultiPolygon, Polygon, box, mapping, shape
from shapely.strtree import STRtree
from pmtiles.reader import MemorySource, MmapSource, Reader
from pmtiles.tile import (
    Compression,
    TileType,
    deserialize_header,
    serialize_header,
    zxy_to_tileid,
)
from pmtiles.writer import Writer

NUM_RE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(?:m|mt|mts|meters?)?\s*$", re.I)
DEFAULT_FLOOR_M = 3.0
DEFAULT_FALLBACK_H = 3.0
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
DEFAULT_BBOX = ",".join(f"{v:.3f}" for v in CIUDAD["bbox"])
DEFAULT_WORKDIR = Path(__file__).resolve().parent / ".cache" / "work"
# Low-zoom LOD: only significant footprints above these footprint areas (m2) at z12/z13.
# z14-z16 retain all real building footprints. info.json counts stay unique source features.
BUILDING_MIN_AREA_M2_BY_ZOOM = {12: 600.0, 13: 200.0}
EXTRA_FOOTPRINTS = PROJECT_ROOT / "pipeline" / "source" / "huellas_inegi.json.gz"
FALSE_FOOTPRINTS = PROJECT_ROOT / "pipeline" / "source" / "huellas_falsas.json"
SPIKE_MAX_ANGLE_DEG = 30.0
SPIKE_MAX_AREA_CHANGE = 0.03
ODBL_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
INEGI_TERMS_URL = "https://www.inegi.org.mx/inegi/terminos.html"
COP_DEM_LICENSE_URL = (
    "https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/"
    "copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf"
)
# Licencia COP-DEM GLO-30-F (Licence for the use of the Copernicus WorldDEM-30), Art. 6(b) y 6(c) literales.
COP_DEM_MODIFIED_NOTICE = (
    "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and "
    "© Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the "
    "European Union and ESA; all rights reserved"
)
COP_DEM_LIABILITY_NOTICE = (
    "The organisations in charge of the Copernicus programme by law or by delegation "
    "do not incur any liability for any use of the Copernicus WorldDEM-30"
)
# Verificado en los 16 XML de metadatos de los zip INEGI (date_creation y dateStamp):
# insumos entre 2017-03-01 y 2020-02-17 (E14D47F3: 2018-02-07 y 2019-10-15); metadatos 2019-11-15, 2020-03-23 y 2021-11-25.
INEGI_METADATA_DATES = "2019-11-15, 2020-03-23 y 2021-11-25"
INEGI_INSUMOS_YEARS = "2017-2020"


def pmtiles_attribution() -> str:
    return (
        f"© OpenStreetMap contributors, © Overture Maps Foundation. Bases derivadas bajo ODbL 1.0: {ODBL_URL}. "
        "Buildings: tema Overture Buildings (ODbL 1.0) con subfuentes presentes OpenStreetMap (ODbL 1.0), "
        "Global ML Building Footprints de Microsoft / Microsoft ML Buildings (ODbL 1.0) y Google Open Buildings (CC BY 4.0), "
        "más huellas propias calculadas desde INEGI y Google; alturas desde etiquetas OSM/Overture, "
        f"Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m (metadatos {INEGI_METADATA_DATES}, "
        f"insumos {INEGI_INSUMOS_YEARS}, {INEGI_TERMS_URL}, transformados por este proyecto, sin aval de INEGI) "
        "y Google Open Buildings 2.5D Temporal (CC BY 4.0 u ODbL 1.0). "
        "Roads, parks y park_labels: © OpenStreetMap contributors (ODbL 1.0), vía Overpass API."
    )


def replace_pmtiles_metadata(path: Path, metadata: dict) -> None:
    """Rewrite only header offsets and JSON metadata; root, leaves and tile bytes stay identical."""
    raw = path.read_bytes()
    hdr = deserialize_header(raw[:127])
    compressed_meta = gzip.compress(json.dumps(metadata).encode(), mtime=0)
    root = raw[hdr["root_offset"] : hdr["root_offset"] + hdr["root_length"]]
    leaves = raw[
        hdr["leaf_directory_offset"] :
        hdr["leaf_directory_offset"] + hdr["leaf_directory_length"]
    ]
    tiles = raw[hdr["tile_data_offset"] : hdr["tile_data_offset"] + hdr["tile_data_length"]]
    hdr["metadata_offset"] = hdr["root_offset"] + hdr["root_length"]
    hdr["metadata_length"] = len(compressed_meta)
    hdr["leaf_directory_offset"] = hdr["metadata_offset"] + hdr["metadata_length"]
    hdr["tile_data_offset"] = hdr["leaf_directory_offset"] + hdr["leaf_directory_length"]
    header_bytes = serialize_header(hdr)
    assert len(header_bytes) == 127
    path.write_bytes(header_bytes + root + compressed_meta + leaves + tiles)


def parse_number(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        m = NUM_RE.match(val)
        if m:
            try:
                return float(m.group(1).replace(",", "."))
            except ValueError:
                return None
    return None


def first_primary_name(props: dict) -> str:
    names = props.get("names")
    if isinstance(names, dict):
        p = names.get("primary")
        if isinstance(p, str):
            return p
    return ""


def load_overpass_elements(path: Path | None) -> list:
    if not path or not path.exists() or path.stat().st_size == 0:
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Warning: ignoring non-JSON Overpass file {path}: {exc}")
        return []
    if not isinstance(data, dict):
        return []
    return data.get("elements") or []


def load_json_gz(path: Path) -> list:
    """Load safe gzip-compressed JSON cache (never pickle)."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array in {path}")
    return data


def overpass_way_geom(el: dict):
    geom = el.get("geometry")
    if not geom or len(geom) < 2:
        return None
    coords = [(pt["lon"], pt["lat"]) for pt in geom if "lon" in pt and "lat" in pt]
    if len(coords) < 2:
        return None
    return coords


def ring_angles(pts: np.ndarray) -> np.ndarray:
    """Angle in degrees (0-180) between the two edges meeting at each vertex."""
    a = np.roll(pts, 1, axis=0) - pts
    b = np.roll(pts, -1, axis=0) - pts
    cross = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    return np.degrees(np.arctan2(np.abs(cross), (a * b).sum(axis=1)))


def clean_spikes(geom, source_datasets: list):
    """Drop <30 deg vertices on Microsoft footprints when valid and area changes <=3 %."""
    if "Microsoft ML Buildings" not in (source_datasets or []):
        return geom, 0
    parts = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    cleaned, removed = [], 0
    for poly in parts:
        origin_area = poly.area
        pts = np.asarray(poly.exterior.coords, dtype=float)[:-1, :2]
        holes = [np.asarray(r.coords) for r in poly.interiors]
        part_removed = 0
        while len(pts) > 3:
            angs = ring_angles(pts)
            order = np.argsort(angs, kind="stable")
            removed_one = False
            for i in order:
                if angs[i] >= SPIKE_MAX_ANGLE_DEG:
                    break
                cand_pts = np.delete(pts, i, axis=0)
                cand = Polygon(cand_pts, holes)
                if cand.is_valid and cand.area > 0 and abs(cand.area - origin_area) <= SPIKE_MAX_AREA_CHANGE * origin_area:
                    pts = cand_pts
                    part_removed += 1
                    removed_one = True
                    break
            if not removed_one:
                break
        removed += part_removed
        cleaned.append(Polygon(np.vstack([pts, pts[0]]), holes) if part_removed else poly)
    out = cleaned[0] if geom.geom_type == "Polygon" else MultiPolygon(cleaned)
    if removed and (not out.is_valid or abs(out.area - geom.area) > SPIKE_MAX_AREA_CHANGE * geom.area):
        return geom, 0
    return out, removed


def build_buildings(
    overture_path: Path, osm_heights_path: Path | None, heights_path: Path | None = None,
    extra_path: Path | None = None,
):
    raw = load_json_gz(overture_path)
    geoms = []
    props_list = []
    h_arr = []
    src_arr = []
    seen = set()
    for feat in raw:
        p = feat["props"]
        oid = p.get("id")
        if oid in seen:
            continue
        seen.add(oid)
        g = shape(feat["geometry"])
        if g.is_empty or g.area <= 0:
            continue
        if not g.is_valid:
            g = shapely.make_valid(g)
        if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
            continue

        height = parse_number(p.get("height"))
        floors = parse_number(p.get("num_floors"))
        if height is not None and 1.5 <= height <= 500.0:
            h, src = round(height, 1), "measured"
        elif floors is not None and 0.5 <= floors <= 100.0:
            h, src = round(floors * DEFAULT_FLOOR_M, 1), "floors"
        else:
            h, src = DEFAULT_FALLBACK_H, "estimated"

        geoms.append(g)
        props_list.append(p)
        h_arr.append(h)
        src_arr.append(src)

    bldg_geoms = np.array(geoms, dtype=object)
    match_counts = {
        "osm_height_overrides": 0, "osm_levels_applied": 0,
        "false_footprints_removed": 0, "spike_footprints_cleaned": 0, "spike_vertices_removed": 0,
    }

    osm_height_elements = load_overpass_elements(osm_heights_path)
    if osm_height_elements:
        osm_polys, osm_h, osm_lv = [], [], []
        for el in osm_height_elements:
            if el.get("type") != "way":
                continue
            tags = el.get("tags", {}) or {}
            hv = parse_number(tags.get("height"))
            lv = parse_number(tags.get("building:levels"))
            if hv is not None and not (1.5 <= hv <= 500.0):
                hv = None
            if lv is not None and not (0.5 <= lv <= 100.0):
                lv = None
            if hv is None and lv is None:
                continue
            coords = overpass_way_geom(el)
            if not coords or len(coords) < 4:
                continue
            pg = Polygon(coords)
            if pg.area <= 0 or not pg.is_valid:
                continue
            osm_polys.append(pg)
            osm_h.append(hv)
            osm_lv.append(lv)

        if osm_polys and len(bldg_geoms):
            tree = STRtree(osm_polys)
            pairs = tree.query(bldg_geoms, predicate="intersects")
            osm_geoms_arr = np.array(osm_polys, dtype=object)
            best_for_bldg: dict[int, tuple[float, int]] = {}
            # Process in chunks to bound peak memory.
            for start in range(0, pairs.shape[1], 200_000):
                bi = pairs[0, start : start + 200_000]
                oi = pairs[1, start : start + 200_000]
                inter_a = shapely.area(shapely.intersection(bldg_geoms[bi], osm_geoms_arr[oi]))
                min_a = np.minimum(
                    shapely.area(bldg_geoms[bi]), shapely.area(osm_geoms_arr[oi])
                )
                ratios = np.where(min_a > 0, inter_a / np.maximum(min_a, 1e-20), 0.0)
                for k in range(len(bi)):
                    r = float(ratios[k])
                    if r < 0.3:
                        continue
                    b_idx = int(bi[k])
                    prev = best_for_bldg.get(b_idx)
                    if prev is None or r > prev[0]:
                        best_for_bldg[b_idx] = (r, int(oi[k]))

            for b_idx, (_, o_idx) in best_for_bldg.items():
                oh = osm_h[o_idx]
                ol = osm_lv[o_idx]
                if oh is not None:
                    h_arr[b_idx] = round(oh, 1)
                    src_arr[b_idx] = "measured"
                    match_counts["osm_height_overrides"] += 1
                elif ol is not None and src_arr[b_idx] != "measured":
                    h_arr[b_idx] = round(ol * DEFAULT_FLOOR_M, 1)
                    src_arr[b_idx] = "floors"
                    match_counts["osm_levels_applied"] += 1

    # Heights measured by build_heights.py. A tag wins, except when it is far below two measurements
    # that agree. A tag far above them stays: the building may be newer than the images.
    if heights_path:
        match_counts["low_tags_corrected"] = 0
        measured = json.loads(gzip.decompress(heights_path.read_bytes()))
        for i, p in enumerate(props_list):
            if p["id"] not in measured:
                continue
            value, source, agreed = measured[p["id"]]
            low_tag = src_arr[i] != "estimated" and agreed and value - h_arr[i] > max(4.0, 0.5 * h_arr[i])
            if src_arr[i] == "estimated" or low_tag:
                h_arr[i], src_arr[i] = value, source
                match_counts["low_tags_corrected"] += low_tag

    # huellas_falsas.json maps Overture text id -> motivo; iterating keys gives the false ids.
    false_ids = set(json.loads(FALSE_FOOTPRINTS.read_text(encoding="utf-8"))) if FALSE_FOOTPRINTS.exists() else set()
    out_features = []
    # Counter advances on skipped false footprints too: surviving Overture ids and extra ids never move.
    next_id = 1
    for i, g in enumerate(bldg_geoms):
        fid = next_id
        next_id += 1
        if props_list[i].get("id") in false_ids:
            match_counts["false_footprints_removed"] += 1
            continue
        g, n_spikes = clean_spikes(g, props_list[i].get("source_datasets"))
        match_counts["spike_footprints_cleaned"] += n_spikes > 0
        match_counts["spike_vertices_removed"] += n_spikes
        out_features.append(
            {
                "id": fid,
                "props": {"h": float(h_arr[i]), "source": str(src_arr[i])},
                "geom": g,
            }
        )
    # Own INEGI+Google footprints keep their ids after the last Overture slot.
    extra_count = 0
    if extra_path and extra_path.exists():
        extra_raw = json.loads(gzip.decompress(extra_path.read_bytes()))
        for feat in extra_raw:
            g = shape(feat["geometry"])
            if g.is_empty or g.area <= 0:
                continue
            if not g.is_valid:
                g = shapely.make_valid(g)
            if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            p = feat["props"]
            out_features.append(
                {
                    "id": next_id,
                    "props": {"h": float(p["h"]), "source": str(p.get("source", "inegi"))},
                    "geom": g,
                }
            )
            next_id += 1
            extra_count += 1
    sources = Counter(f["props"]["source"] for f in out_features)
    summary = {
        "buildings": len(out_features),
        "extra_footprints": extra_count,
        "source_breakdown": dict(sources),
        **match_counts,
    }
    return out_features, summary


def build_roads(osm_highways_path: Path | None, overture_segments_path: Path | None):
    roads = []
    hw_elements = load_overpass_elements(osm_highways_path)
    if hw_elements:
        if True:
            seen_ids = set()
            for el in hw_elements:
                if el.get("type") != "way" or el["id"] in seen_ids:
                    continue
                tags = el.get("tags", {}) or {}
                cls = tags.get("highway")
                if not cls:
                    continue
                coords = overpass_way_geom(el)
                if not coords or len(coords) < 2:
                    continue
                line = LineString(coords)
                if line.length <= 0 or not line.is_valid:
                    continue
                seen_ids.add(el["id"])
                roads.append(
                    {
                        "id": len(roads) + 1,
                        "props": {"name": tags.get("name", ""), "class": str(cls)},
                        "geom": line,
                    }
                )
            return roads, {"roads": len(roads), "roads_origin": "osm_overpass_highway"}

    # Fallback: Overture transportation segments (only if OSM Overpass failed).
    if overture_segments_path and overture_segments_path.exists():
        raw = load_json_gz(overture_segments_path)
        seen = set()
        for f in raw:
            p = f["props"]
            if p.get("subtype") != "road" and p.get("class") not in (
                "motorway", "trunk", "primary", "secondary", "tertiary",
                "residential", "living_street", "service", "unclassified", "track",
                "pedestrian", "footway", "cycleway", "path", "steps",
            ):
                continue
            oid = p.get("id")
            if oid in seen:
                continue
            seen.add(oid)
            g = shape(f["geometry"])
            if g.is_empty or not g.is_valid:
                continue
            roads.append(
                {
                    "id": len(roads) + 1,
                    "props": {"name": first_primary_name(p), "class": str(p.get("class") or "unclassified")},
                    "geom": g,
                }
            )
        return roads, {"roads": len(roads), "roads_origin": "overture_transportation_segment"}
    raise RuntimeError("No road source data available (neither OSM highways nor Overture segments)")


# Asphalt width drawn per class (mirror of ASPHALT_WIDTH_M in src/streets.ts).
ASPHALT_WIDTH_M = {
    "motorway": 13, "trunk": 11.5, "primary": 10.5, "motorway_link": 7, "trunk_link": 7,
    "primary_link": 7, "secondary": 8.5, "tertiary": 7.5, "secondary_link": 6.5,
    "tertiary_link": 6.5, "residential": 6.2, "unclassified": 6.5, "living_street": 5.5,
    "service": 4.5, "road": 6.2, "busway": 7.4,
}
WALL_SAMPLE_M = 3.0
WALL_REACH_M = 12.0
SIDEWALK_MIN_M = 0.7
ASPHALT_MIN_M = 1.8
AXIS_SHIFT_MAX_M = 3.5
WIDTH_STEP_M = 0.25
# Width changes at most this much per metre of street, so it tapers instead of stepping.
WIDTH_SLOPE = 0.03


def _side_gaps(points, normals, tree, walls):
    """Distance from every point to the first wall along its normal (WALL_REACH_M if none)."""
    rays = shapely.linestrings(np.stack([points, points + normals * WALL_REACH_M], axis=1))
    ray_i, wall_i = tree.query(rays, predicate="intersects")
    hit = shapely.distance(shapely.points(points[ray_i]), shapely.intersection(rays[ray_i], walls[wall_i]))
    gap = np.full(len(points), WALL_REACH_M)
    np.minimum.at(gap, ray_i, hit)
    return gap


def _window(values, half, fn):
    padded = np.pad(values, half, mode="edge")
    return fn(np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1), axis=1)


def fit_roads_between_walls(roads, buildings):
    """Centre street axes between real building walls and narrow the asphalt only where needed.

    Every 3 m the free distance to the walls is measured on both sides. If the class width plus
    a 0.7 m pavement per side does not fit around the OSM axis, the axis moves up to 3.5 m towards
    the free side; if it still does not fit, `w` holds the asphalt width that does. Samples
    whose axis runs inside a building (passages) are left alone.
    """
    scale = np.array([111_320.0 * math.cos(math.radians(CIUDAD["latitudes"]["calles"])), 110_700.0])
    walls = shapely.transform(np.array([b["geom"] for b in buildings], dtype=object), lambda a: a * scale)
    tree = STRtree(walls)

    work = []
    for i, road in enumerate(roads):
        full = ASPHALT_WIDTH_M.get(road["props"]["class"])
        if full is None:
            continue
        line = shapely.transform(road["geom"], lambda a: a * scale)
        length = line.length
        n = max(2, int(math.ceil(length / WALL_SAMPLE_M)) + 1)
        at = np.linspace(0, length, n)
        xy = shapely.get_coordinates(shapely.line_interpolate_point(line, at))
        ahead = shapely.get_coordinates(shapely.line_interpolate_point(line, np.minimum(at + 1.5, length)))
        behind = shapely.get_coordinates(shapely.line_interpolate_point(line, np.maximum(at - 1.5, 0)))
        d = ahead - behind
        d /= np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
        work.append((i, full, line, at, xy, np.stack([-d[:, 1], d[:, 0]], axis=1)))

    points = np.concatenate([w[4] for w in work])
    normals = np.concatenate([w[5] for w in work])
    left = _side_gaps(points, normals, tree, walls)
    right = _side_gaps(points, -normals, tree, walls)
    inside = np.zeros(len(points), dtype=bool)
    inside[tree.query(shapely.points(points), predicate="intersects")[0]] = True
    left[inside] = right[inside] = WALL_REACH_M

    out = {}
    stats = {"street_km": 0.0, "shifted_km": 0.0, "narrowed_km": 0.0}
    offset = 0
    for i, full, line, at, xy, normal in work:
        n = len(at)
        gl = _window(left[offset:offset + n], 1, np.min)
        gr = _window(right[offset:offset + n], 1, np.min)
        offset += n
        length = line.length
        stats["street_km"] += length / 1000
        need = full / 2 + SIDEWALK_MIN_M
        shift = np.where(gl + gr >= 2 * need, np.maximum(0, need - gr) - np.maximum(0, need - gl), (gl - gr) / 2)
        shift = _window(np.clip(shift, -AXIS_SHIFT_MAX_M, AXIS_SHIFT_MAX_M), 3, np.mean)
        width = np.clip(2 * np.minimum(gl - shift, gr + shift) - 2 * SIDEWALK_MIN_M, ASPHALT_MIN_M, full)
        width = np.min(width[None, :] + WIDTH_SLOPE * np.abs(at[:, None] - at[None, :]), axis=1)
        width = np.where(width > full - 0.05, full, np.maximum(ASPHALT_MIN_M, np.floor(width / WIDTH_STEP_M) * WIDTH_STEP_M))

        if np.max(np.abs(shift)) >= 0.15:
            corners = shapely.line_locate_point(line, shapely.points(shapely.get_coordinates(line)[1:-1]))
            every = np.unique(np.concatenate([at, corners]))
            base = shapely.get_coordinates(shapely.line_interpolate_point(line, every))
            nx, ny = np.interp(every, at, normal[:, 0]), np.interp(every, at, normal[:, 1])
            nl = np.maximum(np.hypot(nx, ny), 0.3)
            move = np.interp(every, at, shift)
            moved = base + np.stack([nx / nl * move, ny / nl * move], axis=1)
            stats["shifted_km"] += length / 1000 * float(np.mean(np.abs(shift) >= 0.15))
        else:
            every, moved = None, None

        runs = []  # [first sample, last sample, width]
        for k in range(n):
            if runs and runs[-1][2] == width[k]:
                runs[-1][1] = k
            else:
                if runs:
                    # The wider side ends at the narrower sample: never wider than measured.
                    if runs[-1][2] > width[k]:
                        runs[-1][1] = k
                        runs.append([k, k, width[k]])
                    else:
                        runs.append([runs[-1][1], k, width[k]])
                else:
                    runs.append([k, k, width[k]])
        pieces = []
        for first, last, w in runs:
            a, b = at[first], at[last]
            if b - a < 0.5:
                continue
            if every is None:
                piece = shapely.ops.substring(line, a, b)
            else:
                mask = (every > a) & (every < b)
                ends = [[np.interp(t, every, moved[:, 0]), np.interp(t, every, moved[:, 1])] for t in (a, b)]
                piece = LineString(np.vstack([ends[:1], moved[mask], ends[1:]])).simplify(0.12)
            if piece.geom_type != "LineString" or piece.length <= 0:
                continue
            props = dict(roads[i]["props"])
            if w < full:
                props["w"] = round(float(w), 2)
                stats["narrowed_km"] += (b - a) / 1000
            pieces.append({"id": roads[i]["id"], "props": props, "geom": shapely.transform(piece, lambda c: c / scale)})
        out[i] = pieces or [roads[i]]
    detail = [piece for i, road in enumerate(roads) for piece in out.get(i, [road])]
    return detail, {"pieces": len(detail), **{k: round(float(v), 1) for k, v in stats.items()}}


# Drawn asphalt + sidewalk casing width per class (mirror of majorSecondaryCasingMExpr,
# localCasingMExpr and BUS_CASING_WIDTH_M in src/streets.ts). Casing is wider than asphalt,
# so the union of asphalt and banqueta is the casing band along the drawn axis.
STREET_CASING_WIDTH_M = {
    "motorway": 17.8, "trunk": 16.3, "primary": 15.3, "motorway_link": 9, "trunk_link": 9,
    "primary_link": 9.5, "secondary": 12.5, "tertiary": 11.5, "secondary_link": 9.5,
    "tertiary_link": 9.5, "residential": 9.2, "unclassified": 9.5, "living_street": 8.2,
    "service": 6.5, "road": 9.2,
}
MAJOR_ROAD_CLASSES = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}
SECONDARY_ROAD_CLASSES = {"secondary", "tertiary", "secondary_link", "tertiary_link"}
PATH_ROAD_CLASSES = {"footway", "path", "pedestrian", "cycleway", "steps", "track", "bridleway", "corridor"}
NON_STREET_LOCAL_CLASSES = {"platform", "construction", "ladder", "services"}
BUS_CASING_WIDTH_M = 9.0
COURT_STREET_SPLIT_SHARE = 0.10


def street_surface_width_m(props: dict) -> float:
    """Width (m) of the drawn asphalt + banqueta band for a z16 `roads` feature (0 if no street casing)."""
    cls = str(props.get("class") or "")
    name = str(props.get("name") or "").lower()
    patterns = CIUDAD.get("transporte", {}).get("patrones", [])
    if cls == "busway" or any(str(p).lower() in name for p in patterns):
        return BUS_CASING_WIDTH_M
    if cls in MAJOR_ROAD_CLASSES or cls in SECONDARY_ROAD_CLASSES:
        return STREET_CASING_WIDTH_M.get(cls, 12.5)
    if cls in PATH_ROAD_CLASSES or cls in NON_STREET_LOCAL_CLASSES:
        return 0.0
    return STREET_CASING_WIDTH_M.get(cls, 9.2)


def load_street_surfaces(pmtiles_path: Path, to_local) -> list:
    """Drawn street bands (asphalt + banqueta) from z16 `roads`, buffered in local metres via to_local."""
    bands = []
    with pmtiles_path.open("rb") as handle:
        reader = Reader(MmapSource(handle))
        for tile in mercantile.tiles(*CIUDAD["bbox"], [16]):
            data = reader.get(16, tile.x, tile.y)
            if not data:
                continue
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            roads = mvt.decode(data, default_options={"y_coord_down": True}).get("roads")
            if not roads:
                continue
            ext = roads["extent"]
            b = mercantile.bounds(tile)

            def project(coords):
                return [
                    to_local(b.west + px / ext * (b.east - b.west), b.north - py / ext * (b.north - b.south))
                    for px, py in coords
                ]

            for ft in roads["features"]:
                w = street_surface_width_m(ft.get("properties") or {})
                if w <= 0:
                    continue
                geom = ft["geometry"]
                lines = [geom["coordinates"]] if geom["type"] == "LineString" else geom.get("coordinates", [])
                for line in lines:
                    if len(line) >= 2:
                        bands.append(LineString(project(line)).buffer(w / 2.0))
    return bands


def is_street_split_court(poly, street_tree) -> bool:
    """True when removing drawn streets leaves >=2 polygon parts and the 2nd is >=10% of poly area."""
    idxs = street_tree.query(poly, predicate="intersects")
    if len(idxs) == 0:
        return False
    street = shapely.union_all(street_tree.geometries[idxs])
    left = poly.difference(street)
    parts = []
    stack = [left]
    while stack:
        g = stack.pop()
        if g.geom_type == "Polygon":
            if g.area > 1.0:
                parts.append(g)
        elif hasattr(g, "geoms"):
            stack.extend(g.geoms)
    if len(parts) < 2:
        return False
    parts.sort(key=lambda g: g.area, reverse=True)
    return parts[1].area >= COURT_STREET_SPLIT_SHARE * poly.area


def build_parks(osm_parks_path: Path | None, overture_land_use_path: Path | None):
    parks = []
    osm_geoms = []
    park_elements = load_overpass_elements(osm_parks_path)
    if park_elements:
        for el in park_elements:
            tags = el.get("tags", {}) or {}
            if tags.get("leisure") != "park" or el.get("type") != "way":
                continue
            coords = overpass_way_geom(el)
            if not coords or len(coords) < 4:
                continue
            pg = Polygon(coords)
            if pg.area <= 0:
                continue
            if not pg.is_valid:
                pg = shapely.make_valid(pg)
            osm_geoms.append(pg)
            parks.append(
                {
                    "id": len(parks) + 1,
                    "props": {"name": tags.get("name", "")},
                    "geom": pg,
                }
            )

    osm_arr = np.array(osm_geoms, dtype=object) if osm_geoms else None
    tree = STRtree(osm_geoms) if osm_geoms else None
    added_ov = 0
    if overture_land_use_path and overture_land_use_path.exists():
        raw = load_json_gz(overture_land_use_path)
        seen = set()
        for f in raw:
            p = f["props"]
            if p.get("subtype") != "park":
                continue
            oid = p.get("id")
            if oid in seen:
                continue
            seen.add(oid)
            g = shape(f["geometry"])
            if g.is_empty or g.area <= 0:
                continue
            if not g.is_valid:
                g = shapely.make_valid(g)
            # Deduplicate against OSM parks by overlap ratio.
            if tree is not None:
                cand = tree.query(g, predicate="intersects")
                dup = False
                for ci in cand:
                    og = osm_arr[int(ci)]
                    ov = g.intersection(og).area / max(min(g.area, og.area), 1e-20)
                    if ov > 0.35:
                        dup = True
                        break
                if dup:
                    continue
            parks.append(
                {
                    "id": len(parks) + 1,
                    "props": {"name": first_primary_name(p)},
                    "geom": g,
                }
            )
            added_ov += 1

    return parks, {
        "parks": len(parks),
        "parks_osm": len(osm_geoms),
        "parks_overture_added": added_ov,
    }


def extract_typed(geom, kind: str):
    if geom.is_empty:
        return None
    t = geom.geom_type
    if kind == "polygon":
        if t in ("Polygon", "MultiPolygon"):
            return geom
        if t == "GeometryCollection":
            polys = [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon") and not g.is_empty]
            if polys:
                return shapely.union_all(np.array(polys, dtype=object))
        return None
    else:
        if t in ("LineString", "MultiLineString"):
            return geom
        if t == "GeometryCollection":
            lines = [g for g in geom.geoms if g.geom_type in ("LineString", "MultiLineString") and not g.is_empty]
            if lines:
                return shapely.union_all(np.array(lines, dtype=object))
        return None


def make_layer_payload(items, kind: str):
    geoms = np.array([it["geom"] for it in items], dtype=object)
    props = [it["props"] for it in items]
    ids = [it["id"] for it in items]
    tree = STRtree(geoms)

    def for_tile(bx0, by0, bx1, by1):
        span = bx1 - bx0
        # Wide streets that cross a tile border at an angle need their line to go on past it, or
        # the outer corner of the asphalt is missing there: 64 units are 9 m at z16.
        buf = span * (64.0 if kind == "line" else 8.0) / 4096.0
        qbox = box(bx0 - buf, by0 - buf, bx1 + buf, by1 + buf)
        cand = tree.query(qbox, predicate="intersects")
        if len(cand) == 0:
            return []
        cgeoms = shapely.intersection(geoms[cand], qbox)
        feats = []
        for k, idx in enumerate(cand):
            g = extract_typed(cgeoms[k], kind)
            if g is None or g.is_empty or not g.is_valid:
                continue
            feats.append({"id": ids[idx], "properties": props[idx], "geometry": g})
        return feats

    return for_tile


def write_pmtiles(
    out_path: Path,
    bbox: list[float],
    buildings,
    roads,
    roads_detail,
    parks,
    minzoom: int = 12,
    maxzoom: int = 16,
    center_lon: float = CIUDAD["origenes"]["trafico"][0],
    center_lat: float = CIUDAD["origenes"]["trafico"][1],
):
    w, s, e, n = bbox
    b_fn = make_layer_payload(buildings, "polygon")
    r_fn = make_layer_payload(roads, "line")
    r_detail_fn = make_layer_payload(roads_detail, "line")
    p_fn = make_layer_payload(parks, "polygon")

    # One interior point per named park, placed only in the XYZ tile containing it (z13-z16):
    # tile clipping of `parks` polygons never applies here, so an id appears at most once per zoom.
    pl_by_tile: dict[tuple[int, int, int], list] = {}
    pl_count = 0
    for p in parks:
        name = p["props"].get("name")
        if not (isinstance(name, str) and name.strip()):
            continue
        pt = p["geom"].representative_point()
        if pt.is_empty:
            continue
        pl_count += 1
        for z in range(max(minzoom, 13), min(maxzoom, 16) + 1):
            t = mercantile.tile(pt.x, pt.y, z)
            pl_by_tile.setdefault((z, t.x, t.y), []).append(
                {"id": p["id"], "properties": {"name": name}, "geometry": pt}
            )

    # Sub-pixel simplify tolerance per zoom (computed per tile span below).
    tile_keys = sorted(
        {(t.z, t.x, t.y) for z in range(minzoom, maxzoom + 1) for t in mercantile.tiles(w, s, e, n, [z])},
        key=lambda t: zxy_to_tileid(t[0], t[1], t[2]),
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    stats = {
        "minzoom": minzoom,
        "maxzoom": maxzoom,
        "tiles_written": 0,
        "nonempty_tiles": 0,
        "layer_feature_instances": Counter(),
        "max_tile_bytes_gz": 0,
        "max_tile_zxy": None,
        "zoom_tile_counts": Counter(),
        "building_min_footprint_area_m2_by_zoom": dict(BUILDING_MIN_AREA_M2_BY_ZOOM),
        "building_instances_by_zoom": Counter(),
        "counts_note": "info.json counts are unique source features before tile clipping and z12/z13 LOD thinning; z14-z16 include all buildings.",
    }

    with out_path.open("wb") as f:
        writer = Writer(f)
        for z, x, y in tile_keys:
            ul_lon, ul_lat = mercantile.ul(x, y, z)
            lr_lon, lr_lat = mercantile.ul(x + 1, y + 1, z)
            bx0, by0, bx1, by1 = ul_lon, lr_lat, lr_lon, ul_lat
            span = bx1 - bx0

            b_feats = b_fn(bx0, by0, bx1, by1)
            r_feats = (r_detail_fn if z == maxzoom else r_fn)(bx0, by0, bx1, by1)
            p_feats = p_fn(bx0, by0, bx1, by1)
            # Aggressive z12/z13 footprint LOD + sub-pixel simplify; all buildings at z14-z16.
            tol_factor = {12: 1.0, 13: 0.65}.get(z, 0.45)
            tol = span * tol_factor / 4096.0
            min_area_m2 = BUILDING_MIN_AREA_M2_BY_ZOOM.get(z, 0.0)
            m2_per_deg2 = (111320.0 ** 2) * math.cos(math.radians((by0 + by1) / 2.0))
            min_area_deg2 = min_area_m2 / m2_per_deg2

            layers = []
            for name, feats in (("buildings", b_feats), ("roads", r_feats), ("parks", p_feats)):
                clean = []
                for ft in feats:
                    sg = ft["geometry"]
                    if name == "buildings" and min_area_deg2 > 0 and sg.area < min_area_deg2:
                        continue
                    sg = sg.simplify(tol, preserve_topology=True)
                    sg = extract_typed(sg, "line" if name == "roads" else "polygon")
                    if sg is None or sg.is_empty or not sg.is_valid:
                        continue
                    clean.append({"id": ft["id"], "properties": ft["properties"], "geometry": sg})
                if clean:
                    layers.append({"name": name, "features": clean})
                    stats["layer_feature_instances"][name] += len(clean)
                    if name == "buildings":
                        stats["building_instances_by_zoom"][str(z)] += len(clean)

            pl_feats = pl_by_tile.get((z, x, y), [])
            if pl_feats:
                layers.append({"name": "park_labels", "features": pl_feats})
                stats["layer_feature_instances"]["park_labels"] += len(pl_feats)

            tile_id = zxy_to_tileid(z, x, y)
            if layers:
                raw_mvt = mvt.encode(
                    layers,
                    default_options={
                        "quantize_bounds": (bx0, by0, bx1, by1),
                        "extents": 4096,
                        "y_coord_down": False,
                        "check_winding_order": True,
                        "on_invalid_geometry": on_invalid_geometry_make_valid,
                    },
                )
            else:
                raw_mvt = b""

            gz = gzip.compress(raw_mvt, compresslevel=6, mtime=0)
            writer.write_tile(tile_id, gz)
            stats["tiles_written"] += 1
            stats["zoom_tile_counts"][str(z)] += 1
            if layers:
                stats["nonempty_tiles"] += 1
            if len(gz) > stats["max_tile_bytes_gz"]:
                stats["max_tile_bytes_gz"] = len(gz)
                stats["max_tile_zxy"] = [z, x, y]

        header = {
            "tile_type": TileType.MVT,
            "tile_compression": Compression.GZIP,
            "min_zoom": minzoom,
            "max_zoom": maxzoom,
            "min_lon_e7": int(round(w * 10_000_000)),
            "min_lat_e7": int(round(s * 10_000_000)),
            "max_lon_e7": int(round(e * 10_000_000)),
            "max_lat_e7": int(round(n * 10_000_000)),
            "center_zoom": 15,
            "center_lon_e7": int(round(center_lon * 10_000_000)),
            "center_lat_e7": int(round(center_lat * 10_000_000)),
        }
        metadata = {
            "name": f"{CIUDAD['id']}-city",
            "format": "pbf",
            "bounds": f"{w},{s},{e},{n}",
            "center": f"{center_lon},{center_lat},15",
            "minzoom": str(minzoom),
            "maxzoom": str(maxzoom),
            "type": "overlay",
            "version": "1",
            "description": f"{CIUDAD['nombreLargo']} vector layers (buildings, roads, parks)",
            "attribution": pmtiles_attribution(),
            "license": ODBL_URL,
            "vector_layers": [
                {
                    "id": "buildings",
                    "description": "Building footprints; h in meters; source measured|floors|inegi|google|estimated",
                    "minzoom": str(minzoom),
                    "maxzoom": str(maxzoom),
                    "fields": {"h": "Number", "source": "String"},
                },
                {
                    "id": "roads",
                    "description": "OSM highway ways",
                    "minzoom": str(minzoom),
                    "maxzoom": str(maxzoom),
                    "fields": {"name": "String", "class": "String", "w": "Number"},
                },
                {
                    "id": "parks",
                    "description": "Parks from OSM leisure=park and Overture land_use subtype=park",
                    "minzoom": str(minzoom),
                    "maxzoom": str(maxzoom),
                    "fields": {"name": "String"},
                },
                {
                    "id": "park_labels",
                    "description": "One interior point per named park, only in its containing tile",
                    "minzoom": str(max(minzoom, 13)),
                    "maxzoom": str(min(maxzoom, 16)),
                    "fields": {"name": "String"},
                },
            ],
        }
        writer.finalize(header, metadata)

    stats["park_labels_named_parks"] = pl_count

    stats["layer_feature_instances"] = dict(stats["layer_feature_instances"])
    stats["zoom_tile_counts"] = dict(stats["zoom_tile_counts"])
    stats["building_instances_by_zoom"] = dict(stats["building_instances_by_zoom"])
    stats["archive_bytes"] = out_path.stat().st_size
    return stats


def write_landmark_seed(osm_parks_path: Path, wiki_path: Path, out_path: Path):
    seed = []
    try:
        elements = load_overpass_elements(osm_parks_path) + load_overpass_elements(
            PROJECT_ROOT / "pipeline" / "source" / "osm_lugares.json"
        )
        hito = CIUDAD["hitoCentral"]
        hito_el = None
        for el in elements:
            if el.get("type") == "way" and el.get("id") == hito["osmWayId"]:
                hito_el = el
                break
        if hito_el is not None:
            coords = overpass_way_geom(hito_el)
            c = Polygon(coords).centroid
            # Texto propio de ciudad.json (no copiar el párrafo de Wikipedia, que es CC BY-SA 4.0);
            # el enlace al artículo queda en `source` como fuente de los hechos.
            desc = hito["descripcion"]
            src_url = hito["fuente"]
            seed.append(
                {
                    "id": hito["lugarId"],
                    "name": hito_el.get("tags", {}).get("name", hito["nombre"]),
                    "center": [round(c.x, 7), round(c.y, 7)],
                    "description": desc + (
                        f" Altura documentada: {int(hito['alturaM'])} m."
                        if hito.get("alturaM") is not None else ""
                    ),
                    "source": src_url,
                    "model": False,
                    "height_m": hito["alturaM"],
                }
            )
    except Exception as exc:
        print("landmark seed warning:", exc)
    if out_path:
        out_path.write_text(json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return seed


def build_info(bbox, counts, estimated_heights, dem_minzoom, dem_maxzoom, no_dem=False):
    inegi = CIUDAD["pipeline"]["inegi"]
    google = CIUDAD["pipeline"]["google"]
    copernicus_labels = []
    for tile in CIUDAD["pipeline"]["relieve"]["teselas"]:
        match = re.search(r"_(N\d+)_\d+_(W\d+)_\d+_DEM\.tif$", Path(tile).name)
        label = f"{match.group(1)} {match.group(2)}" if match else Path(tile).stem
        if label not in copernicus_labels:
            copernicus_labels.append(label)
    return {
        "bbox": bbox,
        "counts": counts,
        # No tag and no measurement: drawn at DEFAULT_FALLBACK_H.
        "estimated_heights": estimated_heights,
        "license": ODBL_URL,
        "sources": [
            {
                "name": "Overture Maps Foundation - tema Buildings (ODbL 1.0, release 2026-12-16.0) y crédito de subfuentes",
                "url": "https://docs.overturemaps.org/attribution/",
            },
            {
                "name": "© OpenStreetMap contributors - calles, parques, height y building:levels vía Overpass API (ODbL 1.0)",
                "url": "https://www.openstreetmap.org/copyright",
            },
            {
                "name": f"Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m (metadatos {inegi['anio']}, insumos {INEGI_INSUMOS_YEARS}) - Términos de Libre Uso",
                "url": INEGI_TERMS_URL,
            },
            {
                "name": f"Google Open Buildings 2.5D Temporal, {google['anio']} (CC BY 4.0 u ODbL 1.0, a elección del usuario)",
                "url": "https://sites.research.google/gr/open-buildings/temporal/",
            },
            {
                "name": f"Copernicus DEM GLO-30 ({', '.join(copernicus_labels)}) vía AWS Open Data - licencia COP-DEM GLO-30-F (PDF)",
                "url": COP_DEM_LICENSE_URL,
            },
        ],
        "dem": None if no_dem else {"minzoom": dem_minzoom, "maxzoom": dem_maxzoom},
        "attribution": (
            f"Bases derivadas bajo ODbL 1.0 ({ODBL_URL}): © OpenStreetMap contributors, © Overture Maps Foundation. "
            "Tema Overture Buildings bajo ODbL 1.0 completo, con subfuentes OpenStreetMap (ODbL 1.0), "
            "Global ML Building Footprints de Microsoft / Microsoft ML Buildings (ODbL 1.0) y Google Open Buildings (CC BY 4.0). "
            "Calles y parques: © OpenStreetMap contributors (ODbL 1.0) vía Overpass API. "
            f"Fuente: INEGI, Modelos Digitales de Elevación tipo superficie y terreno 1.5 m (metadatos {INEGI_METADATA_DATES}, "
            f"insumos {INEGI_INSUMOS_YEARS}): relieve y alturas transformados por este proyecto (no por INEGI), sin aval de INEGI. "
            f"Google Open Buildings 2.5D Temporal {google['anio']}: CC BY 4.0 u ODbL 1.0 a elección. "
            "Relleno de relieve GLO-30 modificado: "
            f"{COP_DEM_MODIFIED_NOTICE}. {COP_DEM_LIABILITY_NOTICE} (sin aval oficial)."
        ),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bbox", default=DEFAULT_BBOX)
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "public" / "data" / "city.pmtiles")
    ap.add_argument("--info-out", type=Path, default=PROJECT_ROOT / "public" / "data" / "info.json")
    ap.add_argument("--stats-out", type=Path, default=PROJECT_ROOT / "pipeline" / "build_stats.json")
    ap.add_argument("--landmarks-seed-out", type=Path, default=PROJECT_ROOT / "pipeline" / "landmarks_seed.json")
    ap.add_argument("--minzoom", type=int, default=12)
    ap.add_argument("--maxzoom", type=int, default=16)
    ap.add_argument("--dem-minzoom", type=int, default=10)
    ap.add_argument("--dem-maxzoom", type=int, default=13)
    ap.add_argument("--no-dem", action="store_true")
    ap.add_argument(
        "--metadata-only",
        action="store_true",
        help="Actualiza atribución/licencia de city.pmtiles e info.json existentes sin tocar las teselas",
    )
    args = ap.parse_args()

    if args.metadata_only:
        prev_info = json.loads(args.info_out.read_text(encoding="utf-8"))
        dem_prev = prev_info.get("dem")
        info = build_info(
            prev_info["bbox"],
            prev_info["counts"],
            prev_info.get("estimated_heights", 0),
            dem_prev["minzoom"] if dem_prev else args.dem_minzoom,
            dem_prev["maxzoom"] if dem_prev else args.dem_maxzoom,
            no_dem=dem_prev is None,
        )
        args.info_out.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        meta = Reader(MemorySource(args.out.read_bytes())).metadata()
        meta["attribution"] = pmtiles_attribution()
        meta["license"] = ODBL_URL
        replace_pmtiles_metadata(args.out, meta)
        print(f"metadata-only: actualizados {args.out} y {args.info_out} (teselas intactas)")
        return

    wdir = args.workdir
    bbox = [float(v) for v in args.bbox.split(",")]

    buildings, b_stats = build_buildings(
        wdir / "overture_building_bbox.json.gz", wdir / "osm_heights.json", wdir / "building_heights.json.gz",
        extra_path=EXTRA_FOOTPRINTS,
    )
    print("buildings built:", b_stats, flush=True)
    roads, r_stats = build_roads(
        wdir / "osm_highways.json", wdir / "overture_segment_bbox.json.gz"
    )
    roads_detail, gap_stats = fit_roads_between_walls(roads, buildings)
    r_stats["wall_gap"] = gap_stats
    print("roads built:", r_stats, flush=True)
    parks, p_stats = build_parks(
        wdir / "osm_parks_reloj.json", wdir / "overture_land_use_bbox.json.gz"
    )
    print("parks built:", p_stats, flush=True)

    t_stats = write_pmtiles(
        args.out, bbox, buildings, roads, roads_detail, parks, args.minzoom, args.maxzoom
    )
    print("pmtiles stats:", t_stats, flush=True)

    info = build_info(
        bbox,
        {"buildings": len(buildings), "roads": len(roads), "parks": len(parks)},
        b_stats["source_breakdown"]["estimated"],
        args.dem_minzoom,
        args.dem_maxzoom,
        args.no_dem,
    )
    args.info_out.parent.mkdir(parents=True, exist_ok=True)
    args.info_out.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    full_stats = {
        "buildings": b_stats,
        "roads": r_stats,
        "parks": p_stats,
        "tiles": t_stats,
        "info": info,
    }
    if args.stats_out:
        args.stats_out.write_text(json.dumps(full_stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.landmarks_seed_out:
        seed = write_landmark_seed(
            wdir / "osm_parks_reloj.json",
            wdir / "reloj_wiki.json",
            args.landmarks_seed_out,
        )
        print("landmark seed:", seed, flush=True)


if __name__ == "__main__":
    main()
