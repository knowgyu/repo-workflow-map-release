# Report model format

`model.json` uses only the keys listed below; `check-model` rejects any other key and names the allowed ones. Write Korean prose, labels and appendix notes. Keep familiar technical terms in their usual form (API, CLI, 캐시, 벡터 DB). Keep public proper names; refer to private systems, teams and accounts by their role. IDs are lowercase ASCII slugs (`[a-z][a-z0-9-]*`), unique among their siblings. A route is addressed as `flow.route`. No HTML or Markdown in values.

    {
      "version": 5,
      "layout": "reader",
      "project": "도서 대출 관리",
      "summary": "도서 대출 신청을 검토하고 대출 내역을 기록하는 도구. 담당자가 신청을 열어 대출 가능한 책인지 확인하고 승인하면, 장부에 빌려준 책과 반납 기한이 함께 남는다.",
      "scenarios": [{
        "id": "book-checkout", "title": "도서 대출 승인",
        "description": "담당자가 신청을 열어 대출 가능 여부를 확인한다. 승인하면 빌려준 책과 반납 기한이 장부에 남는다.",
        "usage": ["loan review --pending"],
        "visual": {"kind":"sample","caption":"대출 기록 예시","lines":["대출 도서 · 어린 왕자","반납 기한 · 6월 17일"]},
        "input": "접수된 대출 신청",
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
      "groups": [{"id":"loans","title":"도서 대출","summary":"관리자가 신청을 검토하고 승인 내역을 장부에 남긴다.","flows":["review"]}],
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
        "constraints":["대출 가능한 도서만 승인할 수 있다."],
        "options":[{"guide":"Loan period","text":"--days로 반납 기한을 바꾼다. 기본값은 14일이다."}]
      }]
    }

## Keys

| Object | Required | Optional |
| --- | --- | --- |
| model | `version` (5), `layout` ("reader"), `project`, `summary`, `scenarios`, `use_case_groups`, `architecture`, `groups`, `flows` | `work_handoff` ([role diagram](role-diagram.md)) |
| scenario | `id`, `title`, `description`, `input`, `adoption`, `steps`, `routes` | `usage`, `visual`, `alternative_result`, `preparation` |
| use_case_group | `id`, `title`, `cases` | |
| architecture | `components`, `connections`, `paths`, `primary` | `note` |
| component | `id`, `name`, `role` | `technology`, `implementation`, `external` |
| connection | `from`, `to`, `label` | |
| path | `id`, `title`, `stages` | `transfers`, `return`, `mechanism` |
| group | `id`, `title`, `summary`, `flows` | |
| flow | `id`, `title`, `trigger`, `activation`, `input`, `table_result`, `steps`, `routes` | `detail`, `constraints`, `options` |
| route | `id`, `when`, `steps`, `outcome`, `status` | `unverified_completion` |

## Who reads what

Everything above the appendix is for a person deciding whether and how to use the project; the collapsed 「AI용 상세 내용」 is for an agent that needs every verified condition. A visible case paragraph keeps to three or four sentences and names only the conditions that change what the person does or receives. Put the remaining prerequisites, limits and failure details in `adoption`, `constraints`, `options` and route steps, which the appendix shows in full.

- **Cases.** Write `summary` using the [opening procedure](opening.md). For each independently useful job, write a familiar `title` and a short Korean `description`: what the person has, what they do, and what they can decide or use afterward. Put each case ID once in `use_case_groups[].cases` in reading order.
- **Usage.** When a case starts with something the reader types or opens, put one to three exact lines in `usage`: the command with its usual options, the library call, or the screen path (`설정 > 백업 > 지금 실행`). Copy them from the project's documentation or the source, not from memory. These lines may name the files the reader passes, such as `requirements.in`; they are not source excerpts.
- **Features.** The table lists every flow in `groups[].flows` order. Each row shows the flow title and `table_result`: one phrase of at most 60 characters naming what the person gets. Merge flows that give the same result to the same person.
- **Options.** For each guide row with `option_of`, add `{"guide": <the row's heading, or its use when it has none>, "text": <what the option changes>}` to `options` of a flow that start reaches. The appendix lists them under the flow and the table links to them.

## Flows and routes

