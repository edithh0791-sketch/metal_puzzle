# Metal Puzzle

Stockfish 19로 만든 체스 연구실입니다. 낯선 오프닝 수를 실전 통계와 함께 살펴보고, 얕은 탐색에서는 큰 손해처럼 보이는 승리 수를 직접 찾아보세요.

[**한국어 체스판**](studio/index.html) · [인쇄용 문제집 PDF](studio/metal-puzzle.ko.pdf) · [주석 PGN](studio/metal-puzzle.pgn) · [첫 연구판 결과](docs/EDITION.ko.md) · [출처와 라이선스](docs/SOURCES.ko.md) · [블라인드 실험](docs/PILOT.ko.md)

**현재 저장본**　퍼즐 8개, 오프닝 7개, A4 문제집 17쪽입니다. 추가 후보 분석과 전체 독립 재현은 중단했습니다. 블라인드 실험은 설계와 소스만 포함합니다.

![실제 퍼즐 화면](docs/studio.png)

## 바로 보기

저장소의 **`studio/index.html` 한 파일**을 내려받아 브라우저로 여세요. GitHub에서는 파일 화면의 다운로드 버튼으로 저장합니다. 화면에 말, 글꼴, 주석, 오프닝 사전과 분석 자료가 들어 있습니다. 네트워크 연결이나 별도의 엔진 설치가 필요 없습니다. HTML 다운로드가 불편하면 [문제와 해설을 나눈 PDF](studio/metal-puzzle.ko.pdf)를 먼저 볼 수 있습니다.

