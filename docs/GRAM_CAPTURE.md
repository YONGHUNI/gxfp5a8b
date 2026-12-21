# LG Gram GXFP5A8B 촬영 형식 대조

14Z990-GR5DK에서는 실제 TLS 인증과 촬영이 아직 이루어지지 않았다. GX_SPI_GRAM은 같은 센서 앱을 쓰는 공개 구현에 근거한 우선 검증 대상이다. 기존 USB GM168과 SPI ST411 형식은 다른 모델의 비교용으로 유지한다.

## 비교한 코드

- [vietnqw의 형식 정의](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/src/proto.h)와 [촬영 처리](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/src/sensor.c)는 108×88 영상과 12비트 포장을 사용한다.
- [assdaxan의 형식 정의](https://github.com/assdaxan/lg-gram-fingerprint-17zd990/blob/4e0b421b47ce3aa4fa5bd74503470ef578d331ca/src/proto.h)와 [촬영 처리](https://github.com/assdaxan/lg-gram-fingerprint-17zd990/blob/4e0b421b47ce3aa4fa5bd74503470ef578d331ca/src/sensor.c)는 B2 본문과 복호화 결과의 길이를 엄격히 검사한다. 두 저장소의 proto.c는 바이트 단위로 동일하므로 독립된 두 실측으로 간주하지 않는다.

| 항목 | 기존 SPI ST411 | GX_SPI_GRAM |
|---|---|---|
| 영상 | 64×80 | 108×88 |
| 행 구성 | 96바이트 + 36바이트 패딩 | 162바이트 연속 |
| 복호화된 영상 레코드 | 앞 8 + 10,560 + 뒤 5 | 14,256 + 뒤 4 |
| B2 본문 | 모의 분할 전송 | 앞 9 + TLS 헤더 5 + 암호문 14,320 |

기존 4픽셀 단위 디코더를 재사용했다. 끝 4바이트의 의미는 미확인이다. TLS 엔진이 레코드를 검증한 후 영상에서 제외한다. 형식은 호출자가 명시하고 길이가 맞지 않으면 자동으로 다른 형식을 시도하지 않는다. gx_capture 구조체의 크기가 변경되어 C 호출부와 외부 바인딩도 함께 다시 빌드해야 한다.

## 수신과 실기 한계

두 프로젝트는 인증 후 센서 설정을 적용하고 접촉 감지 채널과 배경을 측정한다. 손가락 접촉을 기다린 뒤 촬영하고 해제를 확인한다. 이 프로젝트에는 설정 쓰기나 실기 촬영 명령을 추가하지 않았다.

[17ZD990의 읽기 구현](https://github.com/assdaxan/lg-gram-fingerprint-17zd990/blob/4e0b421b47ce3aa4fa5bd74503470ef578d331ca/src/device.c)은 0x3b00에서 다시 읽는다. 기존 모의 B2 경로는 0x4062를 고정 사용한다. 새 gx_session_gram_window는 먼저 받은 B2 헤더와 별도의 읽기 버퍼를 인수로 받아 레코드 후보를 하나만 허용한다. 모호하거나 잘렸거나 인증에 실패하면 세션을 폐기한다. 직접 장치를 읽지 않는다.

모의 시험은 Mbed TLS 클라이언트와 두 서버에서 14,334바이트 B2 본문을 재현했다. 별도 버퍼의 시작 오프셋 13, 1400, 4109는 시험값이다. libfprint 격리 시험에서 별도로 합성 영상을 FpImage로 변환했다. 실제 Linux 식별용 gx-linux.c는 송수신 각각 64바이트로 제한되며 그대로 유지한다. 실기 검증에는 기존 페어링을 유지하는 인증 수단, 긴 SPI 전송 가능 여부와 실제 레코드 위치 확인이 필요하다.
