# 검증 기록

2026-11-10, 로컬 macOS의 Python 3.9.6 표준 라이브러리로 실행했습니다.

```sh
python3 tools/check_course.py
```

- Core·입출력·보고서 테스트 44개 통과.
- 학습 과제 참고 구현 7개 통과. 학습자 파일은 의도적으로 TODO 상태입니다.
- CLI 및 도구 시나리오 17개가 예상 종료 코드와 일치.
- 교재의 로컬 Markdown 링크와 그림 경로 확인.
- exact scheduler는 작은 무작위 DAG를 독립적인 Cartesian enumeration과 대조.
- seed가 다른 DMA 지연에서 completion token 실행과 수치 결과 확인.
- latency·자원·반복 의존성·register 간섭·buffer 재사용·bounded queue 반례 검사.
- HTML은 실제 연산 행과 SVG bar 수, escaping을 구조적으로 검사. SVG는 XML로 parse.

실제 명령·stdout·stderr는 [verification.json](../build/verification.json)에 생성됩니다. 측정 값은 [experiments.json](../build/experiments.json), 시각화는 [명령 스케줄](../build/axpy.html)과 [타일 파이프라인](../build/accelerator.html)에 있습니다. `build/`는 생성물이며 재생성할 수 있습니다.

브라우저 접근 host가 연결되지 않아 HTML의 브라우저 렌더링 시각 검수는 수행하지 못했습니다. 구조 검사와 화면 검수는 구분합니다.

외부 LLVM/Peano/AIR compiler를 빌드하거나 실행하지 않았습니다. 이 기록은 toy 실행 모델의 검사이며, formal soundness proof, RTL timing, 실제 hardware 실행과 성능을 검증한 기록은 아닙니다.
