# VLIW Lab — 컴파일러와 가속기 스케줄링

DMA·벡터·텐서 엔진을 제어하는 아키텍처를 검토하는 컴파일러 개발자를 위한 한국어 교재와 실행형 toy 프로젝트입니다. 작은 명령 스케줄에서 시작해 반복 스케줄, 저장 공간, 비동기 실행, 제약 탐색과 검증으로 확장합니다.

Python 3.9 이상과 표준 라이브러리만 필요합니다. 설치 없이 프로젝트 루트에서 실행합니다.

```sh
cd vliw-lab
python3 -m vliw_lab axpy --n 8
python3 -m unittest discover -s tests -v
```

첫 명령은 8개 원소를 14 cycle에 처리하고 `y=[10,13,16,19,22,25,28,31]`을 출력합니다. 이 cycle 수는 명시된 toy 기계의 값입니다.

## 공부 시작

[교재 목차와 학습 경로](docs/README.md)를 먼저 읽으세요. 각 장은 개념 → 계산 → 코드 → 실험 → 확인 문제 순서로 연결됩니다. [실습 안내](exercises/README.md)에는 직접 구현할 함수와 채점 명령이 있습니다. [참고 해설](exercises/solutions.py)은 별도 파일입니다.

```sh
python3 -m vliw_lab axpy --algorithm serial
python3 -m vliw_lab modulo
python3 -m vliw_lab modulo --kernel recurrence
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm exact
python3 -m vliw_lab accelerator --jitter --report build/accelerator.html
python3 -m exercises.check --reference
python3 tools/experiments.py
```

HTML 보고서를 브라우저에서 열면 cycle별 구간과 수치 표를 볼 수 있습니다. 실제 스케줄에서 생성하므로 입력 옵션을 바꾸면 그림도 바뀝니다.

## 직접 실패시켜 보기

다음 명령의 exit code 2는 의도한 거부 결과입니다.

```sh
python3 -m vliw_lab axpy --registers 8
python3 -m vliw_lab accelerator --mode static --jitter
python3 -m vliw_lab accelerator --drop-reuse
python3 -m vliw_lab queues --depth 1
```

같은 문제를 해결하는 실험:

```sh
python3 -m vliw_lab axpy --registers 9
python3 -m vliw_lab accelerator --mode tokens --jitter
python3 -m vliw_lab queues --depth 2
python3 -m vliw_lab queues --depth 1 --producer-first
```

## 구현의 범위

| 구현됨 | 후속 실습·연구 범위 |
|---|---|
| finite IR, u32 의미론, 정확한 주소의 메모리 의존성 | C frontend, 일반 pointer alias analysis |
| list scheduling, packet 형태 출력, offset 자원 점유 검사 | 실제 ISA 인코딩·LLVM backend |
| bounded modulo CSP, RecMII·ResMII | production SMS, 실제 rotating register code generation |
| 보수적 live interval 할당·간섭 검사 | spill 삽입, register class 및 ABI |
| DMA/tensor/vector event 실행과 버퍼 검사 | 실제 DMA 드라이버·메모리 모델 |
| 작은 DAG의 완전 탐색과 명시적 예산 | 대규모 CP-SAT/SMT 최적화 |
| 수치 differential test·반례·진단 | 기계 검증된 정리·RTL·실리콘 검증 |

[기계 계약](docs/chapters/01-machine.md), [검증 경계](docs/chapters/09-validation.md), [출처와 확인 시점](docs/references.md), [실행 검증 기록](docs/verification.md)을 함께 읽으세요. 이 프로젝트는 특정 회사 ISA를 모델링하지 않습니다.
