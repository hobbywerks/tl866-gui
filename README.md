# TL866 Programmer (tl866-gui)

A Linux program for the TL866A and TL866CS chip programmers, built on the open-source
[minipro](https://gitlab.com/DavidGriffith/minipro) command-line tool. It reads, programs,
verifies and tests EPROMs, EEPROMs, flash, microcontrollers, GALs, logic ICs, static RAM and
some DRAMs.
It also programs the 27C400, 27C800, 27C160 and 27C322 16-bit EPROMs through a 27C4096-style
adapter.

GPL-3.0-or-later. It never connects to the internet and never updates itself. The chip list
is minipro's own (`infoic.xml` and `logicic.xml`), plus the adapter EPROMs, extra logic tests and
DRAM quick checks this app adds.

![Main window with a 27C128 read into the buffer](docs/screenshots/main-window.png)

![Choosing a chip](docs/screenshots/chip-picker.png)

## Install (Flatpak)

Each release has two versions of the app. Pick the one for your computer's processor
(`uname -m` shows it):

| Processor | File | For |
|---|---|---|
| x86_64 | `tl866-gui-<version>-x86_64.flatpak` | Intel and AMD PCs and laptops |
| aarch64 (arm64) | `tl866-gui-<version>-aarch64.flatpak` | Raspberry Pi 5 with 64-bit Raspberry Pi OS (tested on Trixie), and other 64-bit ARM Linux |

1. Download the file for your processor from the
   [Releases page](https://github.com/hobbywerks/tl866-gui/releases).
2. Double-click it to open it in your software center (Discover, Bazaar, GNOME Software), or run
   (with `aarch64` in place of `x86_64` on a Pi):
   ```
   flatpak install --user tl866-gui-<version>-x86_64.flatpak
   ```
   The first install also downloads the KDE runtime from Flathub (about 400 MB, once).
3. Start **TL866 Programmer** from the menu and plug in the programmer. The first time, the app
   offers to install a USB rule so it can open the programmer. Click **Install the USB rule**
   and enter your password.

Works on any x86_64 or aarch64 Linux with Flatpak (Bazzite, Mint, Fedora, Ubuntu,
Raspberry Pi OS, …). The 32-bit Raspberry Pi OS isn't supported. Everything it needs,
including minipro, is inside the Flatpak. Remove it with `flatpak uninstall io.github.hobbywerks.tl866-gui`.

## Getting started

1. **Select the chip first** (Ctrl+D or the *Search and select device* button), *then* put it in
   the socket. The banner says where it goes, and the socket drawing shows it: pin 1 toward the
   lever. Switching to another chip asks you to empty the socket first.
2. **Read** (F5) copies the chip into the buffer. **Program** writes the buffer to the chip.
3. Open and save files with the **Open** and **Save** buttons, or drag a file onto the window.

## Choosing a chip

The picker has the search box and chip *Type* on the left, the manufacturers in the middle and
that manufacturer's chips on the right, with the manufacturer's logo and full name above.
Typing filters at once. Exact and prefix matches come first, then "Similar" ones, so 74LS151,
SN74151 and 74HC151 all find the 74151. *★ Recently used* at the top of the manufacturer list
holds your last chips. Parts the TL866 can't handle (CPUs, UARTs, three-supply DRAM such as the
4116, analog chips) get a plain message saying so.

Each chip has a short description, shown in the picker and next to the chip name in the main
window: the organization and kind of memory for memory chips ("32K × 8 EPROM",
"256K × 16 flash memory"), and what the part does for logic ICs ("Quad 2-input NAND gate").
Words search the descriptions too, so "nand" or "decade counter" finds logic chips by function.

*Select Device › Detect 25-series SPI flash* reads an SPI flash chip's ID (8- or 16-pin) and selects
it for you.

*Tools › Chip list* shows every supported chip as a table you can filter and sort, by part,
description, package, manufacturer, type, size or chip ID, with the chip's own entry from minipro's chip list
underneath. The Type box narrows it to one kind of chip: *Logic* lists the logic ICs, and the DRAM
quick checks, with their description, pin count, number of test steps and where the test comes from. Double-click a row to select that chip.

## Reading, verifying and blank checking

* **Read** reads every area of the chip (code, data/EEPROM, config) in one go. With **Read twice
  and compare** ticked (the default), the chip is read twice. If the reads differ, the buffer
  is left alone and you're told to clean the pins and socket.
* **Check chip ID** compares the chip's ID with the selected device. A mismatch shows the
  expected and actual IDs with manufacturer names. A difference of one bit is pointed out as a
  contact problem, usually dirty pins.
* **Verify** compares the chip with the buffer and shows the first difference (address,
  expected and actual), and jumps there in the hex view.
* **Blank check** reports which area isn't blank and where.

## Programming and erasing

* **Program** and **Erase** always ask first, naming the chip, the areas to write (tick boxes)
  and what will be lost. Settings that can lock a chip for good, such as RSTDISBL, DWEN, SPIEN
  off, lock bits, PIC code protection and LVP, need an extra "I understand" tick.
* **Options** in the Program dialog are remembered per chip: blank check first (on by default for
  EPROMs), erase first, verify after, write-protect off before and on after (28C and 25-series
  parts), and the GAL security fuse.
* **Voltages** for EPROMs and GALs: VPP, VDD (write), VCC (verify) and pulse width. They start at
  minipro's values for the chip, and the values you pick are remembered for each chip.
* Each area is written and verified in its own step, with times in the log. **Cancel** stops
  between steps and never cuts a write off half-way.
* UV EPROMs can't be erased electrically. Use a UV eraser, then **Blank check**.

## PIC oscillator calibration (OSCCAL) and BG bits

PICs such as the 12F629/675 keep a factory calibration value in their last code word and in the
BG bits of the config word. The app reads and shows OSCCAL with every read (marked in orange in
the hex view). Before any program or erase, it saves OSCCAL and BG. Afterwards it reads them
again, and if either changed it offers to write the saved values back. If a chip's OSCCAL is
already blank you can type in its value. Every value read is logged (see *Files the app keeps*).

## 16-bit EPROMs through an adapter (27C400 to 27C322)

The 27C400, 27C800, 27C160 and 27C322 aren't in minipro's TL866A/CS chip list, but the app lists
them (under *EPROM adapter* in the picker) and handles them through a common 48-pin
27C4096-style adapter. Read, Verify, Blank check and Program each run over every 512 KB bank of
the chip as one job, and the app asks you to set the adapter's bank before each one. You open
and save the whole ROM image as one file, and the app does the banking: there's no need to split
the image into 512 KB pieces or join them again after reading. Program blank-checks each bank
before writing it, so a bank setting that wasn't changed stops the job before anything is
overwritten. A *Banks* box redoes one bank. When you open an image, the app checks its header
for the byte order and offers to swap the bytes, as ROM images often need, or to remove a copier
header. A 32-bit ROM image can be split into the two 16-bit chips a board uses for it, usually
labelled HI and LO: in the Load options, choose *Bytes 0–1 of every 4* for one chip and *Bytes
2–3 of every 4* for the other. In an image stored high byte first (68000-family systems), bytes
0–1 are the HI half. *Help ›* [*16-bit EPROM adapters*](docs/EPROM-ADAPTERS.md) covers setup,
bank prompts, byte order and voltages.

## Config, fuses and lock bits

The **Config** tab shows the chip's configuration in plain language for the PIC12F629/675 and the
ATmega48/88/168/328 family: oscillator, clock source, CKDIV8, brown-out level, boot size, EESAVE,
reset/debug/SPI settings and lock level. Settings that can lock you out are shown in red. Raw hex
values are underneath for every chip. A changed config is written only when you tick it in the
Program dialog. PICs tick it by default because erasing wipes the config word.

The AVR factory RC calibration byte is read with the chip and shown here too.

GALs use the **Fuses** tab: the fuse map is shown as JEDEC text with its checksum.

## The buffer and files

* The hex view zooms with Ctrl+mouse wheel. PICs are shown as 14-bit words, and 16-bit memory
  (27C1024/2048/4096 EPROMs and x16 flash such as the 29F400 or 29LV160) as 16-bit words with
  word addresses. The ASCII column shows any
  text, with readable runs in bold. *View › Wide rows when there's room* shows 32 or 64 bytes per row
  (16 or 32 words for 16-bit chips and PICs) when the window is wide enough, in blocks of 16 bytes;
  the normal view is 16 bytes (8 words) per row.
* **Find** (Ctrl+F; text or hex bytes), **Find next** (F3), **Goto** (Ctrl+G), **Fill block**,
  **Define block** (Ctrl+B), **Copy/Paste** hex (Ctrl+C / Ctrl+V) and **Block save as text**.
* **File formats:** binary (`.bin`), Intel HEX and Motorola S-record (S19/S28/S37). GALs use
  JEDEC (`.jed`). A load summary says what went where and warns about data outside the chip.
* **Load options:** after you choose a file to open, a dialog sets how it's loaded: the file
  format (detected, and can be changed), code or data memory (EEPROM), the file offset to start
  from, how many bytes to read, the buffer address to load at, and what the rest of the buffer
  holds first (the blank value, 00, FF, or what's already there). It can also take only some of
  the file's bytes, for a program split across 8-bit chips on a 16- or 32-bit board: the even or
  odd bytes, bytes 0–1 or 2–3 of every 4, or one byte of every 4.
* **16-bit chips:** the Load options also ask whether a HEX or S-record file's addresses count
  bytes (most tools) or 16-bit words, and whether to swap the bytes in each word. The app suggests
  the likely answer from the file's highest address. Saving a HEX or S-record file asks the same.
* **Save into part of a file** writes the buffer into a section of an existing file: file
  offset, length, buffer address and byte swap. Pick a chunk number to set the offset, and for
  16-bit chips on a hand-set adapter the dialog shows which extra address lines (A18, A19, A20, …)
  its jumpers need for that chunk.
* **Projects** (`.tl866`) store the chip, the buffer, config, fuse map and program options in one
  file.

## Testing chips and the programmer

* **Test (logic)** (F7) runs the logic-IC test and shows a pass/fail grid. Failing pins are shown
  in red and marked on the socket drawing. Family letters don't matter: 74LS00, 74HC00, SN7400N,
  CD4013BE, HEF4094BP, MC14013B and 74HC4051 all find the right test. 54-series parts (e.g.
  54LS175, SN54LS175J) are the military-temperature versions of the 74-series parts, with the
  same function and DIP pinout, so they use the 74-series test (74175).
* **Logic tests always run at 5 V.** The TL866A/CS can't test logic chips at a lower supply.
  74LS, 74F, 74HC, 74HCT, 74AHC, 74AHCT, 74ACT and CMOS 4000 parts are fine. Parts rated for
  3.6 V or less (74LVC, 74LVT, 74LVX, 74ALVC, 74ALVT, 74AVC, 74AUC and 74AUP) get no test: the
  app says why and asks you to keep them out of the socket. Most 74LV parts (74LV-A, and NXP's
  74LV) are rated to 5.5 V, so they get the normal test with a reminder to check the datasheet,
  since some older 74LV parts stop at 3.6 V. (3.3 V memory chips, such as 25-series SPI flash,
  aren't affected: reading and programming use the chip's own voltage.)
* **Standard TTL with heavy inputs may fail when good.** The programmer can sink only a limited
  current when it drives an input low. Many original standard-TTL parts (no letters after the 74)
  have inputs that draw several times a normal load, such as the clock inputs of ripple counters
  and the inputs of Nixie and lamp drivers, and the programmer can't pull those low enough. A good
  chip then fails, often in just one section, and some types can't be tested at all. If a
  standard-TTL part fails, test the LS, ALS, HCT or HC version before deciding the chip is bad.
* **Extra logic tests:** the app adds tests for 31 logic chip types that minipro's list doesn't
  have. *Help ›* [*Extra logic tests and DRAM quick checks*](docs/EXTRA-LOGIC-TESTS.md) lists
  them, with which ones have passed on a real chip. Tests not yet checked on a real chip are shown in the app as *(untested)* (search for
  "untested" to list them); a FAIL on one of those may be the test's fault, so please report it,
  and a PASS on a known-good chip too.
* **Missing a logic chip?** Suggest it on the project's Issues page, with the part number and a
  link to its datasheet. New tests are added as *(untested)* until a real chip has passed them.
* **RAM test** works for static RAM: 6116/2016, 6264/5564, 62128, 62256/61256/43256, 628128 and
  628512, and for these 1-bit and 4-bit types, which the app adds: 2114/2148/6514, 2147/6147,
  2167/6167, 2168/6168 and 5101. Select the RAM and press **Test**. It checks every address and data line at 5 V logic
  levels (never the programming voltage) and names a bad line, e.g. "A7 (chip pin 1) looks stuck
  or not connected", marking it on the socket drawing. The added types are marked *(untested)* until
  one has passed on a real chip. The older and faster ones (2114, 2147, 2148, 2167, 2168) draw a lot
  of current, which can pull the programmer's 5 V supply down, so a good one may fail.
* **DRAM quick check** for the 2118, 4164, TMS4532/MSM3732, 4416, 41256, 4464/41464, 44256/514256 and
  411000/511000 (also found by makers' part numbers such as TMS4164, HM50464, KM44C256 or MB81C1000). minipro has no DRAM, so the app adds these entries. **Test**
  checks every address and data line at 5 V logic levels, using a few cells, and names a bad line
  as the RAM test does. It isn't a full memory test: the programmer is far too slow for DRAM
  timing, so the check writes each cell and reads it straight back, within the time a DRAM cell
  holds its data at room temperature. The 4164 and 41256 checks have passed on real chips; the
  others are marked *(untested)* until one has. They're listed, with their sizes
  and some of the systems they're found in, under *Help ›*
  [*Extra logic tests and DRAM quick checks*](docs/EXTRA-LOGIC-TESTS.md#dram-quick-checks), and the
  chip list shows them under Logic IC as well as RAM/NVRAM. The 4116 and other DRAMs that need
  +12 V and −5 V can't be tested.
* **Tools › Hardware self-test** checks the programmer's own pin drivers with the socket empty and
  shows all 40 pins. Dirt in the socket shows up as shorted pins.

## Troubleshooting

* **"No programmer found":** unplug the programmer, wait 5 seconds and plug it back in, then use
  *Tools › Check programmer*. Make sure no other programming software is running, because only
  one program can use the programmer at a time.
* **"Found but not allowed":** the USB rule is missing. *Tools › USB access setup* installs it
  (it asks for your password) or shows the commands to run yourself.
* **Overcurrent:** the programmer cut the power. Check that the chip is the right way round, at
  the lever end, and that the right device is selected.
* **Reads that differ, or ID bits that come and go:** clean the chip's pins (a pencil eraser
  works) and the socket.
* **Verify fails at the same address after programming an EPROM:** it probably wasn't fully
  erased. Erase it again for longer.

## Files the app keeps

In `~/.local/share/tl866-gui/`:

* `history.log`: every program and erase, with the result.
* `osccal_log.csv`: every PIC OSCCAL and BG value read.
* `infoic_osc.xml`: a private copy of the chip list used to read the PIC calibration word.

## Run from source

```
bash run.sh                             # start the app (needs minipro installed)
bash install-launcher.sh                # optional: add "TL866 Programmer" to the menu
bash flatpak/build-flatpak.sh           # build the Flatpak bundle yourself
bash update-minipro.sh                  # move the Flatpak to the newest minipro release
```

## Licenses

* This app: GPL-3.0-or-later (see `LICENSE`).
* The Flatpak includes **minipro 0.7.4** (GPL-3.0-or-later), built unmodified from
  <https://gitlab.com/DavidGriffith/minipro> tag `0.7.4`, with its `infoic.xml` and
  `logicic.xml` chip lists. Its source is at that address and in `flatpak/io.github.hobbywerks.tl866-gui.yml`.
* PySide6 and Qt are LGPL-3.0. The KDE runtime comes from Flathub.
* The manufacturer logos in `logos/` are not covered by the GPL (see *Trademarks*).

## Trademarks

All manufacturer names and logos shown in this application are trademarks of their respective
owners. They are used only to identify the manufacturers of supported devices, and their use does
not imply any affiliation with or endorsement by those companies. If you own one of these marks
and would like it removed, please
[open an issue on this repository](https://github.com/hobbywerks/tl866-gui/issues) and it will be
removed promptly.

<!-- github-only -->
---
*Curious about the names in the chip list? [Where did all the chip makers go?](docs/MANUFACTURERS.md)*
<!-- /github-only -->
