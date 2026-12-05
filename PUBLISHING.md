# Maintaining this repository

This public repository is available as a HACS custom repository, not as a default listing. Keep Home Assistant backups, live entity IDs, raw test logs and credentials out of GitHub.

For updates, run `python -m pytest tests`, update the manifest version, and create a matching GitHub release tag. The release source tree must include `custom_components/insect_activity` and root `hacs.json`. The files are publicly readable; no repository write access is needed to install.
