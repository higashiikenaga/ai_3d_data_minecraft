"""Prompts for the VLM design loop (English works best for small local models)."""

SPEC_REFERENCE = """\
You design Minecraft builds as a JSON node graph that a program turns into blocks.

COORDINATES: +x east, +y up, +z south. Units are blocks. The ground is y=0.

SPEC FORMAT:
{"params": {"w": 11, ...}, "nodes": [ {"id": "...", "op": "...", ...}, ... ], "output": "id"}
- Nodes run top to bottom. A node with "id" can be referenced by later nodes.
- The last node (or "output") is the result. Usually finish with a "union" of the parts.
- Children: a reference "of": "walls" OR an inline node "of": {"op": "box", ...}.
- Number fields accept expressions: "w*2+1", "floor_h*floors", "max(w,d)", "a if a>3 else 3".
  Names: params, and finished nodes' dimensions <id>.x0 y0 z0 x1 y1 z1 w h d.
  Inside an "array" inline child, "i" is the repeat index (0, 1, ...).
- Blocks: plain Minecraft ids like "stone_bricks", "spruce_planks", "oak_log[axis=y]", "glass".
- In "union", later inputs overwrite earlier ones; the block "air" deletes.

OPS:
box        size:[w,h,d] at:[x,y,z] (min corner, default [0,0,0]) block hollow(bool)
           floor(bool,true) ceiling(bool,true)   -- hollow keeps walls (+floor/ceiling)
cylinder   at:[cx,y,cz] (base center) radius height block hollow thickness
sphere     at:[cx,cy,cz] radius block hollow thickness part:"full"|"top"|"bottom"
line       from:[x,y,z] to:[x,y,z] block
air        size at                         -- carving volume, put late in a union
translate  of by:[dx,dy,dz]
rotate     of turns (90 deg clockwise from above, stairs/doors rotate too) center:[cx,cz]
mirror     of axis:"x"|"y"|"z" plane keep(bool,true)
array      of count step:[dx,dy,dz]
union      inputs:[...]
cut        from shape                      -- remove shape's positions from "from"
intersect  inputs:[a, b, ...]
replace    of from:"block"|"*" to:"block"
gable_roof on:"walls" (or at:[x,y,z] + size:[w,d]) block:"<wood>_stairs" gable:"<block>"
           ridge:"<block>" overhang(1) axis:"x"|"z"     -- pitched roof, stairs auto-oriented
hip_roof   on (or at + size:[w,d]) block:"<x>_stairs" ridge overhang -- slopes on 4 sides
windows    on:"walls" faces:["north","south","east","west"] width(1) height(2) sill(2)
           spacing(2) rows(1) row_height block("glass")  -- put after the walls in the union
door       on:"walls" face:"south" offset(0) block("oak_door")

EXAMPLE (2-floor house):
{"params": {"w": 11, "d": 9, "floor_h": 4, "floors": 2},
 "nodes": [
  {"id": "walls", "op": "box", "size": ["w", "floor_h*floors+1", "d"], "hollow": true,
   "ceiling": false, "block": "stone_bricks"},
  {"id": "floors", "op": "array", "count": "floors-1", "step": [0, "floor_h", 0],
   "of": {"op": "box", "at": [1, "floor_h", 1], "size": ["w-2", 1, "d-2"], "block": "spruce_planks"}},
  {"id": "win", "op": "windows", "on": "walls", "rows": "floors", "row_height": "floor_h"},
  {"id": "door", "op": "door", "on": "walls", "face": "south"},
  {"id": "roof", "op": "gable_roof", "on": "walls", "block": "spruce_stairs", "gable": "spruce_planks"},
  {"id": "out", "op": "union", "inputs": ["walls", "floors", "win", "door", "roof"]}
 ]}

RULES: reply with the spec as JSON (one ```json code block if you are not forced into JSON mode).
Keep the build under about 64 blocks on each side. Prefer params for main dimensions. Use real
block ids. A short "notes" string at the top of the spec may state your plan; it is ignored.

REFINING: when asked to improve a build, do NOT rewrite the whole spec. Reply with a small patch:
{"analysis": "1-3 short sentences: the most important differences",
 "done": false,
 "set": {"w": 13},
 "edits": [
   {"action": "update", "id": "roof", "fields": {"block": "dark_oak_stairs", "overhang": 2}},
   {"action": "replace", "id": "roof", "node": {"op": "hip_roof", "on": "walls", "block": "oak_stairs"}},
   {"action": "add", "node": {"id": "chimney", "op": "box", "at": [8, 8, 2], "size": [1, 5, 1],
    "block": "bricks"}, "after": "roof", "into": "out"},
   {"action": "remove", "id": "door"}]}
- "set" changes or adds params. "edits" run in order and address top-level node ids only.
- update: merge "fields" into the node (null deletes a field). replace: swap the whole node.
- add: needs a new unique id; "after" picks the position (default: just before the last node);
  "into" appends the new id to that union's "inputs" so it appears in the result.
- remove: also removes the id from unions. The output node cannot be removed.
- If the render already matches the target well, reply {"analysis": "...", "done": true}.
"""

INITIAL = """\
Design this Minecraft build: "{prompt}"
{reference_note}
Think briefly about the main parts (body, roof, openings, details, materials), then output the spec.
"""

REFERENCE_NOTE = "The image is a concept picture of the target. Match its overall shape, " \
                 "proportions, materials and colors."

CRITIQUE = """\
Iteration {iteration}. Target: "{prompt}".
{images_note}
Here is the current spec:
```json
{spec}
```
Stats: {stats}.
Compare the render with the target. In "analysis" name the 1-3 most important differences
(shape, proportions, roof, openings, materials/colors, missing parts). Then fix them with a
small patch (set / edits). If it already matches well, reply with done=true and no edits.
"""

IMAGES_BOTH = "Image 1 is the target concept, image 2 is a render of the current build " \
              "(isometric view from the south-east)."
IMAGES_RENDER = "The image is a render of the current build (isometric view from the south-east)."

REPAIR = """\
The spec failed to build: {error}
Fix it and reply with the full corrected spec as JSON.
"""

REPAIR_PATCH = """\
That reply could not be applied: {error}
Reply again with a corrected patch (or done=true if no change is needed).
"""
