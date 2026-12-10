"""Installer idempotency tests (Part 11 items 13, 14).

Exercises install_skills.py's write_adapter() in isolation using a temp
directory — never touches the repo's real .cursor/skills or .claude/skills
trees.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install_skills as inst  # noqa: E402


def test_write_adapter_creates_new_file(tmp_path):
    changed = inst.write_adapter(tmp_path, "some-skill", "name: some-skill\ndescription: x", "body text")
    assert changed is True
    assert (tmp_path / "some-skill" / "SKILL.md").is_file()


def test_write_adapter_rerun_with_same_content_is_noop(tmp_path):
    inst.write_adapter(tmp_path, "some-skill", "name: some-skill\ndescription: x", "body text")
    target = tmp_path / "some-skill" / "SKILL.md"
    before_mtime = target.stat().st_mtime_ns
    before_bytes = target.read_bytes()

    changed = inst.write_adapter(tmp_path, "some-skill", "name: some-skill\ndescription: x", "body text")

    assert changed is False
    assert target.stat().st_mtime_ns == before_mtime  # file was never touched
    assert target.read_bytes() == before_bytes


def test_write_adapter_real_content_change_is_written(tmp_path):
    inst.write_adapter(tmp_path, "some-skill", "name: some-skill\ndescription: x", "body text")
    changed = inst.write_adapter(tmp_path, "some-skill", "name: some-skill\ndescription: x", "DIFFERENT body text")
    assert changed is True
    assert "DIFFERENT" in (tmp_path / "some-skill" / "SKILL.md").read_text(encoding="utf-8")


def test_write_adapter_crlf_on_disk_compares_equal_to_lf_generated_content(tmp_path):
    """Windows line-ending handling (Part 11 item 14): simulate what
    core.autocrlf=true produces on checkout (CRLF on disk) for content that
    is logically identical to what the generator would produce (LF). A
    rerun must detect these as equal and perform zero writes — Path.read_text()
    uses universal newlines by default, so this must hold without any
    special-casing in the test or the generator."""
    skill_dir = tmp_path / "some-skill"
    skill_dir.mkdir(parents=True)
    target = skill_dir / "SKILL.md"
    frontmatter = "name: some-skill\ndescription: x"
    body = "body text\nsecond line"
    lf_content = f"---\n{frontmatter}\n---\n\n{body}"
    crlf_content = lf_content.replace("\n", "\r\n")
    target.write_bytes(crlf_content.encode("utf-8"))
    before_bytes = target.read_bytes()

    changed = inst.write_adapter(tmp_path, "some-skill", frontmatter, body)

    assert changed is False, "a pure line-ending difference must not be treated as a content change"
    assert target.read_bytes() == before_bytes, "the file's on-disk bytes must be completely untouched"


def test_write_adapter_crlf_on_disk_with_real_change_still_writes(tmp_path):
    skill_dir = tmp_path / "some-skill"
    skill_dir.mkdir(parents=True)
    target = skill_dir / "SKILL.md"
    frontmatter = "name: some-skill\ndescription: x"
    old_body = "old body"
    lf_content = f"---\n{frontmatter}\n---\n\n{old_body}"
    target.write_bytes(lf_content.replace("\n", "\r\n").encode("utf-8"))

    changed = inst.write_adapter(tmp_path, "some-skill", frontmatter, "new body — genuinely different")

    assert changed is True
    assert "new body" in target.read_text(encoding="utf-8")


def test_installed_catalogue_is_exactly_the_seven_lean_skills_after_w6_cutover():
    """W6/#295 performs the atomic catalogue cutover the transitional tests
    anticipated: the installed catalogue is now EXACTLY the seven lean skills,
    and none of the 21 old-framework skill names are installed. Their
    canonical `skills/*` SOURCE is still retained (a separate test), but they
    are no longer generated as adapters."""
    assert inst.SKILLS == inst.LEAN_SKILLS
    assert len(inst.SKILLS) == 7
    assert len(set(inst.SKILLS)) == len(inst.SKILLS)  # no duplicates
    # #798 deleted the 21 old-framework skills: the installer no longer names them.
    assert not hasattr(inst, "OLD_FRAMEWORK_SKILLS")


def test_only_the_seven_lean_skills_exist_as_adapters_and_as_source():
    """#798 (PRD D1): the old-framework skills are deleted, adapters and source;
    each tree holds exactly the seven lean skills (and `_shared` in the source)."""
    for tree in (inst.CLAUDE_DIR, inst.CURSOR_DIR):
        assert sorted(p.name for p in tree.iterdir() if p.is_dir()) == sorted(inst.SKILLS)
    assert sorted(p.name for p in inst.CANONICAL_DIR.iterdir() if p.is_dir()) == sorted(
        [*inst.SKILLS, "_shared"]
    )


def test_prune_removes_only_names_outside_the_installed_catalogue(tmp_path):
    keep = set(inst.SKILLS)
    for name in list(inst.SKILLS)[:2] + ["stale-old-skill", "another-stale"]:
        (tmp_path / name).mkdir()
    removed = inst.prune_stale_adapters(tmp_path, keep)
    assert sorted(removed) == ["another-stale", "stale-old-skill"]
    for name in list(inst.SKILLS)[:2]:
        assert (tmp_path / name).is_dir()  # kept


def test_lean_skills_are_the_full_seven_after_w4():
    # W2/#291: feature-define, tech-spec, task-plan; W3/#292: implement;
    # W4/#293: verify, release, feature-status -> the full seven. W6 performs
    # the atomic cutover that removes the old 21 in favour of these seven.
    assert inst.LEAN_SKILLS == [
        "feature-define", "tech-spec", "task-plan", "implement",
        "verify", "release", "feature-status",
    ]
    assert len(inst.LEAN_SKILLS) == 7


def test_real_repo_installer_second_run_reports_zero_writes(capsys):
    """End-to-end: run the real installer against the real repo tree twice.
    The first run may legitimately write (first checkout / new skill added);
    the second run, immediately after, must report zero writes — this is
    the exact Part 9/PAC-13 acceptance check, run here as an automated test
    rather than only as a manual two-run demonstration."""
    for name in inst.SKILLS:
        assert (inst.CANONICAL_DIR / name / "SKILL.md").is_file(), f"missing canonical skill {name}"

    assert inst.main() == 0
    capsys.readouterr()  # discard first run's output (may report writes)

    assert inst.main() == 0
    second_run_output = capsys.readouterr().out
    assert "Written/updated: 0" in second_run_output, (
        f"second consecutive installer run must write nothing; got:\n{second_run_output}"
    )
