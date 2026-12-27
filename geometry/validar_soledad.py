#!/usr/bin/env python3
"""Valida el modelo de la Basílica de la Soledad: contrato, peso, base, altura,
normales, texturas, planta, giro e integración con índice y ciudad.

Uso desde la raíz del repo (con el venv del proyecto para PMTiles/Shapely):
  python3 geometry/validar_soledad.py
Salida: RESULT PASS o RESULT FAIL con código 1.
"""
from __future__ import annotations

import json
import math
import re
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LANDMARK_DIR = ROOT / "public" / "landmarks" / "soledad"
INDEX = ROOT / "public" / "landmarks" / "index.json"
CIUDAD = ROOT / "ciudad.json"
OSM = ROOT / "pipeline" / "source" / "osm_lugares.json"
PMTILES = ROOT / "public" / "data" / "city.pmtiles"

SITE_ID = "soledad"
OSM_WAY_ID = 155296070
BUILDING_ID = 174106
NEIGHBORS = (174105, 174099)
CENTER = (-96.7301915, 17.0635006)
R_EARTH = 6378137.0
EXPECTED_HEADING = 9.5549
EXPECTED_HEIGHT = 24.6
SIZE_LIMITS = {0: 110 * 1024, 1: 250 * 1024}
BOUNDS_TOL_M = 1.0
ANGLE_TOL_DEG = 1.0

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("OK", msg)


# ---------------------------------------------------------------------------
# Geometry helpers

def lonlat_to_local(lon, lat, lon0=CENTER[0], lat0=CENTER[1]):
    """ENU conformal Mercator metres relative to CENTER: (east, north)."""
    scale = R_EARTH * math.cos(math.radians(lat0))
    x0 = math.radians(lon0)
    y0 = math.log(math.tan(math.pi / 4.0 + math.radians(lat0) / 2.0))
    x = math.radians(lon)
    y = math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))
    return scale * (x - x0), scale * (y - y0)


def enu_to_model(e, n, heading_deg):
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    return e * c - n * s, -e * s - n * c


def model_to_enu(x, z, heading_deg):
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    return x * c - z * s, -x * s - z * c


def parse_glb(path):
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path.name}: bad magic")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError(f"{path.name}: bad header")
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
        raise ValueError(f"{path.name}: buffer byteLength exceeds BIN")
    return gltf, blob, len(data)


COMP_SIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
COMP_FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}


def read_accessor(gltf, blob, index, normalized=True):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    size = COMP_SIZE[comp]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", size * width)
    fmt = COMP_FMT[comp]
    values = []
    for i in range(acc["count"]):
        row = struct.unpack_from("<" + fmt * width, blob, start + i * stride)
        values.append(row if width > 1 else row[0])
    if normalized and acc.get("normalized", False):
        out = []
        for row in values:
            seq = row if isinstance(row, tuple) else (row,)
            conv = []
            for c in seq:
                if comp == 5120:
                    conv.append(max(c / 127.0, -1.0))
                elif comp == 5122:
                    conv.append(max(c / 32767.0, -1.0))
                elif comp == 5121:
                    conv.append(c / 255.0)
                elif comp == 5123:
                    conv.append(c / 65535.0)
                else:
                    conv.append(float(c))
            out.append(tuple(conv) if isinstance(row, tuple) else conv[0])
        values = out
    return acc, values


