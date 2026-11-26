# VLIW 컴파일러 교재(course/) 작성 계약

이 파일은 `course/` HTML 교재를 쓰는 모든 작성자(사람·agent)가 따르는 단일 계약이다. `course/`는 예제 기계의 계산과 브라우저 위젯으로 **설명을 충분히 펼치고 직접 조작할 수 있게 만든 교재**다. 현재 판(`ch*.html`)의 구성·문체는 `BOOKSTYLE.md`를 우선한다. 이전 판(`01-…13-*.html`)은 참고용으로 보존하며, 삭제된 구현 다운로드와 실습 부록에 대한 링크는 유효하지 않다.

## 1. 독자와 중심 질문

- 독자: SSA·IR·pass·list scheduling 정도를 아는 컴파일러 개발자. VLIW 경험은 없다. DMA·벡터·텐서 엔진을 함께 가진 가속기의 VLIW 코어를 검토하거나 그 컴파일러를 만들어야 한다.
- 중심 질문: **어떤 시간·자원 계약이 있어야 컴파일러가 병렬 실행을 안전하게, 그리고 빠르게 구성할 수 있는가?**
- 도달 능력: 하한(MII, II_tile) 계산, 스케줄·수명·버퍼 검사, 실패 원인 진단, 공개 compiler source와 연구의 전제 비교, 아키텍처 기능을 측정 가능한 가설로 바꾸기.
- 범위 밖: production LLVM backend 작성, 특정 회사 ISA 명세, RTL·실리콘 검증.

## 2. 글쓰기 규칙 (write-rigorous-korean-tech 요약)

- 각 장은 **구체적인 마찰**(예상과 다른 숫자, 실패하는 스케줄)에서 시작한다. 거대한 중요성 선언, 긴 로드맵 금지.
- 이름은 반복 구조가 보인 뒤 붙인다. 정의는 사용보다 먼저.
- 한 문장에 생각 하나. 문단 하나에 논리적 일 하나(정의/관찰/계산/반례/전환/함의).
- 전문 용어 첫 등장: `한국어(English)` 표기 고정, 이후 동의어로 바꾸지 않는다(§3 용어표).
- 수식·주장 가까이에 계산, trace, 표, 반례 중 하나를 둔다.
- 이전 판의 근거 태그(현재 교과서판은 `BOOKSTYLE.md`에 따라 본문 계산·출처로 설명한다): `<span class="ev ev-def">정의</span>`, `ev-calc`(계산), `ev-paper`(논문 보고), `ev-src`(소스 확인), `ev-interp`(해석). 모든 문장에 붙이지 말고, 숫자·성능·구현 주장에 붙인다.
- 금지: 자동 대조문 반복("A는 단순한 X가 아니다"), 근거 없는 `강력한/우아한/본질적인`, 수사 질문 연쇄, 절마다 "정리하면", 가짜 경험담, 여정 비유, 이모지.
- 예측 여백: 이름·답을 주기 전에 `<details class="predict">`로 독자가 먼저 계산하게 한다. 장마다 2~4개.
- 결론은 소제목 재나열 금지. 처음 질문을 이제 어떻게 다르게 보는지.
- 현재 교과서판의 문체·구성과 용어는 `BOOKSTYLE.md`를 따른다. 한다체로 쓰며, 아래 이전 판 목록은 이력 자료다.

## 3. 용어표 (고정)

| 표기 | 뜻 (이 교재의 계약) |
|---|---|
| 발행(issue) | 명령이 실행 유닛에 들어가는 cycle |
| 소스 레지스터(src) / 타깃 레지스터(dst) | 값을 읽는 레지스터 / 결과를 쓰는 레지스터. src/dst는 source/destination의 약자 |
| 기록(writeback) | 결과를 타깃 레지스터나 메모리에 쓰는 사건. 발행과 기록은 사건이며 지연과 구분 |
| 결과 지연(latency) | 발행부터 결과를 읽을 수 있다고 보장하는 첫 cycle까지의 간격. 예제 EQ 기계에서는 그 cycle에 기록 |
| 점유(occupancy) | 자원(포트, 유닛, bank)을 붙잡는 cycle 구간. latency와 별개 |
| 예약표(reservation table) | op가 issue 기준 어느 offset에 어떤 자원을 쓰는지의 표 |
| 묶음(bundle) / packet | 같은 cycle에 함께 발행되는 operation 묶음. slot은 bundle 안의 칸 |
| 시작 간격(initiation interval, II) | 반복(또는 타일)을 새로 시작하는 간격 |
| MII, ResMII, RecMII | II 하한, 자원 하한, 반복 간 의존 하한 |
| extent | 결과 latency와 마지막 자원 점유 종료 중 큰 값 |
| 의존성(dependence) RAW/WAR/WAW | 정의대로. 메모리 의존성은 별도 |
| 값의 수명(live range / lifetime) | 값이 저장 공간을 차지해야 하는 구간 |
| EQ 모델 / LEQ 모델 | 결과가 정확히 latency에 기록됨(EQ) / latency 이하 아무 때나 기록될 수 있음(LEQ). HPL-PD 계열 용어 |
| 단일 대입 / 다중 대입(single / multiple assignment) | 쓰기가 pending인 register를 그 사이 읽거나 쓰지 않음 / 그 사이를 재사용함(EQ 전제, interrupt 안전하지 않음). TI SPRU733 §5.6.1 용법 |
| 노출 파이프라인(exposed pipeline) / interlock | 하드웨어가 hazard를 검사하지 않음 / 하드웨어가 stall로 hazard를 막음 |
| 완료 토큰(completion token) / flag | 어떤 작업의 완료(와 그 결과의 가시성)를 알리는 신호. 이 교재에서 token=모델 용어, flag=하드웨어 신호 |
| 데이터 준비 의존(data-ready edge) / 버퍼 재사용 의존(buffer-reuse edge) | L(k)→T(k) 류 / T(k)→L(k+B) 류 |
| 진행성(progress) / 안전성(safety) | 언젠가 끝남 / 잘못된 값을 읽거나 덮어쓰지 않음 |
| 정적 블록(static block) | 블록 시작 시각 T_B만 동적으로 정해지고, 내부 op는 T_B+δ(op)에 발행되는 단위 |

## 4. 실행 예제와 수치의 근거

예제 기계: issue width 4, slot LD/MUL/ADD/ST 각 1, latency load 2, mul 3, add 1, store 1, copy 1(ADD 사용). bank x→bank0, y→bank1(shared면 둘 다 bank0, 각 1포트). cycle t에 **완료를 먼저 기록한 뒤 새 명령이 입력을 읽는다**(write-before-read). 같은 packet 안 forwarding 없음.

8장 기계(`regionMachine`): 위 예제 기계에 BR slot 하나를 더하고 issue width 5. 비교(cmp)는 ADD slot, 지연 1. 분기는 발행 cycle에 조건을 읽고 다음 cycle부터 목적지 블록을 실행한다(delay slot 없음). 기록은 EQ. 루프 종료 검사와 back-edge 분기는 세지 않는다. 경로별 수치는 `regionPaths`가 입력 x[0] = 5(B1 쪽)와 −2(B2 쪽)로 참조 실행과 시간표 실행을 모두 돌려 관찰 결과를 비교한 값이다. 예제 레지스터는 load `val`, 곱셈·덧셈 `res`, 이름 바꾸기·promotion의 새 레지스터 `prod`(곱셈)·`sum`(덧셈)이고 Out = {k, a, b}다. 시간표 실행기는 같은 cycle·같은 위치의 두 쓰기(술어가 있든 없든)와, 쓴 적 없는 술어·분기 조건을 읽는 일을 진단으로 남기고 다름으로 판정한다. 술어를 쓸 때 읽는 모드에서 술어는 그 cycle의 술어 없는 쓰기와, 같은 cycle에 그 술어 레지스터로 가는 술어 쓰기가 적용된 뒤에 읽는다(정의 2.3).

