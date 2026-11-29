# Entry points

List runnable packages using manifests and entry points. Inspect registrations for screens, commands, jobs, subscriptions and operational controls. Take each mode from the immediate caller: `manual`, `startup`, `event`, `scheduled` or `internal`. Registering a listener at startup and handling its later event are separate starts.

Write UTF-8 `inventory.json` in the private working directory. Use distinct lowercase ASCII IDs and shareable action descriptions.

    {"starts":[
      {"id":"submit","action":"주문 제출","mode":"manual"},
      {"id":"repeat","action":"기존 주문 다시 제출","mode":"manual"}
    ]}

Run `python scripts/trace.py inventory inventory.json` with the script path resolved from the skill. Keep the checked list as the starting record. Put starts found during tracing in `audit.json` under `discovered`.
