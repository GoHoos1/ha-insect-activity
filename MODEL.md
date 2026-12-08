# Model, history and control contract

## Scope

This is a heuristic risk score for nuisance flying insects around lights. It is not a weather forecast, species-specific phenology model, validated insect forecast, or probability. The prior conversation's central Virginia example supplies the temperate starting point. Numerical coefficients and thresholds below are engineering defaults to calibrate locally.

Seasonal dormancy can depend on photoperiod, temperature and species, so one warm December day should not be treated as a summer population. However, winter warmth does not guarantee zero activity. Background: [UC mosquito biology manual](https://www.cdph.ca.gov/Programs/CID/DCDC/CDPH%20Document%20Library/VCTManual-BiologyControlofMosquitoesinCA.pdf), [Utah State winter insect ecology](https://extension.usu.edu/planthealth/files/up-newsletter/2011/UtahPests-Newsletter-winter11.pdf). These support the qualitative design, not the numerical score.

## Observed history

The integration samples valid temperature about once per minute into its own local HA storage. It retains approximately fourteen days. Means are weighted by the elapsed time each reading represents, not by the number of weather updates. Each interval is capped at 90 seconds; a missing reading terminates the preceding interval immediately. Outages are not interpolated. There is no historical API download, Recorder import, or claim that old history exists at initial installation.

Coverage is valid observed seconds divided by the full 7- or 14-day window. On setup, v0.1.5 can add earlier samples from Recorder for the selected source. It counts complete minutes between consecutive recorded rows at most 15 minutes apart (or the configured maximum source age if shorter). The earlier row supplies the temperature. An unavailable or invalid reading ends coverage until another valid observation. Existing integration samples take precedence, and no data after the newest recorded row is inferred. Sparse Recorder history can therefore remain below the coverage threshold.

The history model requires at least 70% in **both** windows. Otherwise `History status` is `warming_up` and no cold-history or freeze discount is granted. Cold current conditions can still yield low risk. Missing optional fields receive neutral factors.

The recent freeze is the latest observed sample at/below 0°C within seven days. It reduces the score temporarily and recovers over seven days. It is not an assertion that frost killed all insects. Warm hours are observed hours at/above 12°C over seven days; they gate the ability of a sustained winter warm spell to lift seasonal activity. Their partial coverage is not extrapolated to a whole week.

History, control opt-in, and the latest 100 observation snapshots are saved in HA's `.storage/insect_activity.<entry_id>` via its storage helper. Weather is checkpointed about every five minutes and on graceful unload/stop; observations and control opt-in are saved immediately. A hard crash may lose the latest five minutes. Hysteresis permission and settling timers are deliberately not restored. Reconfiguration resets all three stored collections before loading a new source/target.

## Formula

All temperature calculations use Celsius and wind uses m/s. `clip(x)` means clamped to 0–1.

- Current flight suitability: `clip((T - 7) / 17)`.
- Temperate seasonal baseline: `0.08 + 0.92 * ((1 - cos(2π*(day_of_year-15)/365.25))/2)^1.2`. Southern latitudes shift the phase by half a year. Auto uses a baseline of 1 within 23.5° of the equator; the climate setting can override auto.
- With adequate history, sustained warmth is `0.6*clip((mean7-5)/15) + 0.4*clip((mean14-5)/15)`.
- Population factor is the larger of the seasonal baseline and `0.65 * sustained_warmth * clip(warm_hours7/96)`.
- Persistence factor: `0.25 + 0.75*sustained_warmth`.
- Freeze factor: 1 with no observed recent freeze, otherwise `0.55 + 0.45*clip(days_since_freeze/7)`.
- During warm-up, population is at least 0.75, persistence is 1 and freeze factor is 1.
- Wind ranges from 1 to 0.70; humidity from 0.95 to 1.05; current rain uses 0.85. Missing values use 1. Wind/rain alone cannot imply the absence of insects.
- Index is `100 * flight * population * persistence * freeze * wind * humidity * rain * sensitivity`, clamped to 0–100 and rounded to one decimal.

Temperature, seasonal baseline, sustained warmth, and recent freeze are intentionally separate factors. Correlations make this unsuitable as a statistically calibrated probability. Recent rainfall totals, breeding habitat, insect species, daylength thresholds, and camera detection are not modeled. Rainfall can have opposing immediate flight and later breeding effects, so this first version does not invent a generic multi-day rainfall coefficient.

## Light control invariants

1. A **new** on permission requires score ≤25 by default, sustained for ten minutes. Permission persists until score ≥35. This is score hysteresis, not a minimum-on timer. High activity, invalid current temperature, or the schedule cutoff revoke on permission without waiting for the settling period.
2. The allowed schedule requires valid current Sun elevation ≤−6° by default and an open local-clock window. After-noon cutoffs close the same evening. Midnight-to-noon cutoffs apply to the following day; the rising Sun can end eligibility earlier. A separate **Dusk today** timestamp estimates the descending crossing for the configured local date and angle and does not drive switching.
3. First installation leaves control off. Enabled control restores across restart, but permission must settle again; the current clock and inputs are evaluated before any on request.
4. The controller reevaluates on selected input/Sun/target state changes, every minute, at the exact local cutoff, and after HA startup. Its final dispatch guard rereads the current clock, Sun, required weather and score before requesting on. Option tuning restarts settling; source/target reconfiguration disables control.
5. Required missing, restored, nonnumeric, out-of-range, unitless, or stale temperature means index unavailable, low permission false, and selected target off when control is enabled. Missing/stale Sun means the schedule closes. Missing optional wind/humidity/rain cannot supply a suppressing discount.
6. It requests a target state only if different from the target's known on/off state. Unavailable targets and service errors are recorded for retry; no success is fabricated.
7. Guarantees concern commands **issued by this integration**. Other automations/manual control, a delayed physical device, HA downtime, or stopping/unloading this integration can leave a physical light on. The controller cannot cancel a command already delivered to another integration or operate during HA downtime.

