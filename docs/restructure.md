# 참조 무결성 검사와 장 번호 변환

C안 장 재구성(`docs/renumber-map.json`)을 위한 도구다. 원고는 이 도구로 바꾸기 전까지 그대로이며,
무결성 검사는 지금 원고에도 매번 돈다. 번호 변환과 그 시험은 전환 때만 돈다.

## 무엇을 대상과 언급으로 보는가

`tools/refgraph.py`가 현재 판(`index`, `ch*`, `ap*`, `glossary`, `cheatsheet`, `references`)을 읽는다.
이전 판(`NN-*.html`)은 자기 번호를 쓰므로 읽지 않는다.

- **대상**: 장(h1의 `N장.`·`부록 X.`), 절(`<span class="sec">N.k</span>`), 상자 머리글
  (`<span class="head">정의 N.i …`, 성질·정리·예제·알고리즘·실습·연습 문제), 표·그림 캡션.
  형식 증명 자료(`details.formal-notes`) 안의 머리글은 대상이 아니라 언급이다.
- **언급**: 태그를 지운 본문과 `data-caption`의 `N장`, `N–M장`, `1 → 2 → 6장`, `N.k절`, `X.k절`,
  `정의 N.i`, `정의 2.2, 2.3`, `예제 3.5–3.7`, `부록 X`, 그리고 머리글이 `장`·`절`인 표 열의 맨 숫자
  (`7, 10`, `8.8`). 책 페이지로 가는 `href`도 언급이며, 링크 글자가 언급 하나이면 링크가 그 대상이나
  대상을 담은 절로 가는지도 본다.
- **외부 번호**: 다른 책·논문·명세·이전 판의 번호다. `이전 판 8장`, `Aho 외의 10.4절`, `Compilers 2판 10.3절`,
  `Hennessy·Patterson의 부록 C`, `… 2005, 2장`처럼 바로 앞의 말로 알아본다(문맥 규칙). 규칙이 놓치는 것과,
  번호가 바뀌는 장(8–11, 부록 B)·새 번호(12–15)와 겹치는 것은 `docs/renumber-exclusions.json`에
  (페이지, 태그를 지운 본문의 정확한 조각)으로 고정한다. 조각은 번호와 그 앞뒤 낱말 하나 정도로 짧게 둔다
  (`인코딩을 3–5장`, `2판 12.5절`). 본문을 고칠 때 조각이 깨지는 범위를 줄이기 위해서다. 출처는 `note`에 적는다.
  조각이 본문에 없거나 번호를 덮지 않으면 검사가 실패한다. 조각이 한 쪽 안에서 두 곳 이상에 나와도 실패한다.
  조각은 나오는 모든 곳의 번호를 외부로 만들므로, 짧은 조각이 같은 쪽에 새로 쓴 이 책의 번호까지 소리 없이
  외부로 덮을 수 있기 때문이다. 이때는 조각을 앞뒤 낱말로 늘려 쪽 안에서 한 곳만 가리키게 한다.
  `<cite data-loc>`의 쪽·절 표시는 속성이라 읽지도 바꾸지도 않는다.

## 검사

```sh
python3 course/tests/check_refs.py           # CI(Check textbook)에서 돈다
python3 tools/refgraph.py --stats            # 종류별 대상·언급 수
python3 tools/refgraph.py --list external    # 외부 번호와 그 이유
python3 tools/refgraph.py --list suspects    # 인용처럼 보이는 내부 언급(사람이 볼 것)
```

내부 언급이 대상으로 해석되지 않거나, 같은 번호의 대상이 둘이거나, 대상의 장 번호가 파일과 다르거나,
링크 글자와 링크 대상이 어긋나면 실패한다. `npm test`의 `tests/test_refgraph.py`도 같은 무결성 검사를 한다.
실패하면 `FAIL` 줄 뒤에 고치는 법(`HOW`)이 나온다. 자주 만나는 경우는 셋이다.

- `exclusion '…' matches no mention`: 그 문장은 `docs/renumber-exclusions.json`의 조각이다. 본문의 그 낱말을
  고쳤다면 조각도 같은 글자로 함께 고친다.
- `exclusion '…' matches 2 places on the page`: 조각이 그 쪽의 두 곳에 나온다. 새로 쓴 문장이 조각과 겹친 것이다.
  조각을 앞뒤 낱말로 늘려 원래의 한 곳에만 맞게 한다. 새 문장의 번호는 그대로 이 책의 번호로 검사된다.
