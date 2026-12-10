# Guide: request the planning review and record the decision (for the human)

The rules are in `review-planning.md`, `README-lean.md` and `scripts/governance/dia_envelope.py`; this page only gives the practical steps and restates none of them. ChatGPT reviews and replies. **You** post the review and the decision: nothing here is automated, and ChatGPT never posts, decides or merges. Replace `<N>` (Feature), `<T>` (a task), `<owner/repo>` and `<package-id>`.

## 1. Collect the planning package

Commit and push the PRD and the tech spec first: the review covers the committed versions. The planning package id is printed by `Plan tasks for #<N>`, and `Status of #<N>` (read-only) reports it again when the next action is this review. If the PRD, the tech spec or any task changes, the id changes (section 7).

```bash
{
echo "=== PLAYBOOK ===";        cat Docs/governance/chatgpt-playbooks/review-planning.md
echo "=== SHARED CONTRACT ==="; cat Docs/governance/chatgpt-playbooks/README-lean.md
echo "=== PRD ===";             cat Docs/features/<N>/PRD.md
echo "=== TECH SPEC ===";       cat Docs/features/<N>/tech-spec.md
for T in $(gh api repos/<owner/repo>/issues/<N>/sub_issues --jq '.[].number'); do
  echo "=== TASK #$T ==="; gh issue view $T -R <owner/repo> --json title,body --jq '.title,.body'
  echo "--- blocked by:"; gh api repos/<owner/repo>/issues/$T/dependencies/blocked_by --jq '[.[].number]'
done
} > planning_review_input.txt
```

This gives ChatGPT the complete task plan: every task issue (title, body, risk, estimate, acceptance criteria) and its blocking dependencies. A private repository cannot be read by ChatGPT, so everything is pasted inline. On a Windows shell without these commands, collect the same items by hand.

## 2. Request template

Send this, then paste `planning_review_input.txt` below it:

````text
Review planning for #<N> in <owner/repo>.
You are a review-only independent reviewer. Follow the PLAYBOOK and the SHARED CONTRACT below exactly. You cannot read the repository; everything you need is pasted here.
The planning package id, which you must use as reviewedRevision, is: <package-id>

Reply with ONE comment containing:
1. A short findings table (ID | Axis | Finding | Classification), explanatory only.
2. Exactly ONE fenced block tagged dia-review, with this closed schema and nothing else:
   { "v": 1, "reviewType": "planning", "subject": <N>, "reviewedRevision": "<package-id>",
     "verdict": "pass | changes-requested | blocked",
     "suggestions": [ { "id": "S1", "classification": "blocking | scope-change | optional" } ] }
The verdict must be exactly one of the three strings pass, changes-requested or blocked. Any other word, such as approved, accepted or ok, makes the review invalid. With no qualifying finding, return verdict "pass" and "suggestions": [].
````

## 3. The expected reply

````text
| ID | Axis | Finding | Classification |
|---|---|---|---|
| S1 | design | The filter reads the list twice | blocking |
| S2 | task-plan | Task order could be simpler | optional |

```dia-review
{ "v": 1, "reviewType": "planning", "subject": 9,
  "reviewedRevision": "0f3c1d5a8b7e4a92c6d1e0f4b3a2918d7c6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a",
  "verdict": "changes-requested",
  "suggestions": [ { "id": "S1", "classification": "blocking" },
                   { "id": "S2", "classification": "optional" } ] }
```
````

## 4. Post the review unchanged

Save ChatGPT's reply exactly as received (do not edit, reformat or trim it, and keep the `dia-review` fence intact) and post it as a new comment on the Feature issue:

```bash
gh issue comment <N> -R <owner/repo> --body-file review_reply.md
```

A review comment that is edited afterwards, or that loses its fence, is rejected. Comments cannot be corrected in place, so if a review is invalid (for example the verdict is `approved` instead of `pass`), ask ChatGPT to reissue it with the exact same package id and post the corrected reply unchanged as a new comment: the newest valid review is the one that counts, and the decision must then be bound to its comment id.

## 5. Get the review comment id

```bash
gh api repos/<owner/repo>/issues/<N>/comments --paginate --jq '.[] | {id, author: .user.login, start: (.body[0:50])}'
```

Use the numeric `id` of the comment that holds the `dia-review` block. It is also the number after `#issuecomment-` in the comment's URL.

## 6. Record your decision (a separate comment, from your own account)

Post this from a login listed in `human_owner_github_logins`, as a new comment, with the review's id. Every suggestion id in the review must be either approved or rejected, none missing, none unknown and none in both:

````text
```dia-decision
{ "v": 1, "reviewCommentId": 1234567890, "decision": "accept",
  "approvedSuggestionIds": ["S1"], "rejectedSuggestionIds": ["S2"] }
```
````

```bash
gh issue comment <N> -R <owner/repo> --body-file decision.md
```

If the review has no suggestions, use `"decision": "accept"` with both lists empty. To refuse the package, use `"decision": "reject"`; `Implement Feature #<N>` then stops.

**A blocking suggestion is never to be accepted past.** Resolve it by correcting the package (the change moves the package id, so section 7 applies and the corrected package gets a fresh review and a fresh decision), or reject it knowingly as the owner. An approved suggestion's change must be made during planning, before implementation: apply and commit it, take the new package id, request a fresh review, and record your decision on that new review. `Implement Feature #<N>` applies no suggestion itself, and stops if the package is not the approved one.

**A ChatGPT `pass` verdict does not replace this decision.** The verdict is only a recommendation. The planning gate does not read it: `Implement Feature #<N>` proceeds only when your `accept` decision covers the current package, so accept only after you have settled every suggestion yourself.

## 7. When the package changes

The review and the decision cover one planning package id. If the PRD, the tech spec or any task body or dependency changes afterwards, the id changes, the old review and decision no longer cover it (`stale`), and you need a **fresh review and a fresh decision**: commit the change, run `Plan tasks for #<N>` for the new id, repeat sections 1 to 6, and post the new review as a new comment. The newest review is the one that counts; never edit or reuse an older one.
