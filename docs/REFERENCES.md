# 근거와 참고 프로젝트

| 자료 | 적용 범위와 한계 |
|---|---|
| [14Z990 사용자 보고](https://github.com/vietnqw/lg-gram-fingerprint-linux/issues/2) | 같은 모델 계열의 Linux 단독 사례. Windows 복귀는 미검증 |
| [2020 LG gram 구현](https://github.com/vietnqw/lg-gram-fingerprint-linux/tree/d4fe9345d3e7c3efc9892413d34b150db3a74380) | 센서 앱 재기록과 OS 전환 동작, 영상 포장 비교 |
| [17ZD990 구현](https://github.com/assdaxan/lg-gram-fingerprint-17zd990/tree/4e0b421b47ce3aa4fa5bd74503470ef578d331ca) | 같은 센서 앱의 길이 검사와 복구 한계. 위 프로젝트에서 파생 |
| [다른 LG 보드](https://github.com/pp-gomes/goodix-gxfp5a8b-linux) | 같은 ACPI ID지만 Linux 인증 성공 근거는 없음 |
| [Goodix 55x4](https://github.com/GuNanOvO/goodix-55x4-linux) · [GM168 USB](https://github.com/mrcook1e-ai/goodix-gm168) | USB 비교 기종. 키 자동 변경과 기존 페어링 보존은 구분해야 함 |
| [Huawei SPI](https://github.com/berkekbgz/libfprint-goodix-spi) | GDIX51C0의 기존 키 사용 기능은 GXFP5A8B 지원 근거가 아님 |
| [libfprint 지원 목록](https://fprint.freedesktop.org/supported-devices.html) | SPI 항목은 ACPI ID로 확인 |
| [RFC 4279](https://www.rfc-editor.org/rfc/rfc4279.html#section-2) · [RFC 5746](https://www.rfc-editor.org/rfc/rfc5746.html#section-3.3) | TLS PSK 흐름과 재협상 신호 해석 |
| [Microsoft WBF](https://learn.microsoft.com/en-us/windows/win32/secbiomet/client-application-functions) · [WBDI](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/winbio_ioctl/) | Windows 생체 인식 API의 지원 범위 |

[상세 조사](TLS_FIRST_FLIGHT.md) · [Windows 조사](WINDOWS.md) · [문서 목차](README.md)
