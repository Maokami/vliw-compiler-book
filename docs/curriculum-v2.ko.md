# VLIW 컴파일러 교과서 커리큘럼 v2.0 (5부 · 15장 + 부록 A·B)

이 문서는 《VLIW 컴파일러: 기계 모델에서 분기·루프·가속기까지》(`course/`)의 전체 교육과정, 3단계 내비게이션 지도, 4대 읽기 경로, 하드웨어–컴파일러 실행 계약 대조표, 검증된 실행 예제 수치 원장을 정리한 정본 커리큘럼 문서다. 장별 집필·문체·수식·도식·플랫폼 표준은 [`docs/style-guide-v2.ko.md`](style-guide-v2.ko.md), 고정 용어·기호와 검증 수치 계약은 [`course/BOOKSTYLE.md`](../course/BOOKSTYLE.md)와 [`course/CONTRACT.md`](../course/CONTRACT.md)를 함께 따른다.

---

## 1. 대상 독자와 중심 질문

### 1.1 대상 독자
- **선수 지식**: 중간 표현(IR·SSA), 기본 블록(basic block), 제어 흐름 그래프(CFG), 컴파일러 패스(pass) 구조를 아는 컴파일러·시스템·하드웨어 엔지니어. VLIW와 명령 스케줄링은 처음부터 정의하고 전개한다.
- **학습 목표**:
  1. DSP·임베디드 VLIW, EPIC, 그리고 DMA·벡터·텐서 엔진을 함께 제어하는 AI 가속기의 VLIW 코어에 대해 **시간·자원·가시성 계약**을 정식으로 명세한다.
  2. 블록 하한과 루프 하한(`MII = max(ResMII, RecMII)`), 클러스터 하한(`ResMII(κ, μ)`, `RecMII(κ, μ)`), 타일 파이프라인 하한(`II_tile`, 버퍼 수 `B ≥ ⌈H / II_tile⌉`)을 계산하고 스케줄·레지스터 수명·유한 큐 진행성을 검증한다.
  3. 공개 컴파일러(LLVM `ScheduleDAGInstrs`·`MachineScheduler`·`DFAPacketizer`·`MachinePipeliner`, GCC DFA·SMS, AMD Peano/MLIR-AIE/AIR, CompCert KVX)의 소스 코드와 진단 출력을 교과서 모델과 대조한다.

### 1.2 중심 질문
> **어떤 시간·자원·가시성 계약이 있어야 컴파일러가 병렬 실행을 안전하게, 그리고 하드웨어 하한에 가깝게 구성할 수 있는가?**

### 1.3 불변 제약 (`BOOKSTYLE.md` · `CONTRACT.md` 100% 보존)
- **정본 경로**: `course/index.html`, `course/ch01-ilp.html`–`course/ch15-sota.html`, `course/apA-walkthrough.html`, `course/apB-hexagon.html`, `course/cheatsheet.html`, `course/glossary.html`, `course/references.html`. 구판(`course/01-why-vliw.html`–`course/13-research.html`)은 참고용 아카이브로 보존한다.
- **문체와 표기**: `한다체` 교과서 문장(`BOOKSTYLE.md` §4), 고정 용어(§5), 공통 기호(§6)를 모든 장에서 일관되게 유지한다.
- **검증된 수치 보존**: `CONTRACT.md` §4와 `course/tests/test_core.js`, `course/tests/test_accel.js`, `tests/test_appendix_models.py`가 검증하는 cycle 수, `II`, `ResMII`, `RecMII`, `MaxLive`(`9 / 6 / 3`), 타일 완료 시간(`45 / 49 / 70`, `64` / `58`), 큐 교착 조건, Hexagon 동적 packet 수(`2N + 2`, `4N + 3`)는 임의로 바꾸거나 새 수치를 지어내지 않는다.

---

## 2. 3단계 내비게이션과 4대 목적별 읽기 경로

독자가 15개 본편 장과 2개 부록 사이에서 현재 위치와 선수 조건을 잃지 않도록 세 층위의 지도를 둔다.

1. **레벨 1 · 책 첫 화면 (`course/index.html`)**:
   - 프로세서 설계 흐름 연표(그림 0.1)와 VLIW/가속기 제어 코어의 위치
   - **하드웨어–컴파일러 계약 총괄 대조표**(기계 가정 vs 컴파일러 의무 vs 위반 시 실패 양상 vs SOTA 공개 구현 패스)
   - **4대 목적별 읽기 경로 카드** 및 전권·부별 A4 인쇄용 PDF 내려받기 배너
