"""Command line interface: ``mc3d text|image|model|api-info``."""

from __future__ import annotations

import argparse
import os
import re
import sys

from .blocks import DATA_VERSIONS, DEFAULT_MC_VERSION, PALETTE_GROUPS
from .pipeline import ConvertOptions, image_to_schem, model_to_schem, text_to_schem


def _add_convert_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("-o", "--output", help="output .schem path (default: derived from input)")
    p.add_argument("-s", "--size", type=int, default=64,
                   help="blocks along the longest side (or height with --fit height), default 64")
    p.add_argument("--fit", choices=("max", "height"), default="max")
    p.add_argument("--fill", action="store_true", help="fill the interior (default: hollow shell)")
    p.add_argument("--up", default="y", choices=("y", "z", "-z", "x", "-y"),
                   help="up axis of the 3D model (GLB is y; many STL/OBJ are z)")
    p.add_argument("--palette", default=",".join(PALETTE_GROUPS),
                   help=f"comma-separated block groups: {','.join(PALETTE_GROUPS)}")
    p.add_argument("--exclude", default="", help="comma-separated block ids to never use")
    p.add_argument("--mc-version", default=DEFAULT_MC_VERSION, choices=list(DATA_VERSIONS))
    p.add_argument("--density", type=float, default=8.0,
                   help="surface samples per voxel; raise if the shell has holes")
    p.add_argument("--no-center", action="store_true",
                   help="paste with the corner at the player instead of centered")
    p.add_argument("--no-preview", action="store_true")
    p.add_argument("--seed", type=int, default=0)


def _add_ai_args(p: argparse.ArgumentParser, text: bool) -> None:
    p.add_argument("--model-backend", default="auto",
                   choices=("auto", "trellis", "hunyuan3d", "hunyuan3d21", "custom"),
                   help="image-to-3D Hugging Face Space (auto tries them in this order)")
    if text:
        p.add_argument("--image-backend", default="auto", choices=("auto", "pollinations", "flux"))
        p.add_argument("--raw-prompt", action="store_true",
                       help="do not append the 'single object, white background' hints")
    p.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"),
                   help="Hugging Face token (free) for a larger GPU quota; default $HF_TOKEN")


def _options(args) -> ConvertOptions:
    return ConvertOptions(
        size=args.size,
        fit=args.fit,
        fill=args.fill,
        up_axis=args.up,
        palette_groups=[g.strip() for g in args.palette.split(",") if g.strip()],
        exclude=[b.strip() for b in args.exclude.split(",") if b.strip()],
        mc_version=args.mc_version,
        density=args.density,
        center=not args.no_center,
        preview=not args.no_preview,
        seed=args.seed,
    )


def _slug(text: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z]+", "_", text).strip("_").lower()
    return (slug[:40] or "build")


