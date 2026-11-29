# Scope selection

Honor the user's repository scope, including an explicit request to inspect only the current repository. When the repository scope is open, follow [question rules](questions.md) and offer:

- **현재 저장소만 분석** (default)
- **현재 저장소와 연결된 저장소도 분석**
- **지정한 저장소들만 분석**

Invite repository names or paths in the same reply for the last two choices. Resolve the selected repositories to local Git roots. Ask for a missing name or path only when it is needed to resolve the selected scope. Create a fresh temporary directory outside all repositories for the private working files.
