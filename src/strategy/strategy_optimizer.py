"""Pit-stop strategy optimisation engine.

Purpose
-------
Given the shared race state (lap, tyres, weather, fuel, available compounds)
and the pit-loss assumption, evaluate every feasible plan from the current lap
to the flag and recommend the best action.

Method
------
A plan is described by the current stint plus a sequence of fresh stints:

    stay out:    current tyres ..................... flag
    pit lap p:   current tyres ... p | fresh C1 ... flag
    two stops:   current tyres ... p | C1 ... q | C2 ... flag
    three stops: the same idea with three pit laps

The objective is TOTAL RACE TIME to the flag:

    total = sum of every predicted lap time
          + number of stops * pit-loss (total green-flag pit-lane loss)
          + warm-up penalties (already inside the lap time)

Every lap is priced with the *same* LapSimulator the race engine uses, so the
predicted race time is a forecast of exactly what the simulator will do under
unchanged conditions.

Rules that make a plan illegal (not just slower):

* a dry race must use at least two different dry compounds (two-compound rule),
* every stint must be at least ``MIN_STINT_LAPS`` long,
* a stint may not run past its compound's useful life (pace-loss limit).

One-stop and no-stop plans are always enumerated exhaustively.  Two-stop pit
laps are sampled every second lap on very long searches and three-stop pit
laps every fourth lap, so the dashboard stays responsive.
"""

from __future__ import annotations

from config import settings
from src.models.strategy_result import StrategyAnalysis, StrategyResult
from src.simulation.lap_simulator import LapSimulator
from src.strategy import pit_strategy
from src.tyre.tyre_model import TyreModel

TOP_STRATEGIES = 10
# Above this many candidate pit laps, two-stop pit laps are sampled.
SAMPLING_THRESHOLD = 65
# Pit laps within this many seconds of the fastest plan form the pit window.
PIT_WINDOW_TOLERANCE_S = 1.0
DRY_COMPOUNDS = ("soft", "medium", "hard")


