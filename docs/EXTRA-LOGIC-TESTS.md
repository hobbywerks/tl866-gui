# Extra logic tests

TL866 Programmer adds tests for 33 logic chip types that minipro's own list doesn't have. 17 have passed on a real chip; the other 16 are shown in the app as *(untested)*.

Each test is for the part number, so it covers every maker and 5 V family of that part (e.g. 74LS169 and 74HC169, or CD4094BE and HEF4094BP), as minipro's own tests do.

A FAIL on an untested chip may be the test's fault, so please report it on the [Issues page](https://github.com/hobbywerks/tl866-gui/issues), and a PASS on a known-good chip too. To suggest a new chip, give its part number and a link to its datasheet.

| Chip | Description | Package | Supply | Test steps | Status |
|---|---|---|---|---|---|
| 7491 | 8-bit serial-in, serial-out shift register | DIP14 | 5V | 16 | Tested |
| 7496 | 5-bit shift register, asynchronous preset and clear | DIP16 | 5V | 12 | Tested |
| 74135 | Quad exclusive-OR/NOR gate (C input high gives exclusive-NOR) | DIP16 | 5V | 32 | Tested |
| 74141 | BCD-to-decimal Nixie tube driver, open-collector outputs | DIP16 | 5V | 21 | Untested |
| 74169 | Synchronous 4-bit up/down binary counter | DIP16 | 5V | 15 | Untested |
| 74180 | 9-bit odd/even parity generator/checker | DIP14 | 5V | 40 | Tested |
| 74196 | Presettable decade counter (divide by 2 and 5); a plain 74196 may fail, test a 74LS196 | DIP14 | 5V | 15 | Untested |
| 74197 | Presettable 4-bit binary counter (divide by 2 and 8) | DIP14 | 5V | 18 | Tested |
| 74352 | Dual 4-to-1 data selector/multiplexer, inverting | DIP16 | 5V | 48 | Tested |
| 74353 | Dual 4-to-1 data selector/multiplexer, inverting, 3-state | DIP16 | 5V | 48 | Tested |
| 74381 | 4-bit arithmetic logic unit, 8 functions | DIP20 | 5V | 56 | Tested |
| 74521 | 8-bit identity comparator, active-low enable and P = Q output | DIP20 | 5V | 25 | Tested |
| 74590 | 8-bit binary counter with output register, 3-state outputs | DIP16 | 5V | 22 | Untested |
| 74670 | 4 × 4-bit register file, 3-state outputs | DIP16 | 5V | 16 | Untested |
| 74682 | 8-bit magnitude comparator, P > Q and P = Q outputs (input pull-ups) | DIP20 | 5V | 12 | Untested |
| 74684 | 8-bit magnitude comparator, P > Q and P = Q outputs | DIP20 | 5V | 12 | Tested |
| 4006 | 18-stage static shift register (4 + 5 + 4 + 5 stages) | DIP14 | 5V | 12 | Tested |
| 4014 | 8-stage shift register, synchronous parallel load | DIP16 | 5V | 17 | Untested |
| 4033 | Decade counter with 7-segment decoder and ripple blanking | DIP16 | 5V | 21 | Untested |
| 4059 | Programmable divide-by-N counter | DIP24 | 5V | 41 | Untested |
| 4086 | Expandable 4-wide 2-input AND-OR-invert gate, inhibit and enable | DIP14 | 5V | 26 | Tested |
| 4094 | 8-stage shift-and-store bus register, 3-state outputs | DIP16 | 5V | 25 | Untested |
| 4507 | Quad exclusive-OR gate (same pinout as the 4030) | DIP14 | 5V | 8 | Untested |
| 4508 | Dual 4-bit latch with reset, 3-state outputs | DIP24 | 5V | 8 | Tested |
| 4526 | Programmable 4-bit binary down counter (divide-by-N) | DIP16 | 5V | 27 | Untested |
| 4530 | Dual 5-input majority logic gate | DIP16 | 5V | 64 | Tested |
| 4585 | 4-bit magnitude comparator, cascadable | DIP16 | 5V | 34 | Tested |
| 40103 | 8-bit synchronous down counter, presettable | DIP16 | 5V | 35 | Untested |
| 40105 | 16 × 4-bit FIFO, 3-state outputs | DIP16 | 5V | 33 | Untested |
| 40147 | 10-to-4 line priority encoder (BCD outputs) | DIP16 | 5V | 15 | Untested |
| 40160 | Synchronous decade counter, asynchronous reset | DIP16 | 5V | 19 | Tested |
| 40194 | 4-bit bidirectional universal shift register | DIP16 | 5V | 13 | Untested |
| 40257 | Quad 2-to-1 data selector/multiplexer, 3-state outputs | DIP16 | 5V | 15 | Tested |
