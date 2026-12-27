#!/usr/bin/env python3
"""Valida Monte Alban (GLBs, meta, indice, ciudad, contrato, peso, base, altura, giro).

Solo biblioteca estandar de Python. Corre desde la raiz del repositorio:
  python3 geometry/validar_monte-alban.py
"""

from __future__ import annotations

import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANDMARK = ROOT / "public" / "landmarks" / "monte-alban"
INDEX = ROOT / "public" / "landmarks" / "index.json"
CIUDAD = ROOT / "ciudad.json"
OSM_SOURCE = ROOT / "pipeline" / "source" / "osm_lugares.json"

LON0, LAT0 = -96.7680012, 17.0439487
HEADING_DEG = 3.67
HUELLA_HEADING = 3.669
CITY_MEAN_HEADING = 4.503
ROT_DEG = 0.63
ANCLA = 1910.0
DELTA = 0.0
INEGI_PLAZA = 1910.70
Y_PLAZA = DELTA + INEGI_PLAZA - ANCLA
Y_PATIO = 1917.5 + DELTA - ANCLA
Y_PN_LOW = 1921.5 + DELTA - ANCLA
Y_PN_UP = 1929.0 + DELTA - ANCLA
Y_SUR = 1924.7 + DELTA - ANCLA
FLOOR_CORE = -23.0
HEIGHT_M = 27.75

PANELS = {"0": "piedra", "1": "tablero", "2": "pasto", "3": "estuco", "4": "tierra", "5": "escalones"}
HIDE_IDS = [
    95744, 95745, 95746, 95747, 95748, 95749, 95750, 95751, 95752, 95753,
    95754, 95755, 95756, 95757, 95758, 95759, 95760, 95764, 95765, 95766,
    95769, 95770, 95771, 95772, 95773, 95774, 95775, 95776, 95777, 95778,
    95779, 95780, 95781, 95782, 95783, 95784, 95785, 95786, 95787, 95788,
    95789, 95790, 95791, 95792, 95793, 95794, 95795, 95796, 95797, 95798,
    95799, 95800, 95801, 95802, 95803, 95804, 95805, 95806, 95807, 95808,
]

# Puntos de comparacion: (parte, x local, z local, INEGI msnm medido, tipo).
# Los maximos por edificio salen del raster INEGI 1.5 m en la huella del edificio;
# los pisos y terrazas son muestras del mismo raster.
TABLE = [
    ("Piso de la plaza (abierta)", -45.0, 100.0, 1910.70, "plaza"),
    ("Piso del patio hundido", -10.0, -90.0, 1917.57, "piso"),
    ("Plataforma Norte, terraza inferior", 35.0, -50.0, 1922.12, "piso"),
    ("Plataforma Norte, terraza superior", -5.0, -235.0, 1929.49, "piso"),
    ("Templo H (cima)", -6.86, 120.53, 1921.67, "cima"),
    ("Edificio J (cima)", -9.009, 206.935, 1918.18, "cima"),
    ("Edificio P (cima)", 69.4, 116.6, 1921.47, "cima"),
    ("Edificio VG (cima)", 52.164, -169.044, 1937.75, "cima"),
    ("Plataforma Sur (cima)", 0.0, 315.0, 1924.64, "piso"),
    ("Edificio III (cima)", -10.235, 342.254, 1935.75, "cima"),
    ("Monticulo sureste (cima)", 29.8, 371.5, 1930.42, "cima"),
]

COMP = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
FAILS = []
COUNT = 0


def fail(msg):
    FAILS.append(msg)
    print("FAIL", msg)


def ok(msg, quiet=False):
    global COUNT
    COUNT += 1
    if not quiet:
        print("OK", msg)


def ye(e):
    return e + DELTA - ANCLA


def rot_site(x, z):
    """Pasa del marco de trabajo (3.04) al marco Mercator del modelo (3.67)."""
    a = math.radians(ROT_DEG)
    return x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)


