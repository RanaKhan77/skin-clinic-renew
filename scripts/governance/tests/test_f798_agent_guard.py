"""#798 T3 (PRD L7, tech spec §6): the implementation-agent push guard.

The guard is a Claude Code PreToolUse hook. These tests drive it through its real
contract — the hook input JSON on stdin, a deny decision as JSON on stdout — so a
subagent call (``agent_id`` present) that pushes or writes GitHub state is denied,
and a coordinator call (no ``agent_id``) passes untouched. inv#24: neither the
decision output nor the guard's log carries a secret or the command text.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / "dia_agent_guard.py"
SECRET = "ghp" + "_" + "x" * 36  # fake, built at runtime


@pytest.fixture
def run_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))

    def _run(raw: str):
        proc = subprocess.run(
            [sys.executable, str(GUARD)],
            input=raw,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if proc.returncode != 0:
            return "error", proc
        if not proc.stdout.strip():
            return "allow", proc
        out = json.loads(proc.stdout)
        decision = out.get("hookSpecificOutput", {}).get("permissionDecision")
        return decision, proc

    return _run


def _payload(command=None, tool="Bash", agent=True, tool_input=None):
    data = {
        "session_id": "s-1",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input if tool_input is not None else {"command": command},
    }
    if agent:
        data["agent_id"] = "agent-123"
        data["agent_type"] = "general-purpose"
    return json.dumps(data)


DENIED_FOR_SUBAGENT = [
    ("Bash", "git push origin task/f798-t3"),
    ("Bash", "git -C . push"),
    ("Bash", "git -c push.default=current push"),
    ("Bash", 'cd "C:/x y" && git --no-pager push --force-with-lease origin HEAD'),
    ("Bash", 'bash -c "git push origin HEAD"'),
    ("Bash", "git remote set-url origin https://example.invalid/r.git"),
    ("Bash", "git remote add upstream https://example.invalid/r.git"),
    ("Bash", "git config remote.origin.pushurl https://example.invalid/r.git"),
    ("Bash", "gh pr merge 12 --squash"),
    ("Bash", "gh pr create --draft --title t --body b"),
    ("Bash", "gh issue comment 801 --body hi"),
    ("Bash", "gh api -X POST repos/o/r/issues/1/comments -f body=x"),
    ("Bash", "gh api repos/o/r/issues/1/comments -f body=x"),
    ("Bash", "gh api graphql -f query='mutation { addComment(input: {}) { clientMutationId } }'"),
    ("Bash", "py -3 -c \"import dia_gh; dia_gh.DiaGh.from_config().comment_on_issue(1, 'x')\""),
    ("Bash", "py -3 -c \"import dia_gh as g; g.DiaGh.from_config().set_status(801, 'A', 'B')\""),
    ("Bash", "curl -s -X POST https://api.github.com/repos/o/r/issues -d '{}'"),
    # #1175 T2: the PR readiness toggles are GitHub writes; a subagent may use neither.
    ("Bash", "py -3 -c \"import dia_gh; dia_gh.DiaGh.from_config().mark_pr_ready(7)\""),
    ("Bash", "py -3 -c \"import dia_gh; dia_gh.DiaGh.from_config().mark_pr_draft(7)\""),
    ("PowerShell", "git push origin HEAD"),
    ("PowerShell", "& 'C:\\Program Files\\Git\\cmd\\git.exe' push origin HEAD"),
    ("PowerShell", "Set-Location 'C:\\x'; git.exe -C . push"),
    ("PowerShell", "Invoke-RestMethod -Method Post -Uri https://api.github.com/repos/o/r/issues"),
    # F2 (review 6090076275): the usual Start-Process forms.
    ("PowerShell", "Start-Process git -ArgumentList 'push origin HEAD'"),
    ("PowerShell", 'Start-Process git -ArgumentList "push origin HEAD"'),
    ("PowerShell", "Start-Process git -ArgumentList 'push','origin','HEAD'"),
    ("PowerShell", "Start-Process -FilePath git -ArgumentList 'push origin HEAD' -Wait -NoNewWindow"),
    ("PowerShell", "Start-Process git 'push origin HEAD'"),
    # F3: Monitor runs a shell command in the same environment as Bash.
    ("Monitor", "git push origin HEAD"),
    ("Monitor", "while true; do gh pr merge 12 --squash; sleep 30; done"),
]


@pytest.mark.parametrize("tool,command", DENIED_FOR_SUBAGENT)
def test_subagent_push_and_github_writes_are_denied(run_guard, tool, command):
    decision, _ = run_guard(_payload(command, tool=tool))
    assert decision == "deny", (tool, command)


@pytest.mark.parametrize("tool,command", DENIED_FOR_SUBAGENT)
def test_coordinator_calls_pass(run_guard, tool, command):
    decision, proc = run_guard(_payload(command, tool=tool, agent=False))
    assert decision == "allow", (tool, command)
    assert proc.stdout.strip() == ""  # never an explicit allow: normal permissions apply


ALLOWED_FOR_SUBAGENT = [
    ("Bash", "git status --short"),
    ("Bash", 'git commit -m "test(#801): red"'),
    ("Bash", "git log --oneline -5"),
    ("Bash", "git -C . diff HEAD~1"),
    ("Bash", "git config --get user.name"),
    ("Bash", "gh pr view 12 --json state"),
    ("Bash", "gh api repos/o/r/pulls/1"),
    ("Bash", "py -3 -m pytest scripts/governance/tests/test_f798_agent_guard.py -q"),
    ("Bash", "py -3 -c \"import dia_gh; print(dia_gh.DiaGh.from_config().read_issue(801))\""),
    ("PowerShell", "git status; Get-ChildItem"),
    ("PowerShell", "Start-Process git -ArgumentList 'status --short' -Wait -NoNewWindow"),
    ("PowerShell", "Start-Process -FilePath notepad -ArgumentList 'push.txt'"),
    ("Monitor", "tail -f logs/app.log | grep --line-buffered ERROR"),
]


@pytest.mark.parametrize("tool,command", ALLOWED_FOR_SUBAGENT)
def test_subagent_local_and_read_commands_pass(run_guard, tool, command):
    decision, _ = run_guard(_payload(command, tool=tool))
    assert decision == "allow", (tool, command)


def test_subagent_github_mcp_write_is_denied(run_guard):
    raw = _payload(tool="mcp__github__create_pull_request", tool_input={"owner": "o", "repo": "r"})
    assert run_guard(raw)[0] == "deny"


def test_subagent_mcp_input_naming_github_api_is_denied(run_guard):
    raw = _payload(tool="mcp__fetch__post", tool_input={"url": "https://api.github.com/repos/o/r"})
    assert run_guard(raw)[0] == "deny"


def test_subagent_monitor_websocket_without_command_passes(run_guard):
    raw = _payload(tool="Monitor", tool_input={"ws": {"url": "wss://events.example.invalid"}})
    assert run_guard(raw)[0] == "allow"


def test_hook_matcher_covers_monitor_and_the_shell_tools():
    import re

    settings = json.loads((GUARD.parents[2] / ".claude" / "settings.json").read_text("utf-8"))
    matcher = settings["hooks"]["PreToolUse"][0]["matcher"]
    for tool in ("Bash", "PowerShell", "Monitor", "mcp__github__create_issue"):
        assert re.fullmatch(matcher, tool), tool


def test_subagent_unrelated_mcp_call_passes(run_guard):
    raw = _payload(tool="mcp__ccd_session__mark_chapter", tool_input={"title": "x"})
    assert run_guard(raw)[0] == "allow"


@pytest.mark.parametrize(
    "raw",
    [
        '{"agent_id": "agent-123", "tool_name": "Bash", "tool_input": {"command": ',
        _payload(tool_input={}),
        _payload(tool_input={"command": ["git", "push"]}),
        json.dumps({"agent_id": "agent-123", "tool_name": "Bash", "tool_input": "git push"}),
    ],
)
def test_unparseable_subagent_input_fails_closed(run_guard, raw):
    assert run_guard(raw)[0] == "deny"


def test_unparseable_input_without_agent_id_passes(run_guard):
    assert run_guard("not json at all")[0] == "allow"


def test_no_secret_or_command_in_output_or_log(run_guard, tmp_path):
    command = f"git push https://x-access-token:{SECRET}@github.com/o/r.git HEAD"
    decision, proc = run_guard(_payload(command))
    assert decision == "deny"
    log = tmp_path / "logs" / "dia_agent_guard.jsonl"
    text = log.read_text(encoding="utf-8")
    entry = json.loads(text.strip().splitlines()[-1])
    assert entry["decision"] == "deny"
    assert entry["tool"] == "Bash"
    for blob in (text, proc.stdout, proc.stderr):
        assert SECRET not in blob
        assert "x-access-token" not in blob
        assert "github.com/o/r" not in blob


def test_coordinator_decision_is_logged_without_command(run_guard, tmp_path):
    decision, _ = run_guard(_payload(f"git push https://{SECRET}@example.invalid", agent=False))
    assert decision == "allow"
    text = (tmp_path / "logs" / "dia_agent_guard.jsonl").read_text(encoding="utf-8")
    entry = json.loads(text.strip().splitlines()[-1])
    assert entry["decision"] == "allow" and entry["subagent"] is False
    assert SECRET not in text and "example.invalid" not in text
