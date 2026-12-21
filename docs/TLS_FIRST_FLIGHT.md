# 2단계 · TLS 첫 응답 전송 판단

**현재 결정은 실기기 송신 보류다.** 실제 LG Gram 14Z990-GR5DK의 GXFP5A8B에서 받은 ClientHello를 Python OpenSSL이 처리했다. 호스트가 생성한 ServerHello와 ServerHelloDone을 메모리에서 확인하고 폐기했다. 센서의 응답 수락과 인증 성공은 아직 확인하지 않았다.

## 첫 응답으로 확인할 수 있는 범위

[TLS PSK 절차](https://www.rfc-editor.org/rfc/rfc4279.html#section-2)에서 클라이언트가 다음에 보내는 식별자와 사전 공유 키는 서로 다르다. 센서가 다음 메시지를 보내더라도 그 자체로 양측의 인증이 완료되거나 Linux에서 사용할 인증 수단이 생기지는 않는다. 이 단계의 실기기 시험이 답할 수 있는 질문은 센서가 서버의 첫 응답 형식과 전송 방식을 받아들이는지까지다.

| 모의 SPI에서 확인한 상황 | 호스트 동작 | 실기기에서 남는 불확실성 |
| --- | --- | --- |
| 묶음 또는 개별 전송 중 첫 쓰기 오류 | 세션 폐기, 자동 재전송 없음 | 실제 SPI 오류 시 일부 바이트가 이미 도달했는지 알 수 없다. |
| 첫 레코드 성공 후 두 번째 쓰기 오류 | ServerHello 전송을 되돌릴 수 없으며 후속 호출을 거부한다. | 센서 대기 시간, 자체 복구 및 오류 기록 방식은 미확인이다. |
| 첫 응답 후 호스트 취소 | 새 모의 세션에서 다시 연결할 수 있다. | SPI 바인딩 복구는 센서 내부 상태나 Windows Hello 작동을 보증하지 않는다. |

## 재검토 조건

- 첫 Linux 사용부터 기존 키와 펌웨어를 보존하는 해당 모델용 인증 인터페이스 또는 세션 SDK 근거가 필요하다.
- [2020 Gram 구현](https://github.com/vietnqw/lg-gram-fingerprint-linux#dual-boot-with-windows)과 [17ZD990 구현](https://github.com/assdaxan/lg-gram-fingerprint-17zd990)은 첫 페어링에 키 교체와 센서 펌웨어 기록을 명시한다. 두 구현의 초기 설정은 이 프로젝트의 듀얼 부팅 조건에서 제외한다.
- 실기기 시험 전에는 중단 후 복구 절차, Windows의 기존 등록과 대체 로그인 수단, 시험 후 양쪽 OS 검증 범위를 확인한다. 재부팅만으로 복구된다고 가정하지 않는다.

## 오프라인 재현

```sh
nix develop -c python3 -m pytest -q tests/test_c_session.py tests/test_tls_interop.py tests/test_goodix_tls_probe.py
```

Mbed TLS 클라이언트와 C OpenSSL 서버는 합성 자격 증명을 사용한다. GX_MBEDTLS_SRC가 없으면 독립 클라이언트 시험이 건너뛰어진다. 실기기에서 관측된 ACK 01과 03은 모두 비트 0이 설정돼 있다. 비트 1의 의미는 미확인이다.
