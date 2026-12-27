#!/usr/bin/env python3
"""Build city-wide green areas, representative 3D tree points and textures.

Inputs (offline, no network):
  - pipeline/source/osm_verde.json: Overpass extract (ODbL, OpenStreetMap contributors)
  - public/data/city.pmtiles: parks/buildings/roads (for overlap + exclusion)
  - public/data/plaza.geojson: surveyed plaza trees (2 m exclusion)
  - pipeline/textures/grass.png: existing grass texture (read only)

Outputs:
  - pipeline/data/verde.geojson
  - public/data/arboles.json  (compact [lng, lat, crown_m, source] list)
  - pipeline/textures/wood.png, pitch.png, scrub.png (original 256 px seamless)
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import mmap
import random
from collections import Counter, defaultdict
from pathlib import Path

import mapbox_vector_tile
import mercantile
import numpy as np
from PIL import Image, ImageFilter
from pmtiles.reader import all_tiles
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree
from shapely.validation import make_valid
import shapely

from build_tiles import is_street_split_court, load_street_surfaces
from build_ground import river_bed_lonlat
from clearance import Clearance, save_report

ROOT = Path(__file__).resolve().parent.parent
CIUDAD = json.loads((ROOT / "ciudad.json").read_text(encoding="utf-8"))
OSM_PATH = ROOT / "pipeline" / "source" / "osm_verde.json"
PMTILES_PATH = ROOT / "public" / "data" / "city.pmtiles"
PLAZA_PATH = ROOT / "public" / "data" / "plaza.geojson"
OUT_GEOJSON = ROOT / "pipeline" / "data" / "verde.geojson"
OUT_TREES = ROOT / "public" / "data" / "arboles.json"
OUT_TREES_DIR = ROOT / "public" / "data" / "arboles"
TEX_DIR = ROOT / "pipeline" / "textures"
TEX_WEBP_DIR = ROOT / "public" / "textures"
DEFAULT_WORKDIR = ROOT / "pipeline" / ".cache" / "work"
BATCH_COPAS = "copas.json.gz"
ZONE_M = 1000.0
ZONE_PRECISION_M = 0.5
SPECIES = [
    "laurel de la India", "jacaranda", "tulipán africano", "fresno", "huaje",
    "palma o coquito", "arbusto tipo bugambilia", "árbol seco de ladera",
    "cedro", "cactus columnar", "agave",
    "órgano", "nopal", "candelabro",
    "arbusto seco", "huizache", "cazahuate",
]
SPECIES_INDEX = {name: i for i, name in enumerate(SPECIES)}
SHORT_SPECIES = [
    "laurel", "jacaranda", "tulipan", "fresno", "huaje", "coquito",
    "bugambilia", "ladera", "cedro", "cactus", "agave",
    "organo", "nopal", "candelabro", "arbusto_seco", "huizache", "cazahuate",
]
HEIGHT_RATIO = [
    1.0, 0.92, 1.08, 1.32, 0.88, 2.3, 0.82, 0.98, 1.55, 2.1, 0.72,
    2.6, 0.95, 1.6, 0.7, 0.65, 0.7,
]
TREE_SOURCES = ["node", "row", "wood", "copa", "recreacion", "arbusto"]
TREE_SOURCE_CODE = {name: i for i, name in enumerate(TREE_SOURCES)}
SHRUB_SPECIES_BASE = 14
SHRUB_SPECIES_COUNT = 3
ZONE_TREE_BYTES = 6
ZONE_SHRUB_BYTES = 5
HIT_EXEMPT = {"zocalo", "alameda", "monte-alban"}

BBOX = tuple(CIUDAD["bbox"])
LON0, LAT0 = CIUDAD["origenes"]["region"]
MERC_R = 6378137.0
COS0 = math.cos(math.radians(LAT0))
BASE_TIMESTAMP = "2026-12-25T02:32:40Z"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0), datos vía Overpass API"
SEED = 20261225
TREE_MAX = 6000
WOOD_TARGET = 2600
ROW_SPACING_M = 8.0
ROW_END_MIN_M = 4.0
PLAZA_EXCLUDE_M = 2.0
SIMPLIFY_M = 0.5
PARK_AREA_MIN_HA = 5.0
PARK_SLOPE_MIN_DEG = 8.0
# Half-width (m) used to exclude trees from road carriageways/paths.
ROAD_HALF_WIDTH = {
    "motorway": 5.5, "motorway_link": 4.5, "trunk": 5.5, "trunk_link": 4.5,
    "primary": 5.0, "primary_link": 4.0, "secondary": 4.0, "secondary_link": 3.2,
    "tertiary": 3.2, "tertiary_link": 2.6, "residential": 2.4, "living_street": 2.4,
    "living_street_area": 2.4, "unclassified": 2.4, "road": 2.4, "service": 1.8,
    "services": 1.8, "pedestrian": 1.4, "footway": 0.9, "cycleway": 0.9,
    "path": 0.9, "steps": 0.9, "track": 1.5, "platform": 0.8, "busway": 2.4,
    "construction": 1.2, "ladder": 0.8,
}


def to_local(lon: float, lat: float) -> tuple[float, float]:
    x = math.radians(lon - LON0) * MERC_R * COS0
    y = math.radians(lat - LAT0) * MERC_R
    return (x, y)


def to_lonlat(x: float, y: float) -> tuple[float, float]:
    lon = LON0 + math.degrees(x / (MERC_R * COS0))
    lat = LAT0 + math.degrees(y / MERC_R)
    return (lon, lat)


def round_ring(ring, precision: int = 6) -> list[list[float]]:
    out: list[list[float]] = []
    for x, y in ring.coords if hasattr(ring, "coords") else ring:
        lon, lat = to_lonlat(x, y)
        pt = [round(float(lon), precision), round(float(lat), precision)]
        if not out or pt != out[-1]:
            out.append(pt)
    if len(out) >= 3 and out[0] != out[-1]:
        out.append(out[0])
    return out


def polygon_to_feature(poly: Polygon, props: dict) -> dict | None:
    rings = [round_ring(poly.exterior)]
    for hole in poly.interiors:
        hr = round_ring(hole)
        if len(hr) >= 4:
            rings.append(hr)
    if len(rings[0]) < 4:
        return None
    geom = {"type": "Polygon", "coordinates": rings}
    # Validate the rounded geometry; repair if rounding introduced an error.
    try:
        g = shape(geom)
        if not g.is_valid:
            g = g.buffer(0)
            if g.geom_type == "MultiPolygon":
                g = max(g.geoms, key=lambda x: x.area)
            if g.is_empty or g.geom_type != "Polygon" or g.area <= 0:
                return None
            rings2 = [round_ring(g.exterior)] + [round_ring(h) for h in g.interiors]
            geom = {"type": "Polygon", "coordinates": [r for r in rings2 if len(r) >= 4]}
            g = shape(geom)
            if not g.is_valid or g.is_empty:
                return None
    except Exception:
        return None
    return {"type": "Feature", "properties": props, "geometry": geom}


def decode_pmtiles_z16():
    """Decode parks, buildings and roads at z16 into local metric geometries."""
    f = open(PMTILES_PATH, "rb")
    mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)

    def get_bytes(off: int, length: int) -> bytes:
        return mm[off:off + length]

    parks: dict[int, list[Polygon]] = defaultdict(list)
    buildings: list[Polygon] = []
    roads: list[tuple[LineString, str]] = []

    def px_ll(z, x, y, px, py, ext):
        n = 2 ** z
        lon = (x + px / ext) / n * 360.0 - 180.0
        lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y + py / ext) / n))))
        return to_local(lon, lat)

    def conv(obj, z, x, y, ext):
        if isinstance(obj, list) and obj and isinstance(obj[0], (int, float)):
            return px_ll(z, x, y, obj[0], obj[1], ext)
        return [conv(v, z, x, y, ext) for v in obj]

    for (z, x, y), raw in all_tiles(get_bytes):
        if z != 16:
            continue
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        d = mapbox_vector_tile.decode(raw, default_options={"y_coord_down": True})
        if "parks" in d:
            ext = d["parks"]["extent"]
            for ft in d["parks"]["features"]:
                g = ft["geometry"]
                polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
                for poly in polys:
                    rings = [conv(r, z, x, y, ext) for r in poly]
                    try:
                        p = Polygon(rings[0], rings[1:])
                        if not p.is_empty and p.area > 0.05:
                            parks[int(ft.get("id", 0))].append(p)
                    except Exception:
                        pass
        if "buildings" in d:
            ext = d["buildings"]["extent"]
            for ft in d["buildings"]["features"]:
                g = ft["geometry"]
                polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
                for poly in polys:
                    rings = [conv(r, z, x, y, ext) for r in poly]
                    try:
                        p = Polygon(rings[0], rings[1:])
                        if not p.is_empty and p.area > 0.1:
                            buildings.append(p.buffer(0))
                    except Exception:
                        pass
        if "roads" in d:
            ext = d["roads"]["extent"]
            for ft in d["roads"]["features"]:
                g = ft["geometry"]
                lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
                cls = str((ft.get("properties") or {}).get("class", ""))
                for line in lines:
                    pts = conv(line, z, x, y, ext)
                    if len(pts) >= 2:
                        roads.append((LineString(pts), cls))
    mm.close()
    f.close()
    park_list = [unary_union(v).buffer(0) for v in parks.values() if v]
    return park_list, buildings, roads


def is_valid_polygon_lonlat(poly: Polygon) -> bool:
    if poly is None or poly.is_empty or poly.geom_type != "Polygon":
        return False
    if not poly.is_valid:
        return False
    exterior = list(poly.exterior.coords)
    if len(exterior) < 4 or exterior[0] != exterior[-1]:
        return False
    return True


def classify(tags: dict) -> tuple[str, str | None] | None:
    if tags.get("natural") == "tree_row":
        return None
    if tags.get("natural") == "wood" or tags.get("landuse") == "forest":
        return ("woods", None)
    if tags.get("leisure") == "garden":
        return ("garden", None)
    if tags.get("leisure") == "pitch":
        sport = tags.get("sport")
        return ("pitch", sport.strip() if isinstance(sport, str) and sport.strip() else None)
    if tags.get("natural") == "scrub":
        return ("scrub", None)
    if (
        tags.get("natural") == "grassland"
        or tags.get("landuse") == "grass"
        or tags.get("landuse") == "recreation_ground"
        or tags.get("leisure") == "golf_course"
        or tags.get("leisure") == "park"
    ):
        return ("grass", None)
    if tags.get("landuse") == "cemetery":
        return ("cemetery", None)
    return None


def build_textures(out_dir: Path) -> list[str]:
    """Original seamless 256x256 RGB textures drawn with Pillow + periodic noise."""
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 256
    rng = np.random.default_rng(SEED)

    def periodic_noise(sigma: float = 1.0) -> np.ndarray:
        white = rng.normal(0.0, 1.0, (size, size))
        spec = np.fft.fft2(white)
        fy = np.fft.fftfreq(size)[:, None]
        fx = np.fft.fftfreq(size)[None, :]
        radius = np.sqrt(fx * fx + fy * fy)
        filt = np.exp(-(radius ** 2) / (2.0 * (sigma * 0.08) ** 2))
        smooth = np.real(np.fft.ifft2(spec * filt))
        smooth -= smooth.mean()
        smax = np.max(np.abs(smooth)) or 1.0
        return smooth / smax

    def save_rgb(arr: np.ndarray, name: str, blur: float = 0.0) -> None:
        arr = np.clip(arr, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, "RGB")
        if blur > 0:
            img = img.filter(ImageFilter.GaussianBlur(blur))
        if name == "grass.png":
            img.convert("RGBA").save(out_dir / name, format="PNG", optimize=True)
        else:
            img.save(out_dir / name, format="PNG", optimize=True)
        if name in ("grass.png", "wood.png", "scrub.png"):
            webp_dir = TEX_WEBP_DIR if 'TEX_WEBP_DIR' in globals() else (ROOT / "public" / "textures")
            webp_dir.mkdir(parents=True, exist_ok=True)
            img.save(webp_dir / f"{Path(name).stem}.webp", format="WEBP", quality=90, method=6)

    def wrap_clumps(arr: np.ndarray, clumps, blur_r: tuple[float, float]) -> None:
        crng = random.Random(SEED + clumps)
        for _ in range(clumps):
            cx = crng.uniform(0, size)
            cy = crng.uniform(0, size)
            r = crng.uniform(*blur_r)
            tone = crng.choice([
                (92, 126, 78), (118, 150, 96), (152, 176, 126),
                (106, 139, 86), (168, 189, 142), (136, 164, 112),
            ])
            weight = crng.uniform(0.25, 0.65)
            for ox in (-size, 0, size):
                for oy in (-size, 0, size):
                    x0 = max(0, int(cx + ox - r - 2)); x1 = min(size, int(cx + ox + r + 3))
                    y0 = max(0, int(cy + oy - r - 2)); y1 = min(size, int(cy + oy + r + 3))
                    if x0 >= x1 or y0 >= y1:
                        continue
                    yy, xx = np.mgrid[y0:y1, x0:x1]
                    dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                    mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * weight
                    for c in range(3):
                        arr[y0:y1, x0:x1, c] = arr[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask

    # --- grass.png: pasto cálido del altiplano con manchas secas, briznas y variación de gran escala ---
    base = np.array([156.0, 178.0, 124.0])
    n_low = periodic_noise(1.6)
    n_mid = periodic_noise(0.7)
    n_fine = periodic_noise(0.22)
    grass = (
        base[None, None, :]
        + n_low[..., None] * np.array([12.0, 14.0, 10.0])
        + n_mid[..., None] * np.array([8.0, 9.0, 6.0])
        + n_fine[..., None] * np.array([4.0, 5.0, 3.0])
    )
    grng = random.Random(SEED + 53)
    green_tones = [(104, 136, 90), (132, 158, 110), (148, 170, 122), (118, 146, 98)]
    dry_tones = [(170, 155, 103), (160, 146, 96), (183, 165, 111)]
    for _ in range(450):
        cx = grng.uniform(0, size); cy = grng.uniform(0, size)
        r = grng.uniform(1.0, 3.0)
        tone = grng.choice(dry_tones if grng.random() < 0.35 else green_tones)
        weight = grng.uniform(0.3, 0.68)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x0 = max(0, int(cx + ox - r - 2)); x1 = min(size, int(cx + ox + r + 3))
                y0 = max(0, int(cy + oy - r - 2)); y1 = min(size, int(cy + oy + r + 3))
                if x0 >= x1 or y0 >= y1:
                    continue
                yy, xx = np.mgrid[y0:y1, x0:x1]
                dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * weight
                for c in range(3):
                    grass[y0:y1, x0:x1, c] = grass[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask
    for _ in range(1300):
        px = grng.randrange(size); py = grng.randrange(size)
        tone = grng.choice([(14, 18, 9), (-10, -8, -6), (8, 12, 5)])
        grass[py, px] += np.array(tone)
        if grng.random() < 0.35:
            grass[(py + 1) % size, px] += np.array(tone) * 0.4
    save_rgb(grass, "grass.png", blur=0.28)

    # --- wood.png: bosque seco de cerro, verde oliva con manchas #7F8A55..#9A9A66 ---
    n1 = periodic_noise(1.3)
    n2 = periodic_noise(0.55)
    n3 = periodic_noise(0.2)
    wood_base = np.array([137.0, 142.0, 88.0])
    wood = wood_base[None, None, :] + n1[..., None] * np.array([22.0, 21.0, 15.0]) + n2[..., None] * np.array([14.0, 13.0, 10.0]) + n3[..., None] * np.array([5.0, 5.0, 4.0])
    clump_rng = random.Random(SEED + 11)
    arr = wood.copy()
    # Manchas grandes de matorral seco (más contraste, dentro de #7F8A55..#9A9A66).
    for _ in range(120):
        cx = clump_rng.uniform(0, size); cy = clump_rng.uniform(0, size)
        r = clump_rng.uniform(8.0, 26.0)
        tone = clump_rng.choice([(127, 138, 85), (154, 154, 102), (116, 127, 80), (143, 148, 96), (102, 113, 76)])
        weight = clump_rng.uniform(0.38, 0.68)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x0 = int(max(0, math.floor(cx + ox - r - 2))); x1 = int(min(size, math.ceil(cx + ox + r + 2)))
                y0 = int(max(0, math.floor(cy + oy - r - 2))); y1 = int(min(size, math.ceil(cy + oy + r + 2)))
                if x0 >= x1 or y0 >= y1: continue
                yy, xx = np.mgrid[y0:y1, x0:x1]
                dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * weight
                for c in range(3):
                    arr[y0:y1, x0:x1, c] = arr[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask
    for _ in range(600):
        cx = clump_rng.uniform(0, size); cy = clump_rng.uniform(0, size)
        r = clump_rng.uniform(2.2, 8.5)
        tone = clump_rng.choice([
            (127, 138, 85), (154, 154, 102), (116, 127, 80),
            (143, 148, 96), (102, 113, 76), (165, 162, 110), (134, 142, 90),
        ])
        weight = clump_rng.uniform(0.42, 0.92)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x0 = int(max(0, math.floor(cx + ox - r - 2))); x1 = int(min(size, math.ceil(cx + ox + r + 2)))
                y0 = int(max(0, math.floor(cy + oy - r - 2))); y1 = int(min(size, math.ceil(cy + oy + r + 2)))
                if x0 >= x1 or y0 >= y1: continue
                yy, xx = np.mgrid[y0:y1, x0:x1]
                dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * weight
                for c in range(3):
                    arr[y0:y1, x0:x1, c] = arr[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask
    # manchas secas/rojizas y claros de hojarasca
    for _ in range(900):
        cx = clump_rng.uniform(0, size); cy = clump_rng.uniform(0, size)
        r = clump_rng.uniform(1.0, 3.2)
        tone = clump_rng.choice([(127, 138, 85), (154, 154, 102), (116, 127, 80), (143, 148, 96), (102, 113, 76)])
        weight = clump_rng.uniform(0.55, 0.95)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x0 = int(max(0, math.floor(cx + ox - r - 2))); x1 = int(min(size, math.ceil(cx + ox + r + 2)))
                y0 = int(max(0, math.floor(cy + oy - r - 2))); y1 = int(min(size, math.ceil(cy + oy + r + 2)))
                if x0 >= x1 or y0 >= y1: continue
                yy, xx = np.mgrid[y0:y1, x0:x1]
                dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * weight
                for c in range(3):
                    arr[y0:y1, x0:x1, c] = arr[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask
    lrng = random.Random(SEED + 17)
    for _ in range(700):
        px = lrng.randrange(size); py = lrng.randrange(size)
        arr[py, px] += np.array([22, 18, 10]) if lrng.random() < 0.55 else np.array([-18, -15, -10])
    save_rgb(arr, "wood.png", blur=0.25)

    # --- scrub.png: matorral seco con matas y claros ---
    b = np.array([174.0, 180.0, 138.0])
    n1 = periodic_noise(1.1)
    n2 = periodic_noise(0.4)
    n3 = periodic_noise(0.16)
    scrub = b[None, None, :] + n1[..., None] * np.array([18.0, 17.0, 13.0]) + n2[..., None] * np.array([11.0, 11.0, 8.0]) + n3[..., None] * np.array([5.0, 5.0, 4.0])
    rr = random.Random(SEED + 23)
    for _ in range(1900):
        cx = rr.uniform(0, size); cy = rr.uniform(0, size)
        r = rr.uniform(0.6, 2.1)
        tone = rr.choice([(150, 164, 112), (190, 190, 146), (161, 163, 113), (199, 195, 156), (140, 156, 106), (176, 178, 128)])
        w = rr.uniform(0.25, 0.58)
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                x0 = max(0, int(cx + ox - r - 2)); x1 = min(size, int(cx + ox + r + 3))
                y0 = max(0, int(cy + oy - r - 2)); y1 = min(size, int(cy + oy + r + 3))
                if x0 >= x1 or y0 >= y1: continue
                yy, xx = np.mgrid[y0:y1, x0:x1]
                dist = np.sqrt((xx - (cx + ox)) ** 2 + (yy - (cy + oy)) ** 2)
                mask = np.clip(1.0 - dist / max(r, 0.1), 0.0, 1.0) * w
                for c in range(3):
                    scrub[y0:y1, x0:x1, c] = scrub[y0:y1, x0:x1, c] * (1 - mask) + tone[c] * mask
    save_rgb(scrub, "scrub.png", blur=0.3)

    return ["grass.png", "wood.png", "scrub.png"]


def tree_hash(lon: float, lat: float, salt: int = 0) -> int:
    x = int(round(lon * 1_000_000)) & 0xFFFFFFFF
    y = int(round(lat * 1_000_000)) & 0xFFFFFFFF
    h = (x * 73856093) ^ (y * 19349663) ^ (salt * 83492791)
    h &= 0xFFFFFFFF
    h ^= h >> 16
    h = (h * 0x7FEB352D) & 0xFFFFFFFF
    h ^= h >> 15
    h = (h * 0x846CA68B) & 0xFFFFFFFF
    h ^= h >> 16
    return h


def local_meters(lon: float, lat: float, origin: list[float]) -> tuple[float, float]:
    lat0 = math.radians(origin[1])
    s = 1.0 / (2.0 * math.pi * 6378137.0 * math.cos(lat0))
    x0 = (origin[0] + 180.0) / 360.0
    y0 = (1.0 - math.asinh(math.tan(lat0)) / math.pi) / 2.0
    x = (lon + 180.0) / 360.0
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0
    return (x - x0) / s, -(y - y0) / s


def quantized_lonlat(lon: float, lat: float, origin: list[float]) -> tuple[float, float]:
    """Posición tal como queda al decodificar la zona compacta (0.5 m)."""
    east, north = local_meters(lon, lat, origin)
    cx = math.floor(east / ZONE_M)
    cy = math.floor(north / ZONE_M)
    dx = max(0, min(1999, int(round((east - cx * ZONE_M) / ZONE_PRECISION_M))))
    dy = max(0, min(1999, int(round((north - cy * ZONE_M) / ZONE_PRECISION_M))))
    eq = cx * ZONE_M + dx * ZONE_PRECISION_M
    nq = cy * ZONE_M + dy * ZONE_PRECISION_M
    lat0 = math.radians(origin[1])
    scale = 1.0 / (2.0 * math.pi * 6378137.0 * math.cos(lat0))
    x0 = (origin[0] + 180.0) / 360.0
    y0 = (1.0 - math.asinh(math.tan(lat0)) / math.pi) / 2.0
    x = x0 + eq * scale
    y = y0 - nq * scale
    return x * 360.0 - 180.0, math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y))))


def make_polygon(points: list[tuple[float, float]]):
    if len(points) < 3:
        return None
    ring = list(points)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    try:
        g = Polygon(ring)
        if not g.is_valid:
            g = make_valid(g)
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda p: p.area)
        if g.geom_type != "Polygon" or g.is_empty:
            return None
        return g.buffer(0)
    except Exception:
        return None


def load_places() -> dict:
    """Place polygons from real OSM data (pipeline/source) for recreation species rules."""
    places = {}
    lugares = json.loads((ROOT / "pipeline" / "source" / "osm_lugares.json").read_text(encoding="utf-8"))
    wanted = {
        30049804: "zocalo",
        30049809: "alameda",
        30050283: "llano",
        42373046: "etnobotanico",
        26697628: "monte_alban",
        1495317621: "jalatlaco",
    }
    peaks = []
    for e in lugares.get("elements", []):
        tags = e.get("tags") or {}
        if e.get("type") == "way" and int(e.get("id", 0)) in wanted:
            pts = [(p["lon"], p["lat"]) for p in (e.get("geometry") or []) if "lon" in p and "lat" in p]
            poly = make_polygon(pts)
            if poly is not None:
                places[wanted[int(e["id"])]] = poly
        if e.get("type") == "node" and tags.get("natural") == "peak" and "lon" in e and "lat" in e:
            peaks.append((float(e["lon"]), float(e["lat"])))
        if e.get("type") == "node" and e.get("id") == 9708306318 and "lon" in e and "lat" in e:
            # Barrio Mágico de Jalatlaco: barrio al que se le atribuyen los coquitos.
            places["jalatlaco"] = Point(float(e["lon"]), float(e["lat"])).buffer(0.0032)
    verde = json.loads((ROOT / "pipeline" / "source" / "osm_verde.json").read_text(encoding="utf-8"))
    for e in verde.get("elements", []):
        if e.get("type") != "way":
            continue
        if int(e.get("id", 0)) in (1228963031, 1356798417):
            pts = [(p["lon"], p["lat"]) for p in (e.get("geometry") or []) if "lon" in p and "lat" in p]
            poly = make_polygon(pts)
            if poly is not None:
                places.setdefault("cerros", []).append(poly)
    cerros = places.get("cerros", [])
    if not isinstance(cerros, list):
        cerros = [cerros]
    for lon, lat in peaks:
        cerros.append(Point(lon, lat).buffer(0.0027))
    places["cerros"] = cerros
    if "jalatlaco" not in places:
        places["jalatlaco"] = Point(-96.7160859, 17.067478).buffer(0.0032)
    return places


def in_geom(geom, lons: np.ndarray, lats: np.ndarray) -> np.ndarray:
    try:
        return np.asarray(shapely.contains_xy(geom, lons, lats), dtype=bool)
    except Exception:
        out = np.zeros(len(lons), dtype=bool)
        for i in range(len(lons)):
            if geom.contains(Point(float(lons[i]), float(lats[i]))):
                out[i] = True
        return out


def assign_species(trees: list[dict], places: dict) -> None:
    if not trees:
        return
    lons = np.array([t["lng"] for t in trees], dtype=float)
    lats = np.array([t["lat"] for t in trees], dtype=float)
    flags = {}
    for name in ("zocalo", "alameda", "llano", "etnobotanico", "jalatlaco", "monte_alban"):
        geom = places.get(name)
        if geom is not None and name in ("zocalo", "alameda"):
            # Incluye los árboles del anillo perimetral de Zócalo/Alameda (~80 m).
            geom = geom.buffer(0.00075)
        flags[name] = in_geom(geom, lons, lats) if geom is not None else np.zeros(len(trees), dtype=bool)
    cerro = np.zeros(len(trees), dtype=bool)
    for geom in places.get("cerros", []):
        cerro |= in_geom(geom, lons, lats)
    for i, t in enumerate(trees):
        crown = float(t["crown"])
        h = float(t.get("height") or crown)
        elev = t.get("elev")
        if elev is not None and float(elev) >= 1620.0:
            cerro[i] = True
    za_idx = [i for i in range(len(trees)) if flags["zocalo"][i] or flags["alameda"][i]]
    za_flower: set[int] = set()
    if za_idx:
        # A lo más 8 % con flor (≤ 1 de cada 10); el resto laurel de la India.
        k = int(len(za_idx) * 0.08)
        ranked = sorted(za_idx, key=lambda i: (tree_hash(lons[i], lats[i], 2) % 1000, i))
        za_flower = set(ranked[:k])
    for i, t in enumerate(trees):
        crown = float(t["crown"])
        h = float(t.get("height") or crown)
        h1 = tree_hash(t["lng"], t["lat"], 1) % 1000
        h2 = tree_hash(t["lng"], t["lat"], 2) % 1000
        in_za = bool(flags["zocalo"][i] or flags["alameda"][i])
        sp = 0
        if flags["etnobotanico"][i]:
            if crown <= 5.1 and h / max(crown, 0.1) >= 1.35:
                sp = 9 if h1 < 680 else 10
            elif crown <= 5.1:
                sp = 10 if h1 < 520 else (4 if h2 < 760 else 0)
            else:
                if h2 < 300: sp = 0
                elif h2 < 540: sp = 4
                elif h2 < 760: sp = 3
                elif h2 < 880: sp = 10
                else: sp = 9
        elif in_za:
            # En Zócalo y Alameda domina el laurel de la India, sin flores: a lo más 1 de cada 10 florece.
            if i in za_flower:
                sp = 1 if h2 < 500 else 2
            else:
                sp = 0
        elif flags["llano"][i]:
            # El Llano combina fresno, laurel, cedro y algunos tulipanes/jacarandas floreados.
            if h2 < 330: sp = 3
            elif h2 < 600: sp = 0
            elif h2 < 780: sp = 8
            elif h2 < 880: sp = 1
            else: sp = 2
        elif flags["jalatlaco"][i]:
            if (h >= 6.0 and crown <= 0.75 * h) or h2 < 350:
                sp = 5
            elif crown <= 3.4:
                sp = 6
            elif h2 < 650:
                sp = 0
            elif h2 < 850:
                sp = 4
            else:
                sp = 6 if crown < 5.0 else 3
        elif cerro[i] or flags["monte_alban"][i]:
            if h2 < 660: sp = 7
            elif h2 < 860: sp = 4
            else: sp = 0
        else:
            if crown <= 4.2:
                sp = 6 if h2 < 780 else (4 if h2 < 900 else 0)
            elif h >= 8.0 and crown <= 0.62 * h:
                if h2 < 240: sp = 5
                elif h2 < 700: sp = 3
                elif h2 < 900: sp = 8
                else: sp = 0
            elif crown >= 8.0 or h >= 9.0:
                if h2 < 430: sp = 0
                elif h2 < 670: sp = 4
                elif h2 < 865: sp = 3
                elif h2 < 940: sp = 1
                else: sp = 2
            else:
                if h2 < 310: sp = 0
                elif h2 < 565: sp = 4
                elif h2 < 820: sp = 3
                elif h2 < 880: sp = 5
                elif h2 < 940: sp = 1
                elif h2 < 985: sp = 2
                else: sp = 6
        t["species"] = sp
        if not t.get("height"):
            t["height"] = round(crown * HEIGHT_RATIO[sp], 1)
    # En el Jardín Etnobotánico asegura al menos un cactus columnar y un agave si hay copas.
    garden = [i for i in range(len(trees)) if flags["etnobotanico"][i]]
    if len(garden) >= 2:
        species_here = {trees[i]["species"] for i in garden}
        if 9 not in species_here:
            trees[garden[0]]["species"] = 9
            trees[garden[0]]["height"] = round(trees[garden[0]]["crown"] * HEIGHT_RATIO[9], 1)
        if 10 not in species_here:
            trees[garden[1]]["species"] = 10
            trees[garden[1]]["height"] = round(trees[garden[1]]["crown"] * HEIGHT_RATIO[10], 1)


def to_local_geom(g):
    """Convierte geometría lon/lat a metros locales lineales del proyecto."""
    def conv(a):
        lon = a[:, 0]
        lat = a[:, 1]
        return np.column_stack([
            np.radians(lon - LON0) * MERC_R * COS0,
            np.radians(lat - LAT0) * MERC_R,
        ])
    return shapely.transform(g, conv)


def load_furniture_local_points() -> list[tuple[float, float]]:
    """Puntos de mobiliario/parque/canchas (lon/lat) para no encimar troncos a menos de 0.5 m."""
    pts: list[tuple[float, float]] = []
    for rel, key in (
        ("public/data/mobiliario.json", None),
        ("public/data/parque.json", None),
        ("public/data/canchas.json", "props"),
    ):
        path = ROOT / rel
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get(key, []) if key else data
        for r in rows:
            try:
                pts.append((float(r[1]), float(r[2])))
            except Exception:
                continue
    return pts


def load_local_exclusion_geoms(pitch_polys: list | None = None):
    """Polígonos de exclusión (agua, canchas, pistas, aeropuerto) en metros locales."""
    geoms = []
    specs = [
        (ROOT / "pipeline" / "data" / "suelos.geojson", {"water", "pool", "playground", "track"}),
        (ROOT / "public" / "data" / "aeropuerto.geojson", {"runway", "taxiway", "apron", "pad", "mark"}),
    ]
    if pitch_polys is None:
        specs.insert(1, (ROOT / "pipeline" / "data" / "verde.geojson", {"pitch"}))
    for path, kinds in specs:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for f in data.get("features", []):
            if str((f.get("properties") or {}).get("kind", "")) in kinds:
                g = shape(f["geometry"])
                if not g.is_empty:
                    geoms.append(to_local_geom(g))
    if pitch_polys is not None:
        geoms.extend(pitch_polys)
    tree = STRtree(geoms) if geoms else None
    return geoms, tree


def point_in_exclusions(pt: Point, ex_tree) -> bool:
    if ex_tree is None:
        return False
    try:
        return bool(ex_tree.query(pt, predicate="intersects").size)
    except Exception:
        return any(g.intersects(pt) for g in ex_tree.geometries)


def zone_local_meters(lon: float, lat: float, origin: list[float]) -> tuple[float, float]:
    """Coordenadas locales exactas que resultan al decodificar una zona (cuantización 0.5 m)."""
    east, north = local_meters(lon, lat, origin)
    cx = math.floor(east / ZONE_M); cy = math.floor(north / ZONE_M)
    dx = max(0, min(1999, int(round((east - cx * ZONE_M) / ZONE_PRECISION_M))))
    dy = max(0, min(1999, int(round((north - cy * ZONE_M) / ZONE_PRECISION_M))))
    return cx * ZONE_M + dx * ZONE_PRECISION_M, cy * ZONE_M + dy * ZONE_PRECISION_M


def separate_large_trees(trees: list[dict], origin: list[float]) -> tuple[list[dict], int]:
    """Separa troncos de árboles grandes: si dos copas están a <0.45 del diámetro mayor, conserva el más alto."""
    qpos = []
    for t in trees:
        qpos.append(zone_local_meters(float(t["lng"]), float(t["lat"]), origin))
    order = sorted(
        range(len(trees)),
        key=lambda i: (
            -float(trees[i].get("height") or 0.0),
            -float(trees[i].get("crown") or 0.0),
            float(trees[i]["lng"]),
            float(trees[i]["lat"]),
            i,
        ),
    )
    keep = [True] * len(trees)
    qcrown = [max(0.5, min(15.5, round(float(t["crown"]) / 0.5) * 0.5)) for t in trees]
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    cell = 8.0
    dropped = 0
    for i in order:
        t = trees[i]
        if str(t.get("source")) == "recreacion" or qcrown[i] < 4.0:
            continue
        x, y = qpos[i]
        gx = int(math.floor(x / cell)); gy = int(math.floor(y / cell))
        conflict = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ox, oy, oc in grid.get((gx + dx, gy + dy), ()):
                    th = 0.45 * max(qcrown[i], oc)
                    if (x - ox) ** 2 + (y - oy) ** 2 < th * th:
                        conflict = True
                        break
                if conflict:
                    break
            if conflict:
                break
        if conflict:
            keep[i] = False
            dropped += 1
        else:
            grid.setdefault((gx, gy), []).append((x, y, qcrown[i]))
    return [t for t, k in zip(trees, keep) if k], dropped


def shrub_species_for(lon: float, lat: float) -> int:
    h = tree_hash(lon, lat, 3) % 100
    if h < 48:
        return SHRUB_SPECIES_BASE
    if h < 76:
        return SHRUB_SPECIES_BASE + 1
    return SHRUB_SPECIES_BASE + 2


def filter_shrubs(
    raw_shrubs: list,
    trees: list[dict],
    origin: list[float],
    clear: Clearance,
    in_hit_ll,
    on_road_margin,
    ex_tree,
    bbox: tuple[float, float, float, float],
) -> tuple[list[dict], dict]:
    """Filtra arbustos medidos por colocación, cuantización, separación 4 m y troncos."""
    assert clear is not None
    # Rejilla de árboles (posiciones cuantizadas) para no pegar arbustos a un tronco.
    tcell = 4.0
    tree_grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for t in trees:
        tx, ty = zone_local_meters(float(t["lng"]), float(t["lat"]), origin)
        tree_grid.setdefault((int(math.floor(tx / tcell)), int(math.floor(ty / tcell))), []).append((tx, ty))
    items = []
    dropped = Counter()
    for raw in raw_shrubs:
        lon, lat, height, crown = float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])
        if not (bbox[0] + 1e-5 <= lon <= bbox[2] - 1e-5 and bbox[1] + 1e-5 <= lat <= bbox[3] - 1e-5):
            dropped["bbox"] += 1
            continue
        qlon, qlat = quantized_lonlat(lon, lat, origin)
        if in_hit_ll(qlon, qlat):
            dropped["hit"] += 1
            continue
        if not clear.free(qlon, qlat, wall_m=0.0, kerb_m=0.0):
            dropped["clearance"] += 1
            continue
        rx, ry = to_local(qlon, qlat)
        if point_in_exclusions(Point(rx, ry), ex_tree):
            dropped["excl"] += 1
            continue
        if on_road_margin is not None and on_road_margin(Point(rx, ry), 0.45):
            dropped["road"] += 1
            continue
        qx, qy = zone_local_meters(qlon, qlat, origin)
        # Cerca de un árbol ya conservado.
        near_tree = False
        gx = int(math.floor(qx / tcell)); gy = int(math.floor(qy / tcell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for tx, ty in tree_grid.get((gx + dx, gy + dy), ()):
                    if (qx - tx) ** 2 + (qy - ty) ** 2 < 0.75 ** 2:
                        near_tree = True
                        break
                if near_tree:
                    break
            if near_tree:
                break
        if near_tree:
            dropped["tree_near"] += 1
            continue
        h = round(min(2.5, max(1.0, height)), 1)
        c = round(min(9.3, max(0.8, crown)), 1)
        items.append({
            "lng": qlon, "lat": qlat, "height": h, "crown": c,
            "species": shrub_species_for(lon, lat), "source": "arbusto",
            "qx": qx, "qy": qy,
        })
    # Separación mínima final de 4 m sobre posiciones ya cuantizadas (conserva el más alto).
    items.sort(key=lambda t: (-t["height"], -t["crown"], t["lng"], t["lat"]))
    cell = 4.0
    grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
    kept = []
    for it in items:
        x, y = it["qx"], it["qy"]
        gx = int(math.floor(x / cell)); gy = int(math.floor(y / cell))
        ok = True
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ox, oy in grid.get((gx + dx, gy + dy), ()):
                    if (x - ox) ** 2 + (y - oy) ** 2 < (4.0 - 1e-6) ** 2:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if not ok:
            dropped["separation"] += 1
            continue
        grid.setdefault((gx, gy), []).append((x, y))
        kept.append(it)
    kept.sort(key=lambda t: (t["lat"], t["lng"]))
    for it in kept:
        it.pop("qx", None); it.pop("qy", None)
    stats = {"kept": len(kept), "dropped": dict(dropped)}
    return kept, stats


def _dist_point_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx = bx - ax; dy = by - ay
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _mean_slope_deg(poly_ll: Polygon, dem_dir: Path, cache: dict) -> float:
    """Pendiente media (grados) en los pixeles z13 del DEM Terrarium dentro del polígono."""
    minx, miny, maxx, maxy = poly_ll.bounds
    ts = list(mercantile.tiles(minx, miny, maxx, maxy, [13]))
    x0 = min(t.x for t in ts); x1 = max(t.x for t in ts)
    y0 = min(t.y for t in ts); y1 = max(t.y for t in ts)
    w = (x1 - x0 + 1) * 256; h = (y1 - y0 + 1) * 256
    grid = np.full((h, w), np.nan, dtype=np.float64)
    for ix in range(x0, x1 + 1):
        for iy in range(y0, y1 + 1):
            key = (ix, iy)
            if key not in cache:
                p = dem_dir / "13" / str(ix) / f"{iy}.webp"
                if p.exists():
                    rgb = np.asarray(Image.open(p).convert("RGB"), dtype=np.float64)
                    cache[key] = rgb[..., 0] * 256.0 + rgb[..., 1] + rgb[..., 2] / 256.0 - 32768.0
                else:
                    cache[key] = None
            arr = cache[key]
            if arr is not None:
                grid[(iy - y0) * 256:(iy - y0 + 1) * 256, (ix - x0) * 256:(ix - x0 + 1) * 256] = arr
    ul_w, ul_n = mercantile.ul(x0, y0, 13)
    br_e, br_s = mercantile.ul(x1 + 1, y1 + 1, 13)

    def my(lat: float) -> float:
        return math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))

    lons = ul_w + (np.arange(w) + 0.5) / w * (br_e - ul_w)
    y_top = my(ul_n); y_bot = my(br_s)
    ys = y_top - (np.arange(h) + 0.5) / h * (y_top - y_bot)
    lats = np.degrees(2.0 * np.arctan(np.exp(ys)) - math.pi / 2.0)
    lo_g, la_g = np.meshgrid(lons, lats)
    shapely.prepare(poly_ll)
    mask = shapely.contains_xy(poly_ll, lo_g, la_g)
    dy_m = 111132.0 * float(lats[0] - lats[-1]) / max(h - 1, 1)
    dx_m = 111320.0 * math.cos(math.radians(poly_ll.centroid.y)) * (br_e - ul_w) / w
    finite = np.isfinite(grid)
    fill = float(np.mean(grid[finite])) if finite.any() else 0.0
    dz_dr, dz_dc = np.gradient(np.where(finite, grid, fill), dy_m, dx_m)
    slope = np.degrees(np.arctan(np.hypot(dz_dc, dz_dr)))
    inner = np.zeros_like(mask)
    inner[1:-1, 1:-1] = True
    vals = slope[mask & inner & finite]
    return float(vals.mean()) if len(vals) else 0.0


def dry_slope_parks(workdir: Path) -> list[tuple[int, Polygon, float, float]]:
    """Parques OSM leisure=park de más de 5 ha con pendiente media > 8° (relieve public/data/dem).

    Devuelve [(osm_id, polígono lon/lat, area_ha, pendiente_media_deg)] ordenado por osm_id.
    """
    by_id: dict[int, Polygon] = {}
    sources: list = []
    cache_path = Path(workdir) / "osm_parks_reloj.json"
    if cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        sources.extend(raw.get("elements", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else []))
    sources.extend(json.loads(OSM_PATH.read_text(encoding="utf-8")).get("elements", []))
    for e in sources:
        tags = e.get("tags") or {}
        if e.get("type") != "way" or tags.get("leisure") != "park" or not e.get("geometry"):
            continue
        oid = int(e["id"])
        if oid in by_id:
            continue
        ring = [(p["lon"], p["lat"]) for p in e["geometry"] if "lon" in p and "lat" in p]
        poly = make_polygon(ring)
        if poly is None or poly.is_empty or poly.area <= 0:
            continue
        by_id[oid] = poly
    out: list[tuple[int, Polygon, float, float]] = []
    cache: dict = {}
    dem_dir = ROOT / "public" / "data" / "dem"
    for oid, poly_ll in sorted(by_id.items()):
        area_ha = to_local_geom(poly_ll).area / 1e4
        if area_ha <= PARK_AREA_MIN_HA:
            continue
        slope = _mean_slope_deg(poly_ll, dem_dir, cache)
        if slope > PARK_SLOPE_MIN_DEG:
            out.append((oid, poly_ll, area_ha, slope))
    return out


def generate_garden_plants(
    garden_ll: Polygon,
    trees: list[dict],
    roads: list,
    buildings: list,
    building_tree: STRtree,
    clear: Clearance,
    origin: list[float],
    in_hit_ll,
    on_road_margin,
    ex_geoms: list,
    ex_tree,
) -> list[dict]:
    """Plantas recreadas del Jardín Etnobotánico en manchones de 6 a 12 (órganos en hileras, nopales, magueyes, candelabros y matas secas)."""
    rng = random.Random(SEED + 701)
    garden = to_local_geom(garden_ll)
    if garden.geom_type == "MultiPolygon":
        garden = max(garden.geoms, key=lambda g: g.area)
    garden_prep = prep(garden.buffer(-2.2))
    minx, miny, maxx, maxy = garden.bounds
    gw = maxx - minx; gh = maxy - miny
    # Agua/espejo dentro del jardín (de suelos.geojson).
    suelos = json.loads((ROOT / "pipeline" / "data" / "suelos.geojson").read_text(encoding="utf-8"))
    waters = []
    for f in suelos.get("features", []):
        if str((f.get("properties") or {}).get("kind", "")) in ("water", "pool"):
            g = shape(f["geometry"])
            gl = to_local_geom(g)
            if gl.intersects(garden):
                waters.append(gl)
    waters_buf = [w.buffer(1.35) for w in waters]
    pond = max(waters, key=lambda g: g.area) if waters else None
    # Veredas libres de ~2 m (corredores de 2.0 m sin plantas entre manchones).
    path_segs = [
        ((minx + 0.62 * gw, miny + 0.01 * gh), (minx + 0.62 * gw, maxy - 0.01 * gh)),
        ((minx + 0.30 * gw, miny + 0.01 * gh), (minx + 0.30 * gw, maxy - 0.01 * gh)),
        ((minx + 0.01 * gw, miny + 0.38 * gh), (maxx - 0.01 * gw, miny + 0.38 * gh)),
        ((minx + 0.01 * gw, miny + 0.66 * gh), (maxx - 0.01 * gw, miny + 0.66 * gh)),
    ]
    # Rejilla de troncos de árboles ya existentes.
    tcell = 4.0
    tree_grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for t in trees:
        qlon, qlat = quantized_lonlat(float(t["lng"]), float(t["lat"]), origin)
        tx, ty = to_local(qlon, qlat)
        if garden.buffer(2.0).contains(Point(tx, ty)):
            tree_grid.setdefault((int(math.floor(tx / tcell)), int(math.floor(ty / tcell))), []).append((tx, ty))

    plants: list[dict] = []
    pcell = 2.4
    pgrid: dict[tuple[int, int], list[tuple[float, float, float, str]]] = {}

    def quant_local(x: float, y: float) -> tuple[float, float, float, float]:
        lon, lat = to_lonlat(x, y)
        qlon, qlat = quantized_lonlat(lon, lat, origin)
        qx, qy = to_local(qlon, qlat)
        return qlon, qlat, qx, qy

    def valid_candidate(x: float, y: float, spacing: float) -> tuple[float, float, float, float] | None:
        if not (minx <= x <= maxx and miny <= y <= maxy):
            return None
        pt = Point(x, y)
        if not garden_prep.contains(pt):
            return None
        if any(w.contains(pt) for w in waters_buf):
            return None
        for (ax, ay), (bx, by) in path_segs:
            if _dist_point_segment(x, y, ax, ay, bx, by) < 1.0:
                return None
        qlon, qlat, qx, qy = quant_local(x, y)
        qpt = Point(qx, qy)
        if not garden_prep.contains(qpt):
            return None
        if any(w.contains(qpt) for w in waters_buf):
            return None
        for (ax, ay), (bx, by) in path_segs:
            if _dist_point_segment(qx, qy, ax, ay, bx, by) < 1.0:
                return None
        if in_hit_ll(qlon, qlat):
            return None
        if not clear.free(qlon, qlat, wall_m=0.0, kerb_m=0.0):
            return None
        if point_in_exclusions(qpt, ex_tree):
            return None
        if building_tree is not None:
            try:
                if building_tree.query(qpt, predicate="intersects").size:
                    return None
            except Exception:
                pass
        if on_road_margin is not None and on_road_margin(qpt, 0.45):
            return None
        # Distancia a troncos de árboles existentes y a otras plantas (en metros cuantizados).
        tgx = int(math.floor(qx / tcell)); tgy = int(math.floor(qy / tcell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for tx, ty in tree_grid.get((tgx + dx, tgy + dy), ()):
                    if (qx - tx) ** 2 + (qy - ty) ** 2 < 0.95 ** 2:
                        return None
        pgx = int(math.floor(qx / pcell)); pgy = int(math.floor(qy / pcell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ox, oy, _sp, _k in pgrid.get((pgx + dx, pgy + dy), ()):
                    if (qx - ox) ** 2 + (qy - oy) ** 2 < spacing * spacing:
                        return None
        return qlon, qlat, qx, qy

    def add_plant(species: int, kind: str, x: float, y: float, height: float, crown: float, spacing: float) -> bool:
        res = valid_candidate(x, y, spacing)
        if res is None:
            return False
        qlon, qlat, qx, qy = res
        pgx = int(math.floor(qx / pcell)); pgy = int(math.floor(qy / pcell))
        pgrid.setdefault((pgx, pgy), []).append((qx, qy, spacing, kind))
        plants.append({
            "lng": qlon, "lat": qlat, "height": round(height, 1), "crown": round(crown, 1),
            "species": species, "source": "recreacion", "kind": kind,
        })
        return True

    def dims(kind: str) -> tuple[float, float]:
        if kind == "organo":
            return rng.uniform(4.4, 8.0), rng.uniform(2.1, 3.1)
        if kind == "nopal":
            return rng.uniform(1.6, 3.1), rng.uniform(2.4, 3.4)
        if kind == "candelabro":
            return rng.uniform(3.2, 5.8), rng.uniform(2.2, 3.4)
        if kind == "agave":
            return rng.uniform(1.3, 2.6), rng.uniform(1.8, 2.8)
        return rng.uniform(1.2, 2.2), rng.uniform(1.6, 2.5)

    def fill_kind(
        kind: str,
        species: int,
        target: int,
        spacing: float,
        radius_range: tuple[float, float],
        rows: bool = False,
        seed_centers: list[tuple[float, float]] | None = None,
    ) -> None:
        centers: list[tuple[float, float]] = list(seed_centers or [])
        count = sum(1 for p in plants if p["kind"] == kind)
        attempts = 0
        while count < target and attempts < 40000:
            remaining = target - count
            attempts += 1
            if remaining < 6 and centers:
                # El remanente se integra a un manchón ya sembrado (sin grupos de 1-5).
                cx, cy = rng.choice(centers)
                want = remaining
                candidates = []
                for _ in range(remaining * 6):
                    a = rng.uniform(0, 2 * math.pi)
                    rr = rng.uniform(0.8, radius_range[1] + 0.6)
                    candidates.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
            else:
                cx = rng.uniform(minx, maxx); cy = rng.uniform(miny, maxy)
                if valid_candidate(cx, cy, spacing) is None:
                    continue
                candidates = []
                if rows:
                    per_row = rng.randint(3, 6)
                    want = min(remaining, 2 * per_row)
                    ang = rng.choice([0.0, math.pi / 2, math.pi / 4, -math.pi / 4]) + rng.uniform(-0.06, 0.06)
                    ca, sa = math.cos(ang), math.sin(ang)
                    for r in range(2):
                        v = (r - 0.5) * 1.15
                        for j in range(per_row):
                            u = (j - (per_row - 1) / 2.0) * 0.85
                            candidates.append((cx + u * ca - v * sa, cy + u * sa + v * ca))
                else:
                    want = min(remaining, rng.randint(6, 12))
                    rb = rng.uniform(*radius_range)
                    for _ in range(want * 2):
                        a = rng.uniform(0, 2 * math.pi)
                        rr = rb * math.sqrt(rng.random())
                        candidates.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
            placed_here = 0
            for x, y in candidates:
                if placed_here >= want:
                    break
                h, c = dims(kind)
                if add_plant(species, kind, x, y, h, c, spacing=spacing):
                    placed_here += 1
            if placed_here > 0:
                centers.append((cx, cy))
                count += placed_here

    # 1) Órganos en hileras: primero junto al espejo de agua y luego en manchones de 6-12 en dos hileras.
    pond_centers: list[tuple[float, float]] = []
    if pond is not None:
        px0, py0, px1, py1 = pond.bounds
        pond_lines: list[list[tuple[float, float]]] = []
        for r in range(3):
            y = py1 + 1.7 + r * 1.15
            xs = []
            x = px0 - 0.6
            while x <= px1 + 0.6:
                xs.append((x, y)); x += 0.85
            pond_lines.append(xs)
        for r in range(2):
            x = px0 - 1.7 - r * 1.15
            ys = []
            y = py0 - 0.6
            while y <= py1 + 0.6:
                ys.append((x, y)); y += 0.85
            pond_lines.append(ys)
        quota_pond = 95
        placed_pond = 0
        for line in pond_lines:
            for i in range(0, len(line), 10):
                block = line[i:i + 10]
                if placed_pond >= quota_pond:
                    break
                done = 0
                for x, y in block:
                    h, c = dims("organo")
                    if add_plant(11, "organo", x, y, h, c, spacing=0.72):
                        done += 1
                if done:
                    pond_centers.append((block[0][0], block[0][1]))
                placed_pond += done
    fill_kind("organo", 11, 280, 0.72, (1.6, 3.2), rows=True, seed_centers=pond_centers)

    # 2) Nopales, magueyes (agave), candelabros y ~40 matas bajas secas en manchones de 6 a 12.
    fill_kind("nopal", 12, 150, 1.3, (1.8, 3.6))
    fill_kind("agave", 10, 120, 1.3, (1.6, 3.4))
    fill_kind("candelabro", 13, 90, 1.4, (2.0, 3.8))
    fill_kind("mata_sec", 7, 40, 1.2, (1.5, 3.0))
    for p in plants:
        p.pop("kind", None)
    counts = Counter()
    for p in plants:
        counts[SPECIES[p["species"]]] += 1
    print(f"garden recreacion plants: {len(plants)} {dict(counts)}", flush=True)
    return plants


def generate_atrio_jardinera_plants(
    trees: list[dict],
    shrubs: list[dict],
    furniture_pts: list[tuple[float, float]],
    clear: Clearance,
    origin: list[float],
    in_hit_ll,
    on_road_margin,
    ex_tree,
    building_tree,
    near_plaza,
) -> list[dict]:
    """48 magueyes recreados (source="recreacion") dentro de las jardineras del atrio de Santo Domingo.

    Misma especie (`agave`, índice 10) y formato de altura/copa que las plantas del Jardín
    Etnobotánico (`generate_garden_plants`), recreación dentro de camas de plaza.geojson.
    """
    data = json.loads(PLAZA_PATH.read_text(encoding="utf-8"))
    bed_polys = []
    for f in data.get("features", []):
        pr = f.get("properties", {}) or {}
        if pr.get("kind") == "jardinera" and pr.get("part") == "field":
            bed_polys.append(to_local_geom(shape(f["geometry"])).buffer(-0.9))
    if not bed_polys:
        return []
    target_total = 48
    n_beds = len(bed_polys)
    quotas = [target_total // n_beds + (1 if i < target_total % n_beds else 0) for i in range(n_beds)]
    rng = random.Random(SEED + 1702)

    near_pts: list[tuple[float, float]] = [
        to_local(float(t["lng"]), float(t["lat"])) for t in (list(trees) + list(shrubs))
    ]
    furn_xy = [to_local(float(lon), float(lat)) for lon, lat in furniture_pts]

    plants: list[dict] = []
    placed_xy: list[tuple[float, float]] = []
    for bi, bed in enumerate(bed_polys):
        bed_prep = prep(bed)
        minx, miny, maxx, maxy = bed.bounds
        # Subconjuntos cercanos a la cama para evaluación rápida y determinista.
        loc_trees = [(x, y) for x, y in near_pts if minx - 6 <= x <= maxx + 6 and miny - 6 <= y <= maxy + 6]
        loc_furn = [(x, y) for x, y in furn_xy if minx - 4 <= x <= maxx + 4 and miny - 4 <= y <= maxy + 4]
        count = 0
        attempts = 0
        while count < quotas[bi] and attempts < 30000:
            attempts += 1
            x = rng.uniform(minx, maxx)
            y = rng.uniform(miny, maxy)
            h = rng.uniform(1.3, 2.6)
            c = rng.uniform(1.8, 2.8)
            lon, lat = to_lonlat(x, y)
            qlon, qlat = quantized_lonlat(lon, lat, origin)
            qx, qy = to_local(qlon, qlat)
            qpt = Point(qx, qy)
            if not bed_prep.contains(qpt):
                continue
            if in_hit_ll(qlon, qlat):
                continue
            if not clear.free(qlon, qlat, wall_m=0.1, kerb_m=0.1):
                continue
            if point_in_exclusions(qpt, ex_tree):
                continue
            if building_tree.query(qpt, predicate="intersects").size:
                continue
            if on_road_margin(qpt, 0.45) or near_plaza(qpt):
                continue
            if any((qx - fx) ** 2 + (qy - fy) ** 2 < 0.7 ** 2 for fx, fy in loc_furn):
                continue
            if any((qx - tx) ** 2 + (qy - ty) ** 2 < 1.6 ** 2 for tx, ty in loc_trees):
                continue
            if any((qx - ox) ** 2 + (qy - oy) ** 2 < 1.3 ** 2 for ox, oy in placed_xy):
                continue
            placed_xy.append((qx, qy))
            plants.append({
                "lng": qlon, "lat": qlat, "height": round(h, 1), "crown": round(c, 1),
                "species": 10, "source": "recreacion",
            })
            count += 1
    print(f"atrio jardinera magueyes recreacion: {len(plants)}", flush=True)
    return plants


RIVER_TREE_MARGIN_M = 1.0  # extra clearance outside sand banks (water is inside banks)
_TGRID_CELL_M = 8.0
_SGRID_CELL_M = 5.0


def _merc_local_to_lonlat(east: float, north: float, origin: list[float]) -> tuple[float, float]:
    """Inversa exacta de local_meters (marco Web Mercator local usado en las zonas)."""
    lat0 = math.radians(origin[1])
    s = 1.0 / (2.0 * math.pi * 6378137.0 * math.cos(lat0))
    x0 = (origin[0] + 180.0) / 360.0
    y0 = (1.0 - math.asinh(math.tan(lat0)) / math.pi) / 2.0
    xm = x0 + east * s
    ym = y0 - north * s
    return xm * 360.0 - 180.0, math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * ym))))


def _relocate_river_items(
    items: list[dict],
    is_shrub: bool,
    bed_prep,
    place_prep,
    clear: Clearance,
    origin: list[float],
    ex_tree,
    in_hit_ll,
    on_road_margin,
    near_plaza,
    building_tree,
    prop_grid: dict,
    tpos: list[tuple[float, float]],
    tgrid: dict,
    tqc: list[float],
    tlarge: list[bool],
    spos: list[tuple[float, float]],
    sgrid: dict,
    tcell_of: list,
    scell_of: list,
    wood_geoms: list,
    wood_tree,
    bbox_min: tuple[float, float],
    bbox_max: tuple[float, float],
) -> tuple[int, dict]:
    """Move items inside river exclusion to nearest free quantized point outside banks (in place)."""
    def near_grid(grid, positions, cell: float, x: float, y: float, min_d: float, skip_idx: int = -1) -> bool:
        gx, gy = int(math.floor(x / cell)), int(math.floor(y / cell))
        md2 = min_d * min_d
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if j == skip_idx:
                        continue
                    ox, oy = positions[j]
                    if (ox - x) ** 2 + (oy - y) ** 2 < md2:
                        return True
        return False

    def tree_conflict(ex: float, ey: float, self_idx: int) -> bool:
        gx, gy = int(math.floor(ex / _TGRID_CELL_M)), int(math.floor(ey / _TGRID_CELL_M))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in tgrid.get((gx + dx, gy + dy), ()):
                    if j == self_idx:
                        continue
                    ox, oy = tpos[j]
                    md = (0.45 * max(tqc[self_idx], tqc[j]) + 0.1) if (tlarge[self_idx] and tlarge[j]) else 0.8
                    if (ox - ex) ** 2 + (oy - ey) ** 2 < md * md:
                        return True
        return False

    def valid(x: float, y: float, self_idx: int):
        lon0, lat0 = _merc_local_to_lonlat(x, y, origin)
        qlon, qlat = quantized_lonlat(lon0, lat0, origin)
        ex, ey = zone_local_meters(qlon, qlat, origin)
        if not (bbox_min[0] <= ex <= bbox_max[0] and bbox_min[1] <= ey <= bbox_max[1]):
            return None
        qpt = Point(*to_local(qlon, qlat))
        if place_prep.contains(qpt):
            return None
        if is_shrub:
            if near_grid(sgrid, spos, _SGRID_CELL_M, ex, ey, 4.2, self_idx) or near_grid(tgrid, tpos, _TGRID_CELL_M, ex, ey, 0.8):
                return None
        else:
            if tree_conflict(ex, ey, self_idx) or near_grid(sgrid, spos, _SGRID_CELL_M, ex, ey, 0.8):
                return None
        pgx, pgy = int(math.floor(ex / 4.0)), int(math.floor(ey / 4.0))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for px, py in prop_grid.get((pgx + dx, pgy + dy), ()):
                    if (px - ex) ** 2 + (py - ey) ** 2 < 0.8 ** 2:
                        return None
        if on_road_margin(qpt, 0.65) or point_in_exclusions(qpt, ex_tree):
            return None
        if not clear.free(qlon, qlat, wall_m=0.0, kerb_m=0.0):
            return None
        if building_tree.query(qpt.buffer(0.6), predicate="intersects").size:
            return None
        if in_hit_ll(qlon, qlat) or near_plaza(qpt):
            return None
        if not is_shrub and str(items[self_idx].get("source")) == "wood" and wood_tree is not None:
            if not any(wood_geoms[int(wi)].contains(qpt) for wi in wood_tree.query(qpt, predicate="intersects")):
                return None
        return qlon, qlat, ex, ey

    moved = 0
    by_source: Counter = Counter()
    for i, item in enumerate(items):
        x0, y0 = (spos[i] if is_shrub else tpos[i])
        x0_ll = to_local(*(_merc_local_to_lonlat(x0, y0, origin)))
        if not bed_prep.contains(Point(x0_ll)):
            continue
        found = None
        for max_r, r_step, a_step in ((110.0, 1.5, 10.0), (300.0, 3.0, 6.0)):
            r = r_step
            while r <= max_r and found is None:
                ang = 0.0
                while ang < 360.0:
                    a = math.radians(ang)
                    found = valid(x0 + r * math.cos(a), y0 + r * math.sin(a), i)
                    if found is not None:
                        break
                    ang += a_step
                r += r_step
            if found is not None:
                break
        if found is None:
            raise RuntimeError(f"Sin punto libre para reubicar {'arbusto' if is_shrub else 'árbol'} en rio en ({x0:.1f},{y0:.1f})")
        qlon, qlat, ex, ey = found
        item["lng"], item["lat"] = round(qlon, 6), round(qlat, 6)
        if is_shrub:
            old_cell = scell_of[i]
            if i in sgrid.get(old_cell, []):
                sgrid[old_cell].remove(i)
            new_cell = (int(math.floor(ex / _SGRID_CELL_M)), int(math.floor(ey / _SGRID_CELL_M)))
            sgrid.setdefault(new_cell, []).append(i)
            scell_of[i] = new_cell
            spos[i] = (ex, ey)
        else:
            old_cell = tcell_of[i]
            if i in tgrid.get(old_cell, []):
                tgrid[old_cell].remove(i)
            new_cell = (int(math.floor(ex / _TGRID_CELL_M)), int(math.floor(ey / _TGRID_CELL_M)))
            tgrid.setdefault(new_cell, []).append(i)
            tcell_of[i] = new_cell
            tpos[i] = (ex, ey)
            by_source[str(item.get("source"))] += 1
        moved += 1
    return moved, dict(by_source)


def relocate_river_trees_and_shrubs(
    trees: list[dict],
    shrubs: list[dict],
    clear: Clearance,
    origin: list[float],
    ex_tree,
    in_hit_ll,
    on_road_margin,
    near_plaza,
    building_tree,
) -> dict:
    """Mueve a las orillas (fuera de arena y agua) los troncos que quedan dentro del cauce del Atoyac/afluentes.

    Conserva exactamente el numero de arboles por source y de arbustos (se llama tras todos los filtros y
    conteos de especies), y verifica sobre la posicion final cuantizada de 0.5 m todas las exclusiones.
    """
    bed_local = to_local_geom(river_bed_lonlat()).buffer(RIVER_TREE_MARGIN_M)
    if not bed_local.is_valid:
        bed_local = bed_local.buffer(0)
    bed_prep = prep(bed_local)
    place_prep = prep(bed_local.buffer(0.5))
    wood_geoms = []
    osm = json.loads(OSM_PATH.read_text(encoding="utf-8"))
    for e in osm.get("elements", []):
        if e.get("type") != "way":
            continue
        t = e.get("tags") or {}
        if t.get("natural") != "wood" and t.get("landuse") != "forest":
            continue
        pts = [to_local(p["lon"], p["lat"]) for p in e.get("geometry", []) if "lon" in p and "lat" in p]
        if len(pts) >= 4:
            g = Polygon(pts)
            if not g.is_valid:
                g = make_valid(g)
            if g.geom_type == "MultiPolygon":
                g = max(g.geoms, key=lambda p: p.area)
            g = g.buffer(-0.5)
            if not g.is_empty and g.geom_type == "Polygon":
                wood_geoms.append(g)
    wood_tree = STRtree(wood_geoms) if wood_geoms else None

    prop_grid: dict = {}
    for rel, key in (
        ("public/data/mobiliario.json", None),
        ("public/data/parque.json", None),
        ("public/data/canchas.json", "props"),
        ("public/data/partidos.json", None),
    ):
        p = ROOT / rel
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        rows = data.get(key, []) if key else data
        for r in rows:
            if rel.endswith("partidos.json") and "stadium" in r:
                continue
            try:
                px, py = zone_local_meters(float(r[1]), float(r[2]), origin)
            except Exception:
                continue
            prop_grid.setdefault((int(math.floor(px / 4.0)), int(math.floor(py / 4.0))), []).append((px, py))

    tpos = [zone_local_meters(*quantized_lonlat(float(t["lng"]), float(t["lat"]), origin), origin) for t in trees]
    spos = [zone_local_meters(*quantized_lonlat(float(s["lng"]), float(s["lat"]), origin), origin) for s in shrubs]
    tqc = [max(0.5, min(15.5, round(float(t["crown"]) / 0.5) * 0.5)) for t in trees]
    tlarge = [tqc[i] >= 4.0 and str(trees[i].get("source")) != "recreacion" for i in range(len(trees))]
    tgrid: dict = {}
    sgrid: dict = {}
    tcell_of = []
    scell_of = []
    for i, (x, y) in enumerate(tpos):
        c = (int(math.floor(x / _TGRID_CELL_M)), int(math.floor(y / _TGRID_CELL_M)))
        tcell_of.append(c)
        tgrid.setdefault(c, []).append(i)
    for i, (x, y) in enumerate(spos):
        c = (int(math.floor(x / _SGRID_CELL_M)), int(math.floor(y / _SGRID_CELL_M)))
        scell_of.append(c)
        sgrid.setdefault(c, []).append(i)

    bx0, by0 = zone_local_meters(BBOX[0] + 0.0001, BBOX[1] + 0.0001, origin)
    bx1, by1 = zone_local_meters(BBOX[2] - 0.0001, BBOX[3] - 0.0001, origin)
    bbox_min, bbox_max = (min(bx0, bx1), min(by0, by1)), (max(bx0, bx1), max(by0, by1))

    common = (
        clear, origin, ex_tree, in_hit_ll, on_road_margin, near_plaza, building_tree,
        prop_grid, tpos, tgrid, tqc, tlarge, spos, sgrid, tcell_of, scell_of, wood_geoms, wood_tree, bbox_min, bbox_max,
    )
    t_moved, t_by_src = _relocate_river_items(trees, False, bed_prep, place_prep, *common)
    s_moved, _ = _relocate_river_items(shrubs, True, bed_prep, place_prep, *common)

    remaining = 0
    for x, y in list(tpos) + list(spos):
        lon, lat = _merc_local_to_lonlat(x, y, origin)
        if bed_prep.contains(Point(*to_local(lon, lat))):
            remaining += 1
    stats = {
        "trees_moved": t_moved,
        "trees_moved_by_source": t_by_src,
        "shrubs_moved": s_moved,
        "remaining_in_channel": remaining,
    }
    print(f"river channel relocation: {json.dumps(stats, ensure_ascii=False)}", flush=True)
    if remaining:
        raise RuntimeError(f"Quedan {remaining} arboles/arbustos dentro del cauce del rio")
    return stats


def write_tree_zones(trees: list[dict], shrubs: list[dict], origin: list[float], plaza_overrides: dict) -> dict:
    zone_tree_rows: dict[str, list[bytes]] = defaultdict(list)
    zone_shrub_rows: dict[str, list[bytes]] = defaultdict(list)
    counts_source = Counter()
    counts_species = Counter()
    for t in trees:
        east, north = local_meters(float(t["lng"]), float(t["lat"]), origin)
        cx = math.floor(east / ZONE_M)
        cy = math.floor(north / ZONE_M)
        dx = int(round((east - cx * ZONE_M) / ZONE_PRECISION_M))
        dy = int(round((north - cy * ZONE_M) / ZONE_PRECISION_M))
        dx = max(0, min(1999, dx))
        dy = max(0, min(1999, dy))
        h_u = max(1, min(127, int(round(float(t["height"]) / ZONE_PRECISION_M))))
        c_u = max(1, min(31, int(round(float(t["crown"]) / ZONE_PRECISION_M))))
        sp = max(0, min(31, int(t["species"])))
        src = TREE_SOURCE_CODE.get(str(t["source"]), 3)
        if src >= 5:
            src = 3
        val = dx | (dy << 11) | (h_u << 22) | (c_u << 29) | (sp << 34) | (src << 39)
        zone_tree_rows[f"{cx}_{cy}"].append(val.to_bytes(ZONE_TREE_BYTES, "little"))
        counts_source[str(t["source"])] += 1
        counts_species[SPECIES[sp]] += 1
    for sh in shrubs:
        east, north = local_meters(float(sh["lng"]), float(sh["lat"]), origin)
        cx = math.floor(east / ZONE_M)
        cy = math.floor(north / ZONE_M)
        dx = int(round((east - cx * ZONE_M) / ZONE_PRECISION_M))
        dy = int(round((north - cy * ZONE_M) / ZONE_PRECISION_M))
        dx = max(0, min(1999, dx))
        dy = max(0, min(1999, dy))
        h_u = max(0, min(15, int(round((float(sh["height"]) - 1.0) / 0.1))))
        c_u = max(1, min(31, int(round(float(sh["crown"]) / 0.3))))
        sp_local = max(0, min(2, int(sh["species"]) - SHRUB_SPECIES_BASE))
        val = dx | (dy << 11) | (h_u << 22) | (c_u << 26) | (sp_local << 31)
        zone_shrub_rows[f"{cx}_{cy}"].append(val.to_bytes(ZONE_SHRUB_BYTES, "little"))
        counts_source["arbusto"] += 1
        counts_species[SPECIES[int(sh["species"])]] += 1
    if OUT_TREES_DIR.exists():
        for child in OUT_TREES_DIR.iterdir():
            if child.is_file():
                child.unlink()
    OUT_TREES_DIR.mkdir(parents=True, exist_ok=True)
    zone_keys = sorted(
        set(zone_tree_rows) | set(zone_shrub_rows),
        key=lambda k: tuple(int(v) for v in k.split("_")),
    )
    total_trees = 0
    total_shrubs = 0
    for key in zone_keys:
        trows = sorted(zone_tree_rows.get(key, []))
        srows = sorted(zone_shrub_rows.get(key, []))
        total_trees += len(trows)
        total_shrubs += len(srows)
        payload: dict = {
            "n": len(trows),
            "t": base64.b64encode(b"".join(trows)).decode("ascii"),
        }
        if srows:
            payload["sn"] = len(srows)
            payload["s"] = base64.b64encode(b"".join(srows)).decode("ascii")
        OUT_TREES_DIR.joinpath(f"{key}.json").write_text(
            json.dumps(payload, separators=(",", ":")),
            encoding="utf-8",
        )
    manifest = {
        "version": 2,
        "origin": [float(origin[0]), float(origin[1])],
        "zoneM": ZONE_M,
        "precisionM": ZONE_PRECISION_M,
        "bytesPerTree": ZONE_TREE_BYTES,
        "bytesPerShrub": ZONE_SHRUB_BYTES,
        "shrubSpeciesBase": SHRUB_SPECIES_BASE,
        "species": SPECIES,
        "sources": TREE_SOURCES,
        "zones": zone_keys,
        "counts": {
            "total": total_trees + total_shrubs,
            "trees": total_trees,
            "shrubs": total_shrubs,
            "bySource": dict(counts_source),
            "bySpecies": dict(counts_species),
        },
        "plaza": plaza_overrides,
        "attribution": "© OpenStreetMap contributors (ODbL 1.0); copas y arbustos medidos con INEGI y Google Open Buildings",
        "license": "ODbL-1.0 / datos abiertos INEGI",
        "note": (
            "Posiciones y copas: OSM y máximos de copa medidos con INEGI 1.5 m. "
            "Arbustos de ladera: máximos de 1.0–2.5 m en woods/scrub, separación mínima 4 m. "
            "La especie, el color de flor y las flores simultáneas son recreación por tamaño, forma y lugar; "
            "las copas continuas se reparten en varios árboles representativos. "
            "Las plantas del Jardín Etnobotánico son recreación (source: recreacion) dentro del polígono OSM del jardín; "
            "las copas pequeñas junto a bardas son una muestra representativa de las medidas."
        ),
    }
    OUT_TREES.write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return {
        "total": total_trees + total_shrubs,
        "trees": total_trees,
        "shrubs": total_shrubs,
        "zones": len(zone_keys),
        "bySource": dict(counts_source),
        "bySpecies": dict(counts_species),
    }

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default=",".join(f"{v:.3f}" for v in CIUDAD["bbox"]))
    ap.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR)
    ap.add_argument("--huellas", type=Path, default=None)
    ap.add_argument("--copas", type=Path, default=None)
    args = ap.parse_args()
    global BBOX
    BBOX = tuple(float(v) for v in args.bbox.split(","))
    workdir = args.workdir
    copas_path = args.copas or (workdir / BATCH_COPAS)
    huellas_path = args.huellas or (workdir.parent / "huellas_hitos.geojson")
    if not copas_path.exists():
        raise SystemExit(f"Falta {copas_path}; corre primero pipeline/build_copas.py")
    rng = random.Random(SEED)
    osm = json.loads(OSM_PATH.read_text(encoding="utf-8"))
    elements = osm.get("elements", [])

    print("decoding city.pmtiles (z16)...", flush=True)
    park_polys, buildings, roads = decode_pmtiles_z16()
    park_union = unary_union(park_polys).buffer(0)
    park_prep = prep(park_union)
    print(f"parks={len(park_polys)} buildings={len(buildings)} roads={len(roads)}", flush=True)

    bbox_poly = Polygon([
        to_local(BBOX[0], BBOX[1]), to_local(BBOX[2], BBOX[1]),
        to_local(BBOX[2], BBOX[3]), to_local(BBOX[0], BBOX[3]),
    ])

    # ---------- Green polygons ----------
    street_tree = STRtree(load_street_surfaces(PMTILES_PATH, to_local))
    pitch_exclusion_polys: list = []
    pitch_street_split: list[int] = []
    features: list[dict] = []
    seen_ids: set[int] = set()
    counts: Counter = Counter()
    dropped: Counter = Counter()
    source_counts: Counter = Counter()
    dry_parks = dry_slope_parks(workdir)
    dry_ids = {oid for oid, _p, _a, _s in dry_parks}
    for oid, _p, area_ha, slope_deg in dry_parks:
        print(f"ladera seca (parque >5 ha y pend >8°): osm_id={oid} area_ha={area_ha:.2f} pendiente_deg={slope_deg:.2f}", flush=True)
    for e in elements:
        if e.get("type") != "way" or "geometry" not in e:
            continue
        oid = int(e["id"])
        if oid in seen_ids:
            dropped["duplicate_id"] += 1
            continue
        seen_ids.add(oid)
        tags = e.get("tags", {})
        cls = classify(tags)
        if cls is None:
            continue
        kind, sport = cls
        steep_park = kind == "grass" and oid in dry_ids
        if steep_park:
            kind = "scrub"
            sport = None
        source_counts[kind] += 1
        ring_m = [to_local(p["lon"], p["lat"]) for p in e["geometry"] if "lon" in p and "lat" in p]
        if len(ring_m) < 3:
            dropped["degenerate"] += 1
            continue
        poly = Polygon(ring_m)
        if not poly.is_valid:
            poly = make_valid(poly)
            if poly.geom_type == "MultiPolygon":
                poly = max(poly.geoms, key=lambda g: g.area)
            elif poly.geom_type == "GeometryCollection":
                polys = [g for g in poly.geoms if g.geom_type == "Polygon"]
                if not polys:
                    dropped["invalid"] += 1
                    continue
                poly = max(polys, key=lambda g: g.area)
            if poly.geom_type != "Polygon":
                dropped["invalid"] += 1
                continue
        if poly.is_empty or poly.area <= 0:
            dropped["degenerate"] += 1
            continue
        if not poly.intersects(bbox_poly):
            dropped["outside_bbox"] += 1
            continue
        pitch_split = kind == "pitch" and is_street_split_court(poly, street_tree)
        if kind == "pitch":
            pitch_exclusion_polys.append(poly)
        try:
            poly = poly.simplify(SIMPLIFY_M, preserve_topology=True)
        except Exception:
            pass
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        if poly.geom_type != "Polygon" or poly.is_empty or not poly.is_valid:
            fixed = poly.buffer(0)
            if fixed.geom_type == "MultiPolygon":
                fixed = max(fixed.geoms, key=lambda g: g.area)
            if fixed.geom_type != "Polygon" or fixed.is_empty:
                dropped["invalid_simplify"] += 1
                continue
            poly = fixed
        if poly.area < 1.0:
            dropped["tiny"] += 1
            continue
        if pitch_split:
            # Partido por calle dibujada: sin piso de cancha (tampoco lineas ni porterias en build_courts).
            dropped["pitch_street_split"] += 1
            pitch_street_split.append(oid)
            continue
        if not steep_park and kind in ("woods", "garden", "grass", "scrub") and park_prep.intersects(poly):
            inter = poly.intersection(park_union)
            coverage = inter.area / max(poly.area, 1e-9)
            if coverage >= 0.85:
                dropped["parks_duplicate"] += 1
                continue
        props: dict = {"kind": kind, "osm_id": oid}
        if sport is not None:
            props["sport"] = sport
        feat = polygon_to_feature(poly, props)
        if feat is None:
            dropped["invalid_round"] += 1
            continue
        out_shape = shape(feat["geometry"])
        if not is_valid_polygon_lonlat(out_shape):
            dropped["invalid_round"] += 1
            continue
        features.append(feat)
        counts[kind] += 1

    # Parques en ladera seca que venían solo del layer parks de city.pmtiles se pintan encima como scrub.
    feature_ids = {int(f["properties"]["osm_id"]) for f in features}
    for oid, poly_ll, _area_ha, _slope_deg in dry_parks:
        if oid in feature_ids:
            continue
        poly = to_local_geom(poly_ll)
        try:
            poly = poly.simplify(SIMPLIFY_M, preserve_topology=True)
        except Exception:
            pass
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        if poly.geom_type != "Polygon" or poly.is_empty or not poly.is_valid or poly.area < 1.0 or not poly.intersects(bbox_poly):
            continue
        feat = polygon_to_feature(poly, {"kind": "scrub", "osm_id": oid})
        if feat is None or not is_valid_polygon_lonlat(shape(feat["geometry"])):
            continue
        features.append(feat)
        feature_ids.add(oid)
        counts["scrub"] += 1

    print("green source:", dict(source_counts))
    print("green kept:", dict(counts), "total", len(features))
    print("green dropped:", dict(dropped))
    if pitch_street_split:
        rep_path = ROOT / "pipeline" / "placement_report.json"
        prev_covered = json.loads(rep_path.read_text(encoding="utf-8")).get("covered", []) if rep_path.exists() else []
        save_report(covered=sorted(set(prev_covered) | set(pitch_street_split)))

    # ---------- Tree exclusions ----------
    plaza = json.loads(PLAZA_PATH.read_text(encoding="utf-8"))
    plaza_pts = []
    plaza_trees_raw = []
    for f in plaza.get("features", []):
        props = f.get("properties", {})
        if props.get("kind") == "tree" and f.get("geometry", {}).get("type") == "Point":
            lon, lat = f["geometry"]["coordinates"][:2]
            plaza_pts.append(Point(to_local(lon, lat)))
            plaza_trees_raw.append({
                "lng": float(lon), "lat": float(lat), "crown": float(props.get("crown_m", 8.0)),
                "height": None, "species": 0, "source": "plaza", "elev": None,
                "osm_id": int(props.get("osm_id", 0) or 0), "tone": int(props.get("tone", 0) or 0),
            })
    plaza_tree = STRtree(plaza_pts)
    building_tree = STRtree(buildings)
    road_lines = [r[0] for r in roads]
    road_classes = [r[1] for r in roads]
    road_tree = STRtree(road_lines)
    # Landmark footprints in lon/lat (independent of local frame).
    hit_ll = []
    if huellas_path.exists():
        hdata = json.loads(huellas_path.read_text(encoding="utf-8"))
        for f in hdata.get("features", []):
            fid = str((f.get("properties") or {}).get("id", ""))
            g = shape(f["geometry"])
            if not g.is_valid:
                g = make_valid(g)
            hit_ll.append((fid, g))

    def near_plaza(pt: Point) -> bool:
        for i in plaza_tree.query(pt.buffer(PLAZA_EXCLUDE_M)):
            if plaza_pts[int(i)].distance(pt) <= PLAZA_EXCLUDE_M:
                return True
        return False

    def in_building(pt: Point) -> bool:
        return len(building_tree.query(pt.buffer(0.5), predicate="intersects")) > 0

    def on_road_margin(pt: Point, extra: float = 0.0) -> bool:
        for i in road_tree.query(pt.buffer(6.0 + extra), predicate="intersects"):
            idx = int(i)
            cls = road_classes[idx]
            hw = ROAD_HALF_WIDTH.get(cls, 2.0) + extra
            if road_lines[idx].distance(pt) <= hw:
                return True
        return False

    def on_road(pt: Point) -> bool:
        return on_road_margin(pt, 0.0)

    def in_hit_ll(lon: float, lat: float) -> bool:
        p = Point(lon, lat)
        for _fid, g in hit_ll:
            if g.contains(p):
                return True
        return False

    def tree_excluded(pt: Point, lon: float, lat: float) -> str | None:
        if near_plaza(pt):
            return "plaza"
        if in_building(pt):
            return "building"
        if on_road(pt):
            return "road"
        if in_hit_ll(lon, lat):
            return "hit"
        if not bbox_poly.contains(pt):
            return "outside_bbox"
        return None

    def inside_bbox_lonlat(lon: float, lat: float) -> bool:
        return BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]

    osm_trees: list[dict] = []
    tree_counts: Counter = Counter()
    tree_dropped: Counter = Counter()

    # 1) Mapped tree nodes.
    for e in elements:
        if e.get("type") != "node" or e.get("tags", {}).get("natural") != "tree":
            continue
        lon, lat = float(e["lon"]), float(e["lat"])
        if not inside_bbox_lonlat(lon, lat):
            tree_dropped["node_outside_bbox"] += 1
            continue
        pt = Point(to_local(lon, lat))
        why = tree_excluded(pt, lon, lat)
        if why:
            tree_dropped[f"node_{why}"] += 1
            continue
        oid = int(e["id"])
        tags = e.get("tags", {})
        crown = 5.6 + ((oid * 2654435761) % 240) / 100.0
        if tags.get("leaf_type") == "needleleaved":
            crown -= 0.6
        elif tags.get("leaf_type") == "broadleaved":
            crown += 0.4
        try:
            h = float(tags.get("height", ""))
            if h > 0:
                crown *= min(1.18, max(0.85, h / 9.0))
        except Exception:
            pass
        crown = round(max(4.2, min(9.5, crown)), 1)
        osm_trees.append({"lng": round(lon, 6), "lat": round(lat, 6), "crown": crown, "height": None, "species": 0, "source": "node", "elev": None, "osm_id": oid})
        tree_counts["node"] += 1

    # 2) Representative trees spaced ~8 m along mapped tree_row ways.
    row_points: list[Point] = []
    for e in elements:
        if e.get("type") != "way" or e.get("tags", {}).get("natural") != "tree_row":
            continue
        pts_m = [to_local(p["lon"], p["lat"]) for p in e.get("geometry", []) if "lon" in p and "lat" in p]
        if len(pts_m) < 2:
            continue
        line = LineString(pts_m)
        length = line.length
        if length < 1.0:
            continue
        ds: list[float] = []
        d = 0.0
        while d <= length + 1e-6:
            ds.append(d)
            d += ROW_SPACING_M
        if not ds or (length - ds[-1]) >= ROW_END_MIN_M:
            ds.append(length)
        for d in ds:
            row_points.append(line.interpolate(min(d, length)))
    row_kept = 0
    row_seed_base = 1
    for pt in row_points:
        lon, lat = to_lonlat(pt.x, pt.y)
        why = tree_excluded(pt, lon, lat)
        if why:
            tree_dropped[f"row_{why}"] += 1
            continue
        crown = round(5.4 + ((row_kept * 37 + row_seed_base) % 22) / 10.0, 1)
        osm_trees.append({"lng": round(lon, 6), "lat": round(lat, 6), "crown": crown, "height": None, "species": 0, "source": "row", "elev": None, "osm_id": None})
        tree_counts["row"] += 1
        row_kept += 1

    # 3) Seeded representative scatter strictly inside wood/forest polygons.
    wood_polys: list[Polygon] = []
    for e in elements:
        if e.get("type") != "way":
            continue
        tags = e.get("tags", {})
        if not (tags.get("natural") == "wood" or tags.get("landuse") == "forest"):
            continue
        pts_m = [to_local(p["lon"], p["lat"]) for p in e.get("geometry", []) if "lon" in p and "lat" in p]
        if len(pts_m) < 3:
            continue
        poly = Polygon(pts_m)
        if not poly.is_valid:
            poly = make_valid(poly)
            if poly.geom_type == "MultiPolygon":
                poly = max(poly.geoms, key=lambda g: g.area)
            elif poly.geom_type != "Polygon":
                continue
        if poly.is_empty or poly.area < 20.0 or not poly.intersects(bbox_poly):
            continue
        try:
            poly = poly.simplify(0.5, preserve_topology=True)
        except Exception:
            pass
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        if poly.geom_type != "Polygon" or poly.is_empty or poly.area < 20.0:
            continue
        wood_polys.append(poly)
    remaining_budget = TREE_MAX - len(osm_trees)
    target_wood = min(WOOD_TARGET, max(0, remaining_budget))
    usable = []
    for poly in wood_polys:
        inner = poly.buffer(-1.2)
        if inner.is_empty or inner.area < 15.0:
            inner = poly.buffer(-0.4)
        if inner.is_empty or inner.area < 8.0:
            continue
        if not inner.is_valid:
            inner = inner.buffer(0)
        if inner.geom_type == "MultiPolygon":
            inner = max(inner.geoms, key=lambda g: g.area)
        if inner.geom_type != "Polygon" or inner.is_empty:
            continue
        if not bbox_poly.intersects(poly):
            continue
        usable.append((poly, inner, inner.area))
    total_area = sum(a for _, _, a in usable)
    quotas: list[int] = []
    if usable and target_wood > 0:
        raw = [max(1.0, target_wood * a / total_area) if a >= 80.0 else target_wood * a / total_area for _, _, a in usable]
        base = [int(math.floor(v)) for v in raw]
        rem = target_wood - sum(base)
        order = sorted(range(len(usable)), key=lambda i: (-(raw[i] - base[i]), -usable[i][2], i))
        for i in order:
            if rem <= 0:
                break
            base[i] += 1
            rem -= 1
        while sum(base) > target_wood:
            idx = max(range(len(base)), key=lambda i: (base[i], -usable[i][2]))
            if base[idx] <= 0:
                break
            base[idx] -= 1
        quotas = base
    scatter_rng = random.Random(SEED + 41)
    for (poly, inner, area), quota in zip(usable, quotas):
        if quota <= 0:
            continue
        prep_inner = prep(inner)
        minx, miny, maxx, maxy = inner.bounds
        min_dist = 7.0 if area < 20000.0 else 9.0
        placed: list[Point] = []
        attempts = 0
        max_attempts = max(quota * 30, 40)
        while len(placed) < quota and attempts < max_attempts and len(osm_trees) < TREE_MAX:
            attempts += 1
            x = scatter_rng.uniform(minx, maxx)
            y = scatter_rng.uniform(miny, maxy)
            pt = Point(x, y)
            if not prep_inner.contains(pt):
                continue
            if any(pt.distance(q) < min_dist for q in placed):
                continue
            lon, lat = to_lonlat(x, y)
            if not inside_bbox_lonlat(lon, lat):
                continue
            if tree_excluded(pt, lon, lat):
                continue
            rounded = Point(to_local(round(lon, 6), round(lat, 6)))
            if not poly.contains(rounded):
                continue
            crown = round(4.6 + scatter_rng.random() * 3.4, 1)
            osm_trees.append({"lng": round(lon, 6), "lat": round(lat, 6), "crown": crown, "height": None, "species": 0, "source": "wood", "elev": None, "osm_id": None})
            placed.append(pt)
            tree_counts["wood"] += 1

    # ---------- Off the asphalt (OSM trees) ----------
    clear = Clearance()
    spots = [clear.nearest_free(t["lng"], t["lat"], 2.5) for t in osm_trees]
    spots = [
        p if p is None or p == (t["lng"], t["lat"]) or not on_road(Point(to_local(*p))) else None
        for t, p in zip(osm_trees, spots)
    ]
    tree_moved = sum(1 for t, p in zip(osm_trees, spots) if p and p != (t["lng"], t["lat"]))
    osm_trees = [
        {**t, "lng": round(p[0], 6), "lat": round(p[1], 6)}
        for t, p in zip(osm_trees, spots) if p
    ]
    print(f"OSM trees moved off walls/asphalt: {tree_moved}, dropped: {sum(p is None for p in spots)}")
    print("OSM trees:", dict(Counter(t["source"] for t in osm_trees)), "total", len(osm_trees), "dropped:", dict(tree_dropped))

    # ---------- Measured canopy trees (INEGI) ----------
    with gzip.open(copas_path, "rt", encoding="utf-8") as fh:
        copas = json.load(fh)
    measured = []
    for lon, lat, h, c, elev in copas.get("trees", []):
        if not (BBOX[0] + 1e-5 <= lon <= BBOX[2] - 1e-5 and BBOX[1] + 1e-5 <= lat <= BBOX[3] - 1e-5):
            continue
        if on_road(Point(to_local(lon, lat))):
            continue
        measured.append({
            "lng": float(lon), "lat": float(lat), "height": float(h), "crown": float(c),
            "species": 0, "source": "copa", "elev": float(elev), "osm_id": None,
        })
    print("measured trees:", len(measured), "canopy stats:", copas.get("stats", {}).get("canopy_ha"))
    used = [False] * len(measured)
    cell_size = 20.0
    grid_cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    meas_local: list[tuple[float, float]] = []
    for idx, t in enumerate(measured):
        x, y = to_local(t["lng"], t["lat"])
        meas_local.append((x, y))
        grid_cells[(int(math.floor(x / cell_size)), int(math.floor(y / cell_size)))].append(idx)

    def match_measured(lon: float, lat: float) -> int | None:
        x, y = to_local(lon, lat)
        gx, gy = int(math.floor(x / cell_size)), int(math.floor(y / cell_size))
        best = None
        best_d = 1e9
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for idx in grid_cells.get((gx + dx, gy + dy), ()):
                    if used[idx]:
                        continue
                    mx, my = meas_local[idx]
                    d = math.hypot(mx - x, my - y)
                    if d > 6.0:
                        continue
                    lim = max(2.5, min(6.0, 0.45 * measured[idx]["crown"]))
                    if d <= lim and d < best_d:
                        best = idx
                        best_d = d
        if best is not None:
            used[best] = True
        return best

    # Plaza trees (OSM surveyed) take measured height/crown where they coincide.
    plaza_overrides: dict[str, list] = {}
    plaza_matched: dict[int, int] = {}
    for pi, ptree in enumerate(plaza_trees_raw):
        mi = match_measured(ptree["lng"], ptree["lat"])
        plaza_matched[pi] = mi  # -1 if none
        if mi is not None:
            ptree["height"] = measured[mi]["height"]
            ptree["crown"] = measured[mi]["crown"]
            ptree["elev"] = measured[mi]["elev"]

    # OSM city trees coinciding with a measured canopy take its height and crown.
    osm_matched = 0
    for t in osm_trees:
        mi = match_measured(t["lng"], t["lat"])
        if mi is not None:
            t["height"] = measured[mi]["height"]
            t["crown"] = measured[mi]["crown"]
            t["elev"] = measured[mi]["elev"]
            osm_matched += 1
    print("OSM trees matched to measured crowns:", osm_matched)

    # Measured trees still free; drop those within 2 m of a surveyed plaza tree.
    plaza_local = [to_local(t["lng"], t["lat"]) for t in plaza_trees_raw]
    remaining_measured = []
    for idx, t in enumerate(measured):
        if used[idx]:
            continue
        x, y = meas_local[idx]
        if any(math.hypot(x - px, y - py) < PLAZA_EXCLUDE_M for px, py in plaza_local):
            continue
        remaining_measured.append(t)

    places = load_places()
    # Species for plaza trees (recreation by place/size), then overrides.
    assign_species(plaza_trees_raw, places)
    for pi, ptree in enumerate(plaza_trees_raw):
        mi = plaza_matched[pi]
        if mi is not None:
            plaza_overrides[str(ptree["osm_id"])] = [
                measured[mi]["height"], measured[mi]["crown"], int(plaza_trees_raw[pi]["species"]),
            ]
        else:
            plaza_overrides[str(ptree["osm_id"])] = [None, None, int(plaza_trees_raw[pi]["species"])]

    all_city_trees = []
    margin_dropped: Counter = Counter()
    origin = CIUDAD["origenes"]["plaza"]
    for t in osm_trees + remaining_measured:
        if not (BBOX[0] + 1e-5 <= t["lng"] <= BBOX[2] - 1e-5 and BBOX[1] + 1e-5 <= t["lat"] <= BBOX[3] - 1e-5):
            margin_dropped["bbox"] += 1
            continue
        pt = Point(to_local(t["lng"], t["lat"]))
        if len(building_tree.query(pt.buffer(1.0), predicate="intersects")) > 0:
            margin_dropped["building"] += 1
            continue
        if on_road_margin(pt, 0.55):
            margin_dropped["road"] += 1
            continue
        qlon, qlat = quantized_lonlat(t["lng"], t["lat"], origin)
        if not clear.free(qlon, qlat, wall_m=0.0, kerb_m=-1.0) or not clear.free(qlon, qlat, wall_m=-1.0, kerb_m=0.0):
            margin_dropped["quant_placement"] += 1
            continue
        all_city_trees.append(t)
    if margin_dropped:
        print("trees dropped for quantization margin:", dict(margin_dropped))
    all_city_trees, sep_dropped = separate_large_trees(all_city_trees, origin)
    print("large trees dropped by 0.45 crown separation:", sep_dropped)
    assign_species(all_city_trees, places)

    ex_geoms, ex_tree = load_local_exclusion_geoms(pitch_exclusion_polys)
    garden_ll = places.get("etnobotanico")
    garden_plants = []
    if garden_ll is not None:
        garden_plants = generate_garden_plants(
            garden_ll, all_city_trees, roads, buildings, building_tree, clear, origin,
            in_hit_ll, on_road_margin, ex_geoms, ex_tree,
        )
        all_city_trees.extend(garden_plants)

    raw_shrubs = copas.get("shrubs", [])
    shrubs, shrub_stats = filter_shrubs(raw_shrubs, all_city_trees, origin, clear, in_hit_ll, on_road_margin, ex_tree, BBOX)
    print("shrubs:", len(shrubs), json.dumps(shrub_stats, ensure_ascii=False))

    # Evita encimarse (<0.5 m) con mobiliario, parque y canchas.
    furn_pts = load_furniture_local_points()
    if furn_pts:
        fcell = 2.0
        fgrid: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
        for flon, flat in furn_pts:
            fx, fy = to_local(flon, flat)
            fgrid[(int(math.floor(fx / fcell)), int(math.floor(fy / fcell)))].append((fx, fy))

        def near_furniture(lon: float, lat: float) -> bool:
            qlon, qlat = quantized_lonlat(lon, lat, origin)
            x, y = to_local(qlon, qlat)
            gx = int(math.floor(x / fcell)); gy = int(math.floor(y / fcell))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for ox, oy in fgrid.get((gx + dx, gy + dy), ()):
                        if (x - ox) ** 2 + (y - oy) ** 2 < 0.55 ** 2:
                            return True
            return False

        before_t = len(all_city_trees)
        all_city_trees = [t for t in all_city_trees if not near_furniture(float(t["lng"]), float(t["lat"]))]
        dropped_t = before_t - len(all_city_trees)
        before_s = len(shrubs)
        shrubs = [sh for sh in shrubs if not near_furniture(float(sh["lng"]), float(sh["lat"]))]
        dropped_s = before_s - len(shrubs)
        if dropped_t or dropped_s:
            print(f"furniture overlap dropped: trees/plants={dropped_t}, shrubs={dropped_s}")

    # Magueyes recreados de las jardineras del atrio de Santo Domingo (después del filtro general de mobiliario).
    jardinera_plants = generate_atrio_jardinera_plants(
        all_city_trees, shrubs, furn_pts, clear, origin, in_hit_ll, on_road_margin, ex_tree,
        building_tree, near_plaza,
    )
    all_city_trees.extend(jardinera_plants)

    relocate_river_trees_and_shrubs(
        all_city_trees, shrubs, clear, origin, ex_tree, in_hit_ll, on_road_margin, near_plaza, building_tree,
    )

    zone_stats = write_tree_zones(all_city_trees, shrubs, origin, plaza_overrides)
    print("tree zones:", json.dumps(zone_stats, ensure_ascii=False))

    # Suelo de tierra clara del Jardín Etnobotánico (way 42373046).
    if garden_ll is not None:
        garden_local = Polygon([to_local(lon, lat) for lon, lat in garden_ll.exterior.coords])
        if not garden_local.is_valid:
            garden_local = garden_local.buffer(0)
        try:
            garden_local = garden_local.simplify(0.5, preserve_topology=True)
        except Exception:
            pass
        if garden_local.geom_type == "MultiPolygon":
            garden_local = max(garden_local.geoms, key=lambda g: g.area)
        if garden_local.geom_type == "Polygon" and not garden_local.is_empty:
            soil_feat = polygon_to_feature(garden_local, {"kind": "garden_soil", "osm_id": 42373046})
            if soil_feat is not None:
                features.append(soil_feat)
                counts["garden_soil"] += 1

    # ---------- Write green geojson ----------
    tree_counts = Counter(t["source"] for t in all_city_trees)
    shrub_counts_sp = Counter(sh["species"] for sh in shrubs)
    green_meta_counts = {
        "grass": counts.get("grass", 0),
        "garden": counts.get("garden", 0),
        "garden_soil": counts.get("garden_soil", 0),
        "woods": counts.get("woods", 0),
        "scrub": counts.get("scrub", 0),
        "pitch": counts.get("pitch", 0),
        "cemetery": counts.get("cemetery", 0),
        "green_total": len(features),
        "trees_total": len(all_city_trees),
        "trees_node": tree_counts.get("node", 0),
        "trees_row": tree_counts.get("row", 0),
        "trees_wood": tree_counts.get("wood", 0),
        "trees_copa": tree_counts.get("copa", 0),
        "trees_recreacion": tree_counts.get("recreacion", 0),
        "shrubs_total": len(shrubs),
        "shrubs_arbusto_seco": shrub_counts_sp.get(SHRUB_SPECIES_BASE, 0),
        "shrubs_huizache": shrub_counts_sp.get(SHRUB_SPECIES_BASE + 1, 0),
        "shrubs_cazahuate": shrub_counts_sp.get(SHRUB_SPECIES_BASE + 2, 0),
        "vegetation_total": len(all_city_trees) + len(shrubs),
        "trees_measured": len(measured),
        "trees_measured_dropped_duplicate": len(measured) - len(remaining_measured),
        "trees_large_separation_dropped": sep_dropped,
        "shrub_zone_ha": copas.get("stats", {}).get("shrub_zone_ha"),
        "shrubs_measured_extract": copas.get("stats", {}).get("shrub_extract"),
        "canopy_polys_by_zoom": copas.get("stats", {}).get("canopy_polys_by_zoom", {}),
        "canopy_ha": copas.get("stats", {}).get("canopy_ha"),
    }
    collection = {
        "type": "FeatureCollection",
        "name": f"{CIUDAD['nombre']} · Áreas verdes OSM",
        "attribution": ATTRIBUTION,
        "license": "ODbL-1.0",
        "metadata": {
            "source": ATTRIBUTION,
            "timestamp_osm_base": osm.get("osm3s", {}).get("timestamp_osm_base", BASE_TIMESTAMP),
            "counts": green_meta_counts,
            "dropped": dict(dropped),
            "note": (
                "Polígonos OSM natural=wood, leisure=garden, leisure=pitch, natural=scrub, "
                "grassland/grass/recreation_ground/golf_course/park y landuse=cemetery; "
                "simplificados 0.5 m y redondeados a 6 decimales. Duplicados del layer parks "
                "de city.pmtiles (cobertura >=85%) omitidos; pitches y cementerios conservados salvo pitches "
                "partidos por calles dibujadas en >=2 partes con la segunda >=10% del area. "
                "Árboles 3D: OSM + copas medidas INEGI; arbustos medidos en woods/scrub; "
                "especies y flores son recreación. Plantas del Jardín Etnobotánico: recreación "
                "(source: recreacion) dentro del polígono OSM; suelo garden_soil = tierra clara. "
                "Parques leisure=park de >5 ha con pendiente media >8° (DEM z13) se clasifican como scrub (ladera seca)."
            ),
        },
        "features": features,
    }
    OUT_GEOJSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_GEOJSON.write_text(
        json.dumps(collection, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    with open(OUT_GEOJSON, "rb") as fh:
        gz_size = len(gzip.compress(fh.read(), 9))
    print(f"wrote {OUT_GEOJSON.relative_to(ROOT)} gzip={gz_size}B ({gz_size/1024:.1f} KiB)")

    tex = build_textures(TEX_DIR)
    print("wrote textures:", ", ".join(tex))
    print("counts:", json.dumps(green_meta_counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
