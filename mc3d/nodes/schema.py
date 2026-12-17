"""JSON Schemas for node specs and refinement patches.

Passed to an OpenAI-compatible server as ``response_format`` so that the model can
only emit structurally valid output (constrained decoding in Ollama, vLLM,
llama.cpp, LM Studio). Block names and expressions stay free strings; the
engine still validates their meaning.
"""

from __future__ import annotations

import copy

EXPR = {"anyOf": [{"type": "number"}, {"type": "string"}]}
BLOCK = {"type": "string"}
BOOL = {"type": "boolean"}
REF = {"anyOf": [{"type": "string"}, {"$ref": "#/$defs/node"}]}


def vec(n: int) -> dict:
    return {"type": "array", "items": EXPR, "minItems": n, "maxItems": n}


def enum(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


FACE = enum("north", "south", "east", "west")
REFS = {"type": "array", "items": REF, "minItems": 1}

# op -> (properties, required)
OP_FIELDS: dict[str, tuple[dict, list[str]]] = {
    "box": ({"size": vec(3), "at": vec(3), "block": BLOCK, "hollow": BOOL, "floor": BOOL,
             "ceiling": BOOL}, ["size", "block"]),
    "cylinder": ({"at": vec(3), "radius": EXPR, "height": EXPR, "block": BLOCK, "hollow": BOOL,
                  "thickness": EXPR}, ["radius", "height", "block"]),
    "sphere": ({"at": vec(3), "radius": EXPR, "block": BLOCK, "hollow": BOOL, "thickness": EXPR,
                "part": enum("full", "top", "bottom")}, ["radius", "block"]),
    "line": ({"from": vec(3), "to": vec(3), "block": BLOCK}, ["from", "to", "block"]),
    "air": ({"size": vec(3), "at": vec(3)}, ["size"]),
    "translate": ({"of": REF, "by": vec(3)}, ["of", "by"]),
    "rotate": ({"of": REF, "turns": EXPR, "center": vec(2)}, ["of"]),
    "mirror": ({"of": REF, "axis": enum("x", "y", "z"), "plane": EXPR, "keep": BOOL}, ["of"]),
    "array": ({"of": REF, "count": EXPR, "step": vec(3)}, ["of", "count", "step"]),
    "union": ({"inputs": REFS}, ["inputs"]),
    "cut": ({"from": REF, "shape": REF}, ["from", "shape"]),
    "intersect": ({"inputs": REFS}, ["inputs"]),
    "replace": ({"of": REF, "from": {"type": "string"}, "to": BLOCK}, ["of", "to"]),
    "gable_roof": ({"on": REF, "at": vec(3), "size": vec(2), "block": BLOCK, "ridge": BLOCK,
                    "gable": BLOCK, "overhang": EXPR, "axis": enum("x", "z"), "y": EXPR}, []),
    "hip_roof": ({"on": REF, "at": vec(3), "size": vec(2), "block": BLOCK, "ridge": BLOCK,
                  "overhang": EXPR, "y": EXPR}, []),
    "windows": ({"on": REF, "faces": {"type": "array", "items": FACE}, "width": EXPR,
                 "height": EXPR, "sill": EXPR, "spacing": EXPR, "rows": EXPR,
                 "row_height": EXPR, "block": BLOCK}, ["on"]),
    "door": ({"on": REF, "face": FACE, "offset": EXPR, "y": EXPR, "block": BLOCK}, ["on"]),
}


def _node_schema() -> dict:
    alternatives = []
    for op, (props, required) in OP_FIELDS.items():
        alternatives.append({
            "type": "object",
            "properties": {"id": {"type": "string"}, "op": {"type": "string", "enum": [op]},
                           **copy.deepcopy(props)},
            "required": ["op", *required],
            "additionalProperties": False,
        })
    return {"anyOf": alternatives}


def _defs() -> dict:
    return {"node": _node_schema()}


def spec_schema() -> dict:
    """Schema of a full build spec (the first draft)."""
    return {
        "type": "object",
        "properties": {
            "notes": {"type": "string"},
            "name": {"type": "string"},
            "description": {"type": "string"},
            "params": {"type": "object", "additionalProperties": EXPR},
            "nodes": {"type": "array", "items": {"$ref": "#/$defs/node"}, "minItems": 1},
            "output": {"type": "string"},
        },
        "required": ["nodes"],
        "additionalProperties": False,
        "$defs": _defs(),
    }


def patch_schema() -> dict:
    """Schema of a refinement reply: analysis + done flag + small edits."""
    node_id = {"type": "string"}
    edits = {"anyOf": [
        {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["update"]}, "id": node_id,
            "fields": {"type": "object"}},
         "required": ["action", "id", "fields"], "additionalProperties": False},
        {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["replace"]}, "id": node_id,
            "node": {"$ref": "#/$defs/node"}},
         "required": ["action", "id", "node"], "additionalProperties": False},
        {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["add"]}, "node": {"$ref": "#/$defs/node"},
            "after": node_id, "into": node_id},
         "required": ["action", "node"], "additionalProperties": False},
        {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["remove"]}, "id": node_id},
         "required": ["action", "id"], "additionalProperties": False},
    ]}
    return {
        "type": "object",
        "properties": {
            "analysis": {"type": "string"},
            "done": {"type": "boolean"},
            "set": {"type": "object", "additionalProperties": EXPR},
            "edits": {"type": "array", "items": edits},
        },
        "required": ["analysis", "done"],
        "additionalProperties": False,
        "$defs": _defs(),
    }
