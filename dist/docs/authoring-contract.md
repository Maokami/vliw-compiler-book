# 교재 설계 계약

대상: SSA·IR·pass를 알고 DMA·vector·tensor 가속기 VLIW를 공부하는 compiler 개발자.
중심 질문: 어떤 시간·자원 계약이 있어야 compiler가 병렬 실행을 안전하게 구성할 수 있는가.
도달 능력: 하한 계산, schedule/수명 검사, 실패 진단, 공개 compiler source와 연구의 전제 비교.
Non-scope: production LLVM backend, 특정 회사 ISA, 실제 RTL/실리콘 검증, 모든 연구의 망라.

Running example은 원소별 u32 AXPY와 독립 2×2 matrix tile입니다. 기계 시간을 가정에서 도입하고 실제 실행으로 확인합니다. 같은 이름의 schedule이 loop transformation·issue cycle·spatial placement에서 다른 뜻임을 유지합니다.

용어: latency=issue부터 commit, occupancy=resource 점유, II=반복 시작 간격, extent=결과와 자원 drain을 포함한 종료, token=가시성까지 포함한 완료(이 모델의 계약).

1–4장은 직선 및 주기적 시간 모델, 5장은 구현하지 않은 CFG의 의미 경계, 6–7장은 buffer/protocol, 8–9장은 탐색과 신뢰 경계, 10–11장은 source·연구 연결, 12장은 후속 구현 문제입니다. 각 장은 독립적인 계산·실험 또는 설계 worksheet를 제공합니다.

남은 확장: spill code, CFG/predication, prologue/epilogue codegen, rotating registers, CP-SAT·joint placement. 이 기능들은 완료된 구현으로 주장하지 않습니다.
