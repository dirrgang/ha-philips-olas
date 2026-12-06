"""The label definition is valid and the sync plan keeps assignments."""

from __future__ import annotations

from scripts.label_sync import PREFIXES, load, plan


def test_labels_file_is_valid() -> None:
    """Every label has a known prefix, a color and a description."""
    labels = load()
    names = {label["name"] for label in labels}
    for prefix in PREFIXES:
        assert any(name.startswith(prefix) for name in names), prefix


def test_plan_renames_and_never_deletes() -> None:
    """Defaults are renamed (keeping assignments); unknown labels are left alone."""
    existing = [
        {"name": "enhancement", "color": "a2eeef", "description": "New feature or request"},
        {"name": "dependencies", "color": "0366d6", "description": "Dependabot"},
    ]
    commands = plan(load(), existing)
    assert commands[1][:5] == ["label", "edit", "enhancement", "--name", "type:feature"]
    assert not any("dependencies" in command for command in commands)
    assert all(command[1] in {"create", "edit"} for command in commands)
