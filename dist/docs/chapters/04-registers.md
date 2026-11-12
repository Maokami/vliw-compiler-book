# 4. 시간을 숨기면 값이 오래 살아 있다

load를 일찍 발행하면 결과를 기다리는 시간을 다른 연산으로 채울 수 있습니다. 대신 그 값을 소비할 때까지 저장해야 합니다. 이 때문에 II를 줄이는 최적화와 register pressure가 충돌합니다.

## 명시적인 보수적 수명

이 프로젝트는 destination을 producer의 issue부터 예약합니다. 아직 결과가 쓰이지 않았어도 pending write를 보호하기 위해서입니다. 마지막 소비자의 issue cycle까지 유지하고 commit 시점도 포함합니다.

```text
start = producer.issue
end   = max(producer.commit, last_consumer.issue) + 1
수명  = [start,end)
```

예를 들어 L0는 cycle 0에 issue, 2에 commit되고 M0가 2에 읽으므로 `[0,3)`입니다. cycle 2에서 새 destination과 같은 register를 공유하는 최적화는 이 모델에서 허용하지 않습니다. 실제 ISA가 읽기·쓰기 phase나 bypass를 보장하면 더 짧게 모델링할 수 있습니다.

```sh
python3 -m vliw_lab axpy --n 8 --registers 9
python3 -m vliw_lab axpy --n 8 --registers 8
python3 -m vliw_lab axpy --n 8 --algorithm serial --registers 3
```

기본 list schedule은 이 계약에서 peak pressure가 9입니다. 8개로 거부되는 것은 이 스케줄의 보수적 interval 배치가 실패했다는 뜻입니다. 모든 다른 스케줄과 실제 microarchitecture에서도 반드시 9개가 필요하다는 결론은 아닙니다.

## 왜 interval allocation이 가능한가

고정된 직선 스케줄에서는 각 값의 수명이 한 구간입니다. 시작 순으로 방문하면서 끝난 구간의 register를 회수하면 interval graph를 색칠할 수 있습니다. 최대 동시 overlap 수만큼의 동일 register가 있으면 이 구간 모델의 할당은 가능합니다. register class, 고정 register, pair, call clobber, CFG와 여러 live segment는 이 단순 전제에서 벗어납니다.

`allocate()`는 spill을 만들지 않습니다. 부족한 경우 어느 cycle에서 필요한 register 수가 예산을 넘는지 진단합니다. 실제 spill을 삽입하면 memory 명령과 새로운 의존성·bank 사용이 생기므로 다시 스케줄링하고 검사해야 합니다.

## Periodic 값은 어떻게 이름을 붙이는가

II=1 루프에서 `M(k)`의 결과가 여러 cycle 살아 있으면 반복마다 다른 값 버전이 필요합니다. rotating register는 반복 진행에 따라 논리 이름이 물리 register로 매핑되는 방식을 바꿉니다. 하드웨어 지원이 없으면 modulo variable expansion과 kernel unrolling으로 이름을 늘릴 수 있습니다. 단순히 모든 반복에 같은 물리 register를 배정하면 이전 값이 소비되기 전에 덮어쓸 수 있습니다.

확장 과제: register 8개 제한에서 load를 늦추는 priority를 설계하고 makespan과 pressure를 함께 기록하세요. 더 느린 스케줄로 register를 줄이는 것은 유효한 trade-off입니다. spill 구현은 12장의 capstone 선택지입니다.

과제 4: half-open interval의 pressure. 코드: [registers.py](../../vliw_lab/registers.py). 다음: [제어 흐름](05-control.md).
