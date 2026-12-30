# VLIW 컴파일러 교과서 서술 및 플랫폼 표준 (Style Guide v2)

이 문서는 《VLIW 컴파일러: 기계 모델에서 분기·루프·가속기까지》(`course/`)의 본문 집필·개정·도식·위젯·독자 UI·인쇄판 PDF에 공통 적용하는 공식 서술 표준이다. 기존 [`course/BOOKSTYLE.md`](../course/BOOKSTYLE.md)의 문체·용어·기호와 [`course/CONTRACT.md`](../course/CONTRACT.md)의 검증된 수치 계약을 100% 보존하면서, 3단계 내비게이션·핵심 수식 해부·증명/알고리즘 전략 안내·Diagrams v2 다크 모드 접근성을 체계화한다.

---

## 요약: 6대 핵심 원칙

| # | 원칙 | 핵심 요구사항 |
|---|---|---|
| 1 | **3단계 내비게이션 지도** | 책 첫 화면(계약 매트릭스 + 4대 읽기 경로 + PDF 배너) → 부별 로드맵·한 장 요약 → 장 첫머리 3줄 `.chapter-guide` + 4열 `.key-terms` |
| 2 | **6단 교과서 전개와 전략 명시** | 구체적 마찰·동기 → 시간표·계산 예시 → 정식 번호 `정의` → 대표 수식 해부(`.annotated-formula`) + `증명 전략`/`알고리즘 전략` → 단계별 `증명`/의사코드 → `흔한 오해와 함정`·`실제 구현`(고정 commit) |
| 3 | **고정 문체·용어·기호와 수치 불변성** | `한다체` 고정, `BOOKSTYLE.md` §§5–6 용어·기호 단일화, `CONTRACT.md` §4 검증 수치 임의 변경 금지 |
| 4 | **번호 체계 보존과 개념 대조표 의무화** | 장별 `정의 N.i` / `성질 N.i`(`정리 N.i`) / `예제 N.i` / `알고리즘 N.i` / `표 N.i` / `그림 N.i` 번호·ID 보존 + 모든 장에 개념 대조표 수록 |
| 5 | **Diagrams v2 & 위젯 다크 모드 접근성** | 인라인 SVG `.dv2` 시맨틱 토큰 사용, 라이트·다크(`html[data-textbook-dark]` / `:root[data-theme="dark"]`) 양쪽 명도 대비 `>= 4.5:1`, 모바일 `390px` 가로 넘침 `0px` |
| 6 | **TypeScript 단일 소스와 다중 검증 게이트** | `ts/**/*.ts`(`strict: true`) → 결정론적 번들(`node ts/build.ts --check`), `check_pages.py`, 엔진 단위 테스트, UI·PDF 검증 통과 |

---

## 원칙 1. 3단계 내비게이션 지도 (Three-Level Navigation)

### 1.1 레벨 1 · 첫 화면 (`course/index.html`)
- 머리말 도입 문단에서 대상 기계(DSP·임베디드 VLIW, EPIC, 가속기 VLIW 제어 코어)와 실행 예제의 확장을 바로 제시한다.
- **전권·부별 PDF 내려받기 배너**(`.pdf-banner`), **하드웨어–컴파일러 계약 대조표**(`#contract-matrix`), **4대 목적별 읽기 경로 카드**(`.reading-routes`)를 제공해 독자가 자신의 목적(일반 VLIW / AI 가속기 / 아키텍처 검토 / Hexagon 패킷 실습)에 맞는 경로를 즉시 고를 수 있게 한다.

### 1.2 레벨 2 · 부별 차례와 한 장 요약 (`course/index.html#toc`, `cheatsheet.html`, `glossary.html`)
- 5개 부(제1부 기계, 제2부 블록과 루프, 제3부 일반 VLIW 확장, 제4부 가속기, 제5부 신뢰와 현재)와 부록 A·B의 선후 관계를 명시한다.
- 특히 12–13장이 1–7장만 전제한다는 분기 규칙을 첫 화면과 12장 첫머리 양쪽에 안내한다.

### 1.3 레벨 3 · 장 첫머리 3줄 안내 카드 (`.chapter-guide`)와 새 용어·기호 표 (`.key-terms`)
모든 본편 장(`ch01`–`ch15`)과 부록(`apA`, `apB`)의 `<h1>` 직후에 3줄 `<aside class="chapter-guide" aria-label="이 장의 안내">`를 두고, 핵심 질문(`.crux`) 바로 아래(첫 `<h2>` 직전)에 4열 `<aside class="key-terms" aria-label="이 장의 새 용어와 기호">`를 배치한다.

