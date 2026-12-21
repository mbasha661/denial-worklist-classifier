"""Tests that a broken rule file is rejected instead of half-applied."""

from __future__ import annotations

import copy

import pytest

from src.config import ConfigError, load_rules
from src.rules_engine import RulesEngine, RulesError


@pytest.fixture()
def rules() -> dict:
    return copy.deepcopy(load_rules("config/rules.yaml"))


def test_the_shipped_rules_load_and_validate():
    engine = RulesEngine(load_rules("config/rules.yaml"))
    assert len(engine.carc_rules) >= 15
    assert "CO-16" in engine.carc_rules


def test_unknown_action_is_rejected(rules):
    rules["carc_rules"]["CO-16"]["action"] = "write_off"
    with pytest.raises(RulesError, match="action 'write_off'"):
        RulesEngine(rules)


def test_unknown_priority_is_rejected(rules):
    rules["carc_rules"]["CO-16"]["priority"] = "P9"
    with pytest.raises(RulesError, match="priority 'P9'"):
        RulesEngine(rules)


def test_empty_reason_is_rejected(rules):
    rules["carc_rules"]["CO-16"]["reason"] = "  "
    with pytest.raises(RulesError, match="reason cannot be empty"):
        RulesEngine(rules)


def test_bad_deadline_is_rejected(rules):
    rules["carc_rules"]["CO-16"]["deadline_days"] = 0
    with pytest.raises(RulesError, match="deadline_days"):
        RulesEngine(rules)


def test_missing_action_on_a_code_is_rejected(rules):
    del rules["carc_rules"]["CO-16"]["action"]
    with pytest.raises(RulesError, match="missing 'action'"):
        RulesEngine(rules)


def test_missing_unclassified_section_is_rejected(rules):
    del rules["unclassified"]
    with pytest.raises(RulesError, match="unclassified"):
        RulesEngine(rules)


def test_critical_aging_below_escalation_is_rejected(rules):
    rules["aging"]["critical_after_days"] = 30
    with pytest.raises(RulesError, match="critical_after_days"):
        RulesEngine(rules)


def test_action_without_a_bucket_is_rejected(rules):
    del rules["defaults"]["action_buckets"]["appeal"]
    with pytest.raises(RulesError, match="action_buckets"):
        RulesEngine(rules)


def test_bad_payer_override_is_rejected(rules):
    rules["payer_overrides"]["Bluepine Assurance"]["CO-16"]["priority"] = "P0"
    with pytest.raises(RulesError, match="Bluepine Assurance"):
        RulesEngine(rules)


def test_missing_rules_file_raises_config_error():
    with pytest.raises(ConfigError, match="rules file not found"):
        load_rules("config/does-not-exist.yaml")
