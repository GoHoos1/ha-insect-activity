# Insect Activity for Home Assistant

<img src="custom_components/insect_activity/brand/icon.png" width="88" alt="Insect Activity moth and crescent moon">

A local custom integration that estimates flying-insect activity near outdoor lights and can control one or more dedicated exterior lights or switches from dusk until a configurable cutoff (11 PM by default). This is an experimental heuristic, not a measured insect count or probability.

**Build v0.1.7.** Select your own weather entities in setup. Automatic lighting is disabled on new installations.

## Install through Home Assistant Marketplace (2026.11 and later)

1. Back up Home Assistant.
2. Open **Settings → Marketplace → Add from link**, paste `https://github.com/GoHoos1/ha-insect-activity`, and add it. This is a custom repository, not a default listing.
3. Search for **Insect Activity**, open it, and select **Install**. Choose an outdoor temperature source and optionally select other weather inputs. Restart only if Home Assistant prompts for it.
4. Check the device page for a live activity index. Leave **Automatic lighting** off for monitoring only.

[Home Assistant Marketplace documentation](https://www.home-assistant.io/integrations/marketplace/#custom-repositories)

## Install through HACS (older Home Assistant versions)

1. Back up Home Assistant.
2. Open **HACS → ⋮ → Custom repositories**, paste `https://github.com/GoHoos1/ha-insect-activity`, select **Integration**, and add it.
3. Open **Insect Activity** in HACS, download the release, and restart Home Assistant.
4. Under **Settings → Devices & services → Add integration**, choose **Insect Activity**. Select your temperature source and verify the sensors. Leave **Automatic lighting** off until you want it to control a specific light.

## Manual install

To test this build on an existing installation, back up Home Assistant, replace its `custom_components/insect_activity` folder with the one in this ZIP, and restart. Keep the existing integration entry so its entity IDs, history, targets, and settings are carried forward. Temporarily switch off Automatic lighting before upgrading if you want to review the backfilled score in monitoring mode first.

1. Make a Home Assistant backup. Read [SETUP.md](SETUP.md) for the configuration and [ROLLBACK.md](ROLLBACK.md) for removal.
2. Extract the download. Copy **only** `custom_components/insect_activity` into the `custom_components` directory under your HA configuration directory, usually `/config`. The result must be `/config/custom_components/insect_activity/manifest.json`, not a second nested `custom_components` folder.
3. Restart Home Assistant. In **Settings → Devices & services → Add integration**, search for **Insect Activity**. Refresh the browser if it does not appear.
4. Select an existing outdoor temperature sensor or weather entity. Optionally select humidity, wind, and a raining binary sensor. No placeholder entity IDs need editing in the integration.
5. Leave **Automatic lighting** off while checking the entities. It defaults off on first installation. It is the switch created by this integration, not your physical light switch.
6. Open **Configure → Outdoor lights and switches** to select zero or more targets, and review the schedule and thresholds. Then enable **Automatic lighting** on the integration’s device page only if you want the integration to manage those targets.

Use HA 2025.3 or newer as the intended API baseline. See [TEST_RESULTS.md](TEST_RESULTS.md) for the exact version actually exercised and remaining limits. Check compatibility on a test instance before upgrades.

## Optional dashboard

After updating to v0.1.5, restart Home Assistant and refresh your browser. Choose **Edit dashboard → Add card → Insect Activity**. The bundled card finds the integration and displays the actual light states, controller status, index, and all eight factors. Sensitivity and changes to the integration’s light targets update automatically. To display additional lights from separate automations, add their entity IDs under `lights:` in the card’s YAML editor. The card itself only displays states.

The bundled card also shows whether Recorder is being read, how many minutes were added, or why backfill did not run. The same status and count appear as attributes on **History status**. The [Markdown card example](examples/insect_activity_card.yaml) remains available for v0.1.4.

The [dashboard example](examples/dashboard.yaml) includes a gauge, activity history, today’s dusk time, and observation buttons.

From v0.1.1, the configured entry is listed under **Settings → Devices & services → Integrations**. Upgrade in place; do not remove and re-add the integration. A Home Assistant restart after upgrading may be required for the new manifest type to load.

## Included behavior

- Index 0–100, activity level, contributing factors, and history status.
- Time-weighted 7-day and 14-day temperatures, recent observed freezes, and sustained warmth.
- Smooth temperate seasonal baseline using HA latitude; southern-hemisphere reversal; an automatic tropical baseline without a winter discount.
- Durable local history, with gaps left unfilled. Missing history is visible and uses a more conservative temperature-driven estimate.
- Current wind, humidity and rain condition if supplied. Units are converted explicitly.
- Reusable **Low activity**, **Lighting window**, and **Lighting permitted** binary sensors.
- **Dusk today** shows the predicted time the descending Sun reaches your configured angle, using Home Assistant’s location and time zone. It is the earliest solar eligibility, not a promise that the light turns on.
- Optional light control: default dusk is solar elevation −6°, cutoff 23:00 in HA's timezone, with score hysteresis and a low-activity settling period.
- Two buttons record **Bugs observed** and **No bugs observed**, including the score and weather snapshot. The most recent 100 records persist locally; they do not automatically train or change the model.
- A stock Home Assistant dashboard example, and an optional automation for users who prefer to keep control in YAML.

After Home Assistant starts, the integration can preload up to 14 days from Recorder for the selected outdoor temperature source. The read runs in the background, one day at a time. Slow Recorder startup can delay backfill while live sampling and normal lighting evaluation continue. Sparse history, excluded sensors and purged records can leave coverage below 70%.

## What enabling control means

Use only lights or switches dedicated to this controller. Do not let the built-in controller and a separate automation manage the same target. While **Automatic lighting** is enabled, manual changes can be reversed at the next event or one-minute evaluation. It turns selected targets off outside the schedule or when required data fails. The cutoff can be any local clock time. Midnight through noon is treated as the next day’s cutoff (for example, 1:30 AM lets the evening window continue past midnight). The solar-elevation guard still blocks lighting when it is too bright, including startup recovery. Changing the target list preserves weather history and observations, and pauses built-in control until you enable it again. Removed lights keep their last physical state. Changing weather sources through **Reconfigure** still resets their history and disables built-in control.

**Lighting permitted** works even when no targets are selected or built-in control is off. You can use it in a Home Assistant automation for other lights on the same installation, or for all lights with the built-in switch off.

Switching **Automatic lighting** off releases control and leaves the physical light as it is. Integration unload, removal, or a stopped HA process likewise cannot guarantee a future 11 PM off command. Switch the light off yourself before disabling/removing, or use a device-side timer if you need an off command while HA is offline.

No cloud requests, subscriptions, credentials, extra hardware or AI services are used by this integration. Your existing weather integration may itself depend on the internet.

## Marketplace and HACS availability

This public repo is available as a custom repository, not as an entry in the default catalog. No repository write access or integration credentials are needed to install it.

## Model and tests

See [MODEL.md](MODEL.md), [TEST_RESULTS.md](TEST_RESULTS.md), and the executable tests in `tests/`. The model targets nuisance flying insects around lighting, using a temperate-climate example as the starting point. Species and microclimates vary. Observe local conditions and tune sensitivity; a low index never proves that no insects are present.

