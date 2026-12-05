# Offline tests of the Topband protocol functions, using frames captured
# from the real BMS by the vendor tool (no battery needed). Run: python test_topband.py
import sys, logging
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serial
from MapleLeafBeaver import MapleLeafBeaver as M
H=lambda s: bytes.fromhex(s)
# 1) Requests must match the vendor tool byte for byte (from Debug/2024-05-28.txt)
assert M.tb_frame(0,0x83,bytes([0,0xB5,0,1])) == H("EF 00 83 04 00 B5 00 01 FE C3 16")
assert M.tb_frame(0,0xBD,bytes([0,0xFA,0,0x14])) == H("EF 00 BD 04 00 FA 00 14 FE 31 16")
assert M.tb_frame(0,0xBD,bytes([1,0x12,0,0x20])) == H("EF 00 BD 04 01 12 00 20 FF 0C 16")
assert M.tb_frame(0,0xBD,bytes([1,0xD4,0,0x14])) == H("EF 00 BD 04 01 D4 00 14 FE 56 16")
print("requests identical to vendor tool: OK")
# 2) Responses captured from the real BMS
log=logging.getLogger("t")
R={"83:181":H("EF 00 83 04 00 02 00 FF FE 78 16"),
   "BD:274":H("EF 00 BD 22 00 20 4D 57 54 32 30 32 32 31 31 31 38 30 36 32 32 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 FB AE 16"),
   "BD:250":H("EF 00 BD 16 00 14 46 30 30 30 30 30 30 30 30 30 30 30 30 30 31 32 33 34 00 00 FB 99 16"),
   "BD:468":H("EF 00 BD 16 00 14 42 4D 53 34 35 30 30 30 39 39 32 32 30 30 30 30 53 5A 54 42 FA 65 16")}
class Fake:
    def __init__(s,*a,**k): s.buf=b""
    def __enter__(s): return s
    def __exit__(s,*a): pass
    def reset_input_buffer(s): pass
    def reset_output_buffer(s): pass
    def write(s,f):
        reg=f[4]*256+f[5]; key=f"{f[2]:02X}:{reg}"
        s.buf=R.get(key,b"")
        if not s.buf:  # synthesize a valid answer: count registers, value = register number
            n=f[6]*256+f[7]
            if f[2]==0x83: data=bytes([0,n*2])+b"".join((reg+i).to_bytes(2,'big') for i in range(n))
            else: data=bytes([0,n])+b"X"*n
            fr=bytes([0xEF,f[1],f[2],len(data)])+data; c=M.tb_checksum(fr); s.buf=fr+bytes([c>>8,c&255,0x16])
    def read(s,n): r,s.buf=s.buf[:n],s.buf[n:]; return r
    def read_until(s,t): i=s.buf.find(t); i=len(s.buf) if i<0 else i+len(t); r,s.buf=s.buf[:i],s.buf[i:]; return r
serial.serial_for_url=Fake
p=M("fake",9600)
assert p.tb_read_registers(0,181,1)==[0x00FF]
info=p.get_device_info(0); print(info)
assert info["PackSerialNumber"]=="MWT20221118 0622".replace(" ","") or info["PackSerialNumber"].startswith("MWT2022111806")
assert info["BmsManufacturer"]=="BMS450009922 0000SZTB".replace(" ","")
par=p.get_parameters(0)
print({k:par[k] for k in list(par)[:6]}, "... NtcConfigSensorMask:", par["NtcConfigSensorMask"], " CellChargeUnderTemperatureAlarm:", par["CellChargeUnderTemperatureAlarm"])
import itertools
for r,(k,u,d) in M.TB_PARAMS.items(): assert par[k]==M.tb_convert(r,d),(r,k)
assert len(par)==130; print("128 registers mapped correctly")
# 3) Corrupted checksum is rejected
bad=bytearray(R["83:181"]); bad[-2]^=1
assert M.tb_decode(bytes(bad),0,0x83) is None

