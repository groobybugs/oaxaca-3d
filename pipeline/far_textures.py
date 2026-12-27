#!/usr/bin/env python3
"""Genera texturas lejanas 64x64 de muros y techos de Oaxaca (recreación de modelado).

Mismo número, orden, índice y tamaño que el atlas base: 8 muros y 4 techos, 64x64 px,
sin dependencias nuevas. La base de cada muro es el color del muro
de su fachada cercana (src/finishes.ts, tabla NEAR_WALLS_BY_FAR en src/districtGeometry.ts).
"""

from __future__ import annotations

import math
import os
import random

from PIL import Image, ImageDraw

SIZE = 64
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "textures")

# Orden fijo alineado con FAR_WALL_IMAGE_IDS de src/farFacades.ts:
# ivory (blanco cal), sand (ocre), terracotta (rojo óxido/ladrillo), pink (rosado),
# yellow (amarillo oro), blue (azul añil), sage (verde olivo), block (block aparente).
WALLS = [
    {
        "file": "far_wall_ivory.png",
        "base": (232, 226, 212),
        "trim": (127, 139, 122),
        "kind": "cal",
        "quoins": True,
        "balcony": False,
        "windows": (10, 16, 4),
        "seed": 1,
    },
    {
        "file": "far_wall_sand.png",
        "base": (221, 193, 139),
        "trim": (127, 139, 122),
        "kind": "cal",
        "quoins": False,
        "balcony": False,
        "windows": (10, 16, 4),
        "seed": 2,
    },
    {
        "file": "far_wall_terracotta.png",
        "base": (197, 145, 123),
        "trim": (230, 221, 204),
        "kind": "cal",
        "quoins": False,
        "balcony": True,
        "windows": (10, 13, 4),
        "seed": 3,
    },
    {
        "file": "far_wall_pink.png",
        "base": (229, 183, 169),
        "trim": (127, 139, 122),
        "kind": "cal",
        "quoins": True,
        "balcony": False,
        "windows": (10, 13, 6),
        "seed": 4,
    },
    {
        "file": "far_wall_yellow.png",
        "base": (221, 198, 138),
        "trim": (127, 139, 122),
        "kind": "cal",
        "quoins": False,
        "balcony": True,
        "windows": (10, 13, 4),
        "seed": 5,
    },
    {
        "file": "far_wall_blue.png",
        "base": (152, 184, 209),
        "trim": (233, 225, 209),
        "kind": "cal",
        "quoins": False,
        "balcony": True,
        "windows": (10, 13, 4),
        "seed": 6,
    },
    {
        "file": "far_wall_sage.png",
        "base": (178, 190, 139),
        "trim": (233, 225, 209),
        "kind": "cal",
        "quoins": False,
        "balcony": False,
        "windows": (9, 12, 4),
        "seed": 7,
    },
    {
        "file": "far_wall_block.png",
        "base": (190, 189, 178),
        "trim": (218, 212, 198),
        "kind": "block",
        "quoins": False,
        "balcony": True,
        "windows": (10, 13, 4),
        "seed": 8,
    },
]

# Orden fijo alineado con FAR_ROOF_IMAGE_IDS: concrete, waterproofing (rojo), zinc, membrane.
ROOFS = [
    ("far_roof_concrete.png", (207, 198, 184), "concrete", 20),
    ("far_roof_waterproofing.png", (176, 114, 91), "waterproofing", 21),
    ("far_roof_zinc.png", (183, 190, 190), "zinc", 22),
    ("far_roof_membrane.png", (199, 191, 176), "membrane", 23),
]


def clamp(v: int) -> int:
    return 0 if v < 0 else 255 if v > 255 else v


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def shade(color: tuple[int, int, int], amt: int) -> tuple[int, int, int]:
    return tuple(clamp(c + amt) for c in color)


def textured_base(color: tuple[int, int, int], rng: random.Random, amount: int = 3) -> Image.Image:
    img = Image.new("RGB", (SIZE, SIZE), color)
    px = img.load()
    for y in range(SIZE):
        for x in range(SIZE):
            d = rng.randint(-amount, amount)
            px[x, y] = (clamp(color[0] + d), clamp(color[1] + d), clamp(color[2] + d))
    return img


