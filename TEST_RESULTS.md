# Exact validation results — Insect Activity 0.1.0

## v0.1.4 multi-target control

114 tests passed on each of Home Assistant Core 2026.11.3 and 2026.12.0, using disposable fixtures and captured service calls. Tests exercised the actual Configure flow, preserving stored observations and weather history, separate light and switch service dispatch, continued Lighting permitted updates with control off, unavailable targets, and existing single-target opt-in on upgrade. No live lights were used.


## v0.1.3 scheduling and dusk display

110 tests passed on each of Home Assistant Core 2026.11.3 and 2026.12.0 in disposable fixtures. Coverage includes late-evening and midnight cutoffs, overnight shutoff, the repeated fall-back hour, the live options flow schema, and the new timestamp entity's solar angle and local-date rollover. No physical lights or live Home Assistant installs were used in these tests.

## Original validation record


Recorded in a disposable local test environment. No live HA URL, token, configuration, device or light was used. Nothing was published.

## Environment and overall result

- Home Assistant Core **2026.12.0**, running in process with its real state machine, event bus, config-entry setup, entity platforms, services and storage helper.
- Python **3.14.6**, Windows; pytest **9.2.0**, pytest-asyncio **1.5.0**.
- **88 passed; 0 failures; 0 errors; 0 skipped.** JUnit elapsed time: **10.294 seconds**.
- Five upstream deprecation warnings: one from HA's aiohttp application subclass and four from the backoff dependency's use of asyncio.iscoroutinefunction. Warnings were not suppressed.
- 40 model tests, 45 HA integration/control tests, 3 artifact/configuration tests.
- 14 Python files compiled; four JSON and four YAML files parsed. English UI strings and translation file match.

Exact command, from the integration repository root:

```text
python -m pytest tests -v --tb=short
```

Executable source tests are included in `tests/`. To reproduce in a disposable environment with Python 3.14, install `homeassistant==2026.12.0 pytest==9.2.0 pytest-asyncio==1.5.0`, then run the command above. The GitHub workflow provides the same test command; that remote workflow was not run here.

## Forecast and history logic — passed

Tested time weighting, coverage, missing intervals, outage caps, retention, future samples, warm-up, Celsius/Fahrenheit/Kelvin conversion, wind conversion, seasonal and hemisphere behavior, tropical behavior, spring warming, sustained winter warmth, freeze recovery, bounded wind/rain effects, score limits, sensitivity and hysteresis.

Illustrative computed defaults at 37.5°N, no wind/humidity/rain adjustment, 20°C current temperature except the cold example:

| Scenario | Index / 100 | Default lighting implication during schedule |
|---|---:|---|
| December 5, one warm day after cold history (7-day mean 4.57°C, 14-day mean 3.29°C, 24 warm hours) | 2.9 | Eligible after settling |
| December 5, fourteen sustained 20°C days | 49.7 | Off |
| July 5, fourteen sustained 20°C days | 75.6 | Off |
| July 5, current temperature 4°C | 0.0 | Eligible after settling |
| December 5, fresh install without history | 57.4 | Off while history warms up |

The score is a heuristic estimate of present activity. There is no actual insect-count calibration or validated multi-day forecast. The examples are outputs of this model, not measured ecological results.

## Missing and stale inputs — passed

Tested missing/deleted/unknown/unavailable temperature, nonnumeric values, NaN/infinity, implausible values, unrecognized units, restored states, stale required data, fresh unchanged reports with old last_changed, missing/stale Sun, and missing/stale/invalid optional inputs. Required input failure revoked permission and exercised a captured off service request. Optional input failure supplied no suppressing weather discount.

## Setup and representative entities — passed

Exercised a real config form and Home Assistant config-entry setup/forwarding. All **15 entities** registered: nine sensors, three binary sensors, one control switch, and two observation buttons. Initial setup issued no target service calls. Setup accepted a representative `weather` entity and dedicated sensor inputs, rejected invalid units/types, and allowed unavailable devices to recover later. Options form validation and time normalization passed. Actual user entity IDs were not discoverable; the setup screen selects real entities, and examples explicitly mark placeholders.

## Restart persistence — passed

Verified actual HA Store serialization and reload for temperature samples, control opt-in and observations. A separate HomeAssistant instance with a separate storage manager read the saved directory after a simulated cold restart. At 23:00 it restored control opt-in but not on permission, and captured **only turn_off**. Additional restart cases at midnight, 05:00 and 23:00 issued no on requests. Startup control waits for CoreState.running and reevaluates the cutoff when the startup event arrives. Hard power-loss durability beyond the last five-minute checkpoint is not claimed.

## Observation buttons — passed

Invoked both buttons through HA's real `button.press` service. Both outcomes and their weather/score snapshots were recorded. The latest 100 observations were verified in the actual storage file after 103 records. Pressing buttons did not enable lighting control. Reconfiguring sources/target cleared observations and history. Automatic model training is intentionally absent.

## Dusk–11 PM light control — passed

Captured HA service calls through in-memory handlers, with no hardware bridge or live device. Tested real light and switch service routing, an allowed evening on, an off at exactly 23:00, input changes after cutoff, dispatch-time temperature and clock changes, unavailable targets and service failures, disabled/monitoring mode, startup, reconfiguration, and the New York daylight-saving fall-back repeated hour.

A deterministic schedule sweep checked **35,136 combinations** (366 days × 24 hours × four Sun-input cases), plus minute-boundary examples, the hard 23:00 cap, invalid cutoffs, and guarded-dispatch cases. No tested path requested on outside its dusk-to-cutoff window. Earlier permitted cutoff options were validated; later-than-23:00 options were rejected.

These tests validate commands issued by this integration. They do not prove what a physical light, another automation, or a delayed/offline device will do. HA downtime or removing/disabling the controller can leave an already-on light on; see setup and rollback instructions.

## YAML and packaging — passed locally

Parsed every included YAML/JSON file. Home Assistant's own automation validator accepted the optional automation with placeholder entity IDs replaced **only in memory**. HA's template validator accepted the disposable test-target configuration. Compilation and ZIP integrity were checked during packaging. Runtime dependencies and scratch files are excluded from the ZIP.

## Remaining publication and environment limits

- The local run did not include the remote HACS and hassfest checks. Repository metadata was completed separately.
- The intended older API baseline is HA 2025.3; execution was on **2026.12.0 only**. Neither HA OS/Supervisor nor a physical hardware integration was exercised on this Windows test host.
- No weather-provider historical import, real-property calibration, UI browser session, live light or public publishing was performed.

## v0.1.5 validation

On Home Assistant Core 2026.12.0 and Python 3.14.6, the full local suite passed **124 tests** with five upstream deprecation warnings. The backfill tests used representative Recorder states and a substituted Recorder query to test unit conversion, weather attributes, coverage, missing periods, persistence, startup order, and Recorder failure. The tests did not query a live Recorder database.

The two JavaScript tests passed under Node 24. They checked card registration metadata and rendering from simulated Home Assistant states. The Python suite checked the card asset registration and the real entity registry link to the index. A live browser dashboard and physical lights were outside this run.
