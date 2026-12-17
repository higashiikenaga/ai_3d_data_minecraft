"""Design loop: reference image → VLM writes a node spec → build → render → VLM refines."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from ..nodes import BuildError, build, build_to_schem
from ..nodes.colors import block_color
from ..nodes.engine import shape_to_grid
from ..nodes.patch import PatchError, apply_patch
from ..nodes.schema import patch_schema, spec_schema
from ..render import render_isometric
from . import prompts
from .client import VLMClient, image_part, text_part

Log = Callable[[str], object]


class DesignError(RuntimeError):
    pass


@dataclass
class DesignResult:
    spec: dict
    schem_path: str
    preview_path: str | None
    render_path: str
    reference_path: str | None
    iterations: int
    history: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def _json_candidates(text: str) -> list[dict]:
    """JSON objects in a model reply: fenced blocks (last first), else the outermost braces."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = blocks[::-1]
    if not raw and "{" in text and "}" in text:
        raw = [text[text.index("{"): text.rindex("}") + 1]]
    found = []
    for cand in raw:
        for attempt in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):  # tolerate trailing commas
            try:
                obj = json.loads(attempt)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                found.append(obj)
                break
    return found


def extract_json(text: str) -> dict:
    found = _json_candidates(text)
    if not found:
        raise DesignError("no JSON object found in the reply")
    return found[0]


def extract_spec(text: str) -> dict:
    """Pull a full node spec out of a model reply."""
    for obj in _json_candidates(text):
        if isinstance(obj.get("nodes"), list):
            return obj
    raise DesignError("no valid JSON spec found in the reply")


def is_done(text: str) -> bool:
    return "```" not in text and text.strip().strip(".!").upper().endswith("DONE")


def _render(spec: dict, path: str) -> dict:
    ids, names = shape_to_grid(build(spec))
    rgb = np.array([block_color(n) for n in names], dtype=np.uint8).reshape(-1, 3)
    render_isometric(ids, rgb, path)
    counts = np.bincount(ids[ids >= 0], minlength=len(names))
    top = sorted(zip(names, counts.tolist()), key=lambda t: -t[1])[:6]
    x, y, z = ids.shape
    return {"size": f"{x}x{y}x{z} (W x H x D)", "blocks": int(counts.sum()),
            "materials": ", ".join(f"{n.removeprefix('minecraft:')}={c}" for n, c in top)}


