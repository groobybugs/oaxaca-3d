#!/usr/bin/env python3
"""Draw building footprints that Overture misses, measured by INEGI and confirmed by Google.

Overture does not trace every roof in Oaxaca. INEGI surface-minus-terrain (1.5 m) sees the
missing roofs; Google Open Buildings presence tells roofs apart from trees. Candidate cells
need INEGI >= 2.5 m, Google presence >= 0.5 and 2 m of clearance from Overture footprints,
and are kept outside roads, parks, plazas, water, courts, cemeteries and the landmark
footprints in huellas_hitos.geojson.

Each connected patch is split by roof height when it holds roofs at different levels, then
regularized to straight 90 degree edges aligned with its block (orientation from nearby
Overture footprints). Output is a gzip JSON list in the Overture cache shape (geometry +
props with h, source `inegi`, provenance) consumed by build_tiles.py and bin/huecos.py.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize, shapes
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
from shapely.geometry import LineString, MultiPolygon, Polygon, mapping, shape
from shapely.strtree import STRtree

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
DEFAULT_BBOX = ",".join(f"{v:.3f}" for v in CIUDAD["bbox"])
DEFAULT_WORKDIR = Path(__file__).resolve().parent / ".cache" / "work"
DEFAULT_OUT = PROJECT_ROOT / "pipeline" / "source" / "huellas_inegi.json.gz"
UTM = CIUDAD["pipeline"]["inegi"]["utm"]
INEGI_HOJAS = CIUDAD["pipeline"]["inegi"]["hojas"]

MIN_HEIGHT_M = 2.5
MIN_PRESENCE = 0.5
EXISTING_CLEARANCE_M = 2.0
MIN_AREA_M2 = 40.0
MIN_WIDTH_M = 4.0
MIN_HOLE_M2 = 6.0
HEIGHT_STEP_M = 0.5
SPLIT_MIN_AREA_M2 = 120.0
SPLIT_MIN_PART_M2 = 45.0
SPLIT_SEPARATION_M = 2.5
SPLIT_MAX_DEPTH = 3
SHAPE_TOLERANCE_M = 1.5
OPEN_RADIUS_M = 1.75
CLOSE_RADIUS_M = 1.0
MIN_CORE_COMPONENT_M2 = 20.0

# Mirrors ASPHALT_WIDTH_M in src/streets.ts / pipeline/build_tiles.py, plus minor ways.
ASPHALT_WIDTH_M = {
    "motorway": 13, "trunk": 11.5, "primary": 10.5, "motorway_link": 7, "trunk_link": 7,
    "primary_link": 7, "secondary": 8.5, "tertiary": 7.5, "secondary_link": 6.5,
    "tertiary_link": 6.5, "residential": 6.2, "unclassified": 6.5, "living_street": 5.5,
    "service": 4.5, "road": 6.2, "busway": 7.4, "pedestrian": 5.5, "footway": 2.0,
    "path": 2.0, "steps": 2.0, "track": 2.5, "cycleway": 2.0, "platform": 3.0,
    "construction": 4.0, "services": 4.0,
}
SIDEWALK_M = 0.7
ROAD_MARGIN_M = 0.25
EXCLUDED_LAND_USE = {"park", "recreation", "horticulture", "cemetery", "pedestrian", "managed", "protected"}
EXCLUDED_SUELOS = {"water", "pool", "track", "playground", "square", "parking"}
EXCLUDED_OSM_LEISURE = {"park", "playground", "pitch", "swimming_pool", "track", "stadium", "garden"}
EXCLUDED_OSM_NATURAL = {"water", "wood", "scrub", "grassland"}
EXCLUDED_OSM_LANDUSE = {"cemetery", "grass", "forest", "recreation_ground", "reservoir"}


def load_json_gz(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def load_overpass_elements(path: Path) -> list:
    if not path.exists() or path.stat().st_size == 0:
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("elements") or [] if isinstance(data, dict) else []


def make_polygonal(g):
    if g is None or g.is_empty:
        return None
    if not g.is_valid:
        g = shapely.make_valid(g)
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    if g.geom_type == "GeometryCollection":
        parts = [p for p in g.geoms if p.geom_type in ("Polygon", "MultiPolygon") and not p.is_empty]
        if parts:
            return shapely.union_all(np.array(parts, dtype=object))
    return None


def way_polygon(el):
    coords = el.get("geometry") or []
    if len(coords) < 4:
        return None
    pts = [(p["lon"], p["lat"]) for p in coords if "lon" in p and "lat" in p]
    if len(pts) < 4 or pts[0] != pts[-1]:
        return None
    g = Polygon(pts)
    return g if g.area > 0 else None


def inegi_height(workdir: Path, bounds):
    grids = []
    for column, kind, suffix in ((0, "Superficie", "ms"), (1, "terreno", "mt")):
        sources = []
        for hoja in INEGI_HOJAS:
            upc = hoja["superficie" if column == 0 else "terreno"]
            path = workdir / "inegi" / f"{upc}_t.zip"
            if not path.exists():
                raise FileNotFoundError(f"Missing INEGI archive {path}")
            sources.append(rasterio.open(f"/vsizip/{path}/conjunto_de_datos/{hoja['clave'].lower()}_{suffix}.tif"))
        grid, transform = merge(sources, bounds=bounds, res=1.5, nodata=-9999)
        grids.append(grid[0])
    surface, terrain = grids
    valid = (surface > 0) & (terrain > 0)
    return np.where(valid, surface - terrain, 0).astype(np.float32), transform


def google_bands(workdir: Path, transform, shape_hw):
    height = np.full(shape_hw, -99.0, np.float32)
    presence = np.zeros(shape_hw, np.float32)
    path = workdir / "google_heights_2023.tif"
    if not path.exists():
        raise FileNotFoundError(f"Missing Google heights raster {path}")
    with rasterio.open(path) as ds:
        reproject(
            rasterio.band(ds, 1), height, dst_transform=transform, dst_crs=UTM,
            resampling=Resampling.bilinear,
        )
        reproject(
            rasterio.band(ds, 2), presence, dst_transform=transform, dst_crs=UTM,
            resampling=Resampling.bilinear,
        )
    return height, np.clip(presence, 0.0, 1.0)


def to_utm_array(geoms, transformer):
    return shapely.transform(geoms, lambda c: np.column_stack(transformer.transform(c[:, 0], c[:, 1])))


def load_existing(workdir: Path, bbox):
    raw = load_json_gz(workdir / "overture_building_bbox.json.gz")
    box_ll = shapely.box(*bbox)
    geoms = []
    for feat in raw:
        g = shape(feat["geometry"])
        if not g.intersects(box_ll):
            continue
        geoms.append(g)
    del raw
    arr = np.array(geoms, dtype=object)
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    arr = to_utm_array(arr, to_utm)
    arr = np.array([make_polygonal(g) for g in arr], dtype=object)
    arr = arr[np.array([g is not None for g in arr], dtype=bool)]
    areas = shapely.area(arr)
    centroids = shapely.get_coordinates(shapely.centroid(arr))
    mrr = shapely.minimum_rotated_rectangle(arr)
    coords = shapely.get_coordinates(mrr)
    if len(coords) == 5 * len(arr):
        coords = coords.reshape(len(arr), 5, 2)
        e0 = coords[:, 1] - coords[:, 0]
        e1 = coords[:, 2] - coords[:, 1]
        l0 = np.hypot(e0[:, 0], e0[:, 1])
        l1 = np.hypot(e1[:, 0], e1[:, 1])
        vec = np.where((l0 >= l1)[:, None], e0, e1)
        ang4 = np.mod(np.arctan2(vec[:, 1], vec[:, 0]), math.pi / 2) * 4
    else:
        ang = np.zeros(len(arr))
        for i, g in enumerate(mrr):
            rc = np.asarray(g.exterior.coords)[:2]
            d = rc[1] - rc[0]
            ang[i] = math.atan2(d[1], d[0])
        ang4 = np.mod(ang, math.pi / 2) * 4
    return arr, areas, centroids, ang4


def polygonal_geoms_from_geojson(path: Path, predicate=None):
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        if predicate is not None and not predicate(props):
            continue
        g = shape(feat["geometry"])
        g = make_polygonal(g)
        if g is not None:
            out.append(g)
    return out


def parse_width(tags):
    val = tags.get("width")
    if val is None:
        return None
    m = re.match(r"^\s*(\d+(?:[.,]\d+)?)", str(val))
    if not m:
        return None
    try:
        w = float(m.group(1).replace(",", "."))
    except ValueError:
        return None
    return w if 0.5 <= w <= 30.0 else None


def build_exclusions(workdir: Path, bbox, hitos_path: Path | None):
    box_ll = shapely.box(*bbox)
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    counts = Counter()
    raw_polys = defaultdict(list)
    roads_utm = []

    def add_lonlat(g, cat):
        g = make_polygonal(g)
        if g is None:
            return
        if not g.intersects(box_ll):
            return
        raw_polys[cat].append(g)
        counts[cat] += 1

    # Roads: OSM highway geometry buffered by its asphalt width plus a 0.7 m pavement.
    hw_elements = load_overpass_elements(workdir / "osm_highways.json")
    lines, widths = [], []

    for el in hw_elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        cls = tags.get("highway")
        if cls not in ASPHALT_WIDTH_M:
            continue
        geom = el.get("geometry") or []
        if len(geom) < 2:
            continue
        pts = [(p["lon"], p["lat"]) for p in geom if "lon" in p and "lat" in p]
        if len(pts) < 2:
            continue
        line = LineString(pts)
        if line.is_empty or line.length <= 0 or not line.is_valid:
            continue
        lines.append(line)
        width = max(ASPHALT_WIDTH_M[cls], parse_width(tags) or 0.0)
        widths.append(width / 2.0 + SIDEWALK_M + ROAD_MARGIN_M)
    if lines:
        line_arr = to_utm_array(np.array(lines, dtype=object), to_utm)
        buf = shapely.buffer(line_arr, np.array(widths), cap_style=2, join_style=1, quad_segs=2)
        roads_utm = [make_polygonal(g) for g in buf]
        roads_utm = [g for g in roads_utm if g is not None]
        counts["roads"] = len(roads_utm)

    # Parks and plazas from OSM leisure=park ways (also used by the parks layer).
    for el in load_overpass_elements(workdir / "osm_parks_reloj.json"):
        tags = el.get("tags") or {}
        if el.get("type") == "way" and tags.get("leisure") == "park":
            g = way_polygon(el)
            if g is not None:
                add_lonlat(g, "parks_osm")

    # Overture land use: green, sports/recreation, plazas, cemeteries and reserves.
    for feat in load_json_gz(workdir / "overture_land_use_bbox.json.gz"):
        props = feat.get("props") or {}
        if props.get("subtype") in EXCLUDED_LAND_USE:
            add_lonlat(shape(feat["geometry"]), "parks_overture")

    # Derived green and ground layers (versioned in pipeline/data).
    for g in polygonal_geoms_from_geojson(PROJECT_ROOT / "pipeline" / "data" / "verde.geojson"):
        add_lonlat(g, "verde")
    for g in polygonal_geoms_from_geojson(
        PROJECT_ROOT / "pipeline" / "data" / "suelos.geojson",
        lambda p: p.get("kind") in EXCLUDED_SUELOS,
    ):
        add_lonlat(g, "suelos")
    for g in polygonal_geoms_from_geojson(PROJECT_ROOT / "public" / "data" / "plaza.geojson"):
        add_lonlat(g, "plaza")

    # Extra OSM polygons present in osm_lugares.json.
    for el in load_overpass_elements(PROJECT_ROOT / "pipeline" / "source" / "osm_lugares.json"):
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        if (
            tags.get("leisure") in EXCLUDED_OSM_LEISURE
            or tags.get("natural") in EXCLUDED_OSM_NATURAL
            or tags.get("landuse") in EXCLUDED_OSM_LANDUSE
            or tags.get("amenity") == "fountain"
        ):
            g = way_polygon(el)
            if g is not None:
                add_lonlat(g, "osm_lugares")

    # Landmark footprints.
    if hitos_path and hitos_path.exists():
        data = json.loads(hitos_path.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            add_lonlat(shape(feat["geometry"]), "hitos")

    geoms = list(roads_utm)
    for cat, lst in raw_polys.items():
        arr = np.array(lst, dtype=object)
        utm = to_utm_array(arr, to_utm)
        for g in utm:
            g = make_polygonal(g)
            if g is not None:
                geoms.append(g)
    return geoms, counts


def erode3(mask: np.ndarray) -> np.ndarray:
    p = np.pad(mask, 1, constant_values=False)
    out = p[1:-1, 1:-1].copy()
    h, w = mask.shape
    for dy in range(3):
        for dx in range(3):
            out &= p[dy : dy + h, dx : dx + w]
    return out


def dilate3(mask: np.ndarray) -> np.ndarray:
    p = np.pad(mask, 1, constant_values=False)
    out = np.zeros_like(mask)
    h, w = mask.shape
    for dy in range(3):
        for dx in range(3):
            out |= p[dy : dy + h, dx : dx + w]
    return out


def upsample(a: np.ndarray, f: int = 3) -> np.ndarray:
    rh, cw = a.shape
    ys = (np.arange(rh * f) + 0.5) / f - 0.5
    xs = (np.arange(cw * f) + 0.5) / f - 0.5
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    fy = (ys - y0).astype(np.float32)
    fx = (xs - x0).astype(np.float32)
    y0c = np.clip(y0, 0, rh - 1)
    y1c = np.clip(y0 + 1, 0, rh - 1)
    x0c = np.clip(x0, 0, cw - 1)
    x1c = np.clip(x0 + 1, 0, cw - 1)
    aa = a[y0c][:, x0c]
    bb = a[y0c][:, x1c]
    cc = a[y1c][:, x0c]
    dd = a[y1c][:, x1c]
    fy2 = fy[:, None]
    fx2 = fx[None, :]
    return (aa * (1 - fy2) * (1 - fx2) + bb * (1 - fy2) * fx2 + cc * fy2 * (1 - fx2) + dd * fy2 * fx2)


def otsu_threshold(values: np.ndarray):
    if len(values) < 8:
        return None
    lo, hi = float(values.min()), float(values.max())
    if hi - lo < SPLIT_SEPARATION_M:
        return None
    bins = np.arange(lo, hi + 0.25, 0.25)
    if len(bins) < 3:
        return None
    hist, edges = np.histogram(values, bins=bins)
    w = hist / hist.sum()
    centers = (edges[:-1] + edges[1:]) / 2.0
    cum_w = np.cumsum(w)
    cum_m = np.cumsum(hist * centers)
    total_n = hist.sum()
    total_m = cum_m[-1]
    w0 = cum_w
    w1 = 1.0 - w0
    n0 = np.cumsum(hist)
    n1 = total_n - n0
    m0 = cum_m / np.maximum(n0, 1)
    m1 = (total_m - cum_m) / np.maximum(n1, 1)
    var = w0 * w1 * (m0 - m1) ** 2
    var[(n0 == 0) | (n1 == 0)] = -1.0
    k = int(np.argmax(var))
    if var[k] <= 0:
        return None
    return float(edges[k + 1]), float(m0[k]), float(m1[k])


def split_height_masks(mask: np.ndarray, Hcrop: np.ndarray, depth: int = 0) -> list[np.ndarray]:
    area = float(mask.sum()) * 2.25
    if area < SPLIT_MIN_AREA_M2 or depth >= SPLIT_MAX_DEPTH:
        return [mask]
    inner = erode3(erode3(mask))
    if inner.sum() < 8:
        return [mask]
    vals = Hcrop[inner]
    vals = vals[vals >= MIN_HEIGHT_M]
    res = otsu_threshold(vals)
    if res is None:
        return [mask]
    threshold, low_mean, high_mean = res
    if high_mean - low_mean < SPLIT_SEPARATION_M:
        return [mask]
    labels = np.full(mask.shape, -1, dtype=np.int8)
    labels[inner] = (Hcrop[inner] >= threshold).astype(np.int8)
    for _ in range(8):
        unlabeled = mask & (labels < 0)
        if not unlabeled.any():
            break
        updated = labels.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            shifted = np.roll(np.roll(labels, dy, 0), dx, 1)
            take = (updated < 0) & unlabeled & (shifted >= 0)
            updated[take] = shifted[take]
        labels = updated
    labels[mask & (labels < 0)] = 0
    low = mask & (labels == 0)
    high = mask & (labels == 1)
    if low.sum() * 2.25 < SPLIT_MIN_PART_M2 or high.sum() * 2.25 < SPLIT_MIN_PART_M2:
        return [mask]
    if not erode3(erode3(low)).any() or not erode3(erode3(high)).any():
        return [mask]
    return split_height_masks(low, Hcrop, depth + 1) + split_height_masks(high, Hcrop, depth + 1)


def ortho_ring(pts: np.ndarray):
    pts = np.asarray(pts)
    if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    if len(pts) < 4:
        return None
    nxt = np.roll(pts, -1, axis=0)
    d = nxt - pts
    ln = np.hypot(d[:, 0], d[:, 1])
    keep = ln > 1e-6
    pts, nxt, d, ln = pts[keep], nxt[keep], d[keep], ln[keep]
    if len(pts) < 3:
        return None
    cls = (np.abs(d[:, 0]) >= np.abs(d[:, 1])).astype(int)
    line_coord = np.where(cls == 1, (pts[:, 1] + nxt[:, 1]) / 2, (pts[:, 0] + nxt[:, 0]) / 2)
    edges = [[int(cls[i]), float(line_coord[i] * ln[i]), float(ln[i])] for i in range(len(cls))]

    def merge_pass(edges):
        out = [edges[0]]
        for e in edges[1:]:
            if out[-1][0] == e[0]:
                out[-1][1] += e[1]
                out[-1][2] += e[2]
            else:
                out.append(e)
        if len(out) > 1 and out[-1][0] == out[0][0]:
            out[0][1] += out[-1][1]
            out[0][2] += out[-1][2]
            out.pop()
        return out

    prev = -1
    while len(edges) > 4:
        edges = merge_pass(edges)
        if len(edges) == prev:
            break
        prev = len(edges)
    if len(edges) < 4:
        return None
    lines = [(e[0], e[1] / e[2]) for e in edges]
    if any(lines[i][0] == lines[(i + 1) % len(lines)][0] for i in range(len(lines))):
        return None
    out = []
    m = len(lines)
    for i in range(m):
        c_prev, v_prev = lines[(i - 1) % m]
        c_i, v_i = lines[i]
        if c_prev == 1 and c_i == 0:
            out.append((v_i, v_prev))
        elif c_prev == 0 and c_i == 1:
            out.append((v_prev, v_i))
        else:
            return None
    return np.array(out)


def clean_rect_ring(pts: np.ndarray, min_edge: float = 1.8):
    """Collapse very short rectilinear steps (pixel noise) while keeping the polygon valid."""
    pts = np.asarray(pts)
    if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    area_prev = abs(Polygon(pts).area)
    for _ in range(200):
        n = len(pts)
        if n <= 4:
            break
        nxt = np.roll(pts, -1, axis=0)
        d = nxt - pts
        ln = np.hypot(d[:, 0], d[:, 1])
        k = int(np.argmin(ln))
        if ln[k] >= min_edge:
            break
        edges = []
        for i in range(n):
            a, b = pts[i], nxt[i]
            if abs(d[i, 0]) >= abs(d[i, 1]):
                edges.append([1, float((a[1] + b[1]) / 2)])
            else:
                edges.append([0, float((a[0] + b[0]) / 2)])
        a_i, b_i = (k - 1) % n, (k + 1) % n
        if edges[a_i][0] != edges[b_i][0] or edges[a_i][0] == edges[k][0]:
            break
        merged_coord = (ln[a_i] * edges[a_i][1] + ln[b_i] * edges[b_i][1]) / max(ln[a_i] + ln[b_i], 1e-9)
        new_edges = []
        start = (b_i + 1) % n
        for step in range(n):
            idx = (start + step) % n
            if idx in (a_i, k, b_i):
                continue
            new_edges.append(edges[idx])
        new_edges.append([edges[a_i][0], merged_coord])
        lines = [(c, v) for c, v in new_edges]
        m = len(lines)
        verts = []
        for i in range(m):
            c_prev, v_prev = lines[(i - 1) % m]
            c_i, v_i = lines[i]
            if c_prev == 1 and c_i == 0:
                verts.append((v_i, v_prev))
            elif c_prev == 0 and c_i == 1:
                verts.append((v_prev, v_i))
            else:
                verts = None
                break
        if not verts:
            break
        cand = Polygon(np.array(verts))
        if not cand.is_valid or cand.area <= 0:
            break
        area_new = abs(cand.area)
        if abs(area_new - area_prev) > max(4.0, 0.15 * area_prev):
            break
        pts = np.array(verts)
        area_prev = area_new
    return pts


def ortho_polygon(pg: Polygon, theta: float):
    p2 = pg
    if CLOSE_RADIUS_M > 0:
        p2 = p2.buffer(CLOSE_RADIUS_M, join_style=2).buffer(-CLOSE_RADIUS_M, join_style=2)
    p2 = p2.buffer(-OPEN_RADIUS_M, join_style=2).buffer(OPEN_RADIUS_M, join_style=2)
    if p2.is_empty:
        return []
    polys = list(p2.geoms) if p2.geom_type == "MultiPolygon" else [p2]
    out = []
    ct, stn = math.cos(theta), math.sin(theta)
    for pp in polys:
        if pp.geom_type != "Polygon" or pp.area < MIN_CORE_COMPONENT_M2:
            continue
        pp = pp.simplify(SHAPE_TOLERANCE_M, preserve_topology=True)
        if pp.is_empty or pp.geom_type != "Polygon":
            continue
        c = pp.centroid

        def rot(coords):
            a = np.asarray(coords)[:, :2]
            x, y = a[:, 0] - c.x, a[:, 1] - c.y
            return np.column_stack([x * ct + y * stn, -x * stn + y * ct])

        def unrot(a):
            x = a[:, 0] * ct - a[:, 1] * stn + c.x
            y = a[:, 0] * stn + a[:, 1] * ct + c.y
            return np.column_stack([x, y])

        ex = ortho_ring(rot(pp.exterior.coords))
        if ex is None or len(ex) < 4:
            continue
        ex = clean_rect_ring(ex)
        outer = Polygon(unrot(ex))
        if not outer.is_valid:
            outer = make_polygonal(outer)
            if outer is None:
                continue
            if outer.geom_type == "MultiPolygon":
                outer = max(outer.geoms, key=lambda g: g.area)
        holes = []
        for ring in pp.interiors:
            hr = ortho_ring(rot(ring.coords))
            if hr is None or len(hr) < 4:
                continue
            hr = clean_rect_ring(hr)
            hp = Polygon(unrot(hr))
            if not hp.is_valid:
                hp = make_polygonal(hp)
                if hp is None or hp.geom_type != "Polygon":
                    continue
            if hp.area >= MIN_HOLE_M2:
                holes.append(hp)
        if holes:
            outer = outer.difference(shapely.union_all(np.array(holes, dtype=object)))
            if outer.is_empty:
                continue
            parts = list(outer.geoms) if outer.geom_type == "MultiPolygon" else [outer]
        else:
            parts = [outer]
        for q in parts:
            if q.geom_type == "Polygon" and q.area >= MIN_CORE_COMPONENT_M2:
                out.append(q)
    return out


def min_width_m(poly: Polygon) -> float:
    rect = poly.minimum_rotated_rectangle
    coords = np.asarray(rect.exterior.coords)
    e0 = coords[1] - coords[0]
    e1 = coords[2] - coords[1]
    return float(min(np.hypot(e0[0], e0[1]), np.hypot(e1[0], e1[1])))


def valid_footprint(poly, min_area=MIN_AREA_M2, min_width=MIN_WIDTH_M):
    if poly is None or poly.is_empty or poly.geom_type != "Polygon":
        return False
    if not poly.is_valid:
        return False
    return poly.area >= min_area and min_width_m(poly) >= min_width


def local_orientation(p, tree, centroids, areas, ang4):
    c = p.representative_point()
    radius = 100.0
    q = shapely.box(c.x - radius, c.y - radius, c.x + radius, c.y + radius)
    idx = tree.query(q, predicate="intersects")
    if len(idx) == 0:
        return None
    d = np.hypot(centroids[idx, 0] - c.x, centroids[idx, 1] - c.y)
    wgt = areas[idx] * np.exp(-d / 60.0)
    z = np.sum(wgt * np.exp(1j * ang4[idx]))
    if abs(z) < 1e-9:
        return None
    return float((np.angle(z) / 4.0) % (math.pi / 2))


def component_orientation(p, tree, centroids, areas, ang4):
    theta = local_orientation(p, tree, centroids, areas, ang4)
    if theta is not None:
        return theta
    rect = p.minimum_rotated_rectangle
    rc = np.asarray(rect.exterior.coords)[:2]
    d = rc[1] - rc[0]
    return float(math.atan2(d[1], d[0]) % (math.pi / 2))


def extract_candidates(
    H, presence, existing_arr, existing_tree, areas, centroids, ang4,
    excl_geoms, tr,
):
    M = rasterize(((g, 1) for g in shapely.buffer(existing_arr, EXISTING_CLEARANCE_M, quad_segs=4)),
                  out_shape=H.shape, transform=tr, dtype="uint8")
    excl_mask = rasterize(((g, 1) for g in excl_geoms), out_shape=H.shape, transform=tr, dtype="uint8")
    mask = (H >= MIN_HEIGHT_M) & (M == 0) & (presence >= MIN_PRESENCE) & (excl_mask == 0)
    m_open = dilate3(erode3(mask))
    del M, excl_mask

    comps = []
    for g, v in shapes(m_open.astype("uint8"), mask=m_open, transform=tr):
        if not v:
            continue
        p = shape(g)
        if p.area >= MIN_CORE_COMPONENT_M2:
            comps.append(p)
    comps.sort(key=lambda p: (-p.area, p.bounds[0], p.bounds[1]))
    print(f"components: {len(comps)} ({sum(p.area for p in comps) / 1e4:.2f} ha)", flush=True)

    out_parts = []
    split_components = 0
    for p in comps:
        theta = component_orientation(p, existing_tree, centroids, areas, ang4)
        minx, miny, maxx, maxy = p.bounds
        margin = 5.0
        c0, r0 = (int(v) for v in ~tr * (minx - margin, maxy + margin))
        c1, r1 = (int(v) + 1 for v in ~tr * (maxx + margin, miny - margin))
        c0, r0 = max(c0, 0), max(r0, 0)
        c1, r1 = min(H.shape[1], c1), min(H.shape[0], r1)
        if c1 <= c0 or r1 <= r0:
            continue
        tr_crop = tr * Affine.translation(c0, r0)
        comp_mask = rasterize(((p, 1),), out_shape=(r1 - r0, c1 - c0), transform=tr_crop, dtype="uint8") > 0
        if not comp_mask.any():
            continue
        Hcrop = H[r0:r1, c0:c1]
        parts = split_height_masks(comp_mask, Hcrop)
        if len(parts) == 1:
            parts = [comp_mask]
        else:
            split_components += 1
        Hu = upsample(Hcrop, 3)
        Pu = upsample(presence[r0:r1, c0:c1], 3)
        criteria = (Hu >= MIN_HEIGHT_M) & (Pu >= MIN_PRESENCE)
        for part in parts:
            ind_up = upsample(part.astype(np.float32), 3)
            local = criteria & (ind_up >= 0.5)
            if local.sum() * 0.25 < MIN_CORE_COMPONENT_M2:
                continue
            for g, v in shapes(local.astype("uint8"), mask=local, transform=tr_crop * Affine.scale(1 / 3, 1 / 3)):
                if not v:
                    continue
                pg = shape(g)
                if pg.area < MIN_CORE_COMPONENT_M2:
                    continue
                for q in ortho_polygon(pg, theta):
                    if q.area >= MIN_CORE_COMPONENT_M2:
                        out_parts.append(q)
    print(f"split components: {split_components}; raw cleaned parts: {len(out_parts)} ({sum(p.area for p in out_parts) / 1e4:.2f} ha)", flush=True)
    return out_parts


def measure_height(q, H, google_height, tr):
    minx, miny, maxx, maxy = q.bounds
    c0, r0 = (int(v) for v in ~tr * (minx, maxy))
    c1, r1 = (int(v) + 1 for v in ~tr * (maxx, miny))
    c0, r0 = max(c0, 0), max(r0, 0)
    c1, r1 = min(H.shape[1], c1), min(H.shape[0], r1)
    if c1 <= c0 or r1 <= r0:
        return None
    window = tr * Affine.translation(c0, r0)
    inside = rasterize(((q, 1),), out_shape=(r1 - r0, c1 - c0), transform=window, dtype="uint8") > 0
    if not inside.any():
        inside = rasterize(((q, 1),), out_shape=(r1 - r0, c1 - c0), transform=window, dtype="uint8", all_touched=True) > 0
    vals = H[r0:r1, c0:c1][inside]
    if not len(vals):
        return None
    i75 = float(np.percentile(vals, 75))
    gvals = google_height[r0:r1, c0:c1][inside]
    return i75, float(np.median(gvals))


def resolve_footprints(parts, to_utm, existing_arr, existing_tree, excl_geoms, excl_tree, bbox):
    box_ll = shapely.box(*bbox)
    bbox_utm = shapely.transform(box_ll, lambda c: np.column_stack(to_utm.transform(c[:, 0], c[:, 1])))
    parts = [p for p in parts if p.intersects(bbox_utm)]
    parts.sort(key=lambda p: (-p.area, round(p.centroid.x, 2), round(p.centroid.y, 2)))

    grid = defaultdict(list)
    accepted = []
    excl_geoms_arr = np.array(excl_geoms, dtype=object) if excl_geoms else np.array([], dtype=object)

    def cells_of(bounds, cell=50.0):
        x0, y0, x1, y1 = bounds
        for ix in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for iy in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                yield (ix, iy)

    def add_accepted(q):
        idx = len(accepted)
        accepted.append(q)
        for c in cells_of(q.bounds):
            grid[c].append(idx)

    dropped_existing = 0
    dropped_exh = 0
    dropped_overlap = 0
    for poly in parts:
        # Existing Overture footprints: only overlap must be removed (already 2 m clear in the mask).
        idx = existing_tree.query(poly, predicate="intersects")
        if len(idx):
            cut = poly.difference(shapely.union_all(shapely.buffer(existing_arr[idx], 0.05)))
            if cut.is_empty:
                dropped_existing += 1
                continue
            poly = cut
        if excl_tree is not None:
            idx = excl_tree.query(poly, predicate="intersects")
            if len(idx):
                cut = poly.difference(shapely.union_all(shapely.buffer(excl_geoms_arr[idx], 0.05)))
                if cut.is_empty:
                    dropped_exh += 1
                    continue
                poly = cut
        pieces = list(poly.geoms) if poly.geom_type == "MultiPolygon" else [poly]
        for piece in pieces:
            if not valid_footprint(piece):
                continue
            nearby = set()
            for c in cells_of(piece.bounds):
                nearby.update(grid.get(c, ()))
            if nearby:
                nearby_geoms = shapely.buffer(np.array([accepted[i] for i in sorted(nearby)], dtype=object), 0.05)
                cut = piece.difference(shapely.union_all(nearby_geoms))
                if cut.is_empty:
                    dropped_overlap += 1
                    continue
                pieces2 = list(cut.geoms) if cut.geom_type == "MultiPolygon" else [cut]
            else:
                pieces2 = [piece]
            for q in pieces2:
                if q.geom_type != "Polygon":
                    continue
                if not valid_footprint(q):
                    continue
                if not q.intersects(bbox_utm):
                    continue
                add_accepted(q)

    print(f"accepted footprints: {len(accepted)}, dropped existing/excl/overlap: {dropped_existing}/{dropped_exh}/{dropped_overlap}", flush=True)
    return accepted


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bbox", default=DEFAULT_BBOX)
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--hitos", type=Path, default=None)
    args = ap.parse_args()

    bbox = [float(v) for v in args.bbox.split(",")]
    west, south, east, north = bbox
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    inv = Transformer.from_crs(UTM, 4326, always_xy=True)
    xs, ys = to_utm.transform([west, west, east, east], [south, north, south, north])
    bounds = (min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60)

    H, tr = inegi_height(args.workdir, bounds)
    google_height, presence = google_bands(args.workdir, tr, H.shape)
    print(f"rasters: {H.shape}, roof cells >= {MIN_HEIGHT_M} m: {int((H >= MIN_HEIGHT_M).sum())}", flush=True)

    existing_arr, areas, centroids, ang4 = load_existing(args.workdir, bbox)
    existing_tree = STRtree(existing_arr)
    hitos_path = args.hitos if args.hitos is not None else args.workdir.parent / "huellas_hitos.geojson"
    excl_geoms, excl_counts = build_exclusions(args.workdir, bbox, hitos_path)
    excl_geoms_arr = np.array(excl_geoms, dtype=object) if excl_geoms else np.array([], dtype=object)
    excl_tree = STRtree(excl_geoms_arr) if len(excl_geoms_arr) else None
    print(f"existing footprints: {len(existing_arr)}; exclusions: {dict(excl_counts)}", flush=True)

    parts = extract_candidates(
        H, presence, existing_arr, existing_tree, areas, centroids, ang4, excl_geoms, tr,
    )
    accepted = resolve_footprints(
        parts, to_utm, existing_arr, existing_tree, excl_geoms, excl_tree, bbox,
    )

    # Stable order, lon/lat coordinates rounded to 7 decimals (like the Overture cache), and INEGI
    # p75 height measured on the final rounded footprint with the same 0.5 m rounding as build_heights.py.
    accepted.sort(key=lambda q: (round(q.centroid.x, 2), round(q.centroid.y, 2), -q.area))
    features = []
    out = []
    for q in accepted:
        lonlat = shapely.transform(q, lambda c: np.column_stack(inv.transform(c[:, 0], c[:, 1])))
        lonlat = shapely.set_coordinates(lonlat, np.round(shapely.get_coordinates(lonlat), 7))
        if not lonlat.is_valid:
            lonlat = make_polygonal(lonlat)
            if lonlat is None or lonlat.geom_type != "Polygon":
                continue
        q_utm = shapely.transform(lonlat, lambda c: np.column_stack(to_utm.transform(c[:, 0], c[:, 1])))
        if not valid_footprint(q_utm):
            continue
        if excl_tree is not None:
            ex_idx = excl_tree.query(q_utm, predicate="intersects")
            if len(ex_idx) and q_utm.intersection(shapely.union_all(excl_geoms_arr[ex_idx])).area > 0:
                continue
        measured = measure_height(q_utm, H, google_height, tr)
        if measured is None:
            continue
        i75, g50 = measured
        if i75 < MIN_HEIGHT_M:
            continue
        # Same tree test as build_heights.py: INEGI far above Google on a small footprint.
        if g50 < MIN_HEIGHT_M or (q_utm.area < 300.0 and i75 - g50 > 5.0):
            continue
        h = round(i75 / HEIGHT_STEP_M) * HEIGHT_STEP_M
        out.append((q_utm, float(h)))
        features.append({
            "geometry": mapping(lonlat),
            "props": {
                "id": f"inegi-{len(features) + 1:05d}",
                "h": float(h),
                "source": "inegi",
                "source_datasets": ["INEGI+Google"],
            },
        })
    print(f"footprints with INEGI height and Google check: {len(features)}", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(features, separators=(",", ":")).encode("utf-8")
    with gzip.GzipFile(args.out, "wb", mtime=0) as f:
        f.write(payload)
    hs = np.array([f["props"]["h"] for f in features])
    print(json.dumps({
        "footprints": len(features),
        "area_ha": round(sum(q.area for q, _ in out) / 1e4, 2),
        "height_p5_50_95_99": [round(float(v), 2) for v in np.percentile(hs, [5, 50, 95, 99])] if len(hs) else [],
        "height_max": float(hs.max()) if len(hs) else None,
        "gzip_bytes": args.out.stat().st_size,
    }), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
