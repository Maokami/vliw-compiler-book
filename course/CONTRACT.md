# VLIW 컴파일러 교재(course/) 작성 계약

이 파일은 `course/` HTML 교재를 쓰는 모든 작성자(사람·agent)가 따르는 단일 계약이다. 기존 `docs/chapters/*.md`는 압축된 요약본이고, `course/`는 같은 toy 프로젝트를 바탕으로 **설명을 충분히 펼치고 직접 조작할 수 있게 만든 교재**다.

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
- 근거 층위를 태그로 구분한다: `<span class="ev ev-def">정의</span>`, `ev-calc`(계산), `ev-toy`(toy 실행), `ev-paper`(논문 보고), `ev-src`(소스 확인), `ev-interp`(해석). 모든 문장에 붙이지 말고, 숫자·성능·구현 주장에 붙인다.
- 금지: 자동 대조문 반복("A는 단순한 X가 아니다"), 근거 없는 `강력한/우아한/본질적인`, 수사 질문 연쇄, 절마다 "정리하면", 가짜 경험담, 여정 비유, 이모지.
- 예측 여백: 이름·답을 주기 전에 `<details class="predict">`로 독자가 먼저 계산하게 한다. 장마다 2~4개.
- 결론은 소제목 재나열 금지. 처음 질문을 이제 어떻게 다르게 보는지.
- 말투: 합니다체. 차분하고 정확하게. 한국어 정서법 준수.

## 3. 용어표 (고정)

| 표기 | 뜻 (이 교재의 계약) |
|---|---|
| 발행(issue) | 명령이 실행 유닛에 들어가는 cycle |
| 완료(commit) / 결과 지연(latency) | issue부터 결과가 목적지에 기록되어 소비자가 읽을 수 있을 때까지의 cycle 수 |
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

## 4. 실행 예제와 검증된 숫자 (toy 실행, 2026-11-11 재실행)

toy 기계(`vliw_lab/model.py tiny_machine`): issue width 4, slot LD/MUL/ADD/ST 각 1, latency load 2, mul 3, add 1, store 1, copy 1(ADD 사용). bank x→bank0, y→bank1(shared면 둘 다 bank0, 각 1포트). cycle t에 **완료를 먼저 commit한 뒤 새 명령이 입력을 읽는다**(write-before-read). 같은 packet 안 forwarding 없음.

| 명령 | 결과 |
|---|---|
| `axpy --n 8` | makespan 14, 반복 i는 L=i, M=i+2, A=i+5, S=i+6. y=[10,13,…,31]. 보수적 register pressure 9 |
| `axpy --n 8 --algorithm serial` | 56 |
| `axpy --n 12 --shared-memory` | 24 (load 12개가 먼저 bank0을 차지, store가 뒤로 밀림), pressure 14 |
| `axpy --n 8 --mul-interval 3` | 28 |
| `axpy --registers 8` | 거부: cycle 6에서 9개 필요 |
| `modulo` | II=1, s={L:0,M:2,A:5,S:6}, ResMII 1, RecMII 0, nodes 4, rate_optimal |
| `modulo --shared-memory` | II=2, s={L:0,M:2,A:5,S:7}, ResMII 2 |
| `modulo --kernel recurrence` | II=3, RecMII 3 (R→R latency 3, distance 1) |
| `modulo --mul-interval 3` | II=3, ResMII 3 |
| `modulo --max-stages 4` | II=2, rate_optimal=false (window = max_stages·II−1 = 3 < 6) |
| `modulo --max-ii 1 --max-stages 2` | no_solution_in_window |
| `compile greedy-trap --algorithm list` | 8: {n0}{n2}{n1,n3}{n5}{n4}{s0}{s2}{s1}. y=[4,2,2] |
| `compile greedy-trap --algorithm exact` | 7, optimal, lower=7 upper=7 nodes=31: {n2}{n0,n3}{n1,n5}{n4}{s0}{s2}{s1} |
| `… exact --budget 0` | budget_exhausted lower=6 upper=8, incumbent 8 |
| `accelerator --mode static` | 45. tensor 시작 4,10,16,22,28,34 |
| `accelerator --shared-dma` | 49. L2 [10,14)가 DMA를 먼저 차지 → S0 [14,17) → T2 [17,23) |
| `accelerator --buffers 1` | 70 |
| `accelerator --buffers 3` | 45 |
| `accelerator --drop-reuse` | 거부: buffer lifetime conflict T0, L2 on x0 |
| `accelerator --mode static --jitter` | 거부: completion token L0→T0 done=9, start=4 |
| `accelerator --mode tokens --jitter --seed 7` | 64, 수치 검사 PASS |
| `queues --depth 1` | deadlock at 0 (A0 waits B0; producer blocked at A1) |
| `queues --depth 2` | completed in 3 |
| `queues --depth 1 --producer-first` | 순서 B0,A0,A1 → completed in 3 |

