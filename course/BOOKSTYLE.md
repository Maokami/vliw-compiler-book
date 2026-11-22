# 교과서판 작성 규칙 (v2, 2026-11-12)

이 문서는 `course/ch*.html` 교과서판의 단일 규칙이다. 이전 판(`01-…13-*.html`)과 `CONTRACT.md`의 검증된 숫자(§4)는 원재료로 쓰되, 구성과 문체는 이 문서를 따른다.

## 1. 무엇을 만드는가

VLIW 기계(DSP·임베디드 VLIW, EPIC, DMA·벡터·텐서 엔진을 가진 가속기의 VLIW 코어)의 컴파일러를 만들거나 검토하는 컴파일러 개발자를 위한 **교과서**다. 1–7장은 모든 VLIW에 공통인 기계 모델과 블록·루프 스케줄링을, 8–11장은 분기를 넘는 스케줄링·루프 변환과 메모리 의존·클러스터·ISA 지원과 세대 호환을, 12–13장은 가속기의 타일 층을, 14장은 검증과 최적성을 다루고, 15장은 공개 구현과 연구 지도다. 이론의 뼈대는 검증된 교과서와 개관 논문에서 가져오고, 장마다 "실제 구현" 절에서 현재 공개 구현(SOTA)이 그 이론을 어떻게 구현하는지 보인다. 독자는 IR·basic block·pass를 알고, VLIW와 스케줄링은 처음이다.

부 구성은 제1부 기계(1–3장), 제2부 블록과 루프(4–7장), 제3부 일반 VLIW 확장(8–11장), 제4부 가속기(12–13장), 제5부 신뢰와 현재(14–15장), 부록 A(커널 하나를 끝까지)와 부록 B(종합 실습: C에서 Hexagon packet까지)다. 각 장의 `.chapter-no`와 `course/assets/course.js`의 `CHAPTERS`가 이 부 이름을 쓴다.

읽기 경로와 선행 관계는 다음과 같다. `index.html`의 "읽는 법"이 같은 경로를 독자에게 안내한다.

- 일반 VLIW 컴파일러: 1–11장 → 14장 → 15장.
- 가속기 컴파일러: 1–7장 → 12–14장 → 15장. 8–11장은 선택이다.
- 아키텍처 검토: 1 → 2 → 3 → 6 → 10 → 11 → 12 → 13 → 14장.
- 부록 A는 7장 뒤에 결과 표에서 계산을 시작할 수 있다. ISA 선택·제어의 근거는 11장으로 연결하는 선택 읽기다. 부록 B는 6·7장, 14.2절, 15.1절을 쓰므로 15.1절 뒤에 읽는다.

이 경로를 지키는 집필 규칙 둘을 둔다.

- 12–13장은 1–7장만 전제한다. 8–11장의 정의·예제를 근거로 쓰지 않으며, 가리킬 때는 건너뛰어도 읽히는 안내로만 둔다.
- 14장에서 12–13장을 전제하는 곳(예제 14.3, 14.6절, 표 14.1의 가속기 세 행)은 그렇다고 표시한다.

## 2. 뼈대 출처 (장별 기준)

C안 구성(15장과 부록 둘)의 기준이다. 8–11장 행은 집필 계획의 기준이며, 장을 쓸 때 1차 자료로 다시 확인하고 실제로 쓴 것에 맞춰 고친다.

