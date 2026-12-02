---
name: repo-workflow-map
description: Explain an unfamiliar software project from one or more local Git repositories. Generate a standalone Korean HTML report covering what the project does, how to use it, and how its components produce the result.
---

# Repo workflow map

Explain the project's behavior from its normal entry points and the results they produce. Deliver one standalone HTML report in Korean, regardless of the repository's language. Use static inspection without production credentials or service calls. Keep code paths, snippets and private identifiers out of the working files and report.

Open each procedure when its step starts. Use the checked files as the handoff between steps. When resuming with limited context, load the current step and its input file. Resolve script paths from this skill's directory.

1. **Set the scope.** Read [scope selection](references/scope.md). Continue when the local Git roots and a private working directory are ready.
2. **List the starts.** Read [entry points](references/inventory.md). Map the runnable user surfaces and write and validate `inventory.json` before tracing.
3. **Trace the results.** Read [source tracing](references/trace.md). Continue after the forward and reverse traces pass the `audit.json` check.
4. **Account for the results.** Read [case selection](references/cases.md). Group independently useful results by user purpose and reconcile each result-side check with a case or its supporting role.
5. **Draft in passes.** Follow [report drafting](references/draft.md) with the audited cases. Continue when the complete model passes `check-model model.json --require-opening`.
6. **Review and revise.** Follow [source review](references/review.md). Search independently for missing results and verify the representative system path before completing `review.json`.
7. **Resolve any remaining user decisions.** Read [final confirmation](references/confirm.md). Ask only about answers that would change the report. Continue directly to publishing when the report is clear.
8. **Publish.** Run `python scripts/trace.py publish inventory.json audit.json model.json OUTPUT.html --review review.json --require-opening`. Resolve failed checks. With the appendix closed, check the introduction, use cases and diagram labels against the [first-screen writing rules](references/format.md#first-screen). After edits, follow the [revision check](references/review.md), update the digest and publish again. Deliver only the HTML.
