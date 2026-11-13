# 8. 좋은 스케줄을 찾았다는 주장과 최적이라는 주장

```sh
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm list
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm exact
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm exact --budget 0
```

앞의 두 명령은 8과 7 cycle입니다. 마지막은 합법적인 8-cycle incumbent를 반환하면서 `budget_exhausted`를 출력합니다. 탐색을 멈췄다는 사실을 `optimal`로 표시하지 않습니다.

## 작은 finite-domain CSP

op별 issue time tᵢ를 정수 변수로 둡니다. horizon H에서 다음을 만족하는 assignment를 찾습니다.

```text
0 <= tᵢ
모든 edge i→j: tⱼ >= tᵢ + latency(i,j)
모든 resource r,cycle c: Σ demand(i,r,c-tᵢ) <= capacity(r)
모든 i: tᵢ + extent(i) <= H
```

extent는 결과 latency와 마지막 resource 점유 종료 중 큰 값입니다. 완료 후에도 unit을 점유하는 기계를 허용하므로 objective는 결과 값 준비뿐 아니라 resource drain도 포함합니다.

`exact_schedule()`은 먼저 list schedule을 incumbent로 얻습니다. critical-path와 전체 resource demand로 lower bound를 구하고, 작은 H부터 모든 정수 시작 시점을 탐색합니다. predecessor가 먼저 변수에 할당되도록 하지만, 실제 issue time 순서를 source 순서로 제한하지는 않습니다.

H보다 작은 모든 horizon이 불가능함을 확인하고 H에서 해를 얻으면 이 유한 모델의 makespan 최적입니다. 이 증거는 검사된 machine description이 실제 하드웨어와 같다는 증거까지 포함하지 않습니다.

## 반례를 손으로 설명하기

`greedy-trap.json`의 n0,n1,n2는 하나의 ADD 자원을 쓰는 copy입니다. n1은 n0에 의존합니다. n3,n4,n5는 한 multiply 포트로 발행해야 합니다. n2를 먼저 만들면 첫 multiply를 cycle 1에 시작할 수 있습니다. n0부터 시작하면 첫 multiply가 2로 늦어집니다. 출력 y는 두 스케줄 모두 `[4,2,2]`입니다.

완전 탐색이 compiler 전체의 모든 최적화를 탐색하는 것은 아닙니다. instruction selection, algebraic rewrite, register allocation과 bank placement는 고정되어 있습니다. 이 범위를 넓히는 것이 integrated optimization 연구입니다.

## CP-SAT/SMT로 옮기는 확장

한 방법은 xᵢ,ₜ를 'op i가 t에 issue'하는 Boolean으로 두고 `Σₜ xᵢ,ₜ=1`을 강제하는 것입니다. 자원 capacity는 각 cycle에 기여하는 x의 합으로 표현할 수 있습니다. tᵢ는 `Σₜ t*xᵢ,ₜ`로 표현합니다. horizon이 크면 변수와 constraint가 빠르게 늘어납니다.

실용 구현에서는 heuristic incumbent, domain reduction, symmetry breaking, 시간 예산을 결합합니다. timeout의 feasible/unknown, infeasible 증명, optimal 증명을 결과 타입에서 구분해야 합니다. toy의 node budget은 wall-clock limit과 다릅니다.

과제 7은 resource 하한입니다. 코드: [exact.py](../../vliw_lab/exact.py). 다음: [검증](09-validation.md).