| 장 | 주제 | 이론의 기준 | 실제 구현 절 |
|---|---|---|---|
| 1 | ILP와 VLIW | Rau·Fisher 1993; Fisher·Faraboschi·Young 2005 2장; H&P 3장·부록 H | TPU v2/v3 코어(Hot Chips 2020), AMD AI Engine, Hexagon, TPUv4i 교훈(ISCA 2021) |
| 2 | 기계 모델: 지연·점유·예약표 | Dragon Book 2판 10.1–10.2; Fisher 외 4–5장; 예약표와 금지 지연(Davidson; Kogge 1981) | LLVM TableGen SchedMachineModel(ProcResource, SchedWriteRes, ReadAdvance), GCC `define_insn_reservation` |
| 3 | 하드웨어–컴파일러 계약 | HPL-PD 명세(Kathail·Schlansker·Rau 2000, EQ/LEQ); Schlansker·Rau 2000(EPIC); H&P 부록 H | TI C6000(노출 파이프라인, `NOP n`, SPLOOP), Kalray KVX(interlock, CompCert), Hexagon packet, TPU sync flag |
| 4 | 의존성 그래프 | Dragon Book 10.2; Allen·Kennedy 2장; Cooper·Torczon 스케줄링 장 | LLVM `ScheduleDAGInstrs` |
| 5 | List scheduling | Dragon Book 10.3; Cooper·Torczon; Muchnick 17장; Müller 1993, Proebsting·Fraser 1994, Bala·Rubin 1995 | LLVM `MachineScheduler`(GenericScheduler), `DFAPacketizer`, Hexagon VLIW scheduler, AIE scheduler |
| 6 | Modulo scheduling | Dragon Book 10.5; Allan 외 1995 개관; Lam 1988; Rau 1994; Llosa 외 1996 | LLVM `MachinePipeliner`·`ModuloScheduleExpander`, GCC SMS, Peano `AIEPostPipeliner`+Z3, Ruttenberg 외 1996 |
| 7 | 레지스터와 수명 | Rau 외 PLDI 1992; HPL-PD EQ/LEQ; Goodman·Hsu 1988; Castañeda Lozano·Schulte 2019 | Unison, LLVM 압력 추적 |
| 8 | 분기를 넘는 스케줄링 | Fisher 1981; Chang·Hwu 1988(trace 선택); Hwu 외 1993; Mahlke 외 1992; Ferrante·Ottenstein·Warren 1987(제어 의존); Dragon Book 10.2, 10.4; FFY 8.1–8.2, 8.4; H&P 부록 H.5; HPL-PD §3.3–3.4; Cooper·Torczon 12장 | GCC `tracer`·`sched-rgn`·`sel-sched`, LLVM `HexagonEarlyIfConv`·`TailDuplication`·`MachineBlockPlacement`, Chamois CompCert RTLpath superblock 검사기 |
| 9 | 루프 변환과 메모리 의존 | Allan 외 1995 §1.7, §2.3–2.4; Rau·Fisher 1993 §3.2.3; H&P H.2, H.5 | LLVM `LoopUnrollAndJam`·`LoopVersioning`·`LoopAccessAnalysis`·`MachinePipeliner`, GCC ia64 투기 hook |
| 10 | 클러스터 VLIW | FFY 4.2.1, 8.2.6, 부록 A; Ellis 1986; Özer 외 1998; Nystrom·Eichenberger 1998 | GCC c6x(side 배정·reshuffle), TI C6000 cross path, VEX |
| 11 | ISA 지원: 분기·루프 제어·명령어 선택·코드 크기·세대 호환 | 3·6·7장의 계약과 HPL-PD §3.2·§11. 부록 A의 A.2–A.3은 실행 예제로 옮기고 부록은 결과를 인용 | LLVM HardwareLoops·HexagonHardwareLoops, Hexagon V73 §8.2, TI SPLOOP 안내서 §4.8 |
| 12 | 타일 파이프라인과 버퍼 | Smith 1982(decoupled access/execute); VTA(Moreau 외 2019); 5–7장의 일반화 | MLIR-AIR async token, AIE DMA·lock, TPU HBM DMA, Groq TSP |
| 13 | 가변 지연·완료 flag·정적 블록 | VTA dependency queue; TPU v2/v3 sync flag; Piezo(정적·동적 제어 결합) | MLIR-AIE lock, TPU |
| 14 | 검증과 최적성 | Castañeda Lozano·Schulte 2019; Wilken 외 2000; Ruttenberg 외 1996; Six·Boulmé·Monniaux OOPSLA 2020; CPP 2022 | Unison, Peano solver 경로, CompCert KVX |
| 15 | 공개 구현과 연구 지도 | 앞 장 종합; Exo 2, Halide, Filament, TauLang, Isaria, Diospyros | 2주 읽기 계획 |
| 부록 A | 커널 하나를 끝까지 | 3.5절·4·6·7장의 정의; ISA 선택의 상세 근거는 11.1절(선택 읽기) | — |
| 부록 B | 종합 실습: C에서 Hexagon packet까지 | 15.1절의 읽는 법; 6·7·14장 | LLVM 21.1.8 Hexagon v60의 실제 출력(`course/labs/hexagon21`) |

FFY는 Fisher·Faraboschi·Young 2005, H&P는 Hennessy·Patterson의 부록 H다.

