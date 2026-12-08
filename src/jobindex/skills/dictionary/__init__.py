"""Skill dictionary build artefacts, ID registry and loader (Gate 2 T1)."""

from jobindex.skills.dictionary.loader import Dictionary, load_dictionary
from jobindex.skills.dictionary.normalize import NORMALIZATION_VERSION, normalize_surface

__all__ = ["NORMALIZATION_VERSION", "Dictionary", "load_dictionary", "normalize_surface"]
