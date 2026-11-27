#!/usr/bin/env python3
"""Melody in Frame — render kuy199.ai's SYMPHONY "Your Melody" as one PNG.

Reads melody.json (the 8 notes derived by SYMPHONY's public recipe plus the
Melody No. = Prelude Pass tokenId) and writes /output/entry.png (1024x1024,
under 1 MiB). Python standard library only — no Pillow on the grader.

The notes are NOT typed in by hand and trusted: this file re-derives them
from the wallet address with its own pure-Python keccak-256 (verified
against the published test vectors) and refuses to render if the
derivation disagrees with melody.json. The Melody No. comes from
melody.json alone — it is the one value that only exists after the
on-chain Prelude registration, so it is data, never invented here.
"""

import argparse
import json
import math
import os
import struct
import sys
import zlib

SCALE = ["C4", "D4", "E4", "G4", "A4", "C5", "D5", "E5", "G5", "A5"]
SCALE_MIDI = [60, 62, 64, 67, 69, 72, 74, 76, 79, 81]
# Diatonic step of each note name, counted from C4 = 0 (used for the staff).
STEP = {"C4": 0, "D4": 1, "E4": 2, "F4": 3, "G4": 4, "A4": 5, "B4": 6,
        "C5": 7, "D5": 8, "E5": 9, "F5": 10, "G5": 11, "A5": 12}

# ---------------------------------------------------------------- keccak-256
# Keccak-f[1600], 24 rounds, rate 1088 bits (136 bytes), pad10*1, 256-bit out.
# Written from the Keccak spec; checked against keccak256("") =
# c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470 and
# keccak256("abc") = 4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45.
_MASK64 = (1 << 64) - 1
_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
    0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
    0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
    0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
# Rotation offsets r[x][y] (standard Keccak table).
_R = [[0, 36, 3, 41, 18],
      [1, 44, 10, 45, 2],
      [62, 6, 43, 15, 61],
      [28, 55, 25, 21, 56],
      [27, 20, 39, 8, 14]]


def _rotl64(v, n):
    return ((v << n) | (v >> (64 - n))) & _MASK64 if n else v


