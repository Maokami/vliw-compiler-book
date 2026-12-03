# 독립 검토 정정 후 반영

기준은 `a10d38a`다. 오른쪽 agy 세션의 원래 보고서와 `correction.md`,
호스트의 원전 대조 결과를 구분해 반영했다.

| 지적 | 반영 |
|---|---|
| R-01 / T-04 | 6.6.3절의 `N ≥ 1인`을 다음 말과 연결했다. 짧은 루프 처리의 세 방법은 목록으로 나누고 조건·수치는 유지했다 |
| R-02 / T-04 | 14.3절의 `주 검사기는` 중간에 들어간 문단 경계를 고쳤다. 검증 범위 확장과 검사 방법을 완결된 두 문장으로 썼다 |
| R-03 / T-05 | 8.1절의 `타깃 레지스터 블록`을 `분기 목적지 블록`으로 바로잡았다 |
| R-04 / T-01 | HPL-PD §3.2의 P+EQ, S+LEQ 조합은 경향이며 필수는 아니라는 조건을 확인해 TODO를 해소했다 |
| R-05 / T-02 | 고정 LLVM 소스의 HugeRegion 기본값 500과 store-sequencing이 꺼진 경로의 조건을 명시했다. 현재 스냅샷에 없는 옵션에 관한 TODO는 제거했다 |
| R-06 | CONTRACT §7에 `data-reservation-demo`의 초기화 파일, 발행 범위 0–8, 지연 3·1, WB 용량 1과 검사 범위를 기록했다 |
| R-09 | 15장·부록 B의 형식 증명 자료에 `Vliw/Ch11`이 개정 전 장 번호임을 안내했다 |

HPL-PD 근거는 Version 1.1 §3.2 인쇄 10–11쪽이다.
[원본 PDF 미러](https://shiftleft.com/mirrors/www.hpl.hp.com/techreports/93/HPL-93-80R1.pdf)의
확인 결과를 사용했다. LLVM 근거는 책이 고정한 SHA의
[옵션 선언](https://github.com/llvm/llvm-project/blob/2d75ce3c5ba88efcebe2638628dc128117762c43/llvm/lib/CodeGen/ScheduleDAGInstrs.cpp#L79-L95)과
[한도 처리](https://github.com/llvm/llvm-project/blob/2d75ce3c5ba88efcebe2638628dc128117762c43/llvm/lib/CodeGen/ScheduleDAGInstrs.cpp#L1015-L1029)다.

R-07·R-08·R-10은 원문에 이미 있는 설명을 놓쳤거나 절 내용을 잘못 요약한 지적이어서
정정 보고서가 철회했다. HTML 줄 수를 맞추기 위한 증량과 중복 설명은 추가하지 않았다.
이 수정은 확인된 편집 오류와 명세 기록을 해결한 것이며, 교재의 모든 고급 주제나
외부 구현이 완전히 검증됐다는 승인은 아니다.

문체 규칙에도 문장 단위로 문단을 나누고, 레지스터와 분기·전송 목적지를 문맥으로
구분하도록 적었다. 수정 문단은 앞뒤 문장과 이어 읽어 확인한다.