# 4) Real block read from rasp02 (2026-12-03): registers 0..15 of pack 0
rsp=H("ef 00 83 22 00 20 0e 10 0d 48 0e 10 0d 7a 0e 42 0d 7a 00 06 16 44 15 e0 16 80 15 e0 00 02 0b 86 0c 80 0a 8c 0c 80 f8 2b 16")
pl=M.tb_decode(rsp,0,0x83); regs=[pl[1+2*i]*256+pl[2+2*i] for i in range(16)]
assert regs[0]==3600 and regs[1]==3400 and M.tb_convert(regs[9],"div100")==57.6 and M.tb_convert(regs[14],"raw")==2700
assert M.tb_convert(0x39F5,"hex")=="0x39F5" and M.tb_convert(0x1808,"bytes")=="24-08"
print("real BMS block decoded: OK")

# 5) Pack numbers: int is the standard, 2 digit hex str still accepted
assert M.pack_number(4)==4 and M.pack_number("0F")==15 and M.pack_number(16) is None
assert M.pack_number("4") is None and M.pack_number(True) is None and M.pack_number(None) is None
assert p.get_device_info("01")["NPack"]==1 and "Error-" in p.get_parameters(16)
print("pack numbers: OK")

# 6) Alarms (44H), real frame from pack 1 (2026-12-04): CHG and DSG MOSFET on, discharging
w=b"~21014600204A01100000000000000000000000000000000007000000000000000000080006400000000000EFA0\r"
a=M.decoder44("x",w)
assert a["NPack"]==1 and a["NbCell"]==16 and a["NbT"]==7 and a["CellState16"]=="normal"
assert a["Status"]==["Charge MOSFET on","Discharge MOSFET on","Discharging"] and a["Alarms"]==[] and a["Faults"]==[]
print("alarms 44H: OK")

# 7) History record (format 01), real frame from pack 0 (2026-12-04), first line of the vendor tool screen
fr=H("EF 00 03 81 00 00 7E 26 10 19 13 24 29 1F FF C2 16 38 27 10 00 04 48 00 00 00 00 00 12 12 13 13 2B 1E 15 2B "
     "0D E6 8D E3 4D E5 CD E5 0D E3 4D E6 0D E3 0D E4 0D E5 0D EB 0D EB 0D EB 0D EB 0D CE 0D EB 0D EC" + " 00"*65)
fr=fr[:-0] if False else fr
body=fr[:4+fr[3]]; c=M.tb_checksum(body); fr=body+bytes([c>>8,c&255,0x16])
r=M.decode_history_record(M.tb_decode(fr,0,3))
assert r["Time"]=="2026-10-19 13:24:29" and r["Event"]=="Pack overvoltage protection recovery"
assert (r["PackVolt"],r["Current"],r["RemCap"],r["TotCap"],r["SOC"])==(56.88,-0.62,100.0,100.0,100)
assert (r["VCellMax"],r["VCellMin"],r["VCellDiff"])==(3564,3534,30)
print("history record: OK")

# 8) Retry: the first frame gets no response, the second one does
class Drop(Fake):
    sent = 0
    def write(s, f):
        Drop.sent += 1
        Fake.write(s, f)
        if Drop.sent == 1: s.buf = b""
serial.serial_for_url = Drop
assert p.tb_read_registers(0, 181, 1) == [0x00FF] and Drop.sent == 2
Drop.sent = 0
assert M.snd_cmd("2100464 2E00200".replace(" ",""), "fake", 9600, quiet=True) is None and Drop.sent == 1  # no retry in scans
serial.serial_for_url = Fake
print("retry: OK")

# 9) Corrupted frames are retried: answer to another command, then bad checksum
class Corrupt(Fake):
    sent = 0
    def write(s, f):
        Corrupt.sent += 1
        Fake.write(s, f)
        if Corrupt.sent == 1:
            s.buf = H("ef 00 02 01 02 ff fb 16")          # seen on rasp02: a bit flip turned 03 into 02
        elif Corrupt.sent == 3:
            b = bytearray(s.buf); b[-2] ^= 1; s.buf = bytes(b)  # bad checksum
