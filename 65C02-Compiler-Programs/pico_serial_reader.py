"""Four-lane SN74HC165N reader with ST7789 screen; Pico main.py.

GP2=level-shifted PHI2; GP3/4/5/6=address low/high/data/VIA port B QH;
GP7=shared shift clock; GP8=shared active-low parallel load (SH/LD).
All four chips load together while PHI2 is held HIGH. The CPU must be
manually stepped, with long high and low phases. No extra latch is required.

This polling reader is not a lossless recorder. Sub-1-MHz operation alone
does not make capture reliable. Level-shift all incoming 5 V signals to
3.3 V. For 5 V HC165s, also level-shift Pico clock/load outputs to 5 V.
See SERIAL_READER.md for the exact chip pins and parallel input mapping.

ST7789: GP18=SCK, GP19=MOSI, GP17=CS, GP20=DC, GP21=RST.
VCC and BL connect to 3V3(OUT); GND connects to common ground.
The screen initializes before waiting for any CPU clock signal.

Display initialization adapted from https://github.com/russhughes/st7789py_mpy
and the existing Baby Computer display driver.

MIT License
Copyright (c) 2020-2023 Russ Hughes
Copyright (c) 2019 Ivan Belokobylskiy

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import time


# "clock": capture once per observed PHI2 HIGH phase, after settling.
# "snapshot": repeatedly sample with the CPU clock STOPPED HIGH.
CAPTURE_MODE = "clock"
SNAPSHOT_INTERVAL_MS = 500
BUS_SETTLE_US = 20
SHIFT_DELAY_US = 5
SHOW_LANES = True

# Existing 240x320 ST7789 screen, used in landscape (320x240).
# The driver is included in this file; no separate st7789.py is needed.
DISPLAY_ENABLED = True
DISPLAY_SCK_PIN = 18
DISPLAY_MOSI_PIN = 19
DISPLAY_CS_PIN = 17
DISPLAY_DC_PIN = 20
DISPLAY_RST_PIN = 21
DISPLAY_REFRESH_MS = 250

BLACK = 0x0000
WHITE = 0xFFFF
CYAN = 0x07FF
GREEN = 0x07E0
YELLOW = 0xFFE0

# Order: address low, address high, data, VIA port B.
# Change only after checking known input patterns against the raw bits.
REVERSE_LANES = (False, False, False, False)
INVERT_LANES = (False, False, False, False)

LANE_NAMES = ("ADDRESS_LOW", "ADDRESS_HIGH", "DATA", "VIA_PORT_B")
LANE_PINS = (3, 4, 5, 6)


class ST7789Display:
    """Small row-buffer driver matching the project's existing SPI screen."""

    width = 320
    height = 240

    def __init__(self):
        from machine import Pin, SPI
        import framebuf
        import struct

        self.framebuf = framebuf
        self.struct = struct
        self.cs = Pin(DISPLAY_CS_PIN, Pin.OUT, value=1)
        self.dc = Pin(DISPLAY_DC_PIN, Pin.OUT, value=0)
        self.reset = Pin(DISPLAY_RST_PIN, Pin.OUT, value=1)
        self.spi = SPI(0, baudrate=10_000_000, polarity=0, phase=0,
                       sck=Pin(DISPLAY_SCK_PIN), mosi=Pin(DISPLAY_MOSI_PIN))
        time.sleep_ms(10)
        self.reset.value(0)
        time.sleep_ms(20)
        self.reset.value(1)
        time.sleep_ms(150)
        self.command(0x01)
        time.sleep_ms(150)
        settings = (
            (0x11, b"", 120),
            (0x13, b"", 0),
            (0xB6, b"\x0a\x82", 0),
            (0x3A, b"\x55", 10),
            (0xB2, b"\x0c\x0c\x00\x33\x33", 0),
            (0xB7, b"\x35", 0),
            (0xBB, b"\x28", 0),
            (0xC0, b"\x0c", 0),
            (0xC2, b"\x01\xff", 0),
            (0xC3, b"\x10", 0),
            (0xC4, b"\x20", 0),
            (0xC6, b"\x0f", 0),
            (0xD0, b"\xa4\xa1", 0),
            (0xE0, b"\xd0\x00\x02\x07\x0a\x28\x32\x44\x42\x06\x0e\x12\x14\x17", 0),
            (0xE1, b"\xd0\x00\x02\x07\x0a\x28\x31\x54\x47\x0e\x1c\x17\x1b\x1e", 0),
            (0x21, b"", 0),
            (0x29, b"", 120),
        )
        for _ in range(2):
            for command, data, delay in settings:
                self.command(command, data)
                time.sleep_ms(delay)
        self.command(0x36, b"\x60")

    def command(self, command, data=b""):
        self.cs.value(0)
        try:
            self.dc.value(0)
            self.spi.write(bytes((command,)))
            if data:
                self.dc.value(1)
                self.spi.write(data)
        finally:
            self.cs.value(1)

    def window(self, x, y, width, height):
        if not (width > 0 and height > 0 and x >= 0 and y >= 0
                and x + width <= self.width and y + height <= self.height):
            raise ValueError("Drawing area must fit inside the display")
        self.command(0x2A, self.struct.pack(">HH", x, x + width - 1))
        self.command(0x2B, self.struct.pack(">HH", y, y + height - 1))
        self.command(0x2C)
        self.cs.value(0)
        self.dc.value(1)

    def fill_rect(self, x, y, width, height, color):
        pixel = self.struct.pack(">H", color)
        block = pixel * 256
        chunks, remainder = divmod(width * height, 256)
        self.window(x, y, width, height)
        try:
            for _ in range(chunks):
                self.spi.write(block)
            if remainder:
                self.spi.write(pixel * remainder)
        finally:
            self.cs.value(1)

    def fill(self, color):
        self.fill_rect(0, 0, self.width, self.height, color)

    def text(self, message, y, scale=2, color=WHITE, background=BLACK):
        message = message[:self.width // (8 * scale)]
        if not message:
            return
        width = len(message) * 8
        bitmap = self.framebuf.FrameBuffer(
            bytearray(width), width, 8, self.framebuf.MONO_HLSB)
        bitmap.text(message, 0, 0, 1)
        row = bytearray(width * scale * 2)
        foreground = self.struct.pack(">H", color)
        background = self.struct.pack(">H", background)
        self.window((self.width - width * scale) // 2, y,
                    width * scale, 8 * scale)
        try:
            for source_y in range(8):
                position = 0
                for source_x in range(width):
                    pixel = foreground if bitmap.pixel(source_x, source_y) else background
                    for _ in range(scale):
                        row[position] = pixel[0]
                        row[position + 1] = pixel[1]
                        position += 2
                for _ in range(scale):
                    self.spi.write(row)
        finally:
            self.cs.value(1)


class LaneScreen:
    """Startup status and latest real capture, independent of CPU progress."""

    def __init__(self, display):
        self.display = display
        self.previous_lines = {}
        display.fill(BLACK)
        display.text("BABY COMPUTER", 8, scale=2, color=CYAN)
        self.status("WAITING FOR PHI2 HIGH")
        self.line(56, "Address: ----", 2)
        self.line(78, "----------------", 1)
        self.line(98, "Data: --", 2)
        self.line(120, "--------", 1)
        self.line(140, "VIA PB: --", 2)
        self.line(162, "--------", 1)
        self.line(184, "Samples: 0", 1)
        self.line(202, "PHI2 (GP2): checking", 1)
        display.text("Manual CPU stepping only", 226, scale=1, color=YELLOW)

    def line(self, y, text, scale=1, color=WHITE):
        current = (text, scale, color)
        if self.previous_lines.get(y) == current:
            return
        self.display.fill_rect(0, y, self.display.width, 8 * scale, BLACK)
        self.display.text(text, y, scale=scale, color=color)
        self.previous_lines[y] = current

    def status(self, text, color=YELLOW):
        self.line(34, text, 1, color)

    def phi2(self, level):
        self.line(202, "PHI2 (GP2): " + ("HIGH" if level else "LOW"), 1)

    def sample(self, sample_number, raw):
        address, data, port_b, _ = decode_lanes(raw)
        self.status("LATEST CAPTURED SAMPLE", GREEN)
        self.line(56, "Address: $%04X" % address, 2)
        self.line(78, "{:016b}".format(address), 1)
        self.line(98, "Data: $%02X" % data, 2)
        self.line(120, "{:08b}".format(data), 1)
        self.line(140, "VIA PB: $%02X" % port_b, 2)
        self.line(162, "{:08b}".format(port_b), 1)
        self.line(184, "Samples: %d" % sample_number, 1)


def reverse_byte(value):
    result = 0
    for _ in range(8):
        result = (result << 1) | (value & 1)
        value >>= 1
    return result


def decode_lanes(raw, reverse=REVERSE_LANES, invert=INVERT_LANES):
    if len(raw) != 4 or len(reverse) != 4 or len(invert) != 4:
        raise ValueError("Expected four lanes: address low/high, data, VIA port B")
    values = []
    for index, value in enumerate(raw):
        if not isinstance(value, int) or not 0 <= value <= 255:
            raise ValueError("Each lane must be a byte")
        if invert[index]:
            value ^= 0xFF
        if reverse[index]:
            value = reverse_byte(value)
        values.append(value)
    low, high, data, port_b = values
    return (high << 8) | low, data, port_b, tuple(values)


def format_sample(cycle, raw, show_lanes=True,
                  reverse=REVERSE_LANES, invert=INVERT_LANES):
    address, data, port_b, values = decode_lanes(raw, reverse, invert)
    lines = [
        "S %06d  A=$%04X  D=$%02X  PB=$%02X"
        % (cycle, address, data, port_b)
    ]
    if show_lanes:
        for index, name in enumerate(LANE_NAMES):
            lines.append("  %-12s GP%d raw=%s value=$%02X bits=%s" % (
                name, LANE_PINS[index], "{:08b}".format(raw[index]),
                values[index], "{:08b}".format(values[index])))
        lines.append("  ADDRESS      $%04X bits=%s" % (
            address, "{:016b}".format(address)))
        lines.append("  PORT_B       " + " ".join(
            "PB%d=%d" % (bit, (port_b >> bit) & 1)
            for bit in range(7, -1, -1)))
    return lines


class HighPhaseTrigger:
    """One capture per observed HIGH phase; LOW rearms the reader."""

    def __init__(self):
        self.high_seen = False

    def ready(self, level):
        if not level:
            self.high_seen = False
            return False
        if self.high_seen:
            return False
        self.high_seen = True
        return True


class SerialLaneReader:
    """Hardware-independent shifting, allowing a simulated adapter test."""

    def __init__(self, serial_inputs, shift_clock, load_n, sleep_us):
        if len(serial_inputs) != 4:
            raise ValueError("Four serial input pins are required")
        self.inputs = serial_inputs
        self.clock = shift_clock
        self.load_n = load_n
        self.sleep_us = sleep_us

    def read(self, snapshot_valid=None):
        """Load all lanes and shift them out, MSB first.

        If supplied, snapshot_valid must stay true around parallel load.
        Return None if either check fails. Once loaded, the registers hold
        the captured bits while the CPU bus changes during serial shifting.
        """
        values = [0, 0, 0, 0]
        try:
            self.clock.value(0)
            self.load_n.value(0)
            self.sleep_us(SHIFT_DELAY_US)
            if snapshot_valid is not None and not snapshot_valid():
                return None
            self.load_n.value(1)
            self.sleep_us(SHIFT_DELAY_US)
            if snapshot_valid is not None and not snapshot_valid():
                return None

            # H (bit 7) is already on QH after parallel load. Read it BEFORE
            # the first clock pulse. Only seven pulses are needed per byte.
            for bit_index in range(8):
                for lane_index, pin in enumerate(self.inputs):
                    values[lane_index] = ((values[lane_index] << 1)
                                          | pin.value())
                if bit_index < 7:
                    self.clock.value(1)
                    self.sleep_us(SHIFT_DELAY_US)
                    self.clock.value(0)
                    self.sleep_us(SHIFT_DELAY_US)
            return tuple(values)
        finally:
            self.clock.value(0)
            self.load_n.value(1)


def run_monitor():
    from machine import Pin

    if CAPTURE_MODE not in ("clock", "snapshot"):
        raise ValueError("CAPTURE_MODE must be 'clock' or 'snapshot'")
    phi2 = Pin(2, Pin.IN)
    reader = SerialLaneReader(
        tuple(Pin(number, Pin.IN) for number in LANE_PINS),
        Pin(7, Pin.OUT, value=0), Pin(8, Pin.OUT, value=1), time.sleep_us)
    print("Baby Computer SN74HC165N reader; mode=" + CAPTURE_MODE)
    print("GP3=address low, GP4=address high, GP5=data, GP6=VIA port B")
    print("GP7=shift clock, GP8=/PL, GP2=PHI2")
    print("Manual CPU stepping only. Sample numbers are NOT CPU cycle counts.")
    print("R/W and SYNC are not connected; output is bus samples only.")
    print("GP2 PHI2 at startup:", "HIGH" if phi2.value() else "LOW")
    screen = None
    if DISPLAY_ENABLED:
        print("Initializing ST7789: SCK=%d MOSI=%d CS=%d DC=%d RST=%d" % (
            DISPLAY_SCK_PIN, DISPLAY_MOSI_PIN, DISPLAY_CS_PIN,
            DISPLAY_DC_PIN, DISPLAY_RST_PIN))
        try:
            screen = LaneScreen(ST7789Display())
            screen.phi2(phi2.value())
            print("Display commands sent: BABY COMPUTER / WAITING FOR PHI2 HIGH")
        except Exception as error:
            print("ST7789 initialization failed:", error)
            print("USB reader will continue. Check screen power and SPI wiring.")
    if CAPTURE_MODE == "snapshot":
        print("Snapshot mode: STOP the CPU clock HIGH.")
    else:
        print("Waiting for PHI2 HIGH on GP2. Hold each clock phase long enough.")

    trigger = HighPhaseTrigger()
    previous_snapshot = time.ticks_ms()
    first_snapshot = True
    sample_number = 0
    skipped_warning = False
    last_screen_update = time.ticks_ms()
    pending_sample = None
    displayed_once = False
    try:
        while True:
            current_phi2 = phi2.value()
            now = time.ticks_ms()
            capture = trigger.ready(current_phi2) if CAPTURE_MODE == "clock" else (
                first_snapshot or time.ticks_diff(now, previous_snapshot)
                >= SNAPSHOT_INTERVAL_MS)
            if capture:
                time.sleep_us(BUS_SETTLE_US)
                raw = reader.read(snapshot_valid=lambda: phi2.value() == 1)
                if raw is None:
                    if not skipped_warning:
                        print("! Sample skipped: PHI2 must remain HIGH through parallel load.")
                        if screen is not None:
                            screen.status("SAMPLE SKIPPED: HOLD PHI2 HIGH")
                    skipped_warning = True
                else:
                    skipped_warning = False
                    sample_number += 1
                    for line in format_sample(sample_number, raw, SHOW_LANES):
                        print(line)
                    pending_sample = (sample_number, raw)
                previous_snapshot = time.ticks_ms()
                first_snapshot = False

            # Refresh independently of capture, including while PHI2 stays low.
            now = time.ticks_ms()
            if screen is not None and (
                    (pending_sample is not None and not displayed_once)
                    or time.ticks_diff(now, last_screen_update) >= DISPLAY_REFRESH_MS):
                screen.phi2(phi2.value())
                if pending_sample is not None:
                    screen.sample(*pending_sample)
                    pending_sample = None
                    displayed_once = True
                    if skipped_warning:
                        screen.status("SAMPLE SKIPPED: HOLD PHI2 HIGH")
                last_screen_update = time.ticks_ms()
    except KeyboardInterrupt:
        print("Reader stopped.")
    finally:
        reader.clock.value(0)
        reader.load_n.value(1)


def show_demo():
    print("SIMULATED SAMPLE (no hardware was read)")
    # Address $6000, CPU data bus 'F', VIA port B also 'F'.
    for line in format_sample(1, (0x00, 0x60, 0x46, 0x46)):
        print(line)


if __name__ == "__main__":
    try:
        import machine
    except ImportError:
        show_demo()
    else:
        run_monitor()
