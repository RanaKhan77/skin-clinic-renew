"""A hermetic lane world for fixture T6 (B5, B6, B7) and PF-5: real git in temporary
repositories, and an in-memory GitHub.

* ``origin`` is a bare repository standing in for GitHub's copy of the Feature branch. The
  Feature-branch compare-and-swap is a real ``git push --force-with-lease`` into it, exactly the
  transport `dia_gh.cas_update_ref` uses, so a lost CAS is git's own ``(stale info)``.
* ``coord`` is the coordinator's clone, with the Feature branch checked out; every lane worktree
  is a ``git worktree`` of it, so task branches share its object store.
* The reservation ref, issues, comments and Status live in memory (`Client`), with GitHub's
  create-if-absent and server-side CAS semantics.

Nothing here touches the real repository, its git dir, any ``refs/dia/*`` or the network.
"""

from __future__ import annotations

import copy
import shutil
import subprocess
import threading
from pathlib import Path

import dia_gh
import dia_implement as di
import dia_lock as dl

FEATURE = 710
FEATURE_BRANCH = "feature/f710-fixture"
PR = 745
OWNER = "product-owner"
BOT = "coordinator-bot"
REPOSITORY = "example-org/example-repo"


def git(root, *args, check=True):
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip() if check else done


def commit(root, files, message):
    """Write `files` (``{path: text or None}``; None deletes) and commit them. Returns HEAD."""
    for rel, text in files.items():
        path = Path(root) / rel
        if text is None:
            git(root, "rm", "-q", rel)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        git(root, "add", rel)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


def _init(root):
    git(root, "config", "user.email", "t@example.invalid")
    git(root, "config", "user.name", "t")
    git(root, "config", "core.autocrlf", "false")


class Client:
    """In-memory GitHub (reservation ref, issues, Status) plus the real-git Feature branch."""

    def __init__(self, world):
        self.world = world
        self.refs: dict = {}
        self.blobs: dict = {}
        self.issues: dict = {}
        self.status_writes: list = []
        self.before_branch_cas = None  # fault injection: runs just before the push
        self._n = 0
        self._comment = 9000
        self._mutex = threading.Lock()

    # --- reservation (GitHub refs) ------------------------------------------
    def create_blob(self, content):
        with self._mutex:
            self._n += 1
            sha = f"{self._n:040x}"
            self.blobs[sha] = content
            return sha

    def create_ref(self, ref, sha):
        with self._mutex:
            if ref in self.refs:
                raise dia_gh.RefExistsError(f"HTTP 422 {ref}")
            self.refs[ref] = sha

    def read_ref(self, ref):
        return self.refs.get(ref)

    def read_blob(self, sha):
        return self.blobs[sha]

    def delete_ref(self, ref):
        self.refs.pop(ref, None)

    def cas_update_ref(self, ref, sha, expected):
        if ref.startswith("refs/heads/"):
            if self.before_branch_cas is not None:
                self.before_branch_cas()
            done = git(
                self.world.coord,
                "push",
                "-q",
                "origin",
                f"{sha}:{ref}",
                f"--force-with-lease={ref}:{expected}",
                check=False,
            )
            if done.returncode == 0:
                return
            if "stale info" in f"{done.stderr}{done.stdout}".lower():
                raise dia_gh.RefCasError(f"{ref} moved: {done.stderr.strip()}")
            raise dia_gh.DiaGhError(f"push failed: {done.stderr.strip()}")
        with self._mutex:
            if self.refs.get(ref) != expected:
                raise dia_gh.RefCasError(f"{ref} moved")
            self.refs[ref] = sha

    # --- the Feature branch (origin) ----------------------------------------
    def read_branch_oid(self, branch):
        done = git(self.world.origin, "rev-parse", "--verify", f"refs/heads/{branch}", check=False)
        return done.stdout.strip() if done.returncode == 0 else None

    # --- issues and Status ---------------------------------------------------
    def issue(self, n):
        return self.issues.setdefault(
            n,
            {
                "state": "OPEN",
                "title": f"issue {n}",
                "body": f"body {n}",
                "labels": [],
                "label_names": [],
                "status": "In Progress",
                "comments": [],
            },
        )

    def read_issue(self, n):
        issue = self.issue(n)
        return {k: issue[k] for k in ("state", "title", "body", "labels", "label_names")}

    def read_field_value(self, n, field):
        return self.issue(n)["status"]

    def list_issue_comments(self, n):
        return copy.deepcopy(self.issue(n)["comments"])

    def comment_on_issue(self, n, body, author=BOT):
        self._comment += 1
        self.issue(n)["comments"].append(
            {
                "id": self._comment,
                "body": body,
                "author_login": author,
                "created_at": "2026-09-30T00:00:00Z",
                "updated_at": "2026-09-30T00:00:00Z",
                "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/{n}",
            }
        )
        return self._comment

    def set_status(self, n, expected_current, new_status):
        """Optimistic concurrency, as `dia_gh.set_status` with an expected current value."""
        with self._mutex:
            current = self.issue(n)["status"]
            if expected_current is not None and current != expected_current:
                raise dia_gh.DiaGhError(
                    f"optimistic-concurrency: #{n} is {current!r}, not {expected_current!r}"
                )
            self.issue(n)["status"] = new_status
            self.status_writes.append((n, expected_current, new_status))

    def read_pr_surface(self, pr_number):
        head = self.read_branch_oid(FEATURE_BRANCH)
        return {
            "number": pr_number,
            "headOid": head,
            "baseRef": "develop",
            "state": "OPEN",
            "isDraft": True,
            "merged": False,
            "mergedAt": None,
            "closedAt": None,
            "title": "feat(#101)",
            "body": "pr body",
            "labels": [],
        }

    def list_pr_reviews(self, pr_number):
        return []

    def list_pr_review_comments(self, pr_number):
        return []


