#!/usr/bin/env python3
"""Valida contrato GLB, peso, base, altura, normales, giro y metadatos de Santo Domingo.

Solo biblioteca estandar. Uso: python3 geometry/validar_santo-domingo.py
"""
from __future__ import annotations

import json
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDMARKS = ROOT / "public" / "landmarks"
SITE = LANDMARKS / "santo-domingo"
EXPECTED_CENTER = (-96.7229537, 17.0660707)
EXPECTED_HEADING = 8.57
EXPECTED_HEIGHT = 35.0
EXPECTED_HIDE_IDS = [176895, 177051]
EXPECTED_PANELS = {
    "0": "cantera", "1": "cantera_lisa", "2": "azulejo", "3": "teja",
    "4": "madera", "5": "hueco", "6": "ventana", "7": "ventana_arco",
    "8": "puerta", "9": "arcada", "10": "piso", "11": "bifora",
    "12": "relieve", "13": "relieve_arco", "14": "nicho", "15": "campana",
    "16": "cantera_campanario", "17": "azotea", "18": "campanario", "19": "bronce",
}
EXPECTED_TEX = {
    "stone": (128, 128, 2), "dressed": (64, 64, 2), "azulejo": (64, 64, 2),
    "teja": (64, 64, 2), "madera": (32, 32, 2), "ventana": (64, 64, 2),
    "ventana_arco": (64, 64, 6), "puerta": (64, 64, 6),
    "arcada": (128, 64, 2), "piso": (32, 32, 2),
    "bifora": (64, 64, 6), "relieve": (64, 64, 2),
    "relieve_arco": (64, 64, 6), "nicho": (64, 64, 6), "campana": (64, 64, 6),
    "cantera_campanario": (64, 64, 2), "azotea": (64, 64, 2), "campanario": (64, 64, 2),
}
CUTOUT_PANELS = (7, 8, 11, 13, 14, 15)
N_PANELS = 20
N_TEX = 18
EXPECTED_PANEL_SETS = {
    0: set(range(16)) - {5} | {18},
    1: set(range(20)) - {18},
}
# Valores de la huella OSM/PMTiles en el marco del modelo (ver script de evidencia).
FOOTPRINT_BOUNDS = (-72.49, 66.78, -84.02, 73.47)  # xmin, xmax, zmin, zmax
PM_HEADINGS = (8.5457, 8.7060)
PM_CENTROID_LL = (-96.722954, 17.0660707)
PM_CORNERS_ENU = [
    (-32.155, -22.216), (30.162, -31.580),
    (23.216, -77.806), (-39.101, -68.441),
]
MODEL_ENVELOPE = [(-28.522, 26.706), (34.570, 26.706), (34.570, 73.464), (-28.522, 73.464)]
SIZE_LIMITS = {"lod0.glb": 110_000, "lod1.glb": 250_000}
PART_BOXES = {
    "torreN": ((-29.5, -20.5), (26.3, 34.8)),
    "torreS": ((-29.5, -20.5), (43.0, 51.5)),
    "portada": ((-29.6, -27.4), (35.0, 42.7)),
    "nave": ((-21.0, -20.0), (38.5, 39.5)),
    "cruce": ((9.0, 23.0), (32.0, 46.0)),
    "capilla_cupula": ((-8.0, 5.0), (55.0, 69.0)),
    "capilla_techo": ((-20.5, -19.0), (51.0, 52.0)),
    "exconv_techo": ((-60.0, 20.0), (-70.0, -30.0)),
    "exconv_ala_este": ((56.5, 67.5), (-28.0, 52.0)),
}
EXPECTED_TOPS = {
    "torreN": 35.0, "torreS": 35.0, "portada": 26.0, "nave": 19.9,
    "cruce": 22.0, "capilla_cupula": 20.0, "capilla_techo": 15.95,
    "exconv_techo": 13.5, "exconv_ala_este": 15.1,
}

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("OK", msg)