10장 기계(`clusterMachine`): 예제 기계를 두 벌 둔 두 클러스터 기계. 클러스터 0·1마다 LD·MUL·ADD·ST(자원 이름 LD0 … ST1, 용량 1)와 레지스터 파일을 두고, 공유 자원은 issue 8과 bank0(x)·bank1(y)(포트 1, 실행 클러스터와 무관), 방향마다 경로 X0>1·X1>0(용량 1, 용량 0은 받지 않는다. 정의 10.1은 모든 쌍을 직접 잇는다)이다. 연산 종류 `load.k` 등은 예제 기계와 지연·예약표가 같고, load·store는 `memory: true`라 bank를 쓴다. 이동 연산 `copy.a>b`는 경로와 issue만 쓰고 지연 1이다. 경로 읽기는 소비자의 발행 cycle에 경로를 쓰고 edge 지연에 `pathLat`(기본 0)을 더하며 연산당 하나(`perOp` 1)이고, 한 연산이 클러스터 a에서 경로로 읽는 수는 X a>b의 용량 이하다(이동 연산은 세지 않는다). `clusterOperands`가 두 한도를 검사한다. 루프 밖의 값은 두 레지스터 파일에 모두 있다. 배정된 그래프는 `assignLoop`(이동 연산은 값과 목적지 클러스터마다 하나, 이름 `cp(u)`), II는 `clusterModulo`(6장 `moduloSchedule`과 같은 탐색 순서, 같은 첫 답에 가장 긴 경로 창·남은 연산의 자원 검사·시간 이동 대칭으로 해 없는 가지만 자른다. (P)를 어기면 status `operand_violation`), 검사는 `clusterLegal`((D_II), (R_II), 피연산자 위치)이다. 합친 기계(`mergedMachine`)는 유닛 용량 2, issue 8, bank 1이다. 펼친 둘째 원소의 연산은 프라임(L′, A′ 등)으로 적는다. 엔진의 bank 부착은 연산 이름 대신 예약표의 `memory` 표시로 일반화했고, 표시가 없는 기존 연산은 예전 규칙(이름이 load·store)을 따르므로 1–9장의 수치는 바뀌지 않는다(`test_core.js`의 대조 시험).

다음은 본문에서 유지하는 예제 조건과 수치다. 계산·시간표·위젯 검사는 각 장과 `course/tests/`에 있다. 탐색 node 수와 이전 지연 표본은 특정 탐색 순서·입력에 대한 기록이며 일반 하한이나 성능 보장이 아니다. Python 교차 검증은 더 이상 실행하지 않는다. 제거 전 수치의 출처와 현재 검증 범위는 `docs/report-remove-python.md`에 기록한다.

