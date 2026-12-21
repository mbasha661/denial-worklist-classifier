"""Tests for the rules engine: the rule table, the aging rule and the unclassified path."""

from __future__ import annotations

import datetime as dt

import pytest

from src.config import load_rules
from src.rules_engine import DenialRow, RulesEngine

RUN_DATE = dt.date(2026, 12, 21)


@pytest.fixture(scope="module")
def engine() -> RulesEngine:
    return RulesEngine(load_rules("config/rules.yaml"))


def make_row(**overrides) -> DenialRow:
    values = dict(
        claim_id="CLM-TEST-0001",
        payer="Redwood Mutual",
        dos=dt.date(2026, 10, 1),
        billed=500.0,
        allowed=0.0,
        paid=0.0,
        carc="CO-16",
        rarc="",
        remark="",
        days_since_denial=10,
        denial_date=dt.date(2026, 12, 11),
    )
    values.update(overrides)
    return DenialRow(**values)


@pytest.mark.parametrize(
    "code, action",
    [
        ("CO-16", "resubmit"),
        ("CO-18", "human_review"),
        ("CO-29", "appeal"),
        ("CO-45", "human_review"),
        ("CO-97", "human_review"),
        ("CO-197", "appeal"),
        ("CO-11", "resubmit"),
        ("CO-50", "appeal"),
        ("CO-109", "resubmit"),
        ("CO-27", "patient_responsibility"),
        ("PR-1", "patient_responsibility"),
        ("PR-96", "patient_responsibility"),
        ("CO-22", "human_review"),
        ("CO-151", "appeal"),
        ("CO-4", "resubmit"),
        ("CO-119", "patient_responsibility"),
    ],
)
def test_each_known_code_gets_its_configured_action(engine, code, action):
    decision = engine.classify(make_row(carc=code), RUN_DATE)
    assert decision.action == action
    assert decision.priority in engine.priorities
    assert decision.reason
    assert decision.rule_applied == f"carc_rules.{code}"
    assert decision.exception_flag is None


def test_unknown_code_goes_to_review_and_is_flagged(engine):
    decision = engine.classify(make_row(carc="CO-999"), RUN_DATE)
    assert decision.action == "human_review"
    assert decision.exception_flag == "unknown_carc"
    assert "CO-999" in decision.reason
    assert "not in the rule table" in decision.reason
    assert decision.rule_applied == "unclassified.unknown_code"


def test_missing_code_goes_to_review_and_is_flagged(engine):
    decision = engine.classify(make_row(carc=""), RUN_DATE)
    assert decision.action == "human_review"
    assert decision.exception_flag == "missing_carc"
    assert decision.rule_applied == "unclassified.missing_code"


def test_code_matching_ignores_case_and_spaces(engine):
    decision = engine.classify(make_row(carc=" co-16 "), RUN_DATE)
    assert decision.action == "resubmit"
    assert decision.rule_applied == "carc_rules.CO-16"


def test_aging_under_the_threshold_does_not_escalate(engine):
    decision = engine.classify(make_row(carc="CO-16", days_since_denial=89), RUN_DATE)
    assert decision.priority == "P2"
    assert decision.escalated is False


def test_aging_over_the_threshold_escalates_one_level(engine):
    decision = engine.classify(make_row(carc="CO-16", days_since_denial=91), RUN_DATE)
    assert decision.priority == "P1"
    assert decision.escalated is True
    assert "Aged 91 days" in decision.reason


def test_aging_past_the_critical_threshold_sets_the_top_priority(engine):
    decision = engine.classify(make_row(carc="PR-1", days_since_denial=130), RUN_DATE)
    assert decision.priority == "P1"
    assert "filing window at risk" in decision.reason


def test_aging_never_escalates_above_the_top_priority(engine):
    decision = engine.classify(make_row(carc="CO-29", days_since_denial=140), RUN_DATE)
    assert decision.priority == "P1"


