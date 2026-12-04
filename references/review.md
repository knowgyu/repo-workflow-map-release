# Source review

Ask a fresh reviewer. Give them the repository scope and any explicit user priority first. Pass the draft only after they record their findings. When delegation is unavailable, set the draft aside and record findings on a second source pass before reopening it.

1. **Read the source.** Before reading the draft, walk the runnable surfaces and work backward from their displayed, sent, returned or saved results. Record independently useful results and names of any surfaces where evidence stops. Follow the deciding input to its source and the operation that accepts or rejects it. Note separately what prepares the data or follows a completed result.
2. **Compare the draft.** Check which verified results are absent from the overview and which were mapped to a supporting role. Check the input, concise action phrase and output of each visible case. Challenge duplicate rows and verify that moving a feature into supporting detail preserves its useful result in the appendix. Check the opening decision against a competing purpose and record the reason in the existing architecture-path finding. For a displayed design choice, test the [claimed condition and consequence](trace.md#design-choice-check) against the source. Add an omitted choice only when it changes the reader's understanding of a traced result or an adoption condition. Check each visible case description and any illustrative fields, before/after values or branches against the supported result shape; distinguish illustrative values from measured data. Check each feature row against its flow, and each drawn connection for its endpoints, direction and material. Walk the first case through the components and its return. Check other drawn paths for distinct intake, preparation, processing, storage or delivery, and note any missing path that would obscure a visible case. For an outbound action, check [external completion](format.md#external-completion). Apply the [role diagram rules](role-diagram.md) where a handoff changes who acts or receives the result.
3. **Revise and recheck.** Give the writer the expected result or condition and where the report differs. Apply the [opening read-back](opening.md) across the visible report. Compare the shortened labels to the reviewed actions, including who approves, what is optional, and whether delivery was verified. Keep the independent first-pass findings. On revision, revisit source only for changed factual claims (actor, data, condition, processing, destination or result) and dependent passages. For wording and layout edits, compare meaning with the reviewed draft and inspect the rendered rows. Edit the affected model fields in place. Run `check-model` again and bind the review to the final bytes. For a material condition the source cannot establish, mark the fact `unverified`. Finish when the overview order and diagram choice match the reviewed draft, every case's result and adoption are covered, and no consequential error remains. Keep source paths, snippets and private identifiers out of the notes.

Save the review as UTF-8 `review.json`. List visible case IDs in `overview` in their display order. Set `handoff.case` to the role diagram's case ID, or `null` when there is no role diagram. Write one `cases` row per scenario. Use `result` for the observed outcome and `adoption` for the data source and conditions that affect use. In `checks`, record `result-coverage` with the independent search for omitted results and `architecture-path` with what the first case passes between its components. Use `needs-change` for a consequential gap and `covered` when the draft matches the review.

    {
      "source_review_mode": "fresh-context",
      "model_sha256": "<SHA-256 of the reviewed model.json bytes, lowercase>",
      "overview": ["plan-route"],
      "handoff": {"case":null,"finding":"출발지와 목적지를 입력하면 화면에서 경로를 확인할 수 있다."},
      "cases": [{
        "id":"plan-route",
        "result":"지도 화면에서 경로와 예상 소요 시간을 확인한다.",
        "adoption":"내려받은 지도 데이터를 사용한다. 오프라인에서 길을 찾으려면 해당 지역 지도가 필요하다.",
        "status":"covered"
      }],
      "checks": [
        {"id":"result-coverage","finding":"길 찾기 화면과 경로 저장 동작의 결과를 대조했다.","status":"covered"},
        {"id":"architecture-path","finding":"지도 화면이 출발지와 목적지를 보내면 경로 계산 결과가 화면으로 돌아온다.","status":"covered"}
      ]
    }

Compute the digest after reviewing the final file:

    python -c "from hashlib import sha256; from pathlib import Path; print(sha256(Path('model.json').read_bytes()).hexdigest())"

`--require-reader` checks the reader layout and its required data. The publication checks cover the result mapping, case coverage, overview order, diagram presence, digest and pending corrections. The reviewer verifies factual meaning and independently looks for omitted work. Keep the review in the temporary directory.
