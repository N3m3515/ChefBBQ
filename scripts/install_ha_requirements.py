"""Install the requirements of the Home Assistant integrations that are used.

Home Assistant installs them at runtime. Reading them from the installed Home
Assistant keeps the tests on the versions that a real installation has, also
after Dependabot has updated Home Assistant.
"""

import json
from pathlib import Path
import subprocess
import sys

import homeassistant.components

ROOT = Path(__file__).parent.parent
# The bluetooth integration imports hassio without depending on it.
EXTRA_INTEGRATIONS = ["hassio"]


def main() -> int:
    """Collect the requirements of all dependencies and install them."""
    manifests = [
        json.loads(path.read_text())
        for path in ROOT.glob("custom_components/*/manifest.json")
    ]
    components = Path(homeassistant.components.__path__[0])
    todo = [*EXTRA_INTEGRATIONS]
    requirements: set[str] = set()
    for manifest in manifests:
        todo += manifest.get("dependencies", [])
        requirements.update(manifest.get("requirements", []))
    seen: set[str] = set()
    while todo:
        if (domain := todo.pop()) in seen:
            continue
        seen.add(domain)
        manifest = json.loads((components / domain / "manifest.json").read_text())
        todo += manifest.get("dependencies", [])
        requirements.update(manifest.get("requirements", []))
    print("\n".join(sorted(requirements)))
    return subprocess.run(
        ["uv", "pip", "install", "--python", sys.executable, *sorted(requirements)],
        check=False,
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
