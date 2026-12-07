# MapleLeafBeaver
## Maple Leaf Beaver 48VDC 100Ah LiFePO4 battery data acquisition module

<img width="709" alt="Capture d’écran, le 2025-01-26 à 16 17 07" src="https://github.com/user-attachments/assets/d4dba9e6-7269-456e-a4b6-d3098938aa78" />

The following module is meant to allow a Python programmer to acquire operating data from the battery's BMS for monitoring and archiving/reporting requirements. It is simple to use and provide inquiry functions that return battery operation parameters in the form of a Python dictionary (dict).

The communication protocol used at the network layer is RS485. This module was developed on a Raspberry Pi4 using a USB to RS485 converter such as:

<img width="150" alt="USB-RS485" src="https://github.com/user-attachments/assets/700b02ee-b9ce-4ee4-8112-9c86c05fcfe0" />
<img width="150" alt="WaveShare1" src="https://github.com/user-attachments/assets/07b59fe4-521b-4cc6-9f26-51c1745c5972" />


## Installation

As a package (gives the `MapleLeafBeaver` module and the `mapleleafbeaver` command):

```
pip install "MapleLeafBeaver @ git+https://github.com/qcda1/MapleLeafBeaver@v2.0.0"
mapleleafbeaver --help          # same as: python -m MapleLeafBeaver --help
```

Or copy `MapleLeafBeaver.py` next to your program (only `pyserial` is needed).

## BMS protocol
With the use of the battery monitoring software provided by Maple Leaf and Wireshark USB communication sniffer program, I was able to determine that the BMS uses a subset of Pylontech RS485 protocol to expose operating data to an external program. This is valid for a certain amount of the available information. 

Additional reverse engineering of the vendor tool (BMS_TOOL V3.36) showed that the BMS, made by
Shenzhen Topband, speaks **two** protocols on the same RS485 (or CAN) link:

- the Pylontech/YD1363 ASCII protocol, used by the vendor tool only for live values (42H), alarms (44H),
  clock (4DH/4EH) and manufacturer info (51H);
- a binary Topband protocol for everything else.

Topband frame: `EF ADR CMD LEN DATA CHK_H CHK_L 16`, with `CHK = 0x10000 - sum(ADR..DATA)`.
The response carries a status byte (00 = OK) before its data.

**In a daisy chain (Link IN/OUT), only the master (address 0) really answers the Topband commands.**
It answers reads sent to addresses 1-4 (identification, parameters, history) with its own data, and
writes to those addresses get no answer. The Pylontech values and alarms (42H/44H) are truly per pack.
A pack connected alone is address 0: to read or write a slave pack's identification, connect to it alone
and use pack 0, e.g. `MapleLeafBeaver.py --last 0 --set-info 0 PackSerialNumber CCW20240605010171`.

## Available functions:

Pack number is an int from 0 to 15.

- `get_device_info(pack)`: Get identification strings (serial numbers, manufacturers, manufacture date)
   with the Topband command BDH. Returns a dict with timestamp added as first keyed item.

- `get_parameters(pack, block=16)`: Get BMS parameters (protection thresholds, delays, balancing, heater, 
   configuration) with the Topband command 83H. Replaces the unreliable Pylontech 47H. Registers are read 
   in blocks of contiguous registers; a block that fails is retried one register at a time, as the vendor 
   tool does. Returns a dict with timestamp added as first keyed item.

- `get_system_parameters(pack)`: Get system parameter, fixed point (47H) from pack number.
   
- `get_values(pack)`: Get analog value, fixed point (42H) from pack number.

- `scan_packs(first=0, last=None)`: Find the packs present on the bus by sending the Pylontech 42H 
   command to every address from first to last (default: 0 to NBPACK). Returns the list of addresses that
   answered, as 2 digit hex str ("00", "01"...). Each missing address costs one serial timeout (0.5 s).