추가로 확인된 사실(독립 리뷰가 지적하고 실행으로 재현):
- `validate_timeline()`은 작업 **실행 구간의 겹침**만 본다. L0[0,4) x0 쓰기, L1[4,8) x0 덮어쓰기, T0[8,14) x0 읽기 timeline은 정적 검사를 통과하고 `execute_tiles()`의 tile tag 검사에서 `stale/unavailable tile in x0`로 거부된다. 버퍼 값의 수명 [정의 시작, 마지막 사용 끝]을 보는 검사가 빠져 있다.
- toy register 계약은 목적지를 issue부터 잡는다(LEQ에 가까운 보수 계약) → AXPY 9개. EQ 의미론 + 같은 cycle write-before-read + 동일 목적지 pending write 허용이면 중간값 3개로 같은 스케줄이 돈다. 이것을 특정 하드웨어의 실제 요구량으로 옮기면 안 된다.
- shared DMA에서 S0를 L2보다 먼저 보내는 한 지점 교체는 L2 [15,19), S0 [12,15), T2 시작 19, 전체 51 cycle → 49보다 나쁨. 입력 준비와 출력 해제를 함께 봐야 한다.
- **49는 이 task graph에서 최적이다**(2026-11-11 c4 증명, lead 검토): `tile_tasks(shared_dma=True)`, B=2, 고정 duration, 비선점 엔진, toy의 reuse edge 그대로. τ=마지막으로 시작하는 tensor T_j의 시작. (1) j≤3이면 T_{j+2}가 S_j→V_j→T_j를 기다려 τ 뒤에 시작 → j∈{4,5}. (2) τ 전에 load 6개(24)와 S0..S3(12, reuse edge S_i→T_{i+2})가 끝나야 함 → DMA 일 36. (3) [0,10)에는 L0·L1만 가능(L2·L3는 T0/T1 완료 ≥10, store는 ≥12) → DMA 유휴 ≥2. 따라서 τ≥38, makespan ≥ τ+6+2+3 = 49. 924개 DMA interleaving 전수 계산에서도 최소 49. 버퍼 배정·reuse edge·duration·선점 여부가 바뀌면 다시 따져야 한다. "15+5×7=50"은 하한이 아니다.
- 위젯(JS) 고유 숫자(2026-11-11 w-accel, Python 교차 검증): tiles shared+`store 우선` = 49(소스 순서와 동일 — L·S가 동시에 준비된 순간이 없음; 51은 DMA를 일부러 비우는 delay schedule). 위젯 jitter PRNG는 toy와 다름: static+jitter seed 7 첫 위반 `L1->T1 done=15, start=10`, tokens+jitter seed 7 = 58(toy CLI는 64). blockflag 기본값: flag 48 cycle·stall 12·위반 0, 정적 계획 위반 4건(블록 2–5). queues pipeline preset: 그대로 depth 1·2 deadlock@3, depth 3 completed 7; producer-first depth 1 completed 6.
- core 위젯 고유 숫자(w-core, Python 교차 검증): modulo axpy MaxLive/MVE = 9/4(issue부터), 3/1(commit부터). dot: ResMII 2, RecMII 1, II 2, s={Lx0,Ly1,M3,A6}, MaxLive/MVE 7/2(leq), 3/1(eq). greedy exact: horizon 6 불가능(4 nodes), 7 발견(27 nodes). encoding demo: 압축 없음 20, op 7, nop 13, wait-N 13, mask 11, stop bit 8(+8 bit), template 8. modulo 컨트롤 라벨: kernel, stage 상한, II 상한, 탐색 예산, 펼칠 반복, 수명 계약.
- modulo 탐색창 제한은 사용자 제약(stage 상한)과 탐색 제한의 구분 문제다. prologue/kernel/epilogue 생성, MaxLive, MVE는 toy에 없다.

