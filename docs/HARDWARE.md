# LG Gram 14Z990-GR5DK 하드웨어

| 항목 | 확인한 값 | 근거 |
|---|---|---|
| 센서 | Goodix GXFP5A8B | Windows 장치 정보와 Linux ACPI |
| 경로 | `\_SB.PCI0.SPI1.FPNT` | DSDT에서 GXFP5A8B를 선언한 장치 |
| 버스 | SPI1, CS0 active-low, Mode 0, 8비트 | ACPI 선언과 통신 시험 |
| 클럭 | ACPI 10 MHz, 시험 1 MHz | 10 MHz 동작은 미검증 |
| GPIO 컨트롤러 | INT34BB, 해당 부팅에서 gpiochip0 | ACPI 리소스와 라인 방향 대조 |
| 입력 | 48, 상승 에지 IRQ | 초기화 시 응답 관측 |
| 출력 | 49 | 출력 방향 확인. 외부 사례의 리셋 역할은 이 기기에서 미확인 |
| 식별 결과 | GF3268_GM168SEC_APP_20011, CPU 00 A1, 칩 0x220C | Python 및 C 실기 시험 |

DSDT에는 FPNT가 두 번 등장한다. SPI2의 다른 제조사 장치와 혼동하지 않도록 HID와 경로를 함께 확인했다. SPI1의 GPIO 번호는 리소스 템플릿에 적힌 초기값을 그대로 쓰지 않고 실행 시 계산한다. 위 48과 49는 이 장치에서 평가된 리소스 값이다. 다른 SKU나 부팅의 장치 번호를 보장하지 않는다.

[프로토콜](PROTOCOL.md) · [칩 식별 위험](CHIP_ID_RISK.md)
