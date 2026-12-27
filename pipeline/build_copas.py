#!/usr/bin/env python3
"""Measure city-wide tree canopies and crowns from INEGI 1.5 m surface/terrain models.

Canopy pixel = surface - terrain >= 2.5 m, outside building footprints (2 m buffer),
where Google Open Buildings temporal presence < 0.5. Trees are local maxima of the
smoothed canopy surface; large continuous canopies are split into several trees by
k-means so their crowns cover the canopy without a grid. Each tree gets position,
measured height and measured crown width; positions are kept clear of buildings
(+1 m), roads, water, pitches, airport pavement, bridges, towers/poles and
non-exempt landmark footprints.

Outputs an intermediate gzip JSON in <workdir>/copas.json.gz consumed by
build_green.py (zones) and build_surfaces.py (far-view canopy layer). No network.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize, shapes
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.validation import make_valid

ROOT = Path(__file__).resolve().parent.parent
CIUDAD = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
DEFAULT_BBOX = ",".join(f"{v:.3f}" for v in CIUDAD["bbox"])
DEFAULT_WORKDIR = Path(__file__).resolve().parent / ".cache" / "work"
DEFAULT_OUT = "copas.json.gz"
UTM = "EPSG:32614"
CANOPY_MIN_HEIGHT_M = 2.5
GOOGLE_MIN_PRESENCE = 0.5
BUILDING_MARGIN_M = 2.0
TREE_BUILDING_MARGIN_M = 1.0
PEAK_SIGMA_PX = 1.8
SMALL_SIGMA_PX = 0.8
PEAK_RADIUS_PX = 2
PEAK_MIN_HEIGHT_M = 2.0
MAX_CROWN_M = 14.0
MIN_CROWN_M = 2.5
MAX_TREE_HEIGHT_M = 60.0
SAMPLE_SEED = 20261226
SHRUB_MIN_HEIGHT_M = 1.0
SHRUB_MAX_HEIGHT_M = 2.5
SHRUB_MIN_SEPARATION_M = 4.0
TREE_SEPARATION_M = 1.0
SHRUB_ZONES_PATH = ROOT / "pipeline" / "data" / "verde.geojson"
EXEMPT_HIT_IDS = {"zocalo", "alameda", "monte-alban"}
ATTRIBUTION = (
    "Copas medidas con INEGI (modelos digitales de elevación 1.5 m) y Google Open Buildings; "
    "ubicaciones representativas de copa, no árboles inventariados."
)
ROAD_HALF_WIDTH = {
    "motorway": 5.5, "motorway_link": 4.5, "trunk": 5.5, "trunk_link": 4.5,
    "primary": 5.0, "primary_link": 4.0, "secondary": 4.0, "secondary_link": 3.2,
    "tertiary": 3.2, "tertiary_link": 2.6, "residential": 2.4, "living_street": 2.4,
    "living_street_area": 2.4, "unclassified": 2.4, "road": 2.4, "service": 1.8,
    "services": 1.8, "pedestrian": 1.4, "footway": 0.9, "cycleway": 0.9,
    "path": 0.9, "steps": 0.9, "track": 1.5, "platform": 0.8, "busway": 2.4,
    "construction": 1.2, "ladder": 0.8,
}


def load_inegi(workdir: Path, bbox_utm: tuple[float, float, float, float]):
    x0, y0, x1, y1 = bbox_utm
    src = {"ms": [], "mt": []}
    for p in sorted((workdir / "inegi").glob("*.zip")):
        import zipfile

        names = [n for n in zipfile.ZipFile(p).namelist() if n.lower().endswith(".tif")]
        if not names:
            continue
        name = names[0].replace("\\", "/")
        ds = rasterio.open(f"/vsizip/{p}/{name}")
        b = ds.bounds
        if b[0] >= x1 or b[2] <= x0 or b[1] >= y1 or b[3] <= y0:
            ds.close()
            continue
        src["ms" if "_ms" in name.lower() else "mt"].append(ds)
    if not src["ms"] or not src["mt"]:
        raise SystemExit("Faltan rasters INEGI en <workdir>/inegi")
    surf, tr = merge(src["ms"], bounds=bbox_utm, nodata=-9999)
    terr, _ = merge(src["mt"], bounds=bbox_utm, nodata=-9999)
    for ds in src["ms"] + src["mt"]:
        ds.close()
    h = min(surf.shape[1], terr.shape[1])
    w = min(surf.shape[2], terr.shape[2])
    S = surf[0, :h, :w]
    T = terr[0, :h, :w].copy()
    del surf, terr
    H = S - T
    H[(S < 0) | (T < 0)] = 0
    del S
    return H.astype(np.float32), T.astype(np.float32), tr


def load_building_mask(workdir: Path, transform, shape_hw, bbox, to_utm) -> np.ndarray:
    h, w = shape_hw
    box = shapely.box(*bbox)
    sources: list[Path] = []
    cache = workdir / "overture_building_bbox.json.gz"
    if cache.exists():
        sources.append(cache)
    extra = ROOT / "pipeline" / "source" / "huellas_inegi.json.gz"
    if extra.exists():
        sources.append(extra)
    geoms = []
    for path in sources:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            raw = json.load(fh)
        rows = raw.get("features", []) if isinstance(raw, dict) else raw
        for r in rows:
            geom = r.get("geometry") or r.get("geom")
            if geom is None:
                continue
            g = shape(geom)
            if not g.intersects(box):
                continue
            geoms.append(shapely.transform(g, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1]))))
    return rasterize(
        [(g.buffer(BUILDING_MARGIN_M), 1) for g in geoms],
        out_shape=(h, w),
        transform=transform,
        dtype="uint8",
    )


def load_google_presence(workdir: Path, transform, shape_hw) -> np.ndarray:
    h, w = shape_hw
    P = np.zeros((h, w), dtype="float32")
    with rasterio.open(workdir / "google_heights_2023.tif") as G:
        reproject(
            rasterio.band(G, min(2, G.count)),
            P,
            dst_transform=transform,
            dst_crs=UTM,
            resampling=Resampling.bilinear,
        )
    return P


def gaussian_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    r = max(1, int(3 * sigma))
    x = np.arange(-r, r + 1)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    k /= k.sum()
    out = np.zeros_like(a)
    pad = np.pad(a, ((r, r), (0, 0)), mode="constant")
    for i, ki in enumerate(k):
        out += ki * pad[i : i + a.shape[0], :]
    pad = np.pad(out, ((0, 0), (r, r)), mode="constant")
    out2 = np.zeros_like(a)
    for i, ki in enumerate(k):
        out2 += ki * pad[:, i : i + a.shape[1]]
    return out2


def rasterize_exclusions(workdir: Path, transform, shape_hw, to_utm, huellas_path: Path) -> np.ndarray:
    """Mask of places where a tree trunk must not stand (non-road items)."""
    h, w = shape_hw
    items: list[tuple[Polygon, int]] = []

    def to_metric(g):
        return shapely.transform(g, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])))

    hit_items: list[tuple[Polygon, int]] = []
    all_hit_items: list[tuple[Polygon, int]] = []

    def add_geom(g, buffer_m: float = 0.0, hit: bool = False, all_hit: bool = False):
        if g is None or g.is_empty:
            return
        if not g.is_valid:
            g = make_valid(g)
        parts = [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
        for part in parts:
            if part.geom_type != "Polygon" or part.is_empty:
                continue
            p = part.buffer(buffer_m) if buffer_m else part
            if not p.is_empty:
                if all_hit and not hit:
                    # Huellas exentas (Zócalo/Alameda/Monte Albán): solo para arbustos/plantas nuevas,
                    # los árboles medidos sí pueden estar dentro.
                    all_hit_items.append((p, 1))
                    continue
                items.append((p, 1))
                if hit:
                    hit_items.append((p, 1))
                if all_hit:
                    all_hit_items.append((p, 1))

    def add_polygon_file(path: Path, kinds: set[str], buffer_m: float = 0.0):
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        for f in data.get("features", []):
            kind = str((f.get("properties") or {}).get("kind", ""))
            if kind not in kinds:
                continue
            add_geom(to_metric(shape(f["geometry"])), buffer_m)

    # Water, pools, playgrounds and running tracks.
    add_polygon_file(ROOT / "pipeline" / "data" / "suelos.geojson", {"water", "pool", "playground", "track"}, 0.3)
    # Sports pitches.
    add_polygon_file(ROOT / "pipeline" / "data" / "verde.geojson", {"pitch"}, 0.3)
    # Airport pavement (runway, taxiways, aprons, pads; not the grass field).
    add_polygon_file(ROOT / "public" / "data" / "aeropuerto.geojson", {"runway", "taxiway", "apron", "pad", "mark"}, 0.2)

    # Landmark footprints: all except Zócalo, Alameda de León and Monte Albán.
    if huellas_path.exists():
        data = json.loads(huellas_path.read_text(encoding="utf-8"))
        for f in data.get("features", []):
            fid = str((f.get("properties") or {}).get("id", ""))
            if fid in EXEMPT_HIT_IDS:
                add_geom(to_metric(shape(f["geometry"])), 0.0, all_hit=True)
                continue
            add_geom(to_metric(shape(f["geometry"])), 0.5, hit=True, all_hit=True)

    # OSM carriageways (sidewalks stay free) and bridges/tower footprints in raw work data.
    highways = workdir / "osm_highways.json"
    if highways.exists():
        raw = json.loads(highways.read_text(encoding="utf-8"))
        for e in raw.get("elements", []):
            t = e.get("tags") or {}
            cls = t.get("highway")
            if cls not in ROAD_HALF_WIDTH:
                continue
            pts = e.get("geometry") or []
            if len(pts) < 2:
                continue
            line_ll = [(p["lon"], p["lat"]) for p in pts if "lon" in p and "lat" in p]
            if len(line_ll) < 2:
                continue
            line = to_metric(LineString(line_ll))
            bridge = t.get("bridge") not in (None, "no")
            half = ROAD_HALF_WIDTH.get(cls, 2.0) + (2.0 if bridge else 0.0)
            add_geom(line.buffer(half))
    heights = workdir / "osm_heights.json"
    if heights.exists():
        raw = json.loads(heights.read_text(encoding="utf-8"))
        for e in raw.get("elements", []):
            t = e.get("tags") or {}
            if t.get("man_made") not in ("tower", "mast", "pole") and t.get("power") not in ("tower", "pole"):
                continue
            pts = e.get("geometry") or []
            if len(pts) < 3:
                continue
            ll = [(p["lon"], p["lat"]) for p in pts if "lon" in p and "lat" in p]
            if len(ll) < 3:
                continue
            add_geom(to_metric(Polygon(ll)).buffer(1.5))
    for extra in (workdir / "osm_torres.json",):
        if extra.exists():
            try:
                raw = json.loads(extra.read_text(encoding="utf-8"))
            except Exception:
                continue
            for e in raw.get("elements", []):
                t = e.get("tags") or {}
                if not (t.get("man_made") in ("tower", "mast", "pole") or t.get("power") in ("tower", "pole")):
                    continue
                if "lon" in e and "lat" in e:
                    x, y = to_utm.transform(e["lon"], e["lat"])
                    add_geom(Point(x, y).buffer(3.0))
                elif e.get("center"):
                    x, y = to_utm.transform(e["center"]["lon"], e["center"]["lat"])
                    add_geom(Point(x, y).buffer(3.0))

    if not items:
        z = np.zeros((h, w), dtype="uint8")
        return z, z, z
    excl = rasterize(items, out_shape=(h, w), transform=transform, dtype="uint8")
    hit_mask = rasterize(hit_items, out_shape=(h, w), transform=transform, dtype="uint8") if hit_items else np.zeros_like(excl)
    all_hit = rasterize(all_hit_items, out_shape=(h, w), transform=transform, dtype="uint8") if all_hit_items else np.zeros_like(excl)
    return excl, hit_mask, all_hit

def watershed_bfs(copa: np.ndarray, peaks: np.ndarray) -> np.ndarray:
    h, w = copa.shape
    labels = np.zeros((h, w), dtype="int32")
    ys, xs = np.nonzero(peaks)
    n = len(ys)
    if n == 0:
        return labels
    labels[ys, xs] = np.arange(1, n + 1, dtype="int32")
    flat_copa = copa.ravel()
    flat_labels = labels.ravel()
    front = (ys.astype(np.int64) * w + xs.astype(np.int64))
    while front.size:
        fy = front // w
        fx = front % w
        cands = []
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny = fy + dy
            nx = fx + dx
            ok = (ny >= 0) & (ny < h) & (nx >= 0) & (nx < w)
            cands.append(ny[ok] * w + nx[ok])
        f = np.unique(np.concatenate(cands)) if cands else np.empty(0, dtype=np.int64)
        if f.size == 0:
            break
        take = f[flat_copa[f] & (flat_labels[f] == 0)]
        if take.size == 0:
            break
        ty = take // w
        tx = take % w
        labs = np.zeros(take.size, dtype="int32")
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny = ty + dy
            nx = tx + dx
            ok = (ny >= 0) & (ny < h) & (nx >= 0) & (nx < w)
            nl = np.zeros(take.size, dtype="int32")
            nl[ok] = flat_labels[ny[ok] * w + nx[ok]]
            labs = np.where((labs == 0) & (nl > 0), nl, labs)
        flat_labels[take] = labs
        front = take[labs > 0]
    return labels


def kmeans_split(py: np.ndarray, px: np.ndarray, ph: np.ndarray, k: int) -> list[np.ndarray]:
    """Deterministic k-means on pixel coordinates (no grid)."""
    n = len(py)
    centers = np.empty((k, 2), dtype="float64")
    j0 = int(np.argmax(ph))
    centers[0] = (py[j0], px[j0])
    d2 = (py - centers[0, 0]) ** 2 + (px - centers[0, 1]) ** 2
    for c in range(1, k):
        j = int(np.argmax(d2))
        centers[c] = (py[j], px[j])
        d2 = np.minimum(d2, (py - centers[c, 0]) ** 2 + (px - centers[c, 1]) ** 2)
    lab = np.zeros(n, dtype="int32")
    for _ in range(12):
        d = (py[:, None] - centers[None, :, 0]) ** 2 + (px[:, None] - centers[None, :, 1]) ** 2
        lab = d.argmin(axis=1).astype("int32")
        for c in range(k):
            sel = lab == c
            if sel.any():
                centers[c, 0] = py[sel].mean()
                centers[c, 1] = px[sel].mean()
            else:
                far = int(np.argmax(d.min(axis=1)))
                centers[c] = (py[far], px[far])
                lab[far] = c
    return [np.flatnonzero(lab == c) for c in range(k)]


def extract_trees(
    H: np.ndarray,
    T: np.ndarray,
    M: np.ndarray,
    copa: np.ndarray,
    allowed: np.ndarray,
    transform,
    to_ll,
    clear,
    pequenos_frac: float = 0.0,
) -> list[tuple[int, int, float, float, float]]:
    """Return (col,row,height_m,crown_m,elev_m) for each measured tree."""
    h, w = copa.shape
    Hc = np.where(copa, H, 0.0).astype("float32")
    Hs = gaussian_blur(Hc, PEAK_SIGMA_PX)

    def local_peaks(field: np.ndarray, mask: np.ndarray, r: int, min_h: float) -> np.ndarray:
        mx = np.full_like(field, -1.0)
        pad = np.pad(field, r, mode="constant")
        for dy in range(0, 2 * r + 1):
            for dx in range(0, 2 * r + 1):
                if dx == r and dy == r:
                    continue
                mx = np.maximum(mx, pad[dy : dy + h, dx : dx + w])
        out = mask & (field > mx) & (field >= min_h)
        del mx, pad
        return out

    peaks = local_peaks(Hs, copa, PEAK_RADIUS_PX, PEAK_MIN_HEIGHT_M)
    peaks_count = int(peaks.sum())
    del Hs
    labels = watershed_bfs(copa, peaks)
    del peaks, Hc
    # Small crowns next to walls (bugambilia-size 2.5-4 m): second pass only on
    # still-unlabelled canopy within ~6.5 m of building footprints.
    unl = copa & (labels == 0)
    if unl.any():
        near = M > 0
        for _ in range(3):
            p = np.pad(near, 1, mode="constant")
            near = (
                p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:] | p[1:-1, 1:-1]
            )
        unl_near = unl & near
        del near
        if unl_near.any():
            Hsmall = gaussian_blur(np.where(copa, H, 0.0).astype("float32"), SMALL_SIGMA_PX)
            peaks2 = local_peaks(Hsmall, unl_near, PEAK_RADIUS_PX, 0.5)
            del Hsmall
            if peaks2.any() and pequenos_frac < 1.0:
                py2, px2 = np.nonzero(peaks2)
                hsh = ((px2.astype(np.int64) * 73856093) ^ (py2.astype(np.int64) * 19349663)) & 1023
                keep = hsh < int(round(pequenos_frac * 1024))
                peaks2 = np.zeros_like(peaks2)
                peaks2[py2[keep], px2[keep]] = True
            if peaks2.any():
                labels2 = watershed_bfs(unl_near, peaks2)
                off = int(labels.max())
                labels[labels2 > 0] = labels2[labels2 > 0] + off
                peaks_count += int(peaks2.sum())
                del labels2
            del peaks2
        del unl_near
    del unl
    flat = labels.ravel()
    idx = np.flatnonzero(flat > 0)
    labels_v = flat[idx]
    order = np.argsort(labels_v, kind="stable")
    idx = idx[order]
    labels_v = labels_v[order]
    counts = np.bincount(labels_v)
    starts = np.concatenate(([0], np.cumsum(counts)))
    max_area_px = (np.pi / 4.0) * (MAX_CROWN_M / 1.5) ** 2
    Hflat = H.ravel()
    Tflat = T.ravel()
    allow_flat = allowed.ravel()
    trees: list[tuple[int, int, float, float, float]] = []
    stats = {"peaks": int(peaks_count), "basins": int(counts.size - 1), "small": 0, "tall": 0, "blocked": 0, "clear": 0}
    for li in range(counts.size):
        a = int(counts[li])
        if a == 0:
            continue
        s, e = int(starts[li]), int(starts[li + 1])
        pix = idx[s:e]
        py, px = divmod(pix, w)
        py = py.astype("float64")
        px = px.astype("float64")
        ph = Hflat[pix]
        groups = [np.arange(a)]
        final_groups: list[np.ndarray] = []
        while groups:
            g0 = groups.pop()
            if g0.size <= max_area_px:
                final_groups.append(g0)
                continue
            k = int(np.ceil(g0.size / max_area_px))
            parts = kmeans_split(py[g0], px[g0], ph[g0], k)
            for part in parts:
                if part.size == 0:
                    continue
                groups.append(g0[part] if part.size != g0.size else g0)
        for g in final_groups:
            if g.size == 0:
                continue
            area_m2 = g.size * 2.25
            crown_m = 2.0 * np.sqrt(area_m2 / np.pi)
            if crown_m < MIN_CROWN_M:
                stats["small"] += 1
                continue
            gy = py[g].astype(np.int64)
            gx = px[g].astype(np.int64)
            gpix = pix[g]
            heights = Hflat[gpix]
            height_m = float(heights.max())
            if height_m < CANOPY_MIN_HEIGHT_M or height_m > MAX_TREE_HEIGHT_M:
                stats["tall"] += 1
                continue
            # Tall, very narrow blobs are poles, antennas or towers rather than trees.
            if crown_m < 3.5 and height_m / max(crown_m, 0.1) > 5.5:
                stats["tall"] += 1
                continue
            # Pick the highest allowed pixel of the crown for the trunk position.
            ok = allow_flat[gpix]
            if not ok.any():
                stats["blocked"] += 1
                continue
            cand = np.flatnonzero(ok)
            order_h = cand[np.argsort(-heights[cand], kind="stable")]
            chosen = -1
            for j in order_h[:12]:
                cx = int(gx[j])
                cy = int(gy[j])
                x, y = transform * (cx + 0.5, cy + 0.5)
                lon, lat = to_ll.transform(x, y)
                if clear.free(lon, lat, wall_m=TREE_BUILDING_MARGIN_M, kerb_m=0.05):
                    chosen = int(j)
                    break
            if chosen < 0:
                stats["clear"] += 1
                continue
            cx = int(gx[chosen])
            cy = int(gy[chosen])
            elev_m = float(Tflat[cy * w + cx])
            trees.append((cx, cy, round(height_m, 1), round(float(crown_m), 1), round(elev_m, 1)))
    print("extract:", stats, flush=True)
    return trees


def extract_shrubs(
    H: np.ndarray,
    shrub_zone: np.ndarray,
    allowed: np.ndarray,
    tree_xy: np.ndarray,
    transform,
    to_ll,
    clear,
) -> tuple[list[tuple[int, int, float, float]], dict]:
    """Arbustos medidos: máximos de 1.0 a 2.5 m dentro de woods/scrub, separación mínima 4 m."""
    h, w = H.shape
    zone = shrub_zone & allowed & (H >= SHRUB_MIN_HEIGHT_M) & (H <= SHRUB_MAX_HEIGHT_M)
    vals = np.where(zone, H, 0.0).astype("float32")
    Hs = gaussian_blur(vals, 1.2)
    r = 1
    mx = np.full_like(Hs, -1.0)
    pad = np.pad(Hs, r, mode="constant")
    for dy in range(0, 2 * r + 1):
        for dx in range(0, 2 * r + 1):
            if dx == r and dy == r:
                continue
            mx = np.maximum(mx, pad[dy : dy + h, dx : dx + w])
    peaks = zone & (Hs > mx) & (H >= SHRUB_MIN_HEIGHT_M) & (H <= SHRUB_MAX_HEIGHT_M)
    ys, xs = np.nonzero(peaks)
    if len(ys) == 0:
        return [], {"raw": 0, "kept": 0, "blocked": 0}
    heights = H[ys, xs]
    # Orden determinista por altura descendente y después por índice de píxel.
    order = np.lexsort((ys * w + xs, -heights))
    min_sep2 = (SHRUB_MIN_SEPARATION_M / 1.5) ** 2
    min_tree_sep2 = (TREE_SEPARATION_M / 1.5) ** 2
    cell = SHRUB_MIN_SEPARATION_M / 1.5
    tree_cell = 4.0 / 1.5
    tree_grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for tx, ty in tree_xy:
        txm = float(tx); tym = float(ty)
        tree_grid.setdefault((int(txm // tree_cell), int(tym // tree_cell)), []).append((txm, tym))
    grid: dict[tuple[int, int], list[tuple[int, int]]] = {}
    kept: list[tuple[int, int, float, float]] = []
    blocked = 0
    for idx in order:
        y = int(ys[idx]); x = int(xs[idx])
        # Descarta arbusto pegado al tronco de un árbol ya conservado.
        near_tree = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for txm, tym in tree_grid.get((int(x // tree_cell) + dx, int(y // tree_cell) + dy), ()):
                    if (x - txm) ** 2 + (y - tym) ** 2 < min_tree_sep2:
                        near_tree = True
                        break
                if near_tree:
                    break
            if near_tree:
                break
        if near_tree:
            blocked += 1
            continue
        cx = int(x / cell); cy = int(y / cell)
        ok = True
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for jx, jy in grid.get((cx + dx, cy + dy), ()):
                    if (x - jx) ** 2 + (y - jy) ** 2 < min_sep2:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if not ok:
            continue
        # Ancho de copa medido por el área de matorral (H >= 1 m) en la ventana de 5x5 px (7.5 m).
        y0 = max(0, y - 4); y1 = min(h, y + 5); x0 = max(0, x - 4); x1 = min(w, x + 5)
        n_px = int((zone[y0:y1, x0:x1]).sum())
        crown_m = 2.0 * np.sqrt(max(1, n_px) * 2.25 / np.pi)
        crown_m = float(min(9.3, max(0.8, crown_m)))
        # Chequeo final con Clearance (muro/asfalto reales).
        px, py = transform * (x + 0.5, y + 0.5)
        lon, lat = to_ll.transform(px, py)
        if not clear.free(lon, lat, wall_m=0.5, kerb_m=0.05):
            blocked += 1
            continue
        grid.setdefault((cx, cy), []).append((x, y))
        kept.append((x, y, round(float(H[y, x]), 1), round(crown_m, 1)))
    kept.sort(key=lambda t: (t[1], t[0]))
    hs = np.array([t[2] for t in kept]) if kept else np.array([0.0])
    cs = np.array([t[3] for t in kept]) if kept else np.array([0.0])
    stats = {
        "raw": int(len(ys)),
        "kept": len(kept),
        "blocked": blocked,
        "height_m_p10_p50_p90_max": np.percentile(hs, [10, 50, 90, 100]).round(1).tolist() if kept else [],
        "crown_m_p10_p50_p90": np.percentile(cs, [10, 50, 90]).round(1).tolist() if kept else [],
    }
    return kept, stats


def _block_mean(mask: np.ndarray, block: int) -> np.ndarray:
    hh = (mask.shape[0] // block) * block
    ww = (mask.shape[1] // block) * block
    return mask[:hh, :ww].reshape(hh // block, block, ww // block, block).mean(axis=(1, 3))


def _chaikin_closed(points: list[tuple[float, float]], passes: int = 2) -> list[tuple[float, float]]:
    pts = list(points)
    for _ in range(passes):
        out: list[tuple[float, float]] = []
        n = len(pts)
        for i in range(n):
            p0 = pts[i]
            p1 = pts[(i + 1) % n]
            out.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            out.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        pts = out
    return pts


def build_canopy_levels(mask: np.ndarray, transform, to_ll) -> dict[str, dict[str, list[list[list[float]]]]]:
    """Copas lejanas suavizadas: densidad gaussiana + contornos curvos Chaikin, dos niveles."""
    # block (px 1.5 m), sigma (celdas), umbral interior/exterior, simplificación (m), área mínima (m²)
    levels = {
        "12": (16, 1.7, 0.38, 0.12, 10.0, 250.0),
        "13": (8, 1.8, 0.38, 0.12, 5.0, 80.0),
        "14": (4, 1.8, 0.38, 0.12, 2.5, 30.0),
        "15": (2, 1.9, 0.38, 0.12, 1.0, 8.0),
    }
    out: dict[str, dict[str, list[list[list[float]]]]] = {}
    for z, (block, sigma, thr_inner, thr_soft, simplify_m, min_area) in levels.items():
        bm = _block_mean(mask.astype("float32"), block)
        dens = gaussian_blur(bm, sigma)
        tr_block = transform * Affine.scale(block)
        res: dict[str, list[list[list[float]]]] = {}
        for name, thr in (("soft", thr_soft), ("inner", thr_inner)):
            m = dens >= thr
            rings: list[list[list[float]]] = []
            for geom, value in shapes(m.astype("uint8"), mask=m, transform=tr_block, connectivity=8):
                if not value:
                    continue
                g = shape(geom)
                if g.is_empty:
                    continue
                parts = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
                for part in parts:
                    if part.geom_type != "Polygon" or part.area < min_area:
                        continue
                    coords = list(part.exterior.coords)
                    if len(coords) >= 2 and coords[0] == coords[-1]:
                        coords = coords[:-1]
                    smooth = _chaikin_closed(coords, passes=2)
                    try:
                        p2 = Polygon(smooth)
                        if not p2.is_valid:
                            p2 = p2.buffer(0)
                        if p2.geom_type == "MultiPolygon":
                            p2 = max(p2.geoms, key=lambda q: q.area)
                        if p2.geom_type != "Polygon" or p2.is_empty:
                            continue
                        p2 = p2.simplify(simplify_m, preserve_topology=True)
                    except Exception:
                        continue
                    if p2.is_empty or p2.geom_type != "Polygon" or p2.area < min_area:
                        continue
                    ll = shapely.transform(p2, lambda a: np.column_stack(to_ll.transform(a[:, 0], a[:, 1])))
                    ring = [[round(float(x), 6), round(float(y), 6)] for x, y in ll.exterior.coords]
                    if len(ring) >= 4:
                        rings.append(ring)
            res[name] = rings
        out[z] = res
    return out

def make_sample_sheet(
    trees: list[tuple[float, float, float, float, float]],
    H: np.ndarray,
    M: np.ndarray,
    copa: np.ndarray,
    transform,
    wgrid: int,
    out_path: Path,
) -> None:
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(SAMPLE_SEED)
    n = min(60, len(trees))
    pick = sorted(rng.choice(len(trees), size=n, replace=False).tolist())
    tile = 180
    cols, rows = 10, 6
    sheet = Image.new("RGB", (cols * tile, rows * tile), (20, 20, 20))
    dr = ImageDraw.Draw(sheet)
    half = 55  # 82.5 m radius around the tree
    for k, ti in enumerate(pick):
        cx, cy, height_m, crown_m, _ = trees[ti]
        r = int(round(cy))
        c = int(round(cx))
        y0, y1 = max(0, r - half), min(H.shape[0], r + half)
        x0, x1 = max(0, c - half), min(H.shape[1], c + half)
        patch_h = H[y0:y1, x0:x1]
        patch_c = copa[y0:y1, x0:x1]
        patch_m = M[y0:y1, x0:x1]
        g = (np.clip(patch_h / 15.0, 0, 1) * 160 + 30).astype("uint8")
        rgb = np.dstack([g, g, g])
        rgb[patch_m == 1] = (rgb[patch_m == 1] * [0.9, 0.72, 0.55]).astype("uint8")
        rgb[patch_c] = [40, 195, 80]
        tile_img = Image.fromarray(rgb.astype("uint8")).resize((tile, tile), Image.NEAREST)
        tw = ImageDraw.Draw(tile_img)
        px = (cx - x0) * tile / max(1, x1 - x0)
        py = (cy - y0) * tile / max(1, y1 - y0)
        tw.ellipse([px - 5, py - 5, px + 5, py + 5], outline=(255, 40, 40), width=2)
        tw.line([px - 11, py, px + 11, py], fill=(255, 40, 40), width=1)
        tw.line([px, py - 11, px, py + 11], fill=(255, 40, 40), width=1)
        tw.text((4, 4), f"{ti}: h={height_m:.1f} c={crown_m:.1f}", fill=(255, 255, 0))
        ox = (k % cols) * tile
        oy = (k // cols) * tile
        sheet.paste(tile_img, (ox, oy))
        dr.rectangle([ox, oy, ox + tile - 1, oy + tile - 1], outline=(60, 60, 60))
    sheet.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default=DEFAULT_BBOX)
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    ap.add_argument("--huellas", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--muestra", type=Path, default=None)
    ap.add_argument("--pequenos", type=float, default=0.15, help="fracción determinista de copas chicas junto a bardas")
    args = ap.parse_args()

    workdir = args.workdir
    out_path = args.out or (workdir / DEFAULT_OUT)
    bbox = tuple(float(x) for x in args.bbox.split(","))
    if len(bbox) != 4:
        raise SystemExit("bbox debe ser oeste,sur,este,norte")
    to_utm = Transformer.from_crs(4326, UTM, always_xy=True)
    to_ll = Transformer.from_crs(UTM, 4326, always_xy=True)
    xs, ys = to_utm.transform([bbox[0], bbox[2]], [bbox[1], bbox[3]])
    bbox_utm = (min(xs), min(ys), max(xs), max(ys))
    huellas = args.huellas or (workdir.parent / "huellas_hitos.geojson")

    print("INEGI 1.5 m...", flush=True)
    H, T, transform = load_inegi(workdir, bbox_utm)
    h, w = H.shape
    area_ha = round(h * w * 2.25 / 1e4, 1)
    print(f"grid {h}x{w} area_ha={area_ha}", flush=True)

    M = load_building_mask(workdir, transform, (h, w), bbox, to_utm)
    P = load_google_presence(workdir, transform, (h, w))
    copa = (H >= CANOPY_MIN_HEIGHT_M) & (M == 0) & (P < GOOGLE_MIN_PRESENCE)
    copa_ha = round(float(copa.sum()) * 2.25 / 1e4, 1)
    print(f"canopy_ha={copa_ha} ({round(100 * float(copa.mean()), 1)}%) buildings_mask=1:{int(M.sum())}", flush=True)

    excl, hit_excl, hit_all = rasterize_exclusions(workdir, transform, (h, w), to_utm, huellas)
    allowed = copa & (excl == 0)
    # Clearance checks the real map geometry (buildings + asphalt) with its 0.1 m tolerance.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from clearance import Clearance

    clear = Clearance()
    trees_raw = extract_trees(H, T, M, copa, allowed, transform, to_ll, clear, args.pequenos)
    trees = []
    for cx, cy, height_m, crown_m, elev_m in trees_raw:
        x, y = transform * (cx + 0.5, cy + 0.5)
        lon, lat = to_ll.transform(x, y)
        if not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
            continue
        trees.append([round(lon, 6), round(lat, 6), height_m, crown_m, elev_m])
    print(f"trees={len(trees)}", flush=True)

    # Arbustos medidos en polígonos OSM woods/scrub (matorral de cerros).
    if not SHRUB_ZONES_PATH.exists():
        raise SystemExit(f"Falta {SHRUB_ZONES_PATH} para los polígonos de bosque/matorral")
    from build_green import dry_slope_parks

    # Parques de ladera seca (>5 ha y pendiente media >8°) llevan los mismos arbustos medidos.
    dry_parks = dry_slope_parks(workdir)
    dry_ids = {oid for oid, _p, _a, _s in dry_parks}
    verde = json.loads(SHRUB_ZONES_PATH.read_text(encoding="utf-8"))
    shrub_polys = []
    for f in verde.get("features", []):
        if str((f.get("properties") or {}).get("kind", "")) in ("woods", "scrub"):
            if f.get("properties", {}).get("osm_id") in dry_ids:
                continue  # se añade abajo desde dry_parks, sin duplicar geometría redondeada
            g = shape(f["geometry"])
            if g.is_empty:
                continue
            gm = shapely.transform(g, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1])))
            shrub_polys.append(gm)
    for oid, poly_ll, area_ha, slope_deg in dry_parks:
        shrub_polys.append(shapely.transform(poly_ll, lambda a: np.column_stack(to_utm.transform(a[:, 0], a[:, 1]))))
        print(f"shrub zone ladera seca: osm_id={oid} area_ha={area_ha:.2f} pendiente_deg={slope_deg:.2f}", flush=True)
    shrub_zone = rasterize(
        [(g, 1) for g in shrub_polys],
        out_shape=(h, w),
        transform=transform,
        dtype="uint8",
    ).astype(bool)
    shrub_zone_ha = round(float(shrub_zone.sum()) * 2.25 / 1e4, 1)
    tree_xy = np.array([(t[0], t[1]) for t in trees_raw], dtype="float64") if trees_raw else np.zeros((0, 2))
    shrub_allowed = (M == 0) & (P < GOOGLE_MIN_PRESENCE) & (excl == 0) & (hit_all == 0)
    shrubs_raw, shrub_stats = extract_shrubs(H, shrub_zone, shrub_allowed, tree_xy, transform, to_ll, clear)
    shrubs = []
    for cx, cy, height_m, crown_m in shrubs_raw:
        x, y = transform * (cx + 0.5, cy + 0.5)
        lon, lat = to_ll.transform(x, y)
        if not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
            continue
        shrubs.append([round(lon, 6), round(lat, 6), height_m, crown_m])
    print(f"shrub_zone_ha={shrub_zone_ha} shrubs={len(shrubs)} extract={shrub_stats}", flush=True)

    # Canopy patches for the far view: measured canopy without non-exempt landmark roofs.
    copa_vis = copa & (hit_excl == 0)
    canopy_levels = build_canopy_levels(copa_vis, transform, to_ll)
    level_counts = {z: {"soft": len(v["soft"]), "inner": len(v["inner"])} for z, v in canopy_levels.items()}
    print(f"canopy_polys={level_counts}", flush=True)

    if args.muestra:
        # Sample sheet uses the measured trees; draw from the raw canopy + building masks.
        make_sample_sheet(trees_raw, H, M, copa, transform, w, args.muestra)

    h_vals = np.array([t[2] for t in trees])
    c_vals = np.array([t[3] for t in trees])
    stats = {
        "area_ha": area_ha,
        "canopy_ha": copa_ha,
        "canopy_pct": round(100 * float(copa.mean()), 2),
        "trees": len(trees),
        "shrubs": len(shrubs),
        "shrub_zone_ha": shrub_zone_ha,
        "shrub_extract": shrub_stats,
        "height_m_p10_p50_p90_max": np.percentile(h_vals, [10, 50, 90, 100]).round(1).tolist() if len(trees) else [],
        "crown_m_p10_p50_p90_max": np.percentile(c_vals, [10, 50, 90, 100]).round(1).tolist() if len(trees) else [],
        "canopy_polys_by_zoom": level_counts,
        "bbox": list(bbox),
        "note": "Una posición por copa medida (máximos locales + reparto de copas continuas); especie es recreación.",
        "attribution": ATTRIBUTION,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as raw_fh, gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as fh:
        fh.write(
            json.dumps(
                {
                    "stats": stats,
                    "trees": trees,
                    "shrubs": shrubs,
                    "canopy_levels": canopy_levels,
                },
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        )
    print(json.dumps(stats, ensure_ascii=False), flush=True)
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes gz)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
