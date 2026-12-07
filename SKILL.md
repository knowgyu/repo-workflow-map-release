---
name: repo-workflow-map
description: Explain an unfamiliar software project from one or more local Git repositories. Generate a standalone Korean HTML report covering what the project does, how to use it, and how its components produce the result.
---

# Repo workflow map

Explain the project's behavior from its normal entry points and the results they produce. Deliver one standalone HTML report in Korean, regardless of the repository's language. Use static inspection without production credentials or service calls. Keep source paths, code excerpts and private identifiers out of the report; the commands a reader types belong in a case's `usage`.

Open each procedure when its step starts. Resolve script paths from this skill's directory and run them as `python <skill>/scripts/trace.py ...`. The coordinator owns the private working directory, starts each role and publishes. At the writing and review boundaries use the [context handoffs](references/handoffs.md).

| Role | Steps | Reads | Writes | Must pass |
| --- | --- | --- | --- | --- |
| Explorer | 1–4 | source, README | `inventory.json`, `audit.json` (with `report` on every check) | `trace.py inventory inventory.json`, `trace.py audit inventory.json audit.json` |
| Writer | 5 | `inventory.json`, `audit.json`, source as needed | `model.json` | `trace.py check-model model.json`, `trace.py reconcile inventory.json audit.json model.json` |
| Reviewer | 6 | source first, then `model.json`, `audit.json` | `review-pass1.md`, `review.json` | the writer's two checks after each correction |
| Coordinator | 7–8 | all | `OUTPUT.html` | `trace.py publish ... --review review.json` |

In a large repository, read slices instead of whole files: `trace.py status inventory.json audit.json` lists the explorer's remaining work, and `trace.py show model.json --case ID --audit audit.json` prints one case with what it relies on.

1. **Set the scope.** Read [scope selection](references/scope.md). Continue when the local Git roots and a private working directory are ready.
2. **List the starts.** Follow [entry-point discovery](references/inventory.md) from the project's own introduction to its runnable surfaces. Validate `inventory.json` before tracing.
3. **Trace the results.** Read [source tracing](references/trace.md). Continue after the forward and reverse traces pass the `audit.json` check.
4. **Account for the results.** Read [case selection](references/cases.md). Select the distinct jobs to show as expanded stories and record each check's `report` in `audit.json`; put the opening case and group decisions in the matching record findings.
5. **Draft in a fresh context.** Hand the checked findings to one writer for the whole visible report. Follow [report drafting](references/draft.md). Continue when `check-model` and `reconcile` pass.
6. **Review independently.** Start a fresh reviewer with the source scope and priorities. Follow [source review](references/review.md). Record independent findings before sharing the draft, then reconcile them in `review.json`.
7. **Resolve any remaining user decisions.** Read [final confirmation](references/confirm.md). Ask only about answers that would change the report. Continue directly to publishing when the report is clear.
8. **Publish and proofread.** Run `python scripts/trace.py publish inventory.json audit.json model.json OUTPUT.html --review review.json` in the working directory. Resolve failed checks. Apply the [final Korean copyedit](references/proofread.md) to the output of `python scripts/trace.py text OUTPUT.html`. Deliver only the HTML.