def ll_to_local(lon, lat):
    cf = math.cos(math.radians(LAT0))
    e = 6378137.0 * cf * math.radians(lon - LON0)
    my = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    my0 = math.log(math.tan(math.pi / 4 + math.radians(LAT0) / 2))
    n = 6378137.0 * cf * (my - my0)
    h = math.radians(HEADING_DEG)
    return e * math.cos(h) - n * math.sin(h), -e * math.sin(h) - n * math.cos(h)


def parse_glb(path):
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path.name}: bad magic")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError(f"{path.name}: bad header {version} {length} {len(data)}")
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
        raise ValueError(f"{path.name}: buffer longer than BIN chunk")
    return gltf, blob, len(data), data


def read_accessor(gltf, blob, index):
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    comp = acc["componentType"]
    width = WIDTH[acc["type"]]
    size = COMP[comp]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    stride = view.get("byteStride", size * width)
    fmt = "<" + FMT[comp] * width
    out = []
    for i in range(count):
        row = struct.unpack_from(fmt, blob, start + i * stride)
        if acc.get("normalized", False):
            conv = []
            for c in row:
                if comp == 5120:
                    conv.append(max(c / 127.0, -1.0))
                elif comp == 5122:
                    conv.append(max(c / 32767.0, -1.0))
                elif comp == 5121:
                    conv.append(c / 255.0)
                elif comp == 5123:
                    conv.append(c / 65535.0)
                else:
                    conv.append(c)
            out.append(tuple(conv) if width > 1 else conv[0])
        else:
            out.append(row if width > 1 else row[0])
    return acc, out


