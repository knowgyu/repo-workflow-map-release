---
name: repo-workflow-map
description: Explain an unfamiliar software project from one or more local Git repositories. Generate a standalone Korean HTML report covering what the project does, how to use it, and how its components produce the result.
---

# Repo workflow map

Explain the project's behavior from its normal entry points and the results they produce. Deliver one standalone HTML report in Korean, regardless of the repository's language. Use static inspection without production credentials or service calls. Keep code paths, snippets and private identifiers out of the working files and report.

Open each procedure when its step starts. Resolve script paths from this skill's directory. The coordinator owns the work directory and publication. Keep discovery and tracing in one context. At the writing and review boundaries use the [context handoffs](references/handoffs.md).

1. **Set the scope.** Read [scope selection](references/scope.md). Continue when the local Git roots and a private working directory are ready.
2. **List the starts.** Follow [entry-point discovery](references/inventory.md) from the project's own introduction to its runnable surfaces. Validate `inventory.json` before tracing.
3. **Trace the results.** Read [source tracing](references/trace.md). Continue after the forward and reverse traces pass the `audit.json` check.
4. **Account for the results.** Read [case selection](references/cases.md). Select the distinct jobs to show as expanded stories and reconcile each result-side check with a case or its supporting role.
5. **Draft in a fresh context.** Hand the checked findings to one writer for the whole visible report. Follow [report drafting](references/draft.md). Continue when `check-model model.json --require-reader` and `reconcile inventory.json audit.json model.json --require-reader` pass.
6. **Review independently.** Start a fresh reviewer with the source scope and priorities. Follow [source review](references/review.md). Record independent findings before sharing the draft, then reconcile them in `review.json`.
7. **Resolve any remaining user decisions.** Read [final confirmation](references/confirm.md). Ask only about answers that would change the report. Continue directly to publishing when the report is clear.
8. **Publish and proofread.** Run `python scripts/trace.py publish inventory.json audit.json model.json OUTPUT.html --review review.json --require-reader`. Resolve failed checks. Apply the [final Korean copyedit](references/proofread.md) to the visible content in reading order. Deliver only the HTML.
