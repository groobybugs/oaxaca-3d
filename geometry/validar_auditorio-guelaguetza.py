#!/usr/bin/env python3
"""Valida el modelo del Auditorio Guelaguetza (Oaxaca 3D). Solo biblioteca estandar.

Comprueba contrato GLB, peso, base y altura, normales, _PANEL, texturas
embebidas, giro contra el edificio 174857 de city.pmtiles, centro, huella,
soporte en el relieve y las entradas en index.json y ciudad.json.
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDMARKS = ROOT / "public" / "landmarks"
SITE = "auditorio-guelaguetza"
OUT = LANDMARKS / SITE

LIMIT_LOD0 = 110 * 1024
LIMIT_LOD1 = 250 * 1024

# Medidos en este proyecto (ver UTM 14N, centroide de la huella OSM way 71697237):
EXPECTED_CENTER = [-96.7309682, 17.0687644]
EXPECTED_HEADING_DEG = 36.41417220659588 - 90.0  # MRR lado largo (city.pmtiles 174857)
EXPECTED_LOCAL_BOUNDS = (-68.977962, -59.338275, 67.234649, 60.143941)  # xmin,zmin,xmax,zmax
# Esquinas del rectangulo minimo orientado del edificio 174857 en city.pmtiles,
# ENU en metros respecto al centroide de la huella (zona 14N).
BUILDING_MRR_CORNERS_ENU = [
    (-7.8466, 89.2844),
    (88.3089, 18.4481),
    (7.4880, -91.2608),
    (-88.6675, -20.4245),
]
EXPECTED_ANCHOR = 1663.31
EXPECTED_Y_MIN = -28.26
EXPECTED_Y_MAX = 26.78
EXPECTED_HEIGHT_M = 55.0
INEGI_SURFACE_MAX_INSIDE = 1690.09
FOOTPRINT_TOL_M = 1.0
HIDE_IDS = [174857]

COMP = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
FAILS = []


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("OK", msg)


def parse_glb(path):
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError("bad magic")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError(f"bad header {version} {length} {len(data)}")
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
        raise ValueError("buffer longer than chunk")
    return gltf, blob, len(data)


def read_accessor(gltf, blob, index, normalized=True):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    size = COMP[comp]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    stride = view.get("byteStride", size * width)
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[comp]
    values = []
    for i in range(count):
        base = start + i * stride
        values.append(struct.unpack_from("<" + fmt * width, blob, base))
    if normalized and acc.get("normalized", False):
        if comp in (5120, 5122):
            scale = 127.0 if comp == 5120 else 32767.0
            values = [tuple(max(c / scale, -1.0) for c in row) for row in values]
        elif comp in (5121, 5123):
            scale = 255.0 if comp == 5121 else 65535.0
            values = [tuple(c / scale for c in row) for row in values]
    return acc, values


def check_meta(meta):
    required = [
        "version", "id", "name", "city_id", "center", "heading_deg", "height_m",
        "height_source", "author", "license", "units", "up", "base_y", "lod0",
        "lod1", "attributes", "panels", "hide_ids", "attribution", "source", "y_min", "y_max",
    ]
    missing = [k for k in required if k not in meta]
    if missing:
        fail(f"meta missing keys {missing}")
        return False
    if meta["version"] != 1 or meta["id"] != SITE or meta["city_id"] != "oaxaca":
        fail("meta version/id/city_id")
    if meta["units"] != "m" or meta["up"] != "Y" or meta["base_y"] != 0:
        fail("meta units/up/base_y")
    if meta["lod0"] != "lod0.glb" or meta["lod1"] != "lod1.glb":
        fail("meta lod names")
    if meta["attributes"] != ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]:
        fail("meta attributes")
    if meta["hide_ids"] != HIDE_IDS:
        fail(f"meta hide_ids {meta['hide_ids']}")
    if not str(meta["height_source"]).startswith("https://"):
        fail("meta height_source must be https")
    if meta["license"] not in ("CC-BY-4.0", "MIT", "CC0-1.0"):
        fail("meta license")
    if not str(meta["attribution"]).strip() or not str(meta["source"]).strip():
        fail("meta attribution/source")
    dx = (meta["center"][0] - EXPECTED_CENTER[0]) * 111320 * math.cos(math.radians(EXPECTED_CENTER[1]))
    dy = (meta["center"][1] - EXPECTED_CENTER[1]) * 110574
    dist = math.hypot(dx, dy)
    if dist > 1.0:
        fail(f"center {dist:.3f} m from footprint centroid")
    else:
        ok(f"center matches footprint centroid ({dist:.3f} m)")
    herr = abs(meta["heading_deg"] - EXPECTED_HEADING_DEG)
    if herr > 1.0:
        fail(f"heading {meta['heading_deg']} differs {herr:.3f} deg from footprint MRR")
    else:
        ok(f"heading {meta['heading_deg']} vs MRR {EXPECTED_HEADING_DEG:.3f} (err {herr:.3f} deg)")
    if abs(meta["height_m"] - EXPECTED_HEIGHT_M) > 1e-6:
        fail(f"meta height_m {meta['height_m']}")
    if abs(meta["y_min"] - EXPECTED_Y_MIN) > 0.001 or abs(meta["y_max"] - 26.7823) > 0.001:
        fail(f"meta y_min/y_max {meta['y_min']}..{meta['y_max']}")
    sup = meta.get("support") or {}
    if abs(sup.get("semiancho_m", 0) - 44.0) > 1e-6 or abs(sup.get("datum_elevation_m", 0) - EXPECTED_ANCHOR) > 0.01:
        fail(f"meta support {sup}")
    else:
        ok(f"support semianchoM={sup['semiancho_m']} datum={sup['datum_elevation_m']}")
    if "extension exacta de la lona es esquema" not in str(meta.get("schematic", "")):
        fail("meta schematic missing membrane extent declaration")
    else:
        ok("meta declares membrane extent as schematic")
    return True


def check_orientation(meta):
    h = math.radians(meta["heading_deg"])
    xmin, zmin, xmax, zmax = EXPECTED_LOCAL_BOUNDS
    local_corners = [(xmin, zmin), (xmax, zmin), (xmax, zmax), (xmin, zmax)]
    model_mrr = []
    for x, z in local_corners:
        east = x * math.cos(h) - z * math.sin(h)
        north = -(x * math.sin(h) + z * math.cos(h))
        model_mrr.append((east, north))
    worst = 0.0
    for mx, my in BUILDING_MRR_CORNERS_ENU:
        best = min(math.hypot(mx - cx, my - cy) for cx, cy in model_mrr)
        worst = max(worst, best)
    if worst >= 1.0:
        fail(f"MRR corners vs city.pmtiles building 174857: worst {worst:.3f} m >= 1 m")
    else:
        ok(f"MRR corners match city.pmtiles building 174857 (worst {worst:.3f} m, heading err {abs(meta['heading_deg'] - EXPECTED_HEADING_DEG):.3f} deg)")


def check_png(data, path):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        fail(f"{path} image not PNG")
        return
    off = 8
    w = h = None
    while off + 12 <= len(data):
        length = struct.unpack_from(">I", data, off)[0]
        tag = data[off + 4:off + 8]
        payload = data[off + 8:off + 8 + length]
        crc = struct.unpack_from(">I", data, off + 8 + length)[0]
        if crc != (zlib.crc32(tag + payload) & 0xFFFFFFFF):
            fail(f"{path} bad PNG CRC")
            return
        if tag == b"IHDR":
            w, h = struct.unpack_from(">II", payload, 0)
        off += 12 + length
    if not w or not h:
        fail(f"{path} PNG without IHDR")


def check_glb(lod, meta):
    path = OUT / f"lod{lod}.glb"
    if not path.is_file():
        fail(f"missing {path}")
        return None
    gltf, blob, nbytes = parse_glb(path)
    limit = LIMIT_LOD0 if lod == 0 else LIMIT_LOD1
    if nbytes >= limit:
        fail(f"{path.name} {nbytes} bytes >= {limit}")
    else:
        ok(f"{path.name} bytes={nbytes} (< {limit})")
    nodes = gltf.get("nodes", [])
    if len(nodes) != 1:
        fail(f"{path.name} expected 1 node, got {len(nodes)}")
    node = nodes[0]
    forbidden = {"matrix", "translation", "rotation", "scale"}
    if forbidden & set(node):
        fail(f"{path.name} node not identity: {sorted(forbidden & set(node))}")
    else:
        ok(f"{path.name} identity node")
    if gltf.get("scene") != 0 or gltf["scenes"] != [{"nodes": [0]}]:
        fail(f"{path.name} scene")
    if len(gltf.get("meshes", [])) != 1:
        fail(f"{path.name} meshes count")
    # textures / materials
    images = gltf.get("images", [])
    textures = gltf.get("textures", [])
    samplers = gltf.get("samplers", [])
    if not images or len(images) != len(textures):
        fail(f"{path.name} embedded textures incomplete")
    for smp in samplers:
        if smp.get("wrapS") != 10497 or smp.get("wrapT") != 10497:
            fail(f"{path.name} sampler wrap not REPEAT")
    png_total = 0
    for im in images:
        if "uri" in im:
            fail(f"{path.name} external image URI")
            continue
        bv = gltf["bufferViews"][im["bufferView"]]
        data = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        check_png(data, path.name + ":" + im.get("name", "?"))
        png_total += len(data)
    ok(f"{path.name} embedded textures={len(images)} png_bytes={png_total}")
    mats = gltf.get("materials", [])
    lona_double = False
    for m in mats:
        if m.get("name") == "lona" and m.get("doubleSided") is True:
            lona_double = True
    if not lona_double:
        fail(f"{path.name} lona material not doubleSided")
    used_panels = set()
    bounds = [1e9, -1e9, 1e9, -1e9, 1e9, -1e9]
    degen = 0
    bad_normals = 0
    tris_total = 0
    for prim in gltf["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        for need in ("POSITION", "NORMAL", "_PANEL"):
            if need not in attrs:
                fail(f"{path.name} primitive missing {need}")
        if prim.get("mode", 4) != 4:
            fail(f"{path.name} primitive mode")
        _, pos = read_accessor(gltf, blob, attrs["POSITION"], normalized=True)
        _, nrm = read_accessor(gltf, blob, attrs["NORMAL"], normalized=True)
        pacc, pan = read_accessor(gltf, blob, attrs["_PANEL"], normalized=False)
        _, idx = read_accessor(gltf, blob, prim["indices"], normalized=False)
        if pacc.get("normalized", False):
            fail(f"{path.name} _PANEL normalized")
        if pacc["type"] != "SCALAR" or pacc["componentType"] not in (5121, 5123, 5125):
            fail(f"{path.name} _PANEL format")
        if not (len(pos) == len(nrm) == len(pan)):
            fail(f"{path.name} attribute count mismatch")
            continue
        if attrs.get("TEXCOORD_0") is not None:
            _, uvs = read_accessor(gltf, blob, attrs["TEXCOORD_0"], normalized=True)
            if not all(math.isfinite(c) for uv in uvs for c in uv):
                fail(f"{path.name} non-finite UV")
        if attrs.get("COLOR_0") is not None:
            cacc = gltf["accessors"][attrs["COLOR_0"]]
            if cacc["type"] != "VEC4" or cacc["componentType"] != 5121 or not cacc.get("normalized"):
                fail(f"{path.name} COLOR_0 format")
        for n in nrm:
            length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
            if abs(length - 1.0) > 0.03:
                bad_normals += 1
        for p, pn in zip(pos, pan):
            pid = int(pn[0])
            used_panels.add(pid)
            if str(pid) not in meta["panels"]:
                fail(f"{path.name} panel {pid} not in meta panels")
            bounds[0] = min(bounds[0], p[0]); bounds[1] = max(bounds[1], p[0])
            bounds[2] = min(bounds[2], p[1]); bounds[3] = max(bounds[3], p[1])
            bounds[4] = min(bounds[4], p[2]); bounds[5] = max(bounds[5], p[2])
        flat = [int(v[0]) for v in idx]
        if len(flat) % 3:
            fail(f"{path.name} index count not multiple of 3")
        tris_total += len(flat) // 3
        for k in range(0, len(flat), 3):
            a, b, c = pos[flat[k]], pos[flat[k + 1]], pos[flat[k + 2]]
            ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            cr = (ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0])
            if cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2] < 1e-12:
                degen += 1
    if bad_normals:
        fail(f"{path.name} {bad_normals} non-unit normals")
    else:
        ok(f"{path.name} normals unit (<=0.03)")
    if degen:
        fail(f"{path.name} degenerate triangles={degen}")
    else:
        ok(f"{path.name} triangles={tris_total} degenerate=0 panels={sorted(used_panels)}")
    missing_panels = [k for k in meta["panels"] if int(k) not in used_panels]
    if missing_panels:
        fail(f"{path.name} panels missing {missing_panels}")
    if len(gltf.get("extensionsUsed", [])) and "KHR_mesh_quantization" not in gltf["extensionsUsed"]:
        fail(f"{path.name} missing KHR_mesh_quantization declaration")
    return nbytes, bounds, tris_total


def check_placement(bounds, meta):
    xmin, xmax, ymin, ymax, zmin, zmax = bounds
    lx0, lz0, lx1, lz1 = EXPECTED_LOCAL_BOUNDS
    over = max(lx0 - xmin, xmax - lx1, lz0 - zmin, zmax - lz1, 0.0)
    if over >= FOOTPRINT_TOL_M:
        fail(f"XZ bounds {tuple(round(v, 3) for v in (xmin, xmax, zmin, zmax))} exceed footprint bounds by {over:.3f} m")
    else:
        ok(f"XZ bounds stay inside footprint bounds (overflow {over:.3f} m < 1 m)")
    if abs(ymin - EXPECTED_Y_MIN) > 0.02:
        fail(f"y_min={ymin:.4f} expected {EXPECTED_Y_MIN}")
    span = ymax - ymin
    if abs(span - EXPECTED_HEIGHT_M) > 0.05:
        fail(f"height span {span:.4f} != {EXPECTED_HEIGHT_M}")
    else:
        ok(f"y={ymin:.3f}..{ymax:.3f} span={span:.3f} m, meta height_m={meta['height_m']}")
    top_elev = EXPECTED_ANCHOR + ymax
    if abs(top_elev - INEGI_SURFACE_MAX_INSIDE) > 0.35:
        fail(f"top elevation {top_elev:.2f} differs from INEGI surface max {INEGI_SURFACE_MAX_INSIDE}")
    else:
        ok(f"top elevation {top_elev:.2f} matches INEGI surface max {INEGI_SURFACE_MAX_INSIDE:.2f}")
    if not (ymin < 0.0 < ymax):
        fail("datum y=0 not inside model vertical range")
    else:
        ok(f"base datum y=0 at support {EXPECTED_ANCHOR:.2f} m; faldon reaches {EXPECTED_ANCHOR + ymin:.2f} m")


def check_index_and_city(meta):
    idx_path = LANDMARKS / "index.json"
    if idx_path.is_file():
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        rows = [r for r in idx if isinstance(r, dict) and r.get("id") == SITE]
        if len(rows) != 1:
            fail(f"index.json entries for {SITE}: {len(rows)}")
        else:
            row = rows[0]
            if row.get("model") is not True or row.get("height_m") != meta["height_m"]:
                fail("index.json model/height_m")
            if row.get("heading_deg") != meta["heading_deg"]:
                fail("index.json heading mismatch")
            if row.get("center") != meta["center"]:
                fail("index.json center mismatch")
            desc = row.get("description")
            if (not isinstance(desc, str) or not desc.strip() or len(desc) > 350
                    or "\u2014" in desc or "\u2013" in desc):
                fail(f"index.json description invalid or >350 chars: {len(desc) if isinstance(desc, str) else 'missing'}")
            else:
                ok(f"index.json description {len(desc)} chars <= 350")
            if "55 m" not in desc or "Sinfra" not in desc or "base más baja" not in desc:
                fail("index.json description must explain 55 m arches from lowest base per Sinfra")
            ok("index.json entry matches meta")
    city_path = ROOT / "ciudad.json"
    if city_path.is_file():
        city = json.loads(city_path.read_text(encoding="utf-8"))
        m = (city.get("modelos") or {}).get(SITE) or {}
        if m.get("semianchoM") != 44 or m.get("edificiosTapados") != HIDE_IDS:
            fail(f"ciudad.json modelos[{SITE}]={m}")
        else:
            ok("ciudad.json modelos entry semianchoM=44 edificiosTapados=[174857]")


def main():
    meta_path = OUT / "meta.json"
    if not meta_path.is_file():
        fail("missing meta.json")
        return 1
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not check_meta(meta):
        return 1
    check_orientation(meta)
    res0 = check_glb(0, meta)
    res1 = check_glb(1, meta)
    if res0 and res1:
        # same axis, center and height: bounds y and height identical; top same
        if abs(res0[1][3] - res1[1][3]) > 0.01 or abs(res0[1][2] - res1[1][2]) > 0.01:
            fail(f"lod0/lod1 height mismatch: {res0[1][2:4]} vs {res1[1][2:4]}")
        else:
            ok(f"lod0/lod1 same height y={res0[1][2]:.3f}..{res0[1][3]:.3f}")
        check_placement(res1[1], meta)
    check_index_and_city(meta)
    if FAILS:
        print(f"RESULT FAIL {len(FAILS)}")
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
