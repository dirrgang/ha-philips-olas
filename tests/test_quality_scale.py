"""quality_scale.yaml covers every rule of the installed Home Assistant version."""

from __future__ import annotations

import pathlib

import homeassistant.components
from homeassistant.util.yaml import load_yaml

from custom_components.philips_olas import codec

INTEGRATION = pathlib.Path(codec.__file__).parent
# A core RF integration as the source of the current rule names (issue #17).
REFERENCE = (
    pathlib.Path(homeassistant.components.__file__).parent / "novy_cooker_hood/quality_scale.yaml"
)
STATUSES = {"done", "exempt", "todo"}


def _rules(path: pathlib.Path) -> dict[str, object]:
    rules = load_yaml(path)["rules"]
    assert isinstance(rules, dict)
    return rules


def test_every_rule_has_a_status() -> None:
    assert _rules(INTEGRATION / "quality_scale.yaml").keys() == _rules(REFERENCE).keys()


def test_statuses_are_valid_and_exemptions_explained() -> None:
    for rule, value in _rules(INTEGRATION / "quality_scale.yaml").items():
        if isinstance(value, str):
            assert value in STATUSES - {"exempt"}, rule  # an exemption needs a reason
            continue
        assert isinstance(value, dict), rule
        assert value["status"] in STATUSES, rule
        assert str(value.get("comment", "")).strip(), rule
