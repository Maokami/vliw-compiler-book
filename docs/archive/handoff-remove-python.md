# 인계: 교재에서 Python toy 내용 제거

> 2026-11-13 Codex 후속 작업 완료(로컬). [완료 보고](report-remove-python.md)에 수치 근거, 삽입 자리, 이전 판 현황, 전후 인용과 검사 결과를 기록했다. 아래는 중단 당시 인계 내용이며, main 병합·push·게시 여부는 완료 보고를 따른다.

2026-11-13 21:40경 중단한 작업이다. 이 브랜치(`wip/remove-python-toy`)의 커밋 하나가 지금까지의 수정이고, `main`은 손대지 않았다. 검사(`check_pages.py`, `npm run build`, `npm test`)는 **아직 돌리지 않았다.** 중단 시점에 편집 중이던 파일이 있을 수 있으니 8–10장은 처음부터 다시 읽고 확인한다.

## 목적

Python 패키지 `vliw_lab`("toy 프로젝트")은 폐기하고, 책을 장별로 형식화하는 Lean 4 저장소(`vliw-lean`, 정의·`Prop` 명세·실행 가능한 검사기·증명된 성질)로 대체한다. Lean 내용은 아직 준비되지 않았고 나중에 넣는다. 이 작업은 **제거만** 하며, 제거 뒤에도 교재가 그대로 읽혀야 한다. 숫자는 하나도 바꾸지 않고 새 주장을 만들지 않는다.

## 진행 상태

- 수정함(검토 필요): `course/ch01-ilp.html` – `ch07-registers.html`
- 수정 중이었음(다시 확인): `ch08-tiles.html`, `ch09-async.html`, `ch10-trust.html`
- 손대지 않음: `ch11-sota.html`, `index.html`, `cheatsheet.html`, `references.html`, `apC-regions.html`, 아래 4–6번 전부

## 제거·수정 대상 (현재 판)

1. "toy 구현" 코드 상자: `<details class="impl">` 안에 `<pre class="src" data-src="vliw_lab/...">`가 있는 것(뒤따르는 `<p class="src-more">` 포함). ISA 세부·심화·더 읽기 상자는 유지한다. 내용 전체가 Python 스크립트나 `python3 -m vliw_lab` 세션인 상자는 지우되, 주변 글이 그 결과에 기대면 결과를 계산으로 남긴다.
2. Python 구현을 설명하는 글: 각 장 "실제 구현" 절의 "toy 프로젝트" 소절, "toy의 `validate()`는 …" 류 문장, CLI 호출(`python3 -m vliw_lab …`, `axpy --n 8` 등), exit code, `REJECTED:` 메시지, `schedule.py` 같은 파일명, 위젯이 "Python 구현과 같은 결과"라는 문장. 개념이나 숫자가 함께 들어 있으면 책의 예제 기계 위의 계산으로 다시 쓴다.
3. 근거 태그 `<span class="ev ev-toy">toy</span>`: 숫자는 두고, 글이 계산을 보여 주면 `ev-calc`(계산)로 바꾸고 아니면 태그를 뺀다. **toy 실행만이 근거였던 숫자의 목록(쪽, 절 id, 숫자, 의미)을 만든다.** 나중에 Lean 검사를 인용할 자리다.
4. Python 전용 쪽 삭제: `course/14-lab.html`(부록 A), `course/apD-code.html`(부록 D)과 이를 가리키는 것 전부 — `course/assets/course.js`의 목차 항목, `index.html`의 차례와 "읽는 법", 장 안의 링크, `course/tests/check_pages.py`·`course/tools/*`·`tools/*`·테스트의 쪽 목록. `course/tools/embed_code.py`, `build_code_appendix.py`와 `pre.src` 전용 CSS도 다른 곳에서 쓰지 않으면 지운다. 부록 C는 글자까지 그대로 둔다.
5. `public/`의 Python 스냅샷(`vliw_lab/`, `tests/`, `exercises/`, `examples/`, `tools/`, `docs/`, `Makefile`, `pyproject.toml`, `README.md`, 스냅샷 전용이면 `index.html`)과 이를 배포·링크하는 빌드/테스트/README 문구. 지우기 전에 `tools/prepare_content.py`, `tools/build.mjs`가 `public/`을 어떻게 쓰는지 확인하고 사이트 빌드를 유지한다.
6. `index.html`, `cheatsheet.html`, `README.md`, `docs/authoring.md`, `AGENTS.md`, `course/CONTRACT.md`, `course/BOOKSTYLE.md`에서 Python toy를 교재의 동반 구현·근거로 소개하는 문장. Lean 저장소를 미리 약속하지 않는다. `docs/authoring.md`에만 "Python toy를 이 날짜에 제거했고 Lean 자료는 나중에 연결한다"는 짧은 문단을 넣는다.

유지: 위젯과 JS 엔진 전부, 이론·예제·그림·연습문제·풀이·인용, LLVM·GCC 등 공개 구현을 다루는 절.

이전 판(`course/01-why-vliw.html` – `13-research.html`)은 이번에 고치지 않는다. 파일별 Python 언급 수와, 현재 판에서 아직 링크되는지·빌드에 포함되는지만 보고한다.

## 끝내기 전 검사

```sh
python3 course/tests/check_pages.py
npm run build && npm test
node course/tests/test_core.js && node course/tests/test_accel.js
grep -n -i "vliw_lab\|vliw-lab\|python\|ev-toy\|14-lab\|apD-code" course/index.html course/ch*.html course/apC-regions.html course/cheatsheet.html course/references.html course/assets/course.js
```

마지막 grep에 남는 항목은 하나씩 설명한다(참고문헌의 Python 언급은 남을 수 있다). "toy 기계"(책의 예제 기계)는 남아도 되고 "toy 프로젝트/구현/실행"은 남으면 안 된다.

## 보고에 넣을 것

쪽별 제거·수정 내역(다시 쓴 문장은 전/후 인용), toy 실행만이 근거였던 숫자 목록, 장별로 코드 상자나 toy 소절을 지운 자리(쪽 + 절 id + 개념) — Lean 내용을 넣을 자리다.

## 주의

작업 중 `main`에 "Update Site source" 커밋이 들어오면서 커밋 전 수정이 되돌아간 적이 있다. 이 브랜치에서 작업하고, 끝나면 `main`에 합친 뒤 게시한다.
