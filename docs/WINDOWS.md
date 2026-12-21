# Windows 조사 결과와 Linux 구현의 대응 관계

사용자가 제공한 14Z990-GR5DK Windows 조사 보고서를 검토했다. 원본 INF나 Windows 실행 상태를 직접 확인하지 않았다. 장치 인스턴스, 데이터베이스 식별자와 개인 경로는 기록하지 않았다.

## 보고된 설치 구성

- Goodix Fingerprint SPI Device, GXFP5A8B, WbdiSpi.inf, 버전 3.1.100.290, DriverVer 2019-06-20.
- UMDF 2.15.0 서비스 gfspi의 ServiceBinary는 Wbdi.dll로 보고됐다. [Microsoft WDF INF 지시자](https://learn.microsoft.com/en-us/windows-hardware/drivers/wdf/specifying-wdf-directives-in-inf-files)는 서비스 이름과 바이너리를 각각 지정한다. 이 설치를 설명하기 위해 별도의 gfspi.dll을 가정할 필요가 없다.
- WinBio 구성 0에서 SensorMode 1, WinBioSensorAdapter.dll, GoodixEngineAdapter.dll, WinBioStorageAdapter.dll이 보고됐다. [Microsoft 설치 예제](https://learn.microsoft.com/en-us/windows-hardware/drivers/biometric/installing-a-biometric-driver)와 [센서 모드 정의](https://learn.microsoft.com/en-us/windows/win32/secbiomet/winbio-sensor-mode-constants)에 따르면 기본 모드에서 센서는 캡처를 담당한다. 호스트에서 처리하는 모델과 일치하지만 실제 전송 형식과 처리 경계, 다른 모드 지원 여부는 미확인이다.
- WbdiDataEnclave.signed.dll, FpDataProcessor.signed.dll 배포 및 SGX 장치 정상 표시가 보고됐다. 설치 정보로는 실제 실행 여부, 비밀 정보의 저장 위치, TLS 처리 주체, SGX 비활성 시 동작을 판정할 수 없다.
- UMDF 전원 정책으로 보고된 5000 ms 값을 Linux 센서 명령 시간 제한으로 옮기지 않았다. GPIO 49의 용도와 극성도 확정할 수 없다.

## Linux 측 검증 경계

실기기에서 확인한 TLS 관련 동작은 D0 요청, ACK 및 B0 안의 ClientHello 수신까지다. B2 분할 수신, 서버 응답 수락과 인증은 합성 시험 범위다. 공개 지원 수단을 찾지 못했다는 사실만으로 OEM 전용 인터페이스의 부재를 단정할 수 없다. Windows 등록 보존 가능성과 OS별 세션 지원은 미확인이다.

driver/gx-tls.h의 gx_tls_new_with_provider는 시험 세션마다 콜백과 빌린 문맥을 받는다. 공급자가 식별자를 검증하고 출력 한도 안에서 키 바이트 수를 반환한다. 0 또는 한도 초과는 거부다. 인증 완료 또는 중단 시 공급자 참조를 해제한다. 호출자가 소유한 문맥은 호출자가 정리한다. 기존 gx_tls_new의 32바이트와 Client_identity는 호환 시험에만 쓰인다. Python 엔진은 기존 합성 기준 구현으로 유지했다.

시험용 서버는 키를 직접 반환하는 공급자와 레코드를 처리하는 외부 엔진 두 방식을 지원한다. [WinBioControlUnit](https://learn.microsoft.com/en-us/windows/win32/api/winbio/nf-winbio-winbiocontrolunit)은 제조사가 정의한 작업을 호출하는 Windows 함수다. 이 센서에서 Linux 세션을 제공하는 확장 규격은 확인되지 않았다. [페어링 비교](PAIRING.md) 참조.

## Windows 실측 후속 확인

사용자가 PowerShell에서 [설치 구성 검사](TLS_FIRST_FLIGHT.md)를 실행했다. 공개 .290 INF의 SHA-256과 일치하며 WinBio 구성은 0 하나이고 SensorMode 값은 1이다. SecureFingerprint 값은 없었다. 이 결과는 기존 설치 보고서의 기본 구성과 일치한다. 센서의 독립 호스트 수, TLS 키의 위치, 기존 Windows 지문의 동작 여부는 검사 범위 밖이다.
