# Draft the report

Start with the checked inventory, audit and selected cases. Save each pass to the same private `model.json`. The [model example](format.md) gives the exact field names. The final check expects a complete file.

1. **Lay out the work.** Write `flows` and their `routes` from the audited results. Assign every flow to one `groups` entry and match each case to its final `flow.route` ID. Use the selected case order. Turn the saved evidence into the [opening sentence and diagram](opening.md).
2. **Write one purpose group at a time.** Append its cases to `scenarios` and their IDs to `use_case_groups[].cases` in matching order. Write the starting material in `scenario.input` and the action phrase in `scenario.process`. The output cell reads `outcome` from the last route in `scenario.routes`. Fill the case's steps, data source and conditions from the trace before starting the next group. Follow the [visible-copy examples](format.md#first-screen). When the caller only submits a request, name the receipt or returned state.
3. **Connect the cases.** Follow the first case through the system using the [architecture fields](format.md#architecture). Keep other paths that reveal a distinct material, destination or handoff. When a rule or implementation choice explains how a path produces its result, apply the [mechanism check](format.md#mechanism).
4. **Check the handoff.** Run `python scripts/trace.py check-model model.json --require-opening`. Fix the indicated field or reference. Then compare the introduction and table against the audited outcomes: can a reader identify the main result from the introduction, and tell a request from a completed action in each row? Pass the checked model to source review.

Consult [adoption facts](format.md#case-adoption) for source and condition status, [external completion](format.md#external-completion) for outbound requests, and [role diagrams](role-diagram.md) when responsibility changes the outcome.
