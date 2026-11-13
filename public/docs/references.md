# 출처와 읽기 지도

확인 기준: 2026-11-10의 조사. 아래 논문 수치는 저자 보고이며 본 프로젝트에서 외부 compiler 성능을 재현하지 않았습니다. 본문의 toy 수치는 로컬 Python 실행과 검사로 확인합니다.

## 교과서

- Fisher·Faraboschi·Young, [Embedded Computing](https://www.sciencedirect.com/book/monograph/9781558607668/embedded-computing), 2005. Ch.2 VLIW/ILP, Ch.3–5 ISA·microarchitecture, Ch.8 compiler. 첫 교과서로 권장.
- Cooper·Torczon, [Engineering a Compiler, 3판](https://www.educate.elsevier.com/book/details/9780128154120). scheduling과 allocation 알고리즘 보강.
- Hennessy·Patterson·Kozyrakis, [Computer Architecture, 7판](https://shop.elsevier.com/books/computer-architecture/hennessy/978-0-443-15406-5). Ch.3 ILP, 온라인 Appendix H VLIW/EPIC. 하드웨어 비용과 정량 분석.
- Allen·Kennedy, [Optimizing Compilers for Modern Architectures](https://shop.elsevier.com/books/optimizing-compilers-for-modern-architectures/allen/978-0-08-051324-9). dependence와 loop transformation 심화.

## 기초 논문과 구현 문서

- Fisher, [Trace Scheduling](https://people.eecs.berkeley.edu/~kubitron/courses/cs252-S11/handouts/papers/TraceScheduling.pdf), 1981. 블록 밖 code motion의 출발점.
- Rau, [Iterative Modulo Scheduling](https://doi.org/10.1145/192724.192731), MICRO 1994. recurrence, 자원 제약과 반복 스케줄.
- [GCC SMS 설명과 기반 논문 목록](https://gcc.gnu.org/news/sms.html). 2005 당시 구현 설명이므로 현재 GCC 제약 목록으로 읽지 않음.
- [GCC pipeline description](https://gcc.gnu.org/onlinedocs/gccint/Processor-pipeline-description.html), [LLVM code generator](https://llvm.org/docs/CodeGenerator.html#vliw-packetizer). reservation·DFA의 공식 설명.
- [TI software pipelining](https://software-dl.ti.com/codegen/docs/c7000/optimization_guide/5_understand_opt/compopt_under_pipelining.html). prologue·kernel·epilogue 및 diagnostic 예제.
- [VTA 논문](https://homes.cs.washington.edu/~arvind/papers/vta.pdf). 비동기 load/compute/store와 dependency queue.

## 고정 source snapshot

| 저장소 | revision | 읽을 코드 |
|---|---|---|
| llvm-project | `2d75ce3c5ba88efcebe2638628dc128117762c43` | MachinePipeliner, HexagonVLIWPacketizer |
| Xilinx/llvm-aie | `152bedac13ea8bc47bc1e8e5d1d0734c89fe175f` | AIEMachineScheduler, AIEHazardRecognizer, AIEPostPipeliner, AIESWPSolver |
| Xilinx/mlir-air | `756e80f4b5468b96f020904185c391371a2298b7` | README에서 예제와 lowering 경로 추적 |
| HabanaAI/tpc_llvm | `7f67b4e2d2ff8b366661d7f1abef33b55a5d5369` | 2022년 공개 snapshot. 최신 제품 compiler와 구분 |

직접 링크와 source worksheet는 [10장](chapters/10-implementations.md)에 있습니다. 논문별 문제·전제·평가는 [11장](chapters/11-research.md)에 정리했습니다. 일부 최신 논문은 preprint이며 공개 코드·실리콘 평가 여부를 따로 확인해야 합니다.
