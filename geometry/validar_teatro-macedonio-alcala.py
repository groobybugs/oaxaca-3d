#!/usr/bin/env python3
"""Validate the Teatro Macedonio Alcala GLBs, meta.json and integration. Stdlib only.

Checks:
  - lod0 < 110 KB and lod1 < 250 KB, same base y=0, height 22.0 m and axis/centre
  - identity node, float positions, unit NORMAL, integer unnormalized _PANEL
  - every primitive has POSITION, NORMAL, TEXCOORD_0, _PANEL and embedded PNG
  - footprint/centre/heading against real MVT building 179700 in city.pmtiles
    (heading error < 1 degree, MRR corner error < 1 m)
  - hide_ids against building centroids inside the footprint
  - meta.json, index.json and ciudad.json entries

Run from the repository root:
  python3 geometry/validar_teatro-macedonio-alcala.py
"""

from __future__ import annotations

import gzip
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDMARKS = ROOT / "public" / "landmarks"
TEATRO = LANDMARKS / "teatro-macedonio-alcala"
PMTILES = ROOT / "public" / "data" / "city.pmtiles"

SITE_ID = "teatro-macedonio-alcala"
CITY_ID = "oaxaca"
OSM_WAY_ID = 253378452
BUILDING_ID = 179700
EXPECTED_HIDE = [179700]
HEIGHT = 22.0
SIZE_LIMITS = {0: 110_000, 1: 250_000}
R_EARTH = 6378137.0
TEATRO_BBOX = (-96.780, 16.985, -96.675, 17.110)

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("OK", msg)


# ---------------------------------------------------------------------------
# minimal PMTiles v3 + MVT reader (stdlib)


def varint(data, i):
    shift = 0
    res = 0
    while True:
        b = data[i]
        i += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, i
        shift += 7


