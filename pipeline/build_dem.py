"""Build local Terrarium raster-dem lossless WebP tiles (INEGI terrain 1.5 m + Copernicus GLO-30 fill).

Main source is the INEGI digital terrain model (*_mt.tif inside workdir/inegi/*_t.zip, same
sheets as pipeline/build_heights.py), reduced to each zoom grid by average (Resampling.average).
Holes (such as missing sheet E14D57B2) and areas outside INEGI are filled with Copernicus GLO-30
corrected by the local median difference (INEGI minus GLO-30), blended smoothly over ~300 m.
Pixels outside both sources fall back to cotaRellenoM from ciudad.json over the same smooth ramp.

Terrarium formula (MapLibre / Mapbox encoding='terrarium'):
    elevation_m = R * 256 + G + B / 256 - 32768

Tiles are emitted as {out_dir}/{z}/{x}/{y}.webp in standard XYZ (web mercator)
numbering, covering `bbox` plus `pad_tiles` extra ring of tiles on each side so
tilted 3D views never sample outside available terrain.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import urllib.request
import warnings
import zipfile
from contextlib import ExitStack
from pathlib import Path

import mercantile
import numpy as np
import rasterio
import shapely
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import reproject
from shapely.geometry import Polygon

try:
    import plaza
except ImportError:
    from pipeline import plaza

EARTH_RADIUS = 6378137.0
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CIUDAD = json.loads((PROJECT_ROOT / "ciudad.json").read_text(encoding="utf-8"))
DEFAULT_BBOX = ",".join(f"{v:.3f}" for v in CIUDAD["bbox"])
RELIEF_CFG = CIUDAD["pipeline"]["relieve"]
FILL_ELEVATION_M = float(RELIEF_CFG["cotaRellenoM"])
TRANSITION_M = float(RELIEF_CFG.get("transicionRellenoM", 300.0))
DEFAULT_WORKDIR = Path(os.environ.get("WORKDIR", PROJECT_ROOT / "pipeline" / ".cache" / "work"))

# Escalón de altura por zoom, en metros. z13 usa 0.1 m para que el terreno plano de INEGI no salga en terrazas.
STEP_M = {13: 0.1, 12: 0.5}
STEP_FAR_M = 1.0

MEDIAN_BLOCK_M = 300.0     # bloque de referencia para la diferencia mediana local INEGI - GLO-30
OFFSET_SMOOTH_M = 200.0    # sigma (m) del suavizado de la superficie de correccion

MONTE_ALBAN_DIR = PROJECT_ROOT / "public" / "landmarks" / "monte-alban"
MONTE_ALBAN_DEM_ZOOMS = (12, 13)  # bajo la huella del modelo el relieve se rebaja para no asomar
MONTE_ALBAN_CLEARANCE_M = 1.0     # min(terreno, superficie minima del modelo en la celda - 1.0 m)


def lonlat_to_mercator(lon: float, lat: float) -> tuple[float, float]:
    x = math.radians(lon) * EARTH_RADIUS
    lat_c = max(min(lat, 89.9999), -89.9999)
    y = EARTH_RADIUS * math.log(math.tan(math.pi / 4.0 + math.radians(lat_c) / 2.0))
    return x, y


def mercator_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    ul_lon, ul_lat = mercantile.ul(x, y, z)
    lr_lon, lr_lat = mercantile.ul(x + 1, y + 1, z)
    xmin, ymax = lonlat_to_mercator(ul_lon, ul_lat)
    xmax, ymin = lonlat_to_mercator(lr_lon, lr_lat)
    return xmin, ymin, xmax, ymax


def encode_terrarium(elev: np.ndarray, step_m: float) -> np.ndarray:
    val = np.rint(np.rint((elev + 32768.0) / step_m) * step_m * 256.0).astype(np.int64)
    r = (val >> 16) & 0xFF
    g = (val >> 8) & 0xFF
    b = val & 0xFF
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def _download(url: str, path: Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "generic-osm-script/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r, part.open("wb") as f:
        shutil.copyfileobj(r, f)
    part.rename(path)


def _open_inegi_terrain(stack: ExitStack, workdir: Path, hoja: dict) -> rasterio.DatasetReader:
    upc = hoja["terreno"]
    zpath = workdir / "inegi" / f"{upc}_t.zip"
    _download(CIUDAD["pipeline"]["inegi"]["url"].format(kind="terreno", upc=upc), zpath)
    clave = hoja["clave"].lower()
    # Algunos zips guardan las rutas con '\\'; GDAL /vsizip/ acepta '/' como separador.
    member = f"conjunto_de_datos/{clave}_mt.tif"
    with zipfile.ZipFile(zpath) as zf:
        found = [n for n in zf.namelist() if n.replace("\\", "/").lower().endswith(f"{clave}_mt.tif")]
        if found:
            member = found[0].replace("\\", "/")
    return stack.enter_context(rasterio.open(f"/vsizip/{zpath}/{member}"))


def _warp_average(source, src_transform, src_crs, src_nodata, dst_transform, shape) -> np.ndarray:
    dst = np.full(shape, np.nan, dtype=np.float64)
    reproject(
        source=source,
        destination=dst,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=src_nodata,
        dst_transform=dst_transform,
        dst_crs="EPSG:3857",
        dst_nodata=np.nan,
        resampling=Resampling.average,
    )
    return dst


def _mosaic_inegi_terreno(stack: ExitStack, workdir: Path, dst_transform, shape: tuple[int, int]) -> np.ndarray:
    acc = np.zeros(shape, dtype=np.float64)
    cnt = np.zeros(shape, dtype=np.int32)
    for hoja in CIUDAD["pipeline"]["inegi"]["hojas"]:
        ds = _open_inegi_terrain(stack, workdir, hoja)
        arr = _warp_average(rasterio.band(ds, 1), ds.transform, ds.crs, ds.nodata, dst_transform, shape)
        ok = np.isfinite(arr) & (arr > 0)
        acc[ok] += arr[ok]
        cnt[ok] += 1
    return np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)


def _mosaic_copernicus(stack: ExitStack, paths: list[Path], dst_transform, shape: tuple[int, int]) -> np.ndarray:
    acc = np.zeros(shape, dtype=np.float64)
    cnt = np.zeros(shape, dtype=np.int32)
    for path in paths:
        ds = stack.enter_context(rasterio.open(path))
        arr = _warp_average(rasterio.band(ds, 1), ds.transform, ds.crs, ds.nodata, dst_transform, shape)
        ok = np.isfinite(arr) & (arr > 0)
        acc[ok] += arr[ok]
        cnt[ok] += 1
    return np.where(cnt > 0, acc / np.maximum(cnt, 1), np.nan)


def _squared_1d_dist(mask: np.ndarray) -> np.ndarray:
    n = mask.shape[0]
    pos = np.arange(n).reshape((n, 1))
    prev = np.maximum.accumulate(np.where(mask, pos, -1), axis=0)
    nxt = np.minimum.accumulate(np.where(mask, pos, n)[::-1], axis=0)[::-1]
    dp = np.where(prev >= 0, (pos - prev) ** 2, np.inf)
    dn = np.where(nxt < n, (nxt - pos) ** 2, np.inf)
    return np.minimum(dp, dn).astype(np.float64)


def _parabola_rows(f: np.ndarray) -> np.ndarray:
    """Lower envelope of parabolas per row (Felzenszwalb-Huttenlocher, vectorized over rows)."""
    m, n = f.shape
    v = np.zeros((m, n), dtype=np.int64)
    z = np.full((m, n + 1), np.inf, dtype=np.float64)
    z[:, 0] = -np.inf
    k = np.zeros(m, dtype=np.int64)
    rows = np.arange(m)
    for q in range(1, n):
        while True:
            vk = v[rows, k]
            with np.errstate(divide="ignore", invalid="ignore"):
                s = ((f[:, q] + q * q) - (f[rows, vk] + vk * vk)) / (2.0 * (q - vk))
            pop = (k > 0) & (s <= z[rows, k])
            if not np.any(pop):
                break
            k = np.where(pop, k - 1, k)
        vk = v[rows, k]
        with np.errstate(divide="ignore", invalid="ignore"):
            s = ((f[:, q] + q * q) - (f[rows, vk] + vk * vk)) / (2.0 * (q - vk))
        s = np.where(np.isnan(s), np.inf, s)
        k = k + 1
        v[rows, k] = q
        z[rows, k] = s
        z[rows, k + 1] = np.inf
    out = np.empty((m, n), dtype=np.float64)
    p = np.zeros(m, dtype=np.int64)
    for q in range(n):
        while True:
            adv = z[rows, p + 1] < q
            if not np.any(adv):
                break
            p = np.where(adv, p + 1, p)
        vp = v[rows, p]
        out[:, q] = (q - vp) ** 2 + f[rows, vp]
    return out


def _distance_to_mask_m(valid: np.ndarray, px_m: float) -> np.ndarray:
    """Exact Euclidean distance (meters) to the nearest True pixel (0 inside valid)."""
    if not np.any(valid):
        return np.full(valid.shape, 1e9, dtype=np.float64)
    g = _squared_1d_dist(valid)
    big = float(max(valid.shape) ** 2 * 4)
    g = np.where(np.isfinite(g), g, big)
    return np.sqrt(_parabola_rows(g)) * px_m


def _smoothstep(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _box_blur(arr: np.ndarray, r: int) -> np.ndarray:
    """Separable box mean with edge padding (exact, deterministic, O(N))."""
    if r <= 0:
        return arr
    out = arr
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        padded = np.pad(out, pad, mode="edge")
        cs = np.cumsum(padded, axis=axis, dtype=np.float64)
        if axis == 0:
            csum = np.concatenate([np.zeros((1, out.shape[1]), dtype=np.float64), cs], axis=0)
            out = (csum[2 * r + 1:] - csum[:-(2 * r + 1)]) / (2 * r + 1)
        else:
            csum = np.concatenate([np.zeros((out.shape[0], 1), dtype=np.float64), cs], axis=1)
            out = (csum[:, 2 * r + 1:] - csum[:, :-(2 * r + 1)]) / (2 * r + 1)
    return out


def _gauss_blur(arr: np.ndarray, sigma_px: float) -> np.ndarray:
    """Approximate Gaussian blur (3 box passes) with matching variance."""
    if sigma_px <= 0.2:
        return arr.copy()
    r = max(1, int(round((math.sqrt(1.0 + 4.0 * sigma_px * sigma_px) - 1.0) / 2.0)))
    out = arr
    for _ in range(3):
        out = _box_blur(out, r)
    return out


def _harmonic_extend(vals: np.ndarray, valid: np.ndarray, px_m: float, iterations: int = 120) -> np.ndarray:
    """Extiende vals fuera de valid resolviendo Laplace con condicion Dirichlet vals en valid.

    Igual a vals en valid; fuera arranca con promedio local normalizado (~300 m) y relaja por
    Gauss-Seidel rojo-negro (acotado entre min y max de vals y continuo al cruzar el borde de valid).
    """
    if not np.any(valid):
        return np.zeros_like(vals, dtype=np.float64)
    v0 = np.where(valid, vals, 0.0).astype(np.float64)
    w0 = valid.astype(np.float64)
    r = max(1, int(round(300.0 / px_m)))
    den = _box_blur(w0, r)
    est = np.where(den > 1e-9, _box_blur(v0, r) / np.maximum(den, 1e-12), float(np.mean(vals[valid])))
    est = np.where(valid, vals, est)
    rr, cc = np.indices(vals.shape)
    free = ~valid
    neighbors = []
    for m in (free & ((rr + cc) % 2 == 0), free & ((rr + cc) % 2 == 1)):
        ir, ic = np.nonzero(m)
        neighbors.append((ir, ic, ir + 1, ic + 1))
    for _ in range(iterations):
        for ir, ic, pir, pic in neighbors:
            p = np.pad(est, 1, mode="edge")
            est[ir, ic] = 0.25 * (p[pir - 1, pic] + p[pir + 1, pic] + p[pir, pic - 1] + p[pir, pic + 1])
    return np.where(valid, vals, est)


def _local_median_offset(diff: np.ndarray, both: np.ndarray, px_m: float) -> np.ndarray:
    """Local median of (INEGI - GLO-30) on ~MEDIAN_BLOCK_M blocks, smoothed and interpolated to NaN blocks."""
    h, w = diff.shape
    bp = max(1, int(round(MEDIAN_BLOCK_M / px_m)))
    nbr = math.ceil(h / bp)
    nbc = math.ceil(w / bp)
    pad_h, pad_w = nbr * bp - h, nbc * bp - w
    dpad = np.pad(diff, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=np.nan)
    bpad = np.pad(both, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=False)
    dblk = np.where(bpad, dpad, np.nan).reshape(nbr, bp, nbc, bp).transpose(0, 2, 1, 3).reshape(nbr, nbc, bp * bp)
    cnt = bpad.reshape(nbr, bp, nbc, bp).transpose(0, 2, 1, 3).reshape(nbr, nbc, bp * bp).sum(axis=2)
    min_cnt = max(2, int(0.05 * bp * bp))
    good = cnt >= min_cnt
    coarse = np.full((nbr, nbc), np.nan, dtype=np.float64)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        if np.any(good):
            coarse[good] = np.nanmedian(dblk[good], axis=1)
        global_med = float(np.median(diff[both])) if np.any(both) else 0.0
    # Fill blocks without enough overlap by wavefront neighbor medians until all have a value.
    filled = np.isfinite(coarse)
    cur = np.where(filled, coarse, 0.0)
    if not np.any(filled):
        cur[:] = global_med
        filled[:] = True
    while not np.all(filled):
        nxt = cur.copy()
        newly = np.zeros_like(filled)
        for r in range(nbr):
            for c in range(nbc):
                if filled[r, c]:
                    continue
                vals = []
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < nbr and 0 <= cc < nbc and filled[rr, cc]:
                        vals.append(cur[rr, cc])
                if vals:
                    nxt[r, c] = float(np.median(vals))
                    newly[r, c] = True
        cur = nxt
        filled |= newly
    # Smooth coarse offset field (sigma in coarse blocks).
    sig_blocks = max(0.5, OFFSET_SMOOTH_M / (bp * px_m))
    smooth = _gauss_blur(cur, sig_blocks)
    up = np.asarray(Image.fromarray(smooth.astype(np.float32), mode="F").resize((w, h), Image.BILINEAR), dtype=np.float64)
    return up


def _read_glb_tris(path: Path) -> np.ndarray:
    """Triangulos POSITION (N, 3, 3) en coordenadas locales del GLB."""
    data = path.read_bytes()
    off = 12
    chunks = {}
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunks[ctype] = data[off + 8:off + 8 + clen]
        off += 8 + clen
    gltf = json.loads(chunks[b"JSON"].rstrip().decode("utf-8"))
    blob = chunks[b"BIN\x00"]
    dt_map = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32}

    def read_acc(idx):
        acc = gltf["accessors"][idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[acc["type"]]
        dt = "<f4" if acc["componentType"] == 5126 else dt_map[acc["componentType"]]
        size = np.dtype(dt).itemsize
        stride = bv.get("byteStride") or size * ncomp
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        out = np.empty((acc["count"], ncomp), dtype=np.float64)
        for i in range(acc["count"]):
            row = np.frombuffer(blob, dtype=dt, count=ncomp, offset=start + i * stride)
            out[i] = row
        return out

    tris = []
    for mesh in gltf["meshes"]:
        for prim in mesh["primitives"]:
            pos = read_acc(prim["attributes"]["POSITION"])
            idx = read_acc(prim["indices"]).astype(np.int64).reshape(-1) if "indices" in prim else np.arange(len(pos))
            tris.append(pos[idx.reshape(-1, 3)])
    return np.concatenate(tris, axis=0)


def _ma_model_triangles_merc(anchor_msnm: float) -> np.ndarray:
    """Triangulos de lod0 y lod1 del modelo en (x EPSG:3857, y EPSG:3857, cota msnm)."""
    meta = json.loads((MONTE_ALBAN_DIR / "meta.json").read_text(encoding="utf-8"))
    lon0, lat0 = meta["center"]
    h = math.radians(float(meta.get("heading_deg", 0.0)))
    scale = plaza.EARTH_RADIUS_M * math.cos(math.radians(lat0))
    my0 = plaza.mercator_y(lat0)
    tris = np.concatenate([
        _read_glb_tris(MONTE_ALBAN_DIR / "lod0.glb"),
        _read_glb_tris(MONTE_ALBAN_DIR / "lod1.glb"),
    ], axis=0)
    x, y, z = tris[..., 0], tris[..., 1], tris[..., 2]
    e = x * math.cos(h) - z * math.sin(h)
    n = -(x * math.sin(h) + z * math.cos(h))
    mx = EARTH_RADIUS * (math.radians(lon0) + e / scale)
    my = EARTH_RADIUS * (my0 + n / scale)
    return np.stack([mx, my, y + anchor_msnm], axis=-1)


def _plaza_poly_to_merc(geom):
    def ring_pts(ring):
        arr = np.asarray(ring.coords)
        return [lonlat_to_mercator(*plaza.to_lonlat(float(p[0]), float(p[1]))) for p in arr]
    return Polygon(ring_pts(geom.exterior), [ring_pts(r) for r in geom.interiors])


def _dilate1(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    h, w = mask.shape
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            r_src = slice(max(0, -dr), min(h, h - dr))
            c_src = slice(max(0, -dc), min(w, w - dc))
            r_dst = slice(max(0, dr), min(h, h + dr))
            c_dst = slice(max(0, dc), min(w, w + dc))
            out[r_dst, c_dst] |= mask[r_src, c_src]
    return out


def _min3x3(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Minimo en ventana 3x3 ignorando NaN; devuelve (valor, hay_valor_finito)."""
    a = np.where(np.isfinite(arr), arr, np.inf)
    out = np.full_like(a, np.inf)
    h, w = arr.shape
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            src = np.full_like(a, np.inf)
            r_s = slice(max(0, -dr), min(h, h - dr))
            c_s = slice(max(0, -dc), min(w, w - dc))
            r_d = slice(max(0, dr), min(h, h + dr))
            c_d = slice(max(0, dc), min(w, w + dc))
            src[r_d, c_d] = a[r_s, c_s]
            out = np.minimum(out, src)
    return out, np.isfinite(out)


