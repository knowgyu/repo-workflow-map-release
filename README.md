# Repo Workflow Map

로컬 Git 저장소를 읽어 프로젝트의 주요 활용 사례, 입력과 결과, 도입에 필요한 조건을 한국어 HTML 보고서 한 파일로 정리하는 Codex 스킬입니다. 소스코드를 공유하지 않아도 보고서를 받는 사람이 브라우저에서 바로 열어 볼 수 있습니다.

## 설치

설치에는 Git과 Node.js 22.20 이상이 필요합니다. 보고서 생성에는 Python 3을 사용합니다.

```sh
npx skills add https://github.com/knowgyu/repo-workflow-map-release --skill repo-workflow-map --agent codex -g -y
```

`-g`를 빼면 현재 프로젝트에만 설치합니다. 비공개 저장소에서 설치하려면 GitHub 접근 권한과 Git 인증이 필요합니다.

## 사용

분석할 저장소를 Codex에서 열고 다음과 같이 요청합니다.

```text
$repo-workflow-map 이 저장소를 분석해 HTML 보고서를 만들어줘.
```

여러 저장소가 하나의 서비스를 구성한다면 분석할 저장소 경로를 함께 지정하면 됩니다.
