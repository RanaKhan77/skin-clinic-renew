"""#756 T2 — the proof-surface trace duties, one statement per rule where it is consumed.

Tech Spec *Review and trace duties* items 1–6; PRD requirements 5, 6, 8, 9.

#798 retired the proof inventory with its code (T4), its rule text in the skills, the
review brief and the planning playbook (T5), and its last two consumers, the Final
Acceptance bullet and the `verification.md` template section (Verify r2, PRD D3): the S7,
S8, S9, S10 and C9 pins went with them, and
`test_f798_t5_skills.py::test_pf7_no_live_document_carries_the_deleted_756_proof_inventory_rules`
pins their absence. What remains pins the release path.

* S12 support: `dia_release.py` and the release skill name none of it.

Normalised static text in the #710 style; no network, GitHub, git or clock.
"""

from __future__ import annotations

import sys
from pathlib import Path

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# S12 support — the release path names none of it
# ---------------------------------------------------------------------------

NEW_NAMES = (
    "proof_inventory_rows",
    "PROOF_INVENTORY",
    "RELEASE_BLOCKING_VALUES",
    "Release-blocking proof",
    "Proof surface (#756)",
)


def test_s12_the_release_path_names_none_of_the_new_names():
    for rel in ("scripts/governance/dia_release.py", "skills/release/SKILL.md"):
        text = _read(rel)
        named = [name for name in NEW_NAMES if name.lower() in text.lower()]
        assert not named, f"{rel} names {named}"
