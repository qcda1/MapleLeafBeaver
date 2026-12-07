import serial
import time
import logging

# Standard module logger. The module never configures logging itself: the calling program
# does it (logging.basicConfig(...) or its own handlers). With "%(module)s:%(lineno)d" in
# the format, each message shows the exact line of this module where it was emitted.
log = logging.getLogger("MapleLeafBeaver")
log.addHandler(logging.NullHandler())

class MapleLeafBeaver:
    """
    Module to get operational data from Maple Leaf Beaver 48VDC/100Ah LiFePO4 battery pack.
    The protocol is a subset of Pylontech protocol using RS485 as the physical communication layer.

    Example usage:
    from MapleLeafBeaver import MapleLeafBeaver
    p = MapleLeafBeaver() # Default is MapleLeafBeaver("/dev/ttyUSB2", 9600)
    p.get_values(0)
    p.get_parameters(0)

    The battery's BMS use a subset of Pylontech communication protocol on RS485. Functions defined
    in this modules simplify the data acquisition and provide results in the form of Python dict with
    a timestamp value as the first item of the dict.
    The user can then display and/or save the data in database for display, monitoring, archiving and analysis.

    The supported commands are the following:
    - Function: get_values(pack) get cell values and overall battery values
    - Function: get_alarms(pack) get cell/temperature states, status, alarms, protections and faults (44H)
    - Function: get_system_parameters(pack) get battery parameters (Pylontech 47H, unreliable on this BMS)

    The BMS (made by Shenzhen Topband) also speaks a second, binary protocol used by the
    vendor tool for everything except live values. Supported Topband commands:
    - Function: get_parameters(pack) get the 128 protection/configuration parameters (Topband 83H).
      This is the reliable replacement for get_system_parameters().
    - Function: get_device_info(pack) get serial numbers, manufacturers and manufacture date (Topband BDH)
    - Function: set_device_info(pack, field, text) write one identification field (Topband BCH), checked by reading it back
    - Function: get_history(pack=0, count=None) get the event history, newest first (Topband 04H/01H/03H).
      Only pack 0 answers on a multi-pack bus.

    Other:
    - Function: scan_packs() list the pack numbers that answer on the bus (0 to 15)

    Pack numbers are int from 0 to 15 (the BMS address). For compatibility, the former
    2 digit hex str ("00" to "0F") is still accepted by the get_xxx() functions.

    Logging: the module uses the standard logger "MapleLeafBeaver" and never configures it.
    Configure it in your program, e.g.
        logging.basicConfig(level=logging.DEBUG, format="%(asctime)s %(levelname)s %(module)s:%(lineno)d %(message)s")
    DEBUG shows every frame sent (TX) and received (RX) with its response time; WARNING reports
    missing responses and retries; ERROR reports failures.
    
    """


    # Communication protocol frame fields details
    SOI = "~"  # Start Of Information
    VER = "21"  # Version du protocol
    ADR = "00"  # Pack number as 2 hex digits in the Pylontech frame (built from the int pack number)
    CID1 = "46"  # MapleLeafBeaver Data
    CID2 = "42"  # Commande exemple: "42H = Get analog value, fixed point"
    LENGTH = "E002"  # LENGTH
    INFO = "00"  # INFO
    CHECKSUM = "FD31"
    EOI = "\r"  # End Of Information

    NBPACK = 15  # Highest pack address accepted (the BMS supports addresses 0x00 to 0x0F)
    RETRIES = 1  # A command left without a valid response is sent again this many times

    # ------------------------------------------------------------------
    # Topband binary protocol (second protocol spoken by the BMS)
    # Discovered by reverse engineering the vendor tool BMS_TOOL V3.36.
    # Frame:    EF ADR CMD LEN DATA[LEN] CHK_H CHK_L 16
    # Response: EF ADR CMD LEN STATUS DATA[LEN-1] CHK_H CHK_L 16
    # CHK = 0x10000 - sum(bytes from ADR to last DATA byte)
    # ------------------------------------------------------------------
    TB_SOI = 0xEF  # Start of frame
    TB_EOI = 0x16  # End of frame
    TB_GET_PARAM = 0x83  # Read 16 bit parameter registers
    TB_GET_BYTE = 0xBD  # Read byte (ASCII) areas
    TB_SET_BYTE = 0xBC  # Write byte (ASCII) areas: only used by set_device_info()
    TB_UNLOCK = 0xFF  # Write unlock: challenge (55H), then answer (AAH + 2 bytes). Some BMS models need it.

    # Parameter registers read with TB_GET_PARAM.
    # register: (key, unit, decoding)
    # decoding: raw = value as is, div100 = raw / 100, div2 = raw / 2, div4 = raw / 4,
    #           dK = deci-Kelvin to Celsius (raw - 2731) / 10, mul250 = raw * 250 (milliseconds),
    #           hex = bit mask shown as "0x39F5", bytes = two 8 bit values "24-08" (date/time parts)
    # A value of 0xFFFF on a register with a unit means "not set" and is returned as None.
    TB_PARAMS = {
        0: ("BatteryEqualizationBoostChargeVoltage", "mV", "raw"),
        1: ("BatteryFloatChargeVoltage", "mV", "raw"),
        2: ("CellOvervoltageAlarm", "mV", "raw"),
        3: ("CellOvervoltageAlarmRecovery", "mV", "raw"),
        4: ("CellOvervoltageProtection", "mV", "raw"),
        5: ("CellOvervoltageProtectionRecovery", "mV", "raw"),
        6: ("CellOvervoltageProtectionDelay", "s", "div2"),
        7: ("PackOvervoltageAlarm", "V", "div100"),
        8: ("PackOvervoltageAlarmRecovery", "V", "div100"),
        9: ("PackOvervoltageProtection", "V", "div100"),
        10: ("PackOvervoltageProtectionRecovery", "V", "div100"),
        11: ("PackOvervoltageProtectionDelay", "s", "div2"),
        12: ("CellUndervoltageAlarm", "mV", "raw"),
        13: ("CellUndervoltageAlarmRecovery", "mV", "raw"),
        14: ("CellUndervoltageProtection", "mV", "raw"),
        15: ("CellUndervoltageProtectionRecovery", "mV", "raw"),
        16: ("CellUndervoltageProtectionDelay", "s", "div2"),
        17: ("PackUndervoltageAlarm", "V", "div100"),
        18: ("PackUndervoltageAlarmRecovery", "V", "div100"),
        19: ("PackUndervoltageProtection", "V", "div100"),
        20: ("PackUndervoltageProtectionRecovery", "V", "div100"),
        21: ("PackUndervoltageProtectionDelay", "s", "div2"),
        22: ("ChargeOvercurrentAlarm", "A", "div100"),
        23: ("ChargeOvercurrentAlarmRecovery", "A", "div100"),
        24: ("ChargeOvercurrentProtection1", "A", "div100"),
        26: ("ChargeOvercurrentProtection1Delay", "s", "div4"),
        27: ("DischargeOvercurrentAlarm", "A", "div100"),
        28: ("DischargeOvercurrentAlarmRecovery", "A", "div100"),
        29: ("DischargeOvercurrentProtection1", "A", "div100"),
        31: ("DischargeOvercurrentProtection1Delay", "s", "div4"),
        32: ("DischargeOvercurrentProtection2", "A", "div100"),
        33: ("DischargeOvercurrentProtection2Delay", "ms", "mul250"),
        34: ("CellChargeUnderTemperatureAlarm", "°C", "dK"),
        35: ("CellChargeUnderTemperatureAlarmRecovery", "°C", "dK"),
        36: ("CellChargeUnderTemperatureProtection", "°C", "dK"),
        37: ("CellChargeUnderTemperatureProtectionRecovery", "°C", "dK"),
        38: ("CellChargeUnderTemperatureProtectionDelay", "s", "div2"),
        39: ("CellChargeOverTemperatureAlarm", "°C", "dK"),
        40: ("CellChargeOverTemperatureAlarmRecovery", "°C", "dK"),
        41: ("CellChargeOverTemperatureProtection", "°C", "dK"),
        42: ("CellChargeOverTemperatureProtectionRecovery", "°C", "dK"),
        43: ("CellChargeOverTemperatureProtectionDelay", "s", "div2"),
        44: ("CellDischargeUnderTemperatureAlarm", "°C", "dK"),
        45: ("CellDischargeUnderTemperatureAlarmRecovery", "°C", "dK"),
        46: ("CellDischargeUnderTemperatureProtection", "°C", "dK"),
        47: ("CellDischargeUnderTemperatureProtectionRecovery", "°C", "dK"),
        48: ("CellDischargeUnderTemperatureProtectionDelay", "s", "div2"),
        49: ("CellDischargeOverTemperatureAlarm", "°C", "dK"),
        50: ("CellDischargeOverTemperatureAlarmRecovery", "°C", "dK"),
        51: ("CellDischargeOverTemperatureProtection", "°C", "dK"),
        52: ("CellDischargeOverTemperatureProtectionRecovery", "°C", "dK"),
        53: ("CellDischargeOverTemperatureProtectionDelay", "s", "div2"),
        54: ("AmbientChargeUnderTemperatureAlarm", "°C", "dK"),
        55: ("AmbientChargeUnderTemperatureAlarmRecovery", "°C", "dK"),
        56: ("AmbientChargeUnderTemperatureProtection", "°C", "dK"),
        57: ("AmbientChargeUnderTemperatureProtectionRecovery", "°C", "dK"),
        58: ("AmbientChargeUnderTemperatureProtectionDelay", "s", "div2"),
        59: ("AmbientChargeOverTemperatureAlarm", "°C", "dK"),
        60: ("AmbientChargeOverTemperatureAlarmRecovery", "°C", "dK"),
        61: ("AmbientChargeOverTemperatureProtection", "°C", "dK"),
        62: ("AmbientChargeOverTemperatureProtectionRecovery", "°C", "dK"),
        63: ("AmbientChargeOverTemperatureProtectionDelay", "s", "div2"),
        64: ("AmbientDischargeUnderTemperatureAlarm", "°C", "dK"),
        65: ("AmbientDischargeUnderTemperatureAlarmRecovery", "°C", "dK"),
        66: ("AmbientDischargeUnderTemperatureProtection", "°C", "dK"),
        67: ("AmbientDischargeUnderTemperatureProtectionRecovery", "°C", "dK"),
        68: ("AmbientDischargeUnderTemperatureProtectionDelay", "s", "div2"),
        69: ("AmbientDischargeOverTemperatureAlarm", "°C", "dK"),
        70: ("AmbientDischargeOverTemperatureAlarmRecovery", "°C", "dK"),
        71: ("AmbientDischargeOverTemperatureProtection", "°C", "dK"),
        72: ("AmbientDischargeOverTemperatureProtectionRecovery", "°C", "dK"),
        73: ("AmbientDischargeOverTemperatureProtectionDelay", "s", "div2"),
        74: ("MosfetOverTemperatureAlarm", "°C", "dK"),
        75: ("MosfetOverTemperatureAlarmRecovery", "°C", "dK"),
        76: ("MosfetOverTemperatureProtection", "°C", "dK"),
        77: ("MosfetOverTemperatureProtectionRecovery", "°C", "dK"),
        78: ("MosfetOverTemperatureProtectionDelay", "s", "div2"),
        79: ("BalancingStartVoltage", "mV", "raw"),
        80: ("BalancingStopVoltage", "mV", "raw"),
        81: ("BalancingStartVoltageDifference", "mV", "raw"),
        82: ("BalancingStopVoltageDifference", "mV", "raw"),
        83: ("BalancingOverTemperatureAlarm", "°C", "dK"),
        84: ("BalancingOverTemperatureAlarmRecovery", "°C", "dK"),
        85: ("BalancingOverTemperatureProtection", "°C", "dK"),
        86: ("BalancingOverTemperatureProtectionRecovery", "°C", "dK"),
        87: ("BalancingOverTemperatureProtectionDelay", "s", "div2"),
        88: ("HeaterOnTemperature", "°C", "dK"),
        89: ("HeaterOffTemperature", "°C", "dK"),
        90: ("HeaterChargeEnableVoltage", "V", "div100"),
        91: ("ChargeMosfetFailureCellVoltage", "mV", "raw"),
        92: ("DischargeMosfetFailureCellVoltage", "mV", "raw"),
        93: ("ChargeMosfetFailurePackVoltage", "V", "div100"),
        94: ("DischargeMosfetFailurePackVoltage", "V", "div100"),
        95: ("SmartIntermittentChargeCapacity", "%", "raw"),
        96: ("LowCapacityAlarm", "%", "raw"),
        97: ("LowCapacityAlarmRecovery", "%", "raw"),
        98: ("CellFailureVoltageDifference", "mV", "raw"),
        99: ("CellFailureVoltageDifferenceRecovery", "mV", "raw"),
        101: ("DesignCapacity", "Ah", "div100"),
        104: ("SelfDischargeRate", "mA", "raw"),
        105: ("DischargeOvercurrentProtection2OrRealCapacity", "A or Ah", "div100"),
        106: ("DischargeOvercurrentProtection2Delay2", "ms", "mul250"),
        107: ("ChargeOvercurrentProtection2", "A", "div100"),
        108: ("ChargeOvercurrentProtection2Delay", "ms", "mul250"),
        110: ("FunctionConfig1", "", "hex"),
        111: ("FunctionConfig2", "", "hex"),
        112: ("ProtectionConfig1", "", "hex"),
        113: ("ProtectionConfig2", "", "hex"),
        114: ("AlarmConfig1", "", "hex"),
        115: ("AlarmConfig2", "", "hex"),
        123: ("IdleSleepDelay", "", "raw"),
        160: ("ChargeCurrentLimit", "mA", "raw"),
        161: ("HistoryLogInterval", "s", "raw"),
        162: ("HistoryLogStartTimeYearMonth", "", "bytes"),
        163: ("HistoryLogStartTimeDayHour", "", "bytes"),
        164: ("HistoryLogStartTimeMinSec", "", "bytes"),
        165: ("HistoryLogStopTimeYearMonth", "", "bytes"),
        166: ("HistoryLogStopTimeDayHour", "", "bytes"),
        167: ("HistoryLogStopTimeMinSec", "", "bytes"),
        173: ("DischargeProtectionReleaseInterval", "s", "raw"),
        174: ("DischargeProtectionAutoRecoveryCount", "", "raw"),
        175: ("ChargeProtectionReleaseInterval", "s", "raw"),
        176: ("ChargeProtectionAutoRecoveryCount", "", "raw"),
        177: ("ShortCircuitProtectionReleaseInterval", "min", "raw"),
        178: ("ShortCircuitProtectionAutoRecoveryCount", "", "raw"),
        179: ("ChargeCurrentLimitReleaseInterval", "min", "raw"),
        180: ("CellConfigCount", "", "raw"),
        181: ("NtcConfigSensorMask", "", "raw"),
    }

    # ASCII information areas read with TB_GET_BYTE.
    # key: (register, length)
    TB_INFO = {
        "BmsSerialNumber": (250, 20),
        "PackSerialNumber": (274, 32),
        "ManufactureDate": (460, 8),
        "BmsManufacturer": (468, 20),
        "BatteryManufacturer": (488, 20),
    }

    # ------------------------------------------------------------------
    # Alarm and status decoding (Pylontech 44H), from the vendor tool BMS_TOOL V3.36
    # ------------------------------------------------------------------
    CELL_STATE = {0x00: "normal", 0x01: "under-voltage alarm", 0x02: "over-voltage alarm",
                  0xF0: "fault", 0xF1: "under-voltage protection", 0xF2: "over-voltage protection"}
    TEMP_STATE = {0x00: "normal", 0x01: "below lower limit", 0x02: "above upper limit", 0xF0: "fault"}

    # (status byte, bit): (category, text). Categories: state, alarm, protection, fault.
    # This BMS returns 8 status bytes (0 to 7); bytes 8 to 11 exist on other Topband models.
    STATUS_BITS = {
        (0, 0): ("protection", "Cell overvoltage protection"),
        (0, 1): ("alarm", "Cell undervoltage alarm"),
        (0, 2): ("protection", "Charge overcurrent protection"),
        (0, 3): ("alarm", "Cell overvoltage alarm"),
        (0, 4): ("protection", "Discharge overcurrent 1 protection"),
        (0, 5): ("protection", "Cell discharge temperature protection"),
        (0, 6): ("protection", "Cell charge temperature protection"),
        (0, 7): ("alarm", "Pack undervoltage alarm"),
        (1, 0): ("state", "Charge current limit on"),
        (1, 1): ("state", "Charge MOSFET on"),
        (1, 2): ("state", "Discharge MOSFET on"),
        (1, 3): ("protection", "Short-circuit protection"),
        (1, 4): ("protection", "Cell undervoltage protection"),
        (1, 5): ("protection", "Pack undervoltage protection"),
        (1, 6): ("protection", "Reverse polarity protection"),
        (1, 7): ("alarm", "Low SOC alarm"),
        (2, 1): ("fault", "Charger fault"),
        (2, 2): ("fault", "Communication module failure"),
        (2, 3): ("state", "Fully charged"),
        (2, 4): ("state", "Charger connected"),
        (2, 5): ("state", "Heater on"),
        (2, 6): ("state", "Discharging"),
        (2, 7): ("state", "Charging"),
        (3, 0): ("protection", "Charge over-temperature protection"),
        (3, 1): ("alarm", "Charge over-temperature alarm"),
        (3, 2): ("protection", "Charge under-temperature protection"),
        (3, 3): ("alarm", "Charge under-temperature alarm"),
        (3, 4): ("fault", "Battery pack failure"),
        (3, 5): ("alarm", "Discharge over-temperature alarm"),
        (3, 6): ("protection", "Discharge under-temperature protection"),
        (3, 7): ("alarm", "Discharge under-temperature alarm"),
        (4, 0): ("protection", "Discharge over-temperature protection"),
        (4, 1): ("alarm", "Fire event alarm"),
        (4, 2): ("protection", "Short-circuit lockout"),
        (4, 3): ("protection", "Charge overcurrent lockout"),
        (4, 4): ("protection", "Discharge overcurrent lockout"),
        (4, 5): ("protection", "Ambient under-temperature protection"),
        (4, 6): ("protection", "Ambient over-temperature protection"),
        (4, 7): ("state", "Full charge calibration enabled"),
        (5, 0): ("alarm", "Pack overvoltage alarm"),
        (5, 1): ("alarm", "MOSFET over-temperature alarm"),
        (5, 2): ("alarm", "Ambient under-temperature alarm"),
        (5, 3): ("alarm", "Ambient over-temperature alarm"),
        (5, 4): ("alarm", "Cell under-temperature alarm"),
        (5, 5): ("alarm", "Cell over-temperature alarm"),
        (5, 6): ("alarm", "Discharge overcurrent alarm"),
        (5, 7): ("alarm", "Charge overcurrent alarm"),
        (6, 0): ("alarm", "Balancing over-temperature alarm"),
        (6, 1): ("protection", "Balancing over-temperature protection"),
        (6, 2): ("fault", "Discharge MOSFET failure"),
        (6, 3): ("fault", "Charge MOSFET failure"),
        (6, 4): ("fault", "Current sensor failure"),
        (6, 5): ("fault", "AFE power supply fault"),
        (6, 6): ("fault", "Temperature sensor failure"),
        (6, 7): ("fault", "Cell damaged"),
        (7, 0): ("protection", "Discharge overcurrent 2 protection"),
        (7, 1): ("state", "Smart intermittent charging"),
        (7, 2): ("protection", "Pack overvoltage protection"),
        (7, 3): ("protection", "MOSFET over-temperature protection"),
        (7, 4): ("alarm", "Discharge MOSFET forced off"),
        (7, 5): ("alarm", "Charge MOSFET forced off"),
        (7, 6): ("protection", "Ambient discharge temperature protection"),
        (7, 7): ("protection", "Ambient charge temperature protection"),
        (8, 1): ("protection", "Battery under-temperature protection"),
        (8, 2): ("protection", "Battery over-temperature protection"),
        (8, 3): ("alarm", "Cell voltage difference alarm"),
        (8, 5): ("protection", "Cell extreme over-temperature protection"),
        (8, 7): ("protection", "Low capacity protection"),
        (9, 0): ("protection", "Cell voltage difference protection"),
        (9, 4): ("protection", "Anti-theft lock"),
        (9, 6): ("fault", "Gyroscope fault"),
        (10, 0): ("state", "Charger match enabled"),
        (10, 1): ("state", "Anti-spark enabled"),
        (10, 2): ("state", "Pre-charge MOSFET on"),
        (10, 3): ("fault", "Pack voltage abnormal"),
        (10, 4): ("fault", "Supply voltage abnormal"),
        (10, 5): ("fault", "Discharge MOSFET driver fault"),
        (10, 6): ("fault", "Charge MOSFET driver fault"),
        (11, 7): ("alarm", "DTU power off"),
    }

    # ------------------------------------------------------------------
    # History (Topband commands 04H, 01H, 03H). Only pack 0 answers on a multi-pack bus.
    # ------------------------------------------------------------------
    TB_HIST_VERSION = 0x04  # Data: 1 byte, 1 = keep 9600 baud. Returns the record format version.
    TB_HIST_COUNT = 0x01  # Returns the number of records (2 bytes)
    TB_HIST_RECORD = 0x03  # Data: record index (2 bytes). Returns one record.

    HISTORY_EVENT = {
        0: "Timed record", 1: "Charging started", 2: "Charging ended", 3: "Discharging started",
        4: "Discharging ended", 5: "Cell overvoltage alarm", 6: "Cell undervoltage alarm",
        7: "Pack overvoltage alarm", 8: "Pack undervoltage alarm", 9: "Charge current alarm",
        10: "Discharge current alarm", 11: "Cell over-temperature alarm", 12: "Cell under-temperature alarm",
        13: "Cell overvoltage alarm recovery", 14: "Cell undervoltage alarm recovery",
        15: "Pack overvoltage alarm recovery", 16: "Pack undervoltage alarm recovery",
        17: "Charge current alarm recovery", 18: "Discharge current alarm recovery",
        19: "Cell over-temperature alarm recovery", 20: "Cell under-temperature alarm recovery",
        21: "Cell overvoltage protection", 22: "Cell undervoltage protection",
        23: "Pack overvoltage protection", 24: "Pack undervoltage protection",
        25: "Charge current protection", 26: "Discharge current protection",
        27: "Cell temperature protection", 28: "Undefined 28",
        29: "Cell overvoltage protection recovery", 30: "Cell undervoltage protection recovery",
        31: "Pack overvoltage protection recovery", 32: "Pack undervoltage protection recovery",
        33: "Charge current protection recovery", 34: "Discharge current protection recovery",
        35: "Cell temperature protection recovery", 36: "Undefined 36",
        37: "Ambient over-temperature alarm", 38: "Ambient under-temperature alarm",
        39: "MOSFET over-temperature alarm", 40: "Balancing over-temperature alarm",
        41: "Short-circuit protection", 42: "Reverse polarity protection", 43: "Cell fault alarm",
        44: "Cell fault alarm recovery", 45: "Ambient over-temperature alarm recovery",
        46: "Ambient under-temperature alarm recovery", 47: "MOSFET over-temperature alarm recovery",
        48: "Balancing over-temperature alarm recovery", 49: "AFE power supply fault",
        50: "Current limiting module fault", 51: "Charge MOSFET fault", 52: "Discharge MOSFET fault",
        53: "Ambient temperature protection", 54: "Smart intermittent charging started",
        55: "MOSFET over-temperature protection", 56: "Balancing over-temperature protection",
        57: "NTC fault", 58: "NTC fault recovery", 59: "Heater started", 60: "Heater stopped",
        61: "Ambient temperature protection recovery", 62: "Smart intermittent charging stopped",
        63: "MOSFET over-temperature protection recovery",
        64: "Balancing over-temperature protection recovery", 65: "Charger fault", 66: "LCD fault",
        67: "System fault", 68: "Low capacity alarm", 69: "Low capacity alarm recovery",
        70: "Short-circuit protection recovery", 71: "Reverse polarity protection recovery",
        72: "Current sensor fault", 73: "Current sensor fault recovery", 74: "AFE power supply fault recovery",
        75: "AC overvoltage fault", 76: "AC overvoltage fault recovery", 77: "Current limiting module on",
        78: "Current limiting module off", 79: "BMS status record",
    }

    def __init__(self, device="/dev/ttyUSB2", baudrate=9600):
        """
        Initialisation MapleLeafBeaver instance.

        :param device: Serial port device name (for exemple, '/dev/ttyUSB2'). Default value: "/dev/ttyUSB2"
        :param baudrate: Transmission speed in baud (for exemple, 9600). Default value: 9600
        """
        self.device = device  # Enregistrer le port série comme variable d'instance
        self.baudrate = baudrate  # Enregistrer le baudrate comme variable d'instance
        self.log = log  # Kept for compatibility: same object as the module logger

    @staticmethod
    def pack_number(pack):
        """Return the pack number as an int from 0 to NBPACK, or None if invalid.
        pack is an int; a 2 digit hex str ("00" to "0F") is still accepted for compatibility."""
        if isinstance(pack, str):
            try:
                pack = int(pack, 16) if len(pack) == 2 else None
            except ValueError:
                pack = None
        if isinstance(pack, bool) or not isinstance(pack, int) or not 0 <= pack <= MapleLeafBeaver.NBPACK:
            return None
        return pack

    @staticmethod
    def chkpack(pack):
        """Check a pack number (int from 0 to NBPACK)."""
        return MapleLeafBeaver.pack_number(pack) is not None

    @staticmethod
    def snd_cmd(command, device, baudrate, timeout=0.5, quiet=False, retries=None):
        """Send a Pylontech (YD1363) frame to the BMS and return the raw response (bytes),
        or None on error. A missing, incomplete or corrupted response (bad checksum, or return
        code 2/3: the BMS received a corrupted frame) is retried `retries` times (default RETRIES).
        quiet=True: no retry and missing response logged at DEBUG only (pack scan)."""

        # Return code description dict
        desc = {
            0: 'Normal',
            1: 'VER error',
            2: 'CHKSUM error',
            3: 'LCHKSUM error',
            4: 'CID2 command invalid',
            5: 'Command format error',
            6: 'Invalid data',
            144: 'ADR error',
            145: 'Communication error',
        }

        command = (
            MapleLeafBeaver.SOI
            + command
            + MapleLeafBeaver.checksum(command)
            + MapleLeafBeaver.EOI
        )
        full_command = bytearray(command, "ascii")
        tries = 1 + (0 if quiet else (MapleLeafBeaver.RETRIES if retries is None else retries))
        for attempt in range(1, tries + 1):
            log.debug(f"TX {device} {bytes(full_command)}" + (f" (try {attempt}/{tries})" if attempt > 1 else ""))
            t0 = time.monotonic()
            try:
                with serial.serial_for_url(device, baudrate) as s:
                    s.timeout = timeout
                    s.write_timeout = timeout
                    s.reset_input_buffer()
                    s.reset_output_buffer()
                    s.write(full_command)
                    # The response ends with CR (0x0D); the ASCII hex payload never contains one.
                    response_line = s.read_until(b"\r")
            except Exception as e:
                log.error(f"Serial error on {device}: {e}")
                log.error(f"Command execution failed: {bytes(full_command)}")
                return None
            ms = (time.monotonic() - t0) * 1000
            if not response_line:
                msg = f"No response after {ms:.0f} ms to {bytes(full_command)}"
            elif not response_line.endswith(b"\r"):
                msg = f"Incomplete response (no CR): {bytes(response_line)}"
            elif not MapleLeafBeaver.response_ok(response_line):
                msg = f"Corrupted response (checksum): {bytes(response_line)}"
            elif response_line[7:9] in (b"02", b"03"):
                msg = f"BMS received a corrupted frame (return code {int(response_line[7:9], 16)}) for {bytes(full_command)}"
            else:
                log.debug(f"RX {len(response_line)} bytes in {ms:.0f} ms: {bytes(response_line)}")
                if attempt > 1:
                    log.info(f"Response received on try {attempt}/{tries} for {bytes(full_command)}")
                break
            if quiet:
                log.debug(msg)
            elif attempt < tries:
                log.info(msg + ", sending again")
            else:
                log.warning(msg + (f" (after {tries} tries)" if tries > 1 else ""))
        else:
            return None
        try:
            rc = int(response_line[7:9], 16)
        except ValueError:
            log.error(f"Malformed response: {bytes(response_line)}")
            return None
        if rc != 0:
            log.error(f"Return code {rc} ({desc.get(rc, 'unknown')}) for {bytes(full_command)}")
            return None
        return response_line


    @staticmethod
    def response_ok(response_line):
        """Check the checksum of a Pylontech response: ~ ... CHKSUM(4 hex) CR."""
        try:
            body = response_line[1:-5].decode("ascii")
            return MapleLeafBeaver.checksum(body) == response_line[-5:-1].decode("ascii").upper()
        except (UnicodeDecodeError, ValueError):
            return False

    # Fonction pour calculer la valeur du checksum
    @staticmethod
    def checksum(trame: str) -> str:
        """
        Checksum calculation as per Pylontech protocol definition.
        """
        #    print("trame=", trame)

        # Initialiser la somme ASCII
        checksum_sum = 0

        # Calculer la somme des valeurs ASCII des caractères restants
        for char in trame:
            checksum_sum += ord(char)
        #        print(checksum_sum, ord(char), end=';')

        # Appliquer le modulo 65536
        checksum_mod = checksum_sum % 65536
        #    print("checksum_mod=", checksum_mod)

        # Complément binaire (bitwise invert) et ajout de 1
        checksum = (~checksum_mod + 1) & 0xFFFF  # Limite à 16 bits
        #    print("checksum=", checksum)

        # Retourner en hexadécimal, avec 4 caractères (zéros à gauche si nécessaire)
        return f"{checksum:04X}"

    @staticmethod
    def decoder42(dtm, words):
        """Decode frame for command 42H: Get analog value, fixed point
        as per Pylontech communication protocol.
        Returns a dict with timestamp added as first keyed item."""
        try:
            c = 0
            t = 0
            temp = 0
            if words is None:
                return None
            BD = {}  # MapleLeafBeaver Data
            BD["dtm"] = dtm
            # Numéro du pack
            BD["NPack"] = int(words[3 : 3 + 2].decode(), 16)
            # Nombre de cellules dans la batterie
            BD["NbCell"] = int(words[15 : 15 + 2].decode(), 16)
            # Voltage de chaque cellule en mV
            for i in range(17, 17 + 64, 4):
                c = c + 1
                mV = int(words[i : i + 4].decode(), 16)
                k = "VCell" + str(c)
                BD[k] = mV
                #            print("C" + str(c) + "=" + str(mV) + "mV, ", end="")
                t = t + mV
            BD["VTot"] = t / 1000
            # Nombre de sondes de températures
            BD["NbT"] = int(words[82:83])
            # Calcul des températures présentent en degrés Kelvin et converties en degrés Celcius
            c = 0
            for i in range(83, 83 + 28, 4):
                c = c + 1
                K = int(words[i : i + 4].decode(), 16)
                temp = (K - 2731) / 10
                #            print("t=" + str(temp) + "℃, ", end="")
                k = "T" + str(c)
                BD[k] = temp
            # Courant
            byte_value = bytes.fromhex(words[111 : 111 + 4].decode("utf-8"))
            signed_value = int.from_bytes(byte_value, byteorder="big", signed=True)
            BD["Current"] = signed_value / 100
            # Voltage de la batterie
            BD["BatVolt"] = int(words[115 : 115 + 4].decode(), 16) / 100
            # Capacité restante
            BD["RemCap"] = int(words[119 : 119 + 4].decode(), 16) / 100
            # Indicateur de capacité de la batterie
            BD["CapInd"] = int(words[123 : 123 + 2].decode(), 16)
            # Capacité totale
            BD["TotCap"] = int(words[125 : 125 + 4].decode(), 16) / 100
            # Nombre de cycles de charge
            BD["NbCycles"] = int(words[129 : 129 + 4].decode(), 16)
            # Capacité restante arrondie
            BD["RemCapR"] = int(words[133 : 133 + 2].decode(), 16)
            # SOH ou State Of Health
            BD["SOH"] = int(words[135 : 135 + 2].decode(), 16)
        except Exception as ex:
            log.error(f"Exception dans decoder42: {ex}")
            log.error(f"words: {words}")
            BD = None
        return BD

    @staticmethod
    def decoder47(dtm, words):
        """Decode frame for command 47H: Get system parameter, fixed point
        as per Pylontech communication protocol.
        Returns a dict with timestamp added as first keyed item.
        In the case of MapleLeaf Beaver batteries, these values are questionable.
        The vendor tool never uses 47H: use get_parameters() (Topband 83H) instead."""

        try:
            if words is None:
                return None
            BD = {}  # MapleLeafBeaver Data
            BD["dtm"] = dtm
            BD["NPack"] = int(words[3 : 3 + 2].decode(), 16) # Pack number 0-32
            BD["UnitCellVoltage"] = int(words[17 : 17 + 4].decode(), 16) / 100
            BD["UnitCellLowVoltageThreshold"] = int(words[21 : 21 + 4].decode(), 16) / 100
            BD["UnitCellUnderVoltageThreshold"] = int(words[25 : 25 + 4].decode(), 16) / 100
            BD["ChargeUpperLimitTemperature"] = (int(words[29 : 29 + 4].decode(), 16) - 2731) / 10
            BD["ChargeLowerLimitTemperature"] = (int(words[29 : 29 + 4].decode(), 16) - 2731) / 10
            BD["ChargeLowerLimitCurrent"] = int(words[33 : 33 + 4].decode(), 16) / 100
            BD["UpperLimitOfTotalVoltage"] = int(words[37 : 37 + 4].decode(), 16) / 100
            BD["LowerLimitOfTotalVoltage"] = int(words[41 : 41 + 4].decode(), 16) / 100
            BD["UnderVoltageOfTotalVoltage"] = int(words[45 : 45 + 4].decode(), 16) / 100
            BD["DischargeUpperLimitTemperature"] = (int(words[49 : 49 + 4].decode(), 16) - 2731) / 10
            BD["DischargeLowerLimitTemperature"] = (int(words[41 : 41 + 4].decode(), 16) - 2731) / 10
            BD["DischargeLowerLimitCurrent"] = int(words[41 : 41 + 4].decode(), 16) / 100

        except Exception as ex:
            log.error(f"Exception dans decoder47: {ex}")
            log.error(f"words: {words}")
            BD = None
        return BD

    def get_values(self, pack):
        """Get analog value, fixed point (42H) from pack number.
        pack: pack number, int from 0 to 15.
        """
        self.CID2 = "42"
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            return {"Error-": f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}."}
        pack = n
        self.ADR = f"{pack:02X}"
        dtm = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        command = self.VER + self.ADR + self.CID1 + self.CID2 + self.LENGTH + self.INFO
        #        print("command:", command)
        response_line = MapleLeafBeaver.snd_cmd(command, self.device, self.baudrate)
        #        print("Réponse:", response_line, len(response_line))
        Dict = self.decoder42(dtm, response_line)
        log.debug(f"get_values pack {pack}: {'OK' if Dict else 'failed'}")

        return Dict

    def get_system_parameters(self, pack):
        """Get system parameter, fixed point (47H) from pack number.
        pack: pack number, int from 0 to 15.
        """
        self.CID2 = "47"
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            return {"Error-": f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}."}
        pack = n
        self.ADR = f"{pack:02X}"
        dtm = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        command = self.VER + self.ADR + self.CID1 + self.CID2 + self.LENGTH + self.INFO
        #        print("command:", command)
        response_line = MapleLeafBeaver.snd_cmd(command, self.device, self.baudrate)
        #        print("Réponse:", response_line, len(response_line))
        Dict = self.decoder47(dtm, response_line)
        log.debug(f"get_system_parameters pack {pack}: {'OK' if Dict else 'failed'}")

        return Dict


    # ------------------------------------------------------------------
    # Topband protocol functions
    # ------------------------------------------------------------------

    @staticmethod
    def tb_checksum(frame: bytes) -> int:
        """Checksum of a Topband frame: 0x10000 minus the sum of the bytes
        from ADR to the last DATA byte (SOI excluded)."""
        return (0x10000 - sum(frame[1:])) & 0xFFFF

    @staticmethod
    def tb_frame(pack: int, cmd: int, data: bytes) -> bytes:
        """Build a complete Topband frame for pack number pack (int)."""
        frame = bytes([MapleLeafBeaver.TB_SOI, pack, cmd, len(data)]) + bytes(data)
        chk = MapleLeafBeaver.tb_checksum(frame)
        return frame + bytes([chk >> 8, chk & 0xFF, MapleLeafBeaver.TB_EOI])

    @staticmethod
    def tb_snd_cmd(pack, cmd, data, device, baudrate, timeout=0.5, quiet=False, retries=None):
        """Send a Topband frame and return the response payload (bytes after STATUS),
        or None on error. A missing, incomplete or corrupted response (bad checksum, wrong address
        or command) is retried `retries` times (default RETRIES); an error status from the BMS is not.
        quiet=True: no retry and missing response logged at DEBUG level only."""
        frame = MapleLeafBeaver.tb_frame(pack, cmd, data)
        tries = 1 + (0 if quiet else (MapleLeafBeaver.RETRIES if retries is None else retries))
        for attempt in range(1, tries + 1):
            log.debug(f"TX {device} {frame.hex(' ')}" + (f" (try {attempt}/{tries})" if attempt > 1 else ""))
            t0 = time.monotonic()
            try:
                with serial.serial_for_url(device, baudrate) as s:
                    s.timeout = timeout
                    s.write_timeout = timeout
                    s.reset_input_buffer()
                    s.reset_output_buffer()
                    s.write(frame)
                    # Header: SOI ADR CMD LEN, then LEN bytes, then CHK_H CHK_L EOI
                    head = s.read(4)
                    rsp = head + (s.read(head[3] + 3) if len(head) == 4 else b"")
            except Exception as e:
                log.error(f"Serial error on {device}: {e}")
                return None
            ms = (time.monotonic() - t0) * 1000
            if len(head) < 4:
                msg = f"No response after {ms:.0f} ms to {frame.hex(' ')}"
            elif len(rsp) < head[3] + 7:
                msg = f"Incomplete response after {ms:.0f} ms: {rsp.hex(' ')}"
            elif rsp[1] != pack or rsp[2] != cmd:
                msg = f"Response to another address/command (corrupted frame): {rsp.hex(' ')}"
            elif MapleLeafBeaver.tb_checksum(rsp[:-3]) != rsp[-3] * 256 + rsp[-2]:
                msg = f"Corrupted response (checksum): {rsp.hex(' ')}"
            else:
                log.debug(f"RX {len(rsp)} bytes in {ms:.0f} ms: {rsp.hex(' ')}")
                if attempt > 1:
                    log.info(f"Response received on try {attempt}/{tries} for {frame.hex(' ')}")
                return MapleLeafBeaver.tb_decode(rsp, pack, cmd)
            if quiet:
                log.debug(msg)
            elif attempt < tries:
                log.info(msg + ", sending again")
            else:
                log.warning(msg + (f" (after {tries} tries)" if tries > 1 else ""))
        return None

    @staticmethod
    def tb_decode(rsp, pack, cmd):
        """Validate a Topband response and return its payload (after STATUS)."""
        if (len(rsp) < 8 or rsp[0] != MapleLeafBeaver.TB_SOI or rsp[-1] != MapleLeafBeaver.TB_EOI
                or len(rsp) != rsp[3] + 7):
            log.error(f"Topband: malformed response {rsp.hex(' ')}")
            return None
        if rsp[1] != pack or rsp[2] != cmd:
            log.error(f"Topband: unexpected address/command in {rsp.hex(' ')}")
            return None
        chk = MapleLeafBeaver.tb_checksum(rsp[:-3])
        if chk != rsp[-3] * 256 + rsp[-2]:
            log.error(f"Topband: checksum error in {rsp.hex(' ')}")
            return None
        status = rsp[4]
        if status != 0:
            log.error(f"Topband: pack {pack} answered status 0x{status:02X} (refused) to command 0x{cmd:02X} {rsp.hex(' ')}")
            return None
        return rsp[5:-3]

    @staticmethod
    def tb_convert(raw, decoding):
        """Convert a raw 16 bit register value to engineering units."""
        if decoding == "div100":
            return raw / 100
        if decoding == "div2":
            return raw / 2
        if decoding == "div4":
            return raw / 4
        if decoding == "dK":
            return round((raw - 2731) / 10, 1)
        if decoding == "mul250":
            return raw * 250
        if decoding == "hex":
            return f"0x{raw:04X}"
        if decoding == "bytes":
            return f"{raw >> 8:02d}-{raw & 0xFF:02d}"
        return raw

    def tb_read_registers(self, pack, start, count):
        """Read count 16 bit registers from start (command 83H).
        Returns a list of int or None."""
        data = bytes([start >> 8, start & 0xFF, count >> 8, count & 0xFF])
        payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_GET_PARAM, data, self.device, self.baudrate)
        # payload: byte count, then the registers (big endian)
        if payload is None or payload[0] != count * 2 or len(payload) < 1 + count * 2:
            return None
        return [payload[1 + 2 * i] * 256 + payload[2 + 2 * i] for i in range(count)]

    def get_parameters(self, pack, block=16):
        """Get BMS parameters (protection thresholds, delays, balancing, heater, configuration)
        with the Topband command 83H. Replaces the unreliable Pylontech 47H.
        In a daisy chain only the master (address 0) answers for real: at addresses 1-4 it returns its own data.
        pack: pack number, int from 0 to 15.
        Registers are read in blocks of contiguous registers; a block that fails is
        retried one register at a time, as the vendor tool does.
        Returns a dict with timestamp added as first keyed item.
        """
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            return {"Error-": f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}."}
        pack = n
        BD = {}
        BD["dtm"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        BD["NPack"] = pack

        # Group the known registers in contiguous runs of at most `block` registers
        regs = sorted(self.TB_PARAMS)
        runs = []
        for r in regs:
            if runs and r == runs[-1][-1] + 1 and len(runs[-1]) < block:
                runs[-1].append(r)
            else:
                runs.append([r])

        t0 = time.monotonic()
        values = {}
        for run in runs:
            res = self.tb_read_registers(pack, run[0], len(run))
            if res is not None:
                values.update(zip(run, res))
            else:
                log.warning(f"Pack {pack}: block read of registers {run[0]}-{run[-1]} failed, reading one by one")
                for r in run:
                    one = self.tb_read_registers(pack, r, 1)
                    if one is not None:
                        values[r] = one[0]

        for r in regs:
            key, unit, decoding = self.TB_PARAMS[r]
            if r not in values or (unit and values[r] == 0xFFFF):
                BD[key] = None
            else:
                BD[key] = MapleLeafBeaver.tb_convert(values[r], decoding)
        missing = [r for r in regs if r not in values]
        if missing:
            log.error(f"Pack {pack}: {len(missing)} parameter registers could not be read: {missing}")
        log.debug(f"get_parameters pack {pack}: {len(values)}/{len(regs)} registers in {time.monotonic() - t0:.2f} s")
        return BD

    def get_device_info(self, pack):
        """Get identification strings (serial numbers, manufacturers, manufacture date)
        with the Topband command BDH.
        In a daisy chain only the master (address 0) answers for real: at addresses 1-4 it returns
        its own data. Connect to a pack alone (address 0) to read it.
        pack: pack number, int from 0 to 15.
        Returns a dict with timestamp added as first keyed item.
        """
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            return {"Error-": f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}."}
        pack = n
        BD = {}
        BD["dtm"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        BD["NPack"] = pack
        for key, (reg, length) in self.TB_INFO.items():
            data = bytes([reg >> 8, reg & 0xFF, length >> 8, length & 0xFF])
            payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_GET_BYTE, data, self.device, self.baudrate)
            # payload: byte count, then the ASCII bytes
            if payload is None:
                BD[key] = None
            else:
                BD[key] = payload[1:1 + payload[0]].decode("ascii", "replace").replace("\0", "").strip()
        log.debug(f"get_device_info pack {pack}: {sum(v is not None for v in BD.values()) - 2}/{len(self.TB_INFO)} fields")
        return BD

    @staticmethod
    def _crc8(poly, buf):
        b3 = 0
        for x in buf:
            b3 ^= x
            for _ in range(8):
                b3 = ((b3 << 1) ^ poly) & 0xFF if b3 & 0x80 else (b3 << 1) & 0xFF
        return b3

    @staticmethod
    def _crc16_swapped(buf):
        crc = 0xFFFF
        for x in buf:
            crc ^= x
            for _ in range(8):
                crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
        return (crc & 0xFF) * 256 + (crc >> 8)

    @staticmethod
    def unlock_answer(challenge):
        """Answer to the write-unlock challenge, as computed by the vendor tool (EnableWrite):
        the algorithm depends on the sum of the challenge bytes modulo 5."""
        k = sum(challenge) % 5
        if k == 0:
            return MapleLeafBeaver._crc8(0x31, challenge)
        if k == 1:
            return MapleLeafBeaver._crc8(0x07, challenge)
        if k == 2:
            return MapleLeafBeaver._crc8(0x5E, challenge)
        if k == 3:
            return MapleLeafBeaver._crc16_swapped(challenge)
        return (0x10000 - sum(challenge)) & 0xFF

    def unlock(self, pack):
        """Write unlock (Topband FFH): ask for a challenge, then send the answer. Returns True if accepted."""
        payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_UNLOCK, bytes([0x55]), self.device, self.baudrate)
        if payload is None:
            log.warning(f"unlock: pack {pack} did not answer the unlock challenge request")
            return False
        code = MapleLeafBeaver.unlock_answer(payload)
        log.debug(f"unlock: pack {pack} challenge {payload.hex(' ')} -> answer {code:04X}")
        ok = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_UNLOCK, bytes([0xAA, code >> 8, code & 0xFF]),
                                        self.device, self.baudrate) is not None
        log.info(f"unlock: pack {pack} {'unlocked' if ok else 'refused the answer'}")
        return ok

    def _read_field(self, pack, reg, length):
        check = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_GET_BYTE, bytes([reg >> 8, reg & 0xFF, length >> 8, length & 0xFF]),
                                           self.device, self.baudrate)
        return check[1:1 + check[0]].decode("ascii", "replace").replace("\0", "").strip() if check else None

    def set_device_info(self, pack, field, text, verify=True, unlock=None):
        """Write one identification field (Topband BCH), as the vendor tool does:
        DATA = register (2 bytes), length (2 bytes), byte count (1 byte), then the text padded with zeros.
        field: a key of TB_INFO (e.g. "PackSerialNumber"); text: printable ASCII, at most the field length.
        unlock: True = send the write unlock first; False = never; None (default) = only if the BMS
        does not answer the write. The field is read back afterwards, also when the write got no answer.
        Returns True if the field holds the new text. Nothing else than the TB_INFO fields can be written.
        """
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            log.error(f"set_device_info: wrong pack number {pack!r}")
            return False
        if field not in self.TB_INFO:
            log.error(f"set_device_info: unknown field {field!r}, expected one of {list(self.TB_INFO)}")
            return False
        reg, length = self.TB_INFO[field]
        if not isinstance(text, str) or not text or len(text) > length or \
                any(not (32 <= ord(ch) < 127) for ch in text):
            log.error(f"set_device_info: {field} must be 1 to {length} printable ASCII characters, got {text!r}")
            return False
        value = text.encode("ascii").ljust(length, b"\0")
        data = bytes([reg >> 8, reg & 0xFF, length >> 8, length & 0xFF, length]) + value
        log.info(f"set_device_info: pack {n} {field} (register {reg}, {length} bytes) <- {text!r}")

        def write():
            return MapleLeafBeaver.tb_snd_cmd(n, self.TB_SET_BYTE, data, self.device, self.baudrate, timeout=1.5)

        if unlock:
            self.unlock(n)
            time.sleep(0.2)
        acked = write() is not None
        if not acked:
            got = self._read_field(n, reg, length)
            if got == text.strip():
                log.warning(f"set_device_info: no acknowledgement, but pack {n} {field} now reads {got!r}")
                return True
            if unlock is None:
                log.info(f"set_device_info: pack {n} did not answer the write, trying with the write unlock")
                if self.unlock(n):
                    time.sleep(0.2)
                    acked = write() is not None
            if not acked:
                got = self._read_field(n, reg, length)
                if got == text.strip():
                    log.warning(f"set_device_info: no acknowledgement, but pack {n} {field} now reads {got!r}")
                    return True
                log.error(f"set_device_info: pack {n} did not accept the write of {field} (still reads {got!r})")
                return False
        if not verify:
            return True
        time.sleep(0.2)
        got = self._read_field(n, reg, length)
        if got != text.strip():
            log.error(f"set_device_info: read back {got!r} instead of {text!r} for pack {n} {field}")
            return False
        log.info(f"set_device_info: pack {n} {field} = {got!r} (checked)")
        return True

    # ------------------------------------------------------------------
    # Alarms and status (Pylontech 44H)
    # ------------------------------------------------------------------

    @staticmethod
    def decoder44(dtm, words):
        """Decode frame for command 44H: Get alarm info.
        INFO layout: pack, number of cells, one state byte per cell, number of temperatures,
        one state byte per temperature, 2 state bytes, number of status bytes, status bytes."""
        try:
            if words is None:
                return None
            info = bytes.fromhex(words[13:-5].decode())
            BD = {}
            BD["dtm"] = dtm
            BD["NPack"] = info[0]
            i = 1
            nbcell = info[i]; i += 1
            BD["NbCell"] = nbcell
            for c in range(nbcell):
                v = info[i]; i += 1
                BD["CellState" + str(c + 1)] = MapleLeafBeaver.CELL_STATE.get(v, f"0x{v:02X}")
            nbt = info[i]; i += 1
            BD["NbT"] = nbt
            for t in range(nbt):
                v = info[i]; i += 1
                BD["TempState" + str(t + 1)] = MapleLeafBeaver.TEMP_STATE.get(v, f"0x{v:02X}")
            # Two state bytes (Pylontech: charge current and pack voltage), kept raw
            BD["State1Raw"] = info[i]
            BD["State2Raw"] = info[i + 1]
            i += 2
            nbs = info[i]; i += 1
            status = info[i:i + nbs]
            BD["StatusRaw"] = status.hex(" ").upper()
            for cat, key in (("state", "Status"), ("alarm", "Alarms"), ("protection", "Protections"), ("fault", "Faults")):
                BD[key] = [text for (byte, bit), (c, text) in MapleLeafBeaver.STATUS_BITS.items()
                           if c == cat and byte < len(status) and status[byte] & (1 << bit)]
        except Exception as ex:
            log.error(f"Exception in decoder44: {ex}")
            log.error(f"words: {words}")
            BD = None
        return BD

    def get_alarms(self, pack):
        """Get alarm info (44H): state of each cell and temperature sensor, then the BMS status
        decoded in four lists: Status (MOSFETs, charging, heater...), Alarms, Protections and Faults.
        pack: pack number, int from 0 to 15.
        Returns a dict with timestamp added as first keyed item.
        """
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            return {"Error-": f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}."}
        pack = n
        dtm = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        # As the vendor tool does, the INFO byte carries the pack number
        command = self.VER + f"{pack:02X}" + self.CID1 + "44" + self.LENGTH + f"{pack:02X}"
        response_line = MapleLeafBeaver.snd_cmd(command, self.device, self.baudrate)
        Dict = self.decoder44(dtm, response_line)
        log.debug(f"get_alarms pack {pack}: {'OK' if Dict else 'failed'}")
        return Dict

    # ------------------------------------------------------------------
    # History (Topband 04H, 01H, 03H)
    # ------------------------------------------------------------------

    @staticmethod
    def decode_history_record(rec):
        """Decode one history record, format version 01 (payload of command 03H)."""
        def bcd(b):
            return f"{b:02X}"
        r = {}
        r["Record"] = rec[0] * 256 + rec[1]
        t = rec[2:8]
        try:
            ts = time.strptime("20" + "".join(bcd(b) for b in t), "%Y%m%d%H%M%S")
            r["Time"] = time.strftime("%Y-%m-%d %H:%M:%S", ts)
        except ValueError:
            r["Time"] = None  # Record without a valid date (the vendor tool shows 2019-10-01)
        code = rec[8]
        r["EventCode"] = code
        r["Event"] = MapleLeafBeaver.HISTORY_EVENT.get(code, f"Unknown event {code}")
        r["Current"] = int.from_bytes(rec[9:11], "big", signed=True) / 100
        r["PackVolt"] = (rec[11] * 256 + rec[12]) / 100
        r["RemCap"] = (rec[13] * 256 + rec[14]) / 100
        r["StatusRaw"] = rec[15:23].hex(" ").upper()
        for j, b in enumerate(rec[23:31]):
            # Signed °C; like the vendor tool, values below -53 are read as unsigned
            v = b - 256 if b > 127 else b
            r["T" + str(j + 1)] = b if v < -53 else v
        cells = []
        fcc = 0
        k = 31
        for c in range(16):
            hi, lo = rec[k], rec[k + 1]
            k += 2
            if c < 8:
                # The 2 upper bits of the first 8 cells carry the full capacity, base 4
                fcc = fcc * 4 + ((hi & 0xC0) >> 6)
                cells.append((hi & 0x0F) * 256 + lo)
            else:
                cells.append(hi * 256 + lo)
        r["TotCap"] = fcc / 100
        r["SOC"] = min(100, int(r["RemCap"] * 100 / r["TotCap"])) if r["TotCap"] else None
        for c, mv in enumerate(cells):
            r["VCell" + str(c + 1)] = mv
        r["VCellMax"] = max(cells)
        r["VCellMin"] = min(cells)
        r["VCellDiff"] = max(cells) - min(cells)
        return r

    def get_history(self, pack=0, count=None):
        """Get the history records (events and timed records) stored in the BMS, newest first.
        Only pack 0 answers these commands on a multi-pack bus: it is its own history,
        not the history of the whole bank.
        count: maximum number of records to read (default: all). At 9600 baud, each record
        takes about 0.35 s.
        Returns a list of dicts, or None if the pack does not answer.
        """
        n = MapleLeafBeaver.pack_number(pack)
        if n is None:
            log.error(f"Wrong pack number {pack!r}... Should be an int from 0 to {MapleLeafBeaver.NBPACK}.")
            return None
        pack = n
        payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_HIST_VERSION, bytes([1]), self.device, self.baudrate)
        if payload is None:
            log.error(f"Pack {pack}: no history (only pack 0 answers on a multi-pack bus)")
            return None
        version = f"{payload[0]:02X}"
        if version != "01":
            log.error(f"Pack {pack}: history format {version} not supported (only 01)")
            return None
        payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_HIST_COUNT, b"", self.device, self.baudrate)
        if payload is None or len(payload) < 2:
            log.error(f"Pack {pack}: cannot read the number of history records")
            return None
        total = payload[0] * 256 + payload[1]
        nb = total if count is None else min(count, total)
        log.info(f"get_history pack {pack}: {total} records, reading {nb}")
        records = []
        t0 = time.monotonic()
        for index in range(total, total - nb, -1):  # the vendor tool reads from the newest
            payload = MapleLeafBeaver.tb_snd_cmd(pack, self.TB_HIST_RECORD, bytes([index >> 8, index & 0xFF]),
                                                 self.device, self.baudrate)
            if payload is None or len(payload) < 63:
                log.warning(f"Pack {pack}: history record {index} could not be read")
                continue
            try:
                rec = MapleLeafBeaver.decode_history_record(payload)
            except Exception as ex:
                log.error(f"Pack {pack}: cannot decode history record {index}: {ex} ({payload.hex(' ')})")
                continue
            rec["Index"] = index
            records.append(rec)
        log.debug(f"get_history pack {pack}: {len(records)}/{nb} records in {time.monotonic() - t0:.1f} s")
        return records

    def scan_packs(self, first=0, last=None):
        """Find the packs present on the bus by sending the Pylontech 42H command to
        every address from first to last (default: 0 to NBPACK).
        Returns the list of pack numbers (int) that answered, e.g. [0, 1, 2, 3, 4].
        Each missing address costs one serial timeout (0.5 s)."""
        last = MapleLeafBeaver.NBPACK if last is None else last
        found = []
        for n in range(first, last + 1):
            command = self.VER + f"{n:02X}" + self.CID1 + "42" + self.LENGTH + self.INFO
            if MapleLeafBeaver.snd_cmd(command, self.device, self.baudrate, quiet=True) is not None:
                found.append(n)
        log.info(f"scan_packs: {len(found)} pack(s) found at {found} on {self.device}")
        return found


