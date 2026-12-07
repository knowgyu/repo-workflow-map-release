# Entry points

1. **Read the project's introduction.** At each selected root, open its README if present. Read the overview and first-use example. Look for the intended reader, the task or material they bring, and the result the example promises. A demo caption or usage example may explain the purpose better than a feature list. List every use the guide documents: each section heading, usage example or option that has its own explanation, such as updating, a hook, an export or shell support. If the root README is a package index, follow the relevant local component guide. If there is no usable guide, start at the default interface or a caller example.
2. **Find the real entry.** For each documented use, look for the screen, command, event or public call that starts it. Use the project's own terms to find the registration. Record each use in `guide` with exactly one of:
   - `start`: the start that runs it, when it is a task of its own;
   - `option_of`: the start it modifies, when it is an option or setting of another task (hashes, output format, a pass-through flag). The writer must describe each of these in the report;
   - `reason`: why it is not something a user does with the project, such as installation, a FAQ, contributing, or a roadmap item without a working entry.

   List the guide files you read in `guide_files`. The check reads their section headings below the title and requires one `guide` row per heading, with the heading text copied into `heading`; it prints how many it matched. Read each section before deciding. If the project has no usable guide, leave `guide_files` empty and say why in `no_guide`. Carry the guide's stated purpose forward as context for the [source trace](trace.md).
3. **Look beyond the guide.** Use manifests and registrations to find other runnable apps, services, libraries and command families. Check their default use, navigation, commands and callable interfaces. Use tests as leads. In a large repository, finish the starts for each runnable surface before ranking cases.

Inspect registrations for screens, commands, jobs, subscriptions and operational controls. Developer tools, tests and private functions are leads rather than starts unless the project's documentation offers them to users. Group create, edit, pause and delete of one kind of record into one start when they produce the same kind of result; give an action its own start when its result differs. An option is its own start when the guide explains it as a separate task, or when a person picks it for a different goal than the default run, such as refreshing results that already exist instead of creating them. Otherwise record it with `option_of`.

Take each mode from the immediate caller: `manual` (a person or client asks on demand), `startup` (a service manager, container or app launch starts it), `event` (sent because something happened, such as a webhook or a job reporting completion), `scheduled` (the caller's own timer, such as cron or a metrics scrape) or `internal` (only another start of this project calls it, such as a worker that a command hands jobs to). Registering a listener at startup and handling its later event are separate starts.

Write UTF-8 `inventory.json` in the private working directory. Use distinct IDs matching `[a-z][a-z0-9-]*` and shareable action descriptions. Copy the chosen IDs into later references.

    {"starts":[
      {"id":"submit","action":"주문 제출","mode":"manual"},
      {"id":"repeat","action":"기존 주문 다시 제출","mode":"manual"}
     ],
     "guide_files":["C:/work/shop/README.md"],
     "guide":[
      {"heading":"Placing an order","use":"주문하기","start":"submit"},
      {"heading":"Reordering","use":"지난 주문 다시 하기","start":"repeat"},
      {"heading":"Receipt language","use":"영수증 언어 바꾸기","option_of":"submit"},
      {"heading":"Installation","use":"설치","reason":"실행 전 준비 단계"},
      {"use":"정기 주문","reason":"로드맵에만 있고 동작하는 진입점이 없음"}
    ]}

Run `python scripts/trace.py inventory inventory.json` with the script path resolved from the skill. Keep the checked list as the starting record. Put starts found during tracing in `audit.json` under `discovered`.
