"""Evaluate a node graph (JSON spec) into a Shape and write it as a .schem."""

from __future__ import annotations

import json
import os
from typing import Any, Callable

import numpy as np

from .expr import ExprError, evaluate
from .shape import AIR, Shape, block_id

MAX_BLOCKS = 4_000_000


class BuildError(ValueError):
    pass


class Context:
    """Evaluation state: parameters, finished node shapes and expression names."""

    def __init__(self, params: dict[str, float]):
        self.names: dict[str, float] = dict(params)
        self.shapes: dict[str, Shape] = {}
        self.path: list[str] = []

    # ---- field readers -------------------------------------------------
    def num(self, node: dict, key: str, default: Any = None) -> float:
        value = node.get(key, default)
        if value is None:
            raise self.error(f"'{key}' is required")
        return self.value(value, key)

    def int(self, node: dict, key: str, default: Any = None) -> int:
        return int(round(self.num(node, key, default)))

    def value(self, value: Any, key: str = "value") -> float:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            try:
                return evaluate(value, self.names)
            except ExprError as e:
                raise self.error(str(e)) from e
        raise self.error(f"'{key}' must be a number or expression, got {value!r}")

    def vec(self, node: dict, key: str, default: Any = None, n: int = 3) -> list[int]:
        value = node.get(key, default)
        if value is None:
            raise self.error(f"'{key}' is required")
        if not isinstance(value, (list, tuple)) or len(value) != n:
            raise self.error(f"'{key}' must be a list of {n} values")
        return [int(round(self.value(v, key))) for v in value]

    def block(self, node: dict, key: str = "block", default: str | None = None) -> str:
        value = node.get(key, default)
        if not isinstance(value, str) or not value:
            raise self.error(f"'{key}' must be a block name like \"stone_bricks\"")
        return block_id(value)

    def flag(self, node: dict, key: str, default: bool = False) -> bool:
        value = node.get(key, default)
        if isinstance(value, bool):
            return value
        return bool(self.value(value, key))

    def shape(self, node: dict, key: str) -> Shape:
        """A child: an id of an earlier node, or an inline node object."""
        value = node.get(key)
        if value is None:
            raise self.error(f"'{key}' is required")
        return self.resolve(value, key)

    def shapes_of(self, node: dict, key: str) -> list[Shape]:
        value = node.get(key)
        if not isinstance(value, list) or not value:
            raise self.error(f"'{key}' must be a non-empty list")
        return [self.resolve(v, f"{key}[{i}]") for i, v in enumerate(value)]

    def resolve(self, value: Any, label: str) -> Shape:
        if isinstance(value, str):
            if value not in self.shapes:
                raise self.error(f"unknown node id {value!r} (nodes can only use earlier nodes)")
            return self.shapes[value]
        if isinstance(value, dict):
            return self.run(value, label)
        raise self.error(f"'{label}' must be a node id or a node object")

    def bounds(self, node: dict, key: str = "on") -> tuple[tuple[int, int, int], tuple[int, int, int]]:
        b = self.shape(node, key).bounds()
        if b is None:
            raise self.error(f"'{key}' is empty")
        return b

    # ---- evaluation ----------------------------------------------------
    def error(self, msg: str) -> BuildError:
        where = " > ".join(self.path) or "spec"
        return BuildError(f"[{where}] {msg}")

    def run(self, node: dict, label: str) -> Shape:
        from .ops import OPS

        if not isinstance(node, dict):
            raise self.error(f"{label} must be an object")
        op = node.get("op")
        self.path.append(f"{node.get('id', label)}({op})")
        try:
            if op not in OPS:
                raise self.error(f"unknown op {op!r}; available: {', '.join(sorted(OPS))}")
            shape = OPS[op](self, node)
            if len(shape) > MAX_BLOCKS:
                raise self.error(f"too many blocks ({len(shape)} > {MAX_BLOCKS})")
            return shape
        finally:
            self.path.pop()

    def register(self, node_id: str, shape: Shape) -> None:
        self.shapes[node_id] = shape
        b = shape.bounds()
        if b:
            (x0, y0, z0), (x1, y1, z1) = b
            for k, v in dict(x0=x0, y0=y0, z0=z0, x1=x1, y1=y1, z1=z1,
                             w=x1 - x0 + 1, h=y1 - y0 + 1, d=z1 - z0 + 1).items():
                self.names[f"{node_id}.{k}"] = v


def load_spec(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build(spec: dict, overrides: dict[str, float] | None = None) -> Shape:
    """Evaluate a spec {"params": {...}, "nodes": [...], "output": "id"} into a Shape."""
    if not isinstance(spec, dict) or not isinstance(spec.get("nodes"), list) or not spec["nodes"]:
        raise BuildError("spec must be an object with a non-empty 'nodes' list")
    ctx = Context({})
    for key, value in {**spec.get("params", {}), **(overrides or {})}.items():
        if not isinstance(key, str) or not key.isidentifier():
            raise BuildError(f"invalid parameter name {key!r}")
        ctx.names[key] = ctx.value(value, key)

    last = None
    for i, node in enumerate(spec["nodes"]):
        node_id = node.get("id", f"#{i}") if isinstance(node, dict) else f"#{i}"
        shape = ctx.run(node, node_id)
        ctx.register(node_id, shape)
        last = node_id
    out = spec.get("output", last)
    if out not in ctx.shapes:
        raise BuildError(f"output {out!r} is not a node id")
    result = ctx.shapes[out].solid()
    if not len(result):
        raise BuildError("the build is empty")
    return result


def shape_to_grid(shape: Shape) -> tuple[np.ndarray, list[str]]:
    """Convert to an (X, Y, Z) int array (-1 = air) and the list of block names."""
    (x0, y0, z0), (x1, y1, z1) = shape.bounds()
    ids = np.full((x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1), -1, dtype=np.int64)
    names: list[str] = []
    index: dict[str, int] = {}
    for (x, y, z), b in shape.blocks.items():
        if b == AIR:
            continue
        if b not in index:
            index[b] = len(names)
            names.append(b)
        ids[x - x0, y - y0, z - z0] = index[b]
    return ids, names


def build_to_schem(spec: dict, schem_path: str, overrides: dict[str, float] | None = None,
                   mc_version: str | None = None, preview: bool = True,
                   log: Callable[[str], Any] = print) -> dict:
    from ..blocks import DEFAULT_MC_VERSION
    from ..preview import render_preview
    from ..schem import write_schem
    from .colors import block_color

    shape = build(spec, overrides)
    ids, names = shape_to_grid(shape)
    write_schem(schem_path, ids, names, mc_version or DEFAULT_MC_VERSION)
    x, y, z = ids.shape
    log(f"[build] {schem_path}: {x}x{y}x{z}, {int((ids >= 0).sum())} blocks, {len(names)} block types")
    preview_path = None
    if preview:
        preview_path = os.path.splitext(schem_path)[0] + "_preview.png"
        rgb = np.array([block_color(n) for n in names], dtype=np.uint8).reshape(-1, 3)
        render_preview(ids, rgb, preview_path)
        log(f"[preview] {preview_path}")
    counts = np.bincount(ids[ids >= 0], minlength=len(names))
    usage = {names[i]: int(c) for i, c in sorted(enumerate(counts), key=lambda t: -t[1])}
    return {"schem_path": schem_path, "preview_path": preview_path, "shape": [x, y, z],
            "block_count": int(counts.sum()), "block_usage": usage}
