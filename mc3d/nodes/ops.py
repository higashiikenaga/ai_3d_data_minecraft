"""Node operations. Each takes (ctx, node) and returns a Shape.

Coordinates: +x east, +y up, +z south (Minecraft). Sizes are in blocks.
"""

from __future__ import annotations

from typing import Callable

from .shape import AIR, Shape, block_id, set_props

OPS: dict[str, Callable] = {}

FACES = ("north", "south", "east", "west")


def op(name: str):
    def deco(fn):
        OPS[name] = fn
        return fn
    return deco


def _faces(ctx, node, key="faces", default=FACES) -> list[str]:
    value = node.get(key, list(default))
    if isinstance(value, str):
        value = list(FACES) if value == "all" else [value]
    bad = [f for f in value if f not in FACES]
    if bad:
        raise ctx.error(f"'{key}' must be from {', '.join(FACES)} or \"all\", got {bad}")
    return value


# ---------------------------------------------------------------- primitives

@op("box")
def box(ctx, node) -> Shape:
    """Cuboid. size=[w,h,d], at=min corner. hollow: walls only (floor/ceiling flags)."""
    w, h, d = ctx.vec(node, "size")
    x0, y0, z0 = ctx.vec(node, "at", [0, 0, 0])
    if min(w, h, d) <= 0:
        return Shape()
    block = ctx.block(node)
    hollow = ctx.flag(node, "hollow")
    floor = ctx.flag(node, "floor", True)
    ceiling = ctx.flag(node, "ceiling", True)
    out = {}
    for x in range(w):
        for y in range(h):
            for z in range(d):
                if hollow:
                    side = x in (0, w - 1) or z in (0, d - 1)
                    if not (side or (y == 0 and floor) or (y == h - 1 and ceiling)):
                        continue
                out[(x0 + x, y0 + y, z0 + z)] = block
    return Shape(out)


@op("cylinder")
def cylinder(ctx, node) -> Shape:
    """Vertical cylinder. at=[cx, y, cz] (center of the base), radius, height."""
    cx, y0, cz = ctx.vec(node, "at", [0, 0, 0])
    r = ctx.num(node, "radius")
    h = ctx.int(node, "height")
    block = ctx.block(node)
    hollow = ctx.flag(node, "hollow")
    thick = ctx.num(node, "thickness", 1)
    ri = int(r) + 1
    out = {}
    for dx in range(-ri, ri + 1):
        for dz in range(-ri, ri + 1):
            dist = (dx * dx + dz * dz) ** 0.5
            if dist > r + 0.5 or (hollow and dist <= r + 0.5 - thick):
                continue
            for y in range(h):
                out[(cx + dx, y0 + y, cz + dz)] = block
    return Shape(out)


@op("sphere")
def sphere(ctx, node) -> Shape:
    """Sphere at center, radius. part: "full" | "top" (dome) | "bottom"."""
    cx, cy, cz = ctx.vec(node, "at", [0, 0, 0])
    r = ctx.num(node, "radius")
    block = ctx.block(node)
    hollow = ctx.flag(node, "hollow")
    thick = ctx.num(node, "thickness", 1)
    part = node.get("part", "full")
    if part not in ("full", "top", "bottom"):
        raise ctx.error("'part' must be full, top or bottom")
    ri = int(r) + 1
    out = {}
    for dx in range(-ri, ri + 1):
        for dy in range(-ri, ri + 1):
            if (part == "top" and dy < 0) or (part == "bottom" and dy > 0):
                continue
            for dz in range(-ri, ri + 1):
                dist = (dx * dx + dy * dy + dz * dz) ** 0.5
                if dist > r + 0.5 or (hollow and dist <= r + 0.5 - thick):
                    continue
                out[(cx + dx, cy + dy, cz + dz)] = block
    return Shape(out)


@op("line")
def line(ctx, node) -> Shape:
    """Straight line of blocks from -> to (inclusive)."""
    a = ctx.vec(node, "from")
    b = ctx.vec(node, "to")
    block = ctx.block(node)
    steps = max(abs(b[i] - a[i]) for i in range(3))
    out = {}
    for s in range(steps + 1):
        t = s / steps if steps else 0
        out[tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))] = block
    return Shape(out)


# ---------------------------------------------------------------- transforms

@op("translate")
def translate(ctx, node) -> Shape:
    dx, dy, dz = ctx.vec(node, "by")
    return ctx.shape(node, "of").translated(dx, dy, dz)


@op("rotate")
def rotate(ctx, node) -> Shape:
    """Rotate around the vertical axis by turns*90° clockwise (stairs/doors rotate too)."""
    shape = ctx.shape(node, "of")
    turns = ctx.int(node, "turns", 1)
    if "center" in node:
        cx, cz = (ctx.value(v, "center") for v in node["center"])
    else:
        b = shape.bounds()
        if b is None:
            return Shape()
        cx, cz = (b[0][0] + b[1][0]) / 2, (b[0][2] + b[1][2]) / 2
    return shape.rotated(turns, (cx, cz))