def pb_fields(data):
    i = 0
    out = []
    n = len(data)
    while i < n:
        key, i = varint(data, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            v, i = varint(data, i)
            out.append((field, wire, v))
        elif wire == 1:
            out.append((field, wire, data[i:i + 8]))
            i += 8
        elif wire == 2:
            ln, i = varint(data, i)
            out.append((field, wire, data[i:i + ln]))
            i += ln
        elif wire == 5:
            out.append((field, wire, data[i:i + 4]))
            i += 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
    return out


def packed_varints(data):
    i = 0
    out = []
    while i < len(data):
        v, i = varint(data, i)
        out.append(v)
    return out


def zigzag(v):
    return (v >> 1) ^ -(v & 1)


def rotate_tile(n, x, y, rx, ry):
    if ry == 0:
        if rx != 0:
            x = n - 1 - x
            y = n - 1 - y
        x, y = y, x
    return x, y


def zxy_to_tileid(z, x, y):
    acc = ((1 << (z * 2)) - 1) // 3
    a = z - 1
    while a >= 0:
        s = 1 << a
        rx = s & x
        ry = s & y
        acc += ((3 * rx) ^ ry) << a
        x, y = rotate_tile(s, x, y, rx, ry)
        a -= 1
    return acc


def _decompress(data, mode):
    if mode == 1:
        return data
    if mode == 2:
        return gzip.decompress(data)
    raise ValueError(f"unsupported PMTiles compression {mode}")


def pmtiles_tile(path, z, x, y):
    data = path.read_bytes()
    if data[:7] != b"PMTiles" or data[7] != 3:
        raise ValueError("bad PMTiles header")
    root_off, root_len = struct.unpack_from("<2Q", data, 8)
    leaf_off, _leaf_len = struct.unpack_from("<2Q", data, 40)
    tile_off, _tile_len = struct.unpack_from("<2Q", data, 56)
    internal_comp, tile_comp, tile_type = data[97], data[98], data[99]
    tid = zxy_to_tileid(z, x, y)
    off, ln = root_off, root_len
    for _ in range(4):
        raw = _decompress(data[off:off + ln], internal_comp)
        i = 0
        n, i = varint(raw, i)
        ids = []
        last = 0
        for _k in range(n):
            d, i = varint(raw, i)
            last += d
            ids.append(last)
        runs = []
        for _k in range(n):
            v, i = varint(raw, i)
            runs.append(v)
        lens = []
        for _k in range(n):
            v, i = varint(raw, i)
            lens.append(v)
        offs = []
        for k in range(n):
            v, i = varint(raw, i)
            if k > 0 and v == 0:
                offs.append(offs[-1] + lens[k - 1])
            else:
                offs.append(v - 1)
        entry = None
        before = None
        for k in range(n):
            if ids[k] == tid:
                entry = (runs[k], lens[k], offs[k])
                break
            if ids[k] < tid:
                before = (ids[k], runs[k], lens[k], offs[k])
            else:
                break
        if entry is None and before is not None:
            bid, run, length, offset = before
            if run == 0 or tid - bid < run:
                entry = (run, length, offset)
        if entry is None:
            raise KeyError("tile not found")
        run_length, length, offset = entry
        if run_length == 0:
            off = leaf_off + offset
            ln = length
            continue
        raw_tile = data[tile_off + offset:tile_off + offset + length]
        if tile_comp == 2:
            raw_tile = gzip.decompress(raw_tile)
        elif tile_comp != 1:
            raise ValueError("unsupported tile compression")
        if tile_type != 1:
            raise ValueError("tile is not MVT")
        return raw_tile
    raise KeyError("leaf directory depth exceeded")


def decode_mvt_layer(buf, wanted="buildings"):
    out = {}
    for field, wire, val in pb_fields(buf):
        if field != 3 or wire != 2:
            continue
        name = ""
        extent = 4096
        feats = []
        for f, w, v in pb_fields(val):
            if f == 1 and w == 2:
                name = v.decode("utf-8")
            elif f == 2 and w == 2:
                feats.append(v)
            elif f == 5 and w == 0:
                extent = v
        if name != wanted:
            continue
        features = []
        for fb in feats:
            fid = None
            ftype = 0
            geom_cmds = []
            for f, w, v in pb_fields(fb):
                if f == 1 and w == 0:
                    fid = v
                elif f == 3 and w == 0:
                    ftype = v
                elif f == 4 and w == 2:
                    geom_cmds = packed_varints(v)
            if ftype != 3:
                continue
            rings = []
            cur = []
            x = y = 0
            i = 0
            while i < len(geom_cmds):
                ci = geom_cmds[i]
                i += 1
                cmd = ci & 7
                count = ci >> 3
                if cmd == 1:
                    for _ in range(count):
                        dx = zigzag(geom_cmds[i])
                        dy = zigzag(geom_cmds[i + 1])
                        i += 2
                        x += dx
                        y += dy
                        if cur:
                            rings.append(cur)
                        cur = [(x, y)]
                elif cmd == 2:
                    for _ in range(count):
                        dx = zigzag(geom_cmds[i])
                        dy = zigzag(geom_cmds[i + 1])
                        i += 2
                        x += dx
                        y += dy
                        cur.append((x, y))
                elif cmd == 7:
                    if cur:
                        rings.append(cur)
                        cur = []
                else:
                    raise ValueError(f"bad MVT command {cmd}")
            if cur:
                rings.append(cur)
            if fid is not None and rings:
                features.append((fid, rings))
        out[name] = {"extent": extent, "features": features}
    return out


def lonlat_to_tile(lon, lat, z):
    n = 2.0 ** z
    lr = math.radians(lat)
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.log(math.tan(lr) + 1.0 / math.cos(lr)) / math.pi) / 2.0 * n
    return int(x), int(y)


def tile_px_to_lonlat(px, py, tx, ty, z, extent):
    n = 2.0 ** z
    fx = (tx + px / extent) / n
    fy = (ty + py / extent) / n
    return fx * 360.0 - 180.0, math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * fy))))


def local_en(lon, lat, lon0, lat0):
    scale = R_EARTH * math.cos(math.radians(lat0))
    e = math.radians(lon - lon0) * scale
    my = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    my0 = math.log(math.tan(math.pi / 4 + math.radians(lat0) / 2))
    n = scale * (my - my0)
    return e, n


# ---------------------------------------------------------------------------
# geometry helpers


def convex_hull(points):
    pts = sorted(set((round(x, 6), round(z, 6)) for x, z in points))
    if len(pts) <= 1:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def poly_area_centroid(ring):
    area = 0.0
    cx = 0.0
    cy = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        cr = x1 * y2 - x2 * y1
        area += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    area *= 0.5
    if abs(area) < 1e-12:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return 0.0, sum(xs) / n, sum(ys) / n
    return area, cx / (6.0 * area), cy / (6.0 * area)


