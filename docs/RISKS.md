# 변경 범위와 복구 가능성

현재 배포 범위는 오프라인 개발용이다. 자동 재페어링과 시스템 로그인 연동은 비활성 상태로 유지한다.

| 작업 | 예상 영향 | 복구 한계 |
|---|---|---|
| 오프라인 시험 | 임시 디렉터리에서 빌드와 모의 통신 | 센서 상태를 변경하지 않는다 |
| 실기 식별 | SPI 바인딩 변경, MCU 리셋, 시간 초과 가능 | 바인딩 복원이 센서 내부 상태 복원을 보장하지 않는다 |
| 외부 프로젝트의 최초 Linux 페어링 | 기존 키 교체, 센서 앱 재기록, Windows Hello 지문 중단 가능 | 패키지 제거 및 재부팅으로 이전 키가 복원된다는 근거가 없다 |
| 기록 도중 전원·통신 중단 | 센서가 응답하지 않을 수 있다 | 14Z990에서 중단 후 복구와 수리 필요 여부 미검증 |
| OS 전환 때 반복 기록 | 인증 불일치가 반복될 수 있다 | 플래시 수명과 반복 전환 안정성 자료가 없다 |
| PAM 로그인 적용 | 인식 실패에 따른 잠금 또는 오인식 위험 | 실기 검증 전 비밀번호 경로를 유지하며 로그인과 sudo에 적용하지 않는다 |

[Windows 재페어링 설명](https://github.com/vietnqw/lg-gram-fingerprint-linux#dual-boot-with-windows)은 지문 기능을 다시 쓸 가능성을 말한다. 최초의 키, 기존 등록 지문, 손상된 펌웨어가 모두 복구된다는 보장은 없다. [17ZD990의 복구 시험 범위](https://github.com/assdaxan/lg-gram-fingerprint-17zd990)는 모의 환경으로 제한된다.

센서 앱 기록과 SSD 기록은 대상이 다르다. 관리자 권한 설치 스크립트에 의한 시스템 변경은 별도 검토가 필요하다. [Windows Hello 패스키](https://support.microsoft.com/en-us/accounts-billing/security/create-save-passkey)는 가능한 경우 PIN으로도 확인할 수 있다. 실제 변경 전에는 주요 계정의 대체 로그인과 디스크 암호화 복구 수단을 점검한다. [TPM 초기화](https://learn.microsoft.com/en-us/windows/security/hardware-security/tpm/initialize-and-configure-ownership-of-the-tpm)는 보호 키 손실 위험이 있어 범위에서 제외한다.
