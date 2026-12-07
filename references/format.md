# Workflow map format, version 5

Use exactly the keys below. Write Korean prose, labels and appendix notes. Keep familiar technical terms in their usual form (API, CLI, 캐시, 벡터 DB). Explain an unfamiliar term by what it does in this project when that helps the reader. Keep public proper names; use a descriptive title if the project's name is private, and refer to private systems, teams and accounts by their role. These rules apply to the embedded JSON as well as the page. IDs are local lowercase ASCII slugs (letters first, then letters, digits or hyphens). IDs are unique within their sibling arrays. A node address is qualified by its flow and route so separate projects can reuse the same short IDs. The HTML embeds the model as JSON in the element with ID `workflow-model`.

    {
      "version": 5,
      "layout": "reader",
      "project": "도서 대출 관리",
      "summary": "도서 대출 신청을 검토하고 대출 내역을 기록하는 도구. 담당자가 신청을 열어 대출 가능한 책인지 확인하고 승인하면, 장부에 빌려준 책과 반납 기한이 함께 남는다.",
      "scenarios": [{
        "id": "book-checkout", "title": "도서 대출 승인",
        "description": "담당자가 신청을 열어 대출 가능 여부를 확인한다. 승인하면 빌려준 책과 반납 기한이 장부에 남는다.",
        "visual": {"kind":"sample","caption":"대출 기록 예시","lines":["대출 도서 · 어린 왕자","반납 기한 · 6월 17일"]},
        "input": "접수된 대출 신청", "process": "대출 가능 여부 확인 후 신청 승인",
        "adoption": {"source":{"status":"implemented","text":"도서 목록과 대출 기록"},"conditions":[]},
        "steps": ["관리자가 접수된 신청을 연다.", "도서가 대출 가능한지 확인하고 승인한다."],
        "routes": ["review.approved"]
      }],
      "use_case_groups": [{"id":"loans","title":"도서 대출","cases":["book-checkout"]}],
      "architecture": {
        "primary": {"case":"book-checkout","path":"write"},
        "components": [{"id":"review","name":"신청 검토","role":"승인·반려 처리"},{"id":"ledger","name":"대출 장부","role":"승인 내역 저장","technology":"관계형 DB","implementation":"SQLite 파일에 승인 내역 보관"}],
        "connections": [{"from":"review","to":"ledger","label":"승인 내역"}],
        "paths": [{"id":"write","title":"승인 기록","stages":[["review"],["ledger"]],"transfers":["승인 내역"]}]
      },
      "groups": [{"id":"loans","title":"도서 대출","summary":"관리자가 신청을 검토하고 승인 내역을 장부에 남긴다.","flows":["review"],"highlights":["review.returned"]}],
      "flows": [{
        "id": "review", "title": "도서 대출 신청 검토",
        "trigger": "관리자가 접수된 신청을 열 때",
        "activation": ["manual"],
        "input": "대출할 도서와 이용자 정보",
        "table_result": "승인 기록 또는 반려 사유",
        "steps": [{"id":"read","text":"도서와 대출 가능 여부를 함께 표시"}],
        "routes": [{
          "id":"approved", "when":"승인하면",
          "steps":[{"id":"record","text":"대출 기록에 도서와 반납 기한 등록"}],
          "outcome":"대출 도서와 반납 기한이 담긴 승인 기록", "status":"implemented"
        },{
          "id":"returned", "when":"반려하면", "steps":[],
          "outcome":"신청자가 확인할 수 있는 반려 사유", "status":"implemented"
        }],
        "detail":"관리자 결정 전에는 신청이 대기 상태로 유지된다.",
        "constraints":["대출 가능한 도서만 승인할 수 있다."]
      }]
    }

Optional fields on flows, components and groups are `detail`, `constraints`, `table_result`, `technology`, `implementation`, `external` and `highlights`. Each flow belongs to one group. Keep group summaries specific to the work and link routes that matter for reuse, using `flow.route` references. Give each distinct task, decision or effect a route or flow. Use `constraints` for verified input restrictions, state, outputs or provider prerequisites useful for comparison. Order them by consequence for a newcomer; the appendix shows them all.

