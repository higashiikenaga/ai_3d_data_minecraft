import copy
import json
import os

import jsonschema
import pytest

from mc3d.cli import main
from mc3d.nodes import build
from mc3d.nodes.ops import OPS
from mc3d.nodes.patch import PatchError, apply_patch
from mc3d.nodes.schema import OP_FIELDS, patch_schema, spec_schema
from mc3d.vlm.client import VLMClient
from mc3d.vlm.loop import Designer, DesignError

from test_vlm import BIGGER, SMALL, FakeVLM, fenced

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EXAMPLES, name), encoding="utf-8") as f:
        return json.load(f)


def test_schemas_are_valid_and_cover_every_op():
    jsonschema.Draft202012Validator.check_schema(spec_schema())
    jsonschema.Draft202012Validator.check_schema(patch_schema())
    assert set(OP_FIELDS) == set(OPS)


@pytest.mark.parametrize("name", ["house.json", "tower.json"])
def test_examples_match_the_spec_schema(name):
    jsonschema.validate(load(name), spec_schema())


def test_spec_schema_rejects_bad_specs():
    v = jsonschema.Draft202012Validator(spec_schema())
    ok = {"nodes": [{"op": "box", "size": [1, 1, 1], "block": "stone"}]}
    assert v.is_valid(ok)
    for bad in (
        {"nodes": [{"op": "pyramid"}]},                                          # unknown op
        {"nodes": [{"op": "box", "size": [1, 1], "block": "stone"}]},            # vec3 length
        {"nodes": [{"op": "box", "size": [1, 1, 1]}]},                           # block missing
        {"nodes": [{"op": "box", "size": [1, 1, 1], "block": "stone", "typo": 1}]},  # extra field
        {"nodes": [{"op": "gable_roof", "axis": "y"}]},                          # bad enum
        {"nodes": [{"op": "union", "inputs": [{"op": "nope"}]}]},                # nested node
    ):
        assert not v.is_valid(bad), bad


def test_patch_schema():
    v = jsonschema.Draft202012Validator(patch_schema())
    assert v.is_valid({"analysis": "fine", "done": True})
    assert v.is_valid({"analysis": "x", "done": False, "set": {"w": 13}, "edits": [
        {"action": "update", "id": "roof", "fields": {"block": "oak_stairs"}},
        {"action": "add", "node": {"id": "c", "op": "box", "size": [1, 1, 1], "block": "bricks"},
         "into": "out"},
        {"action": "remove", "id": "door"}]})
    assert not v.is_valid({"analysis": "x"})                                      # done missing
    assert not v.is_valid({"analysis": "x", "done": False, "edits": [{"action": "explode"}]})


def test_apply_patch_edits():
    spec = load("house.json")
    original = copy.deepcopy(spec)
    patched = apply_patch(spec, {"set": {"w": 15}, "edits": [
        {"action": "update", "id": "roof", "fields": {"block": "dark_oak_stairs", "gable": None}},
        {"action": "add", "node": {"id": "chimney", "op": "box", "at": [8, 9, 2], "size": [1, 5, 1],
                                   "block": "bricks"}, "after": "roof", "into": "out"},
        {"action": "remove", "id": "door"},
    ]})
    assert spec == original                                    # input untouched
    assert patched["params"]["w"] == 15
    roof = next(n for n in patched["nodes"] if n["id"] == "roof")
    assert roof["block"] == "dark_oak_stairs" and "gable" not in roof
    ids = [n["id"] for n in patched["nodes"]]
    assert ids.index("chimney") == ids.index("roof") + 1 and ids[-1] == "out"
    inputs = patched["nodes"][-1]["inputs"]
    assert "chimney" in inputs and "door" not in inputs
    shape = build(patched)
    assert any(b == "minecraft:bricks" for b in shape.blocks.values())


def test_apply_patch_replace_and_default_position():
    spec = load("house.json")
    patched = apply_patch(spec, {"edits": [
        {"action": "replace", "id": "roof",
         "node": {"op": "hip_roof", "on": "walls", "block": "oak_stairs"}},
        {"action": "add", "node": {"id": "extra", "op": "box", "size": [1, 1, 1], "block": "stone"}},
    ]})
    ids = [n["id"] for n in patched["nodes"]]
    assert next(n for n in patched["nodes"] if n["id"] == "roof")["op"] == "hip_roof"
    assert ids[-2:] == ["extra", "out"]


