#!/usr/bin/env python3
"""Extract real OSM road centre lines and BinniBus routes for public/data/vida/.

Roads come from public/data/city.pmtiles (z16, layer `roads`): tile-clipped pieces of the
same OSM way (`id` + `class`) are stitched without inventing geometry and simplified to
~0.85 m in local ground metres. BinniBus routes come from pipeline/source/osm_rutas.json
(OSM route relations with network=BinniBus) and are matched to those road lines by distance
and heading (the tile feature id is not the OSM way id).

Output schema (consumed by src/trafficMath.ts):
  zonas.json, read first:
  {
    "origin": [lng, lat],   // local metric origin (Web Mercator ground metres)
    "unit": 0.2,            // metres per integer coordinate unit
    "classes": [str, ...],  // OSM highway class lookup table
    "routes": [[ref, short_name, colour], ...],  // BinniBus table, only here
    "zoneM": 1250,          // side of each zone; zone 0_0 is centred on origin
    "zones": ["0_0", ...]   // existing files
  }
  {zx}_{zy}.json, one per zone, with every road that touches it (a road can be in several):
  {
    "ids": [int, ...],      // stable road number, to join zones without repeating roads
    "roads": [
      // [class_index, [x0, y0, dx1, dy1, ...], width_dm_if_narrow?, [route_index, ...]?]
      [0, [12345, -6789, 3, 12, -2, 9], 35, [4, 17]]
    ]
  }
  Coordinates are integers in `unit` metres relative to local metres of `origin`; first point
  is absolute (x0, y0), subsequent pairs are deltas from the previous point. Route indices
  point into zonas.json`s routes table and are absent on streets without a BinniBus route.

Run:
  python3 -B pipeline/build_traffic.py
"""
from __future__ import annotations

import gzip
import json
import math
import re
from pathlib import Path

import mapbox_vector_tile as mvt
import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, box
from shapely.strtree import STRtree
from pmtiles.reader import MmapSource, Reader

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
ORIGIN_LNG, ORIGIN_LAT = CIUDAD["origenes"]["trafico"]
DEFAULT_PMTILES = PROJECT_ROOT / "public" / "data" / "city.pmtiles"
DEFAULT_RUTAS = PROJECT_ROOT / "pipeline" / "source" / "osm_rutas.json"
OUT_DIR = PROJECT_ROOT / "public" / "data" / "vida"

ZOOM = 16
MVT_EXTENT = 4096
SIMPLIFY_TOLERANCE_M = 0.85
UNIT_M = 0.2
JOIN_ENDS_M = 0.6
MAX_GZIP_BYTES = 400 * 1024
MAX_ZONE_GZIP_BYTES = 16 * 1024
# El radio de carga (ZONE_LOAD_RADIUS_M en src/trafficMath.ts) cabe en media zona: la vista inicial baja un solo archivo.
ZONE_M = 1250
MIN_PART_LENGTH_M = 6.0
MAX_SOURCE_DEVIATION_M = 1.25
# Solo las clases que circulan en la simulación (VEHICLE_CLASSES en src/trafficMath.ts).
VEHICLE_CLASSES = {"trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link", "residential", "unclassified", "living_street", "service", "busway", "road"}
# La geometría de z16 mueve el eje hasta 3.5 m entre fachadas y lo simplifica a 0.85 m;
# 4 m cubre esa diferencia y el rumbo (25°) descarta calles cruzadas o paralelas lejanas.
ROUTE_MATCH_DIST_M = 4.0
ROUTE_MATCH_ANGLE_DEG = 25.0
ROUTE_MATCH_MIN_FRAC = 0.5
ROUTE_MATCH_SAMPLE_M = 4.0
ROUTE_NAME_RE = re.compile(r"^Bus\s+((?:RA|RC|RT)-\d+)\b")

EARTH_CIRCUMFERENCE = 2.0 * math.pi * 6378137.0


def lng_lat_to_local_meters(lng: float, lat: float) -> tuple[float, float]:
    """Exact local ground metres (east, north) relative to ORIGIN (matches TS)."""
    lat0 = math.radians(ORIGIN_LAT)
    s = 1.0 / (EARTH_CIRCUMFERENCE * math.cos(lat0))
    x0 = (ORIGIN_LNG + 180.0) / 360.0
    y0 = (1.0 - math.asinh(math.tan(lat0)) / math.pi) / 2.0
    cl = max(-85.05112878, min(85.05112878, lat))
    lat_rad = math.radians(cl)
    x = (lng + 180.0) / 360.0
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0
    return ((x - x0) / s, -(y - y0) / s)