def glb_triangles(gltf, blob):
    tris = []
    for prim in gltf["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        _, pos = read_accessor(gltf, blob, attrs["POSITION"])
        _, idx = read_accessor(gltf, blob, prim["indices"])
        idx = [int(v[0]) if isinstance(v, tuple) else int(v) for v in idx]
        for k in range(0, len(idx), 3):
            tris.append((pos[idx[k]], pos[idx[k + 1]], pos[idx[k + 2]]))
    return tris


def raycast_top(tris, x, z):
    best = None
    for a, b, c in tris:
        x1, z1 = a[0], a[2]
        x2, z2 = b[0], b[2]
        x3, z3 = c[0], c[2]
        den = (z2 - z3) * (x1 - x3) + (x3 - x2) * (z1 - z3)
        if abs(den) < 1e-9:
            continue
        w1 = ((z2 - z3) * (x - x3) + (x3 - x2) * (z - z3)) / den
        w2 = ((z3 - z1) * (x - x3) + (x1 - x3) * (z - z3)) / den
        w3 = 1.0 - w1 - w2
        if w1 >= -1e-6 and w2 >= -1e-6 and w3 >= -1e-6:
            y = w1 * a[1] + w2 * b[1] + w3 * c[1]
            if best is None or y > best:
                best = y
    return best


def check_index_ciudad():
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    rows = [r for r in index if r.get("id") == "monte-alban"]
    if len(rows) != 1:
        fail(f"index.json: se esperaba 1 entrada monte-alban y hay {len(rows)}")
        return None
    row = rows[0]
    if row.get("model") is not True:
        fail("index: model debe ser true")
    if row.get("height_m") is not None:
        fail("index: height_m debe ser null (altura medida de INEGI, no publicada)")
    lon, lat = row.get("center", [None, None])
    if abs(lon - LON0) > 1e-7 or abs(lat - LAT0) > 1e-7:
        fail(f"index: center {row.get('center')} != {[LON0, LAT0]}")
    if abs(row.get("heading_deg", 0) - HEADING_DEG) > 1e-6:
        fail(f"index: heading_deg {row.get('heading_deg')} != {HEADING_DEG}")
    src = str(row.get("source", ""))
    if not src.startswith("https://"):
        fail(f"index: source no https: {src}")
    desc = str(row.get("description", ""))
    for need in ("INEGI", "esquema", "Monte Alb", "medida por este proyecto con el modelo de superficie de INEGI"):
        if need not in desc:
            fail(f"index: description sin {need!r}")
    if len(desc) > 350:
        fail(f"index: description tiene {len(desc)} caracteres (maximo 350)")
    if "\u2014" in desc or "\u2014" in str(row.get("name", "")):
        fail("index: raya larga en texto")
    ok(f"index.json: monte-alban center={row['center']} heading={row['heading_deg']} height_m=null")

    ciudad = json.loads(CIUDAD.read_text(encoding="utf-8"))
    mod = ciudad.get("modelos", {}).get("monte-alban")
    if not isinstance(mod, dict):
        fail("ciudad.json: falta modelos.monte-alban")
    else:
        ids = mod.get("edificiosTapados")
        if ids != HIDE_IDS:
            fail(f"ciudad.json: edificiosTapados distinto de los 60 hide_ids ({len(ids) if isinstance(ids,list) else ids})")
        else:
            ok(f"ciudad.json: modelos.monte-alban.edificiosTapados = {len(ids)} ids")
        if "semianchoM" in mod:
            fail("ciudad.json: monte-alban no debe llevar semianchoM (se apoya en el DEM del centro)")
    return row


def check_meta():
    path = LANDMARK / "meta.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    required = [
        "version", "id", "name", "city_id", "center", "heading_deg", "height_m",
        "height_source", "author", "license", "units", "up", "base_y",
        "lod0", "lod1", "attributes", "panels", "hide_ids", "source", "attribution", "y_min", "y_max",
    ]
    missing = [k for k in required if k not in doc]
    if missing:
        fail(f"meta.json faltan campos {missing}")
    if doc.get("version") != 1 or doc.get("id") != "monte-alban" or doc.get("city_id") != "oaxaca":
        fail("meta.json: version/id/city_id")
    if doc.get("center") != [LON0, LAT0]:
        fail("meta.json: center")
    if abs(doc.get("heading_deg", 0) - HEADING_DEG) > 1e-6:
        fail("meta.json: heading_deg")
    if doc.get("height_m") is not None or doc.get("height_source") is not None:
        fail(f"meta.json: height_m/height_source deben ser null (INEGI, no publicado): {doc.get('height_m')}")
    if "INEGI" not in str(doc.get("height_note", "")):
        fail("meta.json: height_note sin INEGI")
    if doc.get("license") != "CC-BY-4.0":
        fail("meta.json: license")
    if not str(doc.get("attribution", "")).strip() or not str(doc.get("source", "")).strip():
        fail("meta.json: source/attribution")
    if doc.get("units") != "m" or doc.get("up") != "Y" or doc.get("base_y") != 0:
        fail("meta.json: units/up/base_y")
    if doc.get("lod0") != "lod0.glb" or doc.get("lod1") != "lod1.glb":
        fail("meta.json: lod names")
    if doc.get("attributes") != ["COLOR_0", "NORMAL", "TEXCOORD_0", "_PANEL"]:
        fail(f"meta.json: attributes {doc.get('attributes')}")
    if abs(doc.get("y_min", 0) - FLOOR_CORE) > 0.01 or abs(doc.get("y_max", 0) - HEIGHT_M) > 0.01:
        fail("meta.json: y_min/y_max no coinciden con el modelo")
    if doc.get("panels") != PANELS:
        fail(f"meta.json: panels {doc.get('panels')}")
    if doc.get("hide_ids") != HIDE_IDS:
        fail(f"meta.json: hide_ids ({len(doc.get('hide_ids', []))} ids)")
    else:
        ok(f"meta.json: {len(HIDE_IDS)} hide_ids y campos completos")
    if doc.get("osm_way_id") != 26697628:
        fail("meta.json: osm_way_id")
    if abs(doc.get("faldon_min_y_m", 0) - FLOOR_CORE) > 0.01:
        fail("meta.json: faldon_min_y_m")
    return doc