| 예제 조건 | 결과 |
|---|---|
| 상수 곱-덧셈 N=8, list | makespan 14, 반복 i는 L=i, M=i+2, A=i+5, S=i+6. y=[10,13,…,31]. 발행 계약의 register pressure 9 |
| 상수 곱-덧셈 N=8, 순차 | 56 |
| 상수 곱-덧셈 N=12, 같은 bank | 24 (load 12개가 먼저 bank0을 차지, store가 뒤로 밀림), pressure 14 |
| 상수 곱-덧셈 N=8, MUL 점유 3 | 28 |
| 상수 곱-덧셈, 레지스터 8, 발행 계약 | 거부: cycle 6에서 9개 필요 |
| 상수 곱-덧셈 modulo | II=1, s={L:0,M:2,A:5,S:6}, ResMII 1, RecMII 0, nodes 4, rate_optimal |
| 상수 곱-덧셈 modulo, 같은 bank | II=2, s={L:0,M:2,A:5,S:7}, ResMII 2 |
| R→R 지연 3, 반복 거리 1 | II=3, RecMII 3 |
| 상수 곱-덧셈 modulo, MUL 점유 3 | II=3, ResMII 3 |
| 상수 곱-덧셈 modulo, stage 개수 상한 4 | II=2, rate_optimal=false (window = 4·II−1 = 3 < 6, II=1에서 불가능) |
| 상수 곱-덧셈 modulo, II 상한 1·stage 개수 상한 2 | no_solution_in_window |
| greedy-trap, list | 8: {n0}{n2}{n1,n3}{n5}{n4}{s0}{s2}{s1}. y=[4,2,2] |
| greedy-trap, 정확 탐색 | 7, optimal, lower=7 upper=7 nodes=31: {n2}{n0,n3}{n1,n5}{n4}{s0}{s2}{s1} |
| greedy-trap, 탐색 예산 0 | budget_exhausted lower=6 upper=8, incumbent 8 |
| 타일 6개, DMA 분리·버퍼 2 | 45. tensor 시작 4,10,16,22,28,34 |
| 타일 6개, DMA 공유·버퍼 2 | 49. L2 [10,14)가 DMA를 먼저 차지 → S0 [14,17) → T2 [17,23) |
| 타일 6개, DMA 분리·버퍼 1 | 70 |
| 타일 6개, DMA 분리·버퍼 3 | 45 |
| 버퍼 재사용 의존 제거 | T0의 읽기와 L2의 쓰기가 x0에서 겹침 |
| 정적 계획, 표 13.1의 지연 표본 | L0 완료 9, T0 시작 4로 완료 순서 위반 |
| 완료 토큰 실행, 표 13.1의 지연 표본(이전 판의 seed 7 기록) | 64. 위젯의 표 13.1 고정 표본(`data-sample="table9-1"`)으로 재현된다. 위젯 난수 모드의 seed 7은 58 |
| admission 큐 깊이 1 | cycle 0 교착 (A0 waits B0; producer blocked at A1) |
| admission 큐 깊이 2 | 3에 완료 |
| admission 큐 깊이 1, producer-first | 순서 B0,A0,A1 → 3에 완료 |
| 8장 조건 루프, 블록 단위(profile 90 : 10) | B0 {ld, k}@0, cmp@2, br@3. 블록 길이 4·3·1·1. 경로 B0→B1→B3 8, B0→B2→B3 6, T̄ 7.8. 같은 코드에 실행 profile 50 : 50이면 7.0, 10 : 90이면 6.2. 연산 7 |
| 8장 trace 선택(알고리즘 8.1) | succ*는 exit edge도 후보로 본다(A→exit 90, A→B 10이면 (A), (B)). (B0, B1, B3), (B2). 뒤집힌 profile(10 : 90)에서 (B0, B2, B3), (B1). 50 : 50에서는 동점을 앞선 블록이 가져가 (B0, B1, B3), (B2). 연습문제 4의 그래프: θ = 0이면 (X, E), (A, B), (C), θ = 0.7이면 (X, E), (A), (B), (C) |
| 8장 tail duplication(알고리즘 8.2) | trace (B0, B1, B3)에서 B3 복사, Δ = 1. f(B2, B3′) = 10, f(B3) = 90. Δmax = 0이면 복사 없이 trace (B0, B1) |
| 8장 tail duplication, 꼬리 부분 안에서 나가는 측면 입구 | trace (A, B, C, D), 측면 입구 (X, B) 30·(B, D) 20, f(A, B) 70, f(B, C) 80: X→B′ 30, B→D′ 14, B→C 56, C→D 56, D→exit 56, B′→D′ 6, B′→C′ 24, C′→D′ 24, D′→exit 44. 모든 블록에서 들어온 빈도 = 나간 빈도 |
| 8장 superblock, 이름 그대로 | ld 0, k 0, mul 2(br 3 위로 투기), cmp 2, br 3, st 5. B0→B2→B3에서 cycle 5에 res로 두 결과(mul, add), y[i] 정의되지 않음 |
| 8장 superblock, 이름 바꾸기 | mul → prod. 출구 블록 B2+B3′: add 4, st′ 5. 두 경로 6, T̄ 6.0(실행 profile을 뒤집어도 6.0), 연산 8 |
| 8장 superblock, MUL 지연 2, 이름 그대로 | st 4. 경로 5·6, 충돌 없음 |
| 8장 뒤집힌 profile로 고른 superblock (B0, B2, B3) | B0→B1→B3 8, B0→B2→B3 5 |
| 8장 if-conversion, 술어를 발행 때 읽음 | cmp 2, mul·add 3, st 6. 두 경로 7, 연산 6 |
| 8장 if-conversion, 술어를 쓸 때 읽음 | 술어 edge cmp→mul 지연 −2. mul 2, add 3, st 5. 두 경로 6 |
| 8장 predicate promotion | mul 2(→ prod), cmp 2, add 3(→ sum), (!p) st 4(sum), (p) st 5(prod). 두 경로 6, 연산 7 |
| 8장 성질 8.5, 중첩 영역 | B0 {val = x[i]; p = val > 0; br !p → B3}, B1 {q = a > 0; br !q → B3}, B2 {y[i] = b}, B3 {}. if-conversion: ld 0, p 2, (p) q 3, (q) st 4. 술어 생성 연산 (p) q가 거짓일 때 거짓을 쓰면 다섯 입력(x, a, 처음 q) = (5, 5, 없음), (5, −1, 없음), (−2, 5, 없음), (−2, 5, 1), (5, −1, 1) 모두 참조와 같음. 무효화되면 (−2, 5, 1)에서 y[0] = 7(참조 0), (−2, 5, 없음)에서 cycle 4의 store가 쓴 적 없는 q를 읽음. 술어를 쓸 때 읽으면 (p) q → (q) st 지연 0이라 ld 0, p 2, (p) q 3, (q) st 3이고, 둘이 cycle 4에 함께 기록되어도 store가 새 q를 읽어 다섯 입력 모두 같음 |
| 8장 if-conversion한 본체의 modulo | ADD 수요 3(k, cmp, add) → ResMII 3, RecMII 1, II 3. hardware loop로 k를 없애면 ResMII 2, II 2. promotion 판(ADD 3, ST 2) 3, k를 없애면 2. hardware loop 판 II 2의 시간표 L 0, P 2, M 3, A 3, S 6에서 덧셈 결과의 EQ 수명 [4, 7) = 3 > II라 MVE 2. II 3 판은 MVE 1. promotion 판은 술어 P의 EQ 수명이 II 3(K 0, L 0, P 2, M 2, A 4, Sp 5, Sn 6)에서 [3, 7) = 4, hardware loop 판 II 2(L 0, P 2, M 2, A 3, Sp 5, Sn 4)에서 [3, 6) = 3이라 둘 다 MVE 2 |
| 8장 hyperblock 블록 선택(선택 읽기) | 주 경로 (B0, B1, B3): f 90, 연산 6. B2: f 10, 연산 1. BSV(B2) = K · (10/1) · (6/90) = 2K/3 |
| 8장 장 끝 연습문제 8(선택 읽기) | 12장 작업 시간 L 4, T 6, V 2, S 3(`engine-accel.js`의 NOMINAL)에서 경로 T의 DMA 4 + 3 = 7, 경로 V의 DMA 4 + 4 + 3 = 11, TENSOR 6, VECTOR 2 |
| 9장 may-alias 상수 곱-덧셈(예제 4.5·9.1) | S → L ⟨1, 1⟩: ResMII 1, RecMII 7, II 7, s = {L 0, M 2, A 5, S 6}, len 7, T(8) = 7·7 + 7 = 56. edge 없으면 II 1, T(8) 14. dst = src + 1에서 II 1 판은 L₁이 cycle 1에 읽고 S₀가 cycle 6에 발행, 7에 쓰므로 틀림. II 7 판은 L₁과 S₀의 쓰기가 모두 cycle 7(쓰기 먼저). 곱셈 지연 4이면 RecMII 8, II 8, s = {L 0, M 2, A 6, S 7}, T(8) 64 |
| 9장 겹침 거리 g = dst − src(표 9.1) | S → L ⟨1, g⟩, g = 1..8: II 7, 4, 3, 2, 2, 2, 1, 1. T(8) 56, 35, 28, 21, 21, 21, 14, 14. II 1 스케줄은 ⟨1, 7⟩을 지키고 ⟨1, 6⟩은 어긴다 |
| 9장 versioning(예제 9.2, 8장 기계) | 검사 g, t(ADD), p(cmp), br: 루프 첫 명령어 cycle 4. φ₇ = (g ≤ 0 ∨ g ≥ 7). N = 8, g = −3..9: φ₇ 참 18, 거짓 60, 모두 순차와 같은 메모리. edge 없는 판만 쓰면 g = 1..6에서 틀림. φ₄에 ⟨1, 4⟩로 다시 스케줄한 빠른 판: II 2, g = 5에서 4 + 21 = 25. φ₄에 II 1 판을 쓰면 g = 4, 5, 6 틀림, 7 맞음 |
| 9장 데이터 투기(예제 9.3, 8장 기계 + chk) | Ck: BR slot, 지연 1. L → Ck ⟨0, 0⟩, S → Ck ⟨1, 1⟩, Ck → S ⟨1, 0⟩: ResMII 1, RecMII 2, II 2, s = {L 0, M 2, A 5, Ck 5, S 6}, len 7, 통과 시 T(8) 21. ALAT식 실행: g ≤ 0, g ≥ 4는 21. g = 1: 반복 1의 검사 cycle 7 실패, 안전한 판(II 7)을 cycle 8부터 반복 1–7 → 57. g = 2: 반복 2·cycle 9 → 52. g = 3: 반복 3·cycle 11 → 47. Ck를 4에 두면 g = 1의 겹침을 놓치고 결과가 틀림. Ck → S 지연 0이면 II 1, s = {L 0, M 2, A 5, Ck 6, S 6}, T(8) 14. ALAT 항목은 동시에 최대 3개(g = −3..9 모두). 실행기는 검사마다 (V1)(앞 반복의 store가 모두 썼는가)을 확인하고, Ck를 4에 둔 판에서 (V1) 위반을 보고함 |
| 9장 GEMV unroll-and-jam(표 9.3, 예제 기계) | x[j] load 합침: U = 1..4에서 ResMII = II 2, 3, 4, 5, RecMII 1, MAC당 2, 1.5, 4/3, 1.25. MaxLive 발행/LEQ/EQ 7/5/3, 10/7/5, 11/8/6, 13/10/7. U = 2의 s = {Lx 0, La0 1, M0 3, A0 6, La1 2, M1 4, A1 7}. 합치지 않으면 II 2, 4, 6, 8. U = 10이면 II 11. 덧셈 지연 4(A → A ⟨4, 1⟩)이면 U = 1..4에서 RecMII 4, II 4, 4, 4, 5 |
| 9장 unroll-and-jam 합법성(예제 9.4, 전수 검사) | 뒤집히는 의존 쌍 수: 거리 (1, −1), N₁ = N₂ = 4에서 U = 1, 2, 3 → 0, 6, 6. (2, −1), N₁ = 6, N₂ = 4에서 U = 1..4 → 0, 0, 6, 6. (0, 1)은 모두 0. (3, −2), N₁ = 8, N₂ = 4에서 U = 2, 3은 0, U = 4는 있음. N₁ = 5, N₂ = 2, U = 2의 (1, −1): (0, 1) → (1, 0)과 (2, 1) → (3, 0) 둘. U = 2, N₁ = N₂ = 4의 순서 앞부분 (0,0), (1,0), (0,1), (1,1), (0,2), (1,2). a[i+1][j] = a[i][j+1] + 1, a[i][j] = 10i + j, N₁ = 4, N₂ = 3: 원래 a[1][1] = 3, a[2][0] = 4, U = 2의 순서는 a[2][0] = 12 |
| 9장 중복 load 제거(예제 9.5, 연습 문제 9.5) | y[i] = y[i−2]·3: 제거 전 ResMII 2(bank1), RecMII 3, II 3, s = {Ld 0, M 2, St 5}. 제거 뒤 M → M ⟨3, 2⟩: ResMII 1, RecMII 2, II 2, s = {M 0, St 3}, 곱셈 값의 발행 계약 수명 [0, 5). MVE 발행/LEQ/EQ 2/1/1 → 3/2/1. 누적 합 y[i] = y[i−1] + x[i]: 제거 전 ResMII 2, RecMII 4, II 4. 제거 뒤 1, 1, 1 |
| 9장 back-substitution(예제 9.6) | R → R ⟨3, U⟩, U = 1, 2, 3: II 3, 2, 1. 발행 계약 MVE 2, 3, 4. 값 비교(`backSubstValues`): 32비트 wrap-around 곱셈, U = 1..4, N = 0..13 무작위 2,000회 모두 같음. 배정밀도 곱셈(U = 3, N = 6)은 값이 다른 입력이 있음 |
| 9장 실행기 무작위 검사(예제 9.2·9.3) | 무작위 초기 메모리, N = 0..14, g = −16..16(495가지): 순차·versioning·투기 모두 순차 기준과 같은 메모리. restrict 판은 1 ≤ g ≤ 6이고 N > g일 때만 틀림 |
| 9장 정의 9.8의 경계(성질 9.7 (가)) | 반례 본체 S1: q[0] = 100 + i; v: t = q[i]; w: q[i+1] = t + 1, d = 1, N = 3, q = [5, 6, 7, 8, 9]: 원래 [102, 101, 102, 103, 9], 대신한 루프 [102, 6, 7, 8, 9]. 고친 조건(인스턴스열에서 v<sub>i</sub>보다 앞선 store)은 S1₀ 때문에 거부. S1이 없으면 허용하고 결과가 같음. 무작위 본체 6,000개에서 조건이 성립하면 결과가 같음. 예제 9.5(y[i+2] = 3·y[i], d = 2)는 N = 0..12 무작위 400회 모두 같음 |
| 9장 GCD 검사(선택 읽기) | X[2i + 3]과 X[2i]: GCD 2가 −3을 나누지 않아 의존 없음. X[2i]와 X[2i + 4]: 나누어떨어져 의존 가능 |
| 10장 상수 곱-덧셈(표 10.2) | 한 클러스터 II 1. 두 번 펼침(L, M, A, S, L′, M′, A′, S′): 원소 하나씩 두 클러스터에 두든 모두 클러스터 0에 두든 ResMII 2, II 2(원소당 1). 원소 하나씩: bank0·bank1 2/1, 유닛 각 1/1, issue 8/8, s = {L 0, M 2, A 5, S 6, L′ 1, M′ 3, A′ 6, S′ 7}. 합친 기계 II 2. 클러스터 load·store에 bank를 붙이지 않으면(옛 이름 규칙) II 1(원소당 0.5, 틀린 값) |
| 10장 상수 곱-덧셈, MUL 점유 3 / x·y 같은 bank | MUL 점유 3: 한 클러스터 II 3, 두 번 펼쳐 원소 하나씩 II 3(원소당 1.5, MUL0·MUL1 3/1), 모두 0이면 II 6, 합친 기계 3. 같은 bank: 원소 하나씩 II 4(bank0 4/1), 한 클러스터 II 2 |
| 10장 내적 세 배정(표 10.3) | 한 클러스터 ResMII 2, RecMII 1, II 2, s = {Lx 0, Ly 1, M 3, A 6}. 누산기 나누기(두 번 펼침, 원소 하나씩): ResMII 2, RecMII 1, II 2(원소당 1), 이동 0. load 나누기(κ = Lx 0, Ly 1, M 0, A 0): 이동 cp(Ly) 하나, ResMII 1, RecMII 1, II 1, s = {Lx 0, Ly 0, cp(Ly) 2, M 3, A 6}. 누산값 이동(누산기 하나, 두 번 펼침, 원소 하나씩): 이동 cp(A)·cp(A′), ResMII 2, RecMII 4, II 4(원소당 2), s = {Lx 0, Ly 1, M 3, A 6, Lx′ 1, Ly′ 0, M′ 3, A′ 8, cp(A) 7, cp(A′) 9}. 합친 기계: 내적 II 1, 누산기 하나로 두 번 펼친 내적 II 2 |
| 10장 전달 방식 | load 나누기를 경로 읽기로: II 1, s = {Lx 0, Ly 0, M 2, A 5}. 누산값 이동을 경로 읽기로: ℓ_x 0이면 RecMII 2, II 2, ℓ_x 1이면 RecMII 4, II 4. 이동 지연 2이면 누산값 이동 RecMII 6, II 6. M·A를 클러스터 1에(연습 문제 10.1): 이동 cp(Lx) 하나, ResMII 1, RecMII 1, II 1 |
| 10장 표 10.4·10.5 | load 나누기 II 1의 cycle 6: Lx·Ly 반복 6, cp(Ly) 4, M 3, A 0. MRT 행 0: 유닛·경로·bank 각 1/1, issue 5/8. 클러스터별 MaxLive(EQ / 발행 계약, 클러스터 0 / 1): 한 클러스터 3/0, 7/0. 누산기 나누기 3/3, 7/7. load 나누기 5/1, 12/3. 누산값 이동 3/3, 5/5 |
| 10장 알고리즘 10.1(`greedyAssign`) | 비용 (max(ResMII, RecMII), 이동 수, 클러스터 번호) 사전순. 펼치지 않은 내적, 순서 Lx, Ly, M, A: 후보 (하한, 이동) Lx (1,0)/(1,0), Ly (2,0)/(1,0), M (1,1)/(1,1), A (1,1)/(1,2) → load 나누기. 누산기 하나·두 번 펼침, 순서 A′, A, M′, M, Ly′, Lx′, Ly, Lx: A의 후보 클러스터 0 (ResMII 2, RecMII 2), 1 (ResMII 1, RecMII 4) → 0. 결과 Lx·Ly만 1, 이동 cp(Lx)·cp(Ly), II 2. 단계별 고른 비용 1, 2, 2, 2, 2, 2, 2, 2. 비용을 ResMII만으로 두면 A를 1에 두고 II 4. 상수 곱-덧셈 두 번 펼침, 프로그램 순서: 모두 클러스터 0, II 2. (P)를 어기는 후보는 비용 ∞. 표 10.7(예제 10.4 단계별 (ResMII, RecMII, 이동), 클러스터 0 / 1): A′ (1,0,0)/(1,0,0)→0, A (2,2,0)/(1,4,2)→0, M′·M·Ly′·Lx′ (2,2,0)/(2,2,1)→0, Ly (3,2,0)/(2,2,1)→1, Lx (3,2,1)/(2,2,2)→1. 같은 순서를 경로 방식으로: Lx를 1에 두는 후보는 M의 경로 읽기 2 > m_x 1이라 ∞, 결과 Lx만 0으로 바뀌어 ResMII 3, RecMII 2, II 3 |
| 10장 하한이 달성되지 않는 루프(10.2절 끝) | 덧셈 A1, A2와 곱셈 M, edge A1→M ⟨1,0⟩, M→A1 ⟨3,1⟩, M→A2 ⟨3,0⟩, A2→M ⟨1,1⟩. 모두 클러스터 0: ResMII 2, RecMII 4, II 5. 여덟 배정 가운데 가장 좋은 II 5(섞은 배정은 RecMII 6). 합친 기계 ResMII 1, RecMII 4, II 4. 알고리즘 10.1(프로그램 순서)은 모두 0, 마지막 비용 4 |
| 10장 탐색과 (P)의 경계(시험만) | `clusterModulo`는 dot·dot2·dot2split·axpy2의 (P)를 지키는 모든 배정(이동, 경로 0, 경로 1: 1,788개)에서 II = MII를 찾는다(고치기 전 dot2·dot2split·axpy2의 이동 방식 256개 가운데 154·122·158개가 탐색 예산 소진). 검토자 무작위 루프(seed 7·11·23·99 × 600)에서 (P)를 지키는 배정은 모두 II를 얻고 모두 합법. `perOp` 2·경로 용량 1에서 Lx·Ly를 1, M을 0에 두고 경로로 읽으면 (P) 위반. `perOp` 0에서 이동 방식 load 나누기 II 1. 실습 10.1 위젯의 dot2 모두 0에서 M만 1: ResMII 4, RecMII 2, II 4. 실습 10.1: 누산값 이동에서 A′만 0으로 옮기면 이동 cp(M′) 하나, ResMII 2, RecMII 2, II 2 |
| 11장 ISA 선택: N ≥ 1, 설정·제어 흐름 추가 비용 제외 | 기본형 연산 8·ADD 수요 4·ResMII 4·RecMII 1, II 4, len 7, T(N)=4N+3. 확장형 연산 4·ADD 수요 1·ResMII 1·RecMII 1, II 1, len 7, T(N)=N+6. N=8은35/14, N=100은403/106. 발행 폭은4 |
| 11장 FMA를 쓰는 누산기 하나의 내적 | 발행 폭 4, load는 서로 다른 유닛·bank에서 각각 지연 2, MUL·ADD·FMA 지연 3·1·4, 모두 발행 cycle만 예약. 주소 갱신·반복 제어 제외. MUL+ADD: s={Lx:0,Ly:0,M:2,A:5}, A → A ⟨1,1⟩, ResMII 1·RecMII 1·II 1. FMA: s={Lx:0,Ly:0,F:2}, F → F ⟨4,1⟩, ResMII 1·RecMII 4·II 4. |
| 11장 세대 교체 재생 | MUL 지연3의 s={L0,M2,A5,S6}는 지연4에서 A가 기록 전 읽기를 하므로 거부. s={L0,M2,A6,S7}, II1로 재배치하면 len8, T(8)=15, T(100)=107. N=0은 본체 비용0. 실제 PC·예외·물리 레지스터 할당은 재생하지 않음 |
| 11장 주소·반복 제어 지원을 따로 추가 | 기본형에서 주소 갱신만 합치면 연산6·ADD수요2·issue하한2·ResMII2. hardware loop만 추가하면 연산6·ADD수요3·issue하한2·ResMII3 |
| 11장 분기·hardware loop 경계 | 분기지연1/3의 delay slot수0/2. LC를3으로 진입하면 본체끝의 계수열3,2,1. N=0은 별도 진입검사로 본체를0회 실행 |