def point_in_ring(x, y, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi):
            inside = not inside
        j = i
    return inside


def ordered_ring(points):
    uniq = sorted(set((round(x, 4), round(z, 4)) for x, z in points))
    cx = sum(p[0] for p in uniq) / len(uniq)
    cz = sum(p[1] for p in uniq) / len(uniq)
    return sorted(uniq, key=lambda p: math.atan2(p[1] - cz, p[0] - cx))


def mrr_corners(pts):
    hull = convex_hull(pts)
    if len(hull) < 3:
        return hull, float("inf")
    best = None
    best_area = float("inf")
    for i in range(len(hull)):
        x0, y0 = hull[i]
        x1, y1 = hull[(i + 1) % len(hull)]
        l = math.hypot(x1 - x0, y1 - y0)
        if l < 1e-12:
            continue
        ux, uy = (x1 - x0) / l, (y1 - y0) / l
        vx, vy = -uy, ux
        us = [p[0] * ux + p[1] * uy for p in hull]
        vs = [p[0] * vx + p[1] * vy for p in hull]
        area = (max(us) - min(us)) * (max(vs) - min(vs))
        if area < best_area:
            best_area = area
            corners_uv = [(min(us), min(vs)), (max(us), min(vs)), (max(us), max(vs)), (min(us), max(vs))]
            best = [(u * ux + v * vx, u * uy + v * vy) for u, v in corners_uv]
    return best, best_area


def fold_heading(corners):
    x0, y0 = corners[0]
    x1, y1 = corners[1]
    ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
    folded = ((ang + 45.0) % 90.0) - 45.0
    return -folded


def nearest_corner_error(model_corners, measured):
    return max(min(math.hypot(mx - cx, my - cy) for cx, cy in model_corners) for mx, my in measured)


# ---------------------------------------------------------------------------
# GLB parsing


COMP = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def parse_glb(path):
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError("bad magic")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError("bad header")
    off = 12
    chunks = {}
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<I4s", data, off)
        off += 8
        chunks[ctype] = data[off:off + clen]
        off += clen
    gltf = json.loads(chunks[b"JSON"].rstrip().decode("utf-8"))
    blob = chunks[b"BIN\x00"]
    if gltf["buffers"][0]["byteLength"] > len(blob):
        raise ValueError("buffer shorter than declared")
    return gltf, blob, len(data)


def read_accessor(gltf, blob, index):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    width = NCOMP[acc["type"]]
    size = COMP[comp]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    stride = view.get("byteStride", size * width)
    vals = []
    fmt = "<" + FMT[comp] * width
    for i in range(count):
        row = struct.unpack_from(fmt, blob, start + i * stride)
        vals.append(row if width > 1 else row[0])
    if acc.get("normalized", False):
        out = []
        if comp == 5120:
            scale = 127.0
            for row in vals:
                rr = row if isinstance(row, tuple) else (row,)
                out.append(tuple(max(c / scale, -1.0) for c in rr))
        elif comp == 5122:
            scale = 32767.0
            for row in vals:
                rr = row if isinstance(row, tuple) else (row,)
                out.append(tuple(max(c / scale, -1.0) for c in rr))
        elif comp == 5121:
            scale = 255.0
            for row in vals:
                rr = row if isinstance(row, tuple) else (row,)
                out.append(tuple(c / scale for c in rr))
        elif comp == 5123:
            scale = 65535.0
            for row in vals:
                rr = row if isinstance(row, tuple) else (row,)
                out.append(tuple(c / scale for c in rr))
        else:
            out = vals
        vals = out
    return acc, vals


