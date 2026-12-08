"""Four-lane SN74HC165N reader for Baby Computer; run on Pico as main.py.

GP2=level-shifted PHI2; GP3/4/5/6=address low/high/data/VIA port B QH;
GP7=shared shift clock; GP8=shared active-low parallel load (SH/LD).
All four chips load together while PHI2 is held HIGH. The CPU must be
manually stepped, with long high and low phases. No extra latch is required.

This polling reader is not a lossless recorder. Sub-1-MHz operation alone
does not make capture reliable. Level-shift all incoming 5 V signals to
3.3 V. For 5 V HC165s, also level-shift Pico clock/load outputs to 5 V.
See SERIAL_READER.md for the exact chip pins and parallel input mapping.
"""

import time


# "clock": capture once per observed PHI2 HIGH phase, after settling.
# "snapshot": repeatedly sample with the CPU clock STOPPED HIGH.
CAPTURE_MODE = "clock"
SNAPSHOT_INTERVAL_MS = 500
BUS_SETTLE_US = 20
SHIFT_DELAY_US = 5
SHOW_LANES = True

# Order: address low, address high, data, VIA port B.
# Change only after checking known input patterns against the raw bits.
REVERSE_LANES = (False, False, False, False)
INVERT_LANES = (False, False, False, False)

LANE_NAMES = ("ADDRESS_LOW", "ADDRESS_HIGH", "DATA", "VIA_PORT_B")
LANE_PINS = (3, 4, 5, 6)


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
    if CAPTURE_MODE == "snapshot":
        print("Snapshot mode: STOP the CPU clock HIGH.")
    else:
        print("Waiting for PHI2 HIGH on GP2. Hold each clock phase long enough.")

    trigger = HighPhaseTrigger()
    previous_snapshot = time.ticks_ms()
    first_snapshot = True
    sample_number = 0
    skipped_warning = False
    try:
        while True:
            current_phi2 = phi2.value()
            now = time.ticks_ms()
            capture = trigger.ready(current_phi2) if CAPTURE_MODE == "clock" else (
                first_snapshot or time.ticks_diff(now, previous_snapshot)
                >= SNAPSHOT_INTERVAL_MS)
            if not capture:
                continue
            time.sleep_us(BUS_SETTLE_US)
            raw = reader.read(snapshot_valid=lambda: phi2.value() == 1)
            if raw is None:
                if not skipped_warning:
                    print("! Sample skipped: PHI2 must remain HIGH through parallel load.")
                skipped_warning = True
                previous_snapshot = time.ticks_ms()
                first_snapshot = False
                continue
            skipped_warning = False
            sample_number += 1
            for line in format_sample(sample_number, raw, SHOW_LANES):
                print(line)
            previous_snapshot = time.ticks_ms()
            first_snapshot = False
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