def test_unknown_code_is_still_aged(engine):
    decision = engine.classify(make_row(carc="PR-77", days_since_denial=100), RUN_DATE)
    assert decision.action == "human_review"
    assert decision.priority == "P1"
    assert decision.exception_flag == "unknown_carc"


def test_missing_days_is_noted_and_not_guessed(engine):
    decision = engine.classify(make_row(carc="CO-16", days_since_denial=None), RUN_DATE)
    assert decision.priority == "P2"
    assert "aging rule not applied" in decision.reason


def test_large_open_balance_lifts_a_low_priority(engine):
    decision = engine.classify(make_row(carc="PR-1", billed=9000.0, paid=0.0), RUN_DATE)
    assert decision.priority == "P3"
    assert "High value open balance" in decision.reason


def test_large_open_balance_does_not_lift_a_p2(engine):
    decision = engine.classify(make_row(carc="CO-16", billed=9000.0, paid=0.0), RUN_DATE)
    assert decision.priority == "P2"


def test_open_balance_is_billed_minus_paid(engine):
    row = make_row(carc="PR-1", billed=1000.0, paid=400.0)
    assert row.open_balance == 600.0
    assert engine.classify(row, RUN_DATE).priority == "P4"


def test_a_part_payment_can_keep_a_row_below_the_value_threshold(engine):
    row = make_row(carc="PR-1", billed=9000.0, paid=5000.0)
    assert row.open_balance == 4000.0
    assert engine.classify(row, RUN_DATE).priority == "P4"


def test_payer_override_changes_the_action(engine):
    decision = engine.classify(make_row(payer="Bluepine Assurance", carc="CO-197"), RUN_DATE)
    assert decision.action == "human_review"
    assert decision.rule_applied == "payer_overrides.Bluepine Assurance.CO-197"
    assert decision.deadline_days == 20


def test_payer_override_can_change_only_the_deadline(engine):
    decision = engine.classify(make_row(payer="Bluepine Assurance", carc="CO-16"), RUN_DATE)
    assert decision.action == "resubmit"
    assert decision.deadline_days == 15
    assert decision.priority == "P2"


def test_payer_override_turns_a_review_into_an_appeal(engine):
    decision = engine.classify(make_row(payer="Summit Care Network", carc="CO-97"), RUN_DATE)
    assert decision.action == "appeal"
    assert decision.bucket == "Appeal queue"


def test_payer_match_is_case_insensitive(engine):
    decision = engine.classify(make_row(payer="bluepine assurance", carc="CO-197"), RUN_DATE)
    assert decision.action == "human_review"


def test_unknown_payer_falls_back_to_the_national_rule(engine):
    decision = engine.classify(make_row(payer="Some Other Payer", carc="CO-197"), RUN_DATE)
    assert decision.action == "appeal"
    assert decision.rule_applied == "carc_rules.CO-197"


def test_rarc_note_is_added_to_the_reason(engine):
    decision = engine.classify(make_row(carc="CO-16", rarc="N265"), RUN_DATE)
    assert "N265" in decision.reason
    assert decision.action == "resubmit"


def test_deadline_date_counts_from_the_run_date(engine):
    decision = engine.classify(make_row(carc="CO-50"), RUN_DATE)
    assert decision.deadline_days == 60
    assert decision.deadline_date == RUN_DATE + dt.timedelta(days=60)


def test_bucket_follows_the_action(engine):
    for code, bucket in [
        ("CO-16", "Resubmit queue"),
        ("CO-29", "Appeal queue"),
        ("PR-1", "Patient billing"),
        ("CO-18", "Coding review"),
    ]:
        assert engine.classify(make_row(carc=code), RUN_DATE).bucket == bucket


def test_action_label_is_plain_english(engine):
    assert engine.classify(make_row(carc="PR-1"), RUN_DATE).action_label == "Patient responsibility"
