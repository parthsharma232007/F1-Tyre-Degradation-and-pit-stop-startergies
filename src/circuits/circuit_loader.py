"""Load the circuit database and pair each circuit with its geometry."""

from __future__ import annotations

from dataclasses import dataclass

from config import settings
from src.circuits.track_geometry import CircuitGeometry, load_geometry


@dataclass
class Circuit:
    id: str
    name: str
    short_name: str
    country: str
    location: str
    length_m: float
    base_lap_time_s: float
    tyre_severity: float
    pit_loss_green_s: float
    track_temp_offset_c: float
    geometry_file: str
    source_circuit_id: str
    pit_loss_sc_s: float = 12.7
    pit_loss_vsc_s: float = 15.7
    geometry: CircuitGeometry | None = None
    geometry_error: str | None = None

    @property
    def display_name(self) -> str:
        return f"{self.short_name} — {self.country}"

    @property
    def track_wear_factor(self) -> float:
        """Legacy alias of :attr:`tyre_severity`."""
        return self.tyre_severity

    @property
    def pit_loss_s(self) -> float:
        """Green-flag TOTAL pit-lane time loss (legacy name)."""
        return self.pit_loss_green_s

    def pit_loss_for(self, flag_state: str = "green") -> float:
        """Total pit loss for the current track state (green / vsc / sc)."""
        return {
            "sc": self.pit_loss_sc_s,
            "safety_car": self.pit_loss_sc_s,
            "vsc": self.pit_loss_vsc_s,
            "virtual_safety_car": self.pit_loss_vsc_s,
        }.get(flag_state, self.pit_loss_green_s)

    def load_geometry(self) -> CircuitGeometry | None:
        try:
            self.geometry = load_geometry(self.geometry_file)
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            self.geometry = None
            self.geometry_error = str(exc)
        return self.geometry


class CircuitDatabase:
    """In-memory circuit database loaded from config/circuits.json."""

    def __init__(self, circuits: list[Circuit]):
        self._circuits = {circuit.id: circuit for circuit in circuits}

    @classmethod
    def load(cls) -> "CircuitDatabase":
        payload = settings.load_circuits_config()
        circuits = [
            Circuit(
                id=item["id"],
                name=item["name"],
                short_name=item["short_name"],
                country=item["country"],
                location=item["location"],
                length_m=float(item["length_m"]),
                base_lap_time_s=float(item["base_lap_time_s"]),
                tyre_severity=float(
                    item.get("tyre_severity", item.get("track_wear_factor", 1.0))
                ),
                pit_loss_green_s=float(
                    item.get("pit_loss_green_s", item.get("pit_loss_s", 22.5))
                ),
                pit_loss_sc_s=float(item.get("pit_loss_sc_s", 12.7)),
                pit_loss_vsc_s=float(item.get("pit_loss_vsc_s", 15.7)),
                track_temp_offset_c=float(item.get("track_temp_offset_c", 0.0)),
                geometry_file=item["geometry_file"],
                source_circuit_id=item.get("source_circuit_id", ""),
            )
            for item in payload["circuits"]
        ]
        return cls(circuits)

    def __iter__(self):
        return iter(self._circuits.values())

    def ids(self) -> list[str]:
        return list(self._circuits)

    def get(self, circuit_id: str) -> Circuit | None:
        return self._circuits.get(circuit_id)

    def require(self, circuit_id: str) -> Circuit:
        circuit = self.get(circuit_id)
        if circuit is None:
            raise KeyError(f"Unknown circuit: {circuit_id}")
        return circuit

    def as_list(self) -> list[Circuit]:
        return list(self._circuits.values())

    def names(self) -> dict[str, str]:
        return {c.id: c.display_name for c in self._circuits.values()}
