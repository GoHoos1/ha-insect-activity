# Model, history and control contract

## Scope

This is a heuristic risk score for nuisance flying insects around lights. It is not a weather forecast, species-specific phenology model, validated insect forecast, or probability. The prior conversation's central Virginia example supplies the temperate starting point. Numerical coefficients and thresholds below are engineering defaults to calibrate locally.

Seasonal dormancy varies with day length, temperature, and species. A single warm December day carries less weight than sustained warmth. The expandable notes below explain the research and the assumptions used to turn it into a score.

## Observed history

The integration samples valid temperature about once per minute into its own local HA storage and keeps approximately 14 days. Means are weighted by elapsed time. Each live interval is capped at 90 seconds and a missing reading ends it immediately.

Coverage is valid observed seconds divided by the full 7- or 14-day window. At startup the integration can use Recorder to fill missing coverage. Each minute combines the observed portions of adjacent intervals, using time-weighted temperature. Only fully covered minutes count. Recorded rows must be at most 15 minutes apart, or the configured maximum source age if shorter. An unavailable or invalid reading ends coverage until another valid observation. Existing valid integration samples take precedence. Sparse Recorder history can therefore remain below the coverage threshold.

The history model requires at least 70% in **both** windows. Otherwise `History status` is `warming_up` and no cold-history or freeze discount is granted. Cold current conditions can still yield low risk. Missing optional fields receive neutral factors.

The recent freeze is the latest observed sample at/below 0°C within seven days. It reduces the score temporarily and recovers over seven days. It is not an assertion that frost killed all insects. Warm hours are observed hours at/above 12°C over seven days; they gate the ability of a sustained winter warm spell to lift seasonal activity. Their partial coverage is not extrapolated to a whole week.

The integration saves temperature history and lighting opt-in in HA's `.storage/insect_activity.<entry_id>`. It checkpoints temperature about every five minutes and on a graceful stop. It saves lighting opt-in immediately. The permission state and settling timer are reevaluated after restart. Reconfiguring the weather source clears its old history. Changing light targets preserves temperature history.

## Why each factor is in the index

Expand a factor to see why it is used, why the model uses those settings, and what the source measured. The studies support the general relationships. The precise settings implement the design choices below and have no field calibration for this installation.

<details>
<summary>Flight temperature</summary>

The original central Virginia lighting plan started at about **45 °F** as a practical low-activity setting. The model uses **44.6 °F (7 °C)** for its zero point and **75.2 °F (24 °C)** as a warm-evening reference, above which further warming adds nothing to this factor. A steady ramp between them lets cool, mild, and warm evenings score differently. Moth light traps caught more individuals on warmer nights, and some winter moths can fly just above freezing. These studies give no universal cutoff or exact warm endpoint.

[Jonason et al. (2014), moth light traps](https://doi.org/10.1371/journal.pone.0092453) · [USDA research proceedings, cold-weather moth flight](https://www.nrs.fs.usda.gov/pubs/gtr/gtr_nrs-p-75.pdf#page=96)

</details>

<details>
<summary>Population and seasonal baseline</summary>

Short days and cooler conditions contribute to winter dormancy in *Culex pipiens*. Moth catches also vary over the season. The temperate curve bottoms out at **×0.08** around mid-January in the Northern Hemisphere, leaving room for winter activity. It rises smoothly toward **×1** in midsummer to avoid abrupt changes at calendar boundaries. The Southern Hemisphere shifts the calendar by six months. Auto skips that winter curve inside **23.5° latitude**, a geographic proxy for the tropics.

The warmer **53.6 °F (12 °C)** cutoff counts only hours meaningfully above the current-flight floor. **96 warm hours** is four full days’ worth within a week, so even 24 consecutive warm hours can fill at most a quarter of that part of the warm-spell calculation. The warmth-based lift has a **×0.65** ceiling so even a prolonged thaw cannot raise the winter baseline to the summer peak. The exact floor, date, temperatures and caps are model choices.

[Semi-field and surveillance study (2022), mosquito winter dormancy](https://doi.org/10.1038/s42003-022-04276-x) · [Jonason et al. (2014), effects of time of year](https://doi.org/10.1371/journal.pone.0092453)

</details>

<details>
<summary>Persistence and recent warmth</summary>

Laboratory studies found that temperature affects development in two mosquito species. Each mean scales from **41 °F (5 °C)**, representing extended cold, to **68 °F (20 °C)**, representing sustained warmth. The model gives the 7-day mean **60%** so it responds to a recent sustained shift and the overlapping 14-day mean **40%** so it retains earlier conditions through a brief thaw. The **×0.25** floor means cold history alone cannot drive this factor to zero. The endpoints, windows, weights, and floor are model choices.

[Rueda et al. (1990), temperature and mosquito development](https://academic.oup.com/jme/article-abstract/27/5/892/1024884)

</details>

<details>
<summary>Recent freeze</summary>

**32 °F (0 °C)** is the freezing point of water and serves as a simple local weather signal. The initial **×0.55** imposes a substantial but partial discount, leaving room for cold-tolerant insects. It fades to **×1** over seven days, matching the freeze lookback so the effect ends gradually. Cold effects depend on duration, species, and life stage. In one experiment, some *Aedes* eggs survived below freezing and developed into adults. The discount and recovery time are model choices.

[Cold-exposure experiment (2020), survival of mosquito eggs](https://pmc.ncbi.nlm.nih.gov/articles/PMC7140351/)

</details>

<details>
<summary>Wind</summary>

One field study found fewer moths in bait traps on windy nights, with no detectable wind effect on its light-trap catches. The **1.5 m/s** lower bound leaves light breezes undiscounted. Between there and **8 m/s** (roughly 3–18 mph), the factor falls from **×1 to ×0.70**. The cap limits the effect of wind measured at the sensor, since insects can still fly near a sheltered light. The bounds and cap are model choices.

[Yela and Holyoak (1997), wind and moth catches](https://doi.org/10.1093/ee/26.6.1283)

</details>

<details>
<summary>Humidity</summary>

Moth light-trap studies have found associations in different directions. The model uses **40%** and **90% relative humidity** as dry and very humid reference conditions and assigns humid air a small upward adjustment. Capping it at **±5%** keeps the effect small given the conflicting findings. The direction, endpoints, and cap are model choices. An unavailable humidity reading gives **×1**.

[Jonason et al. (2014), humidity results and comparison with earlier work](https://doi.org/10.1371/journal.pone.0092453)

</details>

<details>
<summary>Current rain</summary>

One field study reported fewer catches on rainy days for 11 of the 20 moth species examined in detail. Lab experiments also showed mosquitoes surviving collisions with raindrops. The **×0.85** multiplier makes current rain a modest influence, leaving the score mostly governed by the other factors. The exact 15% discount is a model choice, with no adjustment for accumulated rain or its later effects.

[Holyoak et al. (1997), rainfall and moth catches](https://www.des.ucdavis.edu/faculty/holyoak/MHpubs/Holyoak_et_al_Ent_Exp_Appl_1997.pdf) · [Dickerson et al. (2012), mosquitoes and raindrop collisions](https://pmc.ncbi.nlm.nih.gov/articles/PMC3382494/)

</details>

<details>
<summary>Sensitivity</summary>

This setting expresses how cautious you want the lighting decision to be. **×1** uses the calculated score. **×1.2** adds 20% before the score cap, so the light is less likely to turn on. It is a preference, with no biological threshold associated with it.

[Insect Activity score formula](#formula)

</details>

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