2. **레벨 2 · 부별 로드맵과 참고 지도 (`course/index.html#toc`, `cheatsheet.html`, `glossary.html`)**:
   - 5개 부(기계 → 블록과 루프 → 일반 VLIW 확장 → 가속기 → 신뢰와 현재)와 부록 A·B의 입출력 연결(`cheatsheet.html` 그림 S.1)
3. **레벨 3 · 장 첫머리 안내 카드 (`.chapter-guide`) + 새 용어·기호 표 (`.key-terms`)**:
   - 모든 장(`ch01`–`ch15`, `apA`, `apB`) 첫머리에 3줄 위치 카드(`이 장에서.` · `선수 지식.` · `이어지는 내용.`)와 4열 핵심 용어·기호 표(`용어 | 기호 | 뜻 | 첫 등장`)를 배치한다.

### 4대 목적별 읽기 경로

| 경로 | 대상 독자 | 권장 순서 | 핵심 도달 목표 |
|---|---|---|---|
| **1. 일반 VLIW 컴파일러** | DSP·임베디드·클러스터 VLIW 백엔드 개발자 | `1–7장 → 8–11장 → 14장 → 15장` (`부록 A·B` 연계) | 기본 블록·루프 파이프라이닝 위에 superblock/hyperblock, 루프 변환·데이터 투기, 클러스터 배정, ISA·세대 호환과 검증기를 연결 |
| **2. AI·텐서 가속기 컴파일러** | DMA·텐서·벡터 엔진 제어 컴파일러 개발자 | `1–7장 → 12–13장 → 14장 → 15장` (`8–11장`은 선택) | 연산 수준 예약표·수명 원리를 타일 더블 버퍼링(`45 / 49 / 70`), 완료 flag·정적 블록(`T_B + δ`), 유한 큐 진행성 검증으로 확장 |
| **3. 하드웨어 아키텍처 검토** | ISA·파이프라인·메모리·동기화 설계자 | `1 → 2 → 3 → 6 → 10 → 11 → 12 → 13 → 14장` | 지연 vs 점유, 노출 파이프라인 vs 인터록, EQ vs LEQ(`9 / 6 / 3`), 클러스터 경로, 코드 밀도·세대 호환, 버퍼·FIFO 깊이를 정량 평가 |
| **4. Hexagon 실전 패킷 실습** | 실제 LLVM 백엔드 출력과 MIR 검증을 익히려는 개발자 | `1–7장 → 부록 A → 14.2·15.1절 → 부록 B` | 예제 ISA 손계산(부록 A)과 LLVM 21.1.8 Hexagon v60의 MIR·remark·`.new` packet·spill·`-verify-machineinstrs` 손상 실험(부록 B) 대조 |

> **선행 분리 규칙**: 12–13장(제4부 가속기)은 1–7장만 전제하며 8–11장의 정의나 예제를 필수 전제로 삼지 않는다. 14장에서 12–13장 타일 예제를 쓰는 절(예제 14.3, 14.6절, 표 14.1의 가속기 행)은 선행 조건을 명시한다.

---

## 3. 하드웨어–컴파일러 계약 총괄 매트릭스

VLIW와 가속기 컴파일러의 모든 패스는 하드웨어가 보장하는 약속과 컴파일러가 증명해야 하는 불변식의 쌍으로 작동한다.