- `no chapter 17` 같은 없는 번호: 다른 책의 번호라면 `저자 외의 N절`처럼 저자·판을 바로 앞에 쓰거나 제외 목록에
  조각을 더한다.

## 번호 대응 명세

`docs/renumber-map.json`의 `chapters`가 장마다 `slug`, `from`/`to` 파일, `old`/`new` 번호를 적는다.
`from`이 없는 항목(9·10·11장, 부록 B `apB-hexagon.html`)은 새 장 파일이며, 전환 커밋 위에서 처음부터
새 번호로 쓴다(아래 "통합 브랜치"). `labels`는 라벨 접두 대응(B.x → 8.x, 8.x → 12.x …)이고 `chapters`와
맞지 않으면 변환이 멈춘다. `parts`는 계획한 부 구성이다. `manual`은 스크립트가 하지 않는 단계다.
11.6절을 부록 B로 옮기는 일도 여기에 있다. 옛 URL·메모·판 이력을 잇는 별칭 표 `docs/page-aliases.json`의
(from, to)는 `chapters`의 개명과 같아야 하며, 두 파일이 함께 있으면 `tests/test_refgraph.py`가 확인한다.

## 변환

```sh
npm run restructure:check               # 시험 변환(REFS_CONVERT=1)과 dry-run 보고서(build/restructure-dry-run.md)
python3 tools/restructure.py --dry-run --report build/restructure-dry-run.md
python3 tools/restructure.py            # git mv + 제자리 치환. 검사가 하나라도 실패하면 쓰지 않는다
python3 course/tools/build_index.py     # cite-index.js 다시 만들기
```

변환은 네 가지를 한다. 개명할 파일을 `git mv`하고, 대상 라벨과 내부 언급의 번호를 바꾸고, 개명한 파일로
가는 `href`를 고치고, `course/assets/course.js`의 `CHAPTERS`(현재 판 무리)에서 파일명과 숫자 라벨을 바꾼다.
모든 번호의 위치를 원문에서 한 번에 찾고 원문 기준으로 바꾸므로 동시 치환이다.
"부록 B와 8장"은 "8장과 12장"이 되며, 새 8이 다시 12로 바뀌지 않는다. `부록 B`가 장이 되면 뒤의
조사(를→을, 와→과, 는→은, 가→이, 로→으로)를 맞추고 목록에 남긴다.

쓰기 전에 **전후 대응 검사**를 한다. 변환 전과 뒤의 그래프에서 대상은 종류·절 안 번호·id가 같아야 하고,
언급은 같은 장(slug)의 같은 대상을 가리켜야 하며, 외부 번호는 글자가 같아야 한다. 예를 들어 변환 전
`ch09-async.html`의 정의를 가리키던 "정의 9.4"는 변환 뒤 `ch13-async.html`의 같은 정의를 가리키는
"정의 13.4"여야 한다. `CHAPTERS`는 다른 도구처럼 `course/tools/chapters.py`로 읽고, 바꾼 글을 같은 읽기로
다시 읽어 원래 목록에서 명세의 파일명과 라벨만 바뀌었는지 본다. 원래 라벨이 명세의 `old`와 다르면 멈춘다.
적용하면 명세의 `state`가 `applied`로 바뀌고 다시 실행되지 않는다.

**suspects 기준.** 문맥 규칙이 모르는 형태의 인용("Aho 등의 10.4절")은 내부 언급으로 읽혀 조용히
바뀔 수 있다. 그래서 바로 앞에 영어 이름·판·책·논문·명세 같은 말이 있는 내부 언급(suspect)을
`docs/renumber-suspects.json`의 검토한 목록과 비교한다. 목록에 없는 새 suspect의 번호가 변환으로 바뀌면
dry-run과 적용이 모두 실패한다. 이 책의 번호인지 문맥을 보고 확인한 뒤 다음을 실행한다. 다른 책의
번호라면 저자·판을 앞에 쓰거나 제외 목록에 조각을 더한다.

```sh
python3 tools/restructure.py --update-suspects   # 확인한 뒤에만
```

이 비교와 시험 변환은 전환 때만 돈다(`npm run restructure:check`). 기본 `npm test`와 CI에는 넣지 않는다.
한 번만 할 변환의 조건을 모든 main 편집에 걸지 않기 위해서다.