서지 정보는 `CONTRACT.md` §8과 각 이전 판 장의 참고 자료(검증됨)를 쓴다. 새 출처는 웹에서 확인한 뒤에만 쓴다.

## 3. 장의 구성 (고정)

참고한 형식: OSTEP(장 첫머리의 핵심 질문), CS:APP(본문 연습 문제와 장 끝 풀이, 번호 붙은 그림, 곁가지 상자), Cooper·Torczon(장 개요와 개념 로드맵, 장 노트), Hennessy·Patterson(흔한 오해와 함정). 문장을 베끼지 않고 구성만 따른다.

1. `N장. 제목` + **개요** 2–3문단: 이 장이 다루는 문제와 앞 장과의 관계.
2. **핵심 질문** 상자 하나(한 문장).
3. 절 번호를 나열하는 구성 예고와 장 끝의 다음 장 예고는 두지 않는다. 개념의 뜻이나 계산에 필요한 전제는 그 자리에서 설명한다. 차례·읽기 경로와 정의·계산의 근거 참조는 유지한다.
4. 본문 절 `N.1 … N.k` (h2, 4–7개). 절 안에는 필요할 때 h3 `N.k.m`.
   - 정의 `정의 N.i (용어, English)`: 정확한 문장. 기호를 쓰면 기호의 뜻까지.
   - 성질/정리 `성질 N.i`: 주장 + `증명.` 문단(짧게, 단계를 생략하지 않음).
   - 예제 `예제 N.i`: 실행 예제의 구체 계산. 단계마다 숫자를 보인다.
   - 알고리즘 `알고리즘 N.i`: 의사코드 + 복잡도.
   - 그림 `그림 N.i`, 표 `표 N.i`: 캡션에 무엇을 읽어야 하는지 적는다. 본문에서 번호로 부른다.
   - 연습 문제 `연습 문제 N.i`: 절 끝에 1–2개. 풀이는 장 끝 "연습 문제 풀이".
   - 곁가지 `곁가지: 제목`: 역사·실제 ISA 세부처럼 흐름 밖의 내용. 건너뛰어도 본문이 읽혀야 한다.
   - 실습 `실습 N.i`: 위젯 하나와 2–4줄 지시. 장당 1–2개.
5. `N.k 실제 구현`: 이 장의 개념을 현재 공개 구현이 어떻게 하는지. 구현마다 (무엇을 구현하나 / 어디를 읽나: 고정 commit 링크와 함수 이름 / 교과서 모델과 다른 점). 확인한 것만 쓴다.
6. `흔한 오해와 함정`: 2–4개. "오해: …" 한 줄 + 왜 틀렸는지 + 반례 또는 계산.
7. `요약`: 정의와 결과를 5–8개 항목으로. 새 내용 금지.
8. `장 노트`: 이 장이 따른 교과서·논문의 절, 역사, 더 깊이 읽을 곳(이전 판 장 링크 포함).
9. `연습문제`: 5–8개, 난이도 ★/★★/★★★. ★★ 이상 일부는 답을 숨김(`details`).
10. `연습 문제 풀이`: 본문 연습 문제의 풀이.

분량: 장당 본문 1.5만–2.5만 자를 기준으로 삼는다. 본문 절의 텍스트를 공백·HTML 태그·SVG·코드 없이 재며, 개요·요약·장 노트·연습 문제·풀이·형식 증명 자료는 별도로 기록한다. 선택 읽기의 설명 문단은 본문 절에 포함한다. 하한을 맞추려고 내용을 늘리거나 상한을 맞추려고 핵심을 접지 않는다. 깊이는 정의·증명·계산·알고리즘·실제 구현에서 나와야 하며 반복으로 채우지 않는다.

## 4. 문체

