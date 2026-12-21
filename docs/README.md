# GXFP5A8B 문서 안내

**실제 센서는 TLS ClientHello 수신까지 확인했다.** Linux 지문 등록과 로그인은 지원하지 않는다. 처음 읽을 때는 [현재 상태](STATUS.md) → [실행 계획](PLAN.md) → [장기 목표](ROADMAP.md) 순서를 권한다.

| 질문 | 문서 |
|---|---|
| 어떤 장치에서 어디까지 통신했나? | [하드웨어](HARDWARE.md) · [프로토콜](PROTOCOL.md) |
| Windows와 NixOS에서 같은 센서를 쓸 수 있나? | [페어링 방식 비교](PAIRING.md) · [Windows 조사](WINDOWS.md) |
| 센서 변경과 복구에는 어떤 위험이 있나? | [위험 및 복구](RISKS.md) · [칩 식별 시험 당시 평가](CHIP_ID_RISK.md) |
| TLS 서버 응답을 왜 전송하지 않았나? | [TLS 실험과 판단 근거](TLS_FIRST_FLIGHT.md) |
| 영상 기하와 보정은 어떻게 검증했나? | [Gram 영상 형식](GRAM_CAPTURE.md) · [배경 보정](CONTACT_CALIBRATION.md) |
| 실기기 없이 어떻게 재현하나? | [테스트 안내](../tests/README.md) · [TOD 로더 검증](TOD_TEST.md) |
| 어떤 사례를 참고했나? | [근거와 참고 프로젝트](REFERENCES.md) · [공유용 요약](SHARE_CONTEXT.md) |

공개 문서는 장치별 고유값, 인증 정보, 원시 로그, 생체 자료를 포함하지 않는다. 실측, 외부 사례, 모의 시험을 구분하고 결론이 바뀌면 근거 문서와 상태 기록을 함께 수정한다.
