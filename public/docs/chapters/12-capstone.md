# 12. 아키텍처 기능을 실험 가능한 가설로 바꾸기

이 과정의 마지막 산출물은 'VLIW가 좋다'는 판정이 아니라 특정 workload와 자원 계약에서 어떤 기능이 병목을 바꾸는지 설명하는 보고서입니다.

## 먼저 재현할 실험

```sh
python3 tools/experiments.py
```

`build/experiments.json`은 명령 모델과 tile 모델의 결과를 각각 기록합니다. 이 cycle 수를 실제 칩의 속도나 초 단위 latency로 바꾸지 마세요. clock frequency, memory bandwidth, runtime overhead가 모델에 없습니다.

## Capstone A: 저장 공간과 스케줄의 공동 탐색

가설: register/buffer를 늘리지 않고 issue를 늦춰 feasible schedule을 얻을 수 있다.

1. 기존 peak 9인 AXPY 스케줄을 기준으로 삼습니다.
2. lower register pressure를 우선하는 scheduler priority를 만듭니다.
3. makespan과 peak를 함께 표로 비교합니다.
4. spill을 추가한다면 store/reload의 값 버전, memory edge, bank resource를 갱신합니다.
5. 새 instruction stream을 다시 검사하고 수치 실행합니다.

할당이 성공했다는 이유만으로 spill 수치 의미가 검증되었다고 보고하지 않습니다.

## Capstone B: 엔진 인터페이스

가설: tensor 전체 완료보다 이른 input-consumed event가 입력 SRAM 요구량을 줄인다.

현재는 입력 buffer를 T 완료까지 보호합니다. 실제 마지막 읽기가 더 이르다는 새 계약을 정의하고 access interval과 release token을 분리하세요. 단순히 edge latency만 줄이면 기존 conservative reader interval과 충돌합니다. checker와 simulator의 계약을 함께 바꾸고, 너무 이른 release를 거부하는 반례를 만드세요.

## Capstone C: SMT/CP-SAT scheduling

가설: joint bank placement가 고정 placement의 최적 스케줄보다 개선된 결과를 만든다.

작은 DAG와 2-bank memory에서 시작합니다. bank 변수와 issue 변수, 각 bank의 cycle별 용량을 함께 제약하세요. 새 외부 solver는 선택 사항이며 기본 프로젝트에는 포함하지 않았습니다. status는 feasible/optimal/infeasible/unknown을 구분하고 모든 해는 기존 checker 또는 확장 checker로 검사합니다. toy enumeration과 작은 문제에서 대조하세요.

## 보고서 양식

- workload와 의미: 입력 범위, observable output, 수치 모드.
- 기계 계약: issue width, latency, 점유, bank, 큐, completion visibility.
- 가설과 baseline: 무엇 하나를 바꾸는지.
- 재현: 명령, machine JSON, seed, 코드 revision 또는 파일 보관.
- 결과: makespan, steady-state II, storage peak, code size, search nodes/time.
- 정확성: checker, numerical reference, corruption test 결과.
- 경계: toy 모델·외부 논문 보고·RTL·실리콘 중 실제 근거가 어디까지인지.

## 아키텍처 회의에 가져갈 질문

packet 부분 발행, operand sample 시점, done의 가시성, event 재사용, engine backpressure, interrupt의 drain 여부, 세대별 latency 변경 시 binary 호환성을 명세하세요. 각 기능은 compiler가 사용할 수 있는 계약과 구현 비용을 함께 제시해야 합니다.

[처음으로](../README.md).
