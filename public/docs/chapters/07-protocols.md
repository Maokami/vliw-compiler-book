# 7. 가변 지연과 유한 큐는 다른 문제다

DMA가 항상 4 cycle이라고 가정한 고정 스케줄에 실제로 9 cycle이 걸리면 tensor가 준비되지 않은 입력을 읽을 수 있습니다. 실행 중 완료 신호를 기다리는 token 방식은 actual completion 이후에 소비자를 시작합니다.

```sh
python3 -m vliw_lab accelerator --mode static --jitter
python3 -m vliw_lab accelerator --mode tokens --jitter --seed 7
```

첫 명령은 거부됩니다. 두 번째 명령은 지연된 event에 맞춰 실행하며 기본 6개 타일에서 64 cycle에 정확한 결과를 만듭니다. `seed`를 바꿔 delay pattern을 바꿀 수 있습니다. token은 buffer 재사용 edge가 있을 때 안전성을 유지하며, 빠른 처리량 자체를 보장하지 않습니다.

`token_schedule()`은 ready command를 자유롭게 dispatch할 수 있는 event executor입니다. 실제 제한된 command FIFO를 구현한 것으로 읽으면 안 됩니다. 그 차이를 분리해 보여 주는 것이 다음 모델입니다.

## DAG인데도 멈추는 예

생산자가 아래 flat stream을 순서대로 두 엔진의 FIFO에 넣습니다. pending FIFO 깊이는 1이고 실행 슬롯은 별도입니다. 엔진은 FIFO head를 건너뛸 수 없습니다.

```text
A0: engine A, B0 완료를 기다림
A1: engine A, 기다릴 event 없음
B0: engine B, 기다릴 event 없음
```

A0를 넣으면 A FIFO가 찹니다. A1을 넣지 못해 생산자가 멈추고 B0까지 도달하지 못합니다. A0는 B0를 기다리므로 실행할 수 없습니다. dependence graph `B0→A0`는 acyclic인데 admission protocol은 deadlock입니다.

```sh
python3 -m vliw_lab queues --depth 1
python3 -m vliw_lab queues --depth 2
python3 -m vliw_lab queues --depth 1 --producer-first
```

depth 2에서는 B0까지 넣을 수 있어 해결됩니다. producer-first는 B0를 먼저 넣어 depth 1에서도 해결합니다. FIFO 깊이를 늘리면 모든 프로그램의 deadlock이 사라진다는 보장은 아닙니다. 다른 dependency cycle과 admission 순서는 별도로 분석해야 합니다.

## Type과 protocol의 역할

affine ownership은 buffer를 두 writer가 동시에 소유하지 않게 하는 데 도움이 됩니다. 하지만 반복마다 request를 두 번 보내고 response를 한 번 받는 rate imbalance는 값의 단일 사용만 검사해서 잡을 수 없습니다. 필요한 검사는 다음처럼 구분됩니다.

- 소유권: 누가 어느 buffer를 쓰는가.
- 시간 수명: 언제까지 그 접근 권한이 살아 있는가.
- token 연결: 어떤 완료가 어떤 소비를 허용하는가.
- balance와 capacity: 반복 전체에서 생산·소비 및 대기 공간이 맞는가.
- progress: 도달 가능한 모든 대기 상태에서 실행이 진행되는가.

과제 6은 동일 DAG의 안전한 admission 순서를 찾습니다. 코드: [queues.py](../../vliw_lab/queues.py). 다음: [탐색](08-search.md).