@pytest.mark.parametrize("patch,message", [
    ({"edits": [{"action": "remove", "id": "out"}]}, "output node cannot be removed"),
    ({"edits": [{"action": "update", "id": "nope", "fields": {"block": "x"}}]}, "available ids"),
    ({"edits": [{"action": "update", "id": "roof", "fields": {"id": "r2"}}]}, "cannot be changed"),
    ({"edits": [{"action": "add", "node": {"id": "roof", "op": "box"}}]}, "already exists"),
    ({"edits": [{"action": "add", "node": {"op": "box"}}]}, "needs an 'id'"),
    ({"edits": [{"action": "add", "node": {"id": "n", "op": "box"}, "into": "walls"}]}, "no 'inputs'"),
    ({"edits": [{"action": "fly"}]}, "update, replace, add or remove"),
    ({"set": {}}, "changes nothing"),
])
def test_apply_patch_errors(patch, message):
    with pytest.raises(PatchError, match=message):
        apply_patch(load("house.json"), patch)


def patch_reply(**kw):
    return json.dumps({"analysis": "needs to be wider", "done": False, **kw})


def test_loop_uses_schema_and_patches(tmp_path):
    bad_patch = patch_reply(edits=[{"action": "remove", "id": "nope"}])
    good_patch = patch_reply(set={"w": 11})
    fake = FakeVLM([
        json.dumps(SMALL),                                   # draft
        bad_patch,                                           # critique 1: unusable patch
        good_patch,                                          # repaired
        json.dumps({"analysis": "good", "done": True}),      # critique 2: done
    ])
    result = Designer(fake.client(), log=lambda *_: None).design(
        "a house", str(tmp_path), "h", iterations=4)
    assert result.spec["params"]["w"] == 11 and result.iterations == 2
    formats = [r.get("response_format", {}).get("json_schema", {}) for r in fake.requests]
    assert formats[0]["name"] == "build_spec" and "nodes" in formats[0]["schema"]["properties"]
    assert all(f["name"] == "build_patch" for f in formats[1:])
    assert "not a top-level node" in fake.requests[2]["messages"][-1]["content"]


def test_loop_accepts_free_text_patch_and_plain_done(tmp_path):
    fake = FakeVLM([
        fenced(SMALL),
        "The roof is too flat.\n" + fenced({"edits": [
            {"action": "update", "id": "roof", "fields": {"block": "spruce_stairs"}}]}),
        "DONE",
    ])
    result = Designer(fake.client(), log=lambda *_: None).design("a house", str(tmp_path), "h", 4)
    roof = next(n for n in result.spec["nodes"] if n["id"] == "roof")
    assert roof["block"] == "spruce_stairs" and result.iterations == 2


def test_loop_keeps_spec_when_patches_never_work(tmp_path):
    fake = FakeVLM([json.dumps(SMALL)] + ["nonsense"] * 3)
    result = Designer(fake.client(), max_repairs=2, log=lambda *_: None).design(
        "a house", str(tmp_path), "h", iterations=3)
    assert result.spec == SMALL and (tmp_path / "h.schem").exists()


def test_done_with_edits_applies_them_then_stops(tmp_path):
    fake = FakeVLM([json.dumps(SMALL), patch_reply(set={"w": 9}, done=True)])
    result = Designer(fake.client(), log=lambda *_: None).design("h", str(tmp_path), "h", 4)
    assert result.spec["params"]["w"] == 9 and result.iterations == 1


def test_client_falls_back_when_server_rejects_schema():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append("response_format" in body)
            if "response_format" in body:
                data, code = b'{"error": "response_format unsupported"}', 400
            else:
                data, code = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode(), 200
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    logs = []
    client = VLMClient(url=f"http://127.0.0.1:{httpd.server_address[1]}/v1", model="m", log=logs.append)
    assert client.chat([{"role": "user", "content": "hi"}], spec_schema()) == "ok"
    assert client.chat([{"role": "user", "content": "hi"}], spec_schema()) == "ok"
    assert seen == [True, False, False] and not client.structured and "rejected" in logs[0]
    httpd.shutdown()


def test_structured_can_be_disabled(tmp_path):
    fake = FakeVLM([json.dumps(SMALL)])
    client = fake.client()
    client.structured = False
    Designer(client, log=lambda *_: None).design("h", str(tmp_path), "h", iterations=1)
    assert "response_format" not in fake.requests[0]


def test_schema_command(capsys):
    assert main(["schema"]) == 0
    assert json.loads(capsys.readouterr().out)["required"] == ["nodes"]
    assert main(["schema", "--patch"]) == 0
    assert json.loads(capsys.readouterr().out)["required"] == ["analysis", "done"]
