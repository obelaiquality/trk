"""Stage only TRK workflow files. Never edit a user's agent configuration."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


# Keep the package independent of untracked skills, drafts and local configuration.
WORKFLOWS = ("autopilot", "check", "connect", "draft", "message", "setup", "spec", "status", "sweep", "work")
REFERENCES = ("autopilot", "board", "correspondence", "review", "spec")


def build(destination, opencode=False):
    skills = [Path(f"trk-{name}/SKILL.md") for name in WORKFLOWS]
    skills.extend(Path(f"trk-work/references/{name}.md") for name in REFERENCES)
    target = Path() if opencode else Path("plugins/trk/skills")
    files = {Path("skills") / rel: target / rel for rel in skills}
    if not opencode:
        manifest = Path("plugins/trk/.codex-plugin/plugin.json")
        files[manifest] = manifest
        files[Path("LICENSE")] = Path("plugins/trk/LICENSE")

    # Check all inputs before creating a destination, including linked directories.
    for rel in files:
        source = ROOT
        for part in rel.parts:
            source = source / part
            if source.is_symlink():
                raise ValueError(f"Refusing symlink in {rel}")
        if not source.is_file():
            raise ValueError(f"Missing package file {rel}")

    destination.mkdir(parents=True, exist_ok=False)
    for source, relative in files.items():
        output = destination / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, output)
    if opencode:
        return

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
    except ValueError as exc:
        parser.error(str(exc))