def _ma_lower_under_model(elev: np.ndarray, dst_transform) -> tuple[np.ndarray, int]:
    """Rebaja a min(terreno, superficie minima del modelo en la celda - 1.0 m) en pixeles que influyen en la huella.

    superficie_min en la celda es el minimo exacto de las alturas lineales de los triangulos del modelo
    (lod0 y lod1) recortados a la celda. El minimo 3x3 previo aplica la formula asegura que cualquier pixel
    que aporte peso bilineal dentro de la huella queda por debajo de la superficie del modelo. El pixel
    del centro y sus 3 vecinos bilineales no se tocan (siguen dando 1910.0 m y el ancla no se mueve).
    """
    foot_merc = _plaza_poly_to_merc(plaza.monte_alban_footprint())
    meta = json.loads((MONTE_ALBAN_DIR / "meta.json").read_text(encoding="utf-8"))
    h, w = elev.shape
    px_w, px_h = dst_transform.a, -dst_transform.e
    xmin, ymax = dst_transform.c, dst_transform.f
    mask0 = rasterize([(foot_merc, 1)], out_shape=(h, w), transform=dst_transform,
                      fill=0, dtype="uint8", all_touched=True).astype(bool)
    mask_infl = _dilate1(mask0)

    rr_m = np.nonzero(mask_infl.any(axis=1))[0]
    cc_m = np.nonzero(mask_infl.any(axis=0))[0]
    r0_box = max(0, int(rr_m.min()) - 2)
    r1_box = min(h, int(rr_m.max()) + 3)
    c0_box = max(0, int(cc_m.min()) - 2)
    c1_box = min(w, int(cc_m.max()) + 3)

    tris = _ma_model_triangles_merc(float(meta["ancla_terreno_msnm"]))
    polys, keep = [], []
    for i, t in enumerate(tris):
        poly = Polygon([(t[0, 0], t[0, 1]), (t[1, 0], t[1, 1]), (t[2, 0], t[2, 1])])
        if poly.area >= 1e-6:
            polys.append(poly)
            keep.append(i)
    keep_arr = np.array(keep, dtype=np.int64)
    M = np.ones((len(polys), 3, 3), dtype=np.float64)
    M[:, :, 0] = tris[keep_arr][:, :, 0]
    M[:, :, 1] = tris[keep_arr][:, :, 1]
    coefs = np.linalg.solve(M, tris[keep_arr][:, :, 2][:, :, None])[:, :, 0]

    min_s = np.full((h, w), np.nan, dtype=np.float64)
    for poly, (a, b, c) in zip(polys, coefs):
        bx0, by0, bx1, by1 = poly.bounds
        c0 = max(c0_box, int(math.floor((bx0 - xmin) / px_w)) - 1)
        c1 = min(c1_box - 1, int(math.floor((bx1 - xmin) / px_w)) + 1)
        r0 = max(r0_box, int(math.floor((ymax - by1) / px_h)) - 1)
        r1 = min(r1_box - 1, int(math.floor((ymax - by0) / px_h)) + 1)
        if c0 > c1 or r0 > r1:
            continue
        rr, cc = np.meshgrid(np.arange(r0, r1 + 1), np.arange(c0, c1 + 1), indexing="ij")
        boxes = shapely.box(xmin + cc * px_w, ymax - (rr + 1) * px_h, xmin + (cc + 1) * px_w, ymax - rr * px_h)
        inters = shapely.intersection(poly, boxes)
        ok = shapely.area(inters) > 1e-7
        if not np.any(ok):
            continue
        sub_in = inters[ok]
        sr, sc = rr[ok], cc[ok]
        xy, idx_arr = shapely.get_coordinates(sub_in, return_index=True)
        zv = a * xy[:, 0] + b * xy[:, 1] + c
        gmin = np.full(len(sub_in), np.inf)
        np.minimum.at(gmin, idx_arr, zv)
        for k in range(len(sub_in)):
            r, col = int(sr[k]), int(sc[k])
            prev = min_s[r, col]
            zmin = float(gmin[k])
            min_s[r, col] = zmin if math.isnan(prev) else min(prev, zmin)

    min_f, has_f = _min3x3(min_s)
    mx_c, my_c = lonlat_to_mercator(*meta["center"])
    cc_c = int(math.floor((mx_c - xmin) / px_w))
    cr_c = int(math.floor((ymax - my_c) / px_h))
    center_block = elev[cr_c:cr_c + 2, cc_c:cc_c + 2].copy()

    out = elev.copy()
    apply = mask_infl & has_f
    out[apply] = np.minimum(out[apply], (min_f - MONTE_ALBAN_CLEARANCE_M)[apply])
    out[cr_c:cr_c + 2, cc_c:cc_c + 2] = center_block
    return out, int(apply.sum())