## 5. 장별 범위 (중복 금지: 다른 장의 내용은 한두 문장 + 링크)

| 파일 | 제목 | 다루는 것 | 위젯 |
|---|---|---|---|
| index.html | 학습 안내 | 중심 질문, 3가지 읽기 경로(아키텍처 검토/컴파일러 구현/연구), 장↔toy 모듈↔위젯 지도, 용어표, 근거 태그 읽는 법 | — |
| 01-why-vliw.html | 누가 병렬성을 찾는가 | in-order/superscalar/OoO/VLIW/SIMD/EPIC 비교, 하드웨어가 덜 하는 일과 컴파일러가 떠맡는 일의 장부, 역사(horizontal microcode→Fisher→Multiflow·Cydrome→TI C6x→IA-64→Hexagon·AIE·TPU·Groq), 범용 CPU에서 밀린 이유와 가속기에 맞는 이유(예측 가능한 latency, binary 호환 불필요) | axpy(serial vs list) |
| 02-contract.html | 한 cycle의 계약 | issue/commit/latency/occupancy/extent, 예약표(offset 점유), operand 읽는 시점, same-cycle write-before-read, same-packet forwarding, EQ vs LEQ, exposed vs interlocked, stall 의미(issue만 멈춤 vs 파이프라인 동결), interrupt와 다중 대입, encoding(NOP, multi-cycle NOP, stop/parallel bit, template, mask)과 IMEM | axpy, encoding |
| 03-dependences.html | 의존성 그래프 | DAG 만들기, RAW/WAR/WAW, register vs memory, edge latency(operand별 latency 개념), alias와 restrict, bank 충돌은 의존성이 아님, loop-carried distance 예고, critical path height, 위상 순서≠스케줄 | (정적 SVG) |
| 04-list-scheduling.html | List scheduling | 알고리즘(cycle-driven top-down), ready 집합, priority(height, slack, successor 수, pressure), 예약표·hazard recognizer·DFA(Müller, Proebsting–Fraser, Bala–Rubin), top-down/bottom-up, greedy-trap 8 vs 7 해부, 직접 배치와 검사 | greedy, axpy |
| 05-modulo.html | Modulo scheduling | 반복 겹치기, II·처리량, prologue/kernel/epilogue, s(v)−s(u) ≥ ℓ − d·II 유도, ResMII/RecMII, MRT, Rau IMS, SMS, stage, MVE vs rotating register, kernel-only(stage predicate, loop buffer), 다중 accumulator와 재결합 주의, 짧은 trip count | modulo |
| 06-registers.html | 레지스터와 값의 수명 | 9 vs 3 마찰로 시작: EQ/LEQ와 수명 계약, interval graph와 MaxLive, interval 할당, phase ordering(prepass/postpass, Goodman–Hsu IPS), pressure-aware scheduling, spill 후 재스케줄, modulo에서 lifetime>II, MaxLive 하한, Unison 예고, SRAM 버퍼로의 유비(→8장) | lifetimes, modulo |
| 07-regions.html | 분기를 넘는 스케줄링 | basic block 한계, trace scheduling과 보정 코드, superblock·tail duplication, hyperblock·if-conversion·predication, control/data speculation(IA-64 ld.s/chk.s, ld.a/ALAT), predicate 의미의 범위, 가속기 부작용(DMA enqueue, event id), 코드 증가와 IMEM, hardware loop | (정적 SVG) |
| 08-tiles.html | 타일 파이프라인과 버퍼 | 명령→작업, 엔진 점유, II_tile 하한(6 vs 7), double buffering, data-ready vs buffer-reuse edge, B ≥ ⌈H/II⌉, 보수적 reader 구간, 45/49/70 해부, shared DMA 우선순위 역전(49 vs 51), input_consumed event 가설, 타일 수준 modulo 관점 | tiles |
| 09-async.html | 가변 지연·완료 flag·유한 큐 | 정적 계획이 jitter에 깨짐, token/event/semaphore/lock(VTA dependency queue, TPU sync flag, AIE lock, MLIR-AIR async token), 정적 블록+flag 하이브리드 T_B+δ(op)와 블록 진입 조건, stall 의미, 유한 FIFO admission 교착(DAG인데 멈춤), head-of-line blocking, 안전성 vs 진행성, 소유권·수명·balance·capacity·progress 구분 | blockflag, queues, tiles(jitter) |
| 10-search.html | 최적 탐색과 그 주장 | "8이 좋은가?" 하한(critical path, resource), horizon 탐색, time-indexed ILP, CP(cumulative), SAT/SMT, Wilken et al. PLDI 2000, Unison, Peano의 heuristic→solver 경로, 상태 구분(optimal/feasible/infeasible/unknown, budget), symmetry breaking, 언제 exact가 값어치 있는가(소수의 hot kernel) | greedy(exact) |
| 11-validation.html | 스케줄을 믿는 근거 | scheduler와 checker 분리, 검사별 보장 표, translation validation(CompCert KVX OOPSLA 2020·CPP 2022), differential testing·corruption test, toy validate_timeline 허점(구간 겹침 vs 값 수명)과 고치는 법, refinement와 UB | tiles(gap 시나리오) |
| 12-implementations.html | 공개 구현 읽기 | LLVM(ScheduleDAGInstrs, MachineScheduler, SchedMachineModel, DFAPacketizer, MachinePipeliner·ModuloScheduleExpander), Hexagon, GCC(DFA pipeline description, SMS), AMD Peano(llvm-aie 4개 파일)+MLIR-AIE/AIR, TI C7000, Gaudi TPC(2022 snapshot), Groq TSP, Google TPU 공개 자료. 각 코드베이스마다 "읽으며 답할 질문" worksheet | — |
| 13-research.html | PL·최근 연구 | "schedule"이 가리키는 층위 4개, Unison, CompCert KVX, Halide→Exo→Exo 2, Dahlia·Calyx·Filament·Piezo, TauLang(2026 preprint), 구조 충돌 모델링(2026), Isaria(ASPLOS 2024, ISA 명세에서 vectorizer 생성) 등 연결; 논문 노트 양식 | — |
| 14-lab.html | vliw-lab 실습 안내 | 설치·실행, 장↔명령↔코드 지도, 과제 1–7, 리뷰에서 나온 4가지 허점을 심화 과제로, capstone A–C와 D(정적 블록+flag 모델), 보고서 양식 | — |


