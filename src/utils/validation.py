"""Race configuration validation shared by the UI and the race engine."""

from __future__ import annotations

from dataclasses import dataclass

from config import settings


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]

    def raise_if_invalid(self) -> None:
        if not self.ok:
            raise ValueError("; ".join(self.errors))


def validate_race_configuration(
    circuit_id: str | None,
    total_laps: int,
    available_compounds: list[str],
    starting_compound: str,
    starting_weather: str,
    tyre_parameters: dict[str, dict],
) -> ValidationResult:
    """Validate user configuration before a race starts.

    The rules are intentionally explicit so the UI can show every problem at
    once rather than failing on the first one.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not circuit_id:
        errors.append("Select a circuit.")
    else:
        circuit_ids = {c["id"] for c in settings.load_circuits_config()["circuits"]}
        if circuit_id not in circuit_ids:
            errors.append(f"Unknown circuit '{circuit_id}'.")

    if not isinstance(total_laps, int) or isinstance(total_laps, bool):
        errors.append("Race distance must be a whole number of laps.")
    elif total_laps < settings.MIN_RACE_LAPS or total_laps > settings.MAX_RACE_LAPS:
        errors.append(
            f"Race distance must be between {settings.MIN_RACE_LAPS} and "
            f"{settings.MAX_RACE_LAPS} laps."
        )
    elif total_laps < 5:
        warnings.append("Races shorter than 5 laps leave little room for pit strategy.")

    known = set(tyre_parameters)
    if not available_compounds:
        errors.append("Enable at least one tyre compound.")
    unknown = [c for c in available_compounds if c not in known]
    if unknown:
        errors.append(f"Unknown compound(s): {', '.join(unknown)}.")
    if len(set(available_compounds)) != len(available_compounds):
        errors.append("Available compounds must be unique.")

    if starting_compound not in available_compounds:
        errors.append("The starting compound must be one of the available compounds.")

    if starting_weather not in settings.WEATHER_LABELS:
        errors.append(f"Unknown weather condition '{starting_weather}'.")

    # A race must have enough laps for the strategy engine to consider a stop.
    if total_laps < 3 and len(set(available_compounds)) > 1:
        warnings.append("Very short race: strategy comparison will be limited.")

    return ValidationResult(ok=not errors, errors=errors, warnings=warnings)
