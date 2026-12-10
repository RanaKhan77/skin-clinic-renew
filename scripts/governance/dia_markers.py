"""dia_markers.py — generic fenced machine-readable JSON marker blocks (W2 / #291).

A single shared primitive for finding/parsing/building small JSON blocks
embedded in GitHub comment or issue bodies: `dia-review`, `dia-decision`
(comments, spec §5) and `dia-mode`, `dia-task` (issue bodies, spec §2.1/§8).
Every marker type enforces the SAME "exactly one block per body" discipline
via this one module, rather than four separate ad hoc parsers — the exact
class of duplicated-critical-helper defect this redesign exists to avoid.
"""

from __future__ import annotations

import json
import re


class MarkerError(RuntimeError):
    """A fenced marker block is absent-when-required, ambiguous (more than
    one block of the same tag in one body), or not valid JSON."""


def _pattern(tag: str) -> re.Pattern:
    return re.compile(r"```" + re.escape(tag) + r"[ \t]*\n(.*?)\n```", re.DOTALL)


def find_fenced_blocks(text: str, tag: str) -> list[str]:
    """Return the raw text content of every fenced code block tagged `tag`
    in `text`, in document order. Does not parse or validate JSON. CRLF/CR
    line endings are normalized to LF before matching so a body fetched from
    the GitHub API (which may contain either) is handled uniformly."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [m.group(1).strip() for m in _pattern(tag).finditer(normalized)]


def _reject_duplicate_keys(pairs: list) -> dict:
    """`object_pairs_hook` for `json.loads`: raises ValueError the moment the
    SAME key appears twice in one JSON object, at ANY nesting level (the hook
    fires for every object the decoder encounters, so a duplicate inside a
    nested suggestion entry is caught too — not just at the top level).
    Python's default decoder silently keeps the LAST value for a repeated
    key; that would let a spoofed/duplicated field silently override an
    already-validated one, so every strict parse in this module goes through
    this hook instead of a bare `json.loads`."""
    seen: set = set()
    result: dict = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate key {key!r} in JSON object")
        seen.add(key)
        result[key] = value
    return result


def strict_json_loads(text: str):
    """Parse `text` as JSON, rejecting duplicate object keys at every
    nesting level. Raises `ValueError` (including `json.JSONDecodeError`, a
    `ValueError` subclass) on any parse failure, including a duplicate key.
    This is the ONE place JSON parsing happens for every marker type — reuse
    it rather than calling `json.loads` directly."""
    return json.loads(text, object_pairs_hook=_reject_duplicate_keys)


def try_extract_marker(text: str, tag: str) -> dict | None:
    """Return the parsed JSON object from the fenced block tagged `tag` in
    `text`, or None if no such block is present at all (a normal, non-error
    state used by resumability checks). Fails closed (raises MarkerError) if
    the tag IS present but ambiguous (more than one block), the block's
    content is not valid JSON, contains a duplicate key, or is not a JSON
    object — a bad marker is never silently treated as absent."""
    blocks = find_fenced_blocks(text, tag)
    if not blocks:
        return None
    if len(blocks) > 1:
        raise MarkerError(
            f"ambiguous: {len(blocks)} fenced {tag!r} blocks found in one body — expected exactly one"
        )
    try:
        obj = strict_json_loads(blocks[0])
    except ValueError as exc:
        raise MarkerError(f"fenced {tag!r} block is not valid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise MarkerError(f"fenced {tag!r} block must be a JSON object, got {type(obj).__name__}")
    return obj


def extract_marker(text: str, tag: str) -> dict:
    """Like `try_extract_marker`, but raises MarkerError if the block is
    absent (use this where a marker is REQUIRED, not merely resumable)."""
    obj = try_extract_marker(text, tag)
    if obj is None:
        raise MarkerError(f"no fenced {tag!r} block found")
    return obj


def build_marker(tag: str, payload: dict) -> str:
    """Render a canonical fenced block of `tag` containing `payload` as
    compact JSON, ready to embed into a comment/issue body."""
    body = json.dumps(payload, sort_keys=False, ensure_ascii=False)
    return f"```{tag}\n{body}\n```"
