# 9. 탐색기와 검사기의 신뢰 경계

scheduler가 스케줄을 만들고 자신이 만들었다는 이유로 안전하다고 선언하면, 검색 중 resource 예약 버그를 찾기 어렵습니다. 이 프로젝트의 `validate()`는 결과 assignment에서 전체 resource occupancy를 다시 구성합니다. scheduler의 mutable reservation table을 전달받지 않습니다.

## 서로 다른 주장

| 검사 | 실제 확인 내용 | 포함하지 않는 것 |
|---|---|---|
| finite schedule checker | 주어진 graph·기계 모델의 timing/resource 제약 | graph 추출 자체의 정당성 |
| modulo checker | 무한 주기 모델의 dependence와 residue demand | 실제 loop rewrite·물리 register |
| differential execution | 주어진 입력에서 source와 timed 실행의 최종 메모리 일치 | 모든 입력에 대한 증명 |
| allocation checker | 명시된 interval과 register assignment의 간섭 | 실제 ABI·spill 정확성 |
| accelerator checker | token 순서·engine·buffer 수명 | 실제 memory visibility 구현 |
| queue executor | 주어진 command stream·capacity의 실행 | 모든 프로그램의 progress 정리 |

원본과 결과 프로그램의 의미 보존을 보편적으로 주장하려면, 예를 들어 모든 허용된 메모리 m에 대해 `observe(run(source,m)) = observe(run(target,m))`를 보여야 합니다. 이 toy의 unsigned 정수 모델은 결정적이지만 일반 언어에서는 UB, fault, IO, nondeterminism 때문에 refinement 관계가 필요할 수 있습니다.

## 의도적으로 손상하기

1. 저장한 스케줄에서 M0를 cycle 1로 옮깁니다: latency 실패.
2. L1을 cycle 0으로 옮깁니다: 같은 issue slot 충돌.
3. WB reservation offset을 바꿉니다: 서로 다른 issue cycle의 미래 충돌.
4. 두 겹치는 live interval에 같은 register를 줍니다: allocation 실패.
5. input reuse edge를 제거합니다: buffer lifetime 실패.
6. nominal plan을 유지하고 DMA duration만 늘립니다: completion 순서 실패.

테스트에는 작은 exact scheduling 결과를 독립적인 Cartesian enumeration과 비교하는 경우도 있습니다. checker와 scheduler가 같은 잘못된 가정을 공유할 수 있으므로 다른 경로의 근거를 추가하는 것입니다. arithmetic primitive 일부는 reference와 timed interpreter가 공유하므로 닫힌 형태의 예상 출력도 검사합니다.

## Translation validation 연구와 연결

CompCert KVX의 superblock 연구는 비신뢰 optimizer의 제안을 검증된 checker로 검사하는 구조를 제공합니다. toy에서는 비슷한 책임 분리를 배우되 checker의 soundness를 정리 증명기로 증명하지 않았습니다. solver가 optimal을 보고하는 것과 semantic checker가 sound하다는 것도 서로 다른 보장입니다.

추가 과제: IR의 상수 하나를 잘못 바꾸는 변환을 넣으세요. 스케줄 checker는 여전히 통과할 수 있습니다. differential oracle과, 변환 전후 symbolic expression 비교가 각각 무엇을 잡을 수 있는지 설명하세요.

실행: `python3 -m unittest discover -s tests -v`. 다음: [공개 구현](10-implementations.md).