At least one flow and one route per flow. Flow and route step arrays can be empty. Set `status` for the exact action or result named in `outcome`. Use `implemented` when traced in code, `documented` when supported by documentation, and `unverified` when the stated result itself could not be confirmed. Set `activation` to the modes of the starts that reach the flow ([joins with the audit](trace.md#what-the-later-checks-join)).

## External completion

When a trace reaches an outbound action but stops before a material external result, name the action and recipient in `outcome`. Set its own evidence status. Put the downstream effect that still needs checking in the optional `unverified_completion` text field. When the receiving path is in scope and traced through completion, state that observed result in `outcome`.

    {
      "id":"request-print", "when":"시험 인쇄를 선택하면", "steps":[],
      "outcome":"인쇄 대기열에 시험 페이지를 추가한다.", "status":"implemented",
      "unverified_completion":"프린터에서 시험 페이지가 실제로 출력되는지"
    }

Prefer a few short actions per route. Semantic comparison can use the trigger, input, common steps, conditions, branch actions, outcome and status separately. Write conditions and outcomes so each is intelligible outside the page. No HTML or Markdown in values.

## First screen

For new reports set `layout` to `reader`. The renderer supplies the centered title, inset justified abstract, cases, component diagram, feature table and collapsed appendix. Single-case groups open with the case title. The abstract is the entire introduction.

The page has two readers. Everything above the appendix is for a person deciding whether and how to use the project; the collapsed 「AI용 상세 내용」 is for an agent that needs every verified condition. Write each fact for the reader who needs it. A visible case paragraph keeps to three or four sentences and names only the conditions that change what the person does or receives, usually one or two. Put the remaining prerequisites, limits and failure details in `adoption`, `constraints` and route steps, which the appendix shows in full. Completeness is checked across the whole model, not in the visible prose.

- **Cases.** Write `summary` using the [opening procedure](opening.md). For each independently useful job, write a familiar title and a short Korean paragraph in `description`: what the person has, what they do, and what they can decide or use afterward. For a service or library, follow the caller to the returned result. Choose a concrete detail from the trace that helps the reader picture the job. Give each visible case a [result example](#case-visual) showing what the reader or caller receives. Keep detailed steps in the appendix. Put each case ID once in `use_case_groups[].cases` in reading order.
- **Features.** The table lists every traced flow in `groups[].flows` order, including supporting operations that did not warrant a case. Each row shows the flow title and `table_result`, one phrase of at most 60 characters naming what the person gets, and links to the flow's routes and constraints in the appendix. Name the main result or the two most common outcomes; leave triggers, inputs and failure cases to the routes. Distinguish a request from confirmed delivery. Merge flows that give the same result to the same person; split them only when the results differ. Use short phrases for diagram labels as well.
- **Data for comparison.** Keep the case's input, process, steps, adoption and route references in the model. A route may serve as the result of only one scenario.

## Case visual

In reader-facing prose, a short label and its value or a short link caption may need to stay on one line. Use a nonbreaking space (JSON `\u00a0`) inside that unit when an ordinary wrap would separate its meaning. Keep executable commands, identifiers, URLs and verbatim output exact. Leave sentences free to wrap.

Write one `visual` per visible case from its final traced result. Show the returned item, changed state, or confirmed handoff in the form that fits it. If the trace supports only a qualified outcome, omit `visual`: the renderer displays the recorded result and its verification limits in the same place.

| Need | Optional scenario field |
| --- | --- |
| Recognize the returned artifact or message | `"visual":{"kind":"sample","caption":"검색 결과 예시","lines":["도서명 · 소장 위치","어린 왕자 · 문학 서가"]}` |
| See which value changed | `"visual":{"kind":"comparison","caption":"반납 기한 예시","before":"6월 10일","after":"6월 17일"}` |
| Recognize a result that requires an ordered handoff | `"visual":{"kind":"sequence","caption":"승인 순서","steps":["이용자가 신청","담당자가 승인","장부에 대출 기록"]}` |
| Distinguish actions with different outcomes | `"visual":{"kind":"branches","caption":"신청 결과","choices":[{"when":"승인","result":"대출 기록 생성"},{"when":"반려","result":"신청자에게 사유 표시"}]}` |

Keep one item per sample line. Use at least two steps or choices when showing order or alternatives. Check every label, condition and output shape against the same trace as the prose. Example values are illustrative: label them 예시 in the caption and use neutral, non-identifying data. Use real field names and operations only when verified. Keep source paths, internal identifiers and raw markup out of all fields. Write any consequential outcome limit in the paragraph as well. A generic input/action/result sequence merely restates the fields already in the feature table.

Use the optional scenario `alternative_result` only when a second branch changes a core deliverable or its destination. Reference a distinct `flow.route` from the same flow as the final route. Keep it out of the scenario's `routes` and `preparation`. The renderer shows both results with their conditions and verification status. For example, work delivered on an integration branch may instead end with a pull request ready for review. Keep routine exceptions in the appendix.

An optional `preparation` object inside a scenario has two fields: `routes` (confirmed `flow.route` references for a separate run) and `handoff` (the state produced and later read, in one short sentence). Use it for setup, sync or repair that produces state used during the case, such as a stored index read by later searches. Name the state when it enters the main process. Keep these references separate from the scenario's own `routes`.

The published report places each scenario's steps and preparation under its name in the collapsed 「AI용 상세 내용」 at the bottom. The same appendix contains implementation products and detailed flows.

List the referenced `routes` in execution order. Join two routes only when the first passes data or state that the second consumes in that run. The last route supplies the visible result and its verification status. Name the verified result in one short phrase and describe alternative outcomes in their own routes. An unconfirmed route can only appear at the end. Apply [external completion](#external-completion) when a trace stops at an outbound action. Prefer implemented routes when selecting representative work.

## Case adoption

Put an `adoption` object on each selected scenario. Early version 5 reports can omit it. The skill's publish command requires it for newly drafted reports.

    {"source":{"status":"implemented","text":"도서 목록에 등록된 자료"},
     "conditions":[{"status":"implemented","text":"대출 가능한 책이 남아 있어야 승인할 수 있다."}]}

`source` names a separate data source or supported input route. The scenario's `input` remains the value the user or caller supplies to start that case. Use `{"status":"not-applicable"}` for a case that has only its starting input. Each condition is a short statement about a change to the data, a necessary user action, or the result. Use an empty array when no material condition was found. When a material condition is known to matter but its details could not be verified, add it with status `unverified` and say what needs checking.

For both source and conditions, use `implemented` for code-traced facts, `documented` for documentation-only facts, and `unverified` when the fact was not resolved. Use the existing result route to describe the result and where it is delivered. The appendix renders adoption facts under each case and marks unverified items 「확인 필요」.

## Role diagram

Use the [role diagram procedure](role-diagram.md) when a verified change of responsibility affects completion.

## Mechanism

For a verified [design choice](trace.md#design-choice-check), use `architecture.paths[].mechanism` to state its rule and consequence in one Korean sentence under the relevant path. Put a condition that affects a user's choice in the case's adoption details. Leave the mechanism absent when the diagram already explains the behavior.

## Architecture

Choose the visual from the reader's question. A table supports a lookup such as which inputs a function accepts. An architecture path should reveal a relationship the lookup leaves open: when data becomes available, which component reads it, or who receives a result. For preparation and later use, label each path by its trigger and use the same name for their shared data. Draw an arrow only for a verified transfer or sequence. Place the condition or material beside the handoff it qualifies. If the cases already answer the question, omit a duplicate illustration.

Use a public role name and short technical responsibility. Use `technology` for a category such as 관계형 DB, 벡터 DB, 브라우저 저장소 or 임베딩. Put concrete database and model names in `implementation`. When an internal component has both fields, the diagram label comes from `technology`. If a public integration defines the work's input or destination, set `external: true` and keep its name in the diagram. Use `implementation` for the verified product, adapter and conditions. Alternatives need evidence of a working adapter or configuration.

Each path names one verified transfer or sequence, with parallel peers in one stage. Keep component labels readable at desktop width. Split a long exchange at an intermediate result, such as search candidates or retrieved evidence, and describe the repeated calls in the appendix. One-stage paths are valid for a single-component tool. An optional `architecture.note` records useful operating boundaries. Versions 1–4 can still be rendered. Versions 2–4 can still be published.

For new reports, list verified component-to-component transfers in `architecture.connections`, each with `from`, `to` (component IDs) and `label` (the data or request). Write each transfer in its actual direction. A path can start with several inputs to one receiver and continue as a chain when every transfer matches one verified connection. Distinct paths can share an edge. Keep each path’s return and mechanism with its diagram. Remaining transfers are grouped under a matching path title or their receiver’s name. Use both directions only for confirmed requests and replies. Include every diagram component. Use an empty array for a single component with no transfers.

Keep `paths` for traceability. Set `primary` to the first case and its verified path. Put one material label per adjacent stage in that path's `transfers` or use an empty array for a single stage. The diagram draws each connection once with its `label`, so a transfer between two connected components must use that same label; when several paths share a connection, choose a label that fits all of them. Keep preparation and later use in separate paths. Use the optional `return` for a verified response and `mechanism` for a rule worth explaining. Existing models without the reader layout retain their earlier presentation.
