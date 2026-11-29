# Workflow map format, version 5

Use exactly the keys below. All free text is plain Korean prose except proper names. IDs are local lowercase ASCII slugs (letters first, then letters, digits or hyphens). IDs are unique within their sibling arrays. A node address is qualified by its flow and route so separate projects can reuse the same short IDs. The HTML embeds the model as JSON in the element with ID `workflow-model`.

    {
      "version": 5,
      "project": "휴가 신청",
      "summary": "휴가 신청을 검토하고 승인 내역을 근태 기록에 반영한다.",
      "scenarios": [{
        "id": "leave-approval", "title": "휴가 승인과 근태 반영",
        "steps": ["관리자가 접수된 신청을 연다.", "신청 기간과 잔여 일수를 확인하고 승인한다."],
        "routes": ["review.approved"]
      }],
      "architecture": {
        "components": [{"id":"review","name":"신청 검토","role":"승인·반려 처리"},{"id":"ledger","name":"근태 장부","role":"승인 내역 저장","technology":"관계형 DB","implementation":"SQLite 파일에 승인 내역 보관"}],
        "paths": [{"id":"write","title":"승인 기록","stages":[["review"],["ledger"]]}]
      },
      "groups": [{"id":"leave","title":"휴가 처리","summary":"관리자가 신청을 검토하고 승인 내역을 장부에 남긴다.","flows":["review"],"highlights":["review.returned"]}],
      "flows": [{
        "id": "review", "title": "휴가 신청 검토",
        "trigger": "관리자가 접수된 신청을 열 때",
        "activation": ["manual"],
        "input": "휴가 기간과 신청 사유",
        "steps": [{"id":"read","text":"잔여 일수와 신청 기간을 함께 표시"}],
        "routes": [{
          "id":"approved", "when":"승인하면",
          "steps":[{"id":"record","text":"근태 장부에 기간 등록"}],
          "outcome":"승인된 휴가가 근태 장부에 남는다.", "status":"implemented"
        },{
          "id":"returned", "when":"반려하면", "steps":[],
          "outcome":"신청자가 반려 사유를 확인할 수 있다.", "status":"implemented"
        }],
        "detail":"관리자 결정 전에는 신청이 대기 상태로 유지된다.",
        "constraints":["잔여 일수는 신청자의 근태 기록을 기준으로 계산한다."]
      }]
    }

Optional fields on flows, components and groups are `detail`, `constraints`, `technology`, `implementation`, `external` and `highlights`. Each flow belongs to one group. Keep group summaries specific to the work and link routes that matter for reuse, using `flow.route` references. Give each distinct task, decision or effect a route or flow. Use `constraints` for verified input restrictions, state, outputs or provider prerequisites useful for comparison.

At least one flow and one route per flow. Flow and route step arrays can be empty. Set `status` for the exact action or result named in `outcome`. Use `implemented` when traced in code, `documented` when supported by documentation, and `unverified` when the stated result itself could not be confirmed. Keep `activation` aligned to actual caller types in the working inventory.

## External completion

When a trace reaches an outbound action but stops before a material external result, name the action and recipient in `outcome`. Set its own evidence status. Put the downstream effect that still needs checking in the optional `unverified_completion` text field. When the receiving path is in scope and traced through completion, state that observed result in `outcome`.

    {
      "id":"request-open", "when":"원본 열기를 선택하면", "steps":[],
      "outcome":"운영체제에 원본 문서 열기를 요청한다.", "status":"implemented",
      "unverified_completion":"외부 앱에서 원본 문서가 실제로 열리는지"
    }

Prefer a few short actions per route. Semantic comparison can use the trigger, input, common steps, conditions, branch actions, outcome and status separately. Write conditions and outcomes so each is intelligible outside the page. No HTML or Markdown in values.

## First screen

Use the cases selected in [case selection](cases.md).

In `summary`, name the work someone uses the project for and the result it produces. For example, “회의 녹취를 받아 결정 사항과 담당자별 할 일을 정리한다.” Use concise Korean and name concrete objects, people, and actions. If the purpose is unclear, describe the verified work and its result.

Supply at least one scenario. Put the principal scenario first. Set `appendix_only: true` on additional cases that go in the appendix and embedded model. The first scenario appears in the overview. A route can appear as the result of only one scenario. A scenario's `steps` describe one run from the initiating actor or event up to the action that produces the result. Include approvals, changes of responsibility, and transitions between automatic work and required manual action that affect completion. Leave other branches in the detailed flow.

The use-case map shows each scenario and its final outcome. With a shared start, set `use_case_basis` to a short noun phrase for that input or condition. The renderer branches from it. For independent starts, omit it. The renderer draws one row per scenario with input, scenario title and final result. It reads the input from the first route's flow. Set the optional scenario `input` to a short phrase when that flow's input includes values from a different run or from later in the case. For example, a site crawl starts with a URL and scope. A separate status lookup starts with a job ID.

