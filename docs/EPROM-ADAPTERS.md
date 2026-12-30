# 16-bit EPROM adapters (27C400 to 27C322)

*This works with the TL866A and TL866CS only for now.* The T48, T56 and T76 chip lists have their
own entries for the 27C400 and 27C800.

The 27C400, 27C800, 27C160 and 27C322 are 16-bit UV EPROMs that aren't in minipro's TL866A/CS
chip list. TL866 Programmer handles them through any of the common 48-pin "27C4096-style"
adapters (the mafe72 27C160 adapter, the retro-spektro adapter, Digicool's and others). There's
no new hardware: the app runs each 512 KB part of the chip (a *bank*) as a 27C4096 and asks you
to change the adapter's bank setting in between. You open and save the whole ROM image as one
file, and the app does the banking: there's no need to split the image into 512 KB pieces or
join them again after reading.

| Chip | Size | Word addresses | File bytes | Banks |
|---|---|---|---|---|
| 27C400 | 512 KB (256K × 16) | 000000–03FFFF | 000000–07FFFF | 1 |
| 27C800 | 1 MB (512K × 16) | 000000–07FFFF | 000000–0FFFFF | 2 |
| 27C160 | 2 MB (1M × 16) | 000000–0FFFFF | 000000–1FFFFF | 4 |
| 27C322 | 4 MB (2M × 16) | 000000–1FFFFF | 000000–3FFFFF | 8 |

The chip and the hex view count in 16-bit words, so a word address is half the file's byte
offset. Bank 1 is the first 512 KB: words 000000–03FFFF, file bytes 000000–07FFFF. Bank 2 is
the second (words 040000–07FFFF, file bytes 080000–0FFFFF), and so on. The *Banks* box shows
word addresses.

![A 27C160 with bank 1 read into the buffer and both reads matching](screenshots/27c160-adapter.png)

## Setting up

1. Select the chip in the app (they're listed under **EPROM adapter** in the chip picker), *then*
   fit it in the adapter: in the lowest position of the adapter's socket, pin 1 toward the lever,
   unless the adapter's own instructions say otherwise.
2. Set the adapter's **mode switch**. The 27C322 uses its own position; the 27C400, 27C800 and
   27C160 use the other one. You set it once. The app reminds you when you change between the
   27C322 and the other chips.
3. Put the adapter in the TL866's socket at the lever end and close the lever.

The chip's ID can't be read through the adapter, so the ID check is off for these chips.

## Reading, verifying, blank checking and programming

**Read**, **Verify**, **Blank check** and **Program** each work through all the banks as one
job, with one progress bar and one result. Before each bank the app asks you to set the adapter
to that bank, for example: "Set the adapter to bank 3 of 8 (the third 512 KB: words
080000–0BFFFF, file bytes 100000–17FFFF), then press Continue." **Cancel** stops cleanly. If
something fails, the job stops and names the bank.

Adapters label their banks differently: the mafe72 adapter uses DIP switches marked "part 001" to
"part 008", the retro-spektro adapter a rotary selector R = 0 to 7, Digicool's a rotary "Bank
Select". Bank 1 is usually R=0 or "part 001". Follow the adapter's own table.

* **Program** blank-checks each bank just before writing it. That's the main safety net: if the
  bank setting wasn't changed, the bank you just wrote isn't blank, so the app stops before
  overwriting anything and lets you set the right bank and try again. Each bank is verified as
  it's written.
* **Read** compares each bank with the one before. If they're the same (and not blank), it asks
  whether the bank setting was changed: read the bank again, or keep it if the chip holds
  repeated copies of a smaller image. With **Read twice and compare** on, each bank is read
  twice, which catches loose contacts. A chip with a bad contact can give data that looks
  plausible but is wrong.
* **When a bank doesn't verify**, the app reads it again at once and works out why: the chip
  matches another bank of the buffer (the adapter is set to that bank), an address or data line
  reads wrong all the time (a pin that isn't making contact), the chip gives different data each
  time (a bad contact), or the bank really differs. A one-off failure, where the second read
  matches, is almost always a moment of bad contact. You can then verify the bank again without
  starting over. When it happens during Program and some cells didn't take the data, you can
  write that bank again over itself: choose it under *Banks* and untick the blank check.
* **Banks** (next to *Read twice and compare*): choose one bank to redo just that bank. The rest
  of the buffer is left as it is.

### Files smaller than the chip

When the file is smaller than the chip, the Program dialog offers:

* **Program once, leave the rest blank** (the default): only the banks the file covers are
  written, so a 1 MB image on a 27C322 takes 2 banks, not 8.
* **Fill the chip with copies**: the image is repeated to the end of the chip, and every bank is
  written.

When a file's header gives its ROM range, the app shows it when you open the file, so you can
see the image's real size.

### Voltages

The Program dialog starts at **VPP 12.5 V** and a **50 µs** pulse, the values in these chips'
datasheets. (minipro's own values are the 27C4096's: 13.5 V and 100 µs.) Some older chips, such
as 27C400s from before 2000, specify a 100 µs pulse; check the datasheet for your chip. The
settings you pick are used for every bank and remembered for each chip.

## Byte order

minipro's 16-bit buffers are low byte first. Genuine dumps of these chips are already in that
order and go in as they are. Many ROM images, though, are stored high byte first, as the CPU
sees them, and have to be byte-swapped before burning. When you open a file for one of these
chips, the app checks it and suggests what to do:

* **A known header** that reads normally means the file is stored high byte first: the app
  suggests swapping. If the header only reads with each pair of bytes swapped, the file is
  already in EPROM order and goes in as it is.
* **A known first word**, or version text that reads normally, is checked the same way.
* **A copier header:** a file that's 512 bytes over a multiple of 1 KB usually starts with a
  copier header, which doesn't belong on the EPROM. The app offers to remove it.
* **Interleaved files** (stored in 16 KB blocks with the odd and even bytes apart) can't be
  burned as they are. The app offers to convert them to a plain image.
* **Anything else:** if text in the image reads normally in the hex view, it's probably stored
  high byte first and may need swapping. *File › Swap the bytes of each word* swaps the whole
  buffer.

Swapping happens only when loading; the file itself isn't changed. When you save a read as a
binary file, the app asks whether to save it in EPROM order (as on the chip) or CPU order (high
byte first, what emulators and most ROM tools expect for such images).

### 32-bit images (HI and LO chips)

A 32-bit ROM image can be split into the two 16-bit chips a board uses for it, usually labelled
HI and LO: in the Load options, choose *Bytes 0–1 of every 4* for one chip and *Bytes 2–3 of
every 4* for the other. In an image stored high byte first (68000-family systems), bytes 0–1 are
the HI half. The byte-order check above still applies: any swap is done on the whole image
before it's split, so each half comes out in the order the chip needs.

## About the adapters

* The [mafe72 adapter](https://github.com/mafe72/27c160-tl866-adapter) is open hardware (GPL v3).
  Its A18–A20 lines have 10 kΩ pull-ups and the DIP switches pull them to ground, so a switch
  that's ON is an address bit of 0: bank 1 is all switches ON. The README's table prints "1" for
  a switch that's ON, which reads backwards as address bits; the pictures are right.
* On that adapter, the 27C322 mode switch routes the shared pin (A20 on the 27C322, VPP on the
  others) and a transistor turns the 27C4096's VPP into the 27C322's combined /OE-VPP signal (low
  for reading, VPP for programming).
