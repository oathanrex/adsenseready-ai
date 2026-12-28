"""
AdSenseReady-AI: 360-Degree Google AdSense Readiness Audit Engine
"""

import json
from pathlib import Path


def get_version() -> str:
    """Return the package version synced with policies/adsense_rules.json."""
    rules_path = Path(__file__).resolve().parent.parent / "policies" / "adsense_rules.json"
    try:
        data = json.loads(rules_path.read_text(encoding="utf-8"))
        version = data.get("version")
        if isinstance(version, str) and version:
            return version
    except (OSError, json.JSONDecodeError):
        pass
    return "2026.12.0"


__version__ = get_version()
__author__ = "Oathan Rex"
__license__ = "MIT"