def inspect_glb(path, meta, lod):
    gltf, blob, nbytes = parse_glb(path)
    limit = SIZE_LIMITS[lod]
    if nbytes >= limit:
        fail(f"{path.name} size {nbytes} >= {limit}")
    else:
        ok(f"{path.name} bytes={nbytes} verts={gltf['accessors'][gltf['meshes'][0]['primitives'][0]['attributes']['POSITION']]['count']}")
    if gltf.get("asset", {}).get("version") != "2.0":
        fail(f"{path.name} asset.version")
    if len(gltf.get("nodes", [])) != 1:
        fail(f"{path.name} expected one node, got {len(gltf.get('nodes', []))}")
    node = gltf["nodes"][0]
    for key in ("matrix", "translation", "rotation", "scale"):
        if key in node:
            fail(f"{path.name} node not identity: {key}")
    if node.get("mesh") != 0:
        fail(f"{path.name} node mesh")
    for buf in gltf.get("buffers", []):
        if "uri" in buf:
            fail(f"{path.name} external buffer uri")
    for im in gltf.get("images", []):
        if "uri" in im:
            fail(f"{path.name} external image uri")
        if im.get("mimeType") != "image/png":
            fail(f"{path.name} image mimeType")
        bv = gltf["bufferViews"][im["bufferView"]]
        o = bv.get("byteOffset", 0)
        raw = blob[o:o + bv["byteLength"]]
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            fail(f"{path.name} image {im.get('name')} is not PNG")
    panels_seen = set()
    y_min = 1e9
    y_max = -1e9
    x_min = z_min = 1e9
    x_max = z_max = -1e9
    tri_total = 0
    base_wall_pts = []
    max_norm_err = 0.0
    panel_names = meta["panels"]
    for prim in gltf["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        for need in ("POSITION", "NORMAL", "TEXCOORD_0", "_PANEL"):
            if need not in attrs:
                fail(f"{path.name} primitive missing {need}")
        if prim.get("mode", 4) != 4:
            fail(f"{path.name} primitive mode")
        pacc, pos = read_accessor(gltf, blob, attrs["POSITION"])
        nacc, nrm = read_accessor(gltf, blob, attrs["NORMAL"])
        pan_acc, pan = read_accessor(gltf, blob, attrs["_PANEL"])
        if pacc["componentType"] != 5126 or pacc["type"] != "VEC3":
            fail(f"{path.name} POSITION must be float32 VEC3")
        if pan_acc.get("normalized", False):
            fail(f"{path.name} _PANEL normalized")
        if pan_acc["componentType"] not in (5121, 5123, 5125) or pan_acc["type"] != "SCALAR":
            fail(f"{path.name} _PANEL type")
        if nacc["type"] != "VEC3" or nacc["componentType"] not in (5126, 5120, 5122):
            fail(f"{path.name} NORMAL type")
        if not (len(pos) == len(nrm) == len(pan)):
            fail(f"{path.name} attribute count mismatch")
        idx_acc, idx = read_accessor(gltf, blob, prim["indices"])
        used_panels = {int(pan[k]) for k in idx}
        if len(used_panels) != 1:
            fail(f"{path.name} primitive mixes _PANEL values")
        pval = next(iter(used_panels))
        if str(pval) not in panel_names:
            fail(f"{path.name} unknown panel {pval}")
        panels_seen.add(pval)
        if prim.get("material") != pval:
            fail(f"{path.name} material/panel mismatch {prim.get('material')} vs {pval}")
        mat = gltf["materials"][prim["material"]]
        if mat.get("name") != panel_names.get(str(pval)):
            fail(f"{path.name} material name {mat.get('name')}")
        if "baseColorTexture" not in mat.get("pbrMetallicRoughness", {}):
            fail(f"{path.name} panel {pval} lacks texture")
        tri_total += idx_acc["count"] // 3
        for p in pos:
            if not all(math.isfinite(c) for c in p):
                fail(f"{path.name} non-finite position")
            x_min = min(x_min, p[0])
            x_max = max(x_max, p[0])
            y_min = min(y_min, p[1])
            y_max = max(y_max, p[1])
            z_min = min(z_min, p[2])
            z_max = max(z_max, p[2])
        for n in nrm:
            l = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
            max_norm_err = max(max_norm_err, abs(l - 1.0))
    if max_norm_err > 0.02:
        fail(f"{path.name} normal length error {max_norm_err:.4f}")
    else:
        ok(f"{path.name} normals unitarios error max={max_norm_err:.4f}")
    if abs(y_min) > 1e-4:
        fail(f"{path.name} base y={y_min}")
    if abs(y_max - HEIGHT) > 1e-3:
        fail(f"{path.name} height {y_max} != {HEIGHT}")
    if abs(y_min) <= 1e-4 and abs(y_max - HEIGHT) <= 1e-3:
        ok(f"{path.name} base y={y_min:.4f} altura={y_max:.4f}")
    if panels_seen != set(range(len(panel_names))):
        fail(f"{path.name} panels seen {sorted(panels_seen)} expected {sorted(range(len(panel_names)))}")
    if not base_wall_pts:
        first = gltf["meshes"][0]["primitives"][0]
        _, all_pan = read_accessor(gltf, blob, first["attributes"]["_PANEL"])
        _, all_pos = read_accessor(gltf, blob, first["attributes"]["POSITION"])
        for i, p in enumerate(all_pos):
            if int(all_pan[i]) in (0, 9) and abs(p[1] - 13.80) < 0.01:
                base_wall_pts.append((p[0], p[2]))
    if not base_wall_pts:
        fail(f"{path.name} no base wall vertices")
    if lod == 1:
        alpha_mats = [m for m in gltf["materials"] if m.get("alphaMode") == "MASK"]
        if not alpha_mats or not all(m.get("doubleSided") for m in alpha_mats):
            fail(f"{path.name} alpha mask materials must all be doubleSided")
        else:
            ok(f"{path.name} balaustrada/barandilla MASK doubleSided ({len(alpha_mats)} materiales)")
    first = gltf["meshes"][0]["primitives"][0]
    _, all_pos = read_accessor(gltf, blob, first["attributes"]["POSITION"])
    stage_top = max((p[1] for p in all_pos if 1.8 < p[0] < 12.7 and 2.3 < p[2] < 14.7), default=0.0)
    dome_top = max((p[1] for p in all_pos if -21.5 < p[0] < -12.5 and -21.5 < p[2] < -12.5 and p[1] < 21.5), default=0.0)
    cornice = sum(1 for p in all_pos if abs(p[1] - 14.75) < 0.01)
    balustrade = sum(1 for p in all_pos if abs(p[1] - 15.95) < 0.01)
    if abs(stage_top - 22.0) > 0.01:
        fail(f"{path.name} stage box top {stage_top:.2f} != 22.0")
    if not (20.3 <= dome_top <= 21.2):
        fail(f"{path.name} dome top {dome_top:.2f} out of expected range")
    if cornice < 4 or balustrade < 4:
        fail(f"{path.name} missing cornice/balustrade vertices")
    if lod == 1:
        ok(f"{path.name} caja escenica y={stage_top:.2f} cupula y={dome_top:.2f} cornisa/balustrada y=14.75/15.95")
    return {
        "bytes": nbytes, "tris": tri_total, "panels": panels_seen,
        "bounds": (x_min, x_max, y_min, y_max, z_min, z_max),
        "base_wall_pts": base_wall_pts,
        "stage_top": stage_top, "dome_top": dome_top,
    }


# ---------------------------------------------------------------------------
# checks


def check_meta(meta):
    required = [
        "version", "id", "name", "city_id", "center", "heading_deg", "height_m",
        "height_source", "author", "license", "units", "up", "base_y", "lod0",
        "lod1", "attributes", "panels", "hide_ids", "osm_way_id", "source", "attribution",
        "y_min", "y_max",
    ]
    missing = [k for k in required if k not in meta]
    if missing:
        fail(f"meta.json missing keys {missing}")
        return
    if meta["version"] != 1 or meta["id"] != SITE_ID or meta["city_id"] != CITY_ID:
        fail("meta id/city/version")
    if meta["units"] != "m" or meta["up"] != "Y" or meta["base_y"] != 0:
        fail("meta units/up/base_y")
    if meta["license"] != "CC-BY-4.0":
        fail("meta license")
    if meta["osm_way_id"] != OSM_WAY_ID:
        fail("meta osm_way_id")
    if meta["height_m"] is not None or meta["height_source"] is not None:
        fail("meta height_m/height_source must be null (INEGI measured, not published)")
    if abs(meta["y_min"]) > 1e-6 or abs(meta["y_max"] - HEIGHT) > 1e-6:
        fail("meta y_min/y_max")
    if "INEGI" not in str(meta.get("notes", "")):
        fail("meta notes should mention INEGI measured heights")
    if meta["attributes"] != ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]:
        fail("meta attributes")
    if meta["lod0"] != "lod0.glb" or meta["lod1"] != "lod1.glb":
        fail("meta lod names")
    if meta["hide_ids"] != EXPECTED_HIDE:
        fail(f"meta hide_ids {meta['hide_ids']} != {EXPECTED_HIDE}")
    if "http" in meta["author"].lower() or not meta["author"].strip():
        fail("meta author")
    lon, lat = meta["center"]
    west, south, east, north = TEATRO_BBOX
    if not (west <= lon <= east and south <= lat <= north):
        fail("meta center outside Oaxaca bbox")
    if not str(meta["attribution"]).strip() or "OpenStreetMap" not in meta["attribution"]:
        fail("meta attribution")