- **한다체**(…이다, …한다)로 쓴다. 교과서 문장이다. 독자에게 말 거는 문장은 실습·연습 지시에만 쓴다(…해 보라).
- 정의는 한 문장으로 끝까지 정확하게. 정의한 뒤에는 정의한 말만 쓴다.
- 한 문단은 한 가지 일(정의 해설, 계산, 반례, 전환). 문단 첫 문장이 앞에서 얻은 것을 받아 온다.
- 문단은 완결된 문장 뒤에서 나눈다. 용어를 바꿀 때는 레지스터·분기 목적지·전송 목적지를 문맥으로 구분한다. 편집 후에는 수정 문단과 앞뒤 문단을 이어 읽는다.
- 처음 뜻을 설명하는 문장에서는 용어와 English 표기를 함께 굵게 표시한다. 이후 같은 용어가 반복될 때는 보통 굵기로 쓴다. 정의 상자의 제목은 기존 굵기를 따른다.
- 근거 배지(`ev-*`)는 쓰지 않는다. 숫자의 근거는 예제 본문의 계산·시간표나 장 노트에 둔다. 논문 숫자는 "저자 보고"라고 밝힌다.
- 금지: 수사 질문 연쇄(핵심 질문 상자 하나만 허용), "단순한 X가 아니다" 류 자동 대조문, 장식 형용사(강력한, 우아한, 본질적인), 절 끝 요약 반복, 여정·마법 비유, 이모지, 작성 과정 서술("리뷰에서 확인했다").
- 비유는 장당 많아야 하나. 쓰면 대응 관계와 깨지는 지점을 함께 쓴다.

## 5. 용어 (고정)

| 한국어 (English) | 뜻 |
|---|---|
| 연산 (operation) | 스케줄의 단위. 유닛 하나가 실행하는 일 하나. L0, M0 등 |
| 명령어 (instruction) = bundle | 한 cycle에 발행되는 연산들의 묶음. VLIW에서 명령어 하나 = bundle 하나 (Rau·Fisher의 용법) |
| slot | 명령어 안의 칸. 보통 칸마다 실을 수 있는 연산 종류가 정해짐 |
| 소스 레지스터(src) / 타깃 레지스터(dst) | 읽는 레지스터 / 결과를 쓰는 레지스터. 약자는 source/destination에서 온 src/dst를 유지한다. 분기 목적지·전송 목적지와 구분한다 |
| 발행 (issue) | 연산이 유닛에 들어가 실행을 시작하는 사건. 그 시각이 발행 cycle이다 |
| 기록 (writeback) | 결과를 타깃 레지스터나 메모리에 쓰는 사건. 내부 계산 종료·retirement와 구분한다. UI도 발행/기록으로 표기하며 내부 코드의 필드 이름은 바꾸지 않는다 |
| 지연 (latency) | 발행부터 결과를 읽을 수 있는 첫 cycle까지의 cycle 수 |
| 점유 (occupancy) | 연산이 자원을 붙잡는 cycle 구간 |
| 예약표 (reservation table) | 연산이 발행 후 몇 번째 cycle에 어떤 자원을 얼마나 쓰는지의 표 |
| 스케줄 (schedule) | 각 연산의 발행 cycle을 정한 함수 σ |
| 완료 시간 (makespan) | 모든 연산의 결과와 자원 점유가 끝나는 가장 늦은 시각 |
| 의존 (dependence): 참 의존(RAW), 반의존(WAR), 출력 의존(WAW) | |
| 의존성 그래프 (dependence graph) | |
| 높이 (height), 임계 경로 (critical path), 하한 (lower bound) | |
| 시작 간격 (initiation interval, II), ResMII, RecMII | |
| 반복 거리 (iteration distance) | |
| 수명 (lifetime), MaxLive | |
| 노출 파이프라인 (exposed pipeline), 인터록 (interlock), stall | |
| EQ 모델, LEQ 모델 | HPL-PD 용어 |
| 완료 flag (completion flag), 정적 블록 (static block) | |
| 투기 (speculation), 술어 실행 (predication) | |

## 6. 기호 (모든 장 공통)

