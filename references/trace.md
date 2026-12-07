# Source tracing

Work one question at a time. Search for the registered action, result field or event name. Open the matching definition and its relevant caller or consumer. Expand to configuration, another module or another repository when the active implementation, handoff or outcome is unclear. Once the caller, result and material conditions are established, record them and move to the next start. Check README examples against these findings. For each requirement, default or behavior the guide states, such as a required program, the default output or what a command leaves untouched, add a `documentation` row: `confirmed`, `contradicted` or `unverified`, with a `finding` saying in plain words what the source does. Mark a claim confirmed only when the source matches it with no extra condition; a claim that holds only on some versions, platforms or settings is contradicted, and the finding names that condition. For unverified, say why it could not be checked. A contradicted claim becomes a flow constraint the reader sees.

1. **Trace each start.** Follow the caller to the last observable result. Read a script, handler or job through its last file, network or exit operation, including what it does after a failure. When one operation returns an identifier, selection or file for the next, verify that the receiver accepts the value produced by that caller. Record a reachable rejection or an unverified handoff if the chain breaks. Across repositories, check the outgoing operation and data against the receiving path. If inspection stops at an outbound handoff, record the transfer and where the trace stopped. Check effective configuration defaults and inputs that change the outcome, destination or next actor. For classification, trace the decision through later policy checks to its final effect. Name the input attribute and value that trigger human review. For verification, record the values and pass condition. Write each finding in `audit.json`, and put the [adoption checklist](#adoption-checklist) for a user-facing start in the record's `adoption` list. Use `merged` for a shared reported flow or `unresolved` where tracing stops.
2. **Trace results back to starts.** For each runnable surface, look for displayed or returned results, previews, exports, messages and persistent changes. Inspect independently runnable utilities and implementations chosen by configuration. Link each consequential result to its start IDs in `checks` and add newly found callers to `discovered`. Read the source again if the paths disagree.
3. **Look for a design choice worth explaining.** Inspect the rule or boundary behind a traced result when its label leaves behavior unclear. Also check interfaces and shared policies that could change how another team uses the project. Apply the [design-choice check](#design-choice-check) to a candidate.
4. **Check coverage.** Run `python scripts/trace.py audit inventory.json audit.json`. Continue when every listed or discovered start has a result or a recorded reason for stopping and the check passes.

## Design-choice check

Start with a concrete question: what qualifies for this result, what is prepared earlier, or what may be exchanged across this boundary? Follow the active caller through the deciding rule or configuration to the consumer. Check a contrasting input, setting or call path to establish the limit. A focused test can supply that contrast when its caller matches the implementation.

In the existing audit finding, record the condition, the implemented choice and the observable consequence. Keep it for the report when omitting it would change the reader's expectation of the result or of what they must connect, replace or operate. Leave the optional mechanism empty if the evidence ends at an import, an example configuration or a feature label. Claims of superiority need a comparison. Quantified benefits need measurements. Author intent needs documented rationale.

## Adoption checklist

For each user-facing start, record each item as found, not applicable or unverified. The writer turns these notes into case adoption facts and flow constraints, and the reviewer checks them against the source.

- **Language and locale.** Default language, region, time zone or encoding, and what another language needs, including in packaged images.
- **Required software and services.** External programs, runtimes, versions, accounts or network services the result depends on, and which of them are needed only for some options.
- **Input limits.** Accepted formats, sizes and states, and inputs that are refused before work starts.
- **Result-changing options.** Settings or options that change the result's form, fidelity, location or recipient, including defaults that differ from the documentation.
- **Access and exposure.** Who can read, change or act through the feature; what keys, public pages or disabled authentication open.
- **Failure handling.** What happens on partial failure: retries, leftover or missing output, exit status, and what is lost.

## Private working files

Write UTF-8 JSON. Use distinct lowercase ASCII IDs. Work in your temporary directory and use the absolute skill script path when running commands from there.

Maintain the audit incrementally. A finding is a short account of an observed result and the condition that changes it. For an unresolved start, write where the trace stopped and why. An unresolved start may have an empty flows list when no public flow could be established.

    {
      "discovered":[{"id":"export","action":"보류 주문 내려받기","mode":"manual"}],
      "documentation":[
        {"claim":"주문은 결제 후 바로 확정된다","verdict":"contradicted","finding":"수동 승인 설정이면 결제 후에도 보류 목록에 남는다."},
        {"claim":"기본 통화는 원화","verdict":"confirmed","finding":"통화 설정이 없으면 원화로 표시한다."}
      ],
      "checks":[
        {"id":"save","result":"주문 장부에 승인된 건 저장","starts":["submit","repeat"]},
        {"id":"download","result":"보류 주문 파일 생성","starts":["export"]}
      ],
      "records":[
        {"id":"submit","state":"traced","flows":["place-order"],"finding":"승인 건을 장부에 저장하고 보류 건은 검토 목록에 남긴다.",
         "adoption":["언어: 해당 없음","필요 소프트웨어: 결제 대행 계정","입력 제한: 재고가 없는 상품은 거부","결과를 바꾸는 옵션: 수동 승인 설정 시 모두 보류","접근: 로그인한 직원만","실패 처리: 결제 실패 시 주문을 저장하지 않음"]},
        {"id":"repeat","state":"merged","flows":["place-order"],"finding":"기존 주문 값을 불러온 뒤 같은 검토와 저장 절차를 거친다."},
        {"id":"export","state":"traced","flows":["export-pending"],"finding":"보류 중인 주문만 내려받는다."}
      ]
    }

Use an empty `discovered` list when no extra starts emerge. For a project without writes, trace a displayed or returned value back to its caller. A distinct result may be reached from several starts. Include each traced or merged start in at least one result-side check. Every record matches a start in the initial or discovered list. A start may map to several flows if the same caller reaches them. A flow's activation values must equal the modes of the starts that reach it. Pick the mode from the actual entry path: `manual`, `startup`, `event`, `scheduled` or `internal`. Use domain descriptions without source excerpts, file names or line numbers.

After [case selection](cases.md), add `report: {"case":"case-id","route":"flow.result"}` to every check that describes an independently useful result. Use `report: {"reason":"reason in plain language"}` for a prerequisite, a continuation or an operational result. State what was unverified when that is why a result could not be included. Each displayed result, including an alternate outcome, must link to a check whose starts trace to that result.

## What the later checks join

`reconcile` and `publish` read the audit together with `model.json`. Plan the flow IDs with these rules in mind:

- **Flow IDs are shared.** Every ID in `records[].flows` must be a `flows[].id` in the model, and every model flow must appear in at least one record.
- **Activation comes from the starts.** A flow's `activation` must equal the set of modes of the starts whose records list it, discovered starts included. A start that only detects a missed event, such as a scheduled check for an absent signal, adds its mode to that flow.
- **Every check is mapped.** Once the model has `use_case_groups`, each check needs `report`.
- **Each visible result has one check.** Each case's last route and its `alternative_result` need a check whose `report` names that exact case and route. The route's flow must be listed by a record of one of that check's starts. A `report` with a case names only one of those two results; a check for an earlier step of a case uses `reason`.
- **Documented tasks are visible.** Each start named in an inventory `guide` row appears in the starts of a check that reports a case, unless its record has `case_reason`. No two checks report the same case and route.

The explorer proposes flow IDs while tracing. The case and route names in `report` are working names until the writer confirms them. The writer may rename either, editing `audit.json` in the same change, and then runs `reconcile` again.
