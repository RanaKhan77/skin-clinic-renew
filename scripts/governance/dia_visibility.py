"""dia_visibility.py — Feature/task categorisation and fail-closed parent
integrity (Feature #305 / T3, PRD req 14).

Pure functions over issue metadata (title, labels, native parent/children).
GitHub I/O stays in dia_gh; these helpers only decide. The visibility
convention this enforces (inspected from the repo, not invented):

  Feature: `[FEATURE]` title prefix + `governance`/`enhancement` labels.
  Task:    `[TASK]` title prefix, `implementation-task` label, native
           sub-issue of exactly ONE Feature.
  Scratch: `[SCRATCH]` title prefix — recognised and kept separate.
"""

from __future__ import annotations


class VisibilityError(RuntimeError):
    """A Feature/task categorisation or parent-integrity check failed closed."""


FEATURE_LABELS = {"governance", "enhancement"}
_PREFIXES = {"[FEATURE]": "feature", "[TASK]": "task", "[SCRATCH]": "scratch"}


def classify_issue_kind(title: str, labels) -> str:
    """Classify an issue as ``feature`` | ``task`` | ``scratch`` | ``other``
    from its title prefix (AC2). The title-prefix convention is authoritative;
    labels are corroborating and read by the verify_* checks."""
    t = (title or "").strip().upper()
    for prefix, kind in _PREFIXES.items():
        if t.startswith(prefix):
            return kind
    return "other"


def verify_feature_categorisation(title: str, labels) -> None:
    """Fail closed unless the issue is visibly a Feature: the ``[FEATURE]``
    title prefix AND at least one categorisation label (``governance`` /
    ``enhancement``). Every Feature must be visibly categorised (PRD req 14)."""
    if classify_issue_kind(title, labels) != "feature":
        raise VisibilityError(f"issue {title!r} is not categorised as a Feature ([FEATURE] prefix)")
    if not (set(labels or []) & FEATURE_LABELS):
        raise VisibilityError(
            f"Feature {title!r} is missing a categorisation label (one of {sorted(FEATURE_LABELS)})"
        )


def verify_task_parent(task_number: int, feature_number: int, parents) -> None:
    """Fail closed unless the task is a native sub-issue of EXACTLY ONE Feature
    and that Feature is ``feature_number`` (PRD req 14). Zero parents, two or
    more parents, or a conflicting parent each block — a reused task with a
    missing or conflicting parent must never be silently accepted."""
    parents = list(parents or [])
    if len(parents) == 0:
        raise VisibilityError(f"task #{task_number} has no native Feature parent")
    if len(parents) > 1:
        raise VisibilityError(
            f"task #{task_number} has {len(parents)} native parents {parents} — must be exactly one"
        )
    if parents[0] != feature_number:
        raise VisibilityError(
            f"task #{task_number} parent #{parents[0]} conflicts with expected Feature #{feature_number}"
        )
