# MergeBlind

[![테스트](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml)

**AI 에이전트가 코드를 동시에 작성하면, 그 변경들이 함께 작동하는지는 누가 확인할까요?**

병합 전에 브랜치 간 호환성 문제를 찾아보세요. LLM과 API 키가 필요 없고, 웹 데모는 설치 없이 실행됩니다.

**[웹 데모 체험하기](https://yxzkng.github.io/mergeblind/?lang=ko)** · [GitHub Marketplace](https://github.com/marketplace/actions/mergeblind) · [열린 PR 교차 검사](#pr-자동-리뷰)

서버 브랜치는 주문 조회 API를 v2로 옮겼고, 모바일 브랜치는 v1을 호출하는 영수증 화면을 만들었습니다. 두 브랜치에서는 각각 잘 동작합니다. 수정한 파일도 달라서 Git이 그대로 병합합니다. 문제는 병합한 뒤에야 드러납니다.

MergeBlind는 두 브랜치를 임시 저장소에서 미리 합쳐 보고, 이때 사라지는 연결을 파일과 줄 번호로 알려줍니다. 팀원끼리 일하거나 여러 코딩 에이전트를 별도 워크트리에서 실행할 때 쓸 수 있습니다.

[English](README.md) · [PR 자동 리뷰](#pr-자동-리뷰) · [기여 방법](CONTRIBUTING.md)

![주문 조회 경로가 v2로 바뀌면 새로 추가한 v1 요청을 처리할 핸들러가 사라집니다.](docs/clean-merge.svg)

## 30초 데모

Git 2.38 이상, Python 3.9 이상이 필요합니다. 외부 API 키나 추가 파이썬 패키지 없이 실행됩니다.

```sh
git clone https://github.com/yxzkng/mergeblind.git
cd mergeblind
python3 -m mergeblind demo --html mergeblind.html
```

생성된 `mergeblind.html`을 브라우저로 열고 표의 칸을 누르면 해당 조합의 검사 근거로 이동합니다. 데모는 임시 저장소에 실제 브랜치 4개를 만들어 6개 조합을 검사합니다. API 불일치 1건, Flyway 버전 중복 1건, 일반 Git 충돌 1건이 나타납니다. 나머지 3개 조합에는 감지된 문제가 없습니다.

함수와 환경변수 검사도 바로 실행할 수 있습니다.

```sh
python3 -m mergeblind demo --contracts
```

`email` 브랜치에서 영수증을 만드는 동안 `refactor` 브랜치가 `receipt` 함수를 삭제하고, `total`에 필수 인자 `currency`를 추가하고, `MAIL_HOST` 이름을 변경합니다. 세 조합 모두 Git 병합에 성공하지만 두 브랜치를 함께 합칠 때만 경고 세 건이 뜹니다.

### JavaScript와 TypeScript 데모

```sh
python3 -m mergeblind demo --web
```

장바구니 화면은 `total`을 `price`라는 이름으로 가져와 `price(2500)`을 호출합니다. 다른 브랜치가 필수 인자로 환율을 추가하면 병합 후 TSX 호출에 인자가 하나 부족합니다. 데모에서는 삭제된 함수와 JavaScript의 인자 누락도 함께 확인합니다. 검사에 Node나 TypeScript 설치는 필요하지 않습니다.

## PR 자동 리뷰

[첫 PR에서 탐지한 문제 3건과 재현 방법](docs/pull-request.md) · [실제 봇 댓글](https://github.com/yxzkng/mergeblind/pull/1#issuecomment-8157798975)

**v0.6.0부터 열린 PR끼리도 비교합니다.** 예를 들어 #12가 API를 삭제하고 #15가 그 API를 호출하면, 두 PR 모두 main과 비교할 때는 문제가 안 보일 수 있습니다. 아래 설정으로 #15를 검사하면 main과의 비교 결과에 #12와의 비교 결과가 추가됩니다.

[예제 워크플로](.github/workflows/mergeblind.yml)를 복사하거나, 전체 이력을 가져오는 checkout 단계 다음에 아래 단계를 추가하세요.

```yaml
- uses: yxzkng/mergeblind@80c3bf366ffac3152287e4d20963bfb0c688e172
  with:
    open-pr-limit: 10
    comment: findings
    fail-on: never
```

- `open-pr-limit`은 최근 업데이트된 같은 대상 브랜치의 열린 PR을 최대 50개까지 비교합니다. 초안도 포함합니다. 기본값 0은 기존 대상 브랜치 검사만 실행합니다.
- 실행을 시작한 PR만 각 상대와 비교하며 다른 PR에 댓글을 쓰지 않습니다. 다른 PR이나 대상 브랜치만 바뀌어도 기존 결과가 자동 갱신되지는 않습니다. 댓글을 쓰기 직전에 검사한 PR이 닫혔거나 커밋 또는 대상 브랜치가 바뀌었거나 상태를 확인할 수 없으면 게시를 건너뜁니다. 작업 요약과 종료 상태는 검사 시점의 커밋을 기준으로 합니다.
- 전체 이력이 필요합니다. `contents: read`와 `pull-requests: read`는 작업 요약에 충분하고, 댓글에는 `pull-requests: write`가 필요합니다. 포크 등 로컬에 없는 커밋, API 조회 실패, 한도 초과는 누락으로 표시합니다.
- `peers`는 실제 비교한 다른 PR 수이고, `findings`는 조합별 탐지 건수의 합입니다. 통합 상태 우선순위는 `risk`, `conflict`, `partial`, `unknown`, `clear`입니다. 누락은 최소 `partial`로 처리합니다.

- 기본값 `findings`는 첫 검사에 문제가 없으면 댓글을 남기지 않고, 이전 경고가 해결되면 기존 댓글을 갱신합니다. `never`는 작업 요약만 남깁니다.
- 기본값 `fail-on: never`는 결과만 알립니다. `risk`는 탐지된 문제나 Git 충돌이 있을 때, `non-clear`는 분석이 불완전하거나 지원 대상이 없을 때도 검사를 실패 처리합니다. 실제 병합을 차단하려면 저장소 규칙에서 필수 검사로 지정하세요.
- 기본 제공 토큰을 사용합니다. 외부 포크와 Dependabot PR은 GitHub Actions 작업 요약에서 결과를 볼 수 있습니다.

두 브랜치가 갈라진 뒤 각각 수정한 내용의 상호작용을 검사합니다. PR이 대상 브랜치의 최신 커밋을 포함하면 대상과의 비교에는 독립적인 변경이 없지만, 다른 PR과의 비교는 여전히 유효합니다. 대상 브랜치에만 푸시하면 자동으로 재실행되지 않습니다. Git 충돌이 있는 PR에서는 GitHub가 워크플로를 실행하지 않을 수 있습니다.

## 내 저장소 검사하기

복제한 MergeBlind 폴더에서 아래처럼 실행하세요. 브랜치 이름은 검사할 프로젝트에 맞게 바꿔 주세요.

```sh
python3 -m mergeblind scan --repo /path/to/project main feature/orders
python3 -m mergeblind scan --repo /path/to/project --worktrees --html review.html
```

`pipx install .`로 설치하면 검사 대상 저장소에서 바로 실행할 수 있습니다.

```sh
mergeblind scan api-v2 mobile ledger --scope apps/shop --json
mergeblind scan origin/main HEAD --fail
```

- `--worktrees`는 워크트리마다 마지막으로 커밋한 상태를 가져옵니다. 스테이징한 내용이나 아직 커밋하지 않은 변경은 제외됩니다.
- `--scope`로 하위 폴더를 지정해 서비스별로 검사할 수 있습니다. 일반 Git 충돌은 저장소 전체에서 확인합니다.
- `--fail` 사용 시 한 조합이라도 `clear` 이외의 상태이면 종료 코드 1을 반환합니다. 실행 오류는 2입니다.
- `--html`은 기존 파일을 덮어쓰지 않습니다. 보고서를 공유하기 전에 경로와 브랜치 이름, API 주소를 확인하세요.

## 어떤 문제를 찾나요?

| 규칙 | 검사 기준 |
| --- | --- |
| API 호출 불일치 | 공통 조상에 있던 경로를 한쪽이 없애고 반대쪽이 호출을 추가합니다. 기존 웹 호출을 새 경로로 옮겼더라도 모바일에 추가한 이전 경로 호출이 병합 후 남으면 경고합니다. |
| 함수 삭제 | 새로 추가한 호출이 참조하는 Python 함수나 로컬 JS·TS 모듈의 내보내기 항목을 반대편에서 삭제했습니다. |
| 함수 시그니처 변경 | 필수 인자 추가, 키워드 이름 변경, 위치 인자 제한 등으로 새 호출이 병합 후 인자 규칙을 위반합니다. |
| JavaScript 인자 누락 | 기본값이 없는 인자에 `undefined`가 전달될 수 있습니다. 확인이 필요한 위험으로 집계합니다. 초과 인자만으로는 경고하지 않습니다. |
| 환경변수 키 삭제 | 한쪽에서 새로 읽는 키를 다른 쪽에서 모든 예시 설정 파일에서 없앴습니다. |
| Flyway 버전 충돌 | 같은 디렉터리에서 서로 다른 파일이 동일한 버전 번호를 사용합니다. `V042`와 `V42_0`도 같은 버전으로 봅니다. |
| Alembic 분기 | 같은 `versions` 폴더에서 두 리비전이 같은 부모를 가리킵니다. 의도한 분기인지 확인해야 합니다. |

JS·TS는 상대 경로로 가져오는 ES 모듈과 일반적인 CommonJS `require` 구문을 분석합니다. 기본 내보내기, 별칭, 네임스페이스, 화살표 함수, 비동기 함수, 폴더의 `index.ts`, `.js` 경로에 대응하는 `.ts` 파일을 지원합니다. TSX·JSX 파일 내부의 직접 호출도 검사합니다. 후보 파일이 여러 개면 확인 안내를 남깁니다.

TypeScript는 필수·선택 인자와 기본값, 일반적인 나머지 매개변수를 고려해 인자 개수를 비교합니다. 타입 추론, 오버로드 선택, `tsconfig` 경로 별칭, 동적 import, 호출 인자 펼치기, JSX 컴포넌트 속성과 복잡한 재내보내기는 검사 범위 밖입니다.

Python은 저장소 루트나 최상위 `src/`를 기준으로 모듈과 함수를 찾습니다. 별칭과 상대 경로 import를 지원합니다. 함수 본문에서 조건 없이 직접 가져온 이름은 다시 할당되지 않으면 import 이후부터 추적합니다. 메서드, 동적 import, 인자 언패킹, 타입 변경은 검사 범위 밖입니다. 데코레이터나 재노출 때문에 구현이 불확실하면 별도 안내가 표시될 수 있습니다.

환경변수는 `.env.example`, `.env.sample`, `.env.template`의 키 이름만 추출합니다. 실제 `.env`나 실행 환경의 값은 검사하지 않습니다. Python의 `os.environ`과 기본값 없는 `os.getenv`·`os.environ.get`, JS·TS의 `process.env`와 `import.meta.env`(예시 `process.env?.PORT` 포함), Java·Kotlin의 `System.getenv`를 지원합니다. 실제 배포 설정과 JS의 대체값 처리에 따라 정상 동작할 수 있으니 경고가 뜨면 확인하세요.

## 벤치마크

[TypeScript 5.9.3과 비교하기](benchmarks/typescript.md) · 독립적으로 컴파일되는 두 브랜치를 합친 뒤, 구성한 20개 사례에서 내보내기 삭제 5건과 인자 개수 오류 7건을 컴파일러와 동일하게 찾았습니다. 정상 사례 8건에는 경고가 없었습니다. 실제 프로젝트 전반의 정확도는 별도 검증이 필요합니다.

[오픈소스 4종으로 재현하기](benchmarks/) · 실제 버전 변경에 직접 구성한 호출 20개를 적용했습니다. 삭제 5건과 인자가 맞지 않는 호출 5건을 모두 찾았고, 호환되는 호출 10건에는 경고가 없었습니다. 기존 호출 파일을 그대로 쓴 4개 조합도 예상한 결과와 줄 번호가 일치했습니다. 브랜치 이력은 실험용으로 구성했으며 일반적인 PR 탐지율은 별도 검증이 필요합니다.

## 결과 읽기

| 상태 | 의미 |
| --- | --- |
| `clear` | 네 스냅샷 중 하나 이상에서 검사 대상을 인식했고, 감지한 문제나 기록한 누락이 없습니다. |
| `risk` | 규칙에 걸린 문제가 있습니다. 함께 표시되는 누락 파일과 안내도 확인하세요. |
| `conflict` | Git이 병합하지 못해 이 조합의 계약 검사를 생략했습니다. |
| `partial` | 분석하지 못한 파일이 있거나 API 경로나 함수 정의가 모호합니다. 가능하면 서버와 호출 코드가 함께 있는 폴더로 `--scope`를 좁히세요. |
| `unknown` | 네 스냅샷 모두에서 지원하는 검사 대상을 인식하지 못했습니다. |

**0.6 JSON 안내** · 스키마 버전 2를 유지합니다. 각 조합의 `coverage`에 함수 수 `functions`, 로컬 함수와 연결된 호출 수 `calls`, 예시 설정 키 수 `env_keys`, 환경변수 읽기 수 `env_reads`가 표시됩니다. 함수와 호출 수에는 JS·TS도 포함됩니다. Git 충돌 시 `coverage`는 `null`입니다.

## 구현과 한계

`git merge-tree`로 병합 결과를 임시 저장소에 만들고, 공통 조상과 양쪽 커밋, 병합 결과에서 추출한 정보를 비교합니다. 원본의 인덱스와 작업 파일은 유지됩니다. 파일은 Git 객체 ID와 경로를 기준으로 캐시합니다. 브랜치 n개의 검사 횟수는 n(n−1)/2입니다.

Python 데코레이터는 AST로 분석합니다. JS·TS와 Java·Kotlin은 문자열과 주석을 구분하고 괄호 구조를 따라 호출과 어노테이션을 읽습니다. 여러 줄 `fetch`, 헤더만 있는 GET 요청, `axios.get<T>()`, 클래스에 경로가 있고 메서드에 `@GetMapping`만 있는 Spring 코드도 인식합니다.

HTTP 메서드와 정규화한 경로를 기준으로 파일별 호출 횟수 변화를 비교합니다. 기존 호출과 새 호출이 섞이면 Git의 변경 줄을 참고합니다. 파일 간 이동, 같은 파일 안에서 호출 개수가 유지되는 교체, 동적 URL, 상위 라우터, 사용자 정의 HTTP 래퍼, 복잡한 JSX 등은 놓치거나 잘못 해석할 수 있습니다. 지원하지 않는 문법이 모두 누락 목록에 표시되는 것은 아닙니다. 통합 테스트도 함께 실행하세요.

[상세 지원 범위](README.md#supported-patterns) · [MIT 라이선스](LICENSE)
