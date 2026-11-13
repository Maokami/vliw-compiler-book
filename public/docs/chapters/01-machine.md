# 1. 한 cycle에 무엇을 약속하는가

`y[i]=3*x[i]+7`에서 load의 결과가 2 cycle 후 준비되고 multiply의 결과가 3 cycle 후 준비된다고 하겠습니다. load를 cycle 0에 발행하면 multiply의 가장 이른 발행은 2입니다. add는 5, store는 6, 저장 완료는 7입니다.

## 실행 모델

`model.py`의 `Spec.latency`는 issue에서 값의 commit까지의 거리입니다. `Use(resource, offset, duration, amount)`는 issue 기준으로 어느 cycle에 자원을 점유하는지 표현합니다. 예를 들어 latency 3인 multiplier가 `Use("MUL",0,1)`이면 매 cycle 새 곱셈을 받을 수 있습니다. `duration=3`이면 이 모델에서는 multiplier를 3 cycle 동안 독점합니다.

```text
결과 지연:      issue ─────────── commit
발행 포트 점유: [1 cycle)
실행 중 연산:   여러 연산이 동시에 pipeline 안에 존재 가능
```

VLIW packet은 함께 발행할 명령의 묶음입니다. 결과가 모두 같은 시점에 나오는 것을 뜻하지 않습니다. 본 모델의 issue width는 4지만 LD·MUL·ADD·ST는 각각 한 명령/cycle만 받습니다. 따라서 `IssueWidth=4`만으로 load 네 개를 함께 발행할 수 없습니다.

`simulate.py`는 cycle t에서 **완료를 먼저 commit한 후 새 명령의 입력을 읽습니다**. t에 준비된 값은 t에 발행하는 소비자가 읽을 수 있습니다. 같은 packet 안의 producer가 새로 만드는 값은 읽을 수 없습니다. 실제 ISA에 same-packet forwarding이 있으면 별도의 규칙이 필요합니다.

모든 산술은 unsigned 32-bit modulo 연산입니다. signed overflow UB나 floating-point reassociation은 이 예제에 포함하지 않습니다. store는 입력 값을 발행 시 capture하고 메모리 쓰기는 완료 시 commit합니다.

## 계산을 실행으로 확인

```sh
python3 -m vliw_lab axpy --n 8
python3 -m vliw_lab axpy --n 8 --algorithm serial
python3 -m vliw_lab axpy --n 8 --mul-interval 3
```

기본 list schedule은 14 cycle, 의도적으로 매 명령의 완료를 기다리는 serial baseline은 56 cycle입니다. serial baseline은 실제 in-order CPU의 성능 모델이 아닙니다. 비교를 위해 선택한 보수적인 실행입니다.

기본 스케줄의 반복 i는 `L=i, M=i+2, A=i+5, S=i+6`에 발행됩니다. 따라서 N>0이면 완료 시간은 `N+6`입니다. N=0이면 0입니다. 7-cycle 반복 latency와 1-cycle 반복 시작 간격을 혼동하지 마세요.

![AXPY latency timeline](../figures/axpy.svg)

그림의 막대는 발행부터 완료까지입니다. 포트 점유 시간과 구분하세요. `python3 tools/experiments.py`로 실제 스케줄에서 다시 생성할 수 있습니다.

## 직접 바꾸기

`examples/tiny-machine.json`을 복사한 뒤 MUL의 latency만 5로 바꾸세요. 다음에는 latency를 유지하고 resource duration만 3으로 바꾸세요. 첫 변경은 dependence gap을 늘리고, 두 번째 변경은 지속 처리량을 제한합니다.

```sh
python3 -m vliw_lab compile examples/greedy-trap.json --machine examples/tiny-machine.json
```

확인 문제: latency 8, issue interval 1인 연산을 10개 독립적으로 실행할 때, 첫 issue부터 마지막 완료까지의 최소 시간은 얼마인가? 독립 자원 하나, 무제한 저장 공간이라면 `8+9=17`입니다. 필요한 레지스터 수는 별도 문제입니다.

읽을 코드: [model.py](../../vliw_lab/model.py), [simulate.py](../../vliw_lab/simulate.py). 다음: [의존성](02-dependencies.md).