def check(cond, msg):
    if cond:
        ok(msg)
    else:
        fail(msg)


def haversine_m(lon1, lat1, lon2, lat2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def no_paths(text):
    if not isinstance(text, str):
        return False
    t = text.strip()
    return not (t.startswith("/") or t.startswith("~") or "\\" in t or "file://" in t.lower())


def check_png(data, expected_name):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False, "sin firma PNG"
    pos = 8
    width = height = bit = ctype = None
    idat = bytearray()
    seen_iend = False
    while pos + 8 <= len(data):
        ln, tag = struct.unpack(">I4s", data[pos:pos + 8])
        payload = data[pos + 8:pos + 8 + ln]
        crc = struct.unpack(">I", data[pos + 8 + ln:pos + 12 + ln])[0]
        if zlib.crc32(tag + payload) & 0xFFFFFFFF != crc:
            return False, f"CRC malo en {tag!r}"
        if tag == b"IHDR":
            width, height, bit, ctype, comp, filt, inter = struct.unpack(">IIBBBBB", payload)
        elif tag == b"IDAT":
            idat.extend(payload)
        elif tag == b"IEND":
            seen_iend = True
        pos += 12 + ln
    if width is None or not seen_iend:
        return False, "PNG incompleto"
    exp = EXPECTED_TEX.get(expected_name)
    if exp and (width, height, ctype) != exp:
        return False, f"PNG {width}x{height} tipo {ctype} != {exp}"
    channels = {2: 3, 6: 4}.get(ctype)
    if bit != 8 or channels is None:
        return False, f"PNG bit/color {bit}/{ctype}"
    try:
        raw = zlib.decompress(bytes(idat))
    except Exception as exc:
        return False, f"IDAT {exc}"
    if len(raw) != height * (1 + width * channels):
        return False, f"IDAT len {len(raw)}"
    return True, f"{width}x{height}"


def parse_glb(path):
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError("GLB truncado")
    magic, ver, total = struct.unpack("<4sII", data[:12])
    if magic != b"glTF" or ver != 2 or total != len(data):
        raise ValueError("cabecera GLB")
    jl, jt = struct.unpack("<I4s", data[12:20])
    if jt != b"JSON" or jl % 4:
        raise ValueError("chunk JSON")
    gltf = json.loads(data[20:20 + jl])
    bo = 20 + jl
    bl, bt = struct.unpack("<I4s", data[bo:bo + 8])
    if bt != b"BIN\x00" or bl % 4 or bo + 8 + bl != len(data):
        raise ValueError("chunk BIN")
    blob = data[bo + 8:bo + 8 + bl]
    return gltf, blob, len(data)


def has_uri(obj):
    if isinstance(obj, dict):
        if "uri" in obj:
            return True
        return any(has_uri(v) for v in obj.values())
    if isinstance(obj, list):
        return any(has_uri(v) for v in obj)
    return False


def read_accessor(gltf, blob, idx, normalized=True):
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[comp]
    size = struct.calcsize(fmt)
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    count = acc["count"]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    need = count * ncomp * size
    if off < 0 or off + need > len(blob) or need > bv["byteLength"]:
        raise ValueError("accessor fuera de rango")
    if normalized and acc.get("normalized", False):
        data = struct.unpack_from("<" + fmt * (count * ncomp), blob, off)
        scale = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}.get(comp, 1.0)
        vals = [v / scale for v in data]
    else:
        vals = list(struct.unpack_from("<" + fmt * (count * ncomp), blob, off))
    return [tuple(vals[i * ncomp:(i + 1) * ncomp]) for i in range(count)], acc


def model_to_enu(x, z, heading_deg):
    h = math.radians(heading_deg)
    return (x * math.cos(h) - z * math.sin(h),
            -(x * math.sin(h) + z * math.cos(h)))


