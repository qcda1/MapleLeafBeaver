import serial
import time
import logging

class MapleLeafBeaver:
    """
    Module to get operational data from Maple Leaf Beaver 48VDC/100Ah LiFePO4 battery pack.
    The protocol is a subset of Pylontech protocol using RS485 as the physical communication layer.

    Example usage:
    from MapleLeafBeaver import MapleLeafBeaver
    p = MapleLeafBeaver() # Default is MapleLeafBeaver("/dev/ttyUSB2", 9600)
    p.get_values("00")
    p.get_system_parameters("00")

    The battery's BMS use a subset of Pylontech communication protocol on RS485. Functions defined
    in this modules simplify the data acquisition and provide results in the form of Python dict with
    a timestamp value as the first item of the dict.
    The user can then display and/or save the data in database for display, monitoring, archiving and analysis.

    The supported commands are the following:
    - Function: get_values(pack) get cell values and overall battery values
    - Function: get_system_parameters(pack) get battery parameters (Pylontech 47H, unreliable on this BMS)

    The BMS (made by Shenzhen Topband) also speaks a second, binary protocol used by the
    vendor tool for everything except live values. Supported Topband commands:
    - Function: get_parameters(pack) get the 128 protection/configuration parameters (Topband 83H).
      This is the reliable replacement for get_system_parameters().
    - Function: get_device_info(pack) get serial numbers, manufacturers and manufacture date (Topband BDH)
    
    """

    class Logg:
        """Created class logg because I couldn't get log to be defined and accessible in the methods
        such as snd_cmd() and decode42()... Error was saying log was not defined or self.log was
        not defined, etc. Unfortunately, even if the addition of this class fixes the use of logging
        in the methods, it reports the line number of the following error() method instead of the
        line of origin where the error occured..."""

        def __init__(self, name="MapleLeafBeaver", level=logging.ERROR):
            self.logger = logging.getLogger(name)
            self.logger.setLevel(level)

            # Configuration du handler
            handler = logging.StreamHandler()
            formatter = logging.Formatter("%(asctime)s - %(levelname)-5s %(module)s:%(lineno)s %(message)s")
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)

        def error(self, message, stack_info=True):
            self.logger.error(message)

        def info(self, message):
            self.logger.info(message)

        def debug(self, message):
            self.logger.debug(message)

        def warning(self, message):
            self.logger.warning(message)

    # Communication protocol frame fields details
    SOI = "~"  # Start Of Information
    VER = "21"  # Version du protocol
    ADR = "00"  # Numéro du pack
    CID1 = "46"  # MapleLeafBeaver Data
    CID2 = "42"  # Commande exemple: "42H = Get analog value, fixed point"
    LENGTH = "E002"  # LENGTH
    INFO = "00"  # INFO
    CHECKSUM = "FD31"
    EOI = "\r"  # End Of Information

    NBPACK = 3  # Number of packs in the battery bank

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

    def __init__(self, device="/dev/ttyUSB2", baudrate=9600):
        """
        Initialisation MapleLeafBeaver instance.

        :param device: Serial port device name (for exemple, '/dev/ttyUSB2'). Default value: "/dev/ttyUSB2"
        :param baudrate: Transmission speed in baud (for exemple, 9600). Default value: 9600
        """
        self.device = device  # Enregistrer le port série comme variable d'instance
        self.baudrate = baudrate  # Enregistrer le baudrate comme variable d'instance
        self.log = MapleLeafBeaver.Logg()

    @staticmethod
    def chkpack(pack):
        try:
            if int(pack) < 0 or int(pack) > MapleLeafBeaver.NBPACK:
                return False
        except:
            return False
        return True

    @staticmethod
    def snd_cmd(command, device, baudrate, log):
        ''' Send communication frame to BMS via RS485 interface and comm link.'''
        #        print(f"device: {device}, baudrate: {baudrate}")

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
        #    print("--sndcmd------------------------------------------------------------")
        #    print("command=", command)
        full_command = bytearray(command, "ascii")
        #    print("full_command=", full_command)
        #    print("full_command(Hex)=", full_command.hex())
        log.debug(f"full_command={full_command}")
        log.debug(f"full_command(Hex)={full_command.hex()}")
        #    print("--------------------------------------------------------------------")
        try:
            with serial.serial_for_url(device, baudrate) as s:
                # print("Executing command via serialio...")
                s.timeout = 0.1
                s.write_timeout = 0.1
                s.flushInput()
                s.flushOutput()
                s.write(full_command)
                time.sleep(0.1)  # give serial port time to receive the data
                response_line = s.read_until(b"\r\n")
