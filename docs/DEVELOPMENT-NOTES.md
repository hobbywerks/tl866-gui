# Development notes

Not shown in the app's Help and not included in the Flatpak.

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