Use the optional scenario `alternative_result` only when a second branch changes a core deliverable or its destination. Reference a distinct `flow.route` from the same flow as the final route. Keep it out of the scenario's `routes` and `preparation`. The renderer shows both results with their conditions and verification status. For example, work delivered on an integration branch may instead end with a pull request ready for review. Keep routine exceptions in the appendix.

An optional `preparation` object inside a scenario has two fields: `routes` (confirmed `flow.route` references for a separate run) and `handoff` (the state produced and later read, in one short sentence). Use it for setup, sync or repair that produces state used during the case, such as a stored index read by later searches. Name the state when it enters the main process. Keep these references separate from the scenario's own `routes`.

The published report places each scenario's steps and preparation under its name in the collapsed 「AI용 상세 내용」 at the bottom. The same appendix contains implementation products and detailed flows.

List the referenced `routes` in execution order. Join two routes only when the first passes data or state that the second consumes in that run. The last route supplies the visible result and its verification status. State that result in one short sentence and describe alternative outcomes in their own routes. An unconfirmed route can only appear at the end. Apply [external completion](#external-completion) when a trace stops at an outbound action. Prefer implemented routes when selecting representative work.

## Case adoption

Put an `adoption` object on each selected scenario. Early version 5 reports can omit it. The skill's publish command requires it for newly drafted reports.

    {"source":{"status":"implemented","text":"등록된 로컬 또는 공유 폴더의 문서"},
     "conditions":[{"status":"implemented","text":"본문 검색 전에 대상 폴더를 새로 고침해 색인을 만든다."}]}

`source` names a separate data source or supported input route. The scenario's `input` remains the value the user or caller supplies to start that case. Use `{"status":"not-applicable"}` for a case that has only its starting input. Each condition is a short statement about a change to the data, a necessary user action, or the result. Use an empty array when no material condition was found. When a material condition is known to matter but its details could not be verified, add it with status `unverified` and say what needs checking.

For both source and conditions, use `implemented` for code-traced facts, `documented` for documentation-only facts, and `unverified` when the fact was not resolved. Use the existing result route to describe the result and where it is delivered. The appendix renders adoption facts under each case and marks unverified items 「확인 필요」.

## Role diagram

Use the optional top-level `work_handoff` to show one work item from its start to a result, with the people and tools responsible along the way. Choose a case where a transfer, human decision, or change of recipient would matter to someone adopting the project. Preserve the actual start, the next actor and what they receive, the decision owner, and the last observed result. Use the traced findings before drafting. If the actors or the order are unclear, omit the diagram. Draw the procedure supported by the repository. Claims about earlier practice require separate evidence supplied for that project.

Give `work_handoff` a specific `title` and a `stages` array with at least two entries. Use only these stage forms:

- `{"actor":"담당자","action":"발행할 티켓 승인","kind":"person"}` for one verified action. Use a role a reader recognizes and name the object that moves or changes.
- `{"branches":[{"when":"승인하면","steps":[...]},{"when":"보완이 필요하면","steps":[...]}]}` when a condition changes who acts next or what becomes of the item. Each branch has a distinct condition and one or more `actor` and `action` entries in order. Show an observed return to a person as the branch's last action. Add a later common stage only if all branches that appear in the diagram reach it.
- `{"parallel":[{"actor":"...","action":"..."},{"actor":"...","action":"..."}]}` for two or more actions that can proceed independently in the same run. Add a later shared stage only if that path is verified. Independent use cases stay in the use-case map.

Set the optional `kind` on an action to `person` for a human or team and `tool` for an agent, service or automated component. Use the actor's name to describe their actual responsibility. The renderer assigns color from `kind` and lays out the stages. State repository instructions as such when the project contains instructions for a host agent. A manual request and an automated decision are different roles. For example, when approval is required before publishing, show the person approving the draft and the tool publishing it as separate actions. Stop at the observed outbound action when delivery or later work cannot be checked. Keep routine implementation steps in the appendix.

## Architecture

Use a public role name and short technical responsibility. Use `technology` for a category such as 관계형 DB, 벡터 DB, 브라우저 저장소 or 임베딩. Keep SQLite, Qdrant and concrete model names in `implementation`. When an internal component has both fields, the diagram label comes from `technology`. If a named integration defines the work's input or destination, set `external: true` and keep its name in the diagram, such as GitHub, Outlook or Mattermost. Use `implementation` for the verified product, adapter and conditions. Alternatives need evidence of a working adapter or configuration.

Each path names one verified transfer or sequence, with parallel peers in one stage. Keep component labels readable at desktop width. Split a long exchange at an intermediate result, such as search candidates or retrieved evidence, and describe the repeated calls in the appendix. One-stage paths are valid for a single-component tool. An optional `architecture.note` records useful operating boundaries. Versions 1–4 can still be rendered. Versions 2–4 can still be published.