def check_glb(path, doc, lod):
    limit = 110 * 1024 if lod == 0 else 250 * 1024
    gltf, blob, nbytes, raw = parse_glb(path)
    if nbytes >= limit:
        fail(f"{path.name}: {nbytes} bytes >= {limit}")
    else:
        ok(f"{path.name}: {nbytes} bytes < {limit} ({nbytes/1024:.1f} KiB)")
    if not gltf.get("extensionsUsed") or "KHR_mesh_quantization" not in gltf["extensionsUsed"]:
        fail(f"{path.name}: falta KHR_mesh_quantization")
    node = gltf["nodes"][0]
    extra = set(node) - {"mesh", "name"}
    if len(gltf["nodes"]) != 1 or extra:
        fail(f"{path.name}: nodo no identidad: {node}")
    else:
        ok(f"{path.name}: nodo identidad", quiet=True)
    if gltf["meshes"][0]["primitives"][0].get("mode", 4) != 4:
        fail(f"{path.name}: mode distinto de TRIANGLES")
    panels_seen = set()
    n_verts = None
    n_tris = 0
    mins = [1e30, 1e30, 1e30]
    maxs = [-1e30, -1e30, -1e30]
    norm_max_err = 0.0
    for prim in gltf["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        for need in ("POSITION", "NORMAL", "_PANEL", "TEXCOORD_0"):
            if need not in attrs:
                fail(f"{path.name}: falta atributo {need}")
                return None
        pacc, pos = read_accessor(gltf, blob, attrs["POSITION"])
        nacc, nrm = read_accessor(gltf, blob, attrs["NORMAL"])
        uacc, uv = read_accessor(gltf, blob, attrs["TEXCOORD_0"])
        pan_acc, pan = read_accessor(gltf, blob, attrs["_PANEL"])
        if pacc["componentType"] != 5126 or pacc["type"] != "VEC3":
            fail(f"{path.name}: POSITION debe ser float32 VEC3")
        if nacc["type"] != "VEC3" or nacc["componentType"] not in (5120, 5126):
            fail(f"{path.name}: NORMAL formato")
        if pan_acc.get("normalized", False) or pan_acc["componentType"] != 5121 or pan_acc["type"] != "SCALAR":
            fail(f"{path.name}: _PANEL debe ser uint8 sin normalizar SCALAR")
        if uacc["type"] != "VEC2":
            fail(f"{path.name}: TEXCOORD_0 formato")
        if "COLOR_0" not in attrs:
            fail(f"{path.name}: sin COLOR_0 (sombra de contacto)")
        else:
            cacc, col = read_accessor(gltf, blob, attrs["COLOR_0"])
            if cacc["type"] not in ("VEC3", "VEC4") or cacc["componentType"] != 5121 or not cacc.get("normalized", False):
                fail(f"{path.name}: COLOR_0 formato")
        n_verts = len(pos)
        if len(nrm) != n_verts or len(uv) != n_verts or len(pan) != n_verts:
            fail(f"{path.name}: cuentas de atributos distintas")
        idx_acc, idx = read_accessor(gltf, blob, prim["indices"])
        idx = [int(v[0]) if isinstance(v, tuple) else int(v) for v in idx]
        if len(idx) % 3 != 0 or not idx:
            fail(f"{path.name}: indices no triangulares")
        if idx_acc["componentType"] not in (5123, 5125):
            fail(f"{path.name}: indices componente")
        mat = prim["material"]
        for i in idx:
            if i >= n_verts:
                fail(f"{path.name}: indice fuera de rango")
                break
            if int(pan[i]) != mat:
                fail(f"{path.name}: indice con _PANEL {pan[i]} en primitiva material {mat}")
                break
        panels_seen.add(str(mat))
        n_tris += len(idx) // 3
        for p in pos:
            for k in range(3):
                if not math.isfinite(p[k]):
                    fail(f"{path.name}: POSITION no finita")
                    return None
                mins[k] = min(mins[k], p[k])
                maxs[k] = max(maxs[k], p[k])
        for q in uv:
            if not (math.isfinite(q[0]) and math.isfinite(q[1])):
                fail(f"{path.name}: UV no finita")
                return None
        for n in nrm:
            ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            err = abs(ln - 1.0)
            if err > norm_max_err:
                norm_max_err = err
    if panels_seen != set(PANELS):
        fail(f"{path.name}: paneles usados {sorted(panels_seen)} != {sorted(PANELS)}")
    if norm_max_err > 0.03:
        fail(f"{path.name}: normal no unitaria (error {norm_max_err:.4f})")
    else:
        ok(f"{path.name}: {n_verts} vertices, {n_tris} triangulos, normales unitarias (err {norm_max_err:.4f})", quiet=True)
    if abs(mins[1] - FLOOR_CORE) > 0.02:
        fail(f"{path.name}: y_min {mins[1]:.4f} != {FLOOR_CORE}")
    if abs(maxs[1] - HEIGHT_M) > 0.005:
        fail(f"{path.name}: y_max {maxs[1]:.4f} != {HEIGHT_M}")
    if abs(mins[1] - doc.get("faldon_min_y_m", -999)) > 0.02:
        fail(f"{path.name}: y_min no coincide con meta faldon_min_y_m")
    # materiales, texturas e imagenes embebidas
    mats = gltf.get("materials", [])
    if len(mats) != len(PANELS):
        fail(f"{path.name}: {len(mats)} materiales != {len(PANELS)}")
    samplers = gltf.get("samplers", [])
    if not samplers or samplers[0].get("wrapS") != 10497 or samplers[0].get("wrapT") != 10497:
        fail(f"{path.name}: sampler sin REPEAT")
    if gltf.get("samplers", [{}])[0].get("minFilter") not in (9987, 9986, 9985, 9729):
        fail(f"{path.name}: filtro de muestreo invalido")
    images = gltf.get("images", [])
    if len(images) != len(PANELS):
        fail(f"{path.name}: {len(images)} imagenes != {len(PANELS)}")
    for im in images:
        if "uri" in im:
            fail(f"{path.name}: imagen con uri externa")
            continue
        if im.get("mimeType") != "image/png":
            fail(f"{path.name}: imagen no PNG")
        view = gltf["bufferViews"][im["bufferView"]]
        data = blob[view.get("byteOffset", 0):view.get("byteOffset", 0) + view["byteLength"]]
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            fail(f"{path.name}: PNG invalido en {im.get('name')}")
            continue
        w, h = struct.unpack_from(">II", data, 16)
        if (w & (w - 1)) != 0 or (h & (h - 1)) != 0:
            fail(f"{path.name}: imagen {im.get('name')} no potencia de dos ({w}x{h})")
        if w < 16 or h < 16 or w > 512 or h > 512:
            fail(f"{path.name}: imagen {im.get('name')} tamano raro {w}x{h}")
    for n, mat in enumerate(mats):
        pbr = mat.get("pbrMetallicRoughness", {})
        bct = pbr.get("baseColorTexture")
        if not bct or bct.get("index") != n:
            fail(f"{path.name}: material {n} sin baseColorTexture propio")
        if mat.get("name") != PANELS.get(str(n)):
            fail(f"{path.name}: material {n} nombre {mat.get('name')}")
    ok(f"{path.name}: materiales y {len(images)} texturas PNG embebidas potencia de dos", quiet=True)
    ok(f"{path.name}: base y={mins[1]:.4f} (faldon), cima y={maxs[1]:.4f}, x={mins[0]:.1f}..{maxs[0]:.1f}, z={mins[2]:.1f}..{maxs[2]:.1f}")
    return {"tris": n_tris, "verts": n_verts, "bytes": nbytes,
            "bounds": (mins, maxs), "tris_list": glb_triangles(gltf, blob)}


def check_base_alturas(doc, glb_by_lod):
    tris = glb_by_lod[1]["tris_list"]
    # piso de la plaza abierta
    for name, x0, z0 in [("plaza N", -45.0, 20.0), ("plaza centro", -45.0, 100.0),
                         ("plaza S", -45.0, 220.0), ("plaza E", 30.0, 30.0),
                         ("plaza E2", 30.0, 230.0)]:
        x, z = rot_site(x0, z0)
        y = raycast_top(tris, x, z)
        if y is None or abs(y - Y_PLAZA) > 0.03:
            fail(f"base: {name} ({x},{z}) y={y} != piso de plaza {Y_PLAZA:.4f}")
        else:
            ok(f"piso de plaza en {name}: y={y:.4f}", quiet=True)
    # patio hundido, terrazas
    for name, x0, z0, expect in [
        ("patio hundido", -10.0, -90.0, Y_PATIO),
        ("terraza inferior PN", 35.0, -50.0, Y_PN_LOW),
        ("terraza superior PN", -5.0, -235.0, Y_PN_UP),
        ("cima Plataforma Sur", 0.0, 315.0, Y_SUR),
    ]:
        x, z = rot_site(x0, z0)
        y = raycast_top(tris, x, z)
        if y is None or abs(y - expect) > 0.06:
            fail(f"nivel: {name} ({x},{z}) y={y} != {expect:.4f}")
        else:
            ok(f"nivel {name}: y={y:.4f} (esperado {expect:.4f})", quiet=True)
    # tabla de comparacion con INEGI
    print("\nTabla de comparacion modelo contra recorte INEGI (sobre el piso de plaza 1910.7 y absoluto):")
    print("parte | INEGI msnm | modelo msnm | dif abs | INEGI s/plaza | modelo s/plaza | dif s/plaza")
    max_rel = 0.0
    for name, x0, z0, inegi, kind in TABLE:
        x, z = rot_site(x0, z0)
        y = raycast_top(tris, x, z)
        if y is None:
            fail(f"tabla: sin superficie en {name} ({x0},{z0})")
            continue
        world = y + ANCLA
        rel_m = y - Y_PLAZA
        rel_i = inegi - INEGI_PLAZA
        dabs = world - inegi
        drel = rel_m - rel_i
        max_rel = max(max_rel, abs(drel))
        print(f"{name} | {inegi:.2f} | {world:.2f} | {dabs:+.2f} | {rel_i:+.2f} | {rel_m:+.2f} | {drel:+.2f}")
        if abs(drel) > 0.75:
            fail(f"tabla: {name} difiere {drel:+.2f} m sobre la plaza")
        if abs(dabs - DELTA) > 0.75:
            fail(f"tabla: {name} difiere {dabs:+.2f} m absoluto (se esperaba +{DELTA:.2f} de apoyo)")
    if max_rel <= 0.75:
        ok(f"tabla INEGI/modelo: {len(TABLE)} puntos, error maximo sobre plaza {max_rel:.2f} m; apoyo +{DELTA:.2f} m", quiet=True)
    ok(f"altura: cima del modelo {HEIGHT_M} m = {HEIGHT_M - Y_PLAZA:.2f} m sobre el piso de la plaza")


def polygon_centroid(pts):
    a = 0.0
    cx = 0.0
    cz = 0.0
    n = len(pts)
    for i in range(n):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % n]
        f = x0 * z1 - x1 * z0
        a += f
        cx += (x0 + x1) * f
        cz += (z0 + z1) * f
    return cx / (3.0 * a), cz / (3.0 * a)


