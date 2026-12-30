# Extra chip tests

TL866 Programmer adds tests for chips that minipro's own lists don't have. They run like minipro's logic tests, at 5 V logic levels, and never use the programming voltage. Every pass below was on a TL866A. They run on the TL866II+, T48, T56 and T76 too, but haven't been tried on those yet.

| Group | Chips | Passed on a real chip |
|---|---|---|
| [Logic ICs](#logic-ics) (74 and 4000 series) | 31 | 31 |
| [DRAM quick checks](#dram-quick-checks) | 14 | 2 |
| [1-bit and 4-bit static RAMs](#1-bit-and-4-bit-static-rams) | 10 | 0 |

A test that hasn't passed on a real chip yet is shown in the app as *(untested)*. A FAIL on one of those may be the test's fault, so please report it on the [Issues page](https://github.com/hobbywerks/tl866-gui/issues), and a PASS on a known-good chip too. To suggest a new chip, give its part number and a link to its datasheet.

## Logic ICs

Tests for 31 logic chip types. All 31 have passed on a real chip.

Each test is for the part number, so it covers every maker and 5 V family of that part (e.g. 74LS169 and 74HC169, or CD4094BE and HEF4094BP), as minipro's own tests do.

| Chip | Description | Package | Test steps | Status |
|---|---|---|---|---|
| 7491 | 8-bit serial-in, serial-out shift register | DIP14 | 16 | Tested |
| 7496 | 5-bit shift register, asynchronous preset and clear | DIP16 | 12 | Tested |
| 74135 | Quad exclusive-OR/NOR gate (C input high gives exclusive-NOR) | DIP16 | 32 | Tested |
| 74169 | Synchronous 4-bit up/down binary counter | DIP16 | 15 | Tested |
| 74180 | 9-bit odd/even parity generator/checker | DIP14 | 40 | Tested |
| 74197 | Presettable 4-bit binary counter (divide by 2 and 8) | DIP14 | 18 | Tested |
| 74352 | Dual 4-to-1 data selector/multiplexer, inverting | DIP16 | 48 | Tested |
| 74353 | Dual 4-to-1 data selector/multiplexer, inverting, 3-state | DIP16 | 48 | Tested |
| 74381 | 4-bit arithmetic logic unit, 8 functions | DIP20 | 56 | Tested |
| 74521 | 8-bit identity comparator, active-low enable and P = Q output | DIP20 | 25 | Tested |
| 74590 | 8-bit binary counter with output register, 3-state outputs | DIP16 | 22 | Tested |
| 74670 | 4 × 4-bit register file, 3-state outputs | DIP16 | 22 | Tested |
| 74682 | 8-bit magnitude comparator, P > Q and P = Q outputs (input pull-ups) | DIP20 | 12 | Tested |
| 74684 | 8-bit magnitude comparator, P > Q and P = Q outputs | DIP20 | 12 | Tested |
| 4006 | 18-stage static shift register (4 + 5 + 4 + 5 stages) | DIP14 | 12 | Tested |
| 4014 | 8-stage shift register, synchronous parallel load | DIP16 | 17 | Tested |
| 4033 | Decade counter with 7-segment decoder and ripple blanking | DIP16 | 21 | Tested |
| 4059 | Programmable divide-by-N counter | DIP24 | 41 | Tested |
| 4086 | Expandable 4-wide 2-input AND-OR-invert gate, inhibit and enable | DIP14 | 26 | Tested |
| 4094 | 8-stage shift-and-store bus register, 3-state outputs | DIP16 | 25 | Tested |
| 4507 | Quad exclusive-OR gate (same pinout as the 4030) | DIP14 | 8 | Tested |
| 4508 | Dual 4-bit latch with reset, 3-state outputs | DIP24 | 8 | Tested |
| 4526 | Programmable 4-bit binary down counter (divide-by-N) | DIP16 | 27 | Tested |
| 4530 | Dual 5-input majority logic gate | DIP16 | 64 | Tested |
| 4585 | 4-bit magnitude comparator, cascadable | DIP16 | 34 | Tested |
| 40103 | 8-bit synchronous down counter, presettable | DIP16 | 36 | Tested |
| 40105 | 16 × 4-bit FIFO, 3-state outputs | DIP16 | 33 | Tested |
| 40147 | 10-to-4 line priority encoder (BCD outputs) | DIP16 | 15 | Tested |
| 40160 | Synchronous decade counter, asynchronous reset | DIP16 | 19 | Tested |
| 40194 | 4-bit bidirectional universal shift register | DIP16 | 13 | Tested |
| 40257 | Quad 2-to-1 data selector/multiplexer, 3-state outputs | DIP16 | 15 | Tested |

## DRAM quick checks

Quick checks for 14 DRAM part numbers. 2 have passed on a real chip; the other 12 are untested.

minipro's list has no DRAM. The check writes a few cells for each address and data line and reads each one straight back. The programmer is far too slow for DRAM timing, so it relies on the cells holding their data for that moment, which they do at room temperature. It finds dead chips and bad address lines, data lines and decoders, but it isn't a full memory test.

The 4464 and 41464, the 44256 and 514256, and the 411000 and 511000 are the same chip under different makers' numbers, and each pair shares one test. Makers' part numbers such as TMS4164, HM50464, KM44C256 or MB81C1000 find these entries too. The TMS4532 and MSM3732 are 64K chips sold as 32K with one good half, so pick the entry that matches the marking: the last digit of a TMS4532 (3 or 4), or the letter of an MSM3732 (L or H). The 4116 and other DRAMs that need +12 V and −5 V can't be tested.

| Chip | Organization | Size | Package | Test steps | Found in (examples) | Status |
|---|---|---|---|---|---|---|
| 2118 | 16K × 1 | 16 Kbit (2 KB) | DIP16 | 382 |  | Untested |
| MSM3732H | 32K × 1 | 32 Kbit (4 KB) | DIP16 | 408 | ZX Spectrum 48K (upper 32 KB) | Untested |
| MSM3732L | 32K × 1 | 32 Kbit (4 KB) | DIP16 | 408 | ZX Spectrum 48K (upper 32 KB) | Untested |
| 4164 | 64K × 1 | 64 Kbit (8 KB) | DIP16 | 434 | Commodore 64 (early boards), Apple IIe, IBM PC, Atari 800XL, Amstrad CPC 464, TRS-80 Color Computer 2 | Tested |
| TMS4532-3 | 32K × 1 | 32 Kbit (4 KB) | DIP16 | 408 | ZX Spectrum 48K (upper 32 KB) | Untested |
| TMS4532-4 | 32K × 1 | 32 Kbit (4 KB) | DIP16 | 408 | ZX Spectrum 48K (upper 32 KB) | Untested |
| 41256 | 256K × 1 | 256 Kbit (32 KB) | DIP16 | 486 | IBM PC/XT (256–640 KB boards), Atari 520ST and 1040ST, Macintosh 512K | Tested |
| 4416 | 16K × 4 | 64 Kbit (8 KB) | DIP18 | 382 | Commodore 16, Commodore 128 (80-column video memory) | Untested |
| 4464 | 64K × 4 | 256 Kbit (32 KB) | DIP18 | 434 | Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s) | Untested |
| 41464 | 64K × 4 | 256 Kbit (32 KB) | DIP18 | 434 | Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s) | Untested |
| 411000 | 1M × 1 | 1 Mbit (128 KB) | DIP18 | 538 | 286 and 386 PC motherboards and memory cards | Untested |
| 511000 | 1M × 1 | 1 Mbit (128 KB) | DIP18 | 538 | 286 and 386 PC motherboards and memory cards | Untested |
| 44256 | 256K × 4 | 1 Mbit (128 KB) | DIP20 | 486 | VGA cards, 286 and 386 PC motherboards | Untested |
| 514256 | 256K × 4 | 1 Mbit (128 KB) | DIP20 | 486 | VGA cards, 286 and 386 PC motherboards | Untested |

## 1-bit and 4-bit static RAMs

Tests for 10 static RAM part numbers. None has passed on a real chip yet.

minipro's RAM list has only 8-bit chips. The test checks every address and data line, as the test for the larger static RAMs does. Testing overwrites the chip's contents.

The older and faster types draw a lot of current, which can pull the programmer's 5 V supply down, so a good 2114, 2147, 2148, 2167 or 2168 may fail. A PASS is still a PASS. The 5101 and other CMOS types draw much less.

| Chip | Organization | Size | Package | Test steps | Also covers | Status |
|---|---|---|---|---|---|---|
| 2114 | 1K × 4 | 512 bytes | DIP18 | 154 | 9114, 5114, TMS4045 | Untested |
| 2147 | 4K × 1 | 512 bytes | DIP18 | 450 |  | Untested |
| 2148 | 1K × 4 | 512 bytes | DIP18 | 154 | 2149, 6148 | Untested |
| 6147 | 4K × 1 | 512 bytes | DIP18 | 450 |  | Untested |
| 6514 | 1K × 4 | 512 bytes | DIP18 | 154 | (address latched by chip select) | Untested |
| 2167 | 16K × 1 | 2 KB | DIP20 | 514 |  | Untested |
| 2168 | 4K × 4 | 2 KB | DIP20 | 170 |  | Untested |
| 6167 | 16K × 1 | 2 KB | DIP20 | 514 |  | Untested |
| 6168 | 4K × 4 | 2 KB | DIP20 | 170 |  | Untested |
| 5101 | 256 × 4 | 128 bytes | DIP22 | 138 | CDP1822 | Untested |