@op("mirror")
def mirror(ctx, node) -> Shape:
    """Mirror across a plane on axis x|y|z. keep=true unions with the original."""
    shape = ctx.shape(node, "of")
    axis = node.get("axis", "x")
    if axis not in ("x", "y", "z"):
        raise ctx.error("'axis' must be x, y or z")
    b = shape.bounds()
    if b is None:
        return Shape()
    i = "xyz".index(axis)
    plane = ctx.num(node, "plane", b[1][i] + 0.5)
    mirrored = shape.mirrored(axis, plane)
    return shape.union(mirrored) if ctx.flag(node, "keep", True) else mirrored


@op("array")
def array(ctx, node) -> Shape:
    """Repeat `of` count times, offset by step each time. Inline children see index i."""
    count = ctx.int(node, "count")
    dx, dy, dz = ctx.vec(node, "step")
    child = node.get("of")
    out = Shape()
    had_i = "i" in ctx.names
    old_i = ctx.names.get("i")
    try:
        for i in range(count):
            ctx.names["i"] = i
            piece = ctx.resolve(child, "of")
            out = out.union(piece.translated(dx * i, dy * i, dz * i))
    finally:
        if had_i:
            ctx.names["i"] = old_i
        else:
            ctx.names.pop("i", None)
    return out


# ---------------------------------------------------------------- booleans

@op("union")
def union(ctx, node) -> Shape:
    """Combine inputs; later inputs overwrite earlier ones. Air blocks carve."""
    out = Shape()
    for s in ctx.shapes_of(node, "inputs"):
        out = out.union(s)
    return out


@op("cut")
def cut(ctx, node) -> Shape:
    """Remove every position of `shape` from `from`."""
    base = ctx.shape(node, "from")
    hole = ctx.shape(node, "shape")
    return Shape({p: b for p, b in base.blocks.items() if p not in hole.blocks})


@op("intersect")
def intersect(ctx, node) -> Shape:
    """Keep blocks of the first input that lie inside every other input."""
    first, *others = ctx.shapes_of(node, "inputs")
    return Shape({p: b for p, b in first.blocks.items()
                  if all(p in o.blocks for o in others)})


@op("replace")
def replace(ctx, node) -> Shape:
    """Swap block types: from="*" replaces everything."""
    shape = ctx.shape(node, "of")
    src = node.get("from", "*")
    to = ctx.block(node, "to")
    src_id = None if src == "*" else block_id(src).split("[")[0]
    return Shape({p: (to if src_id is None or b.split("[")[0] == src_id else b)
                  for p, b in shape.blocks.items()})


# ---------------------------------------------------------------- minecraft parts

def _footprint(ctx, node):
    """Footprint (x0, z0, x1, z1) and base y from `on`, or from at + size=[w, d]."""
    if "on" in node:
        (x0, y0, z0), (x1, y1, z1) = ctx.bounds(node)
        base = y1 + 1
    else:
        x0, base, z0 = ctx.vec(node, "at")
        w, d = ctx.vec(node, "size", n=2)
        x1, z1 = x0 + w - 1, z0 + d - 1
    base = ctx.int(node, "y", base)
    return x0, z0, x1, z1, base


def _slab(stairs: str) -> str:
    base = stairs.split("[")[0]
    return base.replace("_stairs", "_slab") if base.endswith("_stairs") else base


@op("gable_roof")
def gable_roof(ctx, node) -> Shape:
    """Pitched roof of stairs with triangular gable walls.

    on: node to sit on (or at + size=[w, d]). axis: ridge direction x|z (default: longer side).
    block: stairs; ridge: block for the ridge row; gable: block for the end walls; overhang.
    """
    x0, z0, x1, z1, base = _footprint(ctx, node)
    stairs = ctx.block(node, "block", "oak_stairs").split("[")[0]
    ridge = ctx.block(node, "ridge", _slab(stairs))
    gable = node.get("gable")
    gable = block_id(gable) if gable else None
    ov = ctx.int(node, "overhang", 1)
    axis = node.get("axis") or ("x" if (x1 - x0) >= (z1 - z0) else "z")
    if axis not in ("x", "z"):
        raise ctx.error("'axis' must be x or z")

    # Work in (u = along ridge, v = across) and map back.
    if axis == "x":
        u0, u1, v0, v1 = x0, x1, z0, z1
        low_face, high_face = "south", "north"
        to_xyz = lambda u, y, v: (u, y, v)
    else:
        u0, u1, v0, v1 = z0, z1, x0, x1
        low_face, high_face = "east", "west"
        to_xyz = lambda u, y, v: (v, y, u)

    out = {}
    lo, hi = v0 - ov, v1 + ov
    k = 0
    while lo + k <= hi - k:
        y = base + k - (ov if ov > 0 else 0)
        a, b = lo + k, hi - k
        for u in range(u0 - ov, u1 + ov + 1):
            if a == b:
                out[to_xyz(u, y, a)] = ridge
            else:
                out[to_xyz(u, y, a)] = set_props(stairs, facing=low_face, half="bottom")
                out[to_xyz(u, y, b)] = set_props(stairs, facing=high_face, half="bottom")
        if gable:
            for u in (u0, u1):
                for v in range(max(a + 1, v0), min(b - 1, v1) + 1):
                    if y >= base:
                        out[to_xyz(u, y, v)] = gable
        k += 1
    return Shape(out)


