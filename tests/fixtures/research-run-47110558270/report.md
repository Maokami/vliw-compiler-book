# Continuous AI research proposal

Base: `ada570bdf394adc2e4d3a43662a2024638e291cf`
Proposal SHA-256: `a00f50438ecb08dd3dde295d370119ba0b9d21d3ff7821799ef80f1ad7d43572`

~~~~
SMT 기반 최적 software pipelining(arXiv 2601.21842)과 교재 modulo·탐색 장의 대응
조사 질문: 최근 1년 안의 1차 출처 가운데 교재의 modulo scheduling·정확 탐색 서술과 예제 기계 가정(발행 폭 4, slot LD/MUL/ADD/ST, EQ/LEQ, 의존 제약 s(v)−s(u) ≥ ℓ − d·II)에 직접 닿으면서 아직 인용하지 않은 것이 있는가.

확인한 결과(논문 보고, preprint): Jan-Willem Roorda(Intel), "Optimal Software Pipelining using an SMT-Solver", arXiv:2601.21842(v1 2026-01-29, v2 2026-01-30, cs.PL). 페이지에 학회나 학술지 채택 표시는 없다. v2 HTML 본문에 따르면 무선 통신 신호 처리용 VLIW 두 종을 대상으로 한다. 큰 쪽은 issue slot 8개와 register file 22개를 가진다. SMT 변수는 연산마다 cycle과 issue slot 배정, 그리고 slot 출력 포트·bus·register file 쓰기 포트의 연결이다. 제약은 modulo slot 충돌, 반복 간 의존 Cycle(o2) ≥ Cycle(o1) + l − d×II, bus·쓰기 포트를 modulo cycle마다 배타적으로 쓰는 조건이다. II는 하한에서 시작해 실패하면 올린다. stage 수는 critical path 하한과 Floyd–Warshall 상한 사이에서 찾는다. 레지스터는 할당을 인코딩하지 않는다. register file별 cycle 압력 제약을 넘친 file에만 지연 추가(lazy)하고 incremental solving을 쓴다. 할당은 스케줄 뒤에 하므로 압력 제약을 지켜도 할당이 성공한다는 보장은 없다. rotating register나 MVE는 다루지 않는다. 저자 보고 수치는 다음과 같다. 펌웨어 루프 400개 이상을 스케줄했고, 신호 처리 kernel 33개 가운데 80% 이상에서 이전 방식(heuristic과 수작업 최적화의 조합)보다 좋았으며 나머지는 같았다. 최대 speed-up은 1.22, 기하평균은 1.08이다. 컴파일 시간은 수 초에서 큰 kernel의 경우 수 분이다. 측정 환경(simulator인지 hardware인지)은 밝히지 않았다. 독립 재현도 확인하지 못했다. unsat core로 주어진 II가 불가능한 이유를 설명할 수 있다고 쓴다. 비교 대상 heuristic의 이름은 없고 IMS·SMS는 배경으로만 언급한다.

교재와의 대응: 이 의존 제약은 CONTRACT §5의 05-modulo(현 판 modulo 장, 알고리즘 6.1)에 있는 s(v)−s(u) ≥ ℓ − d·II와 같은 꼴이다. 교재의 탐색 상태 구분(optimal/feasible/infeasible/unknown, budget; 구판 course/10-search.html 범위, CONTRACT §4의 rate_optimal·no_solution_in_window·budget_exhausted)도 이 논문의 II 증가와 자원 한도(결정적 timeout) 구조에 바로 대응한다. 교재 예제 기계와 다른 점이 둘 있다. 첫째, 논문은 operand 전달 경로(bus·쓰기 포트)를 자원으로 넣는다. 이는 교재 10장 clusterMachine의 경로 X0>1 용량 개념이나 2장 예제 2.4의 WB 포트 수요와 가깝다. 둘째, 레지스터를 할당이 아닌 압력 한도로만 다룬다. 이는 교재 6장의 "MaxLive 하한과 실제 할당은 다르다"는 구분과 맞는다. course/ 전체에서 2601.21842를 검색했지만 인용은 없었다. course/ch15-sota.html은 LLVM MachinePipeliner의 SMS/WindowScheduler를 이미 다루므로 WindowScheduler는 새 항목이 아니다.

확인하지 못한 것: GRASP(VLIW 스케줄링·packing을 graph RL로 하는 post-pass, ACM DOI 10.1145/3797905.3807840)는 검색 결과로만 보았다. DOI 페이지가 HTTP 403을 돌려주어 저자·학회·날짜·수치를 확인하지 못했다. arXiv 2512.18134(Tensor Core GPU의 optimal SWP와 warp specialization)는 VLIW가 아니어서 열지 않았다. SMT 논문의 PDF 전체 표와 solver 이름도 확인하지 못했다(HTML 요약에서 solver 이름은 나오지 않았다).

제안하는 후속 작업(사람 검토 필요, 본문 수정 아님):
1) ch15-sota.html이나 정확 탐색 장의 SAT/SMT 단락에 "산업 VLIW DSP의 SMT 기반 modulo scheduling 사례(2026 preprint, 저자 보고 기하평균 1.08×, 측정 환경 미기재)"를 한두 문장으로 넣는다. refs.js에는 checked 2026-12-03로 추가한다. 교재 예제 수치는 바꾸지 않는다.
2) 연습문제 후보: 논문의 제약 목록을 교재의 (D_II)·(R_II)·(P)와 대응시키고, 압력 한도가 할당 성공을 보장하지 않는 이유를 6장 MaxLive와 MVE로 설명하게 한다.
3) 사람이 ACM DL이나 저자 PDF로 GRASP의 서지와 평가 환경을 확인한 뒤 13장(PL·최근 연구) 후보로 판단한다.
~~~~

- paper-reported; publication=2026-01-29; checked=2026-12-03: https://arxiv.org/abs/2601.21842
~~~~
Optimal Software Pipelining using an SMT-Solver (arXiv:2601.21842v2): Intel 저자의 preprint. 산업용 VLIW DSP(최대 8 issue slot, register file 22개)를 대상으로 cycle·slot·bus·쓰기 포트를 SMT로 인코딩하고 II를 하한부터 올린다. 레지스터 압력은 lazy 제약으로 다룬다. kernel 33개 중 80% 이상 개선, 최대 1.22×, 기하평균 1.08×(저자 보고, 측정 환경 미기재).
~~~~
- unverified; publication=unknown; checked=2026-12-03: https://doi.org/10.1145/3797905.3807840
~~~~
GRASP: Optimizing VLIW Instruction Scheduling via Graph Reinforcement Learning: 검색 결과로만 본 graph RL 기반 VLIW post-pass 스케줄링·packing 논문. DOI 페이지가 403이라 서지·수치를 확인하지 못했다.
~~~~

AI output requires human verification. Source labels are model-reported, not independently certified.
