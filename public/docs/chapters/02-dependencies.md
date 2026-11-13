# 2. 합법적인 순서와 좋은 선택

프로그램에서 명령을 옮기려면 어떤 값과 부작용이 순서를 요구하는지 알아야 합니다. `L0→M0→A0→S0`는 RAW 의존성입니다. 레지스터 이름을 바꿔도 M0가 L0의 값을 기다린다는 사실은 남습니다.

WAR는 아직 읽지 않은 값을 덮어쓰는 문제이고 WAW는 두 쓰기의 순서 문제입니다. 레지스터 renaming은 이름 충돌을 없앨 수 있지만 메모리 alias 관계나 실제 데이터 의존성을 없애지는 못합니다.

## 이 IR의 alias 계약

배열 이름은 서로 다른 allocation입니다. 배열 이름과 정수 index가 둘 다 같을 때만 같은 주소입니다. `dependencies()`는 같은 주소의 두 memory op 중 하나가 store이면 원래 순서를 보존합니다. WAR도 producer의 전체 latency를 기다리는 보수적 모델입니다. 일반 C pointer, 부분 겹침, volatile, atomic, DMA는 분석 대상이 아닙니다.

다른 주소 두 개가 같은 bank에 있으면 의미상 독립적이어도 자원은 충돌할 수 있습니다. `--shared-memory`는 x와 y를 같은 1-port bank로 배치합니다.

```sh
python3 -m vliw_lab axpy --n 12
python3 -m vliw_lab axpy --n 12 --shared-memory
```

첫 명령의 처리량을 그대로 기대하면 안 됩니다. 반복마다 bank 접근이 load·store 두 번 생기기 때문입니다.

## List scheduling

`ready`에는 모든 predecessor가 발행되었고 해당 latency가 지난 명령만 들어갑니다. 위상 정렬은 predecessor의 순서만 지키므로 이것만으로 timing은 보장되지 않습니다.

기본 priority는 남은 critical path의 길이입니다. 마지막 명령의 완료까지 계산한 height가 큰 연산을 먼저 택합니다. 동점은 결정적인 source/topological 순서로 풉니다. 선택 후에는 각 resource의 미래 점유까지 예약합니다. 예를 들어 `Use("WB",offset=2)`는 현재 발행 슬롯이 비어 있어도 2 cycle 뒤의 WB 충돌 때문에 발행을 막을 수 있습니다.

스케줄의 legal 여부와 priority의 품질은 다릅니다. 다음 반례는 기본 heuristic이 최적임을 보장하지 않음을 보여 줍니다.

```sh
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm list
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm exact
```

결과는 8 대 7 cycle입니다. n0의 긴 경로부터 시작하면 첫 multiply가 cycle 2까지 늦어집니다. 최적 스케줄은 n2를 먼저 만들고 cycle 1부터 multiply를 발행합니다. 세 multiply의 파이프라인을 더 일찍 채우는 선택이 이깁니다.

## 독립적으로 검사하기

```sh
python3 -m vliw_lab axpy --n 2 --save-schedule build/two.json
```

저장한 JSON의 M0를 cycle 1로 바꾸고 `--schedule-input build/two.json`으로 다시 실행하세요. 값 준비 전에 발행하므로 dependence 진단이 나와야 합니다. L1을 cycle 0으로 바꾸면 LD 자원 충돌을 검사할 수 있습니다.

과제 1은 RAW edge 추출, 과제 2는 ready 집합 선택입니다. 읽을 코드: [schedule.py](../../vliw_lab/schedule.py). 다음: [modulo scheduling](03-modulo.md).
