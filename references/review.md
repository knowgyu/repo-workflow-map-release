# Source review

Ask a fresh reviewer. Give them the repository scope and any explicit user priority first. Pass the draft only after they record their findings. When delegation is unavailable, set the draft aside and record findings on a second source pass before reopening it.

1. **Read the source.** Start with the usual entry and work backward from the displayed, sent or saved result to its active caller. Record the main result, other results that matter on their own, and any preparation that runs separately. Follow the deciding input to its source and the operation that ultimately accepts or rejects it. Check who acts, what changes hands, and when. For example, when an upload form shows a file limit, check the handler that decides which uploads to accept.
2. **Compare the draft.** Apply [case selection](cases.md) to the findings. Check the order of the visible cases, then the result and adoption facts of each case, including the appendix. For an outbound action, check the action and [external completion](format.md#external-completion) separately. Check material conditions wherever they appear, including the detailed flows. If who acts or receives the result is important, apply the [role diagram rules](format.md#role-diagram) to one traced case. Check that separate preparation stays separate from each use of the result. Record the case chosen for the diagram or the reason a separate diagram adds no useful information.
3. **Revise and recheck.** Give the writer the expected result or condition and where the report differs. Recheck the changed claims and any other sections that use them. For a material condition the source cannot establish, mark the fact `unverified` and state what needs checking. Finish when the overview order and diagram choice match the reviewed draft, every case's result and adoption are covered, and no consequential error remains. Keep source paths, snippets and private identifiers out of the notes.

Save the review as UTF-8 `review.json`. List visible case IDs in `overview` in the order they should appear. Set `handoff.case` to the diagram's case ID, or `null` for a report without a separate role diagram. Write one `cases` row per scenario. Use `result` for the observed outcome and `adoption` for the data source and conditions that affect use, including any unverified facts. Put cross-case checks in `checks` when useful. Use `needs-change` for a consequential gap and `covered` when the draft matches the review.

    {
      "model_sha256": "<SHA-256 of the reviewed model.json bytes, lowercase>",
      "overview": ["plan-route"],
      "handoff": {"case":null,"finding":"출발지와 목적지를 입력하면 화면에서 경로를 확인할 수 있다."},
      "cases": [{
        "id":"plan-route",
        "result":"지도 화면에서 경로와 예상 소요 시간을 확인한다.",
        "adoption":"내려받은 지도 데이터를 사용한다. 오프라인에서 길을 찾으려면 해당 지역 지도가 필요하다.",
        "status":"covered"
      }],
      "checks": []
    }

Compute the digest after reviewing the final file:

    python -c "from hashlib import sha256; from pathlib import Path; print(sha256(Path('model.json').read_bytes()).hexdigest())"

`--require-case-review` checks coverage, the overview order, diagram presence, the digest and pending corrections. The reviewer verifies factual meaning. The review stays in the temporary directory.