@op("hip_roof")
def hip_roof(ctx, node) -> Shape:
    """Roof sloping on all four sides (stairs), topped with slabs."""
    x0, z0, x1, z1, base = _footprint(ctx, node)
    stairs = ctx.block(node, "block", "oak_stairs").split("[")[0]
    top = ctx.block(node, "ridge", _slab(stairs))
    ov = ctx.int(node, "overhang", 1)
    ax0, az0, ax1, az1 = x0 - ov, z0 - ov, x1 + ov, z1 + ov
    out = {}
    k = 0
    while ax0 + k <= ax1 - k and az0 + k <= az1 - k:
        y = base + k - (ov if ov > 0 else 0)
        a0, a1, b0, b1 = ax0 + k, ax1 - k, az0 + k, az1 - k
        if a0 == a1 or b0 == b1 or (a1 - a0 < 2 and b1 - b0 < 2):
            for x in range(a0, a1 + 1):
                for z in range(b0, b1 + 1):
                    out[(x, y, z)] = top
            break
        for x in range(a0, a1 + 1):
            out[(x, y, b0)] = set_props(stairs, facing="south", half="bottom")
            out[(x, y, b1)] = set_props(stairs, facing="north", half="bottom")
        for z in range(b0 + 1, b1):
            out[(a0, y, z)] = set_props(stairs, facing="east", half="bottom")
            out[(a1, y, z)] = set_props(stairs, facing="west", half="bottom")
        k += 1
    return Shape(out)


def _wall_cells(face, x0, z0, x1, z1):
    """Positions along a wall face (excluding corners) as (x, z) in order."""
    if face == "north":
        return [(x, z0) for x in range(x0 + 1, x1)]
    if face == "south":
        return [(x, z1) for x in range(x0 + 1, x1)]
    if face == "west":
        return [(x0, z) for z in range(z0 + 1, z1)]
    return [(x1, z) for z in range(z0 + 1, z1)]


@op("windows")
def windows(ctx, node) -> Shape:
    """Evenly spaced windows on the walls of `on` (put it after the walls in a union).

    width, height, sill (height above on's bottom), spacing (wall between windows),
    rows + row_height for several floors, faces, block (default glass).
    """
    (x0, y0, z0), (x1, y1, z1) = ctx.bounds(node)
    width = ctx.int(node, "width", 1)
    height = ctx.int(node, "height", 2)
    sill = ctx.int(node, "sill", 2)
    spacing = ctx.int(node, "spacing", 2)
    rows = ctx.int(node, "rows", 1)
    row_height = ctx.int(node, "row_height", height + 3)
    block = ctx.block(node, "block", "glass")
    out = {}
    for face in _faces(ctx, node):
        cells = _wall_cells(face, x0, z0, x1, z1)
        n = len(cells)
        count = max(0, (n - spacing) // (width + spacing))
        if count == 0:
            continue
        used = count * width + (count - 1) * spacing
        start = (n - used) // 2
        for c in range(count):
            for j in range(width):
                x, z = cells[start + c * (width + spacing) + j]
                for r in range(rows):
                    for dy in range(height):
                        y = y0 + sill + r * row_height + dy
                        if y < y1:
                            out[(x, y, z)] = block
    return Shape(out)


@op("door")
def door(ctx, node) -> Shape:
    """A door in the wall of `on`. face, offset (from the wall center), block (oak_door)."""
    (x0, y0, z0), (x1, y1, z1) = ctx.bounds(node)
    face = _faces(ctx, node, "face", ["south"])[0]
    offset = ctx.int(node, "offset", 0)
    y = ctx.int(node, "y", y0 + 1)
    name = ctx.block(node, "block", "oak_door").split("[")[0]
    cells = _wall_cells(face, x0, z0, x1, z1)
    if not cells:
        raise ctx.error("wall is too small for a door")
    i = min(max(len(cells) // 2 + offset, 0), len(cells) - 1)
    x, z = cells[i]
    props = dict(facing=face, hinge="left", open="false", powered="false")
    out = {(x, y, z): set_props(name, half="lower", **props),
           (x, y + 1, z): set_props(name, half="upper", **props)}
    return Shape(out)


@op("air")
def air(ctx, node) -> Shape:
    """Carving volume: size=[w,h,d] at=min corner. Put it later in a union to delete blocks."""
    w, h, d = ctx.vec(node, "size")
    x0, y0, z0 = ctx.vec(node, "at", [0, 0, 0])
    return Shape({(x0 + x, y0 + y, z0 + z): AIR
                  for x in range(w) for y in range(h) for z in range(d)})
