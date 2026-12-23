"""Typed access to the tyre compound parameter database."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from config import settings

# Compounds enabled for a race by default.  Intermediate and Wet are part of
# the parameter database so rain strategy works, but they are opt-in.
DEFAULT_COMPOUNDS = ["soft", "medium", "hard"]
RAIN_COMPOUNDS = ["intermediate", "wet"]


@dataclass
class CompoundInfo:
    key: str
    name: str
    code: str
    colour: str
    base_offset_s: float


class TyreConfig:
    def __init__(self, payload: dict):
        self.reference_compound = payload.get("reference_compound", "medium")
        self.notes = payload.get("notes", "")
        self.compounds: dict[str, dict] = payload["compounds"]

    @classmethod
    def load(cls, path: Path | None = None) -> "TyreConfig":
        return cls(settings.load_tyre_parameters(path))

    def keys(self) -> list[str]:
        return list(self.compounds)

    def contains(self, compound: str) -> bool:
        return compound in self.compounds

    def info(self, compound: str) -> CompoundInfo:
        params = self.compounds[compound]
        return CompoundInfo(
            key=compound,
            name=params.get("name", compound.title()),
            code=params.get("code", compound[:1].upper()),
            colour=params.get("colour", "#9AA0A6"),
            base_offset_s=params["base_offset_s"],
        )

    def label(self, compound: str) -> str:
        return self.info(compound).name

    def default_available(self) -> list[str]:
        return [c for c in DEFAULT_COMPOUNDS if c in self.compounds]
