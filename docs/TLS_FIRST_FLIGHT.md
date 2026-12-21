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
nix develop -c python3 -m pytest -q tests/integration/test_c_session.py tests/integration/test_tls_interop.py tests/integration/test_goodix_tls_probe.py
```

Mbed TLS 클라이언트와 C OpenSSL 서버는 합성 자격 증명을 사용한다. GX_MBEDTLS_SRC가 없으면 독립 클라이언트 시험이 건너뛰어진다. 실기기에서 관측된 ACK 01과 03은 모두 비트 0이 설정돼 있다. 비트 1의 의미는 미확인이다.

## Windows API와 Linux 드라이버 검토

기존 Windows 페어링을 보존하면서 Linux 부팅 후 센서의 TLS 연결을 열 수 있는지 검토했다. Windows에서 지문을 확인할 수 있다는 사실만으로는 이 조건을 충족하지 않는다.

| 후보 | 문서상 기능과 판단 |
| --- | --- |
| [WinBioVerify](https://learn.microsoft.com/en-us/windows/win32/api/winbio/nf-winbio-winbioverify)와 [WinBioCaptureSample](https://learn.microsoft.com/en-us/windows/win32/api/winbio/nf-winbio-winbiocapturesample) | Windows가 지문을 대조하거나 생체 샘플을 반환한다. 두 함수의 반환값에는 Linux용 센서 세션이 없다. |
| [WinBioControlUnit](https://learn.microsoft.com/en-us/windows/win32/api/winbio/nf-winbio-winbiocontrolunit) | 제조사가 정한 작업을 어댑터에 전달한다. 명령과 버퍼의 의미는 제조사에 달려 있다. 이 모델에서 기존 페어링을 유지하는 공개 명령을 확인하지 못했다. |
| [EngineAdapterCreateKey](https://learn.microsoft.com/en-us/windows/win32/api/winbio_adapter/nc-winbio_adapter-pibio_engine_create_key_fn) | WBF가 HMAC 키를 전달하는 콜백이다. 문서는 이전 키가 있으면 교체하도록 요구한다. 이 키를 센서 TLS PSK와 동일시할 근거도, 설치된 어댑터가 해당 콜백을 구현했다는 근거도 없다. 시험 대상에서 제외한다. |

### 고정된 libfprint 소스 재검사

```sh
nix develop -c python3 research/check_libfprint_support.py
```

libfprint 1.94.100과 1.94.9+tod1의 내장 드라이버 모두 goodixmoc의 장치 타입은 USB였다. SPI 등록 테이블에 직접 쓴 ID는 ELAN7001과 ELAN70A1이었다. GXFP5A8B, GF3268 및 GM168SEC 문자열은 두 트리의 드라이버 C 소스와 헤더에서 발견되지 않았다.

도구는 소스 텍스트만 읽는다. 주석도 검색되며 매크로가 조합한 값, 런타임 탐지, 외부 TOD 모듈은 판정할 수 없다. 검색 결과가 생기면 해당 드라이버의 장치 등록, 지원 펌웨어와 최초 설정의 영구 변경 여부를 따로 검토한다. 이 검사만으로 실기기 접근을 활성화하지 않는다.

## 외부 Goodix TOD 패키지와 SPI 구현

flake.lock의 nixpkgs에서 두 OEM 패키지의 배포 메타데이터를 직접 대조했다. 검사 도구는 공유 라이브러리를 로드하지 않고, 패키지의 설치 스크립트도 실행하지 않는다.

| 후보 | 확인한 대상 | GXFP5A8B에 대한 판단 |
| --- | --- | --- |
| [53xc 0.0.6](https://github.com/NixOS/nixpkgs/blob/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6/pkgs/by-name/li/libfprint-2-tod1-goodix/package.nix) | OEM 소스 882735c의 udev와 debian/modaliases 모두 USB 27c6:530c, 533c, 538c, 5840 | SPI 등록 근거 없음 |
| [Lenovo 550a 0.0.9](https://github.com/NixOS/nixpkgs/blob/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6/pkgs/by-name/li/libfprint-2-tod1-goodix-550a/package.nix) | Debian control은 GF3258WN2 전용으로 설명한다. 활성 udev 규칙은 USB 27c6:550a만 지정한다. | 센서와 버스가 다름 |
| [berkekbgz SPI 지원표](https://github.com/berkekbgz/libfprint-goodix-spi/blob/main/docs/SUPPORTED_DEVICES.md) | GDIX51C0에서 SPI와 TLS-PSK 사용 | 비슷한 전송 구조만 확인했다. GXFP5A8B 인증과 Windows 페어링 보존 근거 없음 |

현재 두 OEM 모듈은 설치 후보에서 제외한다. 다른 배포본이나 바이너리 내부 기능까지 판정한 것은 아니다. SPI 후보는 펌웨어 일치와 최초 사용 때 기존 인증 상태 보존을 따로 입증해야 한다.

### OEM 메타데이터 재현

프로젝트 devShell에서 다음 명령으로 고정된 원본 두 개를 가져온다. 최초 실행에는 다운로드가 필요하다. 저장소에 OEM 파일을 복사하지 않는다.

```sh
pkgs=github:NixOS/nixpkgs/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6
goodix=$(nix build --no-link --print-out-paths "$pkgs#libfprint-2-tod1-goodix.src")
lenovo=$(nix build --no-link --print-out-paths "$pkgs#libfprint-2-tod1-goodix-550a.src")
python3 research/check_goodix_oem.py "$goodix" "$lenovo"
```

이 도구는 위 두 버전의 파일 구조와 단일 행 규칙 전용이다. 주석은 무시하고, 예상하지 못한 활성 규칙이나 서로 다른 장치 목록이 나오면 수동 검토를 위해 중단한다.

## 듀얼 부팅 사례 재검토

[GDIX51C0 프로젝트의 설치 안내](https://github.com/berkekbgz/libfprint-goodix-spi#readme)는 이미 호환 키가 있는 경우와 처음 설정하는 경우를 구분한다. 기본 설치는 최초 키 설정을 허용하고 인증 불일치가 확인되면 센서 키가 교체될 수 있다. 기존 키를 입력받는 기능은 우리 모델의 Windows 등록을 보존할 수 있는 Linux 인증 인터페이스가 있다는 증거가 아니다. [지원표](https://github.com/berkekbgz/libfprint-goodix-spi/blob/main/docs/SUPPORTED_DEVICES.md)도 별도 모델인 GDIX51C0에 한정된다.

[14Z990 성공 보고](https://github.com/vietnqw/lg-gram-fingerprint-linux/issues/2)는 Windows가 없는 Linux 단독 환경이라고 명시한다. 같은 ACPI ID를 다룬 [14Z90N의 CS 확인](https://github.com/vietnqw/lg-gram-fingerprint-linux/issues/1), [OpenGoodixSPI 논의](https://github.com/PeshalaDilshan/OpenGoodixSPI/issues/24), [SPI 전송 논의](https://github.com/szlukabence/goodix-fingerprint-spi-linux/issues/3)에서도 기존 Windows 등록으로 OS 전환 후 양쪽 인증이 계속 성공했다는 근거를 확인하지 못했다.

### 다음 실기기 시험을 결정할 정보

1. GF3268_GM168SEC_APP_20011에서 기존 페어링으로 인증된 세션을 여는 Linux 인터페이스가 있는가? 키를 애플리케이션에 전달하지 않는 세션 SDK도 후보가 된다.
2. 첫 실행이나 인증 실패 후 키 교체, 자동 재페어링, 센서 앱 재기록이 발생하는가?
3. 서버의 첫 응답 이후 연결이 끊겼을 때 시간 초과와 정상 종료 절차가 문서화되어 있는가?

첫 응답 전송만으로 위 세 항목을 판별할 수 없다. 지원 경로가 확인되면 그 인터페이스의 종료 절차를 먼저 검토한다.

### Windows 부팅으로 확인할 수 있는 범위

- Microsoft의 [장치 기능 비트](https://learn.microsoft.com/en-us/windows/win32/secbiomet/winbio-capability-constants), [WinBioGetProperty](https://learn.microsoft.com/en-us/windows/win32/api/winbio/nf-winbio-winbiogetproperty), [확장 센서 정보](https://learn.microsoft.com/en-us/windows/win32/secbiomet/winbio-extended-sensor-info)에 문서화된 항목에서는 독립적인 TLS 호스트 페어링 수를 조회하는 속성을 찾지 못했다. 암호화 기능이나 여러 지문 등록 지원 여부로 키 슬롯 수를 판정하지 않는다.
- 다음에 Windows를 정상 부팅할 때 재등록 없이 기존 지문으로 잠금 해제가 되는지 확인하면 현재 등록의 동작 기준을 얻을 수 있다. PIN을 요구한 경우와 센서 오류를 구분한다. 이 관찰만으로 내부 재페어링 여부는 판별할 수 없다.
- 지금까지 Linux는 실제 TLS 응답을 보내지 않았다. 따라서 Windows에서 기존 지문이 정상 작동해도 두 운영체제가 독립적으로 센서 인증을 완료한 사례로 집계하지 않는다.

## vietnqw 구현의 펌웨어 변경 범위

[검토한 커밋 d4fe934](https://github.com/vietnqw/lg-gram-fingerprint-linux/tree/d4fe9345d3e7c3efc9892413d34b150db3a74380)의 페어링은 지문 센서 MCU의 앱을 삭제하고 다시 기록한다. v0.1.0과 이 커밋의 src/provision.c 내용도 일치했다. LG 노트북 BIOS나 SSD 펌웨어가 기록 대상이라는 증거는 없다.

| 검토 항목 | 코드에서 확인한 동작 |
| --- | --- |
| 설치 경로 | [소스 설치 스크립트](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/install.sh#L44-L45)는 마지막에 설정 도구를 실행한다. [Debian 설치 후 스크립트](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/debian/postinst)는 시스템 설정과 서비스에 영향을 주지만 직접 페어링하지 않는다. |
| 기록 조건 | [페어링 판단](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/tools/lg-gram-fp-tool.c#L249-L296)에서 앱 이름이 GF3268로 시작하고 Linux 키가 일치하면 일반 설정에서는 건너뛴다. 펌웨어 버전만 같아서는 생략되지 않는다. [대화형 질문](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/tools/lg-gram-fp-tool.c#L183-L198)에서 페어링의 기본 응답은 동의다. |
| 이미지의 출처 | [이미지 검사 코드](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/src/provision.c#L135-L171)는 Windows 드라이버 3.1.100.320의 배포 파일과 추출 결과를 검사한다. 코드가 명시한 GF3268_GM168SEC_APP_20011은 이 프로젝트의 실측 문자열과 같다. 배포 이미지의 검사 결과만으로 현재 센서 앱과의 바이트 단위 동일성을 입증할 수 없다. |
| 중단과 복구 | [기록 코드](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/src/provision.c#L204-L315)는 앱 삭제 후 기록이 완료될 때까지 부트로더에 남는 경우를 고려한다. 재부팅이나 [호스트 드라이버 제거](https://github.com/vietnqw/lg-gram-fingerprint-linux/blob/d4fe9345d3e7c3efc9892413d34b150db3a74380/uninstall.sh)가 기존 앱과 페어링을 복원한다는 근거는 없다. |

일반적인 지문 대조마다 기록한다는 근거는 없다. Windows 사용 후 키가 바뀌면 다음 Linux 페어링 때 재기록이 반복될 수 있다. 이 동작으로는 센서가 물리적으로 한 개의 키 슬롯만 가진다고 확정할 수 없다. 기존 Windows 페어링 보존이 필수인 현재 계획에서는 설치 대상에서 제외한다.

## Windows 설치 구성의 독립 대조

[Microsoft Update Catalog](https://www.catalog.update.microsoft.com/Search.aspx?q=ACPI%5CGXFP5A8B)에서 GXFP5A8B 배포본 세 개를 받아 각 CAB의 SHA-256을 카탈로그와 대조했다. 설치하지 않고 WbdiSpi.inf만 읽었다. 각 파일은 BOM이 포함된 UTF-16으로 11,930바이트였고, 줄바꿈을 유지한 비교에서 11번째 줄 DriverVer만 달랐다.

| 버전 | INF의 DriverVer 날짜 | 카탈로그 업데이트 ID |
| --- | --- | --- |
| 3.1.100.290 | 2019-06-20 | 25fea4f6-1904-486c-82cf-35fa67c661f8 |
| 3.1.100.310 | 2019-08-29 | 0ca3e011-094a-409b-89fe-4bdd4af633f4 |
| 3.1.100.320 | 2019-09-03 | 423ee3f5-1be7-4d6c-9ffc-a2ee844b8ead |

세 INF의 85~91행은 기본 구성 0과 SensorMode 1을 선언한다. 구성 1과 SecureFingerprint를 선언한 버전은 없었다. 드라이버 바이너리나 실행 시점의 동작이 동일하다는 뜻은 아니다. 이 근거로는 별도 인증 모드를 찾기 위해 Windows 드라이버를 변경할 이유가 없다.

[Microsoft의 ESS 확인 절차](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/windows-hello-enhanced-sign-in-security)에 따르면 지문 ESS에는 센서 내부 매칭이 필요하다. SecureFingerprint 값 1과 구성 0 및 1은 Windows의 ESS 지원 표시다. 구성 번호를 TLS 키 슬롯 번호로 해석할 수 없다. ESS가 있어도 Linux와의 페어링 공유를 보장하지 않으며, 없어도 다른 OEM 인터페이스의 가능성은 남는다.

### Windows 실기기 대조 결과

LG Gram 14Z990-GR5DK에서 사용자가 PowerShell 모의 시험 통과 후 [읽기 전용 스크립트](../tools/windows_pairing_info.ps1)를 실행했다. 이 검사를 위해 드라이버를 설치하거나 업데이트하지 않는다. 장치 명령, 생체 인증 호출, 레지스트리 변경은 없다. 장치 경로와 해시는 출력하지 않는다.

- CatalogInfMatch는 로컬 INF와 바이트 단위로 일치하는 공개 버전이다. different는 파일 차이만 나타낸다.
- Config0, Config1과 OtherConfigCount는 실제 설치된 구성 하위 키를 나타낸다. SecureFingerprint의 absent는 조회 성공 후 값이 없음을 뜻한다. unknown은 판정 보류다.
- SensorMode0은 기본 구성 0에 기록된 모드다. 다른 구성이나 ESS 표시가 있다면 공개 INF와의 차이부터 검토한다. 차이가 없다면 같은 Windows 메타데이터 수집을 반복하지 않는다.

| 항목 | Windows 실측 |
| --- | --- |
| CatalogInfMatch | 3.1.100.290 |
| SecureFingerprint | absent |
| Config0 / Config1 / OtherConfigCount | True / False / 0 |
| SensorMode0 | 1 |

이 설치에서는 공개 INF와 다른 WinBio 구성이나 ESS 지원 표시를 찾지 못했다. INF 일치만으로 설치된 모든 바이너리의 일치 여부를 판단할 수 없다. 구성 0 하나에서 센서의 TLS 키 슬롯 수를 추론할 수 없다. 이 검사는 Windows Hello 지문 대조나 Linux 센서 인증을 수행하지 않았다.

PowerShell 7의 모의 시험은 `pwsh -NoProfile -File tests/unit/test_windows_pairing_info.ps1`로 실행한다.

## 칩 이름과 펌웨어 계열을 나눠 비교한 결과

| 비교 대상 | 공통점 | 기존 페어링 보존에 관한 판단 |
| --- | --- | --- |
| [LG Gram 14Z990 실사용 보고](https://github.com/vietnqw/lg-gram-fingerprint-linux/issues/2) | SPI와 센서 앱 버전 | Linux 단독 환경이다. Windows 전환 후 기존 등록을 확인한 사례로 분류하지 않는다. |
| [Goodix 55x4 Linux](https://github.com/GuNanOvO/goodix-55x4-linux) | 일부 제품에 GF3268 사용 | USB 55a4·55b4의 RTSEC 계열이다. 일부 버전에서 펌웨어 기록이 필요 없어도 최초 키 설정이나 OS 전환 시 키 변경이 발생할 수 있다. |
| [USB 589a Linux](https://github.com/yakoshiq/libfprint-goodix-gm168) | GM168SEC 계열 | 실측 대상은 GF3206의 앱 10008이다. 우리 기기의 SPI 및 페어링 지원을 뒷받침하지 않는다. |
| NativeTouchID의 macOS 지원표 | GM168SEC 계열과 Windows Hello 공존 목표 | USB 27c6:533c의 GF5288에서 기존 페어링을 유지한다고 설명한다. 독립적으로 재현하지 않았고 GXFP5A8B용 Linux 세션 API는 확인되지 않았다. |

동일 자격 증명으로 여러 OS가 동작할 가능성과 센서가 여러 독립 자격 증명을 지원하는지는 별개다. 전자가 입증되면 이 프로젝트의 목표에 복수 슬롯이 필수인 것은 아니다. 후보 선정 시에는 현재 Windows 등록을 보존하는 지원 인터페이스, 첫 실행 및 오류 복구 시의 영구 변경 여부, OS 전환 후 기존 지문 대조 결과를 각각 확인한다.

## 키를 내부에서 관리하는 TLS 세션 엔진의 연결 시험

기존 gx_session_new는 PSK 공급자를 받아 OpenSSL을 사용한다. gx_session_new_engine은 신뢰하는 프로세스 내 구현에 TLS 핸드셰이크와 수신 레코드 검증을 맡긴다. 두 경로 모두 동일한 모의 SPI 프레임 처리와 합성 영상 디코더를 사용한다.

- 세션 엔진은 TLS 조각을 받아 대기, 인증 완료 또는 오류를 반환한다. 엔진이 직접 키와 인증 정책을 관리한다. 새 인터페이스는 키를 요청하지 않고 원시 SPI 핸들도 전달하지 않는다.
- 호스트는 송신할 TLS 레코드 전체의 형식과 크기를 검사한 다음 모의 B0로 보낸다. 이 시험 프로필은 TLS 1.2 전체 핸드셰이크의 마지막 서버 응답에서 ChangeCipherSpec과 뒤따르는 핸드셰이크 레코드를 요구한다. 전송 완료 전에는 영상을 허용하지 않는다.
- 레코드의 암호학적 검증은 엔진의 책임이다. 엔진은 같은 프로세스에서 실행되므로 이 인터페이스 자체가 보안 격리를 제공하지 않는다. 승인된 엔진만 연결해야 하며 외부 라이브러리를 자동으로 검색하거나 로드하지 않는다.
- 세션 생성 성공 이후 엔진 문맥의 정리는 세션이 담당한다. 종료 콜백은 한 번만 실행한다. 인증 실패 시 다른 키, 다른 엔진, 센서 재설정 또는 재페어링을 시도하지 않는다.

```sh
nix develop -c python3 -m pytest -q tests/integration/test_session_engine.py tests/integration/test_c_session.py tests/integration/test_tls_interop.py
```

첫 구현 검증에는 Python ssl 기반 GoodixTlsServer와 합성 키를 사용했다. 키 불일치, 잘못된 완료 응답, 길이 초과, 레코드 변조와 문맥 해제도 시험한다. Python ssl 역시 OpenSSL을 사용한다. 이후 별도 Mbed TLS 클라이언트로 기존 C 서버와 Python 세션 엔진을 모두 시험했다.

실제 Goodix SDK나 센서 인증 수단을 확보한 상태는 아니다. 향후 지원 라이브러리가 전체 장치 I/O를 전담하거나 레코드 단위 입출력을 제공하지 않으면 이 인터페이스에 직접 연결할 수 없다.

### 독립 클라이언트에서 합성 영상까지

Mbed TLS 클라이언트가 실측 길이와 제안 목록에 맞는 합성 ClientHello를 생성한다. 기존 C 공급자 경로와 Python 세션 엔진 각각에 대해 키 일치 및 불일치, B0 단독과 B0/B2 분할, 서버 묶음 및 개별 전송을 확인한다. 인증 성공 후에는 각 연결에서 서로 다른 합성 영상 두 장을 전송한다. TLS 레코드와 모의 SPI 패킷 경계를 독립적으로 나누고 디코딩된 픽셀 전체를 비교한다. Python 엔진의 16바이트 시험 설정은 이 상호운용 시험에만 적용한다.

기존 Python 모의 어댑터는 한 레코드가 최대 영상 버퍼보다 크면 앞부분만 읽고 나머지를 TLS 내부에 남길 수 있었다. SPI 비교 형식에서 10,573바이트에 64바이트를 더한 레코드의 수신이 성공하는 현상을 재현했다. 이제 read_record에서 하나의 레코드를 완전히 소비했는지 확인하고 잔여 데이터가 있으면 세션을 폐기한다. 실제 센서의 영상 크기나 인증 수단을 확정한 결과는 아니다.

### 세션에서 서버 응답 순서 확인

gx_session_step은 TLS 1.2 PSK 전체 핸드셰이크를 전제로 한다. 첫 응답에서 ServerHello, 선택적인 ServerKeyExchange, ServerHelloDone의 순서와 메시지 경계를 확인한다. 여러 레코드로 나뉘거나 한 레코드에 합쳐져도 허용한다. 첫 응답의 전송이 모두 성공한 뒤에만 완료 보고를 허용한다. 마지막 응답은 선택적인 NewSessionTicket 뒤에 ChangeCipherSpec과 암호화된 핸드셰이크 레코드가 와야 한다. 순서 오류가 있으면 해당 응답을 전송하기 전에 세션을 폐기한다.

이 검사는 메시지 외형과 전송 순서만 다룬다. 실제 인증과 Finished 검증은 TLS 엔진이 담당한다. 세션 재개는 대상에서 제외하며 저수준 gx_tls_flush 단독 호출은 이전 응답의 전송 상태를 추적하지 않는다.
