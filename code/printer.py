# -*- coding: utf-8 -*-
"""Sends lines to a USB receipt printer (ESC/POS, 80 mm) without a Windows printer driver: it writes straight to
   the 'USB Printing Support' device. NOT YET TRIED WITH A REAL PRINTER.
   python printer.py                         says whether a printer is found
   python printer.py test                    prints a short sample
   python printer.py reprint shots/log.jsonl prints the lines of a saved run again
   python printer.py preview shots/log.jsonl saves the same thing as a picture (paper_preview.png), no printer needed
   python printer.py text shots/log.jsonl    saves the same thing as plain text (record.txt), laid out like the paper
"""
import sys, io, json, ctypes, winreg, unicodedata
from ctypes import wintypes
from PIL import Image, ImageDraw, ImageFont, ImageOps
GUID = '{28d78fad-5a12-11d1-ae5b-0000f803a8c2}'      # USB printers
WIDTH = 576                                           # dots across 80 mm paper
MARGIN = 8; SIZE = 26; LEAD = 36; SMALL = 18; GAP = 20   # type size, line height, time size, space after an entry
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.CloseHandle.argtypes = [wintypes.HANDLE]

def find():
    """Path of the first USB printer that is plugged in and switched on, or None."""
    try: k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SYSTEM\\CurrentControlSet\\Control\\DeviceClasses\\' + GUID)
    except OSError: return None
    i = 0
    while True:
        try: name = winreg.EnumKey(k, i)
        except OSError: return None
        i += 1
        path = '\\\\?\\' + name[4:]                   # the registry key is named after the device path
        h = k32.CreateFileW(path, 0x40000000, 3, None, 3, 0, None)
        if h and h != wintypes.HANDLE(-1).value: k32.CloseHandle(h); return path   # it opens = it is plugged in and on

def raw(data, path=None):
    path = path or find()
    if not path: raise OSError('no USB receipt printer found')
    h = k32.CreateFileW(path, 0x40000000, 3, None, 3, 0, None)
    if not h or h == wintypes.HANDLE(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    try:
        n = wintypes.DWORD()
        if not k32.WriteFile(h, data, len(data), ctypes.byref(n), None): raise ctypes.WinError(ctypes.get_last_error())
    finally: k32.CloseHandle(h)

def _font(text, size):
    latin = all(ord(c) < 0x250 for c in text)
    return ImageFont.truetype('C:\\Windows\\Fonts\\' + ('consola.ttf' if latin else 'msyh.ttc'), size)

def bitmap(text, right=False, t=None):
    """One entry as a picture: the sentence wrapped to the paper width, set to the left or to the right edge,
       the time under it in small type. Printing pictures means any script prints and the type is ours to choose."""
    f = _font(text, SIZE); rows = []; cur = ''
    for word in text.split():
        s = (cur + ' ' + word).strip()
        if cur and f.getlength(s) > WIDTH - 2 * MARGIN: rows.append(cur); cur = word
        else: cur = s
    rows.append(cur)
    im = Image.new('L', (WIDTH, LEAD * len(rows) + (SMALL + 8 if t else 0) + GAP), 255); d = ImageDraw.Draw(im)
    def put(s, y, font): d.text((WIDTH - MARGIN - font.getlength(s) if right else MARGIN, y), s, font=font, fill=0)
    for i, r in enumerate(rows): put(r, i * LEAD, f)
    if t: put(t, len(rows) * LEAD + 2, _font(t, SMALL))
    return im

COLS = int((WIDTH - 2 * MARGIN) // ImageFont.truetype('C:\\Windows\\Fonts\\consola.ttf', SIZE).getlength('M'))   # letters across the paper

def _wide(s): return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)

def text(said, right=False, t=None, gap=False):
    """The same entry as plain text, as wide as the paper: for the written record of a run."""
    rows = []; cur = ''
    for word in said.split():
        s = (cur + ' ' + word).strip()
        if cur and _wide(s) > COLS: rows.append(cur); cur = word
        else: cur = s
    rows.append(cur)
    if t: rows.append(t)
    if right: rows = [' ' * max(0, COLS - _wide(r)) + r for r in rows]
    return ('\n\n' if gap else '') + '\n'.join(rows) + '\n\n'

def _send(im, path=None):
    im = ImageOps.invert(im).convert('1'); w, h = im.size
    raw(b'\x1dv0\x00' + bytes([w // 8 % 256, w // 8 // 256, h % 256, h // 256]) + im.tobytes(), path)

def entry(text, right=False, t=None, path=None): _send(bitmap(text, right, t), path)
def init(path=None): raw(b'\x1b@', path)
def feed(n=1, path=None): raw(b'\n' * n, path)

def _lines(file):
    for row in io.open(file, encoding='utf-8'):
        e = json.loads(row)
        if e.get('kind') == 'line': yield e

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); p = find(); a = sys.argv[1:]
    print('printer:', p or 'none found (plugged in by USB and switched on?)')
    if a[:1] == ['preview']:
        ims = []
        for e in _lines(a[1]):
            if e.get('gap'): ims.append(Image.new('L', (WIDTH, 60), 255))
            ims.append(bitmap(e['said'], e['win'] == 'right', e['t'][11:]))
        out = Image.new('L', (WIDTH, sum(i.height for i in ims) + 40), 255); y = 20
        for i in ims: out.paste(i, (0, y)); y += i.height
        out.save('paper_preview.png'); print('saved paper_preview.png,', len(ims), 'entries,', round(out.height / 8), 'mm of paper')
    if a[:1] == ['text']:
        with io.open('record.txt', 'w', encoding='utf-8') as f:
            f.write('\ufeff'); n = 0
            for e in _lines(a[1]): f.write(text(e['said'], e['win'] == 'right', e['t'][11:], e.get('gap'))); n += 1
        print('saved record.txt,', n, 'lines')
    if p and a[:1] == ['test']:
        init(p); entry('how to take a screenshot on windows', False, '09:17:03', p)
        entry('on windows 11', True, '09:17:13', p); entry('emotional intelligence 中文', False, '09:17:19', p); feed(4, p); print('sent a sample')
    if p and a[:1] == ['reprint']:
        n = 0; init(p)
        for e in _lines(a[1]):
            if e.get('gap'): feed(2, p)
            entry(e['said'], e['win'] == 'right', e['t'][11:], p); n += 1
        feed(4, p); print('sent', n, 'lines')