| 계층 · 장 | 하드웨어 가정 (Hardware Assumption) | 컴파일러 의무 (Compiler Obligation) | 계약 위반 시 실패 양상 (Failure Mode) | 공개 구현 · 검증 패스 (SOTA) |
|---|---|---|---|---|
| **발행·예약표** (1–2장) | 슬롯별 연산 종류, 지연 `ℓ(v)`, 예약표 `ρ_v(r, k)`, 용량 `c(r)` | 모든 의존 `(D)` `σ(v) − σ(u) ≥ ℓ(u,v)`와 모든 자원 `(R)` 준수 | 구조 충돌(포트·유닛 과다 구동) 또는 준비 전 피연산자 사용 | LLVM `SchedMachineModel`, GCC `define_insn_reservation` |
| **파이프라인 가시성·정지** (3장) | 노출 파이프라인 / 인터록 범위, EQ vs LEQ 기록 창, stall 동결 범위, packet 인코딩 | 노출된 hazard의 정적 제거, 다중 대입 시 interrupt·부분 stall 금지, 합법 template/stop bit 생성 | 노출 구간에서 이전 레지스터 값 오독(묵시적 오답), 부분 stall 시 기록 순서 역전 | TI C6000 `NOP n`·SPLOOP, Hexagon packetizer, Kalray KVX interlock |
| **의존성 그래프** (4장) | 레지스터·메모리 순서 의미, bank 분리/공유 구조 | RAW/WAR/WAW 및 may-alias 메모리 edge, 루프 반복 거리 `⟨ℓ, d⟩` 빠짐없이 보존 | alias 누락 시 store 이전 load 실행으로 메모리 값 손상 | LLVM `ScheduleDAGInstrs`, `LoopAccessAnalysis` |
| **기본 블록 스케줄링** (5장) | 유한 상태 자원 전이와 packet 슬롯 규칙 | `Ready(t)` 불변식 유지, DFA/예약표 충돌 없는 발행 시각 배정 | 탐욕적 선택의 임계 자원 선점(greedy-trap: 합법이나 `8 > 7` 비최적) | LLVM `MachineScheduler` (`GenericScheduler`), `DFAPacketizer` |
| **루프 파이프라이닝** (6장) | 주기적 반복 발행과 루프 제어 | `MII = max(ResMII, RecMII)` 이상에서 `(D_II)`·MRT `(R_II)` 만족 및 prologue/kernel/epilogue 정합 생성 | MRT residue 충돌, 순환 지연 위반, 짧은 반복 count에서 여분 store 실행 | LLVM `MachinePipeliner`·`ModuloScheduleExpander`, GCC SMS, Peano |
| **레지스터 수명·회전** (7장) | 발행 / LEQ / EQ 기록 시점과 물리 레지스터 파일(또는 회전 레지스터) | 수명 구간 간섭 배제(`MaxLive` `9 / 6 / 3`), `λ > II`일 때 MVE(`K = max⌈λ/II⌉`) 또는 회전 배정 | 대기 중 쓰기 덮어쓰기, `λ > II` 미펼침 시 다음 반복이 현재 반복 값을 파괴 | LLVM `RegPressureTracker`, `RegisterClassInfo`, Unison |
| **분기를 넘는 영역** (8장) | 분기 지연, 술어 레지스터 의미(`(p) v`), 투기 예외 억제 여부 | `Out` 생존 집합과 경로별 메모리·예외 관찰 보존(이름 바꾸기, 보정 코드, 술어 승격) | 측면 출구 레지스터 오염, 투기한 명령의 잘못된 트랩, 같은 cycle 두 쓰기 충돌 | GCC `tracer`·`sel-sched`, LLVM `HexagonEarlyIfConv`, CompCert RTLpath |
| **루프 변환·메모리 투기** (9장) | 런타임 주소 충돌 감지기(ALAT 등) 또는 조건 분기 | 버전 조건 `φ`, 투기 조건 `(V1)–(V3)`, unroll-and-jam 거리 벡터 사전순 양수(`d′ ⪰ 0`), 결합법칙 확인 | 역전된 거리 벡터로 미래 값 덮어쓰기, 부동소수점 재결합 오차, 놓친 alias 충돌 | LLVM `LoopVersioning`, `LoopUnrollAndJam`, GCC IA-64 speculation |
| **클러스터 분할** (10장) | 분할 레지스터 파일 `R_a`, 클러스터 간 경로 `x_{a→b}` 용량과 연산당 한도 `m_x` | 배정 `κ`와 전달 `μ`(경로 읽기 vs 이동 연산 `cp`)가 피연산자 한도 `(P)`와 `G^{κ,μ}`의 `(D_II)·(R_II)` 충족 | 한 연산의 원격 피연산자 초과(`operand_violation`), 순환 위 과도한 cross-cluster 복사로 `RecMII` 급증 | GCC `c6x` side 배정, TI C6000 cross path(`1X`/`2X`) |
| **ISA·세대 호환** (11장) | 분기 지연 `ℓ_br`, hardware loop(`LS/LE/LC`), 차세대 유닛 지연 `M′` | `ℓ_br − 1` 지연 슬롯 준수, `N = 0` 우회 보장, 노출 코드의 세대 교체 시 시간 호환 재검증 | `N = 0`에서 hardware loop 언더플로, 차세대 코어(`MUL 3 → 4`)에서 기록 전 읽기 발생 | LLVM `HardwareLoops`·`HexagonHardwareLoops`, TI SPLOOP |
| **가속기 타일·비동기 제어** (12–13장) | 독립 DMA/TENSOR/VECTOR 엔진, 스크래치패드 버퍼 `B`, 완료 flag, 유한 깊이 FIFO 큐 | 데이터 준비 edge + 버퍼 재사용 edge(`T(k) → L(k+B)`) 보존, `T_B + δ(v)` 정적 블록 동결 계약, 큐 투입 순서 보장 | 재사용 edge 누락 시 입력 타일 덮어쓰기, 지연 jitter에서 정적 계획 순서 역전, 깊이 1 FIFO 교착(deadlock) | MLIR-AIR async token, MLIR-AIE DMA/lock, TPU sync flag, Groq TSP |
| **독립 검증·최적 탐색** (14–15장) | 참조 의미론과 기계 상태 전이 규칙 | 스케줄러와 분리된 검사기(값 수명 포함)·translation validation, 최적 탐색 상태(`optimal/feasible/infeasible/unknown`) 구분 | 실행 구간 겹침만 검사해 값 수명 파괴(gap 버그) 통과, 예산 소진 해를 최적으로 오인 | CompCert KVX validator, Unison ILP/CP, Peano Z3, Exo 2, Filament |