검사 범위와 추가 예제:

- 예제 2.3: 별도 bank에서 N = 2인 겹친 실행은 L 0·1, M 2·3, A 5·6, S 6·7이다. 모든 RAW 간격이 2·3·1이고 최대 issue 사용량은 2(용량 4)다. 완료 시간은 8이다.
- 예제 4.9: 누산 루프에서 load의 타깃 레지스터 하나를 반복마다 재사용하면 LEQ의 A→L은 ⟨0, 1⟩, L→L은 ⟨2, 1⟩이다. RecMII = 2이며 s(L) = 0, s(A) = 2에서 II = 2가 성립한다.
- 예제 5.7: 높이 우선 위상 순서 x, a, b, a1, a2, sa, sb로 가장 이른 합법 cycle을 고르면 차례로 0, 1, 4, 4, 5, 6, 7에 발행해 8 cycle에 끝난다.
- 6.6.3절: 같은 bank에서 II = 2, s = {L 0, M 2, A 5, S 7}, N = 2이면 prologue는 cycle 0–3이다. 뒤의 2-cycle 구간에는 차례로 {M1, A0}, {A1, S0}, {S1}을 발행한다. 표준 epilogue를 그대로 붙일 때의 첫 store는 제거해야 한다.
- 7.4.1절: 상수 곱-덧셈의 발행 계약, II = 1, (r − k) mod 9 회전에서 L·M·A의 타깃 지정자는 r0·r3·r7, M·A·S의 소스 지정자는 r2·r6·r8이다. 수명 3·4·2의 합은 9다.
- 8장 장 끝 오해: 10:90 프로파일에서 고른 superblock을 90:10으로 실행하면 두 경로의 8·5 cycle로 기대 시간 7.7이다. 원래 프로파일로 고른 superblock은 6.0, 블록 단위 시간표는 7.8이다.
- 10.1절: 소비자 둘이 경로로 읽으면 x0→1의 반복당 수요는 2(용량 1)이고 이동 사본을 공유하면 수요는 1이다. 10.4절의 누산기 하나·두 번 펼친 내적에서 ℓ_x = 0이고 프로그램 순서로 경로 읽기를 배정하면 Ly와 Ly′만 클러스터 1에 놓이고 ResMII = RecMII = II = 2다. 같은 조건에서 출구 쪽 순서로 배정하면 II = 3이다.
- 11.5절: 확장형 II = 1 코드를 그대로 쓰고 MUL 지연만 4로 바꾼다. 데이터 인터록으로 발행만 멈추고 그 외 지연 없이 준비 즉시 발행하면, N = 8·100에서 완료 시간은 17·140이다. A가 든 packet t는 t − 3보다 4 cycle 늦게 발행하며, store만 남은 마지막 packet은 바로 다음 cycle에 발행한다.
- 12.2절: 그림 12.1에서 L1–L5만 각각 2 cycle씩 늦춘 주기 시간표는 II = 6, s = {L 0, T 4, V 10, S 12}다. 독립 엔진과 버퍼 2개에서 완료 시간은 45다. 15.4.1절의 버퍼 3개 비교에서 타일 6개의 독립/공유 DMA 시간은 45/45, 타일 20개에서는 129/145다(알고리즘 12.1).
- 13.2절: 보수적 작업 시간에서 버퍼 2개의 입력과 출력 재사용 간격 하한은 각각 ⌈(11 + 6)/2⌉ = 9, ⌈(6 + 2 + 10)/2⌉ = 9다. 독립 LOAD 하한은 11이다.
- 작업 **실행 구간의 겹침**만 보면 값의 수명을 놓친다. L0[0,4) x0 쓰기, L1[4,8) x0 덮어쓰기, T0[8,14) x0 읽기 타임라인은 구간 겹침 검사를 통과하지만, 값 수명 검사와 수치 실행에서 거부된다(14장).
- 발행 계약은 목적지를 issue부터 확보하므로 상수 곱-덧셈에서 9개다. LEQ 계약은 발행 다음 cycle부터라 6개, EQ 의미론 + 같은 cycle write-before-read + 동일 목적지 pending write 허용이면 중간값 3개다. 특정 하드웨어의 실제 요구량으로 옮기면 안 된다.
- shared DMA에서 S0를 L2보다 먼저 보내려고 DMA를 일부러 비우면 L2 [15,19), S0 [12,15), T2 시작 19, 전체 51 cycle로 49보다 나쁘다.
- **49는 12장의 task graph에서 최적이다.** B=2의 k mod 2 배정, 고정 duration, 본문의 reuse edge를 전제한다. τ=마지막으로 시작하는 tensor T_j의 시작. (1) j≤3이면 T_{j+2}가 S_j→V_j→T_j를 기다려 τ 뒤에 시작 → j∈{4,5}. (2) τ 전에 load 6개(24)와 S0..S3(12, reuse edge S_i→T_{i+2})가 끝나야 함 → DMA 일 36. (3) [0,10)에는 L0·L1만 가능(L2·L3는 T0/T1 완료 ≥10, store는 ≥12) → DMA 유휴 ≥2. 따라서 τ≥38, makespan ≥ τ+6+2+3 = 49. 이전 판의 924개 DMA interleaving 전수 계산 기록에서도 최소 49였다. 버퍼 배정·reuse edge·duration이 바뀌면 다시 따져야 한다. 이 하한 증명은 DMA의 작업량을 세므로 비선점성을 요구하지 않는다. "15+5×7=50"은 하한이 아니다.
- 위젯(JS): tiles shared+`store 우선` = 49(소스 순서와 동일 — L·S가 동시에 준비된 순간이 없음; 51은 DMA를 일부러 비우는 delay schedule). static+jitter seed 7 첫 위반 `L1->T1 done=15, start=10`, tokens+jitter seed 7 = 58. blockflag 기본값: flag 48 cycle·stall 12·위반 0, 정적 계획 위반 4건(블록 2–5). queues pipeline preset: 그대로 depth 1·2 deadlock@3, depth 3 completed 7; producer-first depth 1 completed 6.
- core 위젯: modulo axpy MaxLive/MVE = 9/4(issue부터), 3/1(기록 cycle부터). dot: ResMII 2, RecMII 1, II 2, s={Lx0,Ly1,M3,A6}, MaxLive/MVE 7/2(leq), 3/1(eq). greedy exact: horizon 6 불가능(4 nodes), 7 발견(27 nodes). encoding demo: 압축 없음 20, op 7, nop 13, wait-N 13, mask 11, stop bit 8(+8 bit), template 8. modulo 컨트롤 라벨: kernel, stage 상한, II 상한, 탐색 예산, 펼칠 반복, 수명 계약.
- modulo 탐색창 제한은 사용자 제약(stage 상한)과 탐색 제한을 구분해 보고한다. 스케줄의 합법성과 prologue/kernel/epilogue 생성·물리 레지스터 할당의 정확성은 별개다.


