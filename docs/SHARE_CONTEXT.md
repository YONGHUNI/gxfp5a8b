# LG Gram GXFP5A8B Linux 드라이버 연구 요약

2026-12-21 기준. 독립적인 실험 프로젝트이며 현재 로그인에 사용할 수 없다.

## 목표와 연구 요청

LG Gram 14Z990-GR5DK 내장 Goodix SPI 지문 센서를 NixOS에서 libfprint와 fprintd로 사용하고 Windows Hello 등록을 보존하는 것이 목표다. 현재 가장 중요한 질문은 이 기종의 인증된 센서 통신을 지원하는 공식 SDK, 세션 API, 호환 드라이버 또는 문서화된 초기 등록 절차가 있는지다.

공개 자료와 Windows의 비민감 장치 메타데이터를 이용해 검토해 달라. 각 판단의 근거와 출처, 적용되는 모델, 확인되지 않은 가정을 구분해 달라. 장치 고유값, 원시 로그, 지문, OTP 원문, 인증 정보는 수집하지 않는다. 키 추출, 인증 우회, 펌웨어 및 설정 변경은 제외한다. 실제 장치 조작이나 관리자 작업은 목적과 위험을 설명하고 사용자 승인을 먼저 받아야 한다.

## 실제 LG Gram에서 확인한 범위

- ACPI GXFP5A8B, SPI1 CS0, Mode 0, 8비트. ACPI 선언은 10 MHz이며 시험은 1 MHz에서 진행했다. GPIO 48은 상승 에지 IRQ 입력이다. GPIO 49는 출력이며 용도는 미확인이다.
- 펌웨어 GF3268_GM168SEC_APP_20011, CPU 00 A1, 칩 ID 0x220C. Python과 C에서 MCU 리셋 및 칩 식별 성공.
- Python에서 OTP 응답 본문 32바이트와 전송 체크섬을 확인했다. 내용이나 용도는 확인하지 않았다.
- 센서의 첫 TLS ClientHello를 수신했다. 본문 52바이트, legacy_version 0x0303, 제안 목록 0x00AE와 0x00FF. 센서가 클라이언트이며 0x00AE는 TLS_PSK_WITH_AES_128_CBC_SHA256이다. 로컬 OpenSSL이 실측 ClientHello에서 0x00AE를 선택하고 ServerHello와 ServerHelloDone을 생성했다. 실제 센서에 TLS 응답을 보내지 않았다. 인증과 지문 수신은 미검증이다.

## 가상 환경에서만 확인한 범위

- Python과 C OpenSSL 서버에서 합성 클라이언트와 TLS 1.2 인증을 시험했다. 32바이트 시험 키 길이와 Client_identity는 합성 설정이다. 실제 센서의 키 길이와 식별자는 미확인이다. 과거 언급된 592바이트 자료의 존재와 의미도 검증되지 않았다.
- 비교 기종의 12비트 영상 구조를 참고해 합성 데이터로만 변환과 배경 보정을 시험했다. [108×88 후보 형식](GRAM_CAPTURE.md)은 실기 검증 전이다.
- libfprint 가상 장치에서 동일 합성 패턴을 5회 등록했다. 80×64 패턴은 특징점 3개로 비교기의 최소 10개에 미달해 동일 패턴도 거부됐다. 별개 256×256 대조군은 같은 패턴과 이동한 패턴을 수락하고 다른 패턴을 거부했다. 기본 임계값 40을 유지했다. 실제 지문 인증 정확도를 의미하지 않는다.
- 3단계 영상 브랜치의 pytest 390개와 하위 사례 8개 통과. 실기기 자동 탐지는 의도적으로 비활성화했다.

## Windows 조사 결과

Windows에서 Goodix Fingerprint SPI Device 3.1.100.290, WbdiSpi.inf, Wbdi.dll과 GoodixEngineAdapter.dll을 확인했다. 기존 페어링을 유지하는 Linux 인증 경로는 확인하지 못했다. [TLS 검토 기록](TLS_FIRST_FLIGHT.md)에 판단 근거를 정리했다.

## 비교 자료

- [USB GM168SEC](https://github.com/mrcook1e-ai/goodix-gm168) 계열이 유사하나 USB 장치다.
- [Huawei SPI](https://github.com/szlukabence/goodix-fingerprint-spi-linux) 초기화 명령 일부가 겹치지만 칩 ID와 TLS 암호군이 다르다.
- [다른 LG Gram의 GXFP5A8B](https://github.com/pp-gomes/goodix-gxfp5a8b-linux) ACPI ID가 같아도 펌웨어와 인증 호환성 확인이 필요하다.
- [libfprint 지원 목록](https://fprint.freedesktop.org/supported-devices.html), [Microsoft Update Catalog](https://www.catalog.update.microsoft.com/Search.aspx?q=ACPI%5CGXFP5A8B)