---

## 4. 전권 구성표 (5부 · 15장 + 부록 A·B)

각 장의 대표 수식(`annotated-formula`), 필수 개념 대조표, 인터랙티브 위젯, 기준 문헌·공개 구현은 다음과 같다.

### 제1부 · 기계 (1–3장)

| 장 | 파일 | 제목 | 대표 해부 수식 (`annotated-formula`) | 핵심 개념 대조표 | 위젯 | 기준 이론 및 SOTA 구현 |
|---|---|---|---|---|---|---|
| **1** | `ch01-ilp.html` | 명령 수준 병렬성과 VLIW | 겹친 실행 완료 시간 `T(N) = N + 6`과 평균 발행률 `4N / (N + 6)` | 순차 실행 vs 슈퍼스칼라 vs VLIW vs EPIC의 책임 분담 | `axpy` | Rau·Fisher 1993; FFY 2장; H&P 3장·부록 H / TPU v2·v3, AIE, Hexagon |
| **2** | `ch02-machine.html` | 기계 모델: 지연·점유·예약표 | 합법 스케줄 조건 `(D)·(R)`, extent `ε(v)`와 완료 시간 `T = max_v(σ(v)+ε(v))` | 지연(`ℓ`) vs 점유(`ρ`) vs extent(`ε`) 및 금지 거리 | `axpy`, `data-reservation-demo` | Dragon Book 10.1–10.2; Kogge 1981 / LLVM `SchedMachineModel`, GCC DFA |
| **3** | `ch03-contract.html` | 하드웨어와 컴파일러의 계약 | 지연 기술자 읽기·기록 창과 EQ(`{ℓ}`) vs LEQ(`[1, ℓ]`) 안전 구간 | 노출 파이프라인 vs 인터록, 전체 동결 vs 발행만 정지, EQ vs LEQ, 5종 인코딩 | `axpy`, `encoding` | HPL-PD; Schlansker·Rau 2000 / TI C6000, Kalray KVX, Hexagon, TPU |

### 제2부 · 블록과 루프 (4–7장)

| 장 | 파일 | 제목 | 대표 해부 수식 (`annotated-formula`) | 핵심 개념 대조표 | 위젯 | 기준 이론 및 SOTA 구현 |
|---|---|---|---|---|---|---|
| **4** | `ch04-deps.html` | 의존성 그래프 | 경로 높이 재귀식 `h(v) = max(ε(v), max(ℓ(v,w)+h(w)))`와 하한 `T ≥ max h(v)` | 레지스터 의존(RAW/WAR/WAW) vs 메모리 alias 의존 vs 자원(bank) 경합 | `greedy` | Dragon Book 10.2; Allen·Kennedy 2장 / LLVM `ScheduleDAGInstrs` |
| **5** | `ch05-list.html` | List scheduling | `Ready(t)` 준비 집합 불변식과 우선순위·자원 자동기계 전이 | 우선순위 규칙 비교, top-down vs bottom-up, non-delay(8) vs 최적(7) | `axpy`, `greedy` | Dragon Book 10.3; Müller 1993; Bala·Rubin 1995 / LLVM `MachineScheduler`, `DFAPacketizer` |
| **6** | `ch06-modulo.html` | Modulo scheduling | 주기 의존 부등식 `s(v) − s(u) ≥ ℓ − d·II`와 `MII = max(ResMII, RecMII)` | 기본 블록 list scheduling vs modulo scheduling(MRT, prologue/kernel/epilogue) | `modulo` (×2) | Allan 외 1995; Lam 1988; Rau 1994; Llosa 외 1996 / LLVM `MachinePipeliner`, GCC SMS, Peano |
| **7** | `ch07-registers.html` | 레지스터와 값의 수명 | 세 수명 계약 `[start(v), end(v))`의 `MaxLive` (`9 / 6 / 3`)와 MVE 배수 `max⌈λ/II⌉` | 발행 계약(9) vs LEQ(6) vs EQ(3), prepass vs postpass, MVE vs 회전 레지스터 | `lifetimes`, `modulo` | Rau 외 1992; Goodman·Hsu 1988 / LLVM 압력 추적, Unison |

