"""Validate .github/labels.yml and apply it to the GitHub repository.

    python scripts/label_sync.py            # validate only (offline)
    python scripts/label_sync.py --apply    # create/update labels via `gh`

``--apply`` needs the gh CLI with GH_TOKEN (and GH_REPO outside a checkout).
Labels are created or updated, never deleted; labels not listed in the file
(GitHub defaults, Dependabot and release labels) stay untouched. A ``from_name``
renames an existing label and keeps its assignments.

Adapted from the label tooling of the maintainer's Home Assistant configuration
repository; the same file is used in home-assistant-facilioo,
home-assistant-cycling-gear-advisor and ha-philips-olas.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / ".github" / "labels.yml"
PREFIXES = ("type:", "area:", "priority:", "size:", "needs:", "status:")
KEYS = {"name", "color", "description", "from_name"}


def load(path: Path = LABELS) -> list[dict[str, str]]:
    """Return the label list; raise ValueError on any rule violation."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("labels.yml must be a non-empty list")
    names: set[str] = set()
    labels: list[dict[str, str]] = []
    for index, item in enumerate(data):
        where = f"entry {index + 1}"
        if not isinstance(item, dict) or not {"name", "color", "description"} <= set(item):
            raise ValueError(f"{where}: name, color and description are required")
        if set(item) - KEYS:
            raise ValueError(f"{where}: unknown keys {sorted(set(item) - KEYS)}")
        label = {key: str(value) for key, value in item.items()}
        name = label["name"]
        if not name.startswith(PREFIXES):
            raise ValueError(f"{name}: prefix must be one of {', '.join(PREFIXES)}")
        if not re.fullmatch(r"[0-9a-f]{6}", label["color"]):
            raise ValueError(f"{name}: color must be six lowercase hex digits")
        if not label["description"].strip() or len(label["description"]) > 100:
            raise ValueError(f"{name}: description must have 1 to 100 characters")
        if name.lower() in names:
            raise ValueError(f"{name}: duplicate label")
        names.add(name.lower())
        labels.append(label)
    return labels


def plan(labels: list[dict[str, str]], existing: list[dict[str, Any]]) -> list[list[str]]:
    """Return gh argument lists that bring ``existing`` in line with ``labels``."""
    current = {label["name"].lower(): label for label in existing}
    commands: list[list[str]] = []
    for label in labels:
        name, color, description = label["name"], label["color"], label["description"]
        found = current.get(name.lower())
        old = label.get("from_name")
        if found is None and old and old.lower() in current:
            commands.append(
                ["label", "edit", current[old.lower()]["name"], "--name", name,
                 "--color", color, "--description", description]
            )  # fmt: skip
        elif found is None:
            commands.append(
                ["label", "create", name, "--color", color, "--description", description]
            )
        elif (found["name"], found["color"].lower(), found.get("description") or "") != (
            name,
            color,
            description,
        ):
            commands.append(
                ["label", "edit", found["name"], "--name", name,
                 "--color", color, "--description", description]
            )  # fmt: skip
    return commands


def gh(args: list[str]) -> str:
    """Run gh and return its output."""
    return subprocess.run(
        ["gh", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def main(argv: list[str] | None = None) -> int:
    """Validate, and with --apply synchronize, the labels."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--apply", action="store_true", help="create/update labels via gh")
    args = parser.parse_args(argv)
    try:
        labels = load()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"ERROR labels.yml: {exc}", file=sys.stderr)
        return 1
    if not args.apply:
        print(f"labels.yml valid: {len(labels)} labels.")
        return 0
    fields = "name,color,description"
    existing = json.loads(gh(["label", "list", "--limit", "1000", "--json", fields]))
    commands = plan(labels, existing)
    for command in commands:
        print(f"{command[1]}: {command[2]}", flush=True)
        gh(command)
    print(f"{len(commands)} labels created/updated, {len(labels) - len(commands)} unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