def main():
    """Demo: find the packs on the bus, then print for each pack the identification,
    the parameters (Topband protocol) and the live values (Pylontech 42H), one column per pack.

    Usage: python MapleLeafBeaver.py [--device /dev/ttyUSB0] [--debug] [--last 15] [--history N] [--history-pack P]
    Without --device, the USB-RS485 adapter is found by its iProduct name "USB2.0-Serial"
    (see: lsusb -v | grep iProduct).
    """

    import argparse
    from serial.tools import list_ports

    parser = argparse.ArgumentParser(description="Maple Leaf Beaver battery bank report")
    parser.add_argument("--device", help="serial device, e.g. /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=9600)
    parser.add_argument("--last", type=int, default=MapleLeafBeaver.NBPACK, help="highest pack address to scan")
    parser.add_argument("--history", type=int, default=0, metavar="N", help="also print the last N history records")
    parser.add_argument("--history-pack", type=int, default=0, metavar="P",
                        help="pack whose history is read (default 0). On a multi-pack bus only pack 0 answers;"
                             " to try another pack, connect the cable to that pack alone")
    parser.add_argument("--set-info", nargs=3, metavar=("PACK", "FIELD", "VALUE"),
                        help="write one identification field, e.g. --set-info 1 PackSerialNumber CCW20240605010175"
                             f" (fields: {', '.join(MapleLeafBeaver.TB_INFO)}). Stop any other program using the bus first.")
    parser.add_argument("--yes", action="store_true", help="with --set-info: do not ask for confirmation")
    parser.add_argument("--unlock", action="store_true", help="with --set-info: send the write unlock first")
    parser.add_argument("--debug", action="store_true", help="log every frame sent and received")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        format="%(asctime)s %(levelname)-7s %(module)s:%(lineno)d %(message)s",
    )

    # Get device name from Linux
    def get_USB_device(name):
        """ Function to return the assigned port name as etc/ttyUSBx by supplying
            your device's iProduct name. Can be found with command lsusb -v | grep iProduct.
            Note that the name can change when adding or removing USB devices from the computer.
        """
        lstports = list_ports.comports(include_links=True)
        for port in lstports:
            if name in port.description:
                return port.device
        log.error("No communication port found...")
        return "None"

    def print_table(rows, units=None, key_width=24, col_width=12):
        """Print a list of dicts side by side, one column per pack."""
        rows = [r if r else {} for r in rows]
        keys = []
        for r in rows:  # union of keys, in order of appearance
            keys += [k for k in r if k not in keys]
        values = [len(str(v)) for r in rows for v in r.values()]
        col_width = max([col_width] + [n + 2 for n in values])
        unit_col = units is not None
        header = f"{'Key':<{key_width}} " + (f"{'Unit':<6}" if unit_col else "")
        header += "".join(f"{'P' + str(r.get('NPack', '?')):<{col_width}}" for r in rows)
        print("\n" + header)
        print("=" * len(header))
        for k in keys:
            line = f"{k:<{key_width}} " + (f"{units.get(k, ''):<6}" if unit_col else "")
            line += "".join(f"{str(r.get(k, '-')):<{col_width}}" for r in rows)
            print(line)

    device = args.device or get_USB_device("USB2.0-Serial")
    p = MapleLeafBeaver(device, args.baudrate)

    # Write one identification field, then stop
    if args.set_info:
        pk, field, value = int(args.set_info[0]), args.set_info[1], args.set_info[2]
        before = p.get_device_info(pk)
        if "Error-" in before or field not in before:
            print(f"Cannot write: {before.get('Error-', f'unknown field {field}')}")
            raise SystemExit(1)
        print(f"Pack {pk} {field}: {before[field]!r} -> {value!r}")
        if not args.yes and input("Write it into the BMS? Type yes to confirm: ").strip().lower() != "yes":
            print("Cancelled, nothing written.")
            raise SystemExit(1)
        ok = p.set_device_info(pk, field, value, unlock=True if args.unlock else None)
        print("Written and checked." if ok else "FAILED: see the log above (run with --debug for the frames).")
        print(f"To restore the previous value: --set-info {pk} {field} '{before[field]}'")
        raise SystemExit(0 if ok else 1)

    packs = p.scan_packs(0, args.last)
    print(f"{len(packs)} pack(s) found on {device}: {', '.join(map(str, packs)) if packs else 'none'}")
    if not packs:
        raise SystemExit(1)

    # Identification (Topband BDH) and parameters (Topband 83H): in a daisy chain only the master
    # (address 0) really answers Topband commands; for addresses 1-4 it answers with its own data.
    # An isolated pack is address 0. So read them from pack 0 only.
    if 0 in packs:
        if len(packs) > 1:
            print("Identification and parameters: master pack 0 only (the other packs cannot be read in a chain)")
        print_table([p.get_device_info(0)], key_width=22, col_width=24)
        units = {k: u for k, u, d in MapleLeafBeaver.TB_PARAMS.values()}
        print_table([p.get_parameters(0)], units=units, key_width=50, col_width=11)

    # Live values (Pylontech 42H)
    print_table([p.get_values(a) for a in packs], key_width=10, col_width=21)

    # Status and alarms (Pylontech 44H): one line per pack
    print("\nStatus and alarms")
    print("=" * 17)
    for a in packs:
        d = p.get_alarms(a)
        if not d or "Error-" in d:
            print(f"P{a}: no answer")
            continue
        bad_cells = [f"{k[9:]}:{v}" for k, v in d.items() if k.startswith("CellState") and v != "normal"]
        bad_temps = [f"{k[9:]}:{v}" for k, v in d.items() if k.startswith("TempState") and v != "normal"]
        print(f"P{a}: status: {', '.join(d['Status']) or '-'}")
        for key in ("Alarms", "Protections", "Faults"):
            print(f"     {key.lower()}: {', '.join(d[key]) or 'none'}")
        print(f"     cells: {', '.join(bad_cells) or 'all normal'}; temperatures: {', '.join(bad_temps) or 'all normal'}")

    # History (Topband), optional because it is slow
    if args.history > 0:
        hp = args.history_pack
        if hp not in packs:
            print(f"\nNo history: pack {hp} not found on the bus")
        else:
            records = p.get_history(hp, args.history)
            if records is None:
                print(f"\nPack {hp} does not answer history requests")
                records = []
            print(f"\nHistory of pack {hp} (last {len(records)} records)")
            print(f"{'Time':<20} {'Event':<42} {'Volt':>6} {'Amp':>7} {'Ah':>6} {'SOC':>4} {'Max':>5} {'Min':>5} {'Diff':>5}")
            print("=" * 107)
            for r in records:
                print(f"{str(r['Time']):<20} {r['Event']:<42} {r['PackVolt']:>6.2f} {r['Current']:>7.2f} "
                      f"{r['RemCap']:>6.2f} {str(r['SOC']):>4} {r['VCellMax']:>5} {r['VCellMin']:>5} {r['VCellDiff']:>5}")


if __name__ == "__main__":
    main()