### 제3부 · 일반 VLIW 확장 (8–11장)

| 장 | 파일 | 제목 | 대표 해부 수식 (`annotated-formula`) | 핵심 개념 대조표 | 위젯 | 기준 이론 및 SOTA 구현 |
|---|---|---|---|---|---|---|
| **8** | `ch08-regions.html` | 분기를 넘는 스케줄링 | 프로파일 기대 실행 시간 `T̄ = Σ_π P(π)·T(π)`와 영역 관찰 보존 조건 | 블록 단위 vs trace vs superblock(tail duplication) vs hyperblock(if-conversion) | `regions` | Fisher 1981; Hwu 외 1993; Mahlke 외 1992 / GCC `tracer`, LLVM `HexagonEarlyIfConv`, CompCert |
| **9** | `ch09-loops.html` | 루프 변환과 메모리 의존 | 데이터 투기 합법 조건 `(V1)–(V3)`와 루프 변환 뒤 `MII` 세 항(`D(r), L(C), D(C)`) 변화 | `restrict` vs loop versioning(`φ_m`) vs 데이터 투기(`Ck`/ALAT), 4종 루프 변환 효과 | `modulo` (`loops` ×2) | Allan 외 1995; Rau·Fisher 1993 / LLVM `LoopVersioning`·`LoopUnrollAndJam`, GCC IA-64 |
| **10** | `ch10-clusters.html` | 클러스터 VLIW | 클러스터 배정 그래프 하한 `ResMII(κ, μ)`, `RecMII(κ, μ)`와 순환 이동 비용 `n_{cp}·ℓ_{cp} + n_x·ℓ_x` | 한 클러스터 vs 누산기 분할 vs load 분할 vs 누산값 이동, 이동 연산 vs 경로 읽기 | `clusters` | Ellis 1986; FFY 4·8장; Özer 외 1998 / GCC `c6x`, TI C6000 cross path |
| **11** | `ch11-isa.html` | ISA 지원: 분기·루프 제어·명령어 선택·코드 크기·세대 호환 | ISA 선택에 따른 완료 시간 `T(N) = II·(N − 1) + len`과 세대 교체 시간 호환 부등식 | 기본형 ISA(II=4) vs 확장형 ISA(post-inc + HW loop, II=1), 값 호환 vs 시간 호환 | `isa` | HPL-PD §3.2·§11 / LLVM `HardwareLoops`, Hexagon V73, TI SPLOOP |

### 제4부 · 가속기 (12–13장)

| 장 | 파일 | 제목 | 대표 해부 수식 (`annotated-formula`) | 핵심 개념 대조표 | 위젯 | 기준 이론 및 SOTA 구현 |
|---|---|---|---|---|---|---|
| **12** | `ch12-tiles.html` | 타일 파이프라인과 버퍼 | 타일 주기 하한 `II_tile ≥ max_e Σ 점유`, 최소 버퍼 수 `B ≥ ⌈H / II_tile⌉`, 공유 DMA 최적 하한 `49` | 연산 수준 modulo(6–7장) vs 타일 파이프라인(엔진·스크래치패드·두 종류 edge) | `tiles` (×4) | Smith 1982; Moreau 외 VTA / MLIR-AIR·AIE, TPU DMA, Groq TSP |
| **13** | `ch13-async.html` | 가변 지연·완료 flag·정적 블록 | 정적 블록 발행 식 `start(v) = T_B(k) + δ(v)`와 블록 시작 조건 `T_B(k)` | 순수 정적 시간표 vs 완료 토큰 동적 스케줄 vs flag 결합 정적 블록, 안전성 vs 진행성 | `tiles` (×2), `blockflag`, `queues` | VTA queue; TPU sync flag; Piezo / MLIR-AIE lock, MLIR-AIR token |

