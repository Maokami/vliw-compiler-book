# 6. 명령에서 타일과 SRAM으로

타일 k를 `DMA load → tensor → vector → DMA store`로 처리합니다. 구현은 실제 2×2 정수 행렬곱 뒤에 bias 1과 ReLU를 적용합니다. 가중치 `[[2,1],[1,3]]`는 이미 엔진에 있다고 가정하므로 weight DMA 비용은 없습니다.

단계 duration은 L=4,T=6,V=2,S=3입니다. 각 엔진은 한 작업을 실행하는 동안 점유됩니다. 코어 예제의 fully pipelined multiplier와 다른 자원 계약입니다.

## 처리량 하한

load/store가 독립적이면 resource 하한은 `max(4,6,2,3)=6`입니다. 공유하는 단일 DMA 엔진이면 load와 store의 점유를 합쳐 `max(4+3,6,2)=7`입니다. 공유 resource의 demand를 분리해 최댓값만 취하면 잘못된 하한을 얻게 됩니다.

```sh
python3 -m vliw_lab accelerator --mode static
python3 -m vliw_lab accelerator --shared-dma
python3 -m vliw_lab accelerator --buffers 1
```

6개 타일의 기본 결과는 45 cycle이고 tensor 시작은 4,10,16,22,28,34입니다. 첫 타일 완료 15 이후 마지막 타일까지 5×6이 더해집니다. load는 가능한 시점에 일찍 발행하므로 타일별 load 시작 간격이 항상 6인 것은 아닙니다. 정상 상태 tensor 처리 간격과 각 엔진의 발행 간격을 구분하세요.

공유 DMA의 기본 heuristic 결과는 49 cycle입니다. 하한 7을 달성하는 전역 최적 스케줄이라는 주장은 하지 않습니다.

![Tile execution timeline](../figures/accelerator.svg)

## 버퍼의 마지막 사용

버퍼 B개를 순환 사용하면 k와 k+B가 같은 공간을 사용합니다. 이 구현은 읽기가 작업 전체 구간 동안 계속될 수 있다고 보수적으로 가정합니다.

```text
T(k) 완료 → L(k+B) 시작  : 입력을 너무 일찍 덮어쓰지 않음
S(k) 완료 → T(k+B) 시작  : 출력 저장이 읽는 중에 덮어쓰지 않음
```

이는 L(k)→T(k)→V(k)→S(k)의 데이터 준비 edge와 역할이 다릅니다.

```sh
python3 -m vliw_lab accelerator --drop-reuse
```

이 명령은 reuse edge를 제거하고 buffer lifetime checker가 충돌을 거부하는 것을 보여 줍니다. engine resource만 검사하면 서로 다른 엔진의 SRAM 충돌을 놓칩니다.

균일한 주기 모델에서 버퍼를 H cycle 보유하고 새 타일을 II마다 시작하면 `B >= ceil(H/II)`가 필요합니다. 하지만 가변 지연, 서로 다른 tile 크기, branch에서는 이 식 하나로 충분한 배치를 보장하지 못합니다. 실제 수명 구간과 용량을 검사해야 합니다.

## 실행 의미와 한계

데이터는 issue 시 capture하고 완료 시 buffer에 commit합니다. checker는 더 보수적으로 완료까지 reader를 보호합니다. memory에는 tile tag도 붙여 동시 충돌 없이 오래된 타일을 읽는 경우를 잡습니다. 이 모델의 completion token은 모든 엔진에 write가 보인다는 뜻입니다. 실제 DMA가 제공하는 fence·cache coherence 계약은 별도로 정의해야 합니다.

과제 5: reuse edge 생성. 코드: [accelerator.py](../../vliw_lab/accelerator.py). 다음: [프로토콜](07-protocols.md).