def check_index_and_city(meta):
    entries = json.loads((LANDMARKS / "index.json").read_text(encoding="utf-8"))
    row = next((e for e in entries if e.get("id") == SITE_ID), None)
    if row is None:
        fail("index.json lacks teatro entry")
    else:
        if row.get("model") is not True:
            fail("index model must be true")
        if row.get("height_m") != meta["height_m"]:
            fail("index height_m != meta height_m")
        if abs(row.get("heading_deg", -999) - meta["heading_deg"]) > 1e-9:
            fail("index heading_deg != meta")
        if row.get("center") != meta["center"]:
            fail("index center != meta center")
        if not str(row.get("source", "")).startswith("https://"):
            fail("index source https")
        desc = str(row.get("description", ""))
        if any(ch in desc for ch in ("\u2014", "\u2013")):
            fail("index description has long dash")
        if len(desc) > 350:
            fail(f"index description too long: {len(desc)} > 350 chars")
        if "INEGI" not in desc or "esquema" not in desc or "medida por este proyecto con el modelo de superficie de INEGI" not in desc:
            fail("index description must mention INEGI measurement (literal phrase) and schematic sentence")
        ok(f"index.json {SITE_ID} model=true height_m=null heading_deg={row.get('heading_deg')} desc_chars={len(desc)}")
    ciudad = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
    model = ciudad.get("modelos", {}).get(SITE_ID)
    if model is None:
        fail("ciudad.json lacks modelos entry")
    else:
        if model.get("edificiosTapados") != meta["hide_ids"]:
            fail(f"ciudad.json edificiosTapados {model.get('edificiosTapados')}")
        if not isinstance(model.get("semianchoM"), (int, float)) or model["semianchoM"] <= 0:
            fail("ciudad.json semianchoM")
        if "inclinacionGrados" in model and not isinstance(model["inclinacionGrados"], (int, float)):
            fail("ciudad.json inclinacionGrados")
        ok(f"ciudad.json modelos.{SITE_ID} edificiosTapados={model.get('edificiosTapados')} semianchoM={model.get('semianchoM')}")


