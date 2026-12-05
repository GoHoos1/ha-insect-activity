# Disable, remove, or roll back

1. Turn **Automatic lighting** off. This stops future integration control and leaves the selected physical light unchanged.
2. Use the normal light controls to switch the exterior light off, if needed. Disable any optional YAML automation you installed from `examples/automation.yaml`.
3. In **Settings → Devices & services**, remove **Insect Activity**. Its remove hook deletes its own history and observation storage. It does not delete Recorder's general entity history or change other integrations.
4. Remove only `/config/custom_components/insect_activity`. Do not remove `/config/custom_components` itself. Restart HA.
5. Remove the optional dashboard cards and test helper/switch if you added them.

For a version rollback, keep a configuration backup and the previous integration folder. Disable control and switch the physical light off, stop HA, replace only the `insect_activity` folder with the earlier version, then restart and review the integration before enabling control. Version 0.1.0 uses storage schema 1; future incompatible schema changes need migrations. A complete HA backup is the reliable recovery path if a future version changes stored data.

If setup fails before the integration appears, remove only its custom component folder and restart. No live entity or configuration was changed by creating this download. This package contains no scripts that install, delete, publish, or operate a live light automatically.