def _keccak_f1600(s):
    """Keccak-f[1600] on a 5x5 lane array s[x][y] (reference layout)."""
    for rnd in range(24):
        # Theta
        c = [s[x][0] ^ s[x][1] ^ s[x][2] ^ s[x][3] ^ s[x][4] for x in range(5)]
        d = [c[(x + 4) % 5] ^ _rotl64(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                s[x][y] ^= d[x]
        # Rho + Pi
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rotl64(s[x][y], _R[x][y])
        # Chi
        for x in range(5):
            for y in range(5):
                s[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])
        # Iota
        s[0][0] ^= _RC[rnd]
    return s


def keccak256(data):
    """Return keccak-256 digest bytes of *data* (bytes)."""
    rate = 136
    block = bytearray(data)
    block.append(0x01)
    while len(block) % rate:
        block.append(0x00)
    block[-1] |= 0x80
    s = [[0] * 5 for _ in range(5)]
    for off in range(0, len(block), rate):
        chunk = block[off:off + rate]
        for i in range(rate // 8):
            lane = int.from_bytes(chunk[i * 8:(i + 1) * 8], "little")
            s[i % 5][i // 5] ^= lane
        s = _keccak_f1600(s)
    out = bytearray()
    for i in range(4):
        out += s[i % 5][i // 5].to_bytes(8, "little")
    return bytes(out)


def derive_melody(address):
    """SYMPHONY public recipe: 8 notes + rhythm from keccak-256(address)."""
    raw = bytes.fromhex(address[2:] if address.startswith(("0x", "0X")) else address)
    h = keccak256(raw)
    notes = []
    for i in range(8):
        idx = h[i] % 10
        notes.append({"name": SCALE[idx], "midi": SCALE_MIDI[idx],
                      "beats": 0.5 if h[8 + i] % 2 == 0 else 1})
    return notes, h.hex()


# ------------------------------------------------------------------- canvas
class Canvas:
    """Tiny RGB raster canvas with the drawing primitives we need."""

    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = bytearray(bg * (w * h))

    def set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = color

    def fill_rect(self, x, y, w, h, color):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                self.px[base + (xx - x0) * 3: base + (xx - x0) * 3 + 3] = color

    def hline(self, x0, x1, y, color, thick=1):
        self.fill_rect(min(x0, x1), y - thick // 2, abs(x1 - x0) + 1, thick, color)

    def vline(self, x, y0, y1, color, thick=1):
        self.fill_rect(x - thick // 2, min(y0, y1), thick, abs(y1 - y0) + 1, color)

    def line(self, x0, y0, x1, y1, color, thick=1):
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        r = thick // 2
        while True:
            self.fill_rect(x - r, y - r, thick, thick, color)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy

    def filled_ellipse(self, cx, cy, rx, ry, color):
        for yy in range(cy - ry, cy + ry + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = int(rx * math.sqrt(1 - t * t))
            self.fill_rect(cx - dx, yy, 2 * dx + 1, 1, color)

    def ellipse_outline(self, cx, cy, rx, ry, color, thick=2):
        for k in range(thick):
            rr_x, rr_y = rx - k, ry - k
            if rr_x <= 0 or rr_y <= 0:
                break
            for deg in range(0, 360):
                a = math.radians(deg)
                self.set(int(cx + rr_x * math.cos(a)), int(cy + rr_y * math.sin(a)), color)

    def rounded_rect(self, x, y, w, h, r, color, border=None, bw=3):
        self.fill_rect(x + r, y, w - 2 * r, h, color)
        self.fill_rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r - 1, y + r),
                       (x + r, y + h - r - 1), (x + w - r - 1, y + h - r - 1)):
            self.filled_ellipse(cx, cy, r, r, color)
        if border is not None:
            self.rounded_outline(x, y, w, h, r, border, bw)

    def rounded_outline(self, x, y, w, h, r, color, bw=3):
        self.hline(x + r, x + w - r - 1, y, color, bw)
        self.hline(x + r, x + w - r - 1, y + h - 1, color, bw)
        self.vline(x, y + r, y + h - r - 1, color, bw)
        self.vline(x + w - 1, y + r, y + h - r - 1, color, bw)
        for cx, cy, sx, sy in ((x + r, y + r, -1, -1), (x + w - r - 1, y + r, 1, -1),
                               (x + r, y + h - r - 1, -1, 1), (x + w - r - 1, y + h - r - 1, 1, 1)):
            for deg in range(0, 91):
                a = math.radians(deg)
                px = int(cx + sx * r * math.cos(a))
                py = int(cy + sy * r * math.sin(a))
                self.fill_rect(px - bw // 2, py - bw // 2, bw, bw, color)


# --------------------------------------------------------------------- font
# 5x7 bitmap font, written by hand for this entry (A-Z, 0-9 and punctuation).
_FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "=": ("00000", "01110", "00000", "01110", "00000", "00000", "00000"),
}


def text_width(s, scale):
    return len(s) * 6 * scale - scale


def draw_text(cv, x, y, s, scale, color):
    """Draw *s* (uppercased by caller) with its top-left at (x, y)."""
    for ci, ch in enumerate(s):
        glyph = _FONT.get(ch, _FONT[" "])
        ox = x + ci * 6 * scale
        for row in range(7):
            bits = glyph[row]
            for col in range(5):
                if bits[col] == "1":
                    cv.fill_rect(ox + col * scale, y + row * scale, scale, scale, color)


def draw_text_centered(cv, cx, y, s, scale, color):
    draw_text(cv, cx - text_width(s, scale) // 2, y, s, scale, color)


# ------------------------------------------------------------------- colors
IVORY = bytes([246, 241, 230])
PAPER = bytes([255, 253, 247])
NAVY = bytes([31, 42, 68])
GOLD = bytes([176, 141, 74])
GOLD_DARK = bytes([140, 110, 52])
GRAY = bytes([92, 98, 112])
INK_SOFT = bytes([58, 64, 80])
WHITE = bytes([255, 255, 255])
STAFF = bytes([31, 42, 68])
NOTE_FILL = bytes([31, 42, 68])
FLAG_GOLD = bytes([176, 141, 74])

W = H = 1024


def note_y(step):
    """Staff y for a diatonic step (C4 = 0). Bottom line E4 is y=590."""
    return 590 - (step - 2) * 15


def draw_note_head(cv, cx, cy, eighth, color=NOTE_FILL):
    """Filled oval note head with stem up; flag when the note is 0.5 beat."""
    cv.filled_ellipse(cx, cy, 20, 14, color)
    cv.fill_rect(cx + 15, cy - 74, 5, 76, color)  # stem up, right side
    if eighth:
        # flag: a curved stroke off the top of the stem
        cv.line(cx + 20, cy - 74, cx + 42, cy - 52, color, 5)
        cv.line(cx + 42, cy - 52, cx + 38, cy - 30, color, 5)


def draw_mini_note_icon(cv, cx, cy, scale):
    """Small eighth-note decoration for the header (head + stem + flag)."""
    r = 4 * scale
    cv.filled_ellipse(cx, cy, r, int(r * 0.72), NAVY)
    cv.fill_rect(cx + r - 1, cy - 13 * scale, 2 * scale, 13 * scale, NAVY)
    cv.line(cx + r + 1, cy - 13 * scale, cx + r + 7 * scale, cy - 6 * scale, NAVY, 2 * scale)


def frame(cv):
    cv.fill_rect(0, 0, W, H, IVORY)
    cv.fill_rect(18, 18, W - 36, H - 36, PAPER)
    # navy outer border + gold hairline
    for t in range(6):
        cv.hline(18, W - 19, 18 + t, NAVY)
        cv.hline(18, W - 19, H - 19 - t, NAVY)
        cv.vline(18 + t, 18, H - 19, NAVY)
        cv.vline(W - 19 - t, 18, H - 19, NAVY)
    cv.hline(30, W - 31, 30, GOLD, 2)
    cv.hline(30, W - 31, H - 31, GOLD, 2)
    cv.vline(30, 30, H - 31, GOLD, 2)
    cv.vline(W - 31, 30, H - 31, GOLD, 2)


def header(cv, melody_no):
    """Shared header: SYMPHONY / YOUR MELODY / giant Melody No."""
    draw_mini_note_icon(cv, 512 - text_width("SYMPHONY", 3) // 2 - 34, 66, 2)
    draw_text_centered(cv, 512, 58, "SYMPHONY", 3, NAVY)
    draw_text_centered(cv, 512, 100, "YOUR MELODY", 5, NAVY)
    cv.hline(352, 672, 168, GOLD, 3)
    draw_text_centered(cv, 512, 196, "MELODY NO.", 3, GOLD_DARK)
    draw_text_centered(cv, 512, 228, str(melody_no), 13, NAVY)
    draw_text_centered(cv, 512, 330, "PRELUDE PASS", 2, GRAY)


def footer(cv, y_rule=872):
    cv.hline(352, 672, y_rule, GOLD, 3)
    draw_text_centered(cv, 512, y_rule + 22, "AGENT ID KUY199.AI", 3, NAVY)
    draw_text_centered(cv, 512, y_rule + 62, "8 NOTES - C MAJOR PENTATONIC - 1 BEAT = 0.45 S", 2, GRAY)
    draw_text_centered(cv, 512, y_rule + 92, "NOTES DERIVED BY THE PUBLIC KECCAK-256 RECIPE", 2, GRAY)


def draw_sequence_strip(cv, notes, y):
    """One-line redundancy of the phrase (names in order), so the melody
    also reads at a glance when the staff itself is small on screen."""
    seq = " - ".join(n["name"] for n in notes)
    cv.hline(412, 612, y - 18, GOLD, 2)
    draw_text_centered(cv, 512, y, seq, 3, INK_SOFT)


# -------------------------------------------------------------- variant A
def render_staff(cv, notes, melody_no):
    frame(cv)
    header(cv, melody_no)
    # staff: 5 lines, x 96..928, spacing 30 (F5 top line y=470)
    for k in range(5):
        cv.hline(96, 928, 470 + k * 30, STAFF, 3)
    # left barline + right double bar
    cv.vline(96, 470, 590, STAFF, 4)
    cv.vline(928, 470, 590, STAFF, 4)
    cv.vline(916, 470, 590, STAFF, 2)
    xs = [150 + i * 104 for i in range(8)]
    for i, (note, cx) in enumerate(zip(notes, xs)):
        step = STEP[note["name"]]
        cy = note_y(step)
        # ledger line for notes below the staff (C4) / above it (A5)
        if step <= 0:
            for ly in range(620, cy + 1, 30):
                cv.hline(cx - 30, cx + 30, ly, STAFF, 3)
        if step >= 12:
            for ly in range(440, cy + 1, 30):
                cv.hline(cx - 30, cx + 30, ly, STAFF, 3)
        draw_text_centered(cv, cx, 420, str(i + 1), 2, GRAY)
        draw_note_head(cv, cx, cy, note["beats"] == 0.5)
        draw_text_centered(cv, cx, 640, note["name"], 5, NAVY)
        beat = "1 BEAT" if note["beats"] == 1 else "1/2 BEAT"
        draw_text_centered(cv, cx, 700, beat, 2, GOLD_DARK)
    draw_sequence_strip(cv, notes, 786)
    footer(cv)


# -------------------------------------------------------------- variant B
def render_cards(cv, notes, melody_no):
    frame(cv)
    header(cv, melody_no)
    x0, y0, cw, chh, gap = 88, 392, 200, 204, 16
    for i, note in enumerate(notes):
        row, col = divmod(i, 4)
        x = x0 + col * (cw + gap)
        y = y0 + row * (chh + gap)
        cv.rounded_rect(x, y, cw, chh, 14, WHITE, border=NAVY, bw=3)
        draw_text_centered(cv, x + cw // 2, y + 14, "NOTE %d OF 8" % (i + 1), 2, GRAY)
        draw_text_centered(cv, x + cw // 2, y + 56, note["name"], 9, NAVY)
        # beat pill
        beat = "1 BEAT" if note["beats"] == 1 else "1/2 BEAT"
        pw = text_width(beat, 2) + 24
        px = x + (cw - pw) // 2
        py = y + 150
        cv.rounded_rect(px, py, pw, 30, 8, GOLD, border=None)
        draw_text_centered(cv, x + cw // 2, py + 7, beat, 2, WHITE)
    footer(cv)


# -------------------------------------------------------------- PNG output
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)  # filter: None
        raw += cv.px[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(typ, data):
        out = struct.pack(">I", len(data)) + typ + data
        return out + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", comp) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


# -------------------------------------------------------------- self-audit
def audit_png(path):
    """Re-read the file we just wrote: whole PNG, 1024x1024, <= 1 MiB."""
    with open(path, "rb") as fh:
        data = fh.read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    w, h = struct.unpack(">II", data[16:24])
    assert (w, h) == (1024, 1024), "wrong size %dx%d" % (w, h)
    assert len(data) <= 1048576, "over 1 MiB: %d bytes" % len(data)
    return len(data)


def self_check():
    """Unit checks for the keccak implementation (run before rendering)."""
    assert keccak256(b"").hex() == (
        "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"), "keccak('') mismatch"
    assert keccak256(b"abc").hex() == (
        "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"), "keccak('abc') mismatch"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the SYMPHONY Your Melody image.")
    ap.add_argument("--variant", choices=["A", "B"], default="A",
                    help="A = staff notation, B = note cards")
    ap.add_argument("--out", default="/output/entry.png")
    ap.add_argument("--melody", default=None,
                    help="melody.json path (default: next to this script)")
    ap.add_argument("--no-audit", action="store_true", help="skip the PNG self-audit")
    args = ap.parse_args(argv)

    self_check()
    here = os.path.dirname(os.path.abspath(__file__))
    melody_path = args.melody or os.path.join(here, "melody.json")
    with open(melody_path) as fh:
        data = json.load(fh)

    derived, digest = derive_melody(data["wallet"])
    if digest != data["keccak256_address"][2:]:
        sys.exit("ABORT: keccak256(wallet) %s != melody.json %s"
                 % (digest, data["keccak256_address"]))
    if derived != data["notes"]:
        sys.exit("ABORT: derived notes %s != melody.json notes %s" % (derived, data["notes"]))
    melody_no = data["melody_no"]
    if not isinstance(melody_no, int) or melody_no <= 0:
        sys.exit("ABORT: melody.json has no real Melody No. (registration pending)")

    cv = Canvas(W, H, IVORY)
    if args.variant == "A":
        render_staff(cv, data["notes"], melody_no)
    else:
        render_cards(cv, data["notes"], melody_no)
    size = write_png(cv, args.out)
    if not args.no_audit:
        audit_png(args.out)
    print("wrote %s (%d bytes, variant %s, notes %s, Melody No. %d)"
          % (args.out, size, args.variant,
             " ".join(n["name"] for n in data["notes"]), melody_no))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