## 6. HTML 규칙

- `_template.html`을 복사해 시작한다. `<aside class="sidebar">`는 비워 두면 course.js가 채운다. pager도 자동.
- 모든 `<h2>`에 짧은 영문 `id`를 준다(사이드바 목차에 쓰임). 장당 h2 4~8개.
- 구성 요소: `.chapter-meta`(선행/목표/범위 밖/toy), `.callout.def|key|warn|try|src`(첫 줄 `<span class="label">`), `details.predict`(summary에 질문, 펼치면 답), `.tbl-wrap > table`, `table.sched`(cycle×slot 표, `.op.ld|mul|add|st` 칩), `pre`, `.math`(수식 블록, 등폭), `figure > svg + figcaption`.
- 인라인 SVG는 색을 `var(--c-ld)` 등 CSS 변수로 칠하고 `viewBox`를 쓴다. 텍스트 색은 `fill="var(--ink)"`. 폰트 크기 12 이상.
- 외부 스크립트·폰트·CDN 금지(오프라인 file:// 에서 열림). 수식은 텍스트/등폭 블록으로.
- 각 장 끝 `<h2 id="refs">참고 자료</h2>`에 직접 링크. 본문 주장 가까이에도 링크.
- toy 파일 링크는 상대 경로: `../vliw_lab/schedule.py` (course/에서 한 단계 위).

## 7. 위젯 목록 (assets/engine-*.js = 순수 계산, assets/w-*.js = UI)

모든 위젯은 `<div class="widget" data-widget="NAME" data-옵션="값"></div>`로 넣는다. 아래 컨트롤 이름은 UI 라벨 그대로다(본문에서 이 이름으로 지시).

1. `axpy` — 옵션 `data-n`(8), `data-ldlat`(2), `data-mullat`(3), `data-mulocc`(1), `data-shared`(0|1), `data-algo`(list|serial), `data-view`(bundle|bars). 컨트롤: **N, LD latency, MUL latency, MUL 점유, x·y 같은 bank, 알고리즘, 보기(bundle 표 / issue→commit 막대)**. 출력: makespan, serial 대비, slot 사용률, cycle×slot 표.
2. `greedy` — 탭 **list 단계 실행 / 직접 배치 / 완전 탐색**. list: [한 cycle 진행] 버튼, ready 집합과 height. 직접 배치: op별 시작 cycle 입력, 실시간 위반 목록. 완전 탐색: 하한 6, horizon 6 불가능 → 7 발견, nodes 31, **탐색 예산** 입력(0이면 budget_exhausted).
3. `modulo` — 옵션 `data-kernel`(axpy|axpy-shared|axpy-mul3|recurrence|dot), `data-maxstages`(8), `data-maxii`(12), `data-iters`(6), `data-contract`(leq|eq). 출력: ResMII 표, RecMII, 상태, II, s(v)와 stage, **MRT**(자원×residue), **펼친 실행표**(cycle×반복, prologue/kernel/epilogue 구간 표시), 값별 lifetime, **MaxLive**, **MVE 배수** max⌈lifetime/II⌉.
4. `lifetimes` — 옵션 `data-n`(8), `data-contract`(leq|eq), `data-regs`(9). 컨트롤: **수명 계약(issue부터 / commit부터), 레지스터 수**. 출력: 값별 막대, cycle별 live 수, peak(LEQ 9, EQ 3), interval 할당 성공/실패(LEQ·8개 → cycle 6에서 9개 필요).
5. `encoding` — 옵션 `data-slots`("TENSOR,VECTOR,LDST,SCALAR"), `data-preset`(demo). 편집 가능한 cycle×slot 격자. 출력: 압축 없음 칸 수, nop 수, wait-N, mask header, stop bit, template(허용 조합 목록 편집 가능) 방식별 IMEM 칸 수. demo: 5 cycle×4 slot, op 7개, nop 13칸.
6. `tiles` — 옵션 `data-tiles`(6), `data-buffers`(2), `data-shared`(0|1), `data-reuse`(1|0), `data-mode`(static|tokens), `data-jitter`(0|1), `data-seed`(7), `data-dl/dt/dv/ds`(4/6/2/3), `data-policy`(source|store-first), `data-scenario`(gap; 고정 timeline 재현). 출력: makespan, II_tile 하한, 엔진별 Gantt, 버퍼별 값 수명 막대, 검사 결과 4종: **token 검사, 엔진 충돌, 구간 겹침 검사(toy validate_timeline), 값 수명 검사(정의→마지막 사용)**, 수치 실행. jitter PRNG는 toy(Python random)와 다르므로 jitter 숫자는 toy와 다르다.
7. `blockflag` — 옵션 `data-blocks`(6), `data-buffers`(2), `data-dma`(5), `data-jitter`(4), `data-seed`(7), `data-blen`(6), `data-mode`(flag|static). 비동기 DMA가 블록 입력을 채우고 완료 flag를 올린다. flag 모드: T_B(k)=max(flag_k, 블록 k−1 끝); 내부 δ 불변. static 모드: 명목 DMA 시간으로 짠 계획을 실제 지연으로 실행 → flag보다 먼저 시작한 블록을 위반으로 표시. 출력: 타임라인(DMA/core/stall), T_B·stall 표, 총 시간, 위반 목록.
8. `queues` — 옵션 `data-preset`(admission|pipeline), `data-depth`(1), `data-order`(as-is|producer-first). 단계 실행 UI(**한 단계 / 끝까지 / 처음으로**), producer 위치, 엔진별 FIFO 칸, running slot, trace, 상태(deadlock/completed). admission은 toy와 동일(A0 waits B0, A1, B0).

## 8. 출처 (확인된 것; 새 출처는 직접 확인 후 추가)

교과서: Fisher·Faraboschi·Young, *Embedded Computing: A VLIW Approach* (2005); Cooper·Torczon, *Engineering a Compiler* 3판; Hennessy·Patterson, *Computer Architecture* 7판 (Ch.3, App. H); Allen·Kennedy, *Optimizing Compilers for Modern Architectures*.
고전: Fisher 1981 Trace Scheduling (IEEE TC); Rau & Glaeser MICRO 1981; Ellis, *Bulldog* (1986); Colwell et al. ASPLOS 1987 (Multiflow); Lam PLDI 1988; Dehnert·Hsu·Bratt ASPLOS 1989 (Cydra 5); Rau et al. PLDI 1992 (register allocation for SWP loops); Mahlke et al. MICRO 1992 (hyperblock); Hwu et al. J. Supercomputing 1993 (superblock); Rau MICRO 1994 (IMS, https://doi.org/10.1145/192724.192731); Llosa et al. PACT 1996 (SMS); Goodman & Hsu ICS 1988; Gibbons & Muchnick 1986; Müller MICRO 1993; Proebsting & Fraser POPL 1994; Bala & Rubin MICRO 1995; Wilken·Liu·Heffernan PLDI 2000; Schlansker & Rau, EPIC, IEEE Computer 2000.
공식 문서: LLVM CodeGenerator VLIW packetizer https://llvm.org/docs/CodeGenerator.html#vliw-packetizer; GCC pipeline description https://gcc.gnu.org/onlinedocs/gccint/Processor-pipeline-description.html; GCC SMS https://gcc.gnu.org/news/sms.html; TI C7000 SWP https://software-dl.ti.com/codegen/docs/c7000/optimization_guide/5_understand_opt/compopt_under_pipelining.html.
고정 snapshot: llvm-project `2d75ce3c5ba88efcebe2638628dc128117762c43`; Xilinx/llvm-aie `152bedac13ea8bc47bc1e8e5d1d0734c89fe175f`; Xilinx/mlir-air `756e80f4b5468b96f020904185c391371a2298b7`; HabanaAI/tpc_llvm `7f67b4e2d2ff8b366661d7f1abef33b55a5d5369`; Xilinx/mlir-aie `bb5bda7ace16812ffd7ee09b1799389eede393bc`; gcc-mirror/gcc `a2a11abfad353f3e39c3a46abf278ad6258e5547`.
가속기: VTA https://homes.cs.washington.edu/~arvind/papers/vta.pdf; Groq TSP ISCA 2020 https://doi.org/10.1109/ISCA45697.2020.00023 (저자 사이트 PDF는 인증서 만료); Google TPUv2/v3 Hot Chips 32 https://hc32.hotchips.org/assets/program/conference/day2/HotChips2020_ML_Training_Google_Norrie_Patil.v01.pdf; Jouppi et al. ISCA 2021 (TPUv4i, Ten Lessons); MLIR-AIR 논문 https://arxiv.org/abs/2510.14871.
PL: Unison TOPLAS 2019 https://arxiv.org/abs/1804.02452; CompCert KVX CPP 2022 https://popl22.sigplan.org/details/CPP-2022-papers/13/Formally-Verified-Superblock-Scheduling, OOPSLA 2020 (Six·Boulmé·Monniaux, certified scheduling for interlocked VLIW); Exo 2 ASPLOS 2025 https://dspace.mit.edu/entities/publication/a69989d9-d724-44a9-828b-5a0d0191ca8f; Filament PLDI 2023 https://arxiv.org/abs/2304.10646; Dahlia https://capra.cs.cornell.edu/dahlia/page/about/; Piezo https://arxiv.org/abs/2312.16300; TauLang https://arxiv.org/abs/2611.06079 (v3 2026-11-09, 수치는 v2와 동일; 2026-11 preprint, TSP-like cycle model 10 kernels 기하평균 1.40× 보고, 실리콘 아님); 구조 충돌 모델링 https://www.mdpi.com/2079-9292/15/16/3522 (비공개 backend).

연도·학회·저자가 확실하지 않으면 쓰지 말거나 웹에서 확인한다.