## 5. 장별 범위 (중복 금지: 다른 장의 내용은 한두 문장 + 링크)

| 파일 | 제목 | 다루는 것 | 위젯 |
|---|---|---|---|
| index.html | 학습 안내 | 중심 질문, 3가지 읽기 경로(아키텍처 검토/컴파일러 구현/연구), 장↔위젯 지도, 용어표, 근거 태그 읽는 법 | — |
| 01-why-vliw.html | 누가 병렬성을 찾는가 | in-order/superscalar/OoO/VLIW/SIMD/EPIC 비교, 하드웨어가 덜 하는 일과 컴파일러가 떠맡는 일의 장부, 역사(horizontal microcode→Fisher→Multiflow·Cydrome→TI C6x→IA-64→Hexagon·AIE·TPU·Groq), 범용 CPU에서 밀린 이유와 가속기에 맞는 이유(예측 가능한 latency, binary 호환 불필요) | axpy(serial vs list) |
| 02-contract.html | 한 cycle의 계약 | issue/writeback/latency/occupancy/extent, 예약표(offset 점유), operand 읽는 시점, same-cycle write-before-read, same-packet forwarding, EQ vs LEQ, exposed vs interlocked, stall 의미(issue만 멈춤 vs 파이프라인 동결), interrupt와 다중 대입, encoding(NOP, multi-cycle NOP, stop/parallel bit, template, mask)과 IMEM | axpy, encoding |
| 03-dependences.html | 의존성 그래프 | DAG 만들기, RAW/WAR/WAW, register vs memory, edge latency(operand별 latency 개념), alias와 restrict, bank 충돌은 의존성이 아님, loop-carried distance 예고, critical path height, 위상 순서≠스케줄 | (정적 SVG) |
| 04-list-scheduling.html | List scheduling | 알고리즘(cycle-driven top-down), ready 집합, priority(height, slack, successor 수, pressure), 예약표·hazard recognizer·DFA(Müller, Proebsting–Fraser, Bala–Rubin), top-down/bottom-up, greedy-trap 8 vs 7 해부, 직접 배치와 검사 | greedy, axpy |
| 05-modulo.html | Modulo scheduling | 반복 겹치기, II·처리량, prologue/kernel/epilogue, s(v)−s(u) ≥ ℓ − d·II 유도, ResMII/RecMII, MRT, Rau IMS, SMS, stage, MVE vs rotating register, kernel-only(stage predicate, loop buffer), 다중 accumulator와 재결합 주의, 짧은 trip count | modulo |
| 06-registers.html | 레지스터와 값의 수명 | 9 vs 3 마찰로 시작: EQ/LEQ와 수명 계약, interval graph와 MaxLive, interval 할당, phase ordering(prepass/postpass, Goodman–Hsu IPS), pressure-aware scheduling, spill 후 재스케줄, modulo에서 lifetime>II, MaxLive 하한, Unison 예고, SRAM 버퍼로의 유비(→12장) | lifetimes, modulo |
| 07-regions.html | 분기를 넘는 스케줄링 | basic block 한계, trace scheduling과 보정 코드, superblock·tail duplication, hyperblock·if-conversion·predication, control/data speculation(IA-64 ld.s/chk.s, ld.a/ALAT), predicate 의미의 범위, 가속기 부작용(DMA enqueue, event id), 코드 증가와 IMEM, hardware loop | (정적 SVG) |
| 08-tiles.html | 타일 파이프라인과 버퍼 | 명령→작업, 엔진 점유, II_tile 하한(6 vs 7), double buffering, data-ready vs buffer-reuse edge, B ≥ ⌈H/II⌉, 보수적 reader 구간, 45/49/70 해부, shared DMA 우선순위 역전(49 vs 51), input_consumed event 가설, 타일 수준 modulo 관점 | tiles |
| 09-async.html | 가변 지연·완료 flag·유한 큐 | 정적 계획이 jitter에 깨짐, token/event/semaphore/lock(VTA dependency queue, TPU sync flag, AIE lock, MLIR-AIR async token), 정적 블록+flag 하이브리드 T_B+δ(op)와 블록 진입 조건, stall 의미, 유한 FIFO admission 교착(DAG인데 멈춤), head-of-line blocking, 안전성 vs 진행성, 소유권·수명·balance·capacity·progress 구분 | blockflag, queues, tiles(jitter) |
| 10-search.html | 최적 탐색과 그 주장 | "8이 좋은가?" 하한(critical path, resource), horizon 탐색, time-indexed ILP, CP(cumulative), SAT/SMT, Wilken et al. PLDI 2000, Unison, Peano의 heuristic→solver 경로, 상태 구분(optimal/feasible/infeasible/unknown, budget), symmetry breaking, 언제 exact가 값어치 있는가(소수의 hot kernel) | greedy(exact) |
| 11-validation.html | 스케줄을 믿는 근거 | scheduler와 checker 분리, 검사별 보장 표, translation validation(CompCert KVX OOPSLA 2020·CPP 2022), differential testing·corruption test, 구간 겹침 검사의 허점(구간 겹침 vs 값 수명)과 고치는 법, refinement와 UB | tiles(gap 시나리오) |
| 12-implementations.html | 공개 구현 읽기 | LLVM(ScheduleDAGInstrs, MachineScheduler, SchedMachineModel, DFAPacketizer, MachinePipeliner·ModuloScheduleExpander), Hexagon, GCC(DFA pipeline description, SMS), AMD Peano(llvm-aie 4개 파일)+MLIR-AIE/AIR, TI C7000, Gaudi TPC(2022 snapshot), Groq TSP, Google TPU 공개 자료. 각 코드베이스마다 "읽으며 답할 질문" worksheet | — |
| 13-research.html | PL·최근 연구 | "schedule"이 가리키는 층위 4개, Unison, CompCert KVX, Halide→Exo→Exo 2, Dahlia·Calyx·Filament·Piezo, TauLang(2026 preprint), 구조 충돌 모델링(2026), Isaria(ASPLOS 2024, ISA 명세에서 vectorizer 생성) 등 연결; 논문 노트 양식 | — |


