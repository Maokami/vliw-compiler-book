# 11. 연구를 읽을 때 비교할 모델

논문마다 'schedule'이라는 단어가 가리키는 수준이 다릅니다. loop transformation의 순서, tile의 공간 배치, 명령 issue cycle, hardware module의 control을 구분해 읽습니다.

## Unison: 결정들을 함께 최적화

[Combinatorial Register Allocation and Instruction Scheduling, TOPLAS 2019](https://arxiv.org/abs/1804.02452)은 두 backend 문제를 constraint programming으로 결합합니다. 이 교재의 '일찍 load하면 register가 부족해진다'가 연구의 구체적인 출발점입니다. 당시 LLVM과 Hexagon·ARM·MIPS에서 평가했으며, 현재 LLVM에 대한 우위나 모든 함수에서의 실용성을 증명한 것은 아닙니다.

읽기 과제: objective, search budget, optimality가 성립하는 transformation 범위를 적으세요. 가속기의 bank placement까지 넣으면 변수와 제약을 어떻게 늘려야 하는지 설계하세요.

## CompCert KVX: 제안을 검사

[Formally Verified Superblock Scheduling, CPP 2022](https://popl22.sigplan.org/details/CPP-2022-papers/13/Formally-Verified-Superblock-Scheduling)은 untrusted oracle의 변환을 certified checker로 검사합니다. 복잡한 heuristic 전체를 증명하는 부담을 줄일 수 있습니다. 다만 검증된 의미 모델과 checker soundness가 전제입니다.

과제: toy의 dependence checker가 semantic preservation checker로 충분하지 않은 반례를 쓰세요. alias edge 누락, opcode 변경, 잘못된 predicate 중 하나를 고르면 됩니다.

## Exo 2: 사용자 제어의 단위

[Exo 2, ASPLOS 2025](https://dspace.mit.edu/entities/publication/a69989d9-d724-44a9-828b-5a0d0191ca8f)는 fine-grained 변환 primitive와 사용자 scheduling library를 결합합니다. 고정된 pragma 목록을 늘리는 대신 재사용 가능한 최적화 전략을 구성하는 방향입니다.

과제: tile 크기·double buffer·특수 명령 치환을 각각 어떤 transformation primitive로 표현할지 적으세요. 이때 transformation schedule은 정확한 issue-cycle assignment와 다른 수준이라는 것을 명시하세요.

## Filament, Dahlia, Piezo: 시간과 자원 계약

[Filament, PLDI 2023](https://arxiv.org/abs/2304.10646)의 timeline type은 신호가 유효한 clock 구간과 필요한 구간을 표현합니다. [Dahlia](https://capra.cs.cornell.edu/dahlia/page/about/)는 time-sensitive affine 자원 사용을 통해 memory access와 병렬화의 실현 가능성을 다룹니다. [Piezo, OOPSLA 2024](https://arxiv.org/abs/2312.16300)는 static cycle control과 dynamic completion control을 한 IR에 결합합니다.

주 대상은 hardware generation입니다. 고정 ISA compiler에서는 필요한 pipeline register를 임의로 추가할 수 없다는 차이가 있습니다. completion token과 시간 구간을 IR에 함께 표현하는 설계 원칙은 참고할 수 있습니다.

## TauLang: 공간과 정확한 시간의 결합

[TauLang v2](https://arxiv.org/abs/2611.06079v2)는 2026-11-04에 공개되어 11-05에 개정된 preprint입니다. timing을 언어에 표현하고 tensor placement와 issue cycle을 함께 탐색합니다.

저장된 값은 write 이후 합법적인 시점에 읽으면 되므로 inequality가 자연스럽습니다. 멈추지 않는 stream은 생산 데이터와 소비 명령이 같은 시점에 만나야 하므로 equality가 필요할 수 있습니다. placement가 hop count를 바꾸면 그 equality의 시간 차도 달라집니다. 이것이 순서를 먼저 정하고 배치를 나중에 하는 흐름의 한계입니다.

논문은 자체 TSP-like cycle model의 10개 kernel에서 space-first 기준 대비 기하평균 1.40배 latency 개선을 보고합니다. 작은 RTL 사례와 simulator를 대조하며 상용 Groq compiler 대비 실리콘 실측을 제시한 결과로 읽으면 안 됩니다. toy의 시간 부등식을 stream rendezvous equality로 확장하는 심화 과제로 연결할 수 있습니다.

## 세부 자원 모델도 연구 문제다

[2026년 VLIW ASIP 연구](https://www.mdpi.com/2079-9292/15/16/3522)는 pipeline-stage occupancy를 통한 구조 충돌 검사를 다룹니다. 실험 대상은 특정 Sayram 구조이며 compiler와 RTL은 비공개입니다. resource latency 하나만 주는 모델과 offset reservation 모델을 비교해서 읽으세요.

논문 노트에는 문제·기계 전제·보장·구현 공개 여부·평가 대상·직접 재현 여부를 기록하세요. novelty와 production readiness는 서로 다른 축입니다. 다음: [capstone](12-capstone.md).
