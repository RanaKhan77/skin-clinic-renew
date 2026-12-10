"""The adoption playbook stays in step with the shipped template config."""

import json
import re
from pathlib import Path

import validate_workflow as vw

ROOT = Path(__file__).resolve().parents[3]
PLAYBOOK = (ROOT / "Docs" / "governance" / "adoption-playbook.md").read_text(encoding="utf-8")
TEMPLATE = json.loads(
    (ROOT / "scripts" / "governance" / "dia-workflow-config.json").read_text(encoding="utf-8")
)


def test_playbook_names_every_top_level_config_key():
    keys = [k for k in TEMPLATE if not k.startswith("$")]
    missing = [k for k in keys if f"`{k}`" not in PLAYBOOK and f"`{k}." not in PLAYBOOK]
    assert missing == []


def test_playbook_states_the_required_rules():
    text = PLAYBOOK.lower()
    assert "do not" in text and "create or modify github resources" in text
    assert "before the config is committed" in text and "po" in text
    assert "ready_for_review" in PLAYBOOK and "trigger compatibility" in text
    assert "no_ci" in PLAYBOOK and "validate_workflow.py --adopter" in PLAYBOOK


def test_neutral_documents_exist_and_define_a_valid_invariant():
    for rel in TEMPLATE["canonical_documents"]["paths"]:
        doc = ROOT / rel
        assert doc.is_file() and doc.read_text(encoding="utf-8").strip()
    inv = (ROOT / TEMPLATE["canonical_documents"]["invariants_path"]).read_text(encoding="utf-8")
    assert vw.valid_invariant_ids(inv) == {"inv#1"}
    assert not re.search(r"DIA|dcube", inv, re.I)
