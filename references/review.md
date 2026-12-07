# Source review

Ask a fresh reviewer in one call that covers both passes. Give them the repository scope, any explicit user priority and the working directory. They read the source first, save `review-pass1.md` in the working directory (publish refuses to run without it), and only then open `model.json` and the audit to compare; the brief names those files with that order. When delegation is unavailable, set the draft aside and record findings on a second source pass before reopening it.

The reviewer owns `review.json`. Start a replacement only after the previous reviewer has returned or been stopped, never while it may still write. A replacement continues from the existing `review-pass1.md` and `review.json` instead of starting over.

1. **Read the source.** Before reading the draft, walk the runnable surfaces and work backward from their displayed, sent, returned or saved results. Record independently useful results and names of any surfaces where evidence stops. Follow the deciding input to its source and the operation that accepts or rejects it. Note separately what prepares the data or follows a completed result. For each independently useful result, work through the [adoption checklist](trace.md#adoption-checklist) yourself before comparing it with the audit's notes.
2. **Compare the draft one case at a time.** Run `python scripts/trace.py show model.json --case ID --audit audit.json` to print that case with its flows and audit rows instead of reading both files whole, and write the case's `review.json` row before moving to the next case.
   - **Coverage.** Check which verified results are absent from the overview and which were mapped to a supporting role. Challenge duplicate rows and verify that moving a feature into supporting detail preserves its useful result in the appendix. Check the opening decision against a competing purpose and record the reason in the existing architecture-path finding.
   - **Literal values.** Find every command, option, setting name, environment variable and value a reader would type or set, including each case's `usage` lines, in the source or the project's own documentation, not in the audit. Check the exact spelling and accepted values, and that a fact copied only from the README is marked `documented`. A value copied from the audit is the most common error that survives drafting. Record what you checked in the `literal-values` row.
   - **Case reasons.** For each audit record with `case_reason`, check that its result really is the same as the named case. If the reader would want it as a task of its own, it needs a case. Record this in a `case-reasons` row.
   - **Cases.** Check the input, concise action phrase and output of each visible case. Check each case description and any illustrative fields, before/after values or branches against the supported result shape; distinguish illustrative values from measured data. Compare each case's adoption facts and flow constraints with your checklist notes; a fact may sit in the appendix rather than the visible paragraph.
   - **Design choices.** For a displayed design choice, test the [claimed condition and consequence](trace.md#design-choice-check) against the source. Add an omitted choice only when it changes the reader's understanding of a traced result or an adoption condition.
   - **Table and diagram.** Check each feature row against its flow, and each drawn connection for its endpoints, direction and material. Walk the first case through the components and its return. Check other drawn paths for distinct intake, preparation, processing, storage or delivery, and note any missing path that would obscure a visible case. For an outbound action, check [external completion](format.md#external-completion). Apply the [role diagram rules](role-diagram.md) where a handoff changes who acts or receives the result.
3. **Revise and recheck.** Follow the [correction loop](#correction-loop). Apply the [opening read-back](opening.md) across the visible report. Compare the shortened labels to the reviewed actions, including who approves, what is optional, and whether delivery was verified. Keep the independent first-pass findings. For a material condition the source cannot establish, mark the fact `unverified`. Finish when the overview order and diagram choice match the reviewed draft, every case's result and adoption are covered, and no consequential error remains. Keep source paths, snippets and private identifiers out of the notes.

## Severity

Use `needs-change` when a reader who follows the report would get a different result, miss a prerequisite, misjudge who can access or change something, or rely on a delivery that was not verified. Return wording, ordering and layout suggestions to the writer without a status change. When unsure whether a gap is consequential, ask whether a newcomer acting on the report would be surprised by the source's behavior.

## Correction loop

1. **Reviewer reports.** For each `needs-change` row, give the expected result or condition, the evidence in plain language and where the report differs.
2. **Writer edits.** The writer applies each correction to the affected model fields and their dependants, then reruns `check-model` and `reconcile`. If the writer is unavailable, the coordinator edits and records that.
3. **Reviewer rechecks.** The reviewer revisits source only for changed factual claims (actor, data, condition, processing, destination or result) and dependent passages. For wording and layout edits, compare meaning with the reviewed draft and inspect the rendered rows. When a correction holds, change the row's status to `resolved` and add `resolution` (what changed) and `fixed_by` (who edited). When the writer disputes a finding, the reviewer settles it against the source and records the evidence in the finding.
4. **Bind the final bytes.** Set `recheck_mode` to `fresh-context` when a reviewer separate from the writer did the recheck, otherwise `same-context`. Renew `model_sha256` after the last edit. A later edit that changes meaning, including a copyedit, reopens the affected row for another recheck.

Save the review as UTF-8 `review.json`. List all case IDs in `overview` in their display order. Set `handoff.case` to the role diagram's case ID, or `null` when there is no role diagram. Write one `cases` row per scenario. Use `result` for the observed outcome and `adoption` for the data source and conditions that affect use. In `checks`, record `result-coverage` with the independent search for omitted results, `architecture-path` with what the first case passes between its components, and `literal-values` with the commands and values you checked; add `case-reasons` when the audit has any `case_reason`. Add a check row with its own short ID, such as `feature-table` or `appendix`, for a problem outside the cases. Use `needs-change` for a consequential gap, `resolved` for a corrected one and `covered` when the draft matched the review from the start. When one row holds several separate corrections, list them in the optional `corrections` array of plain strings (one string per correction, such as expected result, evidence and where) instead of packing them into `result` or `adoption`. `fixed_by` is `writer`, `reviewer`, `copyeditor` or `coordinator`. Set the top-level `recheck_mode` only when at least one row is resolved.

    {
      "source_review_mode": "fresh-context",
      "recheck_mode": "fresh-context",
      "model_sha256": "<SHA-256 of the reviewed model.json bytes, lowercase>",
      "overview": ["plan-route"],
      "handoff": {"case":null,"finding":"출발지와 목적지를 입력하면 화면에서 경로를 확인할 수 있다."},
      "cases": [{
        "id":"plan-route",
        "result":"지도 화면에서 경로와 예상 소요 시간을 확인한다.",
        "adoption":"내려받은 지도 데이터를 사용한다. 오프라인에서 길을 찾으려면 해당 지역 지도가 필요하다.",
        "status":"resolved",
        "resolution":"오프라인 길 찾기에 지역 지도가 필요하다는 조건을 사례에 추가했다.",
        "fixed_by":"writer"
      }],
      "checks": [
        {"id":"result-coverage","finding":"길 찾기 화면과 경로 저장 동작의 결과를 대조했다.","status":"covered"},
        {"id":"architecture-path","finding":"지도 화면이 출발지와 목적지를 보내면 경로 계산 결과가 화면으로 돌아온다.","status":"covered"},
        {"id":"literal-values","finding":"사례의 실행 명령과 --offline 옵션 이름을 명령 등록 코드와 대조했다.","status":"covered"}
      ]
    }

Compute the digest after reviewing the final file:

    python -c "from hashlib import sha256; from pathlib import Path; print(sha256(Path('model.json').read_bytes()).hexdigest())"

The publication checks cover the result mapping, case coverage, overview order, diagram presence, digest, pending corrections and the recheck record. The reviewer verifies factual meaning and independently looks for omitted work. Keep the review in the temporary directory.