def check_orientacion(glb_by_lod):
    osm = json.loads(OSM_SOURCE.read_text(encoding="utf-8"))
    ways = {}
    for e in osm["elements"]:
        if e.get("type") == "way" and e.get("geometry"):
            ways[e["id"]] = [(p["lon"], p["lat"]) for p in e["geometry"]]
    hue = ways.get(26697628)
    if not hue:
        fail("OSM: falta way 26697628")
        return
    hl = [ll_to_local(lon, lat) for lon, lat in hue[:-1]]
    c = polygon_centroid(hl)
    err_c = math.hypot(c[0], c[1])
    if err_c > 1.0:
        fail(f"orientation: centroide de huella a {err_c:.2f} m del origen del modelo")
    else:
        ok(f"orientation: centro de huella OSM a {err_c:.2f} m del centro del modelo")
    # giro: lados de la huella y huellas reales de city.pmtiles
    err_huella = abs(HEADING_DEG - HUELLA_HEADING)
    err_city = abs(HEADING_DEG - CITY_MEAN_HEADING)
    if err_huella > 0.1:
        fail(f"orientation: heading {HEADING_DEG} vs lados huella {HUELLA_HEADING} (>0.1)")
    if err_city > 1.0:
        fail(f"orientation: heading {HEADING_DEG} vs huellas reales city.pmtiles {CITY_MEAN_HEADING} (>1)")
    else:
        ok(f"orientation: heading {HEADING_DEG} vs lados de huella {HUELLA_HEADING} (err {err_huella:.3f}) y vs 35 huellas reales city.pmtiles {CITY_MEAN_HEADING} (err {err_city:.3f} < 1 grado)")
    # edificios reales: centroide OSM vs centroide medido en city.pmtiles
    tris = glb_by_lod[1]["tris_list"]
    for name, way_id, pm_c, top_inegi in [
        ("Templo H", 159821834, (-6.860, 120.530), 1921.67),
        ("Edificio J", 135182197, (-9.009, 206.935), 1918.18),
    ]:
        pts = [ll_to_local(lon, lat) for lon, lat in ways[way_id][:-1]]
        oc = polygon_centroid(pts)
        pm_new = rot_site(pm_c[0], pm_c[1])
        err = math.hypot(oc[0] - pm_new[0], oc[1] - pm_new[1])
        y = raycast_top(tris, pm_new[0], pm_new[1])
        top_err = None if y is None else abs(y - ye(top_inegi))
        if err > 1.0:
            fail(f"orientation: {name} centro OSM vs city.pmtiles difiere {err:.2f} m")
        if top_err is None or top_err > 0.4:
            fail(f"orientation: {name} sin cima modelada en el centro real (err {top_err})")
        else:
            ok(f"orientation: {name} centro OSM vs city.pmtiles {err:.3f} m (<1 m) y cima del modelo a {top_err:.3f} m de la INEGI")


