"""Load the operational settings and the rule file, and check that both are usable.

Two files, two jobs:
  config/config.ini  where the files are, how to log, how many rows to run
  config/rules.yaml  what an action, a priority and a deadline are for each denial code
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ConfigError(Exception):
    """A settings or rules file that cannot be used as written."""


@dataclass
class AppConfig:
    project_root: Path
    input_workbook: Path
    input_sheet: str | None
    output_dir: Path
    output_workbook: Path
    rules_file: Path
    log_dir: Path
    run_id_prefix: str
    limit: int
    log_level: str
    json_lines: bool


def _resolve(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (root / path).resolve()


def load_config(path: str | Path = "config/config.ini") -> AppConfig:
    """Read config.ini. Relative paths are resolved from the project root."""
    config_path = Path(path).resolve()
    if not config_path.exists():
        raise ConfigError(f"config file not found: {config_path}")

    root = config_path.parent.parent
    parser = configparser.ConfigParser()
    parser.read(config_path, encoding="utf-8")

    for section in ("paths", "run", "logging"):
        if not parser.has_section(section):
            raise ConfigError(f"config file is missing the [{section}] section")

    paths = parser["paths"]
    run = parser["run"]
    logging_section = parser["logging"]

    try:
        limit = int(run.get("limit", "0"))
    except ValueError as exc:
        raise ConfigError(f"[run] limit must be a whole number: {exc}") from exc

    sheet = paths.get("input_sheet", "").strip()
    output_dir = _resolve(root, paths.get("output_dir", "data/output"))
    output_name = Path(paths.get("output_workbook", "denial_action_worklist.xlsx"))
    output_workbook = output_name if output_name.is_absolute() else output_dir / output_name

    return AppConfig(
        project_root=root,
        input_workbook=_resolve(root, paths.get("input_workbook", "")),
        input_sheet=sheet or None,
        output_dir=output_dir,
        output_workbook=output_workbook,
        rules_file=_resolve(root, paths.get("rules_file", "config/rules.yaml")),
        log_dir=_resolve(root, paths.get("log_dir", "logs")),
        run_id_prefix=run.get("run_id_prefix", "DWC").strip() or "DWC",
        limit=limit,
        log_level=logging_section.get("level", "INFO").upper(),
        json_lines=logging_section.getboolean("json_lines", fallback=True),
    )


def load_rules(path: str | Path) -> dict[str, Any]:
    """Read rules.yaml as plain data. The rules engine validates what comes back."""
    rules_path = Path(path)
    if not rules_path.exists():
        raise ConfigError(f"rules file not found: {rules_path}")
    try:
        data = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"rules file is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("rules file must be a mapping at the top level")
    return data
