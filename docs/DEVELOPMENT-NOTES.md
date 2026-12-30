# Development notes

Not shown in the app's Help and not included in the Flatpak.

## Other programmers (version 2.0)

Worked out from minipro's source (commit 3e2f491, after 0.7.4) and its `infoic.xml`, without any of
these programmers to hand.

| Topic | Finding |
|---|---|
| Chip lists | TL866A/CS: `INFOIC`. TL866II+, T48, T56: one shared `INFOIC2PLUS`. T76: `INFOICT76`. The app loads one list at a time (`db.MODELS`) and caches each separately. |
| Which INFOIC2PLUS entries a model gets | `pin_map` bits 0x20000000 = TL866II+, 0x40000000 = T48, 0x10000000 = T56; the bits set name the models an entry is for, none = all. They combine: 0x50000000 (T48 and T56, 10,855 names) holds 1.8 V and TSOP48 parts. minipro's own counts only recognize single bits, so they count those for the TL866II+ too. minipro doesn't filter by model when it looks up a name: it takes the first entry. The app offers a name only if its first entry is for the model. |
| Telling models apart | USB IDs: 04d8:e11c TL866A/CS, a466:0a53 TL866II+/T48/T56 (shared), a466:1a86 T76. The exact model is in minipro's "Found …" line. The app checks USB before each job and stops minipro if "Found" names another model. |
| `-q` | Only matters for chip-info lookups (`-d`, `-l`): with nothing plugged in, minipro otherwise asks which list to use. Jobs take the model from the hardware. |
| Voltages | `minipro -d` (master) lists "Available VPP/VDD/VCC … voltages [V]", wrapped over lines and ending at a blank line. TL866A/CS VPP 10–21 V (8 steps); TL866II+ 9–18 V; T48/T56/T76 9–25 V, VDD/VCC 1.2–6.5 V. Defaults differ: M2716 21 V on the TL866A/CS, 18 V on the others. |
| T56 and T76 | Load FPGA bitstreams from `algorithm.xml`, made by minipro's `make algorithm` (not shippable); passed with `--algorithms`. 48-pin socket. No hardware self-test (`-t`). |
| T48 | Self-test wording "VPP pin 3 state is Good", logic levels 0 and 1. No AVR calibration read. TSOP48/SOP44/SOP56 adapter unlock not done; minipro prints "T48 support is not yet complete!". |
| 87C51/87C52 family | Protocol 0x85 in `INFOIC`, 0x22 in the other lists; all have the 64-byte unreadable encryption table as "User". |
| Logic tests | All five models run them and accept `--logicic`. On the TL866II+ and newer, each step is one USB message and the firmware sets power and ground; minipro runs the whole sequence twice (pull-ups on the outputs, then pull-downs), so the second pass starts from wherever the first ended. Checked for the 31 extra tests (2.0.1): the 15 combinational ones can't differ, and the 16 stateful ones reset, load, preset (4059) or fully refill (7491, 4006, 4094, 74670) before any output is checked. The RAM and DRAM tests only read back what they wrote in the same pass. |
| RAM test | For `type="4"` (SRAM) chips minipro's `-T` runs the firmware's RAM test on the TL866II+, T48, T56 and T76 (`minipro_test_ram_generic`): "Testing RAM of X: All tests passed." or Data bus error / Open or Short circuit detected at A*n* / Cell test failed at 0x… / Increment test failed at 0x…. The app uses it there for minipro's RAM entries (125 on TL866II+/T48/T56, 183 on T76), and asks first for NVRAM, timekeeper and FRAM parts. The TL866A/CS has no such test. Read, verify and program (`-r`/`-w`) are enabled for the same entries on these models only; minipro treats them as ordinary memory there (no SRAM-specific code). Untried on hardware. |

## Findings from testing minipro 0.7.4 on a TL866A (firmware 03.2.86)

| Question | Answer |
|---|---|
| Does minipro support this TL866A? | Yes. 14,162 devices plus 283 logic ICs. The self-test passes. |
| PIC12F629 0x3FF (OSCCAL) | The stock entry stops at 0x3FE (1023 words). A custom entry one word longer reads it: **0x344C → OSCCAL 0x4C**, consistent over 3 reads. BG1:BG0 = 01. minipro's config for these PICs has `osccal_save="1" bg_mask="0x3000"`. |
| AM27C256 ID | minipro reads **0x0110** (AMD, 27C256). The vendor software showed FF FF. |
| ATmega328P | **1E 95 0F** on every read once the pins were clean. The 1E 9D 0F, 3E 95 0F and 1E 95 1F reads were single bits lost to dirty contacts. Code + EEPROM checksum 0x43E45D matches the vendor software's ChkSum, so its ChkSum covers code + data. |
| TMS27C128 | 5 identical reads, sum 0x15BB71 (the vendor software said 0x15BDF1, probably read with dirty pins). |
| 74151 | In logicic.xml; an SN74151 passes. Vendor software 6.85 doesn't list it. |
| DRAM (4164 / 41256 / 4464 / 44256 / 411000) | Quick check only (`dramtest.py`): a logic test of a few cells per address and data line. minipro sets one pin per USB message (two messages per pin per step), so a step takes tens of ms, far outside DRAM timing; each write is read back at once, within the cells' room-temperature retention. Address and data never change in the same step as /RAS, /CAS or /WE. A 4164 and a 41256 passed on real chips; the 4464, 44256 and 411000 tests are untested. The 1M × 1's pin 4 (TF on some makes, test mode only above Vcc) and the 256K × 4's unused pin 5 are held low. |
| 1-bit and 4-bit SRAM (2114, 2147, 2167, 2168, 5101) | Added by the app (`ramtest.NARROW`), untested on real chips. No /OE, so writes pulse /CS with /WE already low, and data is driven only while the chip isn't driving it. The 2102 can't be tested: its ground is chip pin 9, which lands on socket pin 33, and the TL866 can't ground that pin. |
| SRAM (6116 / 61256) | minipro's `-T` is logic-only. Writing SRAM with `-w` tripped overcurrent: don't. The app's RAM test uses custom logic vectors instead. |
| Writes through the app | AM27C256: 32 KB written in 10.3 s and verified. ATmega328P: erase, program, verify and read all OK. PIC12F629: program OK, and **minipro kept OSCCAL 0x344C and BG 01** across the erase. |
| A 27C256 that failed at 0x6000 | Bits that should be 1 read as 0 during the in-write verify: most likely incomplete UV erasing. |
| Pin contact check (`-z`) | "Pin test is not supported" on the TL866A. |
| EPROM voltages | `-o vpp=`, `vdd=` (3.3/4/4.5/5/5.5/6.5 V), `vcc=` and `pulse=`, in write mode only. |
| Skip ID | `-y` (don't fail on a mismatch), `-x` (don't read the ID; read mode only). |
| Self-test | `minipro -t` lists every pin, so the app shows it as a table. Dirt in the socket shows up as "Unexpected state of pin N … shorted?". |

## Not implemented

Skip 0xFF (minipro has no such option), multi-programmer operation, a calculator, firmware
reflash and online update.

## Still to confirm on hardware

* 16-bit EPROM byte order (file byte 0 = D0–D7 assumed).
* 27C160/27C322 adapter jumper mapping (A18/A19/A20 in binary order).