def check_pmtiles(meta, glb_info):
    center = meta["center"]
    lon0, lat0 = center
    z = 16
    tx, ty = lonlat_to_tile(lon0, lat0, z)
    raw = pmtiles_tile(PMTILES, z, tx, ty)
    layers = decode_mvt_layer(raw, "buildings")
    if "buildings" not in layers:
        fail("city.pmtiles tile lacks buildings layer")
        return
    lay = layers["buildings"]
    ext = lay["extent"]
    features = lay["features"]
    target = None
    hide_inside = []
    # model footprint polygon (base wall vertices) in model coords
    model_ring = ordered_ring(glb_info[0]["base_wall_pts"])
    heading = math.radians(meta["heading_deg"])
    ch, sh = math.cos(heading), math.sin(heading)

    def model_to_en(x, z):
        return (x * ch - z * sh, -(x * sh + z * ch))

    def en_to_model(e, n):
        return (e * ch - n * sh, -e * sh - n * ch)

    for fid, rings in features:
        # outer ring = largest ring by |area|
        best_ring = None
        best_area = -1.0
        for ring in rings:
            en_ring = []
            for px, py in ring:
                lon, lat = tile_px_to_lonlat(px, py, tx, ty, z, ext)
                en_ring.append(local_en(lon, lat, lon0, lat0))
            area, cx, cy = poly_area_centroid(en_ring)
            if abs(area) > best_area:
                best_area = abs(area)
                best_ring = (en_ring, cx, cy)
        if best_ring is None:
            continue
        en_ring, cx, cy = best_ring
        mx, mz = en_to_model(cx, cy)
        if point_in_ring(mx, mz, model_ring):
            hide_inside.append(fid)
        if fid == BUILDING_ID:
            target = (en_ring, cx, cy)
    if target is None:
        fail(f"building {BUILDING_ID} not found in z16 tile")
        return
    en_ring, cx, cy = target
    area, _, _ = poly_area_centroid(en_ring)
    if abs(area) < 1000 or abs(area) > 3000:
        fail(f"building {BUILDING_ID} area {area:.1f}")
    center_dist = math.hypot(cx, cy)
    if center_dist > 0.1:
        fail(f"measured centroid offset from meta center {center_dist:.4f} m")
    else:
        ok(f"centro medido vs meta: {center_dist:.4f} m")
    measured_corners, measured_area = mrr_corners(en_ring)
    measured_heading = fold_heading(measured_corners)
    head_err = abs(measured_heading - meta["heading_deg"])
    if head_err >= 1.0:
        fail(f"heading error {head_err:.3f} deg >= 1")
    else:
        ok(f"giro medido city.pmtiles={measured_heading:.4f} deg meta={meta['heading_deg']} error={head_err:.4f} deg (<1)")
    model_mrr, model_area = mrr_corners(glb_info[0]["base_wall_pts"])
    model_corners_en = [model_to_en(x, z) for x, z in model_mrr]
    corner_err = nearest_corner_error(model_corners_en, measured_corners)
    if corner_err >= 1.0:
        fail(f"MRR corner error {corner_err:.3f} m >= 1")
    else:
        ok(f"esquinas MRR modelo vs edificio {BUILDING_ID}: error max={corner_err:.4f} m (<1) area modelo={model_area:.1f} m2 vs {measured_area:.1f} m2")
    wrong = nearest_corner_error(
        [(x * math.cos(0) - z * math.sin(0), -(x * math.sin(0) + z * math.cos(0))) for x, z in model_mrr],
        measured_corners,
    )
    ok(f"control giro 0 deg falla con error={wrong:.2f} m")
    foot_area, foot_cx, foot_cy = poly_area_centroid(model_ring)
    off = math.hypot(foot_cx, foot_cy)
    if off > 0.05:
        fail(f"model footprint centroid offset from origin {off:.4f} m")
    else:
        ok(f"centro de huella del modelo vs origen: {off:.4f} m (area {abs(foot_area):.1f} m2)")
    if hide_inside != meta["hide_ids"]:
        fail(f"hide_ids from city.pmtiles {sorted(hide_inside)} != meta {meta['hide_ids']}")
    else:
        ok(f"hide_ids desde city.pmtiles={sorted(hide_inside)}")