**`.chapter-guide` 표준 형식 (라벨 고정)**:
```html
<aside class="chapter-guide" aria-label="이 장의 안내">
  <p><strong>이 장에서.</strong> [부 위치·핵심 주제와 이 장이 해결하는 스케줄링/계약 문제 1–2문장]</p>
  <p><strong>선수 지식.</strong> [앞 장에서 가져오는 필수 정의·기호·식 링크 1–2문장]</p>
  <p><strong>이어지는 내용.</strong> [이 장이 세우는 핵심 계약·인터랙티브 위젯/검증 도구와 다음 장 연결 1–2문장]</p>
</aside>
```
> **주의**: 세 줄의 첫 `<strong>` 라벨은 반드시 `이 장에서.`, `선수 지식.`, `이어지는 내용.`으로 유지한다(`tests/test_v051_ui_adapter.py` 및 `tests/pages-v051-ui.mjs` 회귀 계약). 둘째 줄에 선수 개념·기호를, 셋째 줄에 핵심 계약·실습 도구와 다음 장 다리를 함께 담는다.

**`.key-terms` 4열 표준 형식 (`용어 | 기호 | 뜻 | 첫 등장`)**:
```html
<aside class="key-terms" aria-label="이 장의 새 용어와 기호">
  <div class="key-terms-head">
    <span class="key-terms-title">이 장의 새 용어와 기호</span>
  </div>
  <table class="key-terms-table">
    <thead>
      <tr><th>용어</th><th>기호</th><th>뜻</th><th>첫 등장</th></tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>예약표 (reservation table)</strong></td>
        <td><code>ρ<sub>v</sub>(r, k)</code></td>
        <td>연산 <code>v</code>가 발행 <code>k</code> cycle 뒤에 자원 <code>r</code>을 쓰는 양.</td>
        <td><a href="#reservation">정의 2.5</a></td>
      </tr>
    </tbody>
  </table>
</aside>
```
- 기호가 없는 개념은 기호 열에 `—`를 적는다.
- `첫 등장` 열은 반드시 같은 장 안의 유효한 `#id` 앵커로 연결해 `python3 course/tests/check_pages.py`가 검증하게 한다.

---

## 원칙 2. 6단 교과서 전개와 수식·증명·알고리즘 해설

독자가 기호의 벽에 부딪히거나 증명·알고리즘의 핵심 아이디어를 추측하지 않도록 각 장과 핵심 절은 다음 6단 흐름을 따른다.

1. **구체적 마찰과 동기 (Motivation)**:
   - 추상적 중요성 선언 대신 예상과 어긋나는 시간표, 자원 충돌, 덮어쓰인 레지스터 값, 지연 흔들림 같은 구체적 실패·마찰로 시작한다.
2. **직관과 구체적 계산 예시 (Concrete Trace & Table)**:
   - 일반 정의를 세우기 전에 실행 예제(`y[i] = 3·x[i] + 7`, 조건 루프, 내적, 4단계 타일 파이프라인) 위에서 손으로 검산할 수 있는 숫자 시간표를 먼저 보인다.
3. **정식 번호 정의 (`.def`)**:
   - `<div class="def"><span class="head">정의 N.i (용어, English)</span>…</div>`로 한 문장씩 정확하게 정의한다. 사용하는 모든 기호의 정의역·공역(`ℕ₀` 등)을 밝힌다.