def tile_pix_to_local(px: float, py: float, tx: int, ty: int) -> tuple[float, float]:
    """Convert MVT pixel coords (y down) inside z16 tile (tx, ty) to local ground metres."""
    world_size = float(MVT_EXTENT * (1 << ZOOM))
    gx = tx * MVT_EXTENT + px
    gy = ty * MVT_EXTENT + py
    lng = (gx / world_size) * 360.0 - 180.0
    ny = gy / world_size
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * ny))))
    return lng_lat_to_local_meters(lng, lat)


def clean_ring_points(coords) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for x, y in coords:
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        if out and math.hypot(out[-1][0] - x, out[-1][1] - y) < 0.05:
            continue
        out.append((float(x), float(y)))
    return out


def iter_line_geoms(geom):
    if geom is None or geom.is_empty:
        return
    if isinstance(geom, LineString):
        yield geom
    elif isinstance(geom, MultiLineString):
        for g in geom.geoms:
            if isinstance(g, LineString) and not g.is_empty:
                yield g


def join_ends(lines: list[LineString]) -> list[LineString]:
    """Give piece ends closer than JOIN_ENDS_M exactly the same coordinates."""
    ends: list[tuple[float, float]] = []

    def shared(point):
        for end in ends:
            if math.hypot(end[0] - point[0], end[1] - point[1]) < JOIN_ENDS_M:
                return end
        ends.append(point)
        return point

    out = []
    for line in lines:
        pts = list(line.coords)
        pts[0], pts[-1] = shared(pts[0]), shared(pts[-1])
        if len(pts) > 2 or pts[0] != pts[-1]:
            out.append(LineString(pts))
    return out


def narrow_width(gaps: list[tuple[float, float]], total_m: float) -> float | None:
    """Narrowest asphalt width that covers at least 10% of a way, or None if it is never tight."""
    covered = 0.0
    for width, length in sorted(gaps):
        covered += length
        if covered >= 0.1 * total_m:
            return width
    return None