serial.serial_for_url = Corrupt
assert p.tb_read_registers(0, 181, 1) == [0x00FF] and Corrupt.sent == 2
assert p.tb_read_registers(0, 181, 1) == [0x00FF] and Corrupt.sent == 4
# Pylontech: return code 2 (BMS saw a corrupted frame) is retried, return code 4 is not
def py(rc):
    body = "210046" + rc + "0000"
    return ("~" + body + M.checksum(body) + "\r").encode()
class PyBus(Fake):
    seq = []
    def write(s, f): s.buf = PyBus.seq.pop(0)
serial.serial_for_url = PyBus
PyBus.seq = [py("02"), py("00")]
assert M.snd_cmd("21004642E00200", "fake", 9600) is not None and PyBus.seq == []
PyBus.seq = [py("04"), py("00")]
assert M.snd_cmd("21004642E00200", "fake", 9600) is None and len(PyBus.seq) == 1
serial.serial_for_url = Fake
print("corrupted frames: OK")

# 10) Writing an identification field (Topband BCH), with read-back check
class Mem(Fake):
    store = {}
    frames = []
    def write(s, f):
        f = bytes(f); Mem.frames.append(f)
        adr, cmd = f[1], f[2]
        if cmd == 0xBC:
            reg, n = f[4] * 256 + f[5], f[8]
            Mem.store[(adr, reg)] = f[9:9 + n]
            data = bytes([0])
        elif cmd == 0xBD:
            reg, n = f[4] * 256 + f[5], f[6] * 256 + f[7]
            data = bytes([0, n]) + Mem.store.get((adr, reg), b"510189420183".ljust(n, b"\0"))[:n]
        else:
            Fake.write(s, f); return
        fr = bytes([0xEF, adr, cmd, len(data)]) + data; c = M.tb_checksum(fr); s.buf = fr + bytes([c >> 8, c & 255, 0x16])
serial.serial_for_url = Mem
assert p.set_device_info(1, "PackSerialNumber", "CCW20240605010175")
w = Mem.frames[0]
assert w[:9] == H("EF 01 BC 25 01 12 00 20 20") and w[9:26] == b"CCW20240605010175" and w[26:41] == bytes(15) and len(w) == 44
assert p.get_device_info(1)["PackSerialNumber"] == "CCW20240605010175"
assert not p.set_device_info(1, "Bogus", "x") and not p.set_device_info(1, "PackSerialNumber", "x" * 33)
assert not p.set_device_info(1, "ManufactureDate", "2024-07-02") and not p.set_device_info(1, "PackSerialNumber", "é")
assert not p.set_device_info(16, "PackSerialNumber", "A")
serial.serial_for_url = Fake
print("set_device_info: OK")

# 11) Write refused (no answer) until the write unlock has been done
class Locked(Mem):
    unlocked = False
    def write(s, f):
        f = bytes(f); Mem.frames.append(f)
        if f[2] == 0xFF:
            if f[4] == 0x55:
                data = bytes([0, 1, 2, 3, 4])                   # challenge 01 02 03 04
            else:
                Locked.unlocked = f[5:7] == bytes([0, M.unlock_answer(bytes([1, 2, 3, 4]))])
                data = bytes([0 if Locked.unlocked else 1])
            fr = bytes([0xEF, f[1], 0xFF, len(data)]) + data; c = M.tb_checksum(fr); s.buf = fr + bytes([c >> 8, c & 255, 0x16])
        elif f[2] == 0xBC and not Locked.unlocked:
            s.buf = b""                                          # ignored while locked
        else:
            Mem.write(s, f)
serial.serial_for_url = Locked
Mem.store.clear(); Mem.frames.clear()
assert p.set_device_info(1, "PackSerialNumber", "CCW20240605010175") and Locked.unlocked
assert M.unlock_answer(bytes([1, 2, 3, 4])) == M._crc8(0x31, bytes([1, 2, 3, 4])) and M.unlock_answer(bytes([2, 2])) == 0xFC
serial.serial_for_url = Fake
print("unlock: OK")
print("ALL TESTS PASSED")
