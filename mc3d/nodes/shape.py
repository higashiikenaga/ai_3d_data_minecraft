"""Sparse block shapes and block-state helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

AIR = "minecraft:air"
Coord = tuple[int, int, int]

_FACING_CW = {"north": "east", "east": "south", "south": "west", "west": "north"}
_MIRROR = {"x": {"east": "west", "west": "east"}, "z": {"north": "south", "south": "north"}}


def block_id(name: str) -> str:
    """Normalize a block state string: add the minecraft: namespace."""
    name = name.strip()
    if not name:
        raise ValueError("empty block name")
    base = name.split("[")[0]
    return name if ":" in base else "minecraft:" + name


def set_props(block: str, **props: str) -> str:
    """Return the block with the given state properties set (or replaced)."""
    base, _, rest = block.partition("[")
    current = dict(p.split("=", 1) for p in rest.rstrip("]").split(",") if "=" in p)
    current.update(props)
    if not current:
        return base
    return base + "[" + ",".join(f"{k}={v}" for k, v in current.items()) + "]"


def get_prop(block: str, key: str) -> str | None:
    m = re.search(rf"[\[,]{key}=([^,\]]+)", block)
    return m.group(1) if m else None


def rotate_block(block: str, turns: int) -> str:
    """Rotate facing / axis properties by 90° clockwise (seen from above) per turn."""
    turns %= 4
    if not turns or "[" not in block:
        return block
    facing = get_prop(block, "facing")
    if facing in _FACING_CW:
        for _ in range(turns):
            facing = _FACING_CW[facing]
        block = set_props(block, facing=facing)
    axis = get_prop(block, "axis")
    if axis in ("x", "z") and turns % 2:
        block = set_props(block, axis="z" if axis == "x" else "x")
    return block


def mirror_block(block: str, axis: str) -> str:
    facing = get_prop(block, "facing")
    if facing in _MIRROR.get(axis, {}):
        block = set_props(block, facing=_MIRROR[axis][facing])
    return block


@dataclass
class Shape:
    """A set of blocks keyed by (x, y, z). Later writes win; "air" carves on union."""

    blocks: dict[Coord, str] = field(default_factory=dict)

    def copy(self) -> "Shape":
        return Shape(dict(self.blocks))

    def __len__(self) -> int:
        return len(self.blocks)

    def bounds(self) -> tuple[Coord, Coord] | None:
        solid = [p for p, b in self.blocks.items() if b != AIR] or list(self.blocks)
        if not solid:
            return None
        xs, ys, zs = zip(*solid)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def translated(self, dx: int, dy: int, dz: int) -> "Shape":
        return Shape({(x + dx, y + dy, z + dz): b for (x, y, z), b in self.blocks.items()})

    def rotated(self, turns: int, center: tuple[float, float]) -> "Shape":
        """Rotate around a vertical axis through center=(cx, cz), 90° clockwise per turn."""
        turns %= 4
        cx, cz = center
        out = {}
        for (x, y, z), b in self.blocks.items():
            rx, rz = x - cx, z - cz
            for _ in range(turns):  # clockwise from above: +x -> +z
                rx, rz = -rz, rx
            out[(round(rx + cx), y, round(rz + cz))] = rotate_block(b, turns)
        return Shape(out)

    def mirrored(self, axis: str, plane: float) -> "Shape":
        idx = "xyz".index(axis)
        out = {}
        for p, b in self.blocks.items():
            q = list(p)
            q[idx] = round(2 * plane - q[idx])
            out[tuple(q)] = mirror_block(b, axis)
        return Shape(out)

    def union(self, other: "Shape") -> "Shape":
        merged = dict(self.blocks)
        merged.update(other.blocks)
        return Shape(merged)

    def solid(self) -> "Shape":
        return Shape({p: b for p, b in self.blocks.items() if b != AIR})