class LaneWorld:
    """``origin`` (bare), ``coord`` (the coordinator's clone on the Feature branch) and lanes."""

    def __init__(self, tmp_path, files=None, *, template=None):
        """Build the world from `files`, or copy a `template` world (built once per module),
        which costs no git process beyond re-pointing ``origin``."""
        self.tmp = Path(tmp_path)
        self.origin = self.tmp / "origin.git"
        self.coord = self.tmp / "coord"
        if template is not None:
            shutil.copytree(template.origin, self.origin)
            shutil.copytree(template.coord, self.coord)
            git(self.coord, "remote", "set-url", "origin", str(self.origin))
            self.base = template.base
        else:
            git(self.tmp, "init", "-q", "--bare", "-b", FEATURE_BRANCH, str(self.origin))
            self.coord.mkdir()
            git(self.coord, "init", "-q", "-b", FEATURE_BRANCH)
            _init(self.coord)
            self.base = commit(self.coord, files, "base")
            git(self.coord, "remote", "add", "origin", str(self.origin))
            git(self.coord, "push", "-q", "origin", f"{FEATURE_BRANCH}:{FEATURE_BRANCH}")
        self.client = Client(self)
        self.worktrees: dict = {}

    # --- git ------------------------------------------------------------------
    def feature_head(self):
        return self.client.read_branch_oid(FEATURE_BRANCH)

    def local_head(self):
        return git(self.coord, "rev-parse", "HEAD")

    def worktree(self, key, base):
        """A lane worktree on ``task/f710-<key>`` created from `base` (an existing one is
        reused: a lane whose start was refused keeps nothing but its worktree)."""
        if key in self.worktrees:
            return self.worktrees[key]
        path = self.tmp / "lanes" / key.lower()
        git(self.coord, "worktree", "add", "-q", "-b", f"task/f710-{key.lower()}", str(path), base)
        _init(path)
        self.worktrees[key] = path
        return path

    def agent_push(self, files, message="agent write"):
        """A concurrent agent writing the Feature branch directly (case 13)."""
        rogue = self.tmp / "rogue"
        if not rogue.exists():
            git(self.tmp, "clone", "-q", "-b", FEATURE_BRANCH, str(self.origin), str(rogue))
            _init(rogue)
        git(rogue, "pull", "-q", "--ff-only", "origin", FEATURE_BRANCH)
        sha = commit(rogue, files, message)
        git(rogue, "push", "-q", "origin", f"HEAD:{FEATURE_BRANCH}")
        return sha

    def tree(self, revision):
        return git(self.coord, "rev-parse", f"{revision}^{{tree}}")


# ---------------------------------------------------------------------------
# Lanes, records and the real review-recording path
# ---------------------------------------------------------------------------


def lane(task, key, base, worktree=None):
    """An r5 lane ."""
    return dl.build_lane(
        task=task,
        task_key=key,
        implementation_agent_id=f"agent-f1-{key.lower()}-impl",
        worktree=str(worktree) if worktree else f".dia-worktrees/f710-{key.lower()}",
        task_branch=f"task/f710-{key.lower()}",
        base_revision=base,
    )


def reservation(first_lane, authorized=1, session="11111111-1111-4111-8111-111111111111"):
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="agent-f1-coord",
        session_id=session,
        owner="example-po",
        acquired_at="audit-only",
        authorized_max_parallel_tasks=authorized,
        lane=first_lane,
    )


def review_body(task, key, revision, reviewer, scope="full", basis=None):
    from dia_markers import build_marker

    payload = {
        "v": 1,
        "feature": FEATURE,
        "task": task,
        "taskKey": key,
        "reviewedRevision": revision,
        "scope": scope,
        "basis": basis or {"priorReviewComment": None, "deltaFrom": None},
        "verdict": "PASS",
        "findings": [],
        "reexecuted": [],
        "reviewerAgentId": reviewer,
    }
    return "Review.\n\n" + build_marker("dia-task-review", payload)


def review(world, record, oid, task, key, *, scope="full", basis=None):
    """The real Review -> record path for one lane, at its worktree head : appoint a
    fresh reviewer by CAS, post the review, and record it through `dia_lock.record_review`.
    Returns ``(record, oid, R)``."""
    revision = git(world.worktrees[key], "rev-parse", "HEAD")
    reviewer = f"agent-f1-{key.lower()}-rev-{revision[:6]}"
    record, oid = dl.transition(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=task,
        to_state="active",
        updates={"reviewerAgentId": reviewer},
    )
    text = review_body(task, key, revision, reviewer, scope=scope, basis=basis)
    comment_id = world.client.comment_on_issue(task, text)
    outcome = di.classify_task_review(text, lane=dl.lane_view(record, task))
    record, oid = dl.record_review(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=task,
        outcome=outcome,
        comment_id=comment_id,
        contract={"feature": FEATURE, "taskKey": key},
    )
    return record, oid, revision