4. **핵심 수식 번호 해부 (`.annotated-formula`)**:
   - 장마다 가장 중요한 하한식·합법성 부등식·상태 전이식을 하나 이상 골라 `<figure class="annotated-formula">`로 각 항의 물리적·컴파일러적 의미를 `①`, `②`, `③`, `④` 배지로 분해한다.
   ```html
   <figure class="annotated-formula" aria-label="핵심 수식 해부">
     <div class="af-title">핵심 식 해부 · Modulo 스케줄의 주기 의존 조건과 최소 시작 간격</div>
     <div class="af-math"><code>s(v) − s(u) ≥ ℓ(u, v) − d(u, v) · II,   MII = max(ResMII, RecMII)</code></div>
     <ol class="af-callouts">
       <li><span class="af-badge">①</span><div><strong>단일 반복 내 상대 시각 차이 <code>s(v) − s(u)</code></strong> — kernel 한 주기 안에서 생산자 <code>u</code>와 소비자 <code>v</code>의 발행 시각 차이다.</div></li>
       <li><span class="af-badge">②</span><div><strong>반복 거리 보정 <code>d(u, v) · II</code></strong> — <code>d ≥ 1</code>인 반복 간 의존은 소비자가 <code>d</code>번 뒤 반복에 속하므로 <code>d · II</code> cycle만큼 여유가 더해진다.</div></li>
       <li><span class="af-badge">③</span><div><strong>자원 하한 <code>ResMII</code>와 순환 하한 <code>RecMII</code></strong> — 자원 총수요/용량의 올림과 의존 순환의 지연 합/거리 합 올림 중 큰 값이 <code>II</code>의 절대 하한이 된다.</div></li>
     </ol>
   </figure>
   ```
5. **증명 전략 (`.proof-strategy`) 및 알고리즘 전략 (`.algo-strategy`) 명시**:
   - 모든 `.prop` 상자의 `<p class="proof">` 바로 앞에 1–2문장의 `<p class="proof-strategy"><strong>증명 전략.</strong> …</p>`를 두어 어떤 불변식·귀류·집계(counting)로 하한이나 건전성을 보이는지 먼저 밝힌다.
   - 모든 `.algo` 상자의 의사코드 `<pre>` 바로 앞에 1–2문장의 `<p class="algo-strategy"><strong>알고리즘 전략.</strong> …</p>`를 두어 탐색 순서, 유지하는 상태 불변식, 종료·복잡도의 핵심 근거를 먼저 설명한다.
6. **실제 구현 (`N.k 실제 구현`) 및 흔한 오해와 함정 (`ol.pitfalls`)**:
   - 공개 컴파일러의 고정 commit 링크·파일·함수 이름과 교과서 모델과의 차이를 대조하고, `ol.pitfalls`에서 반례·숫자 계산으로 흔한 오해를 교정한다.

---

## 원칙 3. 문체·용어·기호 및 검증 수치 계약 (`BOOKSTYLE.md` · `CONTRACT.md`)

1. **문체 (`한다체`)**:
   - 본문 설명·정의·증명·요약·장 노트는 모두 `한다체`(`…이다`, `…한다`)로 쓴다. 실습·연습 지시에만 `…하라`/`…해 보라`를 쓴다.
   - 금지 표현: 수사 질문 연쇄(`.crux` 상자 하나만 허용), `"단순한 X가 아니다"` 류 상투적 대조문, 근거 없는 장식 형용사(`강력한`, `우아한`, `본질적인`), 여정·마법 비유, 이모지, 레거시 `ev-*` 배지.
2. **고정 용어와 기호**:
   - `연산(operation)` vs `명령어(instruction) = bundle/packet` vs `slot` 구분을 엄격히 지킨다.
   - 레지스터는 `소스 레지스터(src)` / `타깃 레지스터(dst)`로 쓰고 분기 목적지·전송 목적지와 구분한다.
   - 사건인 `발행(issue)`·`기록(writeback)`과 시간 간격인 `지연(latency)`·`점유(occupancy)`·`extent ε(v)`를 혼동하지 않는다.
   - 기호 충돌 방지 규칙(`BOOKSTYLE.md` §6: 8장 `κ, K` vs 10장 클러스터 `κ, K`, 9장 반복 수 `N₁, N₂`, 누산기 `acc`·`sum`, 검사 연산 `Ck` 등)을 철저히 지킨다.
3. **검증된 실행 예제 수치 보존**:
   - `CONTRACT.md` §4에 등재된 모든 수치(`N=8` 순차 `56` / 겹침 `14`, 공유 bank `N=12` `24`, MUL 점유 3 `28`, 수명 계약 `9 / 6 / 3`, greedy-trap `6 / 8 / 7`, 타일 6개 `45 / 49 / 70`, jitter 고정 표본 `64` / 난수 seed 7 `58`, admission 깊이 1 `교착` / 깊이 2 `3`, 8–11장 모든 표 수치, 부록 A·B 수치)는 엔진 테스트와 일치하는 검증된 값이다. 절대 임의로 수정하지 않는다.

---

## 원칙 4. 번호 체계 보존과 개념 대조표 의무화

