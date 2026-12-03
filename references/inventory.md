# Entry points

1. **Read the project's introduction.** At each selected root, open its README if present. Read the overview and first-use example. Look for the intended reader, the task or material they bring, and the result the example promises. A demo caption or usage example may explain the purpose better than a feature list. If the root README is a package index, follow the relevant local component guide. If there is no usable guide, start at the default interface or a caller example.
2. **Find the real entry.** For each distinct use highlighted in the introduction, look for the screen, command, event or public call that starts it. Use the project's own terms to find the registration. Roadmap items stay outside the inventory unless you find a working entry. Carry the guide's stated purpose forward as context for the [source trace](trace.md).
3. **Look beyond the guide.** Use manifests and registrations to find other runnable apps, services, libraries and command families. Check their default use, navigation, commands and callable interfaces. Use tests as leads. In a large repository, finish the starts for each runnable surface before ranking cases.

Inspect registrations for screens, commands, jobs, subscriptions and operational controls. Take each mode from the immediate caller: `manual`, `startup`, `event`, `scheduled` or `internal`. Registering a listener at startup and handling its later event are separate starts.

Write UTF-8 `inventory.json` in the private working directory. Use distinct IDs matching `[a-z][a-z0-9-]*` and shareable action descriptions. Copy the chosen IDs into later references.

    {"starts":[
      {"id":"submit","action":"주문 제출","mode":"manual"},
      {"id":"repeat","action":"기존 주문 다시 제출","mode":"manual"}
    ]}

Run `python scripts/trace.py inventory inventory.json` with the script path resolved from the skill. Keep the checked list as the starting record. Put starts found during tracing in `audit.json` under `discovered`.
