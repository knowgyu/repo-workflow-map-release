# Entry points

Identify the runnable apps, services, libraries and command families from manifests and entry points. For each, check the default use, primary navigation or command list, and registered interfaces other users or tools can call. Use the actual caller to establish availability. Treat the README and tests as leads to investigate. In a large repository, finish the starts for each runnable surface before ranking the project's cases.

Inspect registrations for screens, commands, jobs, subscriptions and operational controls. Take each mode from the immediate caller: `manual`, `startup`, `event`, `scheduled` or `internal`. Registering a listener at startup and handling its later event are separate starts.

Write UTF-8 `inventory.json` in the private working directory. Use distinct IDs matching `[a-z][a-z0-9-]*` and shareable action descriptions. Copy the chosen IDs into later references.

    {"starts":[
      {"id":"submit","action":"주문 제출","mode":"manual"},
      {"id":"repeat","action":"기존 주문 다시 제출","mode":"manual"}
    ]}

Run `python scripts/trace.py inventory inventory.json` with the script path resolved from the skill. Keep the checked list as the starting record. Put starts found during tracing in `audit.json` under `discovered`.