1. **기존 번호와 앵커 보존**:
   - 각 장의 `정의 N.i`, `성질 N.i`(6장의 `정리 6.1, 6.2` 포함), `예제 N.i`, `알고리즘 N.i`, `실습 N.i`, `연습 문제 N.i` 번호와 기존 `id` 속성, `data-moved-to` 포워딩 앵커를 모두 보존한다.
2. **개념 대조표 의무화**:
   - 모든 장은 숫자 시간표(`table.sched`) 외에 독자가 혼동하기 쉬운 설계 축이나 계약을 비교하는 **개념 대조표**(`<div class="tbl-wrap"><table>…</table></div>`)를 본문에 최소 하나 이상 포함한다.
   - `tools/build_pages.py`와 `tools/pages/polish.py`가 본문 표에 `tabular` 클래스와 `.table-scroll` 래퍼를 자동 부여하며, 위젯 내부 표(`.widget table`)는 건드리지 않는다.

---

## 원칙 5. Diagrams v2 (`.dv2`) 및 다크 모드·모바일 접근성

1. **시맨틱 CSS 토큰 기반 인라인 SVG (`figure.diagram.dv2`)**:
   - 외부 이미지나 외부 폰트·CDN을 쓰지 않고 오프라인에서도 열리는 인라인 `<svg viewBox="...">`로 작성한다.
   - 모든 `<svg>`에 `role="img"`와 `aria-label`(또는 `<title>` + `aria-labelledby`)을 부여하고, 최소 글자 크기는 `12px` 이상으로 유지한다.
   - 하드코딩된 밝은 배경 전용 글자색(`#111`, `#333`, `#000` 등)이나 어두운 모드에서 묻히는 채우기 색을 쓰지 않고 `var(--ink)`, `var(--ink-2)`, `var(--surface)`, `var(--surface-2)`, `var(--line-2)`, `var(--def-bg)`, `var(--key-bg)`, `var(--try-bg)`, `var(--warn-bg)` 및 연산 팔레트(`var(--c-ld)`, `var(--c-mul)`, `var(--c-add)`, `var(--c-st)`)를 사용한다. 연산 막대(`--c-*`) 위의 흰 글자/진한 글자는 라이트·다크 양쪽에서 `>= 4.5:1` 대비를 만족하는 토큰(`var(--op-ink)`)을 사용한다.
2. **OS 독립 3모드 테마 (`시스템` / `라이트` / `다크`)**:
   - `html[data-textbook-dark]`와 `:root[data-theme="dark"]`가 본문, 수식 상자, 표, `.key-terms`, `.annotated-formula`, `.dv2` SVG, 인터랙티브 위젯(`w-core`, `w-accel`, `w-reservation`), 질문·정정 모달에 일관되게 적용되어야 한다.
   - 모바일 `390×844`와 데스크톱 `1280×900` 양쪽에서 문서 가로 넘침(`scrollWidth - clientWidth`)이 `0px`이어야 한다.

---

## 원칙 6. TypeScript 플랫폼 및 출판 검증 체크리스트

원고나 플랫폼 코드를 수정한 뒤에는 커밋 전에 아래 검사를 모두 통과해야 한다.

- [ ] `tsc --noEmit`: 모든 `ts/**/*.ts` 파일의 엄격한 타입 검사(`strict: true`) 통과
- [ ] `node ts/build.ts --check`: TypeScript 소스와 생성된 `.js`/`.mjs` 번들의 결정론적 일치 확인
- [ ] `python3 course/tests/check_pages.py` 및 `python3 course/tests/check_refs.py`: 전 장 HTML 태그 균형, `h2[id]`, 내부 링크·앵커, 위젯 등록, 참고문헌 인용 키 무결성 통과
- [ ] `node course/tests/test_core.js` 및 `node course/tests/test_accel.js`: 1–13장 실행 예제·위젯 엔진 수치 전수 검증 통과
- [ ] `npm run build` 및 `npm run build:pages`: Worker 번들과 GitHub Pages 정적 사이트(`build/pages` + 검색·상호참조·용어 색인 JSON) 빌드 통과
- [ ] `npm test`: Node 테스트(`tests/*.test.mjs`) 및 Python 단위 테스트(`tests/test_*.py`, `test_v051_ui_adapter.py`, `test_print_book.py` 포함) 전수 통과
- [ ] `python3 .github/check_template_drift.py --strict`: 템플릿 관리 파일 및 `template-overrides.json` 무결성 통과
