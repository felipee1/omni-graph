import os
from pathlib import Path


def load_config(path: str | None = None) -> dict[str, dict[str, str]]:
    """Read the two-level YAML file in config/app.yml into nested dictionaries."""
    config_path = Path(path or os.environ.get("BILLING_CONFIG", "config/app.yml"))
    config: dict[str, dict[str, str]] = {}
    section = ""
    for raw in config_path.read_text().splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        key, _, value = raw.strip().partition(":")
        if not raw.startswith(" "):
            section = key
            config[section] = {}
        else:
            config[section][key] = value.strip()
    return config


def topic(name: str) -> str:
    return load_config()["topics"][name]
