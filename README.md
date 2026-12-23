# ApexTyre

**Tyre degradation and pit-strategy simulator for Formula 1 style races.**

ApexTyre runs a full race in your browser. You choose a circuit, a race
distance and the compounds that are available. The app then simulates the race
lap by lap, shows the tyre state, draws the degradation curve on the real
circuit outline, and recommends when to stop.

Built with Streamlit and Plotly. No network access is needed at runtime.

---

## Screenshots

### Race setup

Choose the circuit, distance, compounds, starting compound and conditions.
Every value feeds the tyre, lap-time and strategy models.

![Race setup](docs/screenshots/01_setup.png)

### Dashboard at the start

Three panels on one screen: the car on the circuit (left), tyre state and
degradation chart (middle), and the pit strategy alert (right).

![Dashboard at start](docs/screenshots/02_dashboard_start.png)

### Mid race

The degradation curve grows lap by lap. The pit window opens when the tyre
drops below its useful-life limit.

![Mid race](docs/screenshots/03_dashboard_midrace.png)

### Late race

Strategy plans, pit window and break-even laps are updated every lap.

![Late race](docs/screenshots/04_dashboard_late.png)

### Chequered flag

Final race time, fastest lap and pit-stop summary.

![Finished race](docs/screenshots/05_dashboard_finish.png)

---

## Features

* **Tyre engine** — each compound has a linear plus quadratic loss curve, a
  cliff point and a maximum usable loss. Degradation is scaled by the
  circuit's tyre severity and by track temperature and weather.
* **Lap-time model** — base lap time + compound offset + tyre degradation +
  fuel penalty + warm-up + traffic. One equation is used by both the live
  simulator and the strategy forecasts.
* **Fuel model** — fuel load falls as laps pass. Base lap times are defined
  at a 50 kg reference load.
* **Strategy engine** — each lap it checks legal plans (0, 1, 2 or 3 stops),
  prices every lap with the same lap-time model, adds the circuit's pit-lane
  loss and recommends the best plan. It shows the pit window, break-even
  laps, and the time gap between one-stop and two-stop plans.
* **Health and wear** — health is 100% on a fresh set and falls to 0% at the
  useful-life limit. Wear is the complement. Pace loss, projected loss over
  the next three laps and the optimal pit lap are always shown.
* **Warning states** — GREEN, WATCH, WARNING, CRITICAL with hysteresis inside
  a stint. A FINISH override applies when the tyre can reach the flag and the
  two-compound rule is met.
* **Dashboard** — one screen. Left: the car on the real circuit outline.
  Middle: tyre state and the degradation chart. Right: the pit strategy alert
  with the best three stop plans and "Box now" buttons.
* **Car animation** — the car moves along the real centre line in the browser
  with smooth, frame-based motion. It freezes when the race is paused.
* **Pit window** — the alert warns when the current set is worn. It lists the
  best three pit-stop plans and offers a "Box now" button for each compound.

---

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

Run the tests:

```bash
python -m pytest tests -q
```

---

## Data and calibration

* `config/circuits.json` — 40 circuits: length, base lap time, tyre severity,
  pit loss (green flag, Safety Car, Virtual Safety Car) and scheduled laps.
* `config/tyre_parameters.json` — five compounds: Soft, Medium, Hard,
  Intermediate, Wet.
* `data/circuit_geometry/*.json` — real circuit outlines.
* `data/processed/calibration.json` — circuit pit loss from OpenF1 data, used
  when present.
* `data/cache/` — OpenF1 responses from the calibration run. The app never
  needs the network at runtime.

Regenerate the data (optional):

```bash
python scripts/prepare_circuit_geometry.py
python scripts/calibrate_openf1.py
```

---

## Model assumptions

These are engineering estimates, not official F1 data.

| Item | Assumption | Where |
| --- | --- | --- |
| Fuel effect | 0.03 s per kg away from a 50 kg reference load | `config/settings.py` |
| Fuel burn | 100 kg at the start, burned per lap | `config/settings.py` |
| Tyre loss | alpha × age + beta × age² + mild cliff term | `config/tyre_parameters.json` |
| Track temperature | alpha grows by 0.0017 per degree above 35 °C | `config/settings.py` |
| Tyre severity | median 1.0, scaled per circuit | `config/circuits.json` |
| Pit loss | circuit value, or OpenF1 median pit-lane time | `config/circuits.json` |
| Useful life | first age with pace loss of at least 1.8 s | `config/settings.py` |
| Minimum stint | about 5 laps | `config/settings.py` |

The model is deterministic: no randomness is added to lap times, so a plan's
predicted time matches the laps the simulator produces under the same
conditions.

---

## Project layout

```
app.py                      Streamlit entry point (setup, controls, layout)
config/settings.py          all tunables and paths
config/*.json               circuit and tyre parameter databases
src/circuits/               circuit database and geometry
src/config/                 race configuration and compound access
src/data/                   OpenF1 provider, cache, calibration
src/models/                 shared state and result objects
src/simulation/             fuel model, lap simulator, race engine
src/strategy/               optimiser, warnings, decision logic
src/tyre/                   degradation maths, tyre model, tyre life
src/utils/                  validation and time formatting
src/visualization/          dashboard panels, charts, track map
src/weather/                weather effects on tyres and lap times
scripts/                    data preparation and OpenF1 calibration
tests/                      focused tests for each engine
docs/screenshots/           screenshots used in this README
```

---

## Limitations

* One car, no rivals: the recommendation compares strategies for this car
  only. There is no traffic, no undercut against another driver and no
  safety car.
* Weather changes are manual. The app does not predict rain or drying.
* Tyre temperatures, pressures and wear are not separate states; they are
  folded into the single loss curve.
* All values are model estimates, not official FIA data.