### 제5부 · 신뢰와 현재 (14–15장) 및 부록 A·B

| 장 | 파일 | 제목 | 대표 해부 수식 (`annotated-formula`) | 핵심 개념 대조표 | 위젯 | 기준 이론 및 SOTA 구현 |
|---|---|---|---|---|---|---|
| **14** | `ch14-trust.html` | 검증과 최적성 | 시간 색인 ILP 제약식(`Σ_t x_{v,t} = 1`, 의존·자원 누적 부등식)과 검증기 시뮬레이션 정합식 | 구간 겹침 검사 vs 값 수명 검사 vs translation validation, 탐색 결과 4상태 | `greedy`, `tiles` | Wilken 외 2000; Unison 2019; Six 외 2020·2022 / CompCert KVX, Peano Z3 |
| **15** | `ch15-sota.html` | 공개 구현과 연구 지도 | 컴파일러 진단 3단 대조 부등식 `MII ≤ II_reported ≤ 동적 패킷 비율` | 공개 코드베이스별 기계 모델·스케줄러·패킷화 대응표 및 "schedule"의 4층위 연구 지도 | `modulo`, `encoding` | LLVM, GCC, Peano/MLIR-AIE, Exo 2, Halide, Filament, TauLang, Isaria |
| **부록 A** | `apA-walkthrough.html` | 커널 하나를 끝까지 | MVE 펼친 루프의 완료 시간·나머지 반복 분리 비용과 코드 크기 식 | 레지스터 예산·수명 계약·반복 수(`N = 100` vs `N = 8`)별 코드 선택 대조표 | — | 3·4·6·7·11장 통합 손계산 검증(`tests/test_appendix_models.py`) |
| **부록 B** | `apB-hexagon.html` | 종합 실습: C에서 Hexagon packet까지 | 동적 패킷 수 `3 + 2(N − 1) + 1 = 2N + 2 = (N + SC − 1)·II` | 기본 컴파일(`normal.s`, 2 packet) vs 할당 제한 실험(`stress.s`, 4 packet, 16B spill) | — | LLVM 21.1.8 Hexagon v60 실측 MIR·remark·packet(`course/labs/hexagon21`) |

---

## 5. 플랫폼·출판 아키텍처 요약

1. **엄격한 TypeScript 단일 소스(`ts/**/*.ts` → `course/assets/*.js`, `tools/pages/*.js`, `app/*.js`, `reader-intake/worker.mjs`, `tools/*.mjs`)**:
   - 모든 브라우저 위젯·엔진·독자 도구·Cloudflare Worker·빌드 도구는 `tsconfig.json`(`strict: true`) 아래에서 타입 검사를 거치며, `node ts/build.ts`가 기존 `.js`/`.mjs` 경로로 결정론적 번들을 생성한다.
2. **반응형 3단 편집 레이아웃과 독자 학습 도구(`tools/pages/textbook-ui.css`, `ui-next.ts`)**:
   - 좌측 목차 사이드바 + 중앙 본문(`--measure: clamp(48rem, 55vw, 55rem)`) + 우측 `.context-lane`(절 scrollspy 및 현재 화면 개인 메모 레일) + 본문 우측 여백 문단 도구 모음.
   - OS 설정과 독립된 3모드 테마(`시스템` / `라이트` / `다크`, `html[data-textbook-dark]`), 4색 하이라이트·개인 메모(Markdown/JSON 백업), `⌘K` 통합 검색 팔레트, 상호 참조 미리보기(`xref-preview`), 용어 팝오버(`term-popover`), 표지 이어 읽기 칩을 제공한다.
3. **질문·정정 작성기(Composer) 및 D1 공동 편집 호환**:
   - 진행 표시줄, 미전송 닫기 3선택 보호창, 멱등 재시도(`attempt.id`), 30일 로컬 문단 접수증(`.reader-local-receipt`)을 제공하며 기존 D1 메모·제안 기능과 충돌 없이 공존한다.
4. **2-Pass A4 인쇄용 PDF 출판(`tools/print_book.py`, `.github/workflows/build-pdfs.yml`)**:
   - 전권(`vliw-book-ko.pdf`)과 제1–5부(`vliw-part1-ko.pdf`–`vliw-part5-ko.pdf`), 부록(`vliw-appendix-ko.pdf`)을 2-pass 페이지 번호 측정과 3단계 PDF 북마크로 빌드해 `pdf-latest` 릴리스로 배포한다.
