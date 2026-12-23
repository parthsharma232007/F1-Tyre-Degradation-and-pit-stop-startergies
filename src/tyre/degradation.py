"""Tyre degradation mathematics (pure functions, easy to test).

Model
-----
A tyre of age ``a`` (completed laps on the set) loses this much lap time:

    loss(a) = alpha * a + beta * a^2 + gamma * max(0, a - cliff_age)^2

and alpha is built per circuit, compound and temperature:

    alpha = alpha_base * severity * driver_factor * car_factor
            + 0.0017 * (track_temp_C - 35)

* ``alpha_base`` – fuel-corrected loss per lap of a fresh set (s/lap).
* ``severity``   – circuit multiplier; the median circuit is 1.0, low-energy
                   street circuits are below 1.0, Bahrain/Barcelona above.
* ``beta``       – mild curvature, so wear speeds up with age (softer = larger).
* ``gamma``      – small extra slope past the compound's working range; kept
                   small on purpose so the "cliff" is a soft rise, not a drop.

Useful life comes from pace loss, not from a guessed maximum lap count: the
first age whose loss reaches ``DEG_LOSS_LIMIT_S`` (1.8 s/lap by default),
capped by a compound safety cap.

Every coefficient comes from ``config/tyre_parameters.json``; the circuit
multiplier comes from ``config/circuits.json``.  Nothing here is a hardcoded
lap time.
"""

from __future__ import annotations

from config import settings

# Float tolerance so the search finds the first age at or above the limit.
_EPS = 1e-9


def temperature_alpha_term(track_temp_c: float) -> float:
    """Extra alpha (s/lap) caused by running away from the reference track temperature."""
    return settings.TRACK_TEMP_ALPHA_PER_C * (
        track_temp_c - settings.REFERENCE_TRACK_TEMP_C
    )


def compound_alpha_s_per_lap(
    parameters: dict,
    severity: float,
    track_temp_c: float,
    driver_factor: float | None = None,
    car_factor: float | None = None,
    weather_wear_factor: float = 1.0,
) -> float:
    """Fuel-corrected degradation slope (s/lap) for one compound in these conditions."""
    driver = settings.DRIVER_WEAR_FACTOR if driver_factor is None else driver_factor
    car = settings.CAR_WEAR_FACTOR if car_factor is None else car_factor
    base = parameters["alpha_s_per_lap"] * severity * driver * car
    alpha = base + temperature_alpha_term(track_temp_c)
    # A wet track cools the rubber and slows the wear; keep the pressure physical.
    alpha *= max(0.0, weather_wear_factor)
    return max(0.0, alpha)


def degradation_loss_s(
    age_laps: float,
    alpha: float,
    beta: float,
    gamma: float,
    cliff_age: float,
) -> float:
    """Total estimated lap-time loss (s) caused by degradation at this tyre age."""
    if age_laps <= 0:
        return 0.0
    linear = alpha * age_laps
    curvature = beta * age_laps**2
    past_cliff = max(0.0, age_laps - cliff_age)
    return linear + curvature + gamma * past_cliff**2


def degradation_rate_s_per_lap(
    age_laps: float, alpha: float, beta: float, gamma: float, cliff_age: float
) -> float:
    """Derivative of the loss curve: seconds lost per extra lap at this age."""
    age = max(0.0, age_laps)
    rate = alpha + 2.0 * beta * age
    if age > cliff_age:
        rate += 2.0 * gamma * (age - cliff_age)
    return rate


def useful_life_laps(
    alpha: float,
    beta: float,
    gamma: float,
    cliff_age: float,
    loss_limit: float | None = None,
    life_cap: int | None = None,
) -> int:
    """First tyre age whose loss reaches the pace-loss limit, capped for safety.

    The search is one lap at a time and bounded, so it is easy to check and it
    always agrees with :func:`degradation_loss_s`.
    """
    limit = settings.DEG_LOSS_LIMIT_S if loss_limit is None else loss_limit
    cap = life_cap if life_cap is not None else 120
    for age in range(1, max(1, cap) + 1):
        if degradation_loss_s(age, alpha, beta, gamma, cliff_age) >= limit - _EPS:
            return age
    return max(1, cap)


def health_percentage(age_laps: float, useful_life: int) -> float:
    """Share of the tyre's useful life still left (100..0)."""
    if useful_life <= 0:
        return 0.0
    return max(0.0, min(100.0, 100.0 * (1.0 - age_laps / useful_life)))


def wear_percentage(age_laps: float, useful_life: int) -> float:
    """Wear is simply the part of the useful life already used (0..100)."""
    return 100.0 - health_percentage(age_laps, useful_life)


def remaining_useful_laps(age_laps: float, useful_life: int) -> int:
    """Laps left before the set reaches the pace-loss limit."""
    return max(0, int(round(useful_life - age_laps)))


def wet_grip_penalty_s(parameters: dict, weather_condition: str) -> float:
    """Grip penalty for running this compound in the current weather."""
    penalties = parameters.get("wet_grip_penalty_s", {})
    return float(penalties.get(weather_condition, 0.0))


def warmup_penalty_s(parameters: dict, age_laps: float) -> float:
    """Extra time on the first laps of a set while the tyre reaches temperature.

    The full penalty applies on the out-lap and fades linearly to zero over
    ``WARMUP_LAPS`` laps.
    """
    full = float(parameters.get("warmup_penalty_s", 0.0))
    if full <= 0 or age_laps >= settings.WARMUP_LAPS:
        return 0.0
    return full * (1.0 - max(0.0, age_laps) / settings.WARMUP_LAPS)