def check_metadata():
    meta_path = SITE / "meta.json"
    check(meta_path.is_file(), "existe meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    required = {
        "version", "id", "name", "city_id", "center", "heading_deg", "height_m",
        "height_source", "author", "license", "units", "up", "base_y", "lod0",
        "lod1", "attributes", "panels", "hide_ids", "osm_way_id",
        "osm_relation_id", "source", "attribution", "notes", "y_min", "y_max",
    }
    check(set(meta) == required, "meta.json tiene exactamente las claves esperadas")
    check(meta.get("version") == 1, "meta.version = 1")
    check(meta.get("id") == "santo-domingo", "meta.id = santo-domingo")
    check("Santo Domingo" in str(meta.get("name", "")), "meta.name menciona Santo Domingo")
    check(meta.get("city_id") == "oaxaca", "meta.city_id = oaxaca")
    center = meta.get("center")
    check(isinstance(center, list) and len(center) == 2 and
          abs(center[0] - EXPECTED_CENTER[0]) < 1e-6 and
          abs(center[1] - EXPECTED_CENTER[1]) < 1e-6,
          f"meta.center = centroide de la huella {center}")
    check(abs(float(meta.get("heading_deg", 99)) - EXPECTED_HEADING) < 0.005,
          f"meta.heading_deg = {meta.get('heading_deg')}")
    check(abs(float(meta.get("height_m", 0)) - EXPECTED_HEIGHT) < 1e-6,
          "meta.height_m = 35.0")
    check(str(meta.get("height_source", "")).startswith("https://"), "meta.height_source es URL https")
    check(meta.get("author") and no_paths(str(meta.get("author"))), "meta.author sin rutas")
    check(meta.get("license") == "CC-BY-4.0", "meta.license = CC-BY-4.0")
    check(meta.get("units") == "m" and meta.get("up") == "Y" and meta.get("base_y") == 0,
          "meta.units/up/base_y = m/Y/0")
    check(meta.get("lod0") == "lod0.glb" and meta.get("lod1") == "lod1.glb", "meta lod0/lod1")
    check(meta.get("attributes") == ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"], "meta.attributes coincide con GLB")
    check(meta.get("panels") == EXPECTED_PANELS, "meta.panels = 16 paneles 0..15")
    check(sorted(meta.get("hide_ids", [])) == EXPECTED_HIDE_IDS,
          "meta.hide_ids = [176895, 177051]")
    check(meta.get("osm_way_id") == 121991411 and meta.get("osm_relation_id") == 2084422,
          "meta ids OSM de templo y exconvento")
    check("OpenStreetMap" in str(meta.get("source")) and "Overture" in str(meta.get("source")),
          "meta.source cita OSM y Overture")
    check("OpenStreetMap" in str(meta.get("attribution")) and "Overture" in str(meta.get("attribution")) and
          "INEGI" in str(meta.get("attribution")),
          "meta.attribution cita OSM, Overture e INEGI")
    for k, v in meta.items():
        if isinstance(v, str):
            check(no_paths(v), f"meta.{k} sin rutas de equipo")

    index = json.loads((LANDMARKS / "index.json").read_text(encoding="utf-8"))
    entries = [e for e in index if e.get("id") == "santo-domingo"]
    check(len(entries) == 1, "index.json tiene una entrada santo-domingo")
    entry = entries[0] if entries else {}
    check(entry.get("model") is True, "index.model = true")
    check(entry.get("height_m") == 35, "index.height_m = 35")
    check(entry.get("heading_deg") == EXPECTED_HEADING, "index.heading_deg = 8.57")
    check(entry.get("center") == meta.get("center"), "index.center = meta.center")
    desc = str(entry.get("description", ""))
    check(desc.strip() != "", "index.description no vacia")
    check(len(desc) <= 350, f"index.description <= 350 caracteres ({len(desc)})")
    check("esquema" in desc.lower(), "index.description declara lo esquematico")
    check("\u2014" not in desc and "\u2013" not in desc, "index.description sin rayas largas")
    check("Santo Domingo" in desc and "35 m" in desc and "26 m" in desc,
          "index.description cita nombre y alturas")
    check("INEGI" in desc, "index.description cita medicion con INEGI")
    check(str(entry.get("source", "")).startswith("https://"), "index.source es URL https")
    check(no_paths(desc) and no_paths(str(entry.get("source"))), "index sin rutas de equipo")

    ciudad = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
    model = ciudad.get("modelos", {}).get("santo-domingo", {})
    check(model.get("edificiosTapados") == EXPECTED_HIDE_IDS,
          "ciudad.json modelos.santo-domingo.edificiosTapados")
    return meta


def check_orientation(meta):
    h = float(meta["heading_deg"])
    check(all(abs(h - ph) < 1.0 for ph in PM_HEADINGS),
          f"giro {h:.2f} deg a <1 deg de PMTiles ({PM_HEADINGS[0]:.4f} templo, {PM_HEADINGS[1]:.4f} exconvento)")
    d = haversine_m(meta["center"][0], meta["center"][1], PM_CENTROID_LL[0], PM_CENTROID_LL[1])
    check(d < 1.0, f"centro a {d:.3f} m del centroide PMTiles (<1 m)")
    for tag, hh, want_ok in (("elegido", h, True), ("cero", 0.0, False), ("opuesto", -h, False)):
        corners = [model_to_enu(x, z, hh) for x, z in MODEL_ENVELOPE]
        errs = [min(math.hypot(mx - cx, my - cy) for cx, cy in corners) for mx, my in PM_CORNERS_ENU]
        e = max(errs)
        if want_ok:
            check(e < 1.0, f"esquinas del modelo con heading {h:.2f} a {e:.3f} m de PMTiles (<1 m)")
        else:
            check(e > 1.0, f"heading {tag} ({hh:.2f}) falla por margen: {e:.2f} m (>1 m)")


def check_glb(path, meta, lod):
    limits = SIZE_LIMITS[path.name]
    check(path.is_file(), f"existe {path.relative_to(ROOT)}")
    gltf, blob, nbytes = parse_glb(path)
    check(nbytes < limits, f"{path.name} pesa {nbytes} B < {limits} B")
    check(not has_uri(gltf), f"{path.name} sin recursos externos uri")
    check(gltf.get("asset", {}).get("version") == "2.0", f"{path.name} glTF 2.0")
    check(no_paths(gltf.get("asset", {}).get("copyright", "")) and
          no_paths(gltf.get("asset", {}).get("generator", "")),
          f"{path.name} asset sin rutas de equipo")
    check(gltf.get("extensionsUsed") == ["KHR_mesh_quantization"] and
          gltf.get("extensionsRequired") == ["KHR_mesh_quantization"],
          f"{path.name} KHR_mesh_quantization declarado")
    nodes = gltf.get("nodes", [])
    check(len(nodes) == 1 and set(nodes[0]) <= {"mesh", "name"},
          f"{path.name} nodo unico sin transformacion (identidad)")
    check(nodes and nodes[0].get("mesh") == 0 and gltf.get("scenes") == [{"nodes": [0]}],
          f"{path.name} escena apunta al nodo 0")
    check(gltf.get("meshes") and len(gltf["meshes"]) == 1, f"{path.name} una malla")

    # texturas y materiales
    images = gltf.get("images", [])
    textures = gltf.get("textures", [])
    materials = gltf.get("materials", [])
    check(len(images) == N_TEX and len(textures) == N_TEX and len(materials) == N_PANELS,
          f"{path.name} {N_TEX} texturas PNG y {N_PANELS} materiales")
    img_names = []
    for im in images:
        check(im.get("mimeType") == "image/png" and "bufferView" in im and "uri" not in im,
              f"{path.name} imagen embebida {im.get('name')}")
        bv = gltf["bufferViews"][im["bufferView"]]
        data = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        good, detail = check_png(data, im.get("name", ""))
        if not good:
            fail(f"{path.name} PNG {im.get('name')}: {detail}")
        img_names.append(im.get("name"))
    check(set(img_names) == set(EXPECTED_TEX), f"{path.name} nombres de textura esperados")
    check(len(gltf.get("samplers", [])) == 2, f"{path.name} dos samplers (repeat/clamp)")
    for mat in materials:
        check(no_paths(mat.get("name", "")), f"{path.name} material {mat.get('name')} con nombre valido")
    mat_names = [m.get("name") for m in materials]
    check(mat_names == [EXPECTED_PANELS[str(i)] for i in range(N_PANELS)],
          f"{path.name} materiales en orden de paneles 0..15")
    check(materials[5].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1])[0] < 0.2,
          f"{path.name} panel hueco oscuro sin textura")
    check(materials[1].get("doubleSided") is True,
          f"{path.name} panel cantera_lisa a doble cara para las cruces")
    bf = materials[19].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])
    check("baseColorTexture" not in materials[19].get("pbrMetallicRoughness", {}) and
          bf[0] < 0.2 and bf[1] < 0.2 and bf[2] < 0.2,
          f"{path.name} panel bronce oscuro sin textura ({bf[:3]})")
    for panel in CUTOUT_PANELS:
        check(materials[panel].get("alphaMode") == "MASK" and
              materials[panel].get("alphaCutoff") == 0.5,
              f"{path.name} panel {panel} con recorte alfa")

    prims = gltf["meshes"][0].get("primitives", [])
    expected_prim_count = len(EXPECTED_PANEL_SETS[lod]) - (1 if lod == 0 else 0)
    # el numero de primitivas es exactamente el de paneles usados; se comprueba abajo
    check(len(prims) == len(EXPECTED_PANEL_SETS[lod]),
          f"{path.name} {len(EXPECTED_PANEL_SETS[lod])} primitivas (una por panel usado)")
    positions = []
    gray = []
    panel_seen = set()
    tris_total = 0
    norms = []
    for prim in prims:
        attrs = prim.get("attributes", {})
        panel = prim.get("material")
        check(prim.get("mode", 4) == 4, f"{path.name} primitiva panel {panel} mode 4")
        check(all(k in attrs for k in ("POSITION", "NORMAL", "_PANEL")),
              f"{path.name} panel {panel} con POSITION/NORMAL/_PANEL")
        pos, pa = read_accessor(gltf, blob, attrs["POSITION"], normalized=False)
        nrm, na = read_accessor(gltf, blob, attrs["NORMAL"])
        pan, pna = read_accessor(gltf, blob, attrs["_PANEL"], normalized=True)
        uv, uva = read_accessor(gltf, blob, attrs["TEXCOORD_0"], normalized=False)
        col, ca = read_accessor(gltf, blob, attrs["COLOR_0"], normalized=False)
        check(pa["componentType"] == 5126 and pa["type"] == "VEC3" and not pa.get("normalized"),
              f"{path.name} panel {panel} POSITION float32")
        check(isinstance(pa.get("min"), list) and isinstance(pa.get("max"), list) and
              len(pa["min"]) == 3 and len(pa["max"]) == 3 and len(pos) > 0,
              f"{path.name} panel {panel} POSITION con min/max VEC3")
        if len(pos) > 0 and isinstance(pa.get("min"), list) and isinstance(pa.get("max"), list):
            check(all(abs(min(v[k] for v in pos) - pa["min"][k]) <= 0.0011 and
                      abs(max(v[k] for v in pos) - pa["max"][k]) <= 0.0011 for k in range(3)),
                  f"{path.name} panel {panel} min/max POSITION acotan los vertices")
        check(na["componentType"] == 5120 and na["type"] == "VEC3" and na.get("normalized"),
              f"{path.name} panel {panel} NORMAL int8 normalizado")
        check(pna["componentType"] == 5121 and pna["type"] == "SCALAR" and
              not pna.get("normalized"),
              f"{path.name} panel {panel} _PANEL uint8 entero sin normalizar")
        check(uva["componentType"] == 5126 and uva["type"] == "VEC2", f"{path.name} panel {panel} UV")
        check(ca["componentType"] == 5121 and ca["type"] == "VEC4" and ca.get("normalized"),
              f"{path.name} panel {panel} COLOR_0 uint8 normalizado")
        if not (len(pos) == len(nrm) == len(pan) == len(uv) == len(col)):
            fail(f"{path.name} panel {panel} conteos de atributos distintos")
        check(all(int(v[0]) == panel for v in pan), f"{path.name} panel {panel} _PANEL constante")
        panel_seen.add(panel)
        if panel == 5:
            in_belfry = all(
                (-29.6 <= p[0] <= -20.4 and 18.0 <= p[1] <= 26.5 and
                 ((26.2 <= p[2] <= 35.0) or (42.8 <= p[2] <= 51.7)))
                for p in pos
            )
            check(in_belfry, f"{path.name} panel hueco solo dentro de los campanarios")
        ind, ia = read_accessor(gltf, blob, prim["indices"], normalized=True)
        check(ia["type"] == "SCALAR" and ia["componentType"] in (5123, 5125),
              f"{path.name} panel {panel} indices enteros")
        flat = [int(v[0]) for v in ind]
        check(len(flat) > 0 and len(flat) % 3 == 0, f"{path.name} panel {panel} triangulos completos")
        if flat:
            check(min(flat) >= 0 and max(flat) < len(pos), f"{path.name} panel {panel} indices validos")
        for a, b, c in zip(flat[0::3], flat[1::3], flat[2::3]):
            pa_, pb_, pc_ = pos[a], pos[b], pos[c]
            ux, uy, uz = pb_[0] - pa_[0], pb_[1] - pa_[1], pb_[2] - pa_[2]
            vx, vy, vz = pc_[0] - pa_[0], pc_[1] - pa_[1], pc_[2] - pa_[2]
            cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            if cx * cx + cy * cy + cz * cz < 1e-16:
                fail(f"{path.name} panel {panel} triangulo degenerado")
                break
        tris_total += len(flat) // 3
        positions.extend(pos)
        norms.extend(nrm)
        for p in pos:
            if not all(math.isfinite(c) for c in p):
                fail(f"{path.name} panel {panel} posicion no finita")
                break
        for n in nrm:
            ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            if not math.isfinite(ln) or abs(ln - 1.0) > 0.02:
                fail(f"{path.name} panel {panel} normal no unitaria {ln:.4f}")
                break
        for u in uv:
            if not (math.isfinite(u[0]) and math.isfinite(u[1])):
                fail(f"{path.name} panel {panel} UV no finita")
                break
        for c in col:
            if not all(math.isfinite(v) for v in c):
                fail(f"{path.name} panel {panel} color no finito")
                break
            gray.append((c[0] + c[1] + c[2]) / 3.0)
    expected_seen = EXPECTED_PANEL_SETS[lod]
    check(panel_seen == expected_seen,
          f"{path.name} usa los paneles esperados ({len(expected_seen)})")
    if not positions:
        fail(f"{path.name} sin vertices")
        return
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    ymin, ymax = min(ys), max(ys)
    check(abs(ymin) < 1e-3, f"{path.name} base en y=0 ({ymin:.5f})")
    check(abs(ymax - EXPECTED_HEIGHT) < 1e-3, f"{path.name} altura {ymax:.4f} = 35.0")
    check(abs(ymax - float(meta["height_m"])) < 1e-3, f"{path.name} altura coincide con meta.height_m")
    check(abs(ymin - float(meta["y_min"])) < 1e-3 and abs(ymax - float(meta["y_max"])) < 1e-3,
          f"{path.name} y_min/y_max coinciden con meta")
    plan = (min(xs), max(xs), min(zs), max(zs))
    diffs = [abs(plan[i] - FOOTPRINT_BOUNDS[i]) for i in range(4)]
    check(all(d < 0.8 for d in diffs),
          f"{path.name} planta dentro de 0.8 m de la huella: difs={[round(d, 3) for d in diffs]}")
    check(len(positions) > 500 and tris_total > 500, f"{path.name} geometria no vacia ({tris_total} tris)")
    if gray:
        check(min(gray) <= 190 and max(gray) >= 245 and len({int(round(g)) for g in gray}) >= 8,
              f"{path.name} sombra de contacto/AO en COLOR_0 min={min(gray):.1f} max={max(gray):.1f} "
              f"niveles={len({int(round(g)) for g in gray})}")
    # alturas por parte
    for name, ((x0, x1), (z0, z1)) in PART_BOXES.items():
        vals = [p[1] for p in positions if x0 <= p[0] <= x1 and z0 <= p[2] <= z1]
        if not vals:
            fail(f"{path.name} sin vertices en {name}")
            continue
        got = max(vals)
        exp = EXPECTED_TOPS[name]
        if not (abs(got - exp) <= 0.08):
            fail(f"{path.name} {name} tope {got:.2f} != {exp} (tol 0.08)")
    ok(f"{path.name} cotas por parte: " + ", ".join(
        f"{n}={max(p[1] for p in positions if bx[0][0] <= p[0] <= bx[0][1] and bx[1][0] <= p[2] <= bx[1][1]):.2f}"
        for n, bx in PART_BOXES.items()))
    ok(f"{path.name} bounds x[{plan[0]:.3f},{plan[1]:.3f}] "
       f"y[{ymin:.3f},{ymax:.3f}] z[{plan[2]:.3f},{plan[3]:.3f}]")
    # coherencia de nodo identidad: sin transformacion la geometria ya esta en metros
    return {"bytes": nbytes, "verts": len(positions), "tris": tris_total, "plan": plan,
            "panels": panel_seen}


