"""Geometry-nodes style procedural builder for Minecraft.

A build is a JSON graph of nodes (box, gable_roof, windows, array, cut, ...)
evaluated block-by-block. See docs/NODES.md for the full reference.
"""

from .engine import BuildError, build, build_to_schem, load_spec
from .shape import Shape

__all__ = ["BuildError", "Shape", "build", "build_to_schem", "load_spec"]
