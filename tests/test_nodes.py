import gzip
import io
import json
import os

import nbtlib
import pytest

from mc3d.cli import main
from mc3d.nodes import BuildError, build
from mc3d.nodes.expr import ExprError, evaluate
from mc3d.nodes.shape import get_prop

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def spec(*nodes, params=None):
    return {"params": params or {}, "nodes": list(nodes)}


def test_expressions_are_safe():
    assert evaluate("w*2+1", {"w": 5}) == 11
    assert evaluate("max(a, 3) if a > 1 else 0", {"a": 2}) == 3
    assert evaluate("body.h - 1", {"body.h": 9}) == 8
    for bad in ("__import__('os')", "open('x')", "a.__class__", "[1, 2]"):
        with pytest.raises(ExprError):
            evaluate(bad, {"a": 1})


def test_box_hollow_and_params():
    s = build(spec({"op": "box", "size": ["n", "n", "n"], "block": "stone", "hollow": True},
                   params={"n": 5}))
    assert len(s) == 5 ** 3 - 3 ** 3
    open_top = build(spec({"op": "box", "size": [5, 5, 5], "block": "stone", "hollow": True,
                           "ceiling": False}))
    assert len(open_top) == 5 ** 3 - 3 ** 3 - 9
    assert build(spec({"op": "box", "size": [2, 2, 2], "block": "stone"}),
                 {"x": 1}).blocks[(0, 0, 0)] == "minecraft:stone"


def test_references_array_index_and_cut():
    s = build(spec(
        {"id": "a", "op": "box", "size": [4, 1, 1], "block": "oak_planks"},
        {"id": "col", "op": "array", "count": 3, "step": [0, 1, 0],
         "of": {"op": "box", "size": ["a.w - i", 1, 1], "block": "stone"}},
        {"id": "hole", "op": "cut", "from": "col", "shape": {"op": "box", "size": [1, 3, 1], "block": "x"}},
    ))
    assert sorted(p[0] for p in s.blocks if p[1] == 0) == [1, 2, 3]
    assert sorted(p[0] for p in s.blocks if p[1] == 2) == [1]


def test_union_air_carves():
    s = build(spec(
        {"id": "a", "op": "box", "size": [3, 1, 1], "block": "stone"},
        {"id": "b", "op": "union", "inputs": ["a", {"op": "air", "size": [1, 1, 1], "at": [1, 0, 0]}]},
    ))
    assert set(s.blocks) == {(0, 0, 0), (2, 0, 0)}


def test_gable_roof_stairs_face_the_ridge():
    s = build(spec(
        {"id": "walls", "op": "box", "size": [7, 3, 5], "block": "stone", "hollow": True},
        {"id": "roof", "op": "gable_roof", "on": "walls", "block": "oak_stairs", "overhang": 0,
         "gable": "oak_planks", "axis": "x"},
    ))
    assert get_prop(s.blocks[(2, 3, 0)], "facing") == "south"   # north slope
    assert get_prop(s.blocks[(2, 3, 4)], "facing") == "north"   # south slope
    assert s.blocks[(2, 5, 2)] == "minecraft:oak_slab"          # ridge (odd depth)
    assert s.blocks[(0, 4, 2)] == "minecraft:oak_planks"        # gable end wall


def test_rotate_turns_stairs_and_mirror_flips():
    stair = {"op": "box", "size": [1, 1, 1], "block": "oak_stairs[facing=north]"}
    r = build(spec({"op": "rotate", "of": stair, "turns": 1}))
    assert get_prop(next(iter(r.blocks.values())), "facing") == "east"
    m = build(spec({"op": "mirror", "axis": "z", "keep": False, "of": stair}))
    assert get_prop(next(iter(m.blocks.values())), "facing") == "south"


def test_windows_and_door():
    s = build(spec(
        {"id": "walls", "op": "box", "size": [9, 6, 9], "block": "stone", "hollow": True},
        {"id": "win", "op": "windows", "on": "walls", "faces": ["north"], "sill": 2, "height": 2},
        {"id": "door", "op": "door", "on": "walls", "face": "south"},
        {"id": "out", "op": "union", "inputs": ["walls", "win", "door"]},
    ))
    glass = [p for p, b in s.blocks.items() if b == "minecraft:glass"]
    assert glass and all(p[2] == 0 and p[1] in (2, 3) for p in glass)
    doors = {p: b for p, b in s.blocks.items() if "door" in b}
    assert len(doors) == 2 and all(p[2] == 8 for p in doors)
    assert {get_prop(b, "half") for b in doors.values()} == {"lower", "upper"}


def test_errors_name_the_node():
    with pytest.raises(BuildError, match=r"\[roof\(gable_roof\)\].*unknown node id 'nope'"):
        build(spec({"id": "roof", "op": "gable_roof", "on": "nope"}))
    with pytest.raises(BuildError, match="unknown op"):
        build(spec({"op": "pyramid"}))
    with pytest.raises(BuildError, match="unknown name 'q'"):
        build(spec({"op": "box", "size": ["q", 1, 1], "block": "stone"}))


@pytest.mark.parametrize("name", ["house", "tower"])
def test_examples_build_to_schem(tmp_path, name):
    out = tmp_path / f"{name}.schem"
    assert main(["build", os.path.join(EXAMPLES, f"{name}.json"), "-o", str(out),
                 "--set", "floors=3" if name == "house" else "h=12"]) == 0
    with gzip.open(out) as f:
        root = nbtlib.File.parse(io.BytesIO(f.read()))
    palette = set(map(str, root["Palette"].keys()))
    assert "minecraft:air" in palette and len(palette) > 2
    assert (tmp_path / f"{name}_preview.png").exists()


def test_cli_reports_errors(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(spec({"op": "box", "size": [1, 1], "block": "stone"})))
    assert main(["build", str(bad), "-o", str(tmp_path / "x.schem")]) == 1
    assert "list of 3 values" in capsys.readouterr().err