## 6. HTML 규칙

- `_template.html`을 복사해 시작한다. `<aside class="sidebar">`는 비워 두면 course.js가 채운다. pager도 자동.
- 모든 `<h2>`에 짧은 영문 `id`를 준다(사이드바 목차에 쓰임). 장당 h2 4~8개.
- 구성 요소: `.chapter-meta`(선행/목표/범위 밖/예제), `.callout.def|key|warn|try|src`(첫 줄 `<span class="label">`), `details.predict`(summary에 질문, 펼치면 답), `.tbl-wrap > table`, `table.sched`(cycle×slot 표, `.op.ld|mul|add|st` 칩), `pre`, `.math`(수식 블록, 등폭), `figure > svg + figcaption`.
- 인라인 SVG는 색을 `var(--c-ld)` 등 CSS 변수로 칠하고 `viewBox`를 쓴다. 텍스트 색은 `fill="var(--ink)"`. 폰트 크기 12 이상.
- 외부 스크립트·폰트·CDN 금지(오프라인 file:// 에서 열림). 수식은 텍스트/등폭 블록으로.
- 각 장 끝 `<h2 id="refs">참고 자료</h2>`에 직접 링크. 본문 주장 가까이에도 링크.

## 7. 위젯 목록 (assets/engine-*.js = 순수 계산, assets/w-*.js = UI)

모든 위젯은 `<div class="widget" data-widget="NAME" data-옵션="값"></div>`로 넣는다. 아래 컨트롤 이름은 UI 라벨 그대로다(본문에서 이 이름으로 지시).

1. `axpy` — 옵션 `data-n`(8), `data-ldlat`(2), `data-mullat`(3), `data-mulocc`(1), `data-shared`(0|1), `data-algo`(list|serial), `data-view`(bundle|bars). 컨트롤: **N, LD latency, MUL latency, MUL 점유, x·y 같은 bank, 알고리즘, 보기(bundle 표 / 발행→기록 막대)**. 출력: makespan, serial 대비, slot 사용률, cycle×slot 표.
2. `greedy` — 탭 **list 단계 실행 / 직접 배치 / 완전 탐색**. list: [한 cycle 진행] 버튼, ready 집합과 height. 직접 배치: op별 시작 cycle 입력, 실시간 위반 목록. 완전 탐색: 하한 6, horizon 6 불가능 → 7 발견, nodes 31, **탐색 예산** 입력(0이면 budget_exhausted).
3. `modulo` — 옵션 `data-kernel`(axpy|axpy-shared|axpy-mul3|recurrence|dot), `data-maxstages`(8), `data-maxii`(12), `data-iters`(6), `data-contract`(leq|eq). 출력: ResMII 표, RecMII, 상태, II, s(v)와 stage, **MRT**(자원×residue), **펼친 실행표**(cycle×반복, prologue/kernel/epilogue 구간 표시), 값별 lifetime, **MaxLive**, **MVE 배수** max⌈lifetime/II⌉.
4. `lifetimes` — 옵션 `data-n`(8), `data-contract`(leq|eq), `data-regs`(9). 컨트롤: **수명 계약(issue부터 / 기록 cycle부터), 레지스터 수**. 출력: 값별 막대, cycle별 live 수, 최대 압력(발행 계약 9, LEQ 6, EQ 3), interval 할당 성공/실패(발행 계약·8개 → cycle 6에서 9개 필요).
5. `encoding` — 옵션 `data-slots`("TENSOR,VECTOR,LDST,SCALAR"), `data-preset`(demo). 편집 가능한 cycle×slot 격자. 출력: 압축 없음 칸 수, nop 수, wait-N, mask header, stop bit, template(허용 조합 목록 편집 가능) 방식별 IMEM 칸 수. demo: 5 cycle×4 slot, op 7개, nop 13칸.
6. `tiles` — 옵션 `data-tiles`(6), `data-buffers`(2), `data-shared`(0|1), `data-reuse`(1|0), `data-mode`(static|tokens), `data-jitter`(0|1), `data-seed`(7), `data-dl/dt/dv/ds`(4/6/2/3), `data-policy`(source|store-first), `data-scenario`(gap; 고정 timeline 재현). 출력: makespan, II_tile 하한, 엔진별 Gantt, 버퍼별 값 수명 막대, 검사 결과 4종: **token 검사, 엔진 충돌, 구간 겹침 검사, 값 수명 검사(정의→마지막 사용)**, 수치 실행. 지연열에 따라 jitter의 완료 시간은 달라진다.
7. `blockflag` — 옵션 `data-blocks`(6), `data-buffers`(2), `data-dma`(5), `data-jitter`(4), `data-seed`(7), `data-blen`(6), `data-mode`(flag|static). 비동기 DMA가 블록 입력을 채우고 완료 flag를 올린다. flag 모드: T_B(k)=max(flag_k, 블록 k−1 끝); 내부 δ 불변. static 모드: 명목 DMA 시간으로 짠 계획을 실제 지연으로 실행 → flag보다 먼저 시작한 블록을 위반으로 표시. 출력: 타임라인(DMA/core/stall), T_B·stall 표, 총 시간, 위반 목록.
8. `queues` — 옵션 `data-preset`(admission|pipeline), `data-depth`(1), `data-order`(as-is|producer-first). 단계 실행 UI(**한 단계 / 끝까지 / 처음으로**), producer 위치, 엔진별 FIFO 칸, running slot, trace, 상태(deadlock/completed). admission의 명령 순서는 A0 waits B0, A1, B0이다.
9. `regions` — 옵션 `data-variant`(blocks|superblock|superblock-norename|ifconv|ifconv-write|promote), `data-hot`(90), `data-run`(기본은 hot과 같음). 컨트롤: **방식, 컴파일 프로파일: B1 쪽 %, 실행 프로파일: B1 쪽 %**. 출력: 경로별 cycle, 기대 cycle T̄, 연산 수, trace, 블록별 cycle×slot 표(LD/MUL/ADD/ST/BR), 경로별 실행 결과(참조 실행과 y[i] 비교, 같은 cycle 두 쓰기). 8장 실습 8.1.
10. `modulo`의 9장 목록 — 옵션 `data-kernels="loops"`를 주면 kernel 목록이 9장의 것(`loopKernel`)으로 바뀐다: axpy(restrict), axpy-alias, axpy-alias4, axpy-spec, gemv1, gemv2, gemv4, gemv4-noshare, shift, shift-replaced, backsub2, backsub3. 기본값은 axpy-alias. 이 옵션이 없으면 3번의 목록 그대로다. 9장 실습 9.1(axpy-alias), 9.2(gemv2).
11. `clusters` — 옵션 `data-kernel`(dot|dot2|dot2split|axpy2), `data-transfer`(copy|path0|path1), `data-assign`(one|iter|loads). 컨트롤: **loop, 전달 방식, 연산마다 클러스터(0·1), 배정 예(모두 0 / 원소 하나씩 / load 나누기)**. `data-assign`의 iter가 "원소 하나씩"이다. 출력: 이동 수, ResMII, RecMII, II, 원소당 cycle, 배정된 그래프의 edge ⟨지연, 거리⟩, 자원 수요 표, s(v)와 행, 합법성 검사((D_II), (R_II), 피연산자 위치), (P) 위반이면 그 이유. 10장 실습 10.1.

12. `isa` — 11장 실습. 반복 수 N(0–64)과 실행 기계의 MUL 지연(3·4)을 바꿔 ISA 비용과 기존/재배치 시간표의 기록 전 읽기를 비교한다. 실제 분기 제어·인코딩·물리 할당을 실행하는 위젯은 아니다.
13. `data-reservation-demo` — 2장 예제 2.4의 WB 충돌 위젯. `assets/w-reservation.js`가 이 속성을 찾아 직접 초기화한다. M·A의 발행 cycle을 0–8에서 바꾸며, 기록 시각은 각각 발행 + 3, 발행 + 1이다. 같은 cycle에 기록되면 WB 수요 2가 용량 1을 넘는다고 표시한다. 연산의 값이나 의존성은 실행하지 않고 발행·기록 시각과 WB 수요만 계산한다.

## 8. 출처 (확인된 것; 새 출처는 직접 확인 후 추가)

교과서: Fisher·Faraboschi·Young, *Embedded Computing: A VLIW Approach* (2005); Cooper·Torczon, *Engineering a Compiler* 3판; Hennessy·Patterson, *Computer Architecture* 7판 (Ch.3, App. H); Allen·Kennedy, *Optimizing Compilers for Modern Architectures*.
고전: Fisher 1981 Trace Scheduling (IEEE TC); Rau & Glaeser MICRO 1981; Ellis, *Bulldog* (1986); Colwell et al. ASPLOS 1987 (Multiflow); Lam PLDI 1988; Dehnert·Hsu·Bratt ASPLOS 1989 (Cydra 5); Rau et al. PLDI 1992 (register allocation for SWP loops); Mahlke et al. MICRO 1992 (hyperblock); Hwu et al. J. Supercomputing 1993 (superblock); Rau MICRO 1994 (IMS, https://doi.org/10.1145/192724.192731); Llosa et al. PACT 1996 (SMS); Goodman & Hsu ICS 1988; Gibbons & Muchnick 1986; Müller MICRO 1993; Proebsting & Fraser POPL 1994; Bala & Rubin MICRO 1995; Wilken·Liu·Heffernan PLDI 2000; Schlansker & Rau, EPIC, IEEE Computer 2000.
공식 문서: LLVM CodeGenerator VLIW packetizer https://llvm.org/docs/CodeGenerator.html#vliw-packetizer; GCC pipeline description https://gcc.gnu.org/onlinedocs/gccint/Processor-pipeline-description.html; GCC SMS https://gcc.gnu.org/news/sms.html; TI C7000 SWP https://software-dl.ti.com/codegen/docs/c7000/optimization_guide/5_understand_opt/compopt_under_pipelining.html.
고정 snapshot: llvm-project `2d75ce3c5ba88efcebe2638628dc128117762c43`; Xilinx/llvm-aie `152bedac13ea8bc47bc1e8e5d1d0734c89fe175f`; Xilinx/mlir-air `756e80f4b5468b96f020904185c391371a2298b7`; HabanaAI/tpc_llvm `7f67b4e2d2ff8b366661d7f1abef33b55a5d5369`; Xilinx/mlir-aie `bb5bda7ace16812ffd7ee09b1799389eede393bc`; gcc-mirror/gcc `a2a11abfad353f3e39c3a46abf278ad6258e5547`.
가속기: VTA https://homes.cs.washington.edu/~arvind/papers/vta.pdf; Groq TSP ISCA 2020 https://doi.org/10.1109/ISCA45697.2020.00023 (저자 사이트 PDF는 인증서 만료); Google TPUv2/v3 Hot Chips 32 https://hc32.hotchips.org/assets/program/conference/day2/HotChips2020_ML_Training_Google_Norrie_Patil.v01.pdf; Jouppi et al. ISCA 2021 (TPUv4i, Ten Lessons); MLIR-AIR 논문 https://arxiv.org/abs/2510.14871.
PL: Unison TOPLAS 2019 https://arxiv.org/abs/1804.02452; CompCert KVX CPP 2022 https://popl22.sigplan.org/details/CPP-2022-papers/13/Formally-Verified-Superblock-Scheduling, OOPSLA 2020 (Six·Boulmé·Monniaux, certified scheduling for interlocked VLIW); Exo 2 ASPLOS 2025 https://dspace.mit.edu/entities/publication/a69989d9-d724-44a9-828b-5a0d0191ca8f; Filament PLDI 2023 https://arxiv.org/abs/2304.10646; Dahlia https://capra.cs.cornell.edu/dahlia/page/about/; Piezo https://arxiv.org/abs/2312.16300; TauLang https://arxiv.org/abs/2611.06079 (v3 2026-11-09, 수치는 v2와 동일; 2026-11 preprint, TSP-like cycle model 10 kernels 기하평균 1.40× 보고, 실리콘 아님); 구조 충돌 모델링 https://www.mdpi.com/2079-9292/15/16/3522 (비공개 backend).

연도·학회·저자가 확실하지 않으면 쓰지 말거나 웹에서 확인한다.
