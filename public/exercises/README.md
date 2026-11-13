# 직접 구현하는 7개 과제

core 구현은 바로 실행할 수 있습니다. 이 폴더는 별도의 학습자 작업 공간입니다. `answers.py`의 TODO를 채우고 한 과제씩 실행하세요.

```sh
python3 -m exercises.check --exercise 1
python3 -m exercises.check
python3 -m exercises.check --reference
```

학습자 파일은 처음에 TODO로 실패합니다(exit 1). 기본 core 테스트와 참고 구현 채점은 통과해야 합니다. 참고 답은 [solutions.py](solutions.py)에 있습니다. 채점기는 대표적인 계약 사례를 검사하며 모든 입력에 대한 증명은 아닙니다.

| 과제 | 구현할 함수 | 공부할 장 | 주의할 경계 |
|---|---|---|---|
| 1 | `raw_edges(program)` | [2장](../docs/chapters/02-dependencies.md) | 문자열 operand만 value 참조; memory edge 제외 |
| 2 | `ready_at(ops,edges,starts,now)` | [2장](../docs/chapters/02-dependencies.md) | predecessor가 issue된 것과 결과가 준비된 것은 다름 |
| 3 | `dependence_ok(edges,starts,ii)` | [3장](../docs/chapters/03-modulo.md) | distance의 부호; resource 검사와 분리 |
| 4 | `pressure(intervals)` | [4장](../docs/chapters/04-registers.md) | [a,b)와 [b,c)는 겹치지 않음 |
| 5 | `reuse_edges(tiles,buffers)` | [6장](../docs/chapters/06-accelerator.md) | input과 output의 release producer가 다름 |
| 6 | `admission_order(commands)` | [7장](../docs/chapters/07-protocols.md) | 순열을 반환; FIFO 깊이 1에서 진행해야 함 |
| 7 | `resource_bound(ops,machine)` | [8장](../docs/chapters/08-search.md) | latency가 아닌 점유 demand, issue width 포함 |

## 과제별 추가 확인

1. 같은 producer가 두 operand에 등장해도 edge set에는 한 번 들어갑니다. load와 store의 memory 순서를 추가하려면 어떤 분석이 더 필요한지 적으세요.
2. cycle 0에 issue한 latency 3 연산의 소비자는 cycle 2에서 ready가 아닙니다. source 순서가 아닌 resource 적합성까지 넣으면 scheduler로 확장됩니다.
3. `s(v)+d*II >= s(u)+latency`를 먼저 손으로 유도하세요. dependence_ok가 참이어도 같은 슬롯 충돌이 남을 수 있습니다.
4. 같은 시각의 시작과 끝을 함께 합산하세요. 빈 입력은 0입니다. 그 후 고정 AXPY의 interval들을 넣어 peak 9를 재현하세요.
5. k>=B에 대해 `T(k-B)→L(k)`와 `S(k-B)→T(k)`를 반환합니다. 이 과제는 data-ready edge를 반환하지 않습니다.
6. B0가 A0보다 먼저 admission되도록 만드는 것이 출발점입니다. 반환 순서가 최적 latency를 보장하는지도 따로 생각하세요.
7. `model.reservations()`와 `model.capacity()`는 사용해도 됩니다. resource별 demand를 모두 더하고 올림 나눗셈을 하세요. 빈 입력은 0입니다.

끝나면 [capstone](../docs/chapters/12-capstone.md) 중 하나를 선택해 실제 core에 연결하세요. 학습자 함수는 자동으로 core scheduler를 교체하지 않습니다. 먼저 작은 계약을 익힌 뒤 직접 연결하는 단계입니다.
