"""Stage only TRK workflow files. Never edit a user's agent configuration."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def build(destination, opencode=False):
    files = sorted((ROOT / "skills").glob("trk-*/SKILL.md"))
    if not files:
        raise ValueError("No TRK skills found")
    destination.mkdir(parents=True, exist_ok=False)
    if opencode:
        for source in files:
            target = destination / source.parent.name
            target.mkdir()
            shutil.copyfile(source, target / "SKILL.md")
        return

    plugin = destination / "plugins" / "trk"
    manifest = Path("plugins/trk/.codex-plugin/plugin.json")
    (destination / manifest.parent).mkdir(parents=True)
    shutil.copyfile(ROOT / manifest, destination / manifest)
    shutil.copyfile(ROOT / "LICENSE", plugin / "LICENSE")
    for source in files:
        target = plugin / source.relative_to(ROOT)
        target.parent.mkdir(parents=True)
        shutil.copyfile(source, target)

    catalog = destination / ".agents/plugins/marketplace.json"
    catalog.parent.mkdir(parents=True)
    data = {
        "name": "trk-local",
        "plugins": [{
            "name": "trk",
            "source": {"source": "local", "path": "./plugins/trk"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity",
        }],
    }
    catalog.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opencode", action="store_true", help="Stage project skills only")
    parser.add_argument("destination", type=Path, help="New marketplace or skills directory")
    args = parser.parse_args()
    try:
        build(args.destination, args.opencode)
    except FileExistsError:
        parser.error("Choose a new directory. Existing paths are never replaced.")