외부 번호, 부 이름표와 "제N부", `CHAPTERS`의 부 이름·장 순서·새 장 항목, `index.html` 차례, 다리 문장,
"이 부록" 같은 상대 참조, 새 장을 사이에 넣게 되는 범위("2–9장", "2장부터 10장까지"), 읽기 경로,
앞 장을 가리키다 뒤 장을 가리키게 되는 참조, 11.6절과 A.2–A.3절을 옮길 때 다시 매길 대상, 책 밖 파일의
옛 파일명, 위젯 코드의 번호, `refs.js`의 장 언급(이 책인지 인용한 책인지 확인 필요)은 바꾸지 않고 보고서의
수작업 목록에 낸다.

## 통합 브랜치

**통합 브랜치 = main + 전환 커밋 + 그 위의 수작업·새 장 커밋**이다.

- **전환 커밋**은 이 스크립트의 출력이다. 손으로 고치지 않는다. main이 바뀔 때마다 최신 main에서 다시 만든다.
- **수작업 커밋**은 보고서의 수작업 목록(부 이름, 다리 문장, 범위, 11.6절 이동 …)을 고친다.
- **새 장**(`ch09-loops.html` 등)은 처음부터 새 번호 체계로 쓴다. 다른 장도 새 번호로 부른다(`8장`은
  `ch08-regions.html`, `정의 12.2`는 `ch12-tiles.html`).
- 한 트리에 옛 번호와 새 번호가 섞이지 않는다. 전환 전 트리(main)에 새 장 파일이 있으면 검사가 실패한다.
  전환 뒤 트리에서는 아직 쓰지 않은 새 장(예: `10장`)을 가리키는 언급을 경고로 둔다.
- main의 변경을 통합 브랜치에 merge하지 않는다. 언제나 전환 커밋을 다시 만들고 그 위에 나머지를 다시 얹는다.

브랜치 이름은 예로 `restructure/transition`(전환 커밋 하나)과 `restructure/integration`(그 위의 작업)을 쓴다.

### 전환 커밋 다시 만들기

```sh
old=$(git rev-parse restructure/transition)        # 지금의 전환 커밋을 기억한다
git fetch origin
git switch -C restructure/transition origin/main    # 최신 main에서 다시 시작한다
npm run restructure:check                           # 시험 변환과 suspects 비교. 실패하면 먼저 main을 고친다
python3 tools/restructure.py
python3 course/tools/build_index.py
python3 course/tests/check_refs.py                  # 문제 0
git add -A course docs
git commit -m "restructure: renumber chapters (C plan) on main $(git rev-parse --short origin/main)"
```

`restructure:check`가 suspects로 실패하면 main에 새로 들어온 인용을 확인한다. 다른 책의 번호라면 main에서
고치고, 이 책의 번호라면 main에서 `--update-suspects`로 기준을 갱신한 뒤 다시 시작한다. 전환 커밋에는
스크립트의 출력만 담는다.

### 새 장·수작업 커밋 다시 얹기(rebase)

옛 전환 커밋 위의 커밋만 새 전환 커밋 위로 옮긴다.

```sh
git rebase --onto restructure/transition "$old" restructure/integration
python3 course/tests/check_refs.py && npm test
```

충돌은 main과 수작업 커밋이 같은 줄을 고친 곳에서만 난다. 새 번호로 풀고 `git rebase --continue`한다.
같은 충돌이 되풀이되면 `git config rerere.enabled true`로 해결을 기억시킨다. cherry-pick으로 해도 결과는
같다(`git cherry-pick "$old"..<옛 integration>`). 다만 옛 integration의 위치를 따로 기억해야 하므로 rebase를 쓴다.

### 통합 브랜치의 검사

- `CHAPTERS`의 숫자 장이 1부터 이어져야 한다는 장 목록 시험은 전환 커밋만으로는 실패한다. 9–11장이 아직
  없기 때문이다. 첫 수작업 커밋에서 새 장 파일(제목과 h1만 있는 뼈대)과 `CHAPTERS` 항목을 함께 더하면
  통과한다. 보고서의 "course.js CHAPTERS" 목록이 더할 항목을 적는다.
- `npm run restructure:check`는 전환 전 트리(main)에서만 쓴다. 전환 커밋 위에서는 dry-run이
  "already applied"로 멈춘다. 통합 브랜치의 참조는 `check_refs.py`와 `npm test`가 본다.