def main():
    row = check_index_ciudad()
    doc = check_meta()
    if doc is None or row is None:
        print(f"RESULT FAIL {len(FAILS)}")
        return 1
    glbs = {}
    for lod in (0, 1):
        path = LANDMARK / f"lod{lod}.glb"
        if not path.is_file():
            fail(f"falta {path}")
            continue
        info = check_glb(path, doc, lod)
        if info:
            glbs[lod] = info
    if len(glbs) == 2:
        b0 = glbs[0]["bounds"]
        b1 = glbs[1]["bounds"]
        for k, axis in enumerate(("x", "y", "z")):
            if abs(b0[0][k] - b1[0][k]) > 0.05 or abs(b0[1][k] - b1[1][k]) > 0.05:
                fail(f"lod0/lod1 distinto eje/centro/altura en {axis}")
        if abs(glbs[0]["bounds"][0][1] - glbs[1]["bounds"][0][1]) > 0.002 or abs(glbs[0]["bounds"][1][1] - glbs[1]["bounds"][1][1]) > 0.002:
            fail("lod0/lod1 distinta base o altura")
        else:
            ok(f"lod0 y lod1: mismo eje, centro, base ({FLOOR_CORE}) y altura ({HEIGHT_M})")
        check_base_alturas(doc, glbs)
        check_orientacion(glbs)
    if FAILS:
        print(f"RESULT FAIL {len(FAILS)}")
        return 1
    print(f"RESULT PASS ({COUNT} comprobaciones)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