At least one flow and one route per flow. Step arrays can be empty. Set `status` for the exact result named in `outcome`: `implemented` when traced in code, `documented` when only the documentation says so, `unverified` when the result could not be confirmed. Set `activation` to the modes of the starts that reach the flow. Use `constraints` for verified input restrictions, state or prerequisites, ordered by consequence for a newcomer.

## External completion

Use `unverified_completion` only when the result leaves for another system that the project does not wait on, such as a queue, webhook, email, printer or another service, and the trace stops there. Name the action and recipient in `outcome` and put the effect still to check in `unverified_completion`. A file the project writes, a library call it makes, or a subprocess whose exit status it checks is the project's own result: state it in `outcome` without this field.

    {
      "id":"request-print", "when":"시험 인쇄를 선택하면", "steps":[],
      "outcome":"인쇄 대기열에 시험 페이지를 추가한다.", "status":"implemented",
      "unverified_completion":"프린터에서 시험 페이지가 실제로 출력되는지"
    }

## Case visual

Write one `visual` per visible case from its final traced result. If the trace supports only a qualified outcome, omit `visual`: the renderer shows the recorded result and its limits in the same place.

| Need | Field |
| --- | --- |
| Recognize the returned artifact or message | `"visual":{"kind":"sample","caption":"검색 결과 예시","lines":["도서명 · 소장 위치","어린 왕자 · 문학 서가"]}` |
| See which value changed | `"visual":{"kind":"comparison","caption":"반납 기한 예시","before":"6월 10일","after":"6월 17일"}` |
| Recognize a result that requires an ordered handoff | `"visual":{"kind":"sequence","caption":"승인 순서","steps":["이용자가 신청","담당자가 승인","장부에 대출 기록"]}` |
| Distinguish actions with different outcomes | `"visual":{"kind":"branches","caption":"신청 결과","choices":[{"when":"승인","result":"대출 기록 생성"},{"when":"반려","result":"신청자에게 사유 표시"}]}` |

Keep one item per sample line, and at least two steps or choices for order or alternatives. Example values are illustrative: label them 예시 in the caption and use neutral data. Check every label and output shape against the trace. Use a nonbreaking space (JSON ` `) inside a short label and value that must stay on one line.

## Case results

List the case's `routes` in execution order; join two routes only when the first passes data the second consumes in that run. The last route supplies the visible result. An unconfirmed route can only appear last. A route may be the result of only one case.

Use `alternative_result` when a second branch changes the core deliverable or its destination, or when a documented task ends in a different result of the same flow (such as refreshing existing pins instead of creating them). Reference a different route of the final route's flow, outside `routes` and `preparation`.

Use `preparation` (`routes`: confirmed routes of a separate run; `handoff`: the state produced and later read, in one sentence) for setup, sync or repair that produces state the case reads, such as a stored index read by later searches.

## Case adoption

    {"source":{"status":"implemented","text":"도서 목록에 등록된 자료"},
     "conditions":[{"status":"implemented","text":"대출 가능한 책이 남아 있어야 승인할 수 있다."}]}

`source` names a separate data source or input route; use `{"status":"not-applicable"}` when the case has only its starting `input`. Each condition is a short statement about a change to the data, a necessary user action, or the result. Use an empty array when none was found. Statuses are `implemented`, `documented` and `unverified`, as for routes; a command or setting copied from the README is `documented` until you find it in the source.

## Architecture

List verified component-to-component transfers in `connections`, each in its actual direction. Use both directions only for confirmed requests and replies. Every component appears in a connection (unless it is the only one) and in a path.

Each path lists `stages` of component IDs; parallel peers share a stage. Every component in one stage must have a connection to every component in the next stage, in that direction. `transfers` has one label per step, equal to the label of the connection it uses; when several paths share a connection, choose a label that fits all of them. Set `primary` to the first case and a path with `transfers`. Use `return` for a verified response and `mechanism` for a [design choice](trace.md#design-choice-check) worth one sentence.

Use a public role name and a short responsibility for each component. Use `technology` for a category such as 관계형 DB, 벡터 DB or 임베딩, and put concrete products in `implementation`. Set `external: true` for a public integration that defines the work's input or destination. An optional `architecture.note` records useful operating boundaries.