- `tb_read_registers(pack, start, count)`: Read count frompack 16 bit registers from start 
   (Topband protocol command 83H). Returns a list of int or None.

The register map (`TB_PARAMS`) comes from the vendor tool and was validated on a bank of four packs
(2026-12-03). Delays marked `ms` are in milliseconds; 0xFFFF on a measured value means "not set" (None);
configuration registers are returned as hex bit masks. Only read commands are implemented: nothing is ever written to the BMS.


### Running the module as a program

    python MapleLeafBeaver.py [--device /dev/ttyUSB0] [--last 15] [--debug]

It scans pack addresses 00 to 0F (or up to `--last`), then prints identification, parameters and live
values with one column per pack found. `--debug` logs every frame sent and received.

In your program, simply import the module and use its functions to acquire battery data. Function usage is documented in the code.

Run and look at the sample.py program for a minimal usage example (Uses pprint). Logging level is set to DEBUG to show additional
information on the transmission protocol.

sample.py

    from MapleLeafBeaver import MapleLeafBeaver
    import logging
    from pprint import pp

    logging.basicConfig(level=logging.DEBUG)
    log = logging.getLogger("Sample")

    p = MapleLeafBeaver("/dev/ttyUSB2", 9600)

    pp(p.get_system_parameters(0))

    pp(p.get_values(0))


#### Example of running MapleLeafBeaver.py as is from the command line and on a battery bank of five packs:

```text
~/MapleLeafBeaver $ python MapleLeafBeaver.py
5 pack(s) found on /dev/ttyUSB2: 0, 1, 2, 3, 4

Key                    P0                      P1                      P2                      P3                      P4                      
===============================================================================================================================================
dtm                    2026-12-04 19:11:12     2026-12-04 19:11:12     2026-12-04 19:11:13     2026-12-04 19:11:13     2026-12-04 19:11:13     
NPack                  0                       1                       2                       3                       4                       
BmsSerialNumber        50997558 2405020159     50997558 2405020159     50997558 2405020159     50997558 2405020159     50997558 2405020159     
PackSerialNumber       510189420183            510189420183            510189420183            510189420183            510189420183            
ManufactureDate        20240702                20240702                20240702                20240702                20240702                
BmsManufacturer        BMS4500099220000SZTB    BMS4500099220000SZTB    BMS4500099220000SZTB    BMS4500099220000SZTB    BMS4500099220000SZTB    
BatteryManufacturer    LithiumSEBMS   0000     LithiumSEBMS   0000     LithiumSEBMS   0000     LithiumSEBMS   0000     LithiumSEBMS   0000     

Key                                                Unit  P0                   P1                   P2                   P3                   P4                   
==================================================================================================================================================================
dtm                                                      2026-12-04 19:11:14  2026-12-04 19:11:15  2026-12-04 19:11:15  2026-12-04 19:11:16  2026-12-04 19:11:17  
NPack                                                    0                    1                    2                    3                    4                    
BatteryEqualizationBoostChargeVoltage              mV    3600                 3600                 3600                 3600                 3600                 
BatteryFloatChargeVoltage                          mV    3400                 3400                 3400                 3400                 3400                 
CellOvervoltageAlarm                               mV    3600                 3600                 3600                 3600                 3600                 
CellOvervoltageAlarmRecovery                       mV    3450                 3450                 3450                 3450                 3450                 
CellOvervoltageProtection                          mV    3650                 3650                 3650                 3650                 3650                 
CellOvervoltageProtectionRecovery                  mV    3450                 3450                 3450                 3450                 3450                 
CellOvervoltageProtectionDelay                     s     3.0                  3.0                  3.0                  3.0                  3.0                  
PackOvervoltageAlarm                               V     57.0                 57.0                 57.0                 57.0                 57.0                 
PackOvervoltageAlarmRecovery                       V     56.0                 56.0                 56.0                 56.0                 56.0                 
PackOvervoltageProtection                          V     57.6                 57.6                 57.6                 57.6                 57.6                 
PackOvervoltageProtectionRecovery                  V     56.0                 56.0                 56.0                 56.0                 56.0                 
PackOvervoltageProtectionDelay                     s     1.0                  1.0                  1.0                  1.0                  1.0                  
CellUndervoltageAlarm                              mV    2950                 2950                 2950                 2950                 2950                 
CellUndervoltageAlarmRecovery                      mV    3200                 3200                 3200                 3200                 3200                 
CellUndervoltageProtection                         mV    2700                 2700                 2700                 2700                 2700                 
CellUndervoltageProtectionRecovery                 mV    3200                 3200                 3200                 3200                 3200                 
CellUndervoltageProtectionDelay                    s     3.0                  3.0                  3.0                  3.0                  3.0                  
PackUndervoltageAlarm                              V     49.0                 49.0                 49.0                 49.0                 49.0                 
PackUndervoltageAlarmRecovery                      V     51.2                 51.2                 51.2                 51.2                 51.2                 
PackUndervoltageProtection                         V     44.8                 44.8                 44.8                 44.8                 44.8                 
PackUndervoltageProtectionRecovery                 V     51.2                 51.2                 51.2                 51.2                 51.2                 
PackUndervoltageProtectionDelay                    s     1.0                  1.0                  1.0                  1.0                  1.0                  
ChargeOvercurrentAlarm                             A     110.0                110.0                110.0                110.0                110.0                
ChargeOvercurrentAlarmRecovery                     A     110.0                110.0                110.0                110.0                110.0                
ChargeOvercurrentProtection1                       A     120.0                120.0                120.0                120.0                120.0                
ChargeOvercurrentProtection1Delay                  s     15.0                 15.0                 15.0                 15.0                 15.0                 
DischargeOvercurrentAlarm                          A     110.0                110.0                110.0                110.0                110.0                
DischargeOvercurrentAlarmRecovery                  A     110.0                110.0                110.0                110.0                110.0                
DischargeOvercurrentProtection1                    A     120.0                120.0                120.0                120.0                120.0                
DischargeOvercurrentProtection1Delay               s     15.0                 15.0                 15.0                 15.0                 15.0                 
DischargeOvercurrentProtection2                    A     205.0                205.0                205.0                205.0                205.0                
DischargeOvercurrentProtection2Delay               ms    1000                 1000                 1000                 1000                 1000                 
CellChargeUnderTemperatureAlarm                    °C    -8.0                 -8.0                 -8.0                 -8.0                 -8.0                 
CellChargeUnderTemperatureAlarmRecovery            °C    -5.0                 -5.0                 -5.0                 -5.0                 -5.0                 
CellChargeUnderTemperatureProtection               °C    -11.0                -11.0                -11.0                -11.0                -11.0                
CellChargeUnderTemperatureProtectionRecovery       °C    -5.0                 -5.0                 -5.0                 -5.0                 -5.0                 
CellChargeUnderTemperatureProtectionDelay          s     4.0                  4.0                  4.0                  4.0                  4.0                  
CellChargeOverTemperatureAlarm                     °C    60.0                 60.0                 60.0                 60.0                 60.0                 
CellChargeOverTemperatureAlarmRecovery             °C    50.0                 50.0                 50.0                 50.0                 50.0                 
CellChargeOverTemperatureProtection                °C    62.0                 62.0                 62.0                 62.0                 62.0                 
CellChargeOverTemperatureProtectionRecovery        °C    50.0                 50.0                 50.0                 50.0                 50.0                 
CellChargeOverTemperatureProtectionDelay           s     4.0                  4.0                  4.0                  4.0                  4.0                  
CellDischargeUnderTemperatureAlarm                 °C    -15.0                -15.0                -15.0                -15.0                -15.0                
CellDischargeUnderTemperatureAlarmRecovery         °C    -10.0                -10.0                -10.0                -10.0                -10.0                
CellDischargeUnderTemperatureProtection            °C    -20.0                -20.0                -20.0                -20.0                -20.0                
CellDischargeUnderTemperatureProtectionRecovery    °C    -10.0                -10.0                -10.0                -10.0                -10.0                
CellDischargeUnderTemperatureProtectionDelay       s     4.0                  4.0                  4.0                  4.0                  4.0                  
CellDischargeOverTemperatureAlarm                  °C    60.0                 60.0                 60.0                 60.0                 60.0                 
CellDischargeOverTemperatureAlarmRecovery          °C    50.0                 50.0                 50.0                 50.0                 50.0                 
CellDischargeOverTemperatureProtection             °C    65.0                 65.0                 65.0                 65.0                 65.0                 
CellDischargeOverTemperatureProtectionRecovery     °C    50.0                 50.0                 50.0                 50.0                 50.0                 
CellDischargeOverTemperatureProtectionDelay        s     4.0                  4.0                  4.0                  4.0                  4.0                  
AmbientChargeUnderTemperatureAlarm                 °C    -15.0                -15.0                -15.0                -15.0                -15.0                
AmbientChargeUnderTemperatureAlarmRecovery         °C    -10.0                -10.0                -10.0                -10.0                -10.0                
AmbientChargeUnderTemperatureProtection            °C    -20.0                -20.0                -20.0                -20.0                -20.0                
AmbientChargeUnderTemperatureProtectionRecovery    °C    -10.0                -10.0                -10.0                -10.0                -10.0                
AmbientChargeUnderTemperatureProtectionDelay       s     4.0                  4.0                  4.0                  4.0                  4.0                  
AmbientChargeOverTemperatureAlarm                  °C    60.0                 60.0                 60.0                 60.0                 60.0                 
AmbientChargeOverTemperatureAlarmRecovery          °C    50.0                 50.0                 50.0                 50.0                 50.0                 
AmbientChargeOverTemperatureProtection             °C    65.0                 65.0                 65.0                 65.0                 65.0                 
AmbientChargeOverTemperatureProtectionRecovery     °C    50.0                 50.0                 50.0                 50.0                 50.0                 
AmbientChargeOverTemperatureProtectionDelay        s     4.0                  4.0                  4.0                  4.0                  4.0                  
AmbientDischargeUnderTemperatureAlarm              °C    -15.0                -15.0                -15.0                -15.0                -15.0                
AmbientDischargeUnderTemperatureAlarmRecovery      °C    -10.0                -10.0                -10.0                -10.0                -10.0                
AmbientDischargeUnderTemperatureProtection         °C    -20.0                -20.0                -20.0                -20.0                -20.0                
AmbientDischargeUnderTemperatureProtectionRecovery °C    -10.0                -10.0                -10.0                -10.0                -10.0                
AmbientDischargeUnderTemperatureProtectionDelay    s     4.0                  4.0                  4.0                  4.0                  4.0                  
AmbientDischargeOverTemperatureAlarm               °C    60.0                 60.0                 60.0                 60.0                 60.0                 
AmbientDischargeOverTemperatureAlarmRecovery       °C    50.0                 50.0                 50.0                 50.0                 50.0                 
AmbientDischargeOverTemperatureProtection          °C    65.0                 65.0                 65.0                 65.0                 65.0                 
AmbientDischargeOverTemperatureProtectionRecovery  °C    50.0                 50.0                 50.0                 50.0                 50.0                 
AmbientDischargeOverTemperatureProtectionDelay     s     4.0                  4.0                  4.0                  4.0                  4.0                  
MosfetOverTemperatureAlarm                         °C    100.0                100.0                100.0                100.0                100.0                
MosfetOverTemperatureAlarmRecovery                 °C    100.0                100.0                100.0                100.0                100.0                
MosfetOverTemperatureProtection                    °C    110.0                110.0                110.0                110.0                110.0                
MosfetOverTemperatureProtectionRecovery            °C    100.0                100.0                100.0                100.0                100.0                
MosfetOverTemperatureProtectionDelay               s     4.0                  4.0                  4.0                  4.0                  4.0                  
BalancingStartVoltage                              mV    3350                 3350                 3350                 3350                 3350                 
BalancingStopVoltage                               mV    3340                 3340                 3340                 3340                 3340                 
BalancingStartVoltageDifference                    mV    40                   40                   40                   40                   40                   
BalancingStopVoltageDifference                     mV    20                   20                   20                   20                   20                   
BalancingOverTemperatureAlarm                      °C    55.0                 55.0                 55.0                 55.0                 55.0                 
BalancingOverTemperatureAlarmRecovery              °C    50.0                 50.0                 50.0                 50.0                 50.0                 
BalancingOverTemperatureProtection                 °C    55.0                 55.0                 55.0                 55.0                 55.0                 
BalancingOverTemperatureProtectionRecovery         °C    50.0                 50.0                 50.0                 50.0                 50.0                 
BalancingOverTemperatureProtectionDelay            s     1.0                  1.0                  1.0                  1.0                  1.0                  
HeaterOnTemperature                                °C    0.0                  0.0                  0.0                  0.0                  0.0                  
HeaterOffTemperature                               °C    20.0                 20.0                 20.0                 20.0                 20.0                 
HeaterChargeEnableVoltage                          V     41.6                 41.6                 41.6                 41.6                 41.6                 
ChargeMosfetFailureCellVoltage                     mV    4000                 4000                 4000                 4000                 4000                 
DischargeMosfetFailureCellVoltage                  mV    1000                 1000                 1000                 1000                 1000                 
ChargeMosfetFailurePackVoltage                     V     64.0                 64.0                 64.0                 64.0                 64.0                 
DischargeMosfetFailurePackVoltage                  V     24.0                 24.0                 24.0                 24.0                 24.0                 
SmartIntermittentChargeCapacity                    %     95                   95                   95                   95                   95                   
LowCapacityAlarm                                   %     10                   10                   10                   10                   10                   
LowCapacityAlarmRecovery                           %     30                   30                   30                   30                   30                   
CellFailureVoltageDifference                       mV    800                  800                  800                  800                  800                  
CellFailureVoltageDifferenceRecovery               mV    400                  400                  400                  400                  400                  
DesignCapacity                                     Ah    100.0                100.0                100.0                100.0                100.0                
SelfDischargeRate                                  mA    None                 None                 None                 None                 None                 
DischargeOvercurrentProtection2OrRealCapacity      A or Ah100.0                100.0                100.0                100.0                100.0                
DischargeOvercurrentProtection2Delay2              ms    None                 None                 None                 None                 None                 
ChargeOvercurrentProtection2                       A     150.0                150.0                150.0                150.0                150.0                
ChargeOvercurrentProtection2Delay                  ms    500                  500                  500                  500                  500                  
FunctionConfig1                                          0x39F5               0x39F5               0x39F5               0x39F5               0x39F5               
FunctionConfig2                                          0x0078               0x0078               0x0078               0x0078               0x0078               
ProtectionConfig1                                        0xFFFF               0xFFFF               0xFFFF               0xFFFF               0xFFFF               
ProtectionConfig2                                        0xFFFF               0xFFFF               0xFFFF               0xFFFF               0xFFFF               
AlarmConfig1                                             0xFFFF               0xFFFF               0xFFFF               0xFFFF               0xFFFF               
AlarmConfig2                                             0xFFFF               0xFFFF               0xFFFF               0xFFFF               0xFFFF               
IdleSleepDelay                                           5760                 5760                 5760                 5760                 5760                 
ChargeCurrentLimit                                 mA    10000                10000                10000                10000                10000                
HistoryLogInterval                                 s     7200                 7200                 7200                 7200                 7200                 
HistoryLogStartTimeYearMonth                             24-08                24-08                24-08                24-08                24-08                
HistoryLogStartTimeDayHour                               08-08                08-08                08-08                08-08                08-08                
HistoryLogStartTimeMinSec                                08-08                08-08                08-08                08-08                08-08                
HistoryLogStopTimeYearMonth                              24-08                24-08                24-08                24-08                24-08                
HistoryLogStopTimeDayHour                                08-08                08-08                08-08                08-08                08-08                
HistoryLogStopTimeMinSec                                 08-08                08-08                08-08                08-08                08-08                
DischargeProtectionReleaseInterval                 s     180                  180                  180                  180                  180                  
DischargeProtectionAutoRecoveryCount                     5                    5                    5                    5                    5                    
ChargeProtectionReleaseInterval                    s     180                  180                  180                  180                  180                  
ChargeProtectionAutoRecoveryCount                        5                    5                    5                    5                    5                    
ShortCircuitProtectionReleaseInterval              min   3                    3                    3                    3                    3                    
ShortCircuitProtectionAutoRecoveryCount                  4                    4                    4                    4                    4                    
ChargeCurrentLimitReleaseInterval                  min   38                   38                   38                   38                   38                   
CellConfigCount                                          65535                65535                65535                65535                65535                
NtcConfigSensorMask                                      255                  255                  255                  255                  255                  

Key        P0                   P1                   P2                   P3                   P4                   
====================================================================================================================
dtm        2026-12-04 19:11:18  2026-12-04 19:11:18  2026-12-04 19:11:18  2026-12-04 19:11:19  2026-12-04 19:11:19  
NPack      0                    1                    2                    3                    4                    
NbCell     16                   16                   16                   16                   16                   
VCell1     3306                 3302                 3306                 3298                 3311                 
VCell2     3304                 3311                 3305                 3301                 3300                 
VCell3     3303                 3303                 3305                 3313                 3300                 
VCell4     3308                 3302                 3305                 3310                 3307                 
VCell5     3302                 3305                 3310                 3305                 3309                 
VCell6     3310                 3303                 3304                 3307                 3304                 
VCell7     3313                 3307                 3304                 3305                 3301                 
VCell8     3310                 3310                 3304                 3312                 3306                 
VCell9     3303                 3305                 3304                 3309                 3303                 
VCell10    3303                 3298                 3304                 3302                 3306                 
VCell11    3307                 3308                 3307                 3309                 3302                 
VCell12    3302                 3302                 3306                 3311                 3307                 
VCell13    3304                 3314                 3306                 3299                 3304                 
VCell14    3307                 3308                 3306                 3308                 3303                 
VCell15    3299                 3305                 3307                 3301                 3309                 
VCell16    3307                 3306                 3307                 3314                 3311                 
VTot       52.888               52.889               52.89                52.904               52.883               
NbT        7                    7                    7                    7                    7                    
T1         14.5                 15.0                 14.6                 14.9                 15.4                 
T2         14.4                 14.4                 14.8                 14.8                 15.2                 
T3         15.6                 15.6                 15.5                 15.8                 16.0                 
T4         15.2                 15.6                 15.6                 15.7                 16.2                 
T5         18.8                 18.4                 18.4                 18.2                 18.9                 
T6         18.2                 18.3                 18.2                 18.4                 18.9                 
T7         17.6                 17.5                 17.5                 17.6                 18.1                 
Current    -1.11                -1.24                -1.17                -1.26                -0.93                
BatVolt    52.85                52.82                52.9                 52.85                52.81                
RemCap     84.97                74.0                 80.22                66.91                66.9                 
CapInd     4                    4                    4                    4                    4                    
TotCap     100.0                100.0                100.0                100.0                100.0                
NbCycles   94                   105                  100                  110                  46                   
RemCapR    85                   74                   80                   66                   66                   
SOH        100                  99                   99                   99                   100        
```