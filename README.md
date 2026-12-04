# Repo Workflow Map

Repo Workflow Map은 처음 보는 소프트웨어 프로젝트를 파악하는 데 쓰는 Codex 스킬입니다. 로컬 Git 저장소를 읽어 프로젝트가 무엇을 하는지, 어떻게 쓰는지, 어떤 구성요소가 결과를 만드는지 한국어 HTML 보고서 한 파일로 정리합니다. 초록에 이어 주요 활용 사례, 기능 목록, 시스템 구성을 보여줍니다. 세부 구현은 하단에 접어 둡니다. 소스코드를 공유하지 않아도 보고서를 브라우저에서 바로 열어 볼 수 있습니다.

## 설치

설치에는 Git과 Node.js 22.20 이상이 필요합니다. 보고서 생성에는 Python 3을 사용합니다.

이 저장소의 HTTPS 주소를 `REPOSITORY_URL` 자리에 넣어 실행합니다.

```sh
npx skills add "REPOSITORY_URL" --skill repo-workflow-map --agent codex -g -y
```

`-g`를 빼면 현재 프로젝트에만 설치합니다. 비공개 저장소에서 설치하려면 GitHub 접근 권한과 Git 인증이 필요합니다.

## 사용

분석할 저장소를 Codex에서 열고 다음과 같이 요청합니다.

```text
$repo-workflow-map 이 프로젝트가 무엇을 하고 어떻게 쓰는지 한국어 HTML로 정리해줘.
```

프로젝트가 여러 저장소에 걸쳐 있다면 저장소 경로를 함께 지정하면 됩니다.

기준본과 실험 브랜치의 차이는 [보고서 작성 실험](docs/report-experiments.md)에 정리했습니다.