def main():
    meta = check_metadata()
    check_orientation(meta)
    stats = {}
    for lod in (0, 1):
        p = SITE / f"lod{lod}.glb"
        try:
            stats[lod] = check_glb(p, meta, lod)
        except Exception as exc:
            fail(f"{p.name}: {exc}")
    if 0 in stats and 1 in stats:
        c0 = ((stats[0]["plan"][0] + stats[0]["plan"][1]) * 0.5,
              (stats[0]["plan"][2] + stats[0]["plan"][3]) * 0.5)
        c1 = ((stats[1]["plan"][0] + stats[1]["plan"][1]) * 0.5,
              (stats[1]["plan"][2] + stats[1]["plan"][3]) * 0.5)
        dc = max(abs(c0[0] - c1[0]), abs(c0[1] - c1[1]))
        check(dc < 0.5, f"lod0 y lod1 comparten centro de planta (dif {dc:.3f} m)")
        check(stats[0]["bytes"] < stats[1]["bytes"], "lod0 mas ligero que lod1")
        union = stats[0]["panels"] | stats[1]["panels"]
        check(union == set(range(N_PANELS)), "entre lod0 y lod1 usan los 16 paneles")
        check(5 not in stats[0]["panels"] and 5 in stats[1]["panels"],
              "panel hueco (fondo de campanario) solo en lod1")
        check(18 in stats[0]["panels"] and 18 not in stats[1]["panels"],
              "panel campanario (caras texturizadas) solo en lod0")
        check(16 in stats[1]["panels"] and 17 in stats[1]["panels"] and 19 in stats[1]["panels"],
              "cantera de campanario, azotea y bronce en lod1")
    print()
    if FAILS:
        print(f"RESULT FAIL: {len(FAILS)} fallo(s)")
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
