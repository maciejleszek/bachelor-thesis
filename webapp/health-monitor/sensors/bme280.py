"""
Minimalny sterownik Bosch BME280 po I²C (smbus2).

Tryb wymuszony (forced): czujnik śpi między pomiarami, każdy odczyt to jeden
cykl pomiarowy wyzwalany zapisem do ctrl_meas. Kompensacja według wzorów
zmiennoprzecinkowych z noty katalogowej (BST-BME280-DS002, rozdz. 8.1).
"""

import struct
import time

from smbus2 import SMBus

CHIP_ID = 0x60

REG_CHIP_ID = 0xD0
REG_RESET = 0xE0
REG_CTRL_HUM = 0xF2
REG_STATUS = 0xF3
REG_CTRL_MEAS = 0xF4
REG_CONFIG = 0xF5
REG_DATA = 0xF7
REG_CALIB_TP = 0x88
REG_CALIB_H1 = 0xA1
REG_CALIB_H2 = 0xE1

MODE_FORCED = 0b01

# Kody nadpróbkowania (osrs_x) z noty katalogowej
OVERSAMPLING = {1: 0b001, 2: 0b010, 4: 0b011, 8: 0b100, 16: 0b101}

# Zakres pracy czujnika (nota katalogowa, tab. 1) — poza nim odczyt jest
# traktowany jako błędny i zapisywany jako NULL
VALID_RANGE = {
    "temperature": (-40.0, 85.0),
    "humidity": (0.0, 100.0),
    "pressure": (300.0, 1100.0),
}


def within_range(values: dict) -> dict:
    """Zamienia na None wartości spoza zakresu pracy czujnika (zapisywane potem jako NULL)."""
    return {k: (v if v is not None and VALID_RANGE[k][0] <= v <= VALID_RANGE[k][1] else None)
            for k, v in values.items()}


class BME280:
    def __init__(self, bus: int = 1, address: int = 0x76,
                 os_t: int = 2, os_p: int = 16, os_h: int = 1):
        self.address = address
        self.bus = SMBus(bus)
        self.os_t, self.os_p, self.os_h = os_t, os_p, os_h

        chip_id = self.bus.read_byte_data(address, REG_CHIP_ID)
        if chip_id != CHIP_ID:
            raise RuntimeError(f"Pod adresem 0x{address:02X} nie ma BME280 (chip id 0x{chip_id:02X})")

        self.bus.write_byte_data(address, REG_RESET, 0xB6)
        time.sleep(0.01)
        self._load_calibration()
        # Filtr IIR wyłączony — przy odczycie co 60 s nie ma czego filtrować
        self.bus.write_byte_data(address, REG_CONFIG, 0x00)

    def _load_calibration(self):
        tp = bytes(self.bus.read_i2c_block_data(self.address, REG_CALIB_TP, 24))
        (self.T1, self.T2, self.T3,
         self.P1, self.P2, self.P3, self.P4, self.P5,
         self.P6, self.P7, self.P8, self.P9) = struct.unpack("<HhhHhhhhhhhh", tp)

        self.H1 = self.bus.read_byte_data(self.address, REG_CALIB_H1)
        h = self.bus.read_i2c_block_data(self.address, REG_CALIB_H2, 7)
        self.H2 = struct.unpack("<h", bytes(h[0:2]))[0]
        self.H3 = h[2]
        e4 = struct.unpack("b", bytes([h[3]]))[0]
        e6 = struct.unpack("b", bytes([h[5]]))[0]
        self.H4 = (e4 << 4) | (h[4] & 0x0F)
        self.H5 = (e6 << 4) | (h[4] >> 4)
        self.H6 = struct.unpack("b", bytes([h[6]]))[0]

    def _measurement_time_s(self) -> float:
        # Maksymalny czas pomiaru, nota katalogowa, dodatek B
        ms = 1.25 + 2.3 * self.os_t + (2.3 * self.os_p + 0.575) + (2.3 * self.os_h + 0.575)
        return ms / 1000.0

    def read(self) -> dict:
        """Jeden pomiar w trybie wymuszonym. Zwraca °C, % RH, hPa (None = poza zakresem)."""
        # ctrl_hum zaczyna obowiązywać dopiero po zapisie ctrl_meas
        self.bus.write_byte_data(self.address, REG_CTRL_HUM, OVERSAMPLING[self.os_h])
        self.bus.write_byte_data(
            self.address, REG_CTRL_MEAS,
            (OVERSAMPLING[self.os_t] << 5) | (OVERSAMPLING[self.os_p] << 2) | MODE_FORCED,
        )
        time.sleep(self._measurement_time_s())
        while self.bus.read_byte_data(self.address, REG_STATUS) & 0x08:
            time.sleep(0.002)

        d = self.bus.read_i2c_block_data(self.address, REG_DATA, 8)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        adc_h = (d[6] << 8) | d[7]

        t_fine, temperature = self._compensate_t(adc_t)
        return within_range({
            "temperature": temperature,
            "pressure": self._compensate_p(adc_p, t_fine),
            "humidity": self._compensate_h(adc_h, t_fine),
        })

    def _compensate_t(self, adc_t: int):
        var1 = (adc_t / 16384.0 - self.T1 / 1024.0) * self.T2
        var2 = (adc_t / 131072.0 - self.T1 / 8192.0) ** 2 * self.T3
        t_fine = var1 + var2
        return t_fine, t_fine / 5120.0

    def _compensate_p(self, adc_p: int, t_fine: float):
        var1 = t_fine / 2.0 - 64000.0
        var2 = var1 * var1 * self.P6 / 32768.0
        var2 = var2 + var1 * self.P5 * 2.0
        var2 = var2 / 4.0 + self.P4 * 65536.0
        var1 = (self.P3 * var1 * var1 / 524288.0 + self.P2 * var1) / 524288.0
        var1 = (1.0 + var1 / 32768.0) * self.P1
        if var1 == 0:
            return None
        p = 1048576.0 - adc_p
        p = (p - var2 / 4096.0) * 6250.0 / var1
        var1 = self.P9 * p * p / 2147483648.0
        var2 = p * self.P8 / 32768.0
        return (p + (var1 + var2 + self.P7) / 16.0) / 100.0

    def _compensate_h(self, adc_h: int, t_fine: float):
        h = t_fine - 76800.0
        h = (adc_h - (self.H4 * 64.0 + self.H5 / 16384.0 * h)) * (
            self.H2 / 65536.0 * (1.0 + self.H6 / 67108864.0 * h * (1.0 + self.H3 / 67108864.0 * h))
        )
        h = h * (1.0 - self.H1 * h / 524288.0)
        return max(0.0, min(100.0, h))

    def close(self):
        self.bus.close()
