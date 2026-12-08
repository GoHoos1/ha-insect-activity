# Setup and deployment

## Find the inputs

In **Developer Tools → States**, identify your outdoor entities and their attributes. These are examples only, not discovered entities:

| Setting | Example placeholder | Required meaning |
|---|---|---|
| Temperature source | `weather.YOUR_WEATHER` or `sensor.YOUR_OUTDOOR_TEMPERATURE` | Weather `temperature`/`temperature_unit`, or numeric state with `unit_of_measurement` |
| Humidity override | `sensor.YOUR_OUTDOOR_HUMIDITY` | Relative humidity, `%` |
| Wind override | `sensor.YOUR_WIND_SPEED` | Numeric speed with supported unit |
| Rain override | `binary_sensor.YOUR_RAINING` | `on` means raining now; `off` means not raining |
| Controlled target | `light.YOUR_OUTDOOR_LIGHT` or `switch.YOUR_OUTDOOR_LIGHT` | Choose one or more in Configure; a light group is allowed |

Temperature units: °C, °F, K, and corresponding explicit text forms. Wind: m/s, km/h, mph, kn, kt, knot(s), ft/s. A unitless temperature or wind is rejected rather than guessed. A weather entity supplies humidity, wind and rain condition when available; a selected dedicated sensor overrides that field, including when the override is unavailable. Accumulated precipitation totals are deliberately not interpreted as current rain.

An unknown/unavailable source may be selected during setup. Runtime control remains off until its required readings are valid. A sensor that has stopped reporting is rejected after the maximum report age (default 180 minutes). A sensor reporting the same value repeatedly stays fresh because HA's `last_reported`, rather than `last_changed`, is used. Weather entities whose temperature attribute is frozen while unrelated attributes keep reporting are an upstream limitation: choose a dedicated temperature sensor for stronger freshness checks.

## Installation and review

1. Back up HA and copy the integration folder as described in README.
2. Restart; add **Insect Activity** under Devices & services. Select your weather entities first; choose light targets in **Configure** after installation.
3. Verify HA's **location, latitude and timezone**. Seasons use latitude, scheduling uses HA's local clock, and `sun.sun` supplies solar elevation. The Sun integration is a declared dependency.
4. Open the integration's device page. Confirm the current score and temperature attributes make sense. Initial history coverage depends on how much eligible temperature history Recorder has for your chosen source.
5. Configure defaults or tune them using **Configure**. Default: threshold 25, hysteresis 10, sensitivity 1, dusk −6°, cutoff 23:00, source age 180 minutes, settling 10 minutes. Any local cutoff is allowed. Midnight through noon ends the previous evening’s window the next day; the sun-angle condition can end it sooner. Add the **Dusk today** timestamp sensor to a dashboard to see today’s estimated solar eligibility.
6. For a no-hardware control check on your own test HA, use the test switch in `examples/test_target.yaml`. Keep Automatic lighting off until the target is verified. The packaged automated tests use captured HA service calls and never a real device.
7. Choose targets with **Configure → Outdoor lights and switches**, then enable **Automatic lighting** only when ready for it to control the selected dedicated targets. That switch persists across restarts. It will issue off commands when outside the schedule even if the target was manually on.

### Changes and manual use

- Use **Configure → Outdoor lights and switches** to change light targets. History and observations are preserved, but changing the target set pauses Automatic lighting. Enable it again to approve the new set. Removed targets keep their last physical state. Use **Reconfigure** only for weather source changes, which clear history and observations and turn Automatic lighting off.
- Tuning options reload the integration, preserve history and observations, and restart the settling period. Automatic lighting remains enabled for tuning changes that keep the same target set. No on permission is restored merely from a previously low score.
- Disable **Automatic lighting** for manual operation. Disabling leaves the current physical light state unchanged.
- Use `examples/automation.yaml` to follow **Lighting permitted** from your own YAML automation. The sensor does not depend on selected targets or the Automatic lighting switch. You can use both methods on distinct lights; do not run two controllers against the same light.

## Dashboard

In v0.1.5, open **Edit dashboard → Add card → Insect Activity** after restarting Home Assistant and refreshing your browser. The bundled card discovers the integration and its configured lights. To include a light managed by a separate automation, add it to the optional `lights` list in the card YAML.

```yaml
type: custom:insect-activity-card
lights:
  - light.example_porch
```

`examples/dashboard.yaml` uses stock cards. Replace all `YOUR_...` entity IDs with those created on the Insect Activity device page. Generated IDs may have suffixes if names already exist. The index has attributes containing factors, input weather, recent freeze age, and the latest observation.

The observation buttons are deliberate manual records. No bugs observed around an unlit light is weak evidence about attraction to a lit light. Record consistently and compare the snapshot to the index before adjusting sensitivity. After startup the integration can preload up to 14 days of recorded temperatures from the selected source. If Recorder is slow to start or read the history, the card may show warm-up until backfill finishes. Without sufficient Recorder data, the 70% gates typically take about ten days of uninterrupted sampling. A current valid temperature is always required for on permission.

## Troubleshooting

- **Integration absent:** verify the folder path, restart HA, refresh the browser, and inspect Settings → System → Logs for `insect_activity`.
- **Temperature unavailable:** check units, restored/unavailable state, numeric plausibility, and report age. Unsupported temperatures are not converted to zero.
- **No turn-on:** check low activity, lighting window, settling time, Automatic lighting switch, selected target and Lighting status. High activity always blocks on; a lost/stale Sun entity also closes the window.
- **Target unavailable:** Lighting status exposes an `error` attribute. Commands retry on subsequent events/ticks; service failures do not become successful state changes.
- **History reset after changing inputs:** intentional, so data from two different sources is not mixed.
- **HA was off at 11 PM:** when it comes back, enabled control requests off. No software running inside HA can operate a light while HA itself is stopped.