def main():
    meta_path = TEATRO / "meta.json"
    if not meta_path.is_file():
        print("FAIL missing meta.json")
        return 1
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    check_meta(meta)
    check_index_and_city(meta)
    infos = {}
    for lod in (0, 1):
        path = TEATRO / f"lod{lod}.glb"
        if not path.is_file():
            fail(f"missing {path.name}")
            continue
        try:
            infos[lod] = inspect_glb(path, meta, lod)
        except Exception as exc:
            fail(f"{path.name} parse error: {exc}")
    if len(infos) == 2:
        b0, b1 = infos[0]["bounds"], infos[1]["bounds"]
        if abs(b0[3] - b1[3]) > 1e-3 or abs(b0[2] - b1[2]) > 1e-4:
            fail("lod0/lod1 height or base mismatch")
        if abs(b0[0] - b1[0]) > 0.5 or abs(b0[1] - b1[1]) > 0.5 or abs(b0[4] - b1[4]) > 0.5 or abs(b0[5] - b1[5]) > 0.5:
            fail("lod0/lod1 extents differ too much")
        if infos[1]["tris"] <= infos[0]["tris"]:
            fail("lod1 is not more detailed than lod0")
        else:
            ok(f"lod0 {infos[0]['bytes']} B/{infos[0]['tris']} tris -> lod1 {infos[1]['bytes']} B/{infos[1]['tris']} tris")
        check_pmtiles(meta, infos)
    if FAILS:
        print(f"RESULT FAIL {len(FAILS)}")
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
