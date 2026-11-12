# 읽고 실행하는 순서

이 과정의 중심 질문은 **어떤 시간·자원 계약이 주어져야 컴파일러가 병렬 실행을 안전하게 구성할 수 있는가**입니다. SSA, DAG, 기본적인 compiler pass를 안다고 가정하되 VLIW 경험은 요구하지 않습니다.

모든 명령은 프로젝트 루트에서 실행합니다. 각 장의 확인 문제에 먼저 답한 뒤 코드와 해설을 읽으세요. 명령의 출력 숫자가 달라지면 옵션과 기계 모델부터 확인합니다.

| 단계 | 교재 | 끝나면 할 수 있는 일 | 실습 |
|---|---|---|---|
| 1 | [기계와 실행 의미](chapters/01-machine.md) | 발행·완료·latency·occupancy 구분 | `axpy` |
| 2 | [의존성과 list scheduling](chapters/02-dependencies.md) | 합법 스케줄과 좋은 스케줄 구분 | 과제 1·2 |
| 3 | [Modulo scheduling](chapters/03-modulo.md) | ResMII·RecMII 계산, 주기적 자원 검사 | 과제 3 |
| 4 | [레지스터와 저장 공간](chapters/04-registers.md) | 수명·pressure·재사용 관계 설명 | 과제 4 |
| 5 | [분기와 global scheduling](chapters/05-control.md) | speculation·predication의 정확성 전제 설명 | 설계 문제 |
| 6 | [가속기 타일 파이프라인](chapters/06-accelerator.md) | 데이터 준비·버퍼 재사용 의존성 구성 | 과제 5 |
| 7 | [가변 지연과 유한 큐](chapters/07-protocols.md) | token 안전성과 진행 가능성 구분 | 과제 6 |
| 8 | [제약 탐색과 최적성](chapters/08-search.md) | 최적·불가능·예산 소진 구분 | 과제 7 |
| 9 | [스케줄 검증](chapters/09-validation.md) | 검사·테스트·증명의 경계 설명 | corruption 실험 |
| 10 | [공개 구현 읽기](chapters/10-implementations.md) | Peano·Hexagon·AIR의 계층 구분 | source worksheet |
| 11 | [PL 연구와 최근 연구](chapters/11-research.md) | 연구의 전제·보장·평가 범위 비교 | 논문 worksheet |
| 12 | [아키텍처 capstone](chapters/12-capstone.md) | 기능 추가를 측정 가능한 가설로 전환 | 실험 보고서 |

첫 회독은 1→2→3→6→7을 따라 전체 실행을 잡고, 두 번째 회독에서 4→5→8→9를 연결하세요. 10·11에서는 이전 장의 구체적 문제를 해당 구현·논문의 모델에 대응시키면 됩니다.

## 학습 기록

각 실험에서 다음 네 항목을 남기세요.

1. 실행 전 예측: 어떤 제약이 처리량을 제한하는가.
2. 실행 명령과 옵션, 실제 출력.
3. 예측과 차이가 있다면 그 원인이 있는 함수·조건.
4. 이 결론이 적용되지 않는 모델 경계.

[SOTA 출처](references.md)는 읽기 순서와 evidence를 담고 있습니다. 최신 논문이라는 이유만으로 production 구현이나 검증된 성능 우위라고 취급하지 않습니다.
