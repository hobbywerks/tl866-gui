# Extra logic tests

TL866 Programmer adds tests for 31 logic chip types that minipro's own list doesn't have. All 31 have passed on a real chip. It also adds a quick check for 8 DRAM part numbers (below).

Each test is for the part number, so it covers every maker and 5 V family of that part (e.g. 74LS169 and 74HC169, or CD4094BE and HEF4094BP), as minipro's own tests do.

A FAIL on an untested chip may be the test's fault, so please report it on the [Issues page](https://github.com/hobbywerks/tl866-gui/issues), and a PASS on a known-good chip too. To suggest a new chip, give its part number and a link to its datasheet.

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

minipro's list has no DRAM, so the app adds these chips. The check runs as a logic test at 5 V logic levels: it writes a few cells for each address and data line and reads each one straight back. The programmer is far too slow for DRAM timing, so it relies on the cells holding their data for that moment, which they do at room temperature. It finds dead chips and bad address lines, data lines and decoders, but it isn't a full memory test. 2 have passed on a real chip; the other 6 are shown in the app as *(untested)*.

The 4464 and 41464, the 44256 and 514256, and the 411000 and 511000 are the same chip under different makers' numbers, and each pair shares one test. Makers' part numbers such as TMS4164, HM50464, KM44C256 or MB81C1000 find these entries too. The 4116 and other DRAMs that need +12 V and −5 V can't be tested. An adapter for the TL866A/CS is in the works that will let tl866-gui test the 4116 too, and run full tests of these and other DRAMs.

| Chip | Description | Size | Package | Test steps | Found in (examples) | Status |
|---|---|---|---|---|---|---|
| 4164 | 64K × 1 dynamic RAM | 64 Kbit (8 KB) | DIP16 | 434 | Commodore 64 (early boards), Apple IIe, IBM PC, Atari 800XL, Amstrad CPC 464, TRS-80 Color Computer 2 | Tested |
| 41256 | 256K × 1 dynamic RAM | 256 Kbit (32 KB) | DIP16 | 486 | IBM PC/XT (256–640 KB boards), Atari 520ST and 1040ST, Macintosh 512K | Tested |
| 4464 | 64K × 4 dynamic RAM | 256 Kbit (32 KB) | DIP18 | 434 | Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s) | Untested |
| 41464 | 64K × 4 dynamic RAM | 256 Kbit (32 KB) | DIP18 | 434 | Commodore 64C (later boards: two 64K × 4 chips instead of eight 4164s) | Untested |
| 411000 | 1M × 1 dynamic RAM | 1 Mbit (128 KB) | DIP18 | 538 | 286 and 386 PC motherboards and memory cards | Untested |
| 511000 | 1M × 1 dynamic RAM | 1 Mbit (128 KB) | DIP18 | 538 | 286 and 386 PC motherboards and memory cards | Untested |
| 44256 | 256K × 4 dynamic RAM | 1 Mbit (128 KB) | DIP20 | 486 | VGA cards, 286 and 386 PC motherboards | Untested |
| 514256 | 256K × 4 dynamic RAM | 1 Mbit (128 KB) | DIP20 | 486 | VGA cards, 286 and 386 PC motherboards | Untested |