def png_decode(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bad PNG signature")
    off = 8
    idat = bytearray()
    width = height = None
    while off + 12 <= len(data):
        length = struct.unpack_from(">I", data, off)[0]
        tag = data[off + 4:off + 8]
        payload = data[off + 8:off + 8 + length]
        if len(payload) != length or off + 12 + length > len(data):
            raise ValueError("truncated PNG chunk")
        crc = struct.unpack_from(">I", data, off + 8 + length)[0]
        if crc != zlib.crc32(tag + payload) & 0xFFFFFFFF:
            raise ValueError("bad PNG crc")
        if tag == b"IHDR":
            width, height, depth, color, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", payload
            )
            if depth != 8 or color != 2 or interlace != 0:
                raise ValueError(f"unsupported PNG {depth=} {color=} {interlace=}")
        elif tag == b"IDAT":
            idat.extend(payload)
        elif tag == b"IEND":
            break
        off += 12 + length
    if not width or not height or not idat:
        raise ValueError("missing PNG data")
    raw = zlib.decompress(bytes(idat))
    stride = width * 3
    if len(raw) != (stride + 1) * height:
        raise ValueError("bad PNG scanlines")
    rows = []
    prev = bytearray(stride)
    pos = 0
    for _y in range(height):
        mode = raw[pos]
        scan = raw[pos + 1:pos + 1 + stride]
        pos += stride + 1
        recon = bytearray(stride)
        for x in range(stride):
            a = recon[x - 3] if x >= 3 else 0
            b = prev[x]
            c = prev[x - 3] if x >= 3 else 0
            if mode == 0:
                val = scan[x]
            elif mode == 1:
                val = scan[x] + a
            elif mode == 2:
                val = scan[x] + b
            elif mode == 3:
                val = scan[x] + ((a + b) // 2)
            elif mode == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                val = scan[x] + pr
            else:
                raise ValueError(f"bad PNG filter {mode}")
            recon[x] = val & 255
        rows.append(bytes(recon))
        prev = recon
    return width, height, b"".join(rows)


def mean_rgb(rgb):
    n = len(rgb) // 3
    return tuple(sum(rgb[i::3]) / n for i in range(3))


# ---------------------------------------------------------------------------
# PMTiles extraction (optional but expected in the project venv)

def deg2num(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    lr = math.radians(lat)
    y = int((1.0 - math.log(math.tan(lr) + 1.0 / math.cos(lr)) / math.pi) / 2.0 * n)
    return x, y


def pmtiles_buildings(ids):
    import gzip
    import mapbox_vector_tile
    from pmtiles.reader import MmapSource, Reader

    found = {}
    with open(PMTILES, "rb") as fp:
        reader = Reader(MmapSource(fp))
        z = int(reader.metadata()["maxzoom"])
        tx0, ty0 = deg2num(CENTER[0], CENTER[1], z)
        n = 2 ** z
        for tx in range(tx0 - 1, tx0 + 2):
            for ty in range(ty0 - 1, ty0 + 2):
                raw = reader.get(z, tx, ty)
                if not raw:
                    continue
                if raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                layers = mapbox_vector_tile.decode(raw, default_options={"y_coord_down": True})
                ld = layers.get("buildings")
                if not ld:
                    continue
                ext = ld.get("extent", 4096)
                for feat in ld["features"]:
                    fid = feat.get("id")
                    if fid not in ids:
                        continue
                    geom = feat.get("geometry")
                    rings = []
                    if geom["type"] == "Polygon":
                        rings = [geom["coordinates"][0]]
                    elif geom["type"] == "MultiPolygon":
                        rings = [p[0] for p in geom["coordinates"]]
                    for ring in rings:
                        pts = []
                        for px, py in ring:
                            lon = (tx + px / ext) / n * 360.0 - 180.0
                            lat = math.degrees(math.atan(math.sinh(
                                math.pi * (1.0 - 2.0 * (ty + py / ext) / n)
                            )))
                            pts.append(lonlat_to_local(lon, lat))
                        found.setdefault(int(fid), []).append(pts)
    return found


def polygon_mrr_long_bearing(pts):
    """Length-weighted dominant axis bearing (0..180) in ENU from closed ring."""
    sw = cw = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 2.0:
            continue
        bearing = math.degrees(math.atan2(dx, dy)) % 180.0
        r = math.radians(bearing * 4.0)
        sw += length * math.sin(r)
        cw += length * math.cos(r)
    return (math.degrees(math.atan2(sw, cw)) / 4.0) % 90.0


def footprint_bounds(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def point_seg_dist(p, a, b):
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def point_ring_dist(p, ring):
    n = len(ring)
    return min(point_seg_dist(p, ring[i], ring[(i + 1) % n]) for i in range(n))


def ring_dist(pts, ring):
    return max(point_ring_dist(p, ring) for p in pts)


def check_contract(lod, meta):
    path = LANDMARK_DIR / f"lod{lod}.glb"
    if not path.is_file():
        fail(f"{path} missing")
        return None
    gltf, blob, nbytes = parse_glb(path)
    if nbytes >= SIZE_LIMITS[lod]:
        fail(f"lod{lod} size {nbytes} >= {SIZE_LIMITS[lod]}")
    else:
        ok(f"lod{lod} size {nbytes} < {SIZE_LIMITS[lod]} bytes")

    node = gltf["nodes"][0]
    if any(k in node for k in ("matrix", "translation", "rotation", "scale")):
        fail(f"lod{lod} node is not identity: {node}")
    else:
        ok(f"lod{lod} node identity (no matrix/translation/rotation/scale)")

    if gltf.get("images") is None or not gltf["images"]:
        fail(f"lod{lod} missing embedded textures")
        return None
    decoded = {}
    for i, im in enumerate(gltf["images"]):
        if "uri" in im or "bufferView" not in im or im.get("mimeType") != "image/png":
            fail(f"lod{lod} image {i} is not embedded PNG")
            continue
        view = gltf["bufferViews"][im["bufferView"]]
        data = blob[view["byteOffset"]:view["byteOffset"] + view["byteLength"]]
        try:
            w, h, rgb = png_decode(data)
        except Exception as exc:
            fail(f"lod{lod} image {i} decode: {exc}")
            continue
        if w & (w - 1) or h & (h - 1):
            fail(f"lod{lod} image {i} non power-of-two {w}x{h}")
        decoded[i] = (im.get("name"), w, h, rgb, len(data))
    if len(decoded) != len(gltf["images"]):
        return None
    ok(f"lod{lod} {len(decoded)} embedded PNG textures power-of-two")

    # Texture palette / light stone checks (claro en visor, sin mostaza ni teja naranja)
    ranges = {
        "cantera_verde": (168, 198, 166, 196, 140, 170),
        "cantera_crema": (240, 255, 218, 240, 172, 198),
        "madera": (160, 210, 120, 175, 85, 135),
        "ventana": (100, 170, 110, 180, 120, 190),
        "azulejo": (88, 132, 102, 146, 110, 152),
        "boveda": (205, 245, 200, 240, 185, 228),
        "metal": (110, 180, 95, 165, 70, 130),
        "ladrillo": (155, 205, 95, 138, 70, 112),
        "encalado": (220, 252, 216, 248, 205, 242),
        "azulejo_torre": (145, 190, 142, 186, 112, 158),
        "campanario": (135, 172, 128, 165, 112, 150),
        "nicho_fondo": (226, 255, 204, 230, 166, 192),
    }
    for n, (name, w, h, rgb, nbytes) in decoded.items():
        mean = mean_rgb(rgb)
        lo_hi = ranges.get(name)
        if not lo_hi:
            fail(f"lod{lod} unexpected texture {name}")
            continue
        lo = (lo_hi[0], lo_hi[2], lo_hi[4])
        hi = (lo_hi[1], lo_hi[3], lo_hi[5])
        if not all(lo[k] <= mean[k] <= hi[k] for k in range(3)):
            fail(f"lod{lod} texture {name} mean {tuple(round(v, 1) for v in mean)} outside {lo}..{hi}")
        if min(rgb) < 35:
            fail(f"lod{lod} texture {name} too dark min={min(rgb)}")
    by_name = {v[0]: v for v in decoded.values()}
    green_mean = mean_rgb(by_name["cantera_verde"][3])
    crema_mean = mean_rgb(by_name["cantera_crema"][3])
    if not (abs(green_mean[1] - green_mean[0]) <= 8 and green_mean[1] > green_mean[2] + 15
            and green_mean[0] > green_mean[2] + 15):
        fail(f"lod{lod} stone not grey-green beige (lime-green?) {green_mean}")
    if not (crema_mean[0] > crema_mean[1] > crema_mean[2] and crema_mean[2] >= 170
            and 55 <= crema_mean[0] - crema_mean[2] <= 82):
        fail(f"lod{lod} cream stone not bright pinkish cream (mustard/dark?) {crema_mean}")
    az_t_rgb = by_name["azulejo_torre"][3]
    n_blue = sum(1 for i in range(0, len(az_t_rgb), 3) if az_t_rgb[i + 2] > az_t_rgb[i] + 25)
    n_yel = sum(1 for i in range(0, len(az_t_rgb), 3) if az_t_rgb[i] > az_t_rgb[i + 2] + 60)
    n_wht = sum(1 for i in range(0, len(az_t_rgb), 3)
                if min(az_t_rgb[i], az_t_rgb[i + 1], az_t_rgb[i + 2]) > 220)
    if n_blue < 300 or n_yel < 300 or n_wht < 100:
        fail(f"lod{lod} tower azulejo not yellow/blue/white zigzag (liso dorado?) "
             f"blue={n_blue} yel={n_yel} wht={n_wht}")
    az_mean = mean_rgb(by_name["azulejo"][3])
    target_az = (114, 126, 134)
    if any(abs(az_mean[k] - target_az[k]) > 20 for k in range(3)):
        fail(f"lod{lod} worn azulejo mean {az_mean} far from worn blue-grey target {target_az}")
    else:
        ok(f"lod{lod} azulejo gastado mean={tuple(round(v, 1) for v in az_mean)} target {target_az}")
    ok(f"lod{lod} verde_beige={tuple(round(v, 1) for v in green_mean)} crema={tuple(round(v, 1) for v in crema_mean)}")

    panels_meta = {int(k) for k in meta["panels"]}
    panels_seen = set()
    xs, ys, zs = [], [], []
    tris = 0
    verts = None
    for prim in gltf["meshes"][0]["primitives"]:
        attrs = prim.get("attributes", {})
        for req in ("POSITION", "NORMAL", "_PANEL", "TEXCOORD_0", "COLOR_0"):
            if req not in attrs:
                fail(f"lod{lod} primitive missing {req}")
                return None
        if prim.get("mode", 4) != 4 or "indices" not in prim:
            fail(f"lod{lod} primitive not indexed triangles")
            return None
        pacc, pos = read_accessor(gltf, blob, attrs["POSITION"], normalized=True)
        nacc, nrm = read_accessor(gltf, blob, attrs["NORMAL"], normalized=True)
        uacc, uv = read_accessor(gltf, blob, attrs["TEXCOORD_0"], normalized=True)
        cacc, col = read_accessor(gltf, blob, attrs["COLOR_0"], normalized=True)
        pac, pan = read_accessor(gltf, blob, attrs["_PANEL"], normalized=False)
        iacc, ind = read_accessor(gltf, blob, prim["indices"], normalized=False)
        if pacc["componentType"] != 5126:
            fail(f"lod{lod} POSITION must be float32 with identity node")
        if pac["componentType"] != 5121 or pac.get("normalized", False) or pac["type"] != "SCALAR":
            fail(f"lod{lod} _PANEL must be uint8 scalar non-normalized")
        if cacc["componentType"] != 5121 or not cacc.get("normalized") or cacc["type"] != "VEC4":
            fail(f"lod{lod} COLOR_0 must be uint8 normalized VEC4")
        if uacc["type"] != "VEC2":
            fail(f"lod{lod} TEXCOORD_0 type")
        if not (len(pos) == len(nrm) == len(uv) == len(col) == len(pan)):
            fail(f"lod{lod} attribute counts mismatch")
            return None
        verts = len(pos) if verts is None else verts
        if len(ind) % 3:
            fail(f"lod{lod} index count not multiple of 3")
        tris += len(ind) // 3
        if max(ind) >= len(pos):
            fail(f"lod{lod} index out of range")
            return None
        for n in nrm:
            if not all(math.isfinite(c) for c in n):
                fail(f"lod{lod} non-finite normal")
                break
            length = math.sqrt(sum(c * c for c in n))
            if abs(length - 1.0) > 0.03:
                fail(f"lod{lod} non-unit normal {length}")
                break
        for p in pos:
            if not all(math.isfinite(c) for c in p):
                fail(f"lod{lod} non-finite position")
                break
            xs.append(p[0]); ys.append(p[1]); zs.append(p[2])
        for u in uv:
            if not (math.isfinite(u[0]) and math.isfinite(u[1])):
                fail(f"lod{lod} non-finite UV")
                break
        for pv in pan:
            if int(pv) not in panels_meta:
                fail(f"lod{lod} panel {pv} not in meta")
            panels_seen.add(int(pv))
        # vertex color AO sanity
        gray = [(c[0] + c[1] + c[2]) / 3.0 * 255.0 for c in col]
        if min(gray) < 150:
            fail(f"lod{lod} baked AO too dark min={min(gray):.1f}")
        if max(gray) - min(gray) < 8:
            fail(f"lod{lod} baked AO too flat")
    if panels_seen != panels_meta:
        fail(f"lod{lod} panel ids seen {sorted(panels_seen)} != meta {sorted(panels_meta)}")
    else:
        ok(f"lod{lod} panels {sorted(panels_seen)} ok")

    y_min, y_max = min(ys), max(ys)
    if abs(y_min) > 1e-3 or abs(meta.get("base_y", 1)) > 1e-9:
        fail(f"lod{lod} base y_min={y_min:.4f} expected 0")
    else:
        ok(f"lod{lod} base y=0")
    if abs(y_max - EXPECTED_HEIGHT) > 1e-2 or abs(y_min - meta.get("y_min", -999)) > 1e-3 or abs(y_max - meta.get("y_max", -999)) > 1e-3:
        fail(f"lod{lod} y={y_min:.4f}..{y_max:.4f} != meta y_min/y_max / {EXPECTED_HEIGHT}")
    else:
        ok(f"lod{lod} y={y_min:.4f}..{y_max:.4f} matches meta y_min/y_max ({EXPECTED_HEIGHT} m)")
    gb = (min(xs), max(xs), min(zs), max(zs))
    ok(f"lod{lod} XZ bounds x={gb[0]:.2f}..{gb[1]:.2f} z={gb[2]:.2f}..{gb[3]:.2f}")
    return {
        "bytes": nbytes, "verts": verts, "tris": tris, "bounds": gb,
        "y_min": y_min, "y_max": y_max,
    }


def main():
    if not META_PATH_ok():
        return 1
    meta = json.loads((LANDMARK_DIR / "meta.json").read_text(encoding="utf-8"))
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    ciudad = json.loads(CIUDAD.read_text(encoding="utf-8"))
    entry = next((row for row in index if row.get("id") == SITE_ID), None)
    if entry is None:
        fail(f"{SITE_ID} missing from landmarks/index.json")
        return finish()

    # metadata / contract
    if meta.get("id") != SITE_ID or meta.get("city_id") != "oaxaca":
        fail(f"meta id/city_id incorrect: {meta.get('id')} {meta.get('city_id')}")
    for req in ("height_m", "height_source", "hide_ids", "license", "attribution", "center", "panels"):
        if req not in meta:
            fail(f"meta missing {req}")
    if meta.get("height_m") is not None or meta.get("height_m") != entry.get("height_m"):
        fail(f"meta height_m must be null and equal to index height_m, got {meta.get('height_m')}")
    if meta.get("height_source") is not None:
        fail(f"height_source must be null when height_m is null, got {meta.get('height_source')}")
    if "INEGI" not in str(meta.get("height_note", "")):
        fail("height_note must cite INEGI measurement")
    if meta.get("license") != "CC-BY-4.0":
        fail(f"license {meta.get('license')}")
    if meta.get("hide_ids") != [BUILDING_ID]:
        fail(f"hide_ids {meta.get('hide_ids')} must be [{BUILDING_ID}] only")
    else:
        ok("hide_ids == [174106]; neighbors 174105 and 174099 stay visible")
    if any(x in (meta.get("hide_ids") or []) for x in NEIGHBORS):
        fail("neighbor building hidden")
    if meta.get("units") != "m" or meta.get("up") != "Y" or meta.get("base_y") != 0:
        fail("units/up/base_y wrong")
    if meta.get("attributes") != ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]:
        fail("attributes mismatch with GLB")
    if meta.get("lod0") != "lod0.glb" or meta.get("lod1") != "lod1.glb":
        fail("lod filenames")
    if meta.get("center") != entry.get("center"):
        fail(f"center mismatch meta={meta.get('center')} index={entry.get('center')}")
    if abs(meta.get("heading_deg", -999) - entry.get("heading_deg", -999)) > 1e-6:
        fail("heading mismatch between meta and index")
    if entry.get("height_m") is not None:
        fail("index height_m must be null (no published height)")
    if entry.get("model") is not True:
        fail("index model must be true")
    desc = entry.get("description", "")
    if "medida por este proyecto con el modelo de superficie de INEGI" not in desc:
        fail("description must include the INEGI measurement phrase")
    if any(ch in desc for ch in ("\u2014", "\u2013")):
        fail("description has long dash")
    sentences = [s for s in re.split(r"(?<!\d)\.(?!\d)", desc.strip()) if s.strip()]
    if len(sentences) > 3:
        fail(f"description too long ({len(sentences)} sentences)")
    elif len(desc) > 350:
        fail(f"description exceeds 350 chars ({len(desc)})")
    else:
        ok(f"index description ok ({len(sentences)} sentences, {len(desc)} chars, no long dashes)")
    modelos = ciudad.get("modelos", {})
    if SITE_ID not in modelos:
        fail(f"ciudad.json modelos missing {SITE_ID}")
    else:
        m = modelos[SITE_ID]
        if m.get("edificiosTapados") != [BUILDING_ID]:
            fail(f"ciudad modelos edificiosTapados={m.get('edificiosTapados')}")
        else:
            ok("ciudad.json modelos soledad edificiosTapados=[174106]")

    # OSM footprint, centroid, heading
    osm = json.loads(OSM.read_text(encoding="utf-8"))
    way = next((e for e in osm.get("elements", [])
                if e.get("type") == "way" and e.get("id") == OSM_WAY_ID), None)
    if way is None:
        fail("OSM way 155296070 missing")
        return finish()
    ring_ll = [(p["lon"], p["lat"]) for p in way["geometry"]]
    ring_enu = [lonlat_to_local(lon, lat) for lon, lat in ring_ll[:-1]]
    # area centroid
    area = cx = cy = 0.0
    n = len(ring_enu)
    for i in range(n):
        x1, y1 = ring_enu[i]
        x2, y2 = ring_enu[(i + 1) % n]
        cr = x1 * y2 - x2 * y1
        area += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    area *= 0.5
    cx /= 6.0 * area
    cy /= 6.0 * area
    if math.hypot(cx, cy) > 0.5:
        fail(f"meta center {CENTER} offset {math.hypot(cx, cy):.3f} m from footprint centroid")
    else:
        ok(f"center within {math.hypot(cx, cy):.3f} m of OSM footprint centroid")

    heading_osm = polygon_mrr_long_bearing(ring_enu)
    if abs(meta["heading_deg"] - heading_osm) > 0.05:
        fail(f"heading {meta['heading_deg']} vs OSM sides {heading_osm:.4f}")
    else:
        ok(f"heading {meta['heading_deg']:.4f} from OSM footprint sides ({heading_osm:.4f})")

    # model footprint in model frame (same transform as generator)
    model_ring = [enu_to_model(e, nn, meta["heading_deg"]) for e, nn in ring_enu]
    mb = footprint_bounds(model_ring)
    ok(f"OSM footprint model bounds x={mb[0]:.2f}..{mb[1]:.2f} z={mb[2]:.2f}..{mb[3]:.2f}")

    # PMTiles real building cross-check
    try:
        found = pmtiles_buildings({BUILDING_ID, *NEIGHBORS})
        if BUILDING_ID not in found:
            fail(f"building {BUILDING_ID} not found in city.pmtiles")
        else:
            bpts = found[BUILDING_ID][0]
            # building centroid
            ba = bcx = bcy = 0.0
            for i in range(len(bpts)):
                x1, y1 = bpts[i]
                x2, y2 = bpts[(i + 1) % len(bpts)]
                cr = x1 * y2 - x2 * y1
                ba += cr
                bcx += (x1 + x2) * cr
                bcy += (y1 + y2) * cr
            ba *= 0.5
            bcx /= 6.0 * ba
            bcy /= 6.0 * ba
            if math.hypot(bcx, bcy) > 0.5:
                fail(f"pmtiles building centroid offset {math.hypot(bcx, bcy):.3f} m")
            else:
                ok(f"pmtiles 174106 centroid offset {math.hypot(bcx, bcy):.3f} m")
            heading_pm = polygon_mrr_long_bearing(bpts)
            dangle = abs(meta["heading_deg"] - heading_pm)
            if dangle >= ANGLE_TOL_DEG:
                fail(f"orientation error {dangle:.3f} deg >= {ANGLE_TOL_DEG} vs pmtiles 174106 (heading {heading_pm:.3f})")
            else:
                ok(f"orientation vs pmtiles 174106: model heading={meta['heading_deg']:.3f} real={heading_pm:.3f} diff={dangle:.3f} deg < 1")
            # vertex distance between pmtiles building and OSM/model footprint
            model_enu = [model_to_enu(x, z, meta["heading_deg"]) for x, z in model_ring]
            d1 = ring_dist(bpts, model_enu)
            d2 = ring_dist(model_enu, bpts)
            hd = max(d1, d2)
            if hd >= BOUNDS_TOL_M:
                fail(f"footprint vertex error vs pmtiles 174106 = {hd:.3f} m >= 1 m")
            else:
                ok(f"footprint matches pmtiles 174106 within {hd:.3f} m (< 1 m)")
            # neighbors present in data and not hidden
            for nid in NEIGHBORS:
                if nid not in found:
                    fail(f"neighbor {nid} not found in city.pmtiles")
                elif nid in meta["hide_ids"]:
                    fail(f"neighbor {nid} hidden")
            if all(nid in found for nid in NEIGHBORS):
                ok("neighbors 174105 and 174099 present in city.pmtiles and visible")
    except ImportError as exc:
        fail(f"validator PMTiles dependencies unavailable: {exc}")

    # GLB files
    stats = {}
    for lod in (0, 1):
        stats[lod] = check_contract(lod, meta)
    if stats.get(0) and stats.get(1):
        y0, y1 = stats[0]["y_max"], stats[1]["y_max"]
        if abs(y0 - y1) > 0.01:
            fail(f"LOD heights differ {y0} {y1}")
        else:
            ok("lod0 and lod1 share height and origin")
        b0, b1 = stats[0]["bounds"], stats[1]["bounds"]
        c0 = ((b0[0] + b0[1]) * 0.5, (b0[2] + b0[3]) * 0.5)
        c1 = ((b1[0] + b1[1]) * 0.5, (b1[2] + b1[3]) * 0.5)
        if math.hypot(c0[0] - c1[0], c0[1] - c1[1]) > 0.25:
            fail(f"LOD plan centres differ {c0} {c1}")
        else:
            ok(f"LOD plan centres agree within {math.hypot(c0[0]-c1[0], c0[1]-c1[1]):.3f} m")
        # model vertices XZ within footprint buffered 1 m (overflow check on bounds)
        gb = b1  # lod1 has largest bounds
        overflow = max(
            mb[0] - gb[0], gb[1] - mb[1], mb[2] - gb[2], gb[3] - mb[3], 0.0
        )
        if overflow >= BOUNDS_TOL_M:
            fail(f"model bounds exceed footprint by {overflow:.3f} m >= 1 m")
        else:
            ok(f"model bounds stay within footprint tolerance, overflow {overflow:.3f} m (< 1 m)")
        ok(f"tris lod0={stats[0]['tris']} lod1={stats[1]['tris']} verts={stats[0]['verts']}/{stats[1]['verts']}")

    return finish()


def META_PATH_ok():
    if not (LANDMARK_DIR / "meta.json").is_file():
        fail("meta.json missing")
        return False
    if not (LANDMARK_DIR / "lod0.glb").is_file() or not (LANDMARK_DIR / "lod1.glb").is_file():
        fail("lod0.glb or lod1.glb missing")
        return False
    return True


def finish():
    if FAILS:
        print(f"RESULT FAIL ({len(FAILS)} failures)")
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