def build_dem(
    tif_paths: Path | list[Path] | None,
    out_dir: Path,
    bbox: list[float],
    minzoom: int = 10,
    maxzoom: int = 13,
    pad_tiles: int = 1,
    tile_size: int = 256,
    workdir: Path | None = None,
    transition_m: float = TRANSITION_M,
) -> dict:
    workdir = Path(workdir) if workdir is not None else DEFAULT_WORKDIR
    paths = [Path(tif_paths)] if isinstance(tif_paths, (str, Path)) else [Path(p) for p in (tif_paths or [])]
    if not paths:
        for tile_name in RELIEF_CFG["teselas"]:
            local = workdir / tile_name
            base = Path(tile_name).stem
            _download(f"https://copernicus-dem-30m.s3.amazonaws.com/{base}/{base}.tif", local)
            paths.append(local)
    out_dir.mkdir(parents=True, exist_ok=True)
    w, s, e, n = bbox
    written = 0
    elev_min = None
    elev_max = None
    bbox_tile_counts = {}
    inegi_hojas = [h["clave"] for h in CIUDAD["pipeline"]["inegi"]["hojas"]]

    for z in range(minzoom, maxzoom + 1):
        tiles = list(mercantile.tiles(w, s, e, n, [z]))
        xs = [t.x for t in tiles]
        ys = [t.y for t in tiles]
        x0, x1 = min(xs) - pad_tiles, max(xs) + pad_tiles
        y0, y1 = min(ys) - pad_tiles, max(ys) + pad_tiles
        ntx, nty = x1 - x0 + 1, y1 - y0 + 1
        width_px, height_px = ntx * tile_size, nty * tile_size
        b_lo = mercantile.xy_bounds(x0, y1, z)
        b_hi = mercantile.xy_bounds(x1, y0, z)
        xmin, ymin, xmax, ymax = b_lo.left, b_lo.bottom, b_hi.right, b_hi.top
        dst_transform = from_bounds(xmin, ymin, xmax, ymax, width_px, height_px)
        # Pixel size in ground meters near the bbox latitude (for meter-scaled filters).
        lat_mid = 0.5 * (s + n)
        px_m = (xmax - xmin) / width_px * math.cos(math.radians(lat_mid))

        with ExitStack() as stack:
            ter = _mosaic_inegi_terreno(stack, workdir, dst_transform, (height_px, width_px))
            cop = _mosaic_copernicus(stack, paths, dst_transform, (height_px, width_px))

        valid_ter = np.isfinite(ter) & (ter > 0)
        valid_cop = np.isfinite(cop) & (cop > 0)
        both = valid_ter & valid_cop
        diff = np.where(both, ter - cop, np.nan)
        offset = _local_median_offset(diff, both, px_m)
        cop_corr = np.where(valid_cop, cop + offset, np.nan)

        # Far fallback outside Copernicus (cotaRellenoM), smoothly blended over transition_m.
        d_cop = _distance_to_mask_m(valid_cop, px_m)
        cop_ext = _harmonic_extend(np.where(valid_cop, cop_corr, 0.0), valid_cop, px_m)
        u_cop = 1.0 - _smoothstep(d_cop / transition_m)
        elev_far = u_cop * cop_ext + (1.0 - u_cop) * FILL_ELEVATION_M

        # Outside INEGI: smooth 300 m crossfade from harmonic continuation of INEGI into corrected Copernicus.
        # Inside INEGI (w=1): pure INEGI average-reduced terrain (zero Copernicus mixing).
        d_ter = _distance_to_mask_m(valid_ter, px_m)
        ter_ext = _harmonic_extend(np.where(valid_ter, ter, 0.0), valid_ter, px_m)
        w_ter = 1.0 - _smoothstep(d_ter / transition_m)
        elev = w_ter * ter_ext + (1.0 - w_ter) * elev_far
        elev = np.where(np.isfinite(elev), elev, FILL_ELEVATION_M)
        ma_lowered = 0
        if z in MONTE_ALBAN_DEM_ZOOMS:
            # Bajo la huella de Monte Alban el terreno se rebaja para no asomar sobre el modelo.
            elev, ma_lowered = _ma_lower_under_model(elev, dst_transform)

        n_tiles = 0
        z_min, z_max = float(elev.min()), float(elev.max())
        for tx in range(x0, x1 + 1):
            for ty in range(y0, y1 + 1):
                r0, c0 = (ty - y0) * tile_size, (tx - x0) * tile_size
                sub = elev[r0:r0 + tile_size, c0:c0 + tile_size]
                rgb = encode_terrarium(sub, STEP_M.get(z, STEP_FAR_M))
                p = out_dir / str(z) / str(tx) / f"{ty}.webp"
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(rgb, mode="RGB").save(p, format="WEBP", lossless=True, quality=100, method=6)
                written += 1
                n_tiles += 1
        elev_min = z_min if elev_min is None else min(elev_min, z_min)
        elev_max = z_max if elev_max is None else max(elev_max, z_max)
        bbox_tile_counts[str(z)] = {
            "bbox_tiles": (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1),
            "written_with_padding": n_tiles,
            "inegi_coverage_frac": round(float(valid_ter.mean()), 4),
            "monte_alban_pixels_rebajados": ma_lowered,
        }

    stats = {
        "minzoom": minzoom,
        "maxzoom": maxzoom,
        "tiles_written": written,
        "elevation_min_m": round(elev_min, 2) if elev_min is not None else None,
        "elevation_max_m": round(elev_max, 2) if elev_max is not None else None,
        "per_zoom": bbox_tile_counts,
        "step_m": {str(k): v for k, v in STEP_M.items()},
        "transicion_relleno_m": transition_m,
        "source": "INEGI MDE terreno 1.5 m (principal, promedio) + Copernicus DEM GLO-30 corregido con diferencia mediana local (relleno)",
        "source_tif": [p.name for p in paths] if paths else [str(t) for t in RELIEF_CFG["teselas"]],
        "inegi_terreno_hojas": inegi_hojas,
        "vertical_datum_note": "INEGI MDE terreno 1.5 m heights above mean sea level; Copernicus GLO-30 fill locally median-aligned to INEGI with a smooth transition.",
    }
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tif", type=Path, nargs="+", action="extend", default=None,
                    help="Teselas GeoTIFF Copernicus GLO-30 para el relleno (por defecto, pipeline.relieve.teselas en workdir)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR,
                    help="Carpeta de datos crudos (contiene inegi/*_t.zip y teselas Copernicus)")
    ap.add_argument("--bbox", default=DEFAULT_BBOX)
    ap.add_argument("--minzoom", type=int, default=10)
    ap.add_argument("--maxzoom", type=int, default=13)
    ap.add_argument("--pad-tiles", type=int, default=1)
    ap.add_argument("--transition-m", type=float, default=TRANSITION_M)
    ap.add_argument("--stats-out", type=Path, default=None)
    args = ap.parse_args()
    bbox = [float(v) for v in args.bbox.split(",")]
    stats = build_dem(
        args.tif, args.out, bbox, args.minzoom, args.maxzoom, args.pad_tiles,
        workdir=args.workdir, transition_m=args.transition_m,
    )
    text = json.dumps(stats, indent=2)
    print(text)
    if args.stats_out:
        args.stats_out.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