| 기호 | 뜻 |
|---|---|
| G = (V, E) | 의존성 그래프. v ∈ V는 연산 |
| σ(v) | v의 발행 cycle (스케줄) |
| ℓ(v) | v의 지연. ℓ(u, v)는 edge 지연(u 발행 뒤 v가 기다려야 하는 최소 cycle 수) |
| d(u, v) | 반복 거리 |
| R, c(r) | 자원 집합, 자원 r의 용량 |
| ρ_v(r, k) | 예약표: v가 발행 k cycle 뒤 자원 r을 쓰는 양 |
| ε(v) | extent: max(ℓ(v), 마지막 점유가 끝나는 offset) |
| T | 완료 시간 |
| II, s(v) | modulo 스케줄: 반복 k의 v는 σ(v, k) = s(v) + k·II |
| λ(v) | 값 v의 수명 길이 (ℓ과 구분) |
| B | 버퍼 수 |
| T_B, δ(v) | 정적 블록의 시작 cycle, 블록 안 연산의 offset |
| ℕ₀ | {0, 1, 2, …}. 새로 쓰는 장은 cycle·횟수·발행 시각의 공역을 ℕ₀로 적는다 |
| Γ = (Blk, Arc, b₀), ops(b), exit, entry | 8장: 제어 흐름 그래프(블록 집합, 제어 edge, 입구), 블록의 연산열(프로그램 순서), 그래프를 떠나는 가상의 블록과 그래프로 들어오는 가상의 블록 |
| Out | 8장: 부분 프로그램을 떠난 뒤의 코드가 읽는 레지스터의 집합(정의 8.1) |
| f(a, b), f(b), Pr(b, c) | 8장: edge 프로파일(지난 횟수, ℕ₀. 프로파일을 나누는 변환 뒤에는 음이 아닌 유리수), 블록 빈도, 분기 확률 f(b, c)/f(b) |
| π, P(π), T(π), T̄ | 8장: 완전한 경로, 경로 확률, 경로의 cycle 수, 기대 cycle Σ P(π)·T(π). T(π)는 정의 2.9의 T를 경로 하나로 좁힌 것 |
| a dom b, c pdom b | 8장: 지배, 후지배(자기 자신 포함) |
| Rg | 8장: 영역(한 번에 스케줄하는 블록 집합) |
| succ*(b), pred*(c), θ | 8장: 가장 잦은 후속(exit 포함)·선행, trace를 늘리는 문턱 확률 |
| τ, κ, h | 8장: trace, 그 trace에서 측면 입구가 있는 첫 블록의 번호(정의 8.11), tail duplication의 사본을 원본으로 보내는 대응(성질 8.3) |
| Δ, Δmax | 8장: tail duplication이 늘린 연산 수와 그 예산 |
| (p) v, nul(v), o_p, p_e | 8장: 술어 연산, 무효화 범위, 술어를 읽는 offset, edge e의 술어 레지스터(정의 8.13). 레지스터 이름 p와 확률 Pr·P는 다른 기호 |
| BSV(b), char(b), K | 8장 선택 읽기: Mahlke 외의 블록 선택값, 블록의 연산 성질 값(≤ 1), issue width를 나타내는 기계 상수. 원문의 표기를 따른 것이고 K는 이 식에서만 쓴다 |
| D(r), L(C), D(C) | 6·9장: 반복 하나의 자원 r 수요(정리 6.1), 순환 C의 지연 합과 거리 합(정리 6.2). D는 괄호 안이 자원인지 순환인지로 구분한다. 9장은 셋을 MII의 세 항(자원 수요, 지연 합, 거리 합)이라 부른다 |
| N₁, N₂, (i, j), (d₁, d₂) | 9장: 2중 루프의 바깥·안쪽 반복 수(ℕ₀), 반복 벡터, 거리 벡터(정의 9.1, 9.2). 깊이 1인 루프는 N과 i. 곱셈 연산 M과 겹치지 않도록 반복 수에 M을 쓰지 않는다 |
| v<sub>I</sub>, U | 9장: 반복 I에서 실행한 연산 v의 인스턴스, unroll-and-jam·펼치기·back-substitution의 배수(≥ 1) |
| g, φ, φ<sub>m</sub>, G<sub>φ</sub> | 9장: 포인터 상수 곱-덧셈의 겹침 거리 dst − src(원소 단위, 정수), 버전 조건과 그 예 g ≤ 0 ∨ g ≥ m, 빠른 판의 그래프(정의 9.5) |
| Ck, (V1)–(V3) | 9장: 데이터 투기의 검사 연산(순환 C와 구분하려고 두 글자로 쓴다), 정의 9.6의 세 조건. 정의 9.6과 성질 9.4에서 투기하는 load는 v, 그 앞 반복의 store는 w다 |
| d, w, v′, ⊕, acc<sub>i</sub>, a<sup>(U)</sup> | 9장: 중복 load 제거의 거리(정의 9.8, 반복 거리 d(u, v)와 같은 뜻), 값을 넘겨주는 연산(store나 load), 지운 load의 값을 읽던 연산(성질 9.7), back-substitution의 연산, 점화식의 i번째 값, 루프 밖의 값 a를 왼쪽부터 U번 ⊕한 값(정의 9.9). 배열 이름 x, a와 겹치지 않게 점화식의 값은 acc로 쓴다 |
| K, κ(v) | 10장: 클러스터의 유한 집합과 클러스터 배정 κ : V → K, 곧 연산 v와 그 값의 위치(정의 10.1, 10.2). 클러스터 이름은 연산 이름 L·M·A·S와 겹치지 않게 0, 1로 쓴다. 8장의 κ(측면 입구가 있는 첫 블록의 번호), 8장 선택 읽기의 K(issue width 상수)와는 다른 기호다 |
| a, b (클러스터) | 10장: K의 원소. R_a, x_{a→b}, cp_{a→b}처럼 첨자로 쓴다 |
| R_a, R_x, R_s, x_{a→b} | 10장: 클러스터 a의 유닛, 방향별 클러스터 간 경로의 집합(용량 ≥ 1, 모든 쌍이 직접 이어진다), 공유 자원(issue, bank), a에서 b로 가는 경로(정의 10.1). 예제 기계의 유닛은 LD0, MUL1처럼 클러스터 번호를 붙이고, bank0·bank1의 숫자는 클러스터와 무관하다. 경로 x_{a→b}와 ℓ_x, m_x, n_x, R_x의 x는 배열 x와 무관하고, R_s의 s는 스케줄 s(v)와 무관하다(표 10.1 캡션). 위젯은 경로를 X0>1처럼 적는다 |
| cp_{a→b}, cp(u), cp(u>b), ℓ_{cp} | 10장: 이동 연산의 종류, 값 u를 다른 클러스터로 옮기는 이동 연산(클러스터가 셋 이상이면 목적지 b를 붙여 cp(u>b)), 그 지연(정의 10.1, 10.3) |
| m_x, ℓ_x | 10장: 연산 하나가 경로로 읽을 수 있는 피연산자 수(이동 연산은 세지 않는다), 경로 읽기가 edge 지연에 더하는 값(정의 10.1). ℓ_x는 기계 상수 하나이고, edge마다 다른 값은 10.5.2절의 ℓ_x(u, v) |
| μ(u, v), G^{κ,μ} | 10장: 클러스터 간 edge의 전달 방식(경로 또는 이동), 배정된 그래프(정의 10.3) |
| ResMII(κ, μ), RecMII(κ, μ), D^{κ,μ}(r), n_{cp}, n_x | 10장: G^{κ,μ}의 두 하한과 반복 하나의 자원 수요, 순환이 지나는 이동·경로 클러스터 간 edge의 수(성질 10.1) |
| M̄, R_u, c̄, ρ̄, D̄(r), ResMII_{M̄} | 10장: 합친 기계, 클러스터마다 복제된 유닛의 집합, 합친 기계의 용량과 예약표(성질 10.2), 합친 기계에서 반복 하나의 수요와 ResMII(10.2절) |
| U, 원소당 cycle | 10장: 펼친 배수와 II / U(개요, 표 10.3). 6.7절·9장의 "원래 반복당"과 같은 양 |
| W, G_W, H, 하한(a), 이동(a), B | 10장: 알고리즘 10.1이 지금까지 배정한 연산의 집합과 그 연산만 남긴 그래프(성질 10.3), 후보 a를 시험 배정한 G_W^{κ,μ}, 그 비용의 두 성분((P)를 어기면 하한 ∞), 복잡도의 RecMII 후보 상한인 H의 지연 합(알고리즘 10.1). 클러스터 변수 b·한도 m_x와 겹치지 않게 b(a), m(a)로 적지 않는다 |