class StrategyOptimizer:
    def __init__(
        self,
        tyre_model: TyreModel,
        lap_simulator: LapSimulator,
        available_compounds: list[str],
        total_laps: int,
        pit_loss_s: float,
        min_stint_laps: int | None = None,
        max_stops: int | None = None,
        enforce_two_compound_rule: bool = True,
    ):
        self.tyre_model = tyre_model
        self.lap_simulator = lap_simulator
        self.available_compounds = list(available_compounds)
        self.total_laps = total_laps
        self.pit_loss_s = pit_loss_s
        self.min_stint_laps = (
            settings.MIN_STINT_LAPS if min_stint_laps is None else min_stint_laps
        )
        self.max_stops = settings.MAX_STOPS if max_stops is None else max_stops
        self.enforce_two_compound_rule = enforce_two_compound_rule

    # ------------------------------------------------------------ utilities
    def _compound_names(self, sequence: list[str] | tuple[str, ...]) -> list[str]:
        return [self.tyre_model.compound_name(c) for c in sequence]

    def _name_plan(self, compounds: list[str] | tuple[str, ...], pit_laps: list[int] | tuple[int, ...]) -> str:
        names = " → ".join(self._compound_names(compounds))
        if not pit_laps:
            return f"No further stops ({names})"
        count = len(pit_laps)
        label = (
            "One-stop"
            if count == 1
            else "Two-stop"
            if count == 2
            else "Three-stop"
            if count == 3
            else f"{count}-stop"
        )
        stops = "stop" if count == 1 else "stops"
        laps = ", ".join(f"L{lap}" for lap in pit_laps)
        return f"{label}: {names} ({count} {stops}, {laps})"

    def _to_result(self, candidate: dict) -> StrategyResult:
        return StrategyResult(
            name=self._name_plan(candidate["compounds"], candidate["pit_laps"]),
            compounds=list(candidate["compounds"]),
            compound_names=self._compound_names(candidate["compounds"]),
            pit_laps=list(candidate["pit_laps"]),
            stint_lengths=list(candidate.get("stints", [])),
            predicted_total_time_s=candidate["time"],
            pit_loss_s=self.pit_loss_s * len(candidate["pit_laps"]),
            tyre_loss_s=candidate["tyre_loss"],
            stops=len(candidate["pit_laps"]),
            is_feasible=candidate["feasible"] and candidate["legal"],
            note=candidate["note"],
        )

    def _dry_set(self, compounds) -> set[str]:
        return {c for c in compounds if c in DRY_COMPOUNDS}

    def _check_legality(
        self, compounds: tuple[str, ...], used_compounds: list[str]
    ) -> tuple[bool, str]:
        """Two-compound rule for a dry race."""
        if not self.enforce_two_compound_rule:
            return True, ""
        available_dry = self._dry_set(self.available_compounds)
        if len(available_dry) < settings.DRY_COMPOUNDS_REQUIRED:
            return True, ""
        if len(self._dry_set(compounds) | self._dry_set(used_compounds)) >= (
            settings.DRY_COMPOUNDS_REQUIRED
        ):
            return True, ""
        return False, "Two-compound rule not met (a dry race needs two dry compounds)"

    def _stint_lengths_ok(self, stints: list[int]) -> bool:
        return all(length >= self.min_stint_laps for length in stints)

    # ---------------------------------------------------------- prediction
    def _fresh_curves(self, weather) -> dict[str, dict[int, tuple[list[float], list[float]]]]:
        """Cumulative time and tyre loss for a fresh set starting at each lap.

        ``curves[compound][start_lap] = (time_sums, loss_sums)`` where index
        ``k`` holds the total of ``k`` laps on those tyres.
        """
        curves: dict[str, dict[int, tuple[list[float], list[float]]]] = {}
        for compound in self.available_compounds:
            per_start = {}
            for start in range(1, self.total_laps + 1):
                max_laps = self.total_laps - start + 1
                time_sums = [0.0]
                loss_sums = [0.0]
                for k in range(1, max_laps + 1):
                    breakdown = self.lap_simulator.lap_time(
                        lap_number=start + k - 1,
                        compound=compound,
                        tyre_age=k - 1,
                        weather=weather,
                    )
                    time_sums.append(time_sums[-1] + breakdown.lap_time_s)
                    loss_sums.append(
                        loss_sums[-1] + breakdown.degradation_s + breakdown.wet_penalty_s
                    )
                per_start[start] = (time_sums, loss_sums)
            curves[compound] = per_start
        return curves

    def _continuing_curves(
        self, current_lap: int, current_compound: str, current_age: int, weather
    ) -> tuple[list[float], list[float]]:
        """Cumulative time/loss for continuing the current tyres to each lap."""
        time_sums = [0.0]
        loss_sums = [0.0]
        for lap in range(current_lap + 1, self.total_laps + 1):
            age = current_age + (lap - current_lap - 1)
            breakdown = self.lap_simulator.lap_time(lap, current_compound, age, weather)
            time_sums.append(time_sums[-1] + breakdown.lap_time_s)
            loss_sums.append(loss_sums[-1] + breakdown.degradation_s + breakdown.wet_penalty_s)
        return time_sums, loss_sums

    # --------------------------------------------------------------- analyse
    def analyse(
        self,
        current_lap: int,
        current_compound: str,
        current_age: int,
        weather,
        used_compounds: list[str] | None = None,
    ) -> StrategyAnalysis:
        used = list(used_compounds or [current_compound])
        dry_rule_active = (
            self.enforce_two_compound_rule
            and not getattr(weather, "is_wet", False)
            and len(self._dry_set(self.available_compounds))
            >= settings.DRY_COMPOUNDS_REQUIRED
        )
        rule_met = (
            len(self._dry_set(used)) >= settings.DRY_COMPOUNDS_REQUIRED
            if dry_rule_active
            else True
        )

        if current_lap >= self.total_laps:
            empty = StrategyResult(
                name="Race complete",
                compounds=[current_compound],
                compound_names=self._compound_names([current_compound]),
                pit_laps=[],
                stint_lengths=[],
                predicted_total_time_s=0.0,
            )
            return StrategyAnalysis(
                strategies=[],
                decision=pit_strategy.build_decision(
                    current_lap=current_lap,
                    current_compound=current_compound,
                    current_compound_name=self.tyre_model.compound_name(current_compound),
                    current_age=current_age,
                    current_loss_s=0.0,
                    weather_label=getattr(weather, "label", "Dry"),
                    best_now=None,
                    best_stay=empty,
                    best_now_by_compound={},
                    total_laps=self.total_laps,
                    pit_loss_s=self.pit_loss_s,
                ),
                fastest=None,
                current_plan=empty,
                two_compound_rule_met=rule_met,
            )

        curves = self._fresh_curves(weather)
        cont_time, cont_loss = self._continuing_curves(
            current_lap, current_compound, current_age, weather
        )

        loss_cache: dict[tuple[str, int], float] = {}
        life_cache: dict[str, int] = {}

        def end_loss(compound: str, age: int) -> float:
            key = (compound, age)
            value = loss_cache.get(key)
            if value is None:
                value = self.tyre_model.degradation_loss_s(compound, age, weather)
                loss_cache[key] = value
            return value

        def life_of(compound: str) -> int:
            value = life_cache.get(compound)
            if value is None:
                value = self.tyre_model.useful_life_laps(compound, weather)
                life_cache[compound] = value
            return value

        def window_check(stints: list[tuple[str, int]]) -> tuple[bool, str]:
            """Check each stint against its compound's useful life."""
            worst_loss = 0.0
            for compound, end_age in stints:
                loss = end_loss(compound, max(end_age, 0))
                if loss > worst_loss:
                    worst_loss = loss
                if loss > settings.DEG_LOSS_LIMIT_S:
                    return False, (
                        f"Runs past the tyre's useful life ({worst_loss:.1f}s loss)"
                    )
            return True, ""

        def cont(lap: int) -> tuple[float, float]:
            return cont_time[lap - current_lap], cont_loss[lap - current_lap]

        def fresh(compound: str, start_lap: int, stint_laps: int) -> tuple[float, float]:
            time_sums, loss_sums = curves[compound][start_lap]
            return time_sums[stint_laps], loss_sums[stint_laps]

        def make(
            compounds: tuple[str, ...],
            pit_laps: tuple[int, ...],
            time_s: float,
            tyre_loss_s: float,
            stints: list[int],
            tyre_windows: list[tuple[str, int]],
        ) -> dict:
            legal, illegal_note = self._check_legality(compounds, used)
            window_ok, window_note = window_check(tyre_windows)
            stint_ok = self._stint_lengths_ok(stints)
            note = illegal_note or window_note
            if not stint_ok:
                note = f"Stint shorter than the {self.min_stint_laps}-lap minimum"
            return {
                "compounds": compounds,
                "pit_laps": pit_laps,
                "time": time_s,
                "tyre_loss": tyre_loss_s,
                "stints": stints,
                "feasible": window_ok and stint_ok,
                "legal": legal if stint_ok else False,
                "note": note,
            }

        candidates: list[dict] = []

        # --- no further stops ------------------------------------------------
        total_no_stop = self.total_laps - current_lap
        candidates.append(
            make(
                (current_compound,),
                (),
                cont_time[-1],
                cont_loss[-1],
                [current_age + total_no_stop],
                [(current_compound, current_age + total_no_stop)],
            )
        )

        # --- one stop --------------------------------------------------------
        first_pit_laps = list(range(max(1, current_lap), self.total_laps))
        for pit_lap in first_pit_laps:
            base_time, base_loss = cont(pit_lap)
            first_stint = current_age + (pit_lap - current_lap)
            for compound in self.available_compounds:
                stint_laps = self.total_laps - pit_lap
                fresh_time, fresh_loss = fresh(compound, pit_lap + 1, stint_laps)
                candidates.append(
                    make(
                        (current_compound, compound),
                        (pit_lap,),
                        base_time + self.pit_loss_s + fresh_time,
                        base_loss + fresh_loss,
                        [first_stint, stint_laps],
                        [(current_compound, first_stint), (compound, stint_laps)],
                    )
                )

        # --- two stops -------------------------------------------------------
        pit_candidates = (
            first_pit_laps[::2]
            if len(first_pit_laps) > SAMPLING_THRESHOLD
            else first_pit_laps
        )
        for first_index, first_lap in enumerate(pit_candidates):
            base_time, base_loss = cont(first_lap)
            first_stint = current_age + (first_lap - current_lap)
            for second_lap in pit_candidates[first_index + 1:]:
                middle_laps = second_lap - first_lap
                last_laps = self.total_laps - second_lap
                if middle_laps < 1 or last_laps < 1:
                    continue
                if min(middle_laps, last_laps) < self.min_stint_laps:
                    continue
                for first_compound in self.available_compounds:
                    t1, l1 = fresh(first_compound, first_lap + 1, middle_laps)
                    for second_compound in self.available_compounds:
                        t2, l2 = fresh(second_compound, second_lap + 1, last_laps)
                        candidates.append(
                            make(
                                (current_compound, first_compound, second_compound),
                                (first_lap, second_lap),
                                base_time + t1 + t2 + 2 * self.pit_loss_s,
                                base_loss + l1 + l2,
                                [first_stint, middle_laps, last_laps],
                                [
                                    (current_compound, first_stint),
                                    (first_compound, middle_laps),
                                    (second_compound, last_laps),
                                ],
                            )
                        )

        # --- three stops (severe wear or a cheap stop only wins here) --------
        if self.max_stops >= 3 and self.total_laps - current_lap >= 4 * self.min_stint_laps:
            step = max(4, (self.total_laps - current_lap) // 12)
            coarse = first_pit_laps[::step]
            for first_index, first_lap in enumerate(coarse[:-2]):
                base_time, base_loss = cont(first_lap)
                first_stint = current_age + (first_lap - current_lap)
                for second_index in range(first_index + 1, len(coarse) - 1):
                    second_lap = coarse[second_index]
                    middle_laps = second_lap - first_lap
                    if middle_laps < self.min_stint_laps:
                        continue
                    for third_index in range(second_index + 1, len(coarse)):
                        third_lap = coarse[third_index]
                        last_middle = third_lap - second_lap
                        final_laps = self.total_laps - third_lap
                        if final_laps < self.min_stint_laps:
                            continue
                        if last_middle < self.min_stint_laps:
                            continue
                        for first_compound in self.available_compounds:
                            t1, l1 = fresh(first_compound, first_lap + 1, middle_laps)
                            for second_compound in self.available_compounds:
                                t2, l2 = fresh(second_compound, second_lap + 1, last_middle)
                                for third_compound in self.available_compounds:
                                    t3, l3 = fresh(third_compound, third_lap + 1, final_laps)
                                    candidates.append(
                                        make(
                                            (
                                                current_compound,
                                                first_compound,
                                                second_compound,
                                                third_compound,
                                            ),
                                            (first_lap, second_lap, third_lap),
                                            base_time
                                            + t1
                                            + t2
                                            + t3
                                            + 3 * self.pit_loss_s,
                                            base_loss + l1 + l2 + l3,
                                            [
                                                first_stint,
                                                middle_laps,
                                                last_middle,
                                                final_laps,
                                            ],
                                            [
                                                (current_compound, first_stint),
                                                (first_compound, middle_laps),
                                                (second_compound, last_middle),
                                                (third_compound, final_laps),
                                            ],
                                        )
                                    )

        # --- ranking ---------------------------------------------------------
        legal_feasible = [c for c in candidates if c["legal"] and c["feasible"]]
        if legal_feasible:
            ranked_pool = legal_feasible
        else:
            legal_only = [c for c in candidates if c["legal"]]
            ranked_pool = legal_only or candidates

        # A team only adds a stop when the tyres cannot make the distance.  If a
        # plan with fewer stops is legal within the useful-life limit, the
        # extra-stop plans are dropped; three stops therefore appear only with
        # severe wear or when the rules make two stops impossible.
        fewer_stops_exist = any(
            len(c["pit_laps"]) < self.max_stops for c in ranked_pool
        )
        if fewer_stops_exist:
            ranked_pool = [
                c for c in ranked_pool if len(c["pit_laps"]) < self.max_stops
            ]
        ranked = sorted(ranked_pool, key=lambda c: c["time"])
        fastest_candidate = ranked[0]
        fastest = self._to_result(fastest_candidate)

        display_candidates: list[dict] = []
        seen: set[tuple] = set()

        def add(candidate: dict) -> None:
            key = (candidate["compounds"], candidate["pit_laps"])
            if key not in seen:
                seen.add(key)
                display_candidates.append(candidate)

        add(fastest_candidate)
        # Guarantee the best plan of each stop count is visible.
        best_by_stops: dict[int, StrategyResult | None] = {}
        for stops in range(0, self.max_stops + 1):
            by_stops = [c for c in ranked if len(c["pit_laps"]) == stops]
            best_by_stops[stops] = self._to_result(by_stops[0]) if by_stops else None
            if by_stops:
                add(by_stops[0])
        # Then show the fastest plan of each distinct set of compounds fitted
        # at the stops, so the table offers real choices instead of the same
        # sequence at three nearby pit laps.
        used_sequences: set[tuple] = set()
        for candidate in ranked:
            if len(display_candidates) >= TOP_STRATEGIES:
                break
            key = tuple(candidate["compounds"][1:])
            if key in used_sequences:
                continue
            used_sequences.add(key)
            add(candidate)
        # Finally fill any remaining slots with the fastest plans left.
        for candidate in ranked:
            if len(display_candidates) >= TOP_STRATEGIES:
                break
            add(candidate)

        display_candidates.sort(key=lambda c: c["time"])
        strategies: list[StrategyResult] = []
        for candidate in display_candidates:
            result = self._to_result(candidate)
            result.predicted_gap_s = result.predicted_total_time_s - fastest.predicted_total_time_s
            result.is_fastest = result.predicted_total_time_s == fastest.predicted_total_time_s and not strategies
            strategies.append(result)
        fastest.is_fastest = True
        current_plan = self._to_result(candidates[0])

        # --- pit window: first stops within 1 s of the optimum ---------------
        best_by_first_lap: dict[int, float] = {}
        for candidate in ranked:
            if not candidate["pit_laps"]:
                continue
            first = candidate["pit_laps"][0]
            existing = best_by_first_lap.get(first)
            if existing is None or candidate["time"] < existing:
                best_by_first_lap[first] = candidate["time"]
        window_laps = [
            lap
            for lap, time_s in best_by_first_lap.items()
            if time_s <= fastest.predicted_total_time_s + PIT_WINDOW_TOLERANCE_S
        ]
        pit_window_laps = (min(window_laps), max(window_laps)) if window_laps else None

        # --- break-even ------------------------------------------------------
        # Break-even uses a realistic stop age, not lap 1: the gain from fresh
        # tyres only exists once the old set has worn.
        life_now = self.tyre_model.useful_life_laps(current_compound, weather)
        reference_age = max(float(current_age), round(life_now * 0.75))
        gain = self.tyre_model.fresh_tyre_gain_per_lap(
            current_compound,
            reference_age,
            weather,
            horizon_laps=max(5, min(20, self.total_laps - current_lap)),
        )
        break_even = self.pit_loss_s / gain if gain > 0.05 else None

        one_stop = best_by_stops.get(1)
        two_stop = best_by_stops.get(2)

        # --- dynamic decision ------------------------------------------------
        pit_now = [c for c in ranked if c["pit_laps"] and c["pit_laps"][0] == current_lap]
        stay = [c for c in ranked if not (c["pit_laps"] and c["pit_laps"][0] == current_lap)]
        best_now_candidate = min(pit_now, key=lambda c: c["time"], default=None)
        best_stay_candidate = min(stay, key=lambda c: c["time"], default=fastest_candidate)

        best_now = self._to_result(best_now_candidate) if best_now_candidate else None
        best_stay = self._to_result(best_stay_candidate)

        by_compound: dict[str, dict] = {}
        for candidate in pit_now:
            compound = candidate["compounds"][1]
            existing = by_compound.get(compound)
            if existing is None or candidate["time"] < existing["time"]:
                by_compound[compound] = candidate
        best_now_by_compound = {
            compound: self._to_result(candidate)
            for compound, candidate in by_compound.items()
        }

        decision = pit_strategy.build_decision(
            current_lap=current_lap,
            current_compound=current_compound,
            current_compound_name=self.tyre_model.compound_name(current_compound),
            current_age=current_age,
            current_loss_s=self.tyre_model.degradation_loss_s(
                current_compound, current_age, weather
            ),
            weather_label=getattr(weather, "label", "Dry"),
            best_now=best_now,
            best_stay=best_stay,
            best_now_by_compound=best_now_by_compound,
            total_laps=self.total_laps,
            pit_loss_s=self.pit_loss_s,
            minimum_pit_lap=current_lap + max(0, self.min_stint_laps - current_age),
        )
        decision.evaluated_plans = len(candidates)

        return StrategyAnalysis(
            strategies=strategies,
            decision=decision,
            fastest=fastest,
            current_plan=current_plan,
            evaluated_plans=len(candidates),
            pit_window_laps=pit_window_laps,
            break_even_laps=break_even,
            fresh_gain_per_lap_s=gain,
            best_by_stops=best_by_stops,
            one_stop_time_s=one_stop.predicted_total_time_s if one_stop else None,
            two_stop_time_s=two_stop.predicted_total_time_s if two_stop else None,
            two_compound_rule_met=rule_met,
        )