def load_stitched_lines(pmtiles_path: Path):
    groups: dict[tuple[int, str], dict] = {}
    raw_pieces = 0
    decoded_road_features = 0

    with pmtiles_path.open("rb") as fh:
        reader = Reader(MmapSource(fh))
        meta = reader.metadata()
        west, south, east, north = [float(v) for v in meta["bounds"].split(",")]
        n_world = float(MVT_EXTENT * (1 << ZOOM))

        def lon_to_tile_x(lon: float) -> int:
            return int(((lon + 180.0) / 360.0) * n_world // MVT_EXTENT)

        def lat_to_tile_y(lat: float) -> int:
            s = math.sin(math.radians(lat))
            return int(((0.5 - math.log((1.0 + s) / (1.0 - s)) / (4.0 * math.pi)) * n_world) // MVT_EXTENT)

        x0, x1 = lon_to_tile_x(west), lon_to_tile_x(east)
        y0, y1 = lat_to_tile_y(north), lat_to_tile_y(south)

        tiles_read = 0
        for tx in range(x0, x1 + 1):
            for ty in range(y0, y1 + 1):
                try:
                    blob = reader.get(ZOOM, tx, ty)
                except Exception:
                    blob = None
                if not blob:
                    continue
                if blob[:2] == b"\x1f\x8b":
                    blob = gzip.decompress(blob)
                tile = mvt.decode(blob, default_options={"y_coord_down": True})
                layer = tile.get("roads")
                if not layer:
                    continue
                tiles_read += 1
                for feat in layer.get("features", []):
                    decoded_road_features += 1
                    props = feat.get("properties") or {}
                    cls = str(props.get("class") or "unclassified")
                    fid = feat.get("id")
                    geom = feat.get("geometry")
                    gtype = geom.get("type") if geom else None
                    raw_coords = []
                    if gtype == "LineString":
                        raw_coords = [geom["coordinates"]]
                    elif gtype == "MultiLineString":
                        raw_coords = geom["coordinates"]
                    else:
                        continue

                    # Without the tile buffer: the overlap between neighbours differs by centimetres and
                    # used to come out of the merge as a street that doubles back on itself.
                    clipped = shapely.clip_by_rect(MultiLineString(raw_coords), 0, 0, MVT_EXTENT, MVT_EXTENT)
                    for part in iter_line_geoms(clipped):
                        local_pts = clean_ring_points(
                            tile_pix_to_local(px, py, tx, ty) for px, py in part.coords
                        )
                        if len(local_pts) < 2:
                            continue
                        line = LineString(local_pts)
                        raw_pieces += 1
                        key = (int(fid) if fid is not None else -raw_pieces, cls)
                        entry = groups.get(key)
                        if entry is None:
                            entry = {"lines": [], "cls": cls, "gaps": []}
                            groups[key] = entry
                        entry["lines"].append(line)
                        if props.get("w") is not None:
                            entry["gaps"].append((float(props["w"]), line.length))

    # Stitch pieces of each OSM way: ends that meet at a tile edge are made identical and
    # linemerge joins contiguous degree-2 chains into full centre-line runs.
    stitched: list[tuple[str, LineString, float | None]] = []
    for (fid, cls), entry in sorted(groups.items(), key=lambda kv: kv[0]):
        union = shapely.union_all(np.array(join_ends(entry["lines"]), dtype=object))
        merged = shapely.line_merge(union)
        width = narrow_width(entry["gaps"], sum(l.length for l in entry["lines"]))
        for line in iter_line_geoms(merged):
            if line.length < MIN_PART_LENGTH_M:
                continue
            pts = clean_ring_points(list(line.coords))
            if len(pts) < 2:
                continue
            simp = LineString(pts).simplify(SIMPLIFY_TOLERANCE_M, preserve_topology=False)
            spts = clean_ring_points(list(simp.coords))
            if len(spts) < 2:
                continue
            stitched.append((cls, LineString(spts), width))

    stats = {
        "bounds": [west, south, east, north],
        "z16_tiles_with_roads": tiles_read,
        "decoded_road_features": decoded_road_features,
        "raw_line_pieces": raw_pieces,
        "unique_way_groups": len(groups),
        "stitched_lines": len(stitched),
    }
    source_union = shapely.union_all(np.array([line for _, line, _ in stitched], dtype=object))
    # For verification compare against pre-simplification stitched geometry too.
    pre_simplified_union = shapely.union_all(
        np.array([g for _, lines in groups.items() for g in lines["lines"]], dtype=object)
    )
    return stitched, stats, source_union, pre_simplified_union


def load_binnibus_routes(rutas_path: Path = DEFAULT_RUTAS):
    """Read OSM route relations with network=BinniBus and return table + unique way lines."""
    data = json.loads(rutas_path.read_text(encoding="utf-8"))
    relations = sorted(
        (
            el
            for el in data.get("elements", [])
            if el.get("type") == "relation" and (el.get("tags") or {}).get("network") == "BinniBus"
        ),
        key=lambda el: el["id"],
    )
    by_code: dict[str, dict] = {}
    mismatches = []
    for rel in relations:
        tags = rel.get("tags") or {}
        ref, name, colour = tags.get("ref"), tags.get("name"), tags.get("colour")
        if not all(isinstance(v, str) and v.strip() for v in (ref, name, colour)):
            raise SystemExit(f"Relación BinniBus {rel['id']} sin ref, name o colour")
        match = ROUTE_NAME_RE.match(name)
        if not match:
            raise SystemExit(f"Relación BinniBus {rel['id']} con nombre sin ref: {name!r}")
        code = match.group(1)
        if code != ref:
            mismatches.append({"relation": rel["id"], "ref": ref, "name_ref": code})
        entry = by_code.setdefault(code, {"colour": colour, "names": [], "relations": []})
        if entry["colour"].lower() != colour.lower():
            raise SystemExit(f"Color inconsistente en {code}: {entry['colour']} vs {colour}")
        entry["names"].append(name)
        entry["relations"].append(rel)

    routes = []
    route_lines: dict[str, dict[str, dict]] = {}
    for code in sorted(by_code):
        entry = by_code[code]
        # Short name: common prefix of both directions after "Bus <ref>", before ':' or endpoints.
        rests = [ROUTE_NAME_RE.sub("", name, count=1).strip() for name in entry["names"]]
        prefix = rests[0]
        for rest in rests[1:]:
            while not rest.startswith(prefix):
                prefix = prefix[:-1]
        short = prefix.split(":", 1)[0].strip()
        if not short:
            # RC-11 has no nickname in OSM: use its OSM route endpoints as the short label.
            name = entry["names"][0]
            desc = name.split(":", 1)[1].strip() if ":" in name else name.split(code, 1)[1].strip()
            short = desc.replace(" => ", "–")
        routes.append({"ref": code, "name": short, "colour": entry["colour"]})
        ways: dict[str, dict] = {}
        for rel in entry["relations"]:
            for member in rel.get("members", []):
                if member.get("type") != "way":
                    continue
                geometry = member.get("geometry")
                if not geometry:
                    continue
                pts = [
                    lng_lat_to_local_meters(pt["lon"], pt["lat"])
                    for pt in geometry
                    if "lon" in pt and "lat" in pt
                ]
                if len(pts) < 2:
                    continue
                key = str(member.get("ref"))
                if key in ways:
                    ways[key]["occ"] += 1
                else:
                    ways[key] = {"line": LineString(pts), "occ": 1}
        route_lines[code] = ways
    meta = {"binnibus_relations": len(relations), "route_ref_mismatches": mismatches}
    return routes, route_lines, meta


def line_parts(geom):
    if geom is None or geom.is_empty:
        return
    if isinstance(geom, LineString):
        yield geom
    elif isinstance(geom, MultiLineString):
        for g in geom.geoms:
            if isinstance(g, LineString) and not g.is_empty:
                yield g
    elif hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from line_parts(g)


def prep_match_line(line):
    """Resample a polyline every <=4 m and keep its segment vectors for distance + heading."""
    coords = np.asarray(line.coords, dtype=np.float64)
    samples = []
    segs = []
    for i in range(len(coords) - 1):
        ax, ay = coords[i]
        bx, by = coords[i + 1]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        ux, uy = dx / length, dy / length
        n_parts = max(1, int(math.ceil(length / ROUTE_MATCH_SAMPLE_M)))
        step = length / n_parts
        for k in range(n_parts):
            t = (k + 0.5) / n_parts
            samples.append((ax + dx * t, ay + dy * t, ux, uy, step))
        segs.append((ax, ay, bx, by))
    if not samples:
        return None
    segs_arr = np.asarray(segs, dtype=np.float64)
    bx0, by0 = segs_arr[:, 0], segs_arr[:, 1]
    sdx, sdy = segs_arr[:, 2] - bx0, segs_arr[:, 3] - by0
    l2 = sdx * sdx + sdy * sdy
    seg_len = np.sqrt(l2)
    seg_len[seg_len < 1e-12] = 1.0
    return (np.asarray(samples, dtype=np.float64), bx0, by0, sdx, sdy, l2, sdx / seg_len, sdy / seg_len)


ROUTE_MATCH_COS = math.cos(math.radians(ROUTE_MATCH_ANGLE_DEG))


def match_line_stats(src_prep, tgt_prep):
    """Fraction of src length within ROUTE_MATCH_DIST_M and heading tolerance of tgt, plus mean distance."""
    samples = src_prep[0]
    _, bx0, by0, sdx, sdy, l2, stx, sty = tgt_prep
    total_m = 0.0
    good_m = 0.0
    dist_sum = 0.0
    dist_limit2 = ROUTE_MATCH_DIST_M * ROUTE_MATCH_DIST_M
    for mx, my, tx, ty, seg_len in samples:
        total_m += seg_len
        tt = ((mx - bx0) * sdx + (my - by0) * sdy) / l2
        np.clip(tt, 0.0, 1.0, out=tt)
        qx = bx0 + sdx * tt
        qy = by0 + sdy * tt
        d2 = (mx - qx) ** 2 + (my - qy) ** 2
        idx = int(np.argmin(d2))
        if d2[idx] <= dist_limit2 and abs(tx * stx[idx] + ty * sty[idx]) >= ROUTE_MATCH_COS:
            good_m += seg_len
            dist_sum += math.sqrt(float(d2[idx])) * seg_len
    if total_m <= 0.0 or good_m <= 0.0:
        return 0.0, 0.0
    return good_m / total_m, dist_sum / good_m


def match_routes_to_roads(stitched, route_lines, routes_table):
    """Assign route indices to stitched road lines by geometry distance and heading."""
    route_codes = []
    route_geoms = []
    for route in routes_table:
        for way in route_lines[route["ref"]].values():
            route_codes.append(route["ref"])
            route_geoms.append(way["line"])
    route_tree = STRtree(route_geoms)
    route_preps: dict[int, object] = {}
    code_idx = {route["ref"]: i for i, route in enumerate(routes_table)}
    assigned = [[] for _ in stitched]
    for road_i, (_, line, _) in enumerate(stitched):
        cand = route_tree.query(line, predicate="dwithin", distance=ROUTE_MATCH_DIST_M + 0.5)
        if len(cand) == 0:
            continue
        road_prep = prep_match_line(line)
        if road_prep is None:
            continue
        best: dict[str, tuple[float, float]] = {}
        for ci in cand:
            ci = int(ci)
            code = route_codes[ci]
            prep = route_preps.get(ci)
            if prep is None:
                prep = prep_match_line(route_geoms[ci])
                route_preps[ci] = prep
            if prep is None:
                continue
            frac, mean_dist = match_line_stats(road_prep, prep)
            if frac <= 0.0:
                continue
            prev = best.get(code)
            if prev is None or frac > prev[0] + 1e-9 or (abs(frac - prev[0]) <= 1e-9 and mean_dist < prev[1]):
                best[code] = (frac, mean_dist)
        for code, (frac, _) in best.items():
            if frac >= ROUTE_MATCH_MIN_FRAC:
                assigned[road_i].append(code_idx[code])
        assigned[road_i].sort()
    return assigned


def local_bbox() -> shapely.Geometry:
    west, south, east, north = [float(v) for v in CIUDAD["bbox"]]
    corners = [lng_lat_to_local_meters(west, south), lng_lat_to_local_meters(east, north)]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    return box(min(xs), min(ys), max(xs), max(ys))


def build_route_report(stitched, assigned, route_lines, routes_table, bbox):
    roads_by_code: dict[str, list[int]] = {route["ref"]: [] for route in routes_table}
    for ri, indices in enumerate(assigned):
        for idx in indices:
            roads_by_code[routes_table[idx]["ref"]].append(ri)
    code_trees = {}
    code_preps = {}
    for code, rids in roads_by_code.items():
        if rids:
            lines = [stitched[i][1] for i in rids]
            code_trees[code] = STRtree(lines)
            code_preps[code] = [prep_match_line(line) for line in lines]

    rows = []
    for route in routes_table:
        code = route["ref"]
        total_m = 0.0
        inside_m = 0.0
        matched_m = 0.0
        for way in route_lines[code].values():
            line, occ = way["line"], way["occ"]
            total_m += line.length * occ
            clipped = line.intersection(bbox)
            for part in line_parts(clipped):
                inside_m += part.length * occ
                frac = 0.0
                if code in code_trees:
                    prep = prep_match_line(part)
                    if prep is not None:
                        cand = code_trees[code].query(part, predicate="dwithin", distance=ROUTE_MATCH_DIST_M + 0.5)
                        for ci in cand:
                            tgt = code_preps[code][int(ci)]
                            if tgt is None:
                                continue
                            f, _ = match_line_stats(prep, tgt)
                            if f > frac:
                                frac = f
                matched_m += frac * part.length * occ
        matched_m = min(matched_m, inside_m)
        rids = roads_by_code[code]
        road_km = sum(stitched[i][1].length for i in rids) / 1000.0
        rows.append(
            {
                "ref": code,
                "name": route["name"],
                "colour": route["colour"],
                "km_total": round(total_m / 1000.0, 2),
                "km_matched": round(matched_m / 1000.0, 2),
                "km_unmatched": round((total_m - matched_m) / 1000.0, 2),
                "km_outside_bbox": round((total_m - inside_m) / 1000.0, 2),
                "km_unmatched_inside": round((inside_m - matched_m) / 1000.0, 2),
                "roads_with_route": len(rids),
                "km_matched_streets": round(road_km, 2),
            }
        )
    return rows


def build_payload(stitched, assigned, routes_table):
    classes = sorted({cls for cls, _, _ in stitched})
    class_idx = {c: i for i, c in enumerate(classes)}
    roads_out = []
    total_verts = 0
    routed_roads = 0
    route_memberships = 0
    route_road_m = 0.0
    order = sorted(range(len(stitched)), key=lambda i: (class_idx[stitched[i][0]], stitched[i][1].coords[0]))
    for i in order:
        cls, line, width = stitched[i]
        coords_int = []
        prev_qx = 0
        prev_qy = 0
        n_written = 0
        for x, y in line.coords:
            qx = int(round(x / UNIT_M))
            qy = int(round(y / UNIT_M))
            if n_written > 0 and qx == prev_qx and qy == prev_qy:
                continue
            if n_written == 0:
                coords_int.extend([qx, qy])
            else:
                coords_int.extend([qx - prev_qx, qy - prev_qy])
            prev_qx, prev_qy = qx, qy
            n_written += 1
        if n_written < 2:
            continue
        road_routes = assigned[i]
        road = [class_idx[cls], coords_int]
        if width is not None:
            road.append(int(round(width * 10)))
        if road_routes:
            road.append(road_routes)
            routed_roads += 1
            route_memberships += len(road_routes)
            route_road_m += line.length
        roads_out.append(road)
        total_verts += n_written

    payload = {
        "origin": [ORIGIN_LNG, ORIGIN_LAT],
        "unit": UNIT_M,
        "classes": classes,
        "routes": [[route["ref"], route["name"], route["colour"]] for route in routes_table],
        "roads": roads_out,
    }
    stats = {
        "routed_roads": routed_roads,
        "route_memberships": route_memberships,
        "routed_roads_km": round(route_road_m / 1000.0, 1),
    }
    return payload, classes, total_verts, stats


def verify_no_invented_streets(payload, source_tree: STRtree):
    # Decode integer deltas back to local metres and verify sample points along every
    # output segment (endpoints + quarter points + midpoints) lie on real source ways.
    unit = payload["unit"]
    sample_pts = []
    total_length_m = 0.0
    for _, flat, *_ in payload["roads"]:
        prev_x = flat[0] * unit
        prev_y = flat[1] * unit
        for i in range(2, len(flat), 2):
            x = prev_x + flat[i] * unit
            y = prev_y + flat[i + 1] * unit
            total_length_m += math.hypot(x - prev_x, y - prev_y)
            sample_pts.append((prev_x, prev_y))
            sample_pts.append((0.75 * prev_x + 0.25 * x, 0.75 * prev_y + 0.25 * y))
            sample_pts.append((0.5 * prev_x + 0.5 * x, 0.5 * prev_y + 0.5 * y))
            sample_pts.append((0.25 * prev_x + 0.75 * x, 0.25 * prev_y + 0.75 * y))
            prev_x, prev_y = x, y

    pts_geom = shapely.points(np.array(sample_pts, dtype=np.float64))
    nearest = source_tree.nearest(pts_geom)
    src_lines = source_tree.geometries
    dists = shapely.distance(pts_geom, src_lines[nearest])
    max_d = float(np.max(dists))
    p99_d = float(np.quantile(dists, 0.99))
    assert max_d <= MAX_SOURCE_DEVIATION_M, f"Output deviates {max_d:.2f} m from source roads (limit {MAX_SOURCE_DEVIATION_M})"
    return max_d, p99_d, len(sample_pts), total_length_m


def verify_route_indices(payload) -> None:
    n_routes = len(payload["routes"])
    assert n_routes > 0, "Falta la tabla de rutas BinniBus"
    seen = set()
    for road in payload["roads"]:
        assert len(road) >= 2 and isinstance(road[1], list)
        routes = []
        for extra in road[2:]:
            if isinstance(extra, list):
                routes = extra
                assert routes == sorted(set(routes)), f"Índices de ruta no ordenados: {routes}"
                assert all(isinstance(x, int) and 0 <= x < n_routes for x in routes)
                seen.update(routes)
            else:
                assert isinstance(extra, int) and extra > 0
    assert len(seen) == n_routes, f"Solo {len(seen)} de {n_routes} rutas tienen calle"


def zones_of(flat, unit: float) -> set[tuple[int, int]]:
    """Zones touched by a polyline: each segment is cut where it crosses a zone border."""
    zones = set()
    ax, ay = flat[0] * unit / ZONE_M + 0.5, flat[1] * unit / ZONE_M + 0.5
    for i in range(2, len(flat), 2):
        bx, by = ax + flat[i] * unit / ZONE_M, ay + flat[i + 1] * unit / ZONE_M
        cuts = {0.0, 1.0}
        for a, b in ((ax, bx), (ay, by)):
            for border in range(math.ceil(min(a, b)), math.floor(max(a, b)) + 1):
                if a != b:
                    cuts.add((border - a) / (b - a))
        ts = sorted(cuts)
        for t0, t1 in zip(ts, ts[1:]):
            t = (t0 + t1) / 2
            zones.add((math.floor(ax + (bx - ax) * t), math.floor(ay + (by - ay) * t)))
        ax, ay = bx, by
    return zones


def write_zones(payload) -> dict:
    """One file per zone plus zonas.json. Returns sizes for the report."""
    by_zone: dict[tuple[int, int], list[int]] = {}
    for road_id, road in enumerate(payload["roads"]):
        for zone in zones_of(road[1], payload["unit"]):
            by_zone.setdefault(zone, []).append(road_id)
    names = {zone: f"{zone[0]}_{zone[1]}" for zone in sorted(by_zone)}
    files = {
        names[zone]: {"ids": by_zone[zone], "roads": [payload["roads"][i] for i in by_zone[zone]]} for zone in names
    }
    header = {k: payload[k] for k in ("origin", "unit", "classes", "routes")}
    files["zonas"] = {**header, "zoneM": ZONE_M, "zones": list(names.values())}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.json"):
        old.unlink()
    sizes = {}
    for name, content in files.items():
        raw = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        sizes[name] = len(gzip.compress(raw, compresslevel=9, mtime=0))
        (OUT_DIR / f"{name}.json").write_bytes(raw)
    return sizes


def main() -> None:
    stitched_all, stats, _src_union, pre_union = load_stitched_lines(DEFAULT_PMTILES)
    stitched = [item for item in stitched_all if item[0] in VEHICLE_CLASSES]
    routes_table, route_lines, route_meta = load_binnibus_routes()
    assigned = match_routes_to_roads(stitched, route_lines, routes_table)
    payload, classes, total_verts, route_payload_stats = build_payload(stitched, assigned, routes_table)

    # Source tree over pre-simplification real OSM road pieces (zero simplification bias).
    pre_lines = list(pre_union.geoms) if isinstance(pre_union, MultiLineString) else [pre_union]
    pre_lines = [g for g in pre_lines if isinstance(g, LineString) and not g.is_empty]
    source_tree = STRtree(pre_lines)
    max_d, p99_d, n_sample_pts, total_length_m = verify_no_invented_streets(payload, source_tree)
    verify_route_indices(payload)

    route_rows = build_route_report(stitched, assigned, route_lines, routes_table, local_bbox())

    sizes = write_zones(payload)
    total_gz = sum(sizes.values())
    max_zone_gz = max(sizes.values())

    report = {
        **stats,
        "simplify_tolerance_m": SIMPLIFY_TOLERANCE_M,
        "unit_m": UNIT_M,
        "output_roads": len(payload["roads"]),
        "output_vertices": total_verts,
        "decoded_vertices": total_verts,
        "verified_sample_points": n_sample_pts,
        "total_road_length_km": round(total_length_m / 1000.0, 1),
        "classes_count": len(classes),
        "max_deviation_from_source_m": round(max_d, 3),
        "p99_deviation_from_source_m": round(p99_d, 3),
        "zones": len(sizes) - 1,
        "first_view_gzip_bytes": sizes["zonas"] + sizes["0_0"],
        "max_zone_gzip_bytes": max_zone_gz,
        "total_gzip_bytes": total_gz,
        "routes_count": len(routes_table),
        "route_relations_binnibus": route_meta["binnibus_relations"],
        "route_relation_ref_mismatches": route_meta["route_ref_mismatches"],
        "route_matching": {
            "distance_m": ROUTE_MATCH_DIST_M,
            "max_heading_deg": ROUTE_MATCH_ANGLE_DEG,
            "min_coverage_fraction": ROUTE_MATCH_MIN_FRAC,
        },
        **route_payload_stats,
        "routes": route_rows,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if total_gz > MAX_GZIP_BYTES or max_zone_gz > MAX_ZONE_GZIP_BYTES:
        raise SystemExit(f"vida/ gzip {total_gz} (max zone {max_zone_gz}) exceeds budget {MAX_GZIP_BYTES} / {MAX_ZONE_GZIP_BYTES}")


if __name__ == "__main__":
    main()
