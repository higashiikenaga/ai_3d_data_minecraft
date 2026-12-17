"""Apply a small refinement patch to a node spec.

Patch format (all keys optional except for the ones noted in the schema):
    {"set": {"w": 13},                                   # change/add params
     "edits": [
       {"action": "update",  "id": "roof", "fields": {"block": "dark_oak_stairs", "overhang": null}},
       {"action": "replace", "id": "roof", "node": {...}},
       {"action": "add",     "node": {"id": "chimney", ...}, "after": "roof", "into": "out"},
       {"action": "remove",  "id": "door"}]}
Only top-level nodes are addressable. ``null`` in "fields" deletes a field.
"""

from __future__ import annotations

import copy


class PatchError(ValueError):
    pass


def _index(spec: dict, node_id, what: str = "id") -> int:
    ids = [n.get("id") for n in spec["nodes"]]
    if node_id not in ids:
        known = ", ".join(str(i) for i in ids if i) or "(none)"
        raise PatchError(f"{what} {node_id!r} is not a top-level node; available ids: {known}")
    return ids.index(node_id)


def _output_id(spec: dict):
    return spec.get("output") or spec["nodes"][-1].get("id")


def apply_patch(spec: dict, patch: dict) -> dict:
    """Return a new spec with the patch applied (the input is not modified)."""
    if not isinstance(patch, dict):
        raise PatchError("a patch must be a JSON object")
    new = copy.deepcopy(spec)
    nodes = new["nodes"]

    params = patch.get("set") or {}
    if not isinstance(params, dict):
        raise PatchError("'set' must be an object of param values")
    if params:
        new.setdefault("params", {}).update(params)

    edits = patch.get("edits") or []
    if not isinstance(edits, list):
        raise PatchError("'edits' must be a list")
    for n, edit in enumerate(edits, 1):
        if not isinstance(edit, dict):
            raise PatchError(f"edit #{n} must be an object")
        action = edit.get("action")
        label = f"edit #{n} ({action})"
        try:
            if action == "update":
                node = nodes[_index(new, edit.get("id"))]
                fields = edit.get("fields")
                if not isinstance(fields, dict) or not fields:
                    raise PatchError("'fields' must be a non-empty object")
                if "id" in fields:
                    raise PatchError("the id of a node cannot be changed")
                for key, value in fields.items():
                    if value is None:
                        node.pop(key, None)
                    else:
                        node[key] = value
            elif action == "replace":
                i = _index(new, edit.get("id"))
                node = copy.deepcopy(edit.get("node"))
                if not isinstance(node, dict) or "op" not in node:
                    raise PatchError("'node' must be a node object with an 'op'")
                node["id"] = edit["id"]
                nodes[i] = node
            elif action == "add":
                node = copy.deepcopy(edit.get("node"))
                if not isinstance(node, dict) or "op" not in node:
                    raise PatchError("'node' must be a node object with an 'op'")
                if not node.get("id"):
                    raise PatchError("a new node needs an 'id'")
                if node["id"] in [x.get("id") for x in nodes]:
                    raise PatchError(f"id {node['id']!r} already exists")
                if edit.get("after") is not None:
                    pos = _index(new, edit["after"], "after") + 1
                else:  # before the final (output) node
                    pos = max(len(nodes) - 1, 0)
                nodes.insert(pos, node)
                if edit.get("into") is not None:
                    target = nodes[_index(new, edit["into"], "into")]
                    if not isinstance(target.get("inputs"), list):
                        raise PatchError(f"{edit['into']!r} has no 'inputs' list (use a union)")
                    target["inputs"].append(node["id"])
                    if _index(new, edit["into"]) < nodes.index(node):
                        raise PatchError(f"the new node must come before {edit['into']!r}; "
                                         "use 'after' with an earlier node")
            elif action == "remove":
                node_id = edit.get("id")
                i = _index(new, node_id)
                if node_id == _output_id(new):
                    raise PatchError("the output node cannot be removed; edit or replace it")
                del nodes[i]
                for other in nodes:  # also drop it from union / intersect inputs
                    if isinstance(other.get("inputs"), list):
                        other["inputs"] = [x for x in other["inputs"] if x != node_id]
            else:
                raise PatchError("'action' must be update, replace, add or remove")
        except PatchError as e:
            raise PatchError(f"{label}: {e}") from None

    if new == spec:
        raise PatchError("the patch changes nothing")
    return new
