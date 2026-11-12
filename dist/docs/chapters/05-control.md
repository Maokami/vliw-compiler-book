# 5. 분기를 넘어서 명령을 이동할 때

직선 블록은 스케줄링하기 쉽지만 실제 프로그램은 짧은 basic block으로 나뉩니다. VLIW의 슬롯을 더 채우려면 여러 블록을 함께 보아야 합니다.

```c
if (p != 0)
    x = *p;
y = a * b;
```

곱셈을 분기 앞으로 옮길 수 있는지는 해당 산술의 의미와 예외 계약에 달려 있습니다. `*p`를 무조건 앞으로 옮기는 변환은 p가 null일 때 원래 없던 fault를 만들 수 있습니다. 값의 use-def 관계만 확인해서는 이 차이를 찾지 못합니다.

## Trace, superblock, hyperblock

Trace scheduling은 자주 실행되는 경로를 선택해 넓게 배치하고, 다른 경로에서 필요한 효과를 compensation code로 보정합니다. 진입·출구가 여러 곳이면 경로마다 원래 실행되어야 할 연산 집합을 보존해야 합니다.

Superblock은 단일 진입과 여러 출구를 가진 영역을 활용합니다. Tail duplication은 추가 진입을 없애기 위해 코드를 복제하는 방법입니다. 코드 크기와 instruction memory 수요가 증가할 수 있습니다.

Hyperblock은 predication으로 제어 흐름을 명령의 조건으로 옮겨 더 넓은 영역을 구성합니다. 그러나 false predicate가 address 계산·memory access·exception을 어디까지 억제하는지는 ISA의 의미입니다. false일 때 destination만 안 쓰는 명령과 memory 접근 자체를 하지 않는 명령은 동일하지 않습니다.

## 가속기에서 확인할 부작용

조건부 DMA를 분기 앞으로 옮기면 큐 항목, event ID, SRAM buffer를 사용할 수 있습니다. 결과 tensor가 최종적으로 사용되지 않더라도 엔진 자원과 통신 부작용은 이미 발생할 수 있습니다. 따라서 control speculation에는 값 의미론뿐 아니라 resource protocol도 필요합니다.

이 toy IR은 finite straight-line이며 branch와 predication을 구현하지 않습니다. 여기서는 실제 production scheduler를 읽기 위한 전제를 학습합니다. 실제로 추가한다면 CFG semantics, observable fault/IO, predicate의 의미를 먼저 정하고 execution reference를 확장해야 합니다.

## 설계 문제

두 분기가 같은 출력 버퍼에 서로 다른 값을 쓰고 join 이후 그 버퍼를 읽는 예를 그리세요. 분기 양쪽의 연산을 모두 발행하되 write를 predicate로 막는 방식과 branch 하나만 발행하는 방식의 자원 사용을 비교하세요. 주소 범위가 틀린 쪽의 load를 predicate가 확실히 억제하는지도 적으세요.

Fisher의 trace scheduling과 CompCert의 superblock 연구를 연결해 읽으세요. 전자는 scheduling 영역을 넓히는 방법, 후자는 변환 후 경로 의미를 확인하는 방법에 초점을 둡니다. [출처](../references.md).

다음: [가속기](06-accelerator.md).
