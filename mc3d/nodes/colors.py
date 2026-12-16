"""Approximate preview colors for arbitrary block names."""

from __future__ import annotations

from ..blocks import _BLOCKS

_KNOWN = {name.split("[")[0]: rgb for name, rgb, _, _ in _BLOCKS}
_KNOWN.update({
    "minecraft:stone_bricks": (122, 121, 122),
    "minecraft:mossy_stone_bricks": (115, 121, 105),
    "minecraft:deepslate_bricks": (70, 70, 71),
    "minecraft:polished_andesite": (132, 135, 134),
    "minecraft:glass": (175, 213, 219),
    "minecraft:oak_log": (109, 85, 50),
    "minecraft:spruce_log": (58, 37, 16),
    "minecraft:birch_log": (216, 215, 210),
    "minecraft:dark_oak_log": (60, 46, 26),
    "minecraft:stripped_oak_log": (177, 144, 86),
    "minecraft:white_terracotta": (210, 178, 161),
    "minecraft:grass_block": (127, 178, 56),
    "minecraft:water": (63, 118, 228),
    "minecraft:lantern": (230, 170, 80),
})
_SUFFIXES = ("_stairs", "_slab", "_wall", "_fence_gate", "_fence", "_door", "_trapdoor",
             "_pane", "_button", "_pressure_plate")
DEFAULT = (150, 150, 150)


def block_color(name: str) -> tuple[int, int, int]:
    base = name.split("[")[0]
    if base in _KNOWN:
        return _KNOWN[base]
    for suffix in _SUFFIXES:
        if base.endswith(suffix):
            stem = base[: -len(suffix)]
            for cand in (stem, stem + "s", stem + "_planks", stem + "_block"):
                if cand in _KNOWN:
                    return _KNOWN[cand]
            if suffix == "_pane":
                return _KNOWN["minecraft:glass"]
    if base.endswith("_glass"):
        return _KNOWN["minecraft:glass"]
    return DEFAULT