#                print("serial response is: %s", response_line.hex(':', 1), type(response_line), len(response_line), "\n")
                if int(response_line[7:9]) != 0:
                    log.error(f"Return code is not 0 in response_line... Error = {int(response_line[7:9])} and reason: {desc[int(response_line[7:9])]}")
                    return None
                return response_line
        except Exception as e:
            log.error(f"Serial read error: {e}")
            log.error(f"Command execution failed: {full_command}")
            return None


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
    def decoder42(dtm, words, log):
        """Decode frame for command 42H: Get analog value, fixed point
        as per Pylontech communication protocol.
        Returns a dict with timestamp added as first keyed item."""
        try:
            c = 0
            t = 0
            temp = 0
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
            #print(words)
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
        Pack number is a str from '00' to '32'.
        """
        self.CID2 = "42"
        if MapleLeafBeaver.chkpack(pack):
            self.ADR = pack
        else:
            return {"Error-": 'Wrong pack number... Should be "00" to "03".'}
        dtm = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        command = self.VER + self.ADR + self.CID1 + self.CID2 + self.LENGTH + self.INFO
        #        print("command:", command)
        response_line = MapleLeafBeaver.snd_cmd(
            command, self.device, self.baudrate, self.log
        )
        #        print("Réponse:", response_line, len(response_line))
        Dict = self.decoder42(dtm, response_line, self.log)

        return Dict

    def get_system_parameters(self, pack):
        """Get system parameter, fixed point (47H) from pack number.
        Pack number is a str from '00' to '03'.
        """
        self.CID2 = "47"
        if MapleLeafBeaver.chkpack(pack):
            self.ADR = pack
        else:
            return {"Error-": 'Wrong pack number... Should be "00" to "03".'}
        dtm = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        command = self.VER + self.ADR + self.CID1 + self.CID2 + self.LENGTH + self.INFO
        #        print("command:", command)
        response_line = MapleLeafBeaver.snd_cmd(
            command, self.device, self.baudrate, self.log
        )
        #        print("Réponse:", response_line, len(response_line))
        Dict = self.decoder47(dtm, response_line)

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
    def tb_frame(addr: int, cmd: int, data: bytes) -> bytes:
        """Build a complete Topband frame."""
        frame = bytes([MapleLeafBeaver.TB_SOI, addr, cmd, len(data)]) + bytes(data)
        chk = MapleLeafBeaver.tb_checksum(frame)
        return frame + bytes([chk >> 8, chk & 0xFF, MapleLeafBeaver.TB_EOI])

    @staticmethod
    def tb_snd_cmd(addr, cmd, data, device, baudrate, log, timeout=0.5):
        """Send a Topband frame and return the response payload (bytes after STATUS),
        or None on error."""
        frame = MapleLeafBeaver.tb_frame(addr, cmd, data)
        log.debug(f"tb_frame(Hex)={frame.hex(' ')}")
        try:
            with serial.serial_for_url(device, baudrate) as s:
                s.timeout = timeout
                s.write_timeout = timeout
                s.reset_input_buffer()
                s.reset_output_buffer()
                s.write(frame)
                # Header: SOI ADR CMD LEN, then LEN bytes, then CHK_H CHK_L EOI
                head = s.read(4)
                if len(head) < 4:
                    log.error(f"Topband: no response to {frame.hex(' ')}")
                    return None
                rest = s.read(head[3] + 3)
                rsp = head + rest
                log.debug(f"tb_response(Hex)={rsp.hex(' ')}")
        except Exception as e:
            log.error(f"Serial read error: {e}")
            return None
        return MapleLeafBeaver.tb_decode(rsp, addr, cmd, log)

    @staticmethod
    def tb_decode(rsp, addr, cmd, log):
        """Validate a Topband response and return its payload (after STATUS)."""
        if (len(rsp) < 8 or rsp[0] != MapleLeafBeaver.TB_SOI or rsp[-1] != MapleLeafBeaver.TB_EOI
                or len(rsp) != rsp[3] + 7):
            log.error(f"Topband: malformed response {rsp.hex(' ')}")
            return None
        if rsp[1] != addr or rsp[2] != cmd:
            log.error(f"Topband: unexpected address/command in {rsp.hex(' ')}")
            return None
        chk = MapleLeafBeaver.tb_checksum(rsp[:-3])
        if chk != rsp[-3] * 256 + rsp[-2]:
            log.error(f"Topband: checksum error in {rsp.hex(' ')}")
            return None
        status = rsp[4]
        if status != 0:
            log.error(f"Topband: status 0x{status:02X} for command 0x{cmd:02X}")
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

    def tb_read_registers(self, addr, start, count):
        """Read count 16 bit registers from start (command 83H).
        Returns a list of int or None."""
        data = bytes([start >> 8, start & 0xFF, count >> 8, count & 0xFF])
        payload = MapleLeafBeaver.tb_snd_cmd(addr, self.TB_GET_PARAM, data, self.device, self.baudrate, self.log)
        # payload: byte count, then the registers (big endian)
        if payload is None or payload[0] != count * 2 or len(payload) < 1 + count * 2:
            return None
        return [payload[1 + 2 * i] * 256 + payload[2 + 2 * i] for i in range(count)]

    def get_parameters(self, pack, block=16):
        """Get BMS parameters (protection thresholds, delays, balancing, heater, configuration)
        with the Topband command 83H. Replaces the unreliable Pylontech 47H.
        Pack number is a str from '00' to '03'.
        Registers are read in blocks of contiguous registers; a block that fails is
        retried one register at a time, as the vendor tool does.
        Returns a dict with timestamp added as first keyed item.
        """
        if not MapleLeafBeaver.chkpack(pack):
            return {"Error-": 'Wrong pack number... Should be "00" to "03".'}
        addr = int(pack, 16)
        BD = {}
        BD["dtm"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        BD["NPack"] = addr

        # Group the known registers in contiguous runs of at most `block` registers
        regs = sorted(self.TB_PARAMS)
        runs = []
        for r in regs:
            if runs and r == runs[-1][-1] + 1 and len(runs[-1]) < block:
                runs[-1].append(r)
            else:
                runs.append([r])

        values = {}
        for run in runs:
            res = self.tb_read_registers(addr, run[0], len(run))
            if res is not None:
                values.update(zip(run, res))
            else:
                for r in run:
                    one = self.tb_read_registers(addr, r, 1)
                    if one is not None:
                        values[r] = one[0]

        for r in regs:
            key, unit, decoding = self.TB_PARAMS[r]
            if r not in values or (unit and values[r] == 0xFFFF):
                BD[key] = None
            else:
                BD[key] = MapleLeafBeaver.tb_convert(values[r], decoding)
        return BD

    def get_device_info(self, pack):
        """Get identification strings (serial numbers, manufacturers, manufacture date)
        with the Topband command BDH.
        Pack number is a str from '00' to '03'.
        Returns a dict with timestamp added as first keyed item.
        """
        if not MapleLeafBeaver.chkpack(pack):
            return {"Error-": 'Wrong pack number... Should be "00" to "03".'}
        addr = int(pack, 16)
        BD = {}
        BD["dtm"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        BD["NPack"] = addr
        for key, (reg, length) in self.TB_INFO.items():
            data = bytes([reg >> 8, reg & 0xFF, length >> 8, length & 0xFF])
            payload = MapleLeafBeaver.tb_snd_cmd(addr, self.TB_GET_BYTE, data, self.device, self.baudrate, self.log)
            # payload: byte count, then the ASCII bytes
            if payload is None:
                BD[key] = None
            else:
                BD[key] = payload[1:1 + payload[0]].decode("ascii", "replace").replace("\0", "").strip()
        return BD


if __name__ == "__main__":
    """ATTENTION: This main section takes for granted the following:
    1- This program support a battery bank of four batteries.
    2- The USB RS485 interface has a iProduct name "USB2.0-Serial". You can
       use the function with the default interface name of /dev/ttyUSB2 if
       your computer's interface is named as such.

    A future version of this module will auto-detect the number of packs
    to process.
    """


    from serial.tools import list_ports
    import pprint

    logging.basicConfig(
        level=logging.WARNING,
    )
    log = logging.getLogger("MapleLeafBeaver")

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


    p = MapleLeafBeaver(get_USB_device("USB2.0-Serial"), 9600)
    # print(p.get_protocol_version())
    # print(p.get_manufacturer_info())
    #pprint.pp(p.get_system_parameters("00"))
    #pprint.pp(p.get_system_parameters("01"))
    #pprint.pp(p.get_system_parameters("02"))
    #pprint.pp(p.get_system_parameters("03"))
    # print(p.get_management_info())
    # print(p.get_module_serial_number())
    # print(p.get_values())
    #pprint.pp(p.get_values("00"))
    #pprint.pp(p.get_values("01"))
    #pprint.pp(p.get_values("02"))
    #pprint.pp(p.get_values("03"))

    # Print get_system_parameters() output in four columns
    p0 = p.get_system_parameters("00")
    p1 = p.get_system_parameters("01")
    p2 = p.get_system_parameters("02")
    p3 = p.get_system_parameters("03")
    # Keys to print
    keys = p0.keys()
    # Header
    print(f"\n\n{'Key':<30} {'P0':<25} {'P1':<25} {'P2':<25} {'P3':<25}")
    print("=" * 128)
    # Affichage des valeurs alignées en colonnes
    for key in keys:        
        print(f"{key:<30} {p0[key]:<25} {p1[key]:<25} {p2[key]:<25} {p3[key]:<25}")

    # Print get_device_info() output in four columns (Topband protocol)
    packs = [p.get_device_info(f"{n:02d}") for n in range(4)]
    print(f"\n\n{'Key':<22} {'P0':<26} {'P1':<26} {'P2':<26} {'P3':<26}")
    print("=" * 130)
    for key in packs[0].keys():
        print(f"{key:<22} " + " ".join(f"{str(d.get(key)):<26}" for d in packs))

    # Print get_parameters() output in four columns (Topband protocol)
    packs = [p.get_parameters(f"{n:02d}") for n in range(4)]
    print(f"\n\n{'Key':<52} {'Unit':<5} {'P0':<10} {'P1':<10} {'P2':<10} {'P3':<10}")
    print("=" * 100)
    units = {k: u for k, u, d in MapleLeafBeaver.TB_PARAMS.values()}
    for key in packs[0].keys():
        print(f"{key:<52} {units.get(key, ''):<5} " + " ".join(f"{str(d.get(key)):<10}" for d in packs))

    # Print get_values() output in four columns
    p0 = p.get_values("00")
    p1 = p.get_values("01")
    p2 = p.get_values("02")
    p3 = p.get_values("03")
    # Keys to print
    keys = p0.keys()
    # Header
    print(f"\n\n{'Key':<10} {'P0':<20} {'P1':<20} {'P2':<20} {'P3':<20}")
    print("=" * 93)
    # Affichage des valeurs alignées en colonnes
    for key in keys:
        print(f"{key:<10} {p0[key]:<20} {p1[key]:<20} {p2[key]:<20} {p3[key]:<20}")