def draw_window(
    img: Image.Image,
    wall: tuple[int, int, int],
    trim: tuple[int, int, int],
    x0: int,
    y0: int,
    w: int,
    h: int,
) -> None:
    draw = ImageDraw.Draw(img)
    glass = mix(wall, (96, 112, 122), 0.42)
    dark = mix(trim, (102, 110, 102), 0.35)
    light = mix(trim, (245, 242, 228), 0.34)
    # Marco de piedra de 2 px con luz arriba-izquierda y sombra abajo-derecha.
    draw.rectangle([x0 - 2, y0 - 2, x0 + w + 1, y0 + h + 1], fill=trim)
    draw.line([(x0 - 2, y0 - 2), (x0 + w + 1, y0 - 2)], fill=light, width=1)
    draw.line([(x0 - 2, y0 - 2), (x0 - 2, y0 + h + 1)], fill=light, width=1)
    draw.line([(x0 - 2, y0 + h + 1), (x0 + w + 1, y0 + h + 1)], fill=dark, width=1)
    draw.line([(x0 + w + 1, y0 - 2), (x0 + w + 1, y0 + h + 1)], fill=dark, width=1)
    # Alfeizar de piedra.
    draw.rectangle([x0 - 3, y0 + h + 2, x0 + w + 2, y0 + h + 2], fill=mix(trim, wall, 0.28))
    # Vanos de bajo contraste (vidrio al 42 % hacia el muro) y reja verde oscuro suave.
    draw.rectangle([x0, y0, x0 + w - 1, y0 + h - 1], fill=glass)
    draw.line([(x0, y0), (x0 + w - 1, y0)], fill=mix(glass, (190, 198, 190), 0.28), width=1)
    draw.line([(x0 + 2, y0 + 2), (x0 + w - 3, y0 + h // 2)], fill=mix(glass, (184, 192, 184), 0.20), width=1)
    iron = mix(wall, (92, 102, 96), 0.36)
    mid = x0 + w // 2
    draw.line([(mid, y0), (mid, y0 + h - 1)], fill=iron, width=1)
    draw.line([(x0, y0 + h // 2), (x0 + w - 1, y0 + h // 2)], fill=iron, width=1)
    if w >= 10:
        draw.line([(x0 + 2, y0), (x0 + 2, y0 + h - 1)], fill=iron, width=1)
        draw.line([(x0 + w - 3, y0), (x0 + w - 3, y0 + h - 1)], fill=iron, width=1)


def draw_balcony_window(
    img: Image.Image,
    wall: tuple[int, int, int],
    trim: tuple[int, int, int],
    x0: int,
    y0: int,
    w: int,
    h: int,
) -> None:
    """Puerta ventana alta con balcón de herrería, sin contrastes fuertes."""
    draw_window(img, wall, trim, x0, y0, w, h)
    draw = ImageDraw.Draw(img)
    iron = mix(wall, (100, 108, 100), 0.34)
    top = y0 + h // 2
    bottom = min(SIZE - 1, y0 + h + 3)
    left, right = x0 - 2, x0 + w + 1
    draw.line([(left, top), (right, top)], fill=iron, width=1)
    draw.line([(left, bottom), (right, bottom)], fill=iron, width=1)
    for px in range(left, right + 1, 2):
        draw.line([(px, top), (px, bottom)], fill=iron, width=1)


def draw_quoins(img: Image.Image, trim: tuple[int, int, int]) -> None:
    draw = ImageDraw.Draw(img)
    for i, y in enumerate(range(2, SIZE - 3, 6)):
        w = 4 if i % 2 == 0 else 2
        top = shade(trim, 14)
        bottom = shade(trim, -14)
        joint = shade(trim, -22)
        for x in (0, SIZE - w):
            draw.rectangle([x, y, x + w - 1, y + 5], fill=top)
            draw.line([(x, y), (x + w - 1, y)], fill=mix(trim, (245, 242, 228), 0.3), width=1)
            draw.line([(x, y + 5), (x + w - 1, y + 5)], fill=joint, width=1)
            draw.line([(x + w - 1, y), (x + w - 1, y + 5)], fill=bottom, width=1)


def draw_block_joints(img: Image.Image, base: tuple[int, int, int]) -> None:
    draw = ImageDraw.Draw(img)
    mortar = mix(base, (104, 102, 94), 0.28)
    highlight = mix(base, (244, 242, 232), 0.22)
    for y in range(0, SIZE, 12):
        draw.line([(0, y), (SIZE - 1, y)], fill=mortar, width=1)
        draw.line([(0, (y + 1) % SIZE), (SIZE - 1, (y + 1) % SIZE)], fill=highlight, width=1)
        offset = 0 if (y // 12) % 2 == 0 else 16
        for x in range(offset, SIZE, 32):
            draw.line([(x, y), (x, min(SIZE - 1, y + 11))], fill=mortar, width=1)


def window_positions(w: int, h: int, count: int, balcony: bool) -> list[tuple[int, int]]:
    cols = [10, SIZE - 10 - w]
    if count == 6 and not balcony:
        rows = [4, 23, 42]
    elif balcony:
        rows = [4, 21]
    else:
        rows = [10, 36]
    positions: list[tuple[int, int]] = []
    for y in rows:
        for x in cols:
            positions.append((x, y))
            if len(positions) == count:
                return positions
    return positions


def wall_image(entry: dict) -> Image.Image:
    base: tuple[int, int, int] = entry["base"]
    trim: tuple[int, int, int] = entry["trim"]
    rng = random.Random(entry["seed"])
    img = textured_base(base, rng, amount=4)
    if entry["kind"] == "block":
        draw_block_joints(img, base)
    if entry["quoins"]:
        draw_quoins(img, trim)
    w, h, count = entry["windows"]
    for x0, y0 in window_positions(w, h, count, entry["balcony"]):
        draw_window(img, base, trim, x0, y0, w, h)
    if entry["balcony"]:
        draw_balcony_window(img, base, trim, 24, 38, 16, 21)
    return img.quantize(colors=64, method=Image.Quantize.MEDIANCUT)


def make_wall(entry: dict) -> None:
    img = wall_image(entry)
    img.save(os.path.join(OUT_DIR, entry["file"]), format="PNG", optimize=True)


def roof_image(base: tuple[int, int, int], kind: str, seed: int) -> Image.Image:
    rng = random.Random(seed)
    if kind == "concrete":
        img = textured_base(base, rng, amount=5)
        draw = ImageDraw.Draw(img)
        for _ in range(90):
            x, y = rng.randrange(SIZE), rng.randrange(SIZE)
            v = rng.choice((-9, -6, 6, 8))
            draw.point((x, y), fill=shape(base, v))
        seam = mix(base, (124, 120, 112), 0.20)
        draw.line([(0, 0), (SIZE - 1, 0)], fill=seam, width=1)
        draw.line([(0, 0), (0, SIZE - 1)], fill=seam, width=1)
    elif kind == "waterproofing":
        img = textured_base(base, rng, amount=4)
        draw = ImageDraw.Draw(img)
        band_hi = mix(base, (236, 188, 168), 0.18)
        band_lo = mix(base, (96, 48, 38), 0.16)
        for y in (0, 32):
            draw.line([(0, y), (SIZE - 1, y)], fill=band_hi, width=1)
            draw.line([(0, (y + 1) % SIZE), (SIZE - 1, (y + 1) % SIZE)], fill=band_lo, width=1)
        for _ in range(14):
            x, y = rng.randrange(SIZE), rng.randrange(SIZE)
            draw.point((x, y), fill=shape(base, rng.choice((-10, -7, 7, 9))))
    elif kind == "zinc":
        img = Image.new("RGB", (SIZE, SIZE))
        px = img.load()
        for y in range(SIZE):
            for x in range(SIZE):
                wave = math.sin(2.0 * math.pi * x / 8.0)
                d = int(round(wave * 11)) + rng.randint(-2, 2)
                px[x, y] = (clamp(base[0] + d), clamp(base[1] + d), clamp(base[2] + d))
        draw = ImageDraw.Draw(img)
        seam = mix(base, (112, 120, 124), 0.24)
        draw.line([(0, 0), (SIZE - 1, 0)], fill=seam, width=1)
        for _ in range(10):
            x, y = rng.randrange(4, SIZE - 4), rng.randrange(4, SIZE - 4)
            draw.point((x, y), fill=mix(base, (160, 120, 94), 0.28))
    else:
        img = textured_base(base, rng, amount=3)
        draw = ImageDraw.Draw(img)
        seam = mix(base, (158, 152, 140), 0.18)
        for pos in (0, 32):
            draw.line([(pos, 0), (pos, SIZE - 1)], fill=seam, width=1)
            draw.line([(0, pos), (SIZE - 1, pos)], fill=seam, width=1)
    return img.quantize(colors=64, method=Image.Quantize.MEDIANCUT)


def shape(base: tuple[int, int, int], amt: int) -> tuple[int, int, int]:
    return (clamp(base[0] + amt), clamp(base[1] + amt), clamp(base[2] + amt))


def make_roof(file: str, base: tuple[int, int, int], kind: str, seed: int) -> None:
    img = roof_image(base, kind, seed)
    img.save(os.path.join(OUT_DIR, file), format="PNG", optimize=True)


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for entry in WALLS:
        make_wall(entry)
    for file, base, kind, seed in ROOFS:
        make_roof(file, base, kind, seed)
    files = [entry["file"] for entry in WALLS] + [r[0] for r in ROOFS]
    total = sum(os.path.getsize(os.path.join(OUT_DIR, f)) for f in files)
    print(f"wrote {len(files)} textures, total {total} bytes -> {OUT_DIR}")


if __name__ == "__main__":
    main()
