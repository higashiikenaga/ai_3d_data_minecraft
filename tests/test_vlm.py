import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from mc3d.cli import main
from mc3d.vlm.client import VLMClient
from mc3d.vlm.loop import Designer, DesignError, extract_spec, is_done

SMALL = {"params": {"w": 7}, "nodes": [
    {"id": "walls", "op": "box", "size": ["w", 4, 5], "hollow": True, "block": "stone_bricks"},
    {"id": "roof", "op": "gable_roof", "on": "walls", "block": "oak_stairs"},
    {"id": "out", "op": "union", "inputs": ["walls", "roof"]}]}
BIGGER = json.loads(json.dumps(SMALL))
BIGGER["params"]["w"] = 11


def fenced(spec, prefix=""):
    return prefix + "\n```json\n" + json.dumps(spec) + "\n```"


class FakeVLM:
    """OpenAI-compatible /chat/completions that replays scripted replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                reply = fake.replies.pop(0)
                data = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def client(self):
        return VLMClient(url=self.url, model="fake")

    def images_in(self, i):
        content = self.requests[i]["messages"][-1]["content"]
        return sum(1 for p in content if isinstance(p, dict) and p.get("type") == "image_url")


def test_extract_spec_variants():
    assert extract_spec(fenced(SMALL, "Plan: walls then roof."))["params"]["w"] == 7
    assert extract_spec("sure " + json.dumps(SMALL) + " done")["params"]["w"] == 7
    assert extract_spec('```json\n{"nodes": [{"op": "box"},],}\n```')["nodes"]
    with pytest.raises(DesignError):
        extract_spec("I cannot do that")
    assert is_done("DONE") and is_done("Looks good. DONE.") and not is_done(fenced(SMALL))


def test_loop_repairs_then_refines_then_stops(tmp_path):
    ref = tmp_path / "ref.png"
    Image.new("RGB", (64, 64), (200, 100, 50)).save(ref)
    broken = {"nodes": [{"id": "roof", "op": "gable_roof", "on": "missing"}]}
    fake = FakeVLM([
        fenced(broken),                         # initial draft: does not build
        fenced(SMALL),                          # repaired
        fenced(BIGGER, "1. The house is too narrow."),  # critique 1: improve
        "DONE",                                 # critique 2: satisfied
    ])
    result = Designer(fake.client(), log=lambda *_: None).design(
        "a small house", str(tmp_path), "house", iterations=4, reference=str(ref))
    assert result.spec["params"]["w"] == 11
    assert result.iterations == 2
    assert "unknown node id 'missing'" in fake.requests[1]["messages"][-1]["content"]
    assert fake.images_in(0) == 1 and fake.images_in(2) == 2  # reference, then reference+render
    for name in ("house.schem", "house.json", "house_iso.png", "house_iter1.png", "house_iter2.png"):
        assert (tmp_path / name).exists(), name


def test_loop_gives_up_cleanly(tmp_path):
    fake = FakeVLM(["no idea"] * 3)
    with pytest.raises(DesignError):
        Designer(fake.client(), max_repairs=2, log=lambda *_: None).design(
            "x", str(tmp_path), "x", iterations=1)


def test_cli_design_without_reference(tmp_path):
    fake = FakeVLM([fenced(SMALL), "DONE"])
    out = tmp_path / "cottage.schem"
    assert main(["design", "a cottage", "-o", str(out), "--reference", "none",
                 "--vlm-url", fake.url, "--vlm-model", "fake", "--iterations", "2"]) == 0
    assert out.exists() and (tmp_path / "cottage.json").exists()


def test_server_design_job(tmp_path):
    from mc3d import server

    fake = FakeVLM([fenced(SMALL), "DONE"])
    gen = server.Generator("cloud", str(tmp_path), vlm_url=fake.url, vlm_model="fake")
    params = server.validate({"prompt": "a hut", "mode": "design", "iterations": 2,
                              "reference": False})
    job = server.Job(id="abc", name="a_hut", params=params)
    stages = []
    gen.run(job, stages.append)
    assert job.schem_path.endswith("a_hut_abc.schem") and job.block_count > 0
    assert stages[0] == "design" and "design 1/2" in stages
    with pytest.raises(ValueError):
        server.validate({"prompt": "x", "mode": "nope"})
