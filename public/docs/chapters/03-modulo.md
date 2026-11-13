# 3. 루프를 무한히 반복할 수 있는 배치

한 반복의 명령 v를 s(v)에 배치하고 반복 k를 k×II만큼 이동시키면, v의 실제 발행 시점은 `s(v)+k*II`입니다. 이 주기성을 이용하는 것이 modulo scheduling입니다.

## 의존성 식을 유도하기

반복 k의 u가 반복 k+d의 v에 값을 전달하고 필요한 latency가 ℓ이면 다음이 필요합니다.

```text
s(v) + (k+d)*II >= s(u) + k*II + ℓ
s(v) - s(u)      >= ℓ - d*II
```

같은 반복은 d=0입니다. 이 식을 dependence cycle 전체에 더하면 왼쪽의 s들이 소거됩니다. cycle의 latency 합이 L, distance 합이 D라면 `D*II >= L`입니다. 따라서 모든 recurrence cycle에 대해 `II >= ceil(L/D)`가 필요합니다. 양의 latency를 가진 D=0 cycle은 스케줄 불가능합니다.

`recurrence_bound()`는 작은 그래프의 difference constraints를 반복 완화해 이 정수 하한을 구합니다. 마지막 |V|번째 pass에도 값이 증가하면 positive cycle이 남아 있는 것입니다. 큰 그래프용 최적 알고리즘을 구현한 것은 아닙니다.

## 자원은 residue에서 검사

반복마다 load 하나가 필요하면 1/cycle load 포트의 ResMII는 1입니다. 같은 bank의 load·store가 두 번 필요하면 그 bank의 ResMII는 2입니다. 일반적으로 resource별 1회 반복 demand를 capacity로 나눈 올림 중 최댓값을 사용합니다. Issue width도 하나의 resource입니다.

latency 3이고 자원을 3 cycle 독점하는 op를 II=2로 반복하면 같은 op의 서로 다른 반복도 충돌합니다. `(s+offset) % II`마다 모든 reservation을 더해야 합니다. op별 resource 이름을 set으로 바꾸면 이 자기 충돌을 놓칩니다.

```sh
python3 -m vliw_lab modulo
python3 -m vliw_lab modulo --shared-memory
python3 -m vliw_lab modulo --kernel recurrence
python3 -m vliw_lab modulo --mul-interval 3
```

기본 AXPY는 II=1과 `{L:0,M:2,A:5,S:6}`을 찾습니다. recurrence 예제는 latency 3의 `R(k)→R(k+1)` 때문에 RecMII=3입니다. 같은 bank에서는 ResMII=2입니다.

## 이 탐색기가 말할 수 있는 것

검색 domain은 각 op에 대해 `0 <= s < max_stages*II`입니다. 성공한 II가 MII와 같으면 처리율 하한을 달성했으므로 `rate_optimal=true`입니다. 더 높은 II에서 성공했다면 작은 II의 더 큰 stage 수까지 부정한 것은 아닙니다.

```sh
python3 -m vliw_lab modulo --max-ii 1 --max-stages 2
python3 -m vliw_lab modulo --max-ii 1 --max-stages 8
python3 -m vliw_lab modulo --budget 0
```

첫 실패는 `no_solution_in_window`, 마지막은 `budget_exhausted`입니다. 둘을 ISA에서 실행할 수 없다는 주장으로 바꾸지 마세요.

이 구현은 bounded CSP이며 SMS를 구현하지 않습니다. 실제 SMS는 recurrence 구조와 lifetime을 고려해 노드 순서를 정하고 탐색 비용을 줄입니다. LLVM 구현과 비교할 때는 노드 정렬·배치·자원 확인·loop rewrite를 각각 대응시키세요. toy modulo 결과는 주기적 timing 검사이며, prologue/epilogue와 rotating register를 생성한 실행 파일은 아닙니다. 유한 AXPY의 수치 실행은 별도 finite scheduler에서 합니다.

과제 3: dependence 식 판정. 읽을 코드: [modulo.py](../../vliw_lab/modulo.py). 다음: [레지스터](04-registers.md).