class Designer:
    def __init__(self, client: VLMClient | None = None, max_repairs: int = 2, log: Log = print):
        self.client = client or VLMClient()
        if self.client.log is None:
            self.client.log = log
        self.max_repairs = max_repairs
        self.log = log

    def _repairing(self, messages: list[dict], reply: str, prompt: str) -> list[dict]:
        return messages + [{"role": "assistant", "content": reply},
                           {"role": "user", "content": prompt}]

    def _ask_spec(self, messages: list[dict]) -> tuple[dict, str]:
        """Ask for a full spec; feed build/parse errors back until it builds."""
        for attempt in range(self.max_repairs + 1):
            reply = self.client.chat(messages, spec_schema(), "build_spec")
            try:
                spec = extract_spec(reply)
                build(spec)
                return spec, reply
            except (DesignError, BuildError) as e:
                if attempt == self.max_repairs:
                    raise DesignError(f"model could not produce a valid spec: {e}") from e
                self.log(f"[vlm] repairing: {e}")
                messages = self._repairing(messages, reply, prompts.REPAIR.format(error=e))
        raise AssertionError("unreachable")

    def _interpret(self, reply: str, spec: dict) -> tuple[dict, bool]:
        """Turn a refinement reply into (new spec, finished?). Accepts a patch, a full
        replacement spec, or the plain word DONE."""
        if is_done(reply):
            return spec, True
        obj = extract_json(reply)
        if isinstance(obj.get("nodes"), list):  # the model rewrote the whole spec
            candidate, finished = obj, bool(obj.get("done"))
        elif obj.get("done") and not obj.get("edits") and not obj.get("set"):
            return spec, True
        else:
            candidate, finished = apply_patch(spec, obj), bool(obj.get("done"))
        build(candidate)
        return candidate, finished

    def _refine(self, messages: list[dict], spec: dict) -> tuple[dict, bool, str]:
        """Ask for a patch; feed patch/build errors back until it applies and builds."""
        for attempt in range(self.max_repairs + 1):
            reply = self.client.chat(messages, patch_schema(), "build_patch")
            try:
                new_spec, finished = self._interpret(reply, spec)
                return new_spec, finished, reply
            except (DesignError, BuildError, PatchError) as e:
                if attempt == self.max_repairs:
                    raise DesignError(f"model could not produce a valid patch: {e}") from e
                self.log(f"[vlm] repairing: {e}")
                messages = self._repairing(messages, reply, prompts.REPAIR_PATCH.format(error=e))
        raise AssertionError("unreachable")

    def design(self, prompt: str, out_dir: str, name: str = "build", iterations: int = 3,
               reference: str | None = None, mc_version: str | None = None) -> DesignResult:
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.join(out_dir, name)
        system = {"role": "system", "content": prompts.SPEC_REFERENCE}
        history: list[str] = []

        content = [text_part(prompts.INITIAL.format(
            prompt=prompt, reference_note=prompts.REFERENCE_NOTE if reference else ""))]
        if reference:
            content.append(image_part(reference))
        self.log(f"[vlm] {self.client.model}: drafting the first spec")
        spec, reply = self._ask_spec([system, {"role": "user", "content": content}])
        history.append(reply)

        done_at = iterations
        for it in range(1, iterations + 1):
            render_path = f"{stem}_iter{it}.png"
            stats = _render(spec, render_path)
            with open(f"{stem}_iter{it}.json", "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            self.log(f"[vlm] iteration {it}: {stats['size']}, {stats['blocks']} blocks")
            if it == iterations:
                break
            text = prompts.CRITIQUE.format(
                iteration=it, prompt=prompt, spec=json.dumps(spec, ensure_ascii=False),
                stats=f"{stats['size']}, {stats['blocks']} blocks, materials: {stats['materials']}",
                images_note=prompts.IMAGES_BOTH if reference else prompts.IMAGES_RENDER)
            content = [text_part(text)]
            if reference:
                content.append(image_part(reference))
            content.append(image_part(render_path))
            messages = [system, {"role": "user", "content": content}]
            try:
                spec, finished, reply = self._refine(messages, spec)
            except DesignError as e:
                self.log(f"[vlm] keeping the previous spec: {e}")
                done_at = it
                break
            history.append(reply)
            if finished:
                self.log(f"[vlm] model is satisfied after iteration {it}")
                done_at = it
                break

        render_path = f"{stem}_iso.png"
        stats = _render(spec, render_path)
        with open(stem + ".json", "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        result = build_to_schem(spec, stem + ".schem", mc_version=mc_version, log=self.log)
        return DesignResult(spec=spec, schem_path=result["schem_path"],
                            preview_path=result["preview_path"], render_path=render_path,
                            reference_path=reference, iterations=done_at, history=history,
                            stats={**result, **stats})


def make_reference(prompt: str, path: str, seed: int = 0, backend: str = "auto",
                   hf_token: str | None = None, log: Log = print) -> str | None:
    """Create the concept image: local SDXL-Turbo if available, else the free API."""
    if backend == "none":
        return None
    full = f"{prompt}, minecraft style building, isometric view, full building visible, " \
           "plain background"
    if backend in ("auto", "local"):
        try:
            from ..local.models import text_to_image
            return text_to_image(full, path, seed=seed)
        except Exception as e:  # no GPU / diffusers: fall back
            if backend == "local":
                raise
            log(f"[reference] local image model unavailable ({type(e).__name__}); using free API")
    from ..ai.text_to_image import generate_image
    try:
        return generate_image(full, path, seed=seed, hf_token=hf_token, raw_prompt=True, log=log)
    except Exception as e:
        log(f"[reference] could not create a reference image ({e}); continuing without it")
        return None
