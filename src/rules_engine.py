"""The rules engine: one denial row in, one action, reason, priority and deadline out.

Nothing in this module knows what CO-16 means. The meaning lives in config/rules.yaml,
so a billing analyst can change a rule without touching code. This module only knows how
to look a rule up, apply it, escalate it and work out the deadline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

ACTIONS = ("resubmit", "appeal", "patient_responsibility", "human_review")

ACTION_LABELS = {
    "resubmit": "Resubmit",
    "appeal": "Appeal",
    "patient_responsibility": "Patient responsibility",
    "human_review": "Human review",
}


class RulesError(ValueError):
    """A rule file that is well-formed YAML but not a usable rule set."""


@dataclass
class DenialRow:
    """One row of the denial export, parsed but not yet judged."""

    claim_id: str
    payer: str
    dos: date | None
    billed: float
    allowed: float
    paid: float
    carc: str
    rarc: str
    remark: str
    days_since_denial: int | None
    denial_date: date | None
    raw: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    source_row: int | None = None

    @property
    def open_balance(self) -> float:
        """What the practice still has at stake on this claim."""
        return round(max(self.billed - self.paid, 0.0), 2)

    @property
    def is_classifiable(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class Decision:
    action: str
    priority: str
    reason: str
    deadline_days: int
    deadline_date: date
    bucket: str
    rule_applied: str
    escalated: bool = False
    exception_flag: str | None = None

    @property
    def action_label(self) -> str:
        return ACTION_LABELS.get(self.action, self.action)


class RulesEngine:
    """Looks up, applies and escalates the rules in one loaded rule set."""

    def __init__(self, rules: dict[str, Any]) -> None:
        self.rules = rules
        self._validate()

        defaults = rules["defaults"]
        self.priorities: list[str] = list(defaults["priorities"])
        self.buckets: dict[str, str] = dict(defaults["action_buckets"])
        self.action_deadlines: dict[str, int] = {
            action: int(days) for action, days in defaults["action_deadline_days"].items()
        }
        self.carc_rules: dict[str, dict[str, Any]] = {
            str(code).strip().upper(): dict(rule) for code, rule in rules["carc_rules"].items()
        }
        self.rarc_notes: dict[str, str] = {
            str(code).strip().upper(): str(note) for code, note in (rules.get("rarc_notes") or {}).items()
        }
        self.payer_overrides: dict[str, dict[str, dict[str, Any]]] = {
            str(payer).strip(): {str(code).strip().upper(): dict(rule) for code, rule in codes.items()}
            for payer, codes in (rules.get("payer_overrides") or {}).items()
        }
        self.aging: dict[str, Any] = dict(rules.get("aging") or {})
        self.amounts: dict[str, Any] = dict(rules.get("amounts") or {})
        self.unclassified: dict[str, dict[str, Any]] = {
            key: dict(value) for key, value in (rules.get("unclassified") or {}).items()
        }

    # ---------------------------------------------------------------- validation

    def _validate(self) -> None:
        if not isinstance(self.rules, dict):
            raise RulesError("rules must be a mapping")

        for section in ("defaults", "carc_rules", "unclassified"):
            if section not in self.rules:
                raise RulesError(f"rules file is missing the '{section}' section")

        defaults = self.rules["defaults"]
        priorities = list(defaults.get("priorities") or [])
        if not priorities:
            raise RulesError("defaults.priorities must list the priorities, highest first")

        for action in ACTIONS:
            if action not in (defaults.get("action_buckets") or {}):
                raise RulesError(f"defaults.action_buckets has no bucket for action '{action}'")
            if action not in (defaults.get("action_deadline_days") or {}):
                raise RulesError(f"defaults.action_deadline_days has no deadline for action '{action}'")

        def check_entry(entry: dict[str, Any], where: str) -> None:
            action = entry.get("action")
            if action is not None and action not in ACTIONS:
                raise RulesError(f"{where}: action '{action}' is not one of {', '.join(ACTIONS)}")
            priority = entry.get("priority")
            if priority is not None and priority not in priorities:
                raise RulesError(f"{where}: priority '{priority}' is not one of {', '.join(priorities)}")
            if "deadline_days" in entry:
                try:
                    days = int(entry["deadline_days"])
                except (TypeError, ValueError) as exc:
                    raise RulesError(f"{where}: deadline_days must be a whole number") from exc
                if days <= 0:
                    raise RulesError(f"{where}: deadline_days must be greater than zero")
            if "reason" in entry and not str(entry["reason"]).strip():
                raise RulesError(f"{where}: reason cannot be empty")

        for code, entry in self.rules["carc_rules"].items():
            if not str(code).strip():
                raise RulesError("carc_rules has an empty code")
            if not isinstance(entry, dict):
                raise RulesError(f"carc_rules.{code} must be a mapping")
            for required in ("action", "priority", "reason"):
                if required not in entry:
                    raise RulesError(f"carc_rules.{code} is missing '{required}'")
            check_entry(entry, f"carc_rules.{code}")

        for payer, codes in (self.rules.get("payer_overrides") or {}).items():
            if not isinstance(codes, dict):
                raise RulesError(f"payer_overrides.{payer} must be a mapping of code to rule")
            for code, entry in codes.items():
                if not isinstance(entry, dict):
                    raise RulesError(f"payer_overrides.{payer}.{code} must be a mapping")
                check_entry(entry, f"payer_overrides.{payer}.{code}")

        for key in ("missing_code", "unknown_code"):
            entry = self.rules["unclassified"].get(key)
            if not isinstance(entry, dict):
                raise RulesError(f"unclassified.{key} must be a mapping")
            for required in ("action", "priority", "reason"):
                if required not in entry:
                    raise RulesError(f"unclassified.{key} is missing '{required}'")
            check_entry(entry, f"unclassified.{key}")

        aging = self.rules.get("aging") or {}
        if "escalate_after_days" not in aging or "critical_after_days" not in aging:
            raise RulesError("aging needs escalate_after_days and critical_after_days")
        if int(aging["critical_after_days"]) < int(aging["escalate_after_days"]):
            raise RulesError("aging.critical_after_days cannot be lower than aging.escalate_after_days")
        if aging.get("critical_priority") and aging["critical_priority"] not in priorities:
            raise RulesError("aging.critical_priority is not a known priority")

        amounts = self.rules.get("amounts") or {}
        if amounts and "high_value_threshold" not in amounts:
            raise RulesError("amounts needs high_value_threshold")

    # ------------------------------------------------------------------ helpers

    def _payer_override(self, payer: str) -> tuple[str, dict[str, dict[str, Any]]] | tuple[None, dict]:
        """Match a payer exactly, then case-insensitively. Payer names come from the export."""
        name = (payer or "").strip()
        if name in self.payer_overrides:
            return name, self.payer_overrides[name]
        for known, codes in self.payer_overrides.items():
            if known.lower() == name.lower():
                return known, codes
        return None, {}

    def _bump(self, priority: str, steps: int) -> str:
        if priority not in self.priorities or steps <= 0:
            return priority
        index = max(self.priorities.index(priority) - steps, 0)
        return self.priorities[index]

    @staticmethod
    def _fill(text: str, **values: Any) -> str:
        """Fill {placeholders} without breaking on braces the author did not mean."""
        try:
            return str(text).format(**values)
        except (KeyError, IndexError, ValueError):
            return str(text)

    # ----------------------------------------------------------------- classify

    def classify(self, row: DenialRow, run_date: date | None = None) -> Decision:
        """Decide what to do with one denial row."""
        run_date = run_date or date.today()
        code = (row.carc or "").strip().upper()
        exception_flag: str | None = None

        if not code:
            entry = dict(self.unclassified["missing_code"])
            rule_source = "unclassified.missing_code"
            exception_flag = entry.get("exception_flag", "missing_carc")
        else:
            payer_name, overrides = self._payer_override(row.payer)
            override = overrides.get(code)
            if override is not None:
                base = dict(self.carc_rules.get(code, {}))
                base.update(override)
                entry = base
                rule_source = f"payer_overrides.{payer_name}.{code}"
            elif code in self.carc_rules:
                entry = dict(self.carc_rules[code])
                rule_source = f"carc_rules.{code}"
            else:
                entry = dict(self.unclassified["unknown_code"])
                entry["reason"] = self._fill(entry["reason"], code=code)
                rule_source = "unclassified.unknown_code"
                exception_flag = entry.get("exception_flag", "unknown_carc")

        action = str(entry["action"])
        priority = str(entry["priority"])
        reason = self._fill(entry["reason"], code=code)
        deadline_days = int(entry.get("deadline_days") or self.action_deadlines[action])

        rarc = (row.rarc or "").strip().upper()
        rarc_note = self.rarc_notes.get(rarc)
        if rarc_note:
            reason = f"{reason} {rarc_note}"

        notes: list[str] = []
        escalated = False

        days = row.days_since_denial
        if days is None:
            missing_note = (self.aging.get("notes") or {}).get("missing")
            if missing_note:
                notes.append(str(missing_note))
        else:
            critical_days = int(self.aging["critical_after_days"])
            escalate_days = int(self.aging["escalate_after_days"])
            if days >= critical_days:
                priority = str(self.aging.get("critical_priority", self.priorities[0]))
                critical_note = (self.aging.get("notes") or {}).get("critical")
                if critical_note:
                    notes.append(self._fill(critical_note, days=days))
                escalated = True
            elif days >= escalate_days:
                priority = self._bump(priority, int(self.aging.get("escalate_by", 1)))
                escalate_note = (self.aging.get("notes") or {}).get("escalated")
                if escalate_note:
                    notes.append(self._fill(escalate_note, days=days))
                escalated = True

        if self.amounts:
            threshold = float(self.amounts["high_value_threshold"])
            escalate_from = [str(p) for p in (self.amounts.get("escalate_from") or self.priorities)]
            if row.open_balance >= threshold and priority in escalate_from:
                priority = self._bump(priority, int(self.amounts.get("escalate_by", 1)))
                amount_note = self.amounts.get("note")
                if amount_note:
                    notes.append(self._fill(amount_note, amount=f"{row.open_balance:,.2f}"))
                escalated = True

        if notes:
            reason = " ".join([reason, *notes])

        return Decision(
            action=action,
            priority=priority,
            reason=reason,
            deadline_days=deadline_days,
            deadline_date=run_date + timedelta(days=deadline_days),
            bucket=self.buckets[action],
            rule_applied=rule_source,
            escalated=escalated,
            exception_flag=exception_flag,
        )
