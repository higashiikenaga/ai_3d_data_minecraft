"""Isometric rendering of a block grid (for humans and for VLM comparison)."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

_SHADE = {"top": 1.0, "left": 0.78, "right": 0.6}


def render_isometric(block_ids: np.ndarray, palette_rgb: np.ndarray, path: str | None = None,
                     size: int = 512, background=(235, 238, 242), view: int = 0) -> Image.Image:
    """Draw exposed block faces with the painter's algorithm.

    view: 0-3 rotates the camera 90° around the build (0 = looking from south-east).
    """
    ids = np.rot90(block_ids, k=view, axes=(0, 2))
    occ = ids >= 0
    X, Y, Z = occ.shape
    pad = np.pad(occ, 1)
    top = occ & ~pad[1:-1, 2:, 1:-1]          # y+1 free
    left = occ & ~pad[1:-1, 1:-1, 2:]         # z+1 free (south face)
    right = occ & ~pad[2:, 1:-1, 1:-1]        # x+1 free (east face)
    visible = top | left | right

    span = X + Z
    tile = max(2.0, min(size * 0.9 / (span * 0.866 + 1e-9), size * 0.9 / (span * 0.5 + Y + 1e-9)))
    img = Image.new("RGB", (size, size), background)
    draw = ImageDraw.Draw(img)

    def proj(x, y, z):
        u = (x - z) * 0.866 * tile
        v = (x + z) * 0.5 * tile - y * tile
        return u, v

    corners = [proj(x, y, z) for x in (0, X) for y in (0, Y) for z in (0, Z)]
    us, vs = zip(*corners)
    ox = (size - (max(us) - min(us))) / 2 - min(us)
    oy = (size - (max(vs) - min(vs))) / 2 - min(vs)

    def p(x, y, z):
        u, v = proj(x, y, z)
        return (u + ox, v + oy)

    xs, ys, zs = np.nonzero(visible)
    order = np.argsort(xs + zs + ys, kind="stable")
    for i in order:
        x, y, z = int(xs[i]), int(ys[i]), int(zs[i])
        base = palette_rgb[ids[x, y, z]].astype(float)
        if top[x, y, z]:
            draw.polygon([p(x, y + 1, z), p(x + 1, y + 1, z), p(x + 1, y + 1, z + 1), p(x, y + 1, z + 1)],
                         fill=tuple(int(c * _SHADE["top"]) for c in base))
        if left[x, y, z]:
            draw.polygon([p(x, y, z + 1), p(x + 1, y, z + 1), p(x + 1, y + 1, z + 1), p(x, y + 1, z + 1)],
                         fill=tuple(int(c * _SHADE["left"]) for c in base))
        if right[x, y, z]:
            draw.polygon([p(x + 1, y, z), p(x + 1, y, z + 1), p(x + 1, y + 1, z + 1), p(x + 1, y + 1, z)],
                         fill=tuple(int(c * _SHADE["right"]) for c in base))
    if path:
        img.save(path)
    return img