브라우저가 로컬 HTML 파일의 실행을 제한할 경우 프로젝트 폴더에서 아래 명령을 실행하고 [로컬 체스판](http://127.0.0.1:3000/)을 여세요.

```bash
python -m http.server 3000 --bind 127.0.0.1 --directory studio
```

| 메뉴 | 할 수 있는 일 |
| --- | --- |
| 퍼즐 | 말을 끌거나 두 칸을 차례로 선택해 풉니다. 상대가 자동으로 응수합니다. 오답의 반박, 3단계 힌트, 해답 재생을 지원합니다. |
| 퍼즐 분석 | 두 체스판으로 정답과 유혹수 또는 깊이가 다른 두 탐색을 함께 따라갑니다. 수순이 처음 갈라진 자리의 두 수를 고정해 다시 평가한 결과도 봅니다. 각 선택 지점의 모든 다른 수, 주요 방어, 실전 출처와 유사작을 확인하세요. |
| 오프닝 | 주류 수와 제안 수를 두 체스판에서 비교합니다. 상대 응수를 고르고 **직접 두기**로 후속 수를 연습합니다. 집단별 통계, 기존 수순과의 합류, 실수를 응징하는 수를 확인합니다. |
| 사전 | 이름이나 ECO 코드로 3,865개 수순을 찾습니다. 직접 말을 움직여 7,983개 국면의 기보 통계를 비교합니다. **내 수 검토**에서 방금 둔 수의 빈도와 검증 명령을 확인합니다. |
| 보관함 | 북마크한 항목을 모읍니다. 기록과 설정은 현재 브라우저에 저장됩니다. |

화면 아래에서 자료와 분석 방법을 열거나 전체 주석 기보를 저장할 수 있습니다. 대국 중인 상대의 수를 분석하는 기능은 없습니다. 브라우저는 저장해 둔 수순을 재생합니다.

**주장 범위**　신수는 명시한 자료에서 처음 보는 후보입니다. 엔진 깊이가 높아지면 숨은 방어와 다른 정답을 더 잘 찾을 수 있습니다. 사람의 체감 난이도나 세계 최초 여부가 보장되지는 않습니다. [첫인상·풀이 실험](docs/PILOT.ko.md)은 참가자 응답 전입니다.

**모델 설정**　콘텐츠는 Stockfish와 합법 수순에서 계산한 규칙으로 생성했습니다. LLM을 호출하지 않습니다. [연결 골격](metal_puzzle/provider.py)은 `Astra 6.3`만 허용하고 대체 모델이 없습니다. 실제 Codex CLI 실행과 모델 식별자 연결은 추후 작업입니다. 현재 어댑터의 호출은 명시적으로 실패합니다.

## 미리보기 검증과 화면 빌드

저장소 루트에서 실행합니다. Python 3.12와 Node.js 24에서 확인했습니다. 로컬 검증은 원본 기보나 Stockfish를 다시 내려받지 않습니다.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m metal_puzzle lab check
python -m metal_puzzle lab model
python -m pytest -q

cd web
npm ci
npm test
npm run build
cd ..
```

`lab check`는 근거와 공개 내용, 각 점수의 기준, 수순의 합법성, 방어 트리, 빈도와 PGN을 검사합니다. 저장된 점수의 산술과 일관성을 검증합니다. 실제 엔진 재실행은 아래의 재현 절차에서 다룹니다. 웹 테스트는 별개의 체스 규칙 구현인 chess.js로 오프닝 사전과 분석 변화를 재생합니다.

선택 사항으로 Chromium에서 화면을 검사합니다. 스크립트가 임시 로컬 서버를 열고 테스트 후 닫습니다. 실제 참가자의 응답이나 외부 서비스 계정은 필요 없습니다.

```bash
python -m pip install playwright
python -m playwright install chromium
python tools/check_web.py --partial --all --screens data/qa
python tools/print_edition.py --screens data/qa-print
python -m tools.package_edition --output data/Metal-Puzzle.zip
```

## 데이터 준비와 재현

분석용 엔진은 Linux x86-64 공식 배포본으로 고정했습니다. 원본 기보, 국면 색인과 탐색 캐시는 Git에서 제외한 `data/`에 저장합니다. 처음부터 구축할 때는 임시 정렬 공간까지 고려해 여유 공간을 30 GiB 이상 확보하는 편이 좋습니다. 전체 재생과 수십억 노드 이상의 엔진 분석은 여러 시간이 걸릴 수 있습니다.

```bash
python -m metal_puzzle prepare
python -m metal_puzzle verify > data/week1.json
python -m metal_puzzle lab index
python -m metal_puzzle lab book
python -m metal_puzzle lab reproduce --selection studio/selection.json --output data/reproduced
python -m tools.compare_edition data/reproduced
```

- `prepare`는 공식 Stockfish 19, 오프닝 사전, 공개 미러의 기보와 퍼즐을 내려받고 해시를 확인합니다. `verify`는 사전 전체, 공식 예제 4건, 퍼즐 1만 개와 실전 기보 10만 판을 확인합니다. 표본을 줄이려면 `verify --game-count 100 --puzzle-count 100`을 사용합니다.
- `lab index`는 원 기보와 사전, 추가 기보, 보조 선례, 비교 퍼즐을 색인합니다. 중단한 단계는 `--part corpus`, `reference`, `exclusions`, `similar`, `precedents`, `turns`로 지정합니다. 완성된 색인은 재사용합니다. 미완성 `.building` 파일이 남으면 해당 작업이 끝났는지 확인하고 다른 경로에 보관한 뒤 다시 실행합니다.
- `lab reproduce`는 선택 목록의 시작 수순과 후보에서 출발해 판정과 발행을 반복합니다. 같은 경로에서는 완료된 탐색 캐시를 재사용합니다. 격리된 새 실행은 모든 단계에서 `python -m metal_puzzle --data-dir data/fresh` 뒤에 각 명령을 붙입니다. 새 기보에서 선례가 나오거나 검증 결론이 달라지면 원판의 결과를 그대로 발행하지 않습니다.
- `tools.compare_edition`은 두 폴더의 공개 데이터와 사전, 주석 기보, 선택 목록, 각 작품의 근거 파일이 바이트 단위로 같은지 확인합니다. `--pilot`은 블라인드 실험지와 정답표까지 비교합니다. HTML과 PDF는 웹 빌드와 인쇄 단계에서 따로 검사합니다.
- 독립 재집계는 [실험과 검증 절차](docs/EDITION.ko.md)를 참조하세요. 기본 설치에는 별도 검사용 Python 3.13 패키지가 필요 없습니다.

## 새 콘텐츠 만들기

먼저 `prepare`와 `lab index`를 마칩니다. 다음은 기본 탐색 순서입니다. 각 단계는 후보가 부족할 수 있으며, 검증 실패 이유는 작업 폴더에 남습니다.

```bash
python -m metal_puzzle lab scan
python -m metal_puzzle lab grade --compose
python -m metal_puzzle lab horizon
python -m metal_puzzle lab candidates
python -m metal_puzzle lab review --limit 12
python -m metal_puzzle lab confirm
python -m metal_puzzle lab defenses
python -m metal_puzzle lab compare

python -m metal_puzzle lab openings inventory
python -m metal_puzzle lab openings screen
python -m metal_puzzle lab openings refine --depth 17 --limit 120
python -m metal_puzzle lab openings review --depth 17 --limit 8
```

`scan`과 `openings screen`은 `--shards 3 --shard 0`처럼 분할할 수 있습니다. 세 조각으로 나눴다면 0·1·2를 모두 실행하세요. 첫 탐색의 얕은 해시 재사용과 후보 순서에 따라 도달하는 제안이 달라질 수 있습니다. `horizon`은 2만 노드에서도 아직 나쁜 수로 보이는 후보를 추가로 찾습니다. `review --ids`에 후보 키를 공백으로 구분해 특정 문제를 먼저 확인할 수 있습니다.

주제에 맞는 문제를 찾을 때는 첫 수와 예비 응수로 분류한 후보를 먼저 봅니다. 아래 명령은 차례대로 백의 조용한 수, 자유 탐색이 깊이 8부터 14까지 매번 놓친 수, 새 분기에서 기물을 희생하는 문제를 고릅니다. `--missed-through`는 첫 수를 지정하지 않고 엔진이 고른 최선수를 확인합니다. `--pattern`에는 `quiet`, `sacrifice`, `check`, `capture`, `promotion` 중 하나를 쓸 수 있습니다. 최종 주제와 수순은 깊은 검증에서 바뀔 수 있습니다.

```bash
python -m metal_puzzle lab candidates --describe --side white --pattern quiet
python -m metal_puzzle lab candidates --describe --missed-through 14
python -m metal_puzzle lab review --origin branch --pattern sacrifice --limit 2
```

오프닝 아이디어가 있으면 기본 위치에서 시작하는 **8–30반수**와 제안 수를 입력합니다. 사전의 **내 수 검토**에서 검증 명령을 복사하거나 수 번호 없이 SAN 또는 UCI로 입력합니다. 아래는 포 나이츠 게임에서 흑의 8...Bxc3+를 검사하는 예입니다. `lab propose`는 선례, 수순 전이, 표본 수를 먼저 검사하고 필요하면 깊은 엔진 분석을 수행합니다. 결과에 집단별 관측치와 판정, 보류 사유 또는 통과한 근거 경로가 표시됩니다. 도착 국면을 기록한 완결 대국이 있으면 `precedent`에 해당 수순을 담습니다.

```bash
python -m metal_puzzle lab propose --moves e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4 Nxd4 Bb4 Nxc6 bxc6 Bd3 d5 exd5 --candidate Bxc3+
```

퍼즐은 `data/lab/confirmed/`에서 골라 `compared/`의 기존작 일치 여부와 `defense-hold/`의 보류 사유를 확인합니다. 비교 파일의 `exact`가 비어 있고 `overlap`이 빈 목록이어야 합니다. 오프닝은 `data/lab/openings/`에서 검토합니다. 확장자를 뺀 파일명을 순서대로 담은 `data/picks.json`을 작성합니다. `studio/selection.json`의 `date`, `version`, `puzzles`, `openings` 네 필드가 예시입니다. 발행 명령이 실제 입력 수순을 찾아 동결합니다.

```bash
python -m metal_puzzle lab publish --selection data/picks.json --output data/issue
python -m metal_puzzle lab check --output data/issue
cd web
COLLECTION=../data/issue/collection.json ATLAS=../data/issue/openings.json OUTPUT=../data/issue/index.html npm run build
```

## 공식 덤프와 보유 기보

`python -m metal_puzzle probe`는 Lichess 공식 기보와 퍼즐 서버에 직접 연결할 수 있는지 확인합니다. 이 환경에서는 공개 미러와 버전을 고정한 별도 배포 자료로 실전 통계를 만들었습니다. [접근 과정](docs/WEEK1.ko.md)과 [출처별 범위](docs/SOURCES.ko.md)를 확인하세요.

별도로 받은 파일만 검증할 때는 `prepare --core-only`를 실행하고 `verify --pgn 파일경로 --puzzles 파일경로`를 사용합니다. 표준 월별 덤프를 기존 색인에 추가하려면 발행처에서 확인한 해시와 해당 파일을 준비합니다. 월별 자료 크기와 사용 가능한 디스크를 먼저 확인하세요.

```bash
python -m metal_puzzle lab import-month YYYY-MM --sha256 "$SHA256" --local "$PGN_PATH"
python -m metal_puzzle lab book
python -m metal_puzzle lab stats --moves e2e4 c7c5 g1f3 --candidate d7d6
```

공식 서버에 접근할 수 있으면 `--local`을 생략해 해당 월을 직접 받습니다. 가져온 뒤에는 오프닝 통계와 선례를 다시 확인합니다. 입력을 바꾸기 전 연구판과 구분할 수 있도록 새 경로에 재현하는 편이 좋습니다.

[최초 계획](docs/PLAN.ko.md) · [계획서 PDF](docs/Metal-Puzzle-Plan.ko.pdf) · [1주차 실측](docs/week1.json) · [생성 코드](metal_puzzle/) · [화면 코드](web/src/)