| ℓ<sub>br</sub>, LS, LE, LC | 11장: 분기 지연(양의 정수), hardware loop의 시작·끝 주소와 남은 반복 수. 지연 슬롯 수는 ℓ<sub>br</sub> − 1 |
| M, M′, P (호환) | 11장: 원래 기계·다음 기계·코드. 같은 동적 연산열에서의 레지스터 값 호환과 시간 호환이며 전체 바이너리 호환과 구분 |

## 7. 실행 예제

1–7장: `y[i] = 3·x[i] + 7`, 기계는 본문의 예제 기계 (LD/MUL/ADD/ST 각 1, 지연 2/3/1/1, issue width 4, x·y는 다른 bank, 같은 cycle에서는 쓰기 뒤 읽기). 5장은 본문에 정의한 greedy-trap 그래프도 쓴다.
8장: 조건 루프 `val = x[i]; k = i + 1; if (val > 0) res = val·a; else res = val + b; y[i] = res;`(프로파일 90 : 10). 레지스터 이름은 일반 기호 v, u, w와 겹치지 않게 여러 글자로 쓰고, 이름 바꾸기와 predicate promotion의 새 레지스터는 prod, sum이다. 기계는 위 예제 기계에 BR slot 하나(issue width 5), 비교는 ADD slot·지연 1, 분기는 다음 cycle부터 목적지(delay slot 없음), 기록은 3장의 EQ 모델. 루프 제어는 세지 않는다.
9장: 예제 기계로 예제 4.5의 포인터 상수 곱-덧셈(dst = src + g, may-alias edge S → L ⟨1, 1⟩), GEMV `y[i] += a[i][j] · x[j]`(unroll-and-jam), 예제 4.9 `y[i] = y[i−2] · 3`(중복 load 제거), 표 6.1의 점화식 `acc = acc * a`(back-substitution)를 쓴다. 여기서 acc는 점화식의 값이고 a는 루프 밖의 상수다. 이 a는 GEMV의 배열 a와 문맥이 다르다. versioning과 데이터 투기는 분기가 필요하므로 8장의 기계를 쓰고, 검사 Ck는 BR slot·지연 1이며 실패하면 안전한 판으로 분기한다. 연산 이름은 L, M, A, S, Ck, Lx, La<sub>u</sub>, Ly, Ld, St, R이고 일반 기호 v, u, w, C와 겹치지 않는다. versioning 검사의 레지스터는 g, t, p다(반복 거리 d와 겹치지 않게).
10장: 예제 기계를 두 벌 둔 두 클러스터 기계(클러스터 0·1, 유닛 LD0 … ST1, 공유 issue 8과 bank0·bank1, 방향마다 경로 용량 1, 이동 연산은 경로와 issue만 쓰고 지연 1, 경로 읽기는 연산당 하나). 루프는 상수 곱-덧셈와 내적 `sum += x[i]·y[i]`(연산 Lx, Ly, M, A. 누산 변수를 s(v)와 겹치지 않게 sum으로 쓴다)이고, 두 번 펼친 둘째 원소의 연산은 프라임(L′, A′)으로 적는다. 클러스터 이름을 숫자로 써서 연산 이름과 겹치지 않게 한다. 수치는 `CONTRACT.md` §4의 10장 행이다.
12–14장: 타일 k마다 L(DMA load 4) → T(tensor 6) → V(vector 2) → S(DMA store 3), 버퍼 2개.
숫자는 `CONTRACT.md` §4의 예제 조건과 각 장의 계산·시간표에 있는 값만 쓴다. 7장의 레지스터 수는 세 계약을 구분한다: 발행 계약(발행 cycle부터) 9, LEQ(발행 다음 cycle부터) 6, EQ(기록 cycle부터) 3.

## 8. HTML

`course/_template.html`을 바탕으로, `<article class="content book">`. 구성 요소 클래스: `.crux`, `.def`, `.prop`(+ `p.proof`), `.example`, `.algo`, `.aside`, `.practice`, `figure.diagram`, `table.sched`, `ol.pitfalls`, `ol.chapter-exercises`, `.solutions`, `.notes`. 머리글: `<span class="head">정의 2.1 (지연, latency)</span>`. 절 제목: `<h2 id="…"><span class="sec">2.1</span>연산의 시간</h2>`. 외부 스크립트·폰트 금지. 그림은 인라인 SVG, 색은 CSS 변수.

11장: 같은 포인터 상수 곱-덧셈를 기본형(연산 8개·ADD 수요 4·BR 추가)과 post-increment+hardware loop형(연산 4개·ADD 수요 1)으로 비교한다. 발행 폭은 두 형식 모두 4다. BR 지연은 1이며, 실제 제어 흐름의 진입·탈출 비용과 자원 모델의 하한은 구분한다. 세대 교체 재생은 반복별 분리 레지스터를 쓰고 MUL 지연 3→4를 검사한다.