def _output(args, default_stem: str) -> str:
    out = args.output or os.path.join("output", default_stem + ".schem")
    if not out.endswith(".schem"):
        out += ".schem"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    return out


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles may not be UTF-8
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(
        prog="mc3d",
        description="Generate WorldEdit .schem files from text, images or 3D models "
                    "using free AI APIs.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_text = sub.add_parser("text", help="text prompt → image → 3D → .schem")
    p_text.add_argument("prompt")
    _add_convert_args(p_text)
    _add_ai_args(p_text, text=True)

    p_image = sub.add_parser("image", help="image → 3D → .schem")
    p_image.add_argument("image")
    _add_convert_args(p_image)
    _add_ai_args(p_image, text=False)

    p_model = sub.add_parser("model", help="existing 3D model (glb/gltf/obj/ply/stl) → .schem")
    p_model.add_argument("model")
    _add_convert_args(p_model)

    p_build = sub.add_parser("build", help="node graph (JSON) → .schem, geometry-nodes style")
    p_build.add_argument("spec", help="build spec JSON (see docs/NODES.md and examples/)")
    p_build.add_argument("-o", "--output")
    p_build.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                         help="override a parameter, e.g. --set floors=3 (repeatable)")
    p_build.add_argument("--mc-version", default=DEFAULT_MC_VERSION, choices=list(DATA_VERSIONS))
    p_build.add_argument("--no-preview", action="store_true")

    p_design = sub.add_parser("design", help="VLM designs a node build from a prompt, "
                                             "comparing renders with a reference image")
    p_design.add_argument("prompt")
    p_design.add_argument("-o", "--output")
    p_design.add_argument("--iterations", type=int, default=3, help="render/critique rounds")
    p_design.add_argument("--image", help="use this reference image instead of generating one")
    p_design.add_argument("--reference", choices=("auto", "local", "api", "none"), default="auto",
                          help="how to make the reference image (auto: local GPU, else free API)")
    p_design.add_argument("--vlm-url", default=None, help="OpenAI-compatible base URL "
                          "(default $MC3D_VLM_URL or http://localhost:11434/v1 = Ollama)")
    p_design.add_argument("--vlm-model", default=None,
                          help="model name (default $MC3D_VLM_MODEL or qwen2.5vl:7b)")
    p_design.add_argument("--no-structured", action="store_true",
                          help="do not send a JSON schema (use for servers without constrained output)")
    p_design.add_argument("--mc-version", default=DEFAULT_MC_VERSION, choices=list(DATA_VERSIONS))
    p_design.add_argument("--seed", type=int, default=0)
    p_design.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"))

    p_schema = sub.add_parser("schema", help="print the JSON schema used for structured VLM output")
    p_schema.add_argument("--patch", action="store_true", help="the refinement patch schema")

    p_info = sub.add_parser("api-info", help="show the API of a Hugging Face Space")
    p_info.add_argument("space", help="e.g. trellis-community/TRELLIS")
    p_info.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"))

    p_serve = sub.add_parser("serve", help="run the HTTP job server for the Minecraft plugin")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--backend", choices=("local", "cloud"), default="local",
                         help="local = TRELLIS on your GPU, cloud = free Hugging Face Spaces")
    p_serve.add_argument("--out-dir", default=os.path.join("output", "server"))
    p_serve.add_argument("--api-key", default=os.environ.get("MC3D_API_KEY"),
                         help="require this X-API-Key header (default $MC3D_API_KEY)")
    p_serve.add_argument("--quality", action="store_true",
                         help="bake textures (slower); default uses fast vertex colors")
    p_serve.add_argument("--steps", type=int, default=12, help="TRELLIS sampling steps")
    p_serve.add_argument("--no-warmup", action="store_true")
    p_serve.add_argument("--vlm-url", default=None,
                         help="VLM for /ai3d build (default $MC3D_VLM_URL or local Ollama)")
    p_serve.add_argument("--vlm-model", default=None)
    p_serve.add_argument("--no-structured", action="store_true",
                         help="do not send a JSON schema to the VLM")
    p_serve.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"))
    p_serve.add_argument("--trellis-dir", default=os.environ.get("MC3D_TRELLIS_DIR"),
                         help="path of the TRELLIS checkout (default $MC3D_TRELLIS_DIR)")

    p_doc = sub.add_parser("doctor", help="check the local GPU / TRELLIS installation")
    p_doc.add_argument("--trellis-dir", default=os.environ.get("MC3D_TRELLIS_DIR"))

    args = parser.parse_args(argv)

    if args.command == "build":
        from .nodes import BuildError, build_to_schem, load_spec
        try:
            overrides = {}
            for item in args.set:
                key, sep, value = item.partition("=")
                if not sep:
                    raise BuildError(f"--set expects NAME=VALUE, got {item!r}")
                overrides[key.strip()] = value.strip()
            stem = _slug(os.path.splitext(os.path.basename(args.spec))[0])
            build_to_schem(load_spec(args.spec), _output(args, stem), overrides,
                           args.mc_version, preview=not args.no_preview)
        except (BuildError, OSError, ValueError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0
    if args.command == "schema":
        import json as _json
        from .nodes.schema import patch_schema, spec_schema
        print(_json.dumps(patch_schema() if args.patch else spec_schema(), indent=2))
        return 0
    if args.command == "design":
        from .vlm.client import VLMClient
        from .vlm.loop import Designer, DesignError, make_reference
        client = VLMClient()
        if args.vlm_url:
            client.url = args.vlm_url
        if args.vlm_model:
            client.model = args.vlm_model
        if args.no_structured:
            client.structured = False
        out = _output(args, _slug(args.prompt))
        out_dir, name = os.path.dirname(os.path.abspath(out)), os.path.splitext(os.path.basename(out))[0]
        try:
            reference = args.image or make_reference(
                args.prompt, os.path.join(out_dir, name + "_reference.png"), args.seed,
                args.reference, args.hf_token)
            result = Designer(client).design(args.prompt, out_dir, name, args.iterations,
                                             reference, args.mc_version)
        except (DesignError, RuntimeError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(f"\nDone after {result.iterations} iteration(s)")
        print(f"  schematic : {result.schem_path}")
        print(f"  spec      : {os.path.join(out_dir, name + '.json')}  (edit and rerun with mc3d build)")
        print(f"  render    : {result.render_path}")
        return 0
    if args.command == "doctor":
        from .doctor import run
        return run(args.trellis_dir)
    if args.command == "serve":
        if args.trellis_dir:
            os.environ["MC3D_TRELLIS_DIR"] = args.trellis_dir
        if args.no_structured:
            os.environ["MC3D_VLM_STRUCTURED"] = "0"
        from .server import serve
        serve(args.host, args.port, args.backend, args.out_dir, args.hf_token, args.api_key,
              args.quality, args.steps, not args.no_warmup, args.vlm_url, args.vlm_model)
        return 0

    try:
        if args.command == "api-info":
            from .ai.gradio_util import describe_space
            print(describe_space(args.space, args.hf_token))
            return 0
        opts = _options(args)
        if args.command == "text":
            result = text_to_schem(args.prompt, _output(args, _slug(args.prompt)), opts,
                                   image_backend=args.image_backend,
                                   model_backend=args.model_backend,
                                   hf_token=args.hf_token, raw_prompt=args.raw_prompt)
        elif args.command == "image":
            stem = _slug(os.path.splitext(os.path.basename(args.image))[0])
            result = image_to_schem(args.image, _output(args, stem), opts,
                                    backend=args.model_backend, hf_token=args.hf_token)
        else:
            stem = _slug(os.path.splitext(os.path.basename(args.model))[0])
            result = model_to_schem(args.model, _output(args, stem), opts)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    print("\nDone!")
    print(f"  schematic : {result.schem_path}")
    if result.preview_path:
        print(f"  preview   : {result.preview_path}")
    x, y, z = result.shape
    print(f"  size      : {x} x {y} x {z} (W x H x L), {result.block_count} blocks")
    print("  top blocks: " + ", ".join(
        f"{name.removeprefix('minecraft:')}={n}" for name, n in list(result.block_usage.items())[:8]))
    name = os.path.splitext(os.path.basename(result.schem_path))[0]
    print(f"\nCopy it to plugins/WorldEdit/schematics/ (or config/worldedit/schematics/) and run:")
    print(f"  //schem load {name}\n  //paste")
    return 0
