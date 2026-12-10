"""The one loader for the project's workflow configuration.

Every project-specific value the workflow engine needs (repository, branches,
human owners, the GitHub Project and its statuses, the required CI checks, the
CI path-selection rule, High-Risk paths, canonical documents, the Release
authority registry) lives in ``scripts/governance/dia-workflow-config.json``.
No engine module carries a project value as a literal.

``DIA_WORKFLOW_CONFIG`` names another file instead; the governance test suite
points it at ``tests/fixtures/config/reference-config.json`` (a synthetic services-shaped
project, kept as a worked example) so the tests stay
deterministic whatever a project writes into its own config.

The loaded config is cached per path; ``reset_cache()`` clears it (tests only).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

MIN_PYTHON = (3, 11)


def require_python(minimum: tuple = MIN_PYTHON, version: tuple | None = None) -> None:
    """Fail explicitly on an unsupported interpreter. The governance engine is a separate
    runtime from the project's own: it needs Python 3.11 or later (stdlib only)."""
    found = tuple(version if version is not None else sys.version_info[:3])
    if found[:2] < tuple(minimum)[:2]:
        raise RuntimeError(
            "the governance engine requires Python "
            + ".".join(map(str, minimum))
            + " or later, found "
            + ".".join(map(str, found))
            + " (use a separate governance interpreter; it is independent of the project's runtime)"
        )

DEFAULT_CONFIG = Path(__file__).resolve().parent / "dia-workflow-config.json"
ENV_VAR = "DIA_WORKFLOW_CONFIG"

_CACHE: dict[str, dict[str, Any]] = {}


def config_path() -> Path:
    override = os.environ.get(ENV_VAR)
    return Path(override) if override else DEFAULT_CONFIG


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """The configuration as a dict. Fails closed on a missing or malformed file."""
    resolved = Path(path) if path else config_path()
    key = str(resolved.resolve())
    if key not in _CACHE:
        _CACHE[key] = json.loads(resolved.read_text(encoding="utf-8"))
    return _CACHE[key]


def section(name: str, default: Any = None) -> Any:
    """One top-level section of the configuration, or ``default`` if absent."""
    return load_config().get(name, default)


def reset_cache() -> None:
    _CACHE.clear()


def feature_docs_dir() -> str:
    """The per-Feature records folder (``feature_docs_dir`` in the config), without a trailing
    slash. Every engine path to ``<dir>/<id>/PRD.md``, ``tech-spec.md``, ``verification.md``,
    ``ledger.md`` is built from this one value."""
    value = load_config().get("feature_docs_dir") or "Docs/features"
    return str(value).replace("\\", "/").strip("/")


# ---- the shared path-prefix and component helpers (ci_selection) ------------------------
# ``dia_ci_select`` (CI selection) and ``dia_r4`` (review staleness) both decide from the same
# lists, so both read them here: one normalisation, one prefix match, one component lookup.


def _ci_section() -> dict:
    value = load_config().get("ci_selection")
    return value if isinstance(value, dict) else {}


def norm_prefix(value: Any) -> str:
    """A path prefix without a trailing ``/`` or ``*`` (``shared/``, ``shared``, ``shared/**``
    are one prefix); a file name stays a file name. Non-strings and empties give ``""``."""
    if not isinstance(value, str):
        return ""
    text = value.strip().replace("\\", "/").rstrip("*").rstrip("/")
    return text[2:] if text.startswith("./") else text


def prefixes(values: Any) -> list[str]:
    """Normalised, non-empty prefixes from a config list (anything else is ignored)."""
    return [p for p in (norm_prefix(v) for v in (values or ())) if p]


def under(path: Any, prefix_list: Any) -> bool:
    """``path`` is a prefix itself or lies under one (``startswith`` at a ``/`` boundary, so
    ``shared`` never matches ``shared-x/``; nested prefixes such as ``packages/shared`` work)."""
    if not isinstance(path, str):
        return False
    return any(path == p or path.startswith(p + "/") for p in prefixes(prefix_list))


def ci_components() -> list[dict]:
    """The configured ``ci_selection.components``, normalised: ``{name, paths, tests, commands,
    frontend, fan_out}``. Malformed rows are skipped here and reported by
    ``dia_ci_select.ci_selection_config_problems``."""
    out = []
    for row in _ci_section().get("components") or ():
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"]:
            continue
        cmds = row.get("commands") if isinstance(row.get("commands"), dict) else {}
        out.append(
            {
                "name": row["name"],
                "paths": prefixes(row.get("paths")),
                "tests": prefixes(row.get("tests")),
                "commands": {k: v for k, v in cmds.items() if isinstance(v, str) and v},
                "frontend": row.get("frontend") is True,
                # a frontend component is a separate suite that a fan-out path does not select,
                # unless it opts in (e.g. a shared package the web client imports)
                "fan_out": row.get("selected_by_fan_out", row.get("frontend") is not True) is True,
            }
        )
    return out


def component_roots() -> list[str]:
    """``ci_selection.component_roots`` normalised (``services`` for ``services/``)."""
    return prefixes(_ci_section().get("component_roots"))


def fan_out_prefixes(*, also: bool = False) -> list[str]:
    """``ci_selection.fan_out`` (``also=False``: what Release staleness reads) or, with
    ``also=True``, ``fan_out`` plus ``fan_out_also`` (what CI selection reads)."""
    sel = _ci_section()
    return prefixes([*(sel.get("fan_out") or ()), *((sel.get("fan_out_also") or ()) if also else ())])


def component_of(path: Any) -> str | None:
    """The component a path belongs to, else ``None``: the configured component with the
    longest matching path (nested prefixes allowed), else ``<root>/<name>/<more>`` under a
    ``component_roots`` entry (the name is the segment after the root)."""
    if not isinstance(path, str):
        return None
    best, best_len = None, -1
    for comp in ci_components():
        for prefix in comp["paths"]:
            if len(prefix) > best_len and (path == prefix or path.startswith(prefix + "/")):
                best, best_len = comp["name"], len(prefix)
    if best is not None:
        return best
    for root in component_roots():
        if path.startswith(root + "/"):
            parts = path[len(root) + 1 :].split("/")
            if len(parts) > 1 and parts[0]:
                return parts[0]
    return None
