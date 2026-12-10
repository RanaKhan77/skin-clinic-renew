"""dia_agent_guard.py — PreToolUse hook: implementation agents may not push or write GitHub state.

#798 T3 (PRD L7, tech spec §6). A practical guard, **not a security boundary**: when the
hook input carries ``agent_id`` (a subagent call) it denies ``git push`` and ``send-pack``,
git remote and config writes, ``gh`` write verbs and non-GET ``gh api`` calls, ``dia_gh``
write methods, and any command or MCP call naming ``github.com``/``api.github.com``.
Unparseable subagent input is denied. Coordinator calls (no ``agent_id``) pass untouched.

Known bypasses (detected at integration, Verify and release, not here): a script file the
agent wrote, command forms this parser does not see (aliases, variables, encoded
commands), and MCP servers whose names and inputs do not reveal a GitHub write.

inv#24: the decision output and ``logs/dia_agent_guard.jsonl`` carry only the decision,
the rule, the tool name and the agent/permission mode — never the command text.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path

GIT_VALUE_OPTS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--exec-path",
    "--config-env",
}
REMOTE_WRITES = {"add", "set-url", "remove", "rm", "rename", "set-head", "set-branches"}
CONFIG_READ_FLAGS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list"}
GH_READ_GROUPS = {"search", "help", "version", "--version", "--help", "browse", "status"}
GH_READ_VERBS = {
    "view",
    "list",
    "ls",
    "status",
    "diff",
    "checks",
    "watch",
    "download",
    "clone",
    "checkout",
}
GH_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
DIA_GH_WRITES = re.compile(
    r"\b(create_blob|create_ref|cas_update_ref|delete_ref|set_labels|create_issue|comment_on_issue"
    r"|update_issue_comment|close_issue|link_sub_issues|link_blocked_by|set_field_by_name|set_status"
    r"|replace_status_options|refresh_status_options|set_item_status|create_draft_pr|mark_pr_ready"
    r"|mark_pr_draft"
    r"|squash_merge|mutation)\b"
)
# A quoted argument is re-parsed as a command only after a command-string flag (bash -c,
# powershell -Command, cmd /c, iex), so a commit message mentioning "git push" stays inert.
COMMAND_STRING_FLAGS = {"-c", "/c", "-command", "iex", "invoke-expression"}
START_PROCESS = {"start-process", "saps", "start"}
START_PROCESS_VALUE_OPTS = {
    "-workingdirectory",
    "-verb",
    "-windowstyle",
    "-credential",
    "-redirectstandardinput",
    "-redirectstandardoutput",
    "-redirectstandarderror",
}
MCP_READ_PREFIXES = ("get", "list", "search", "read", "view")
REASON = "dia_agent_guard denied ({rule}): implementation agents must not push or write GitHub state; the coordinator owns those writes (#798 L7)."


def _tokens(text: str) -> list[str]:
    text = text.replace("\r", " ").replace("\n", " ; ")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
        lex.whitespace_split, lex.escape = True, ""
        return list(lex)
    except ValueError:
        return re.findall(r"[;&|()]+|[^\s;&|()'\"]+", text)


def _exe(token: str) -> str:
    name = re.split(r"[\\/]", token)[-1].lower()
    return name[:-4] if name.endswith((".exe", ".cmd")) else name


def _git(args: list[str]) -> str | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUE_OPTS else 1
    sub, rest = (args[i], args[i + 1 :]) if i < len(args) else ("", [])
    if sub in ("push", "send-pack"):
        return "git-push"
    if sub == "remote" and rest and rest[0] in REMOTE_WRITES:
        return "git-remote-write"
    if sub == "config":
        positional = [a for a in rest if not a.startswith("-")]
        if CONFIG_READ_FLAGS & set(rest) or positional[:1] in (["get"], ["list"]):
            return None
        if len(positional) >= 2 or any(
            a.startswith(("--unset", "--add", "--replace", "--re", "-e", "--edit")) for a in rest
        ):
            return "git-config-write"
    return None


def _gh(args: list[str]) -> str | None:
    value_of = {j + 1: a for j, a in enumerate(args) if a in ("-R", "--repo", "-X", "--method")}
    positional = [a for j, a in enumerate(args) if not a.startswith("-") and j not in value_of]
    if not positional or positional[0] in GH_READ_GROUPS:
        return None
    if positional[0] != "api":
        return None if len(positional) > 1 and positional[1] in GH_READ_VERBS else "gh-write"
    methods = [v for j, v in value_of.items() if args[j - 1] in ("-X", "--method")]
    methods += [
        a[2:] if a.startswith("-X") else a.split("=", 1)[1]
        for a in args
        if re.match(r"-X\w|--method=", a)
    ]
    if methods:
        return None if all(m.upper() == "GET" for m in methods) else "gh-api-write"
    if GH_FIELD_FLAGS & set(args) or any(
        a.startswith(("--field=", "--raw-field=", "--input=")) for a in args
    ):
        graphql = len(positional) > 1 and positional[1] == "graphql"
        return "gh-api-write" if not graphql or "mutation" in " ".join(args).lower() else None
    return None


def _start_process(args: list[str]) -> str:
    """Rebuild ``Start-Process [-FilePath] f [-ArgumentList] a`` as the command line ``f a``."""
    named, positional, i = {}, [], 0
    while i < len(args):
        key = args[i].lower()
        if key in ("-filepath", "-argumentlist", "-args") or key in START_PROCESS_VALUE_OPTS:
            named[key], i = (args[i + 1] if i + 1 < len(args) else ""), i + 2
        elif key.startswith("-"):
            i += 1
        else:
            positional.append(args[i])
            i += 1
    if "-filepath" in named:
        positional.insert(0, named["-filepath"])
    argument_list = named.get("-argumentlist", named.get("-args", ""))
    return " ".join(positional + [argument_list]).replace(",", " ")


def _command_rule(text: str, depth: int = 0) -> str | None:
    if "github.com" in text.lower():
        return "names-github-host"
    if re.search(r"\bdia_gh\b", text) and DIA_GH_WRITES.search(text):
        return "dia_gh-write"
    segment: list[str] = []
    for tok in _tokens(text) + [";"]:
        if tok and set(tok) <= set(";&|()"):
            for i, word in enumerate(segment):
                if _exe(word) in START_PROCESS and depth < 3:
                    rule = _command_rule(_start_process(segment[i + 1 :]), depth + 1)
                else:
                    rule = {"git": _git, "gh": _gh}.get(_exe(word), lambda _: None)(
                        segment[i + 1 :]
                    )
                if rule:
                    return rule
            segment = []
            continue
        nested = depth > 0 or (segment and segment[-1].lower() in COMMAND_STRING_FLAGS)
        segment.append(tok)
        if nested and depth < 3 and re.search(r"[\s,\[\]{}]", tok):
            rule = _command_rule(re.sub(r"[,\[\]{}]", " ", tok), depth + 1)
            if rule:
                return rule
    return None


def decide(raw: str) -> tuple[str, str, dict]:
    """Return (decision, rule, payload) for one hook input; decision is 'allow' or 'deny'."""
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("hook input is not an object")
    except ValueError:
        return (
            ("deny", "unparseable-input", {})
            if "agent_id" in raw
            else ("allow", "unparseable-coordinator", {})
        )
    if payload.get("agent_id") is None:
        return "allow", "coordinator", payload
    tool, tool_input = str(payload.get("tool_name", "")), payload.get("tool_input")
    if tool == "Monitor" and isinstance(tool_input, dict) and "command" not in tool_input:
        rule = "names-github-host" if "github.com" in json.dumps(tool_input).lower() else None
    elif tool in ("Bash", "PowerShell", "Monitor"):  # Monitor runs a shell command like Bash
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if not isinstance(command, str) or not command.strip():
            return "deny", "unparseable-input", payload
        rule = _command_rule(command)
    elif tool.startswith("mcp__"):
        action = tool.rsplit("__", 1)[-1].lower()
        if "github" in tool.lower() and not action.startswith(MCP_READ_PREFIXES):
            rule = "github-mcp-write"
        else:
            rule = "names-github-host" if "github.com" in json.dumps(tool_input).lower() else None
    else:
        rule = None
    return ("deny", rule, payload) if rule else ("allow", "no-match", payload)


def _log(decision: str, rule: str, payload: dict) -> None:
    try:
        base = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decision": decision,
            "rule": rule,
            "tool": str(payload.get("tool_name", "?"))[:100],
            "subagent": payload.get("agent_id") is not None or rule == "unparseable-input",
            "agent_type": str(payload.get("agent_type", ""))[:64],
            "permission_mode": str(payload.get("permission_mode", ""))[:32],
        }
        (base / "logs").mkdir(parents=True, exist_ok=True)
        with open(base / "logs" / "dia_agent_guard.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except Exception:  # logging never changes the decision
        pass


UNSUPPORTED_NOTICE = (
    "dia_agent_guard: Python {found} is older than the supported 3.11; the guard still enforces "
    "its denials, but run the governance tooling on Python 3.11 or later."
)


def main() -> int:
    if sys.version_info[:2] < (3, 11):
        print(
            UNSUPPORTED_NOTICE.format(found=".".join(map(str, sys.version_info[:3]))),
            file=sys.stderr,
        )
    raw = sys.stdin.read()
    try:
        decision, rule, payload = decide(raw)
    except Exception:  # fail closed for subagents on any internal error
        decision, rule, payload = ("deny" if "agent_id" in raw else "allow"), "guard-error", {}
    _log(decision, rule, payload)
    if decision == "deny":
        out = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON.format(rule=rule),
        }
        print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
