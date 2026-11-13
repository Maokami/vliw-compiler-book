# 10. 공개 구현을 계층별로 읽기

이 장은 2026-11-10에 조사한 공개 snapshot을 기준으로 합니다. 외부 compiler를 빌드하거나 이 프로젝트의 결과와 성능 비교한 것은 아닙니다. 한 구현의 좋은 결과를 다른 ISA의 SOTA 순위로 일반화하지 않습니다.

## LLVM 공통 구성과 Hexagon

먼저 [CodeGenerator의 VLIW packetizer 설명](https://llvm.org/docs/CodeGenerator.html#vliw-packetizer)을 읽으세요. DFA state는 packet의 가능한 자원 소비 상태를 표현합니다. 새 명령을 넣는 transition이 없으면 해당 packet 조합을 만들 수 없습니다. packet에 들어간다는 사실과 전체 loop의 dependence latency가 맞는다는 사실은 구분됩니다.

[MachinePipeliner.cpp](https://github.com/llvm/llvm-project/blob/2d75ce3c5ba88efcebe2638628dc128117762c43/llvm/lib/CodeGen/MachinePipeliner.cpp)는 SMS, target hook, prologue/epilogue 생성의 연결을 읽는 출발점입니다. [HexagonVLIWPacketizer.cpp](https://github.com/llvm/llvm-project/blob/2d75ce3c5ba88efcebe2638628dc128117762c43/llvm/lib/Target/Hexagon/HexagonVLIWPacketizer.cpp)는 실제 target에서 resource와 dependency 예외가 어떻게 결합되는지 보여 줍니다.

Worksheet: target-independent API, target-specific packet legality, same-packet new-value 전달 규칙을 각각 한 함수에 대응시키세요. toy의 '모든 same-packet RAW 금지'를 그대로 적용하면 어떤 합법 명령 조합을 놓치는지 기록하세요.

## AMD Peano

[고정 snapshot의 AIE target](https://github.com/Xilinx/llvm-aie/tree/152bedac13ea8bc47bc1e8e5d1d0734c89fe175f/llvm/lib/Target/AIE)을 읽습니다. AIEMachineScheduler → AIEHazardRecognizer → AIEPostPipeliner → AIESWPSolver 순서가 좋습니다.

Post-RA pipeline에서는 register가 고정된 상태에서 시간 배치를 바꿉니다. 소스에는 특정 목표 II에서 heuristic 실패 후 solver를 시도하는 경로가 있고 Z3 지원은 build configuration에 의존합니다. 모든 loop를 solver로 최적화하거나 전역 최적성을 보장한다고 해석하지 마세요.

Worksheet: compiler 내부 scoreboard가 hardware scoreboard와 어떻게 다른지 설명하세요. scoreboard의 bank 정보, register 의존성, 명령 슬롯을 별도로 표시하세요. [성능 가이드](https://github.com/Xilinx/llvm-aie/blob/152bedac13ea8bc47bc1e8e5d1d0734c89fe175f/PERF_OPT_GUIDE.md)의 조언도 ISA 세대와 annotation 계약을 확인한 뒤 적용해야 합니다. 특히 restrict는 실제 alias를 없애는 명령이 아니라 프로그램이 지켜야 할 계약입니다.

## MLIR-AIR와 MLIR-AIE

[AIR snapshot](https://github.com/Xilinx/mlir-air/blob/756e80f4b5468b96f020904185c391371a2298b7/README.md)은 hierarchy와 asynchronous movement를 표현하고 MLIR-AIE·Peano로 연결됩니다. 코어 내부 VLIW scheduling보다 높은 층의 문제입니다. [논문](https://arxiv.org/abs/2510.14871)은 workload mapping과 overlap의 근거를 제공합니다.

Worksheet: 논리적인 token edge가 DMA command, lock 또는 다른 target synchronization으로 낮아지는 경로를 한 예제에서 추적하세요. high-level dependence를 지우기 전에 어떤 concrete ordering이 생겼는지 확인하세요.

## 산업용 문서에서 배울 것

[TI C7000 가이드](https://software-dl.ti.com/codegen/docs/c7000/optimization_guide/5_understand_opt/compopt_under_pipelining.html)는 II, stage 수, resource bound, 실제 assembly report를 연결합니다. compiler가 실패 이유를 사용자에게 어떻게 전달해야 하는지 배울 수 있습니다.

[Gaudi TPC 공개 소스](https://github.com/HabanaAI/tpc_llvm/tree/7f67b4e2d2ff8b366661d7f1abef33b55a5d5369)는 확인한 기본 branch에서 2022년 LLVM 12 업데이트였습니다. [제품 SDK 문서](https://docs.habana.ai/en/latest/TPC/index.html)와 compiler revision이 같다고 추정하지 마세요.

[Groq TSP의 ISCA 2020 논문](https://pkamath.com/publications/papers/tsp-isca20.pdf)은 공간 배치와 timing을 강하게 결합한 정적 실행 사례입니다. 일반적인 4-slot packet ISA와 같다고 분류하기보다 데이터 경로의 시간 계약을 비교하세요.

다음: [PL·최근 연구](11-research.md).
