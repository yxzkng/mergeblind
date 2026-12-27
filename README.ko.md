# MergeBlind

[![테스트](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml)

**Git은 충돌 없이 합쳤는데, 새로 추가한 API 호출이 왜 404를 반환할까?**

서버 브랜치는 주문 조회 API를 v2로 옮겼고, 모바일 브랜치는 v1을 호출하는 영수증 화면을 만들었습니다. 두 브랜치에서는 각각 잘 동작합니다. 수정한 파일도 달라서 Git이 그대로 병합합니다. 문제는 병합한 뒤에야 드러납니다.

MergeBlind는 두 브랜치를 임시 저장소에서 미리 합쳐 보고, 이때 사라지는 연결을 파일과 줄 번호로 알려줍니다. 팀원끼리 일하거나 여러 코딩 에이전트를 별도 워크트리에서 실행할 때 쓸 수 있습니다.

[English](README.md) · [기여 방법](CONTRIBUTING.md)

![주문 조회 경로가 v2로 바뀌면 새로 추가한 v1 요청을 처리할 핸들러가 사라집니다.](docs/clean-merge.svg)

## 30초 데모

Git 2.38 이상, Python 3.9 이상이 필요합니다. 외부 API 키나 추가 파이썬 패키지 없이 실행됩니다.

```sh
git clone https://github.com/yxzkng/mergeblind.git
cd mergeblind
python3 -m mergeblind demo --html mergeblind.html
```

생성된 `mergeblind.html`을 브라우저로 열고 표의 칸을 누르면 해당 조합의 검사 근거로 이동합니다. 데모는 임시 저장소에 실제 브랜치 4개를 만들어 6개 조합을 검사합니다. API 불일치 1건, Flyway 버전 중복 1건, 일반 Git 충돌 1건이 나타납니다. 나머지 3개 조합에는 감지된 문제가 없습니다.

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
- `--fail` 사용 시 경고, 충돌 또는 건너뛴 파일이 있으면 종료 코드 1을 반환합니다. 실행 오류는 2입니다.
- `--html`은 기존 파일을 덮어쓰지 않습니다. 보고서를 공유하기 전에 경로와 브랜치 이름, API 주소를 확인하세요.

## 어떤 문제를 찾나요?

| 규칙 | 검사 기준 |
| --- | --- |
| API 호출 불일치 | 공통 조상에 있던 경로를 한쪽이 없애고 반대쪽이 처음 호출합니다. 병합 후 호출만 남습니다. |
| Flyway 버전 충돌 | 같은 디렉터리에서 서로 다른 파일이 동일한 버전 번호를 사용합니다. `V042`와 `V42_0`도 같은 버전으로 봅니다. |
| Alembic 분기 | 같은 `versions` 폴더에서 두 리비전이 같은 부모를 가리킵니다. 의도한 분기인지 확인해야 합니다. |

## 구현과 한계

`git merge-tree`로 병합 결과를 임시 저장소에 만들고, 공통 조상과 양쪽 커밋, 병합 결과에서 추출한 정보를 비교합니다. 원본의 인덱스와 작업 파일은 유지됩니다. 파일은 Git 객체 ID와 경로를 기준으로 캐시합니다. 브랜치 n개의 검사 횟수는 n(n−1)/2입니다.

Python 데코레이터는 AST로, Spring·Express 경로와 fetch·axios 호출은 일부 코드 패턴으로 인식합니다. 동적 경로, 상위 라우터 설정, 여러 줄에 걸친 호출은 놓칠 수 있습니다. 서비스별로 같은 경로를 쓰면 오탐이 발생할 수 있습니다. `clear`는 지원하는 규칙에서 문제가 발견되지 않았다는 뜻입니다. 전체 통합 테스트도 함께 실행하세요.

[상세 지원 범위](README.md#supported-patterns) · [MIT 라이선스](LICENSE)
