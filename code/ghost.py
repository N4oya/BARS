# -*- coding: utf-8 -*-
"""Keyboard 'ghost typist' for Chrome address bars (Windows). Only types when the target window is in front."""
import ctypes, time, sys
from ctypes import wintypes
u32 = ctypes.WinDLL('user32', use_last_error=True)
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception: u32.SetProcessDPIAware()

ULONG_PTR = ctypes.c_size_t
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD), ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ULONG_PTR)]
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ULONG_PTR)]
class _U(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT)]
class INPUT(ctypes.Structure):
    _fields_ = [('type', wintypes.DWORD), ('u', _U)]
u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]

VK = dict(CTRL=0x11, ALT=0x12, L=0x4C, A=0x41, C=0x43, DOWN=0x28, UP=0x26, END=0x23, ESC=0x1B, RIGHT=0x27, ENTER=0x0D, BACK=0x08, DELETE=0x2E, LEFT=0x25)
EXT = {0x28, 0x26, 0x23, 0x27, 0x2E, 0x25}

PACE = 1.0     # 1 = careful; smaller = shorter pauses between key events

def _send(vk=0, scan=0, flags=0):
    i = INPUT(type=1); i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    u32.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))

def key(name, hold=None):
    vk = VK[name]; ext = 1 if vk in EXT else 0
    if hold: _send(VK[hold]); time.sleep(0.03 * PACE)
    _send(vk, 0, ext); time.sleep(0.03 * PACE); _send(vk, 0, ext | 2)
    if hold: time.sleep(0.03 * PACE); _send(VK[hold], 0, 2)
    time.sleep(0.06 * PACE)

def char(ch):
    raw = ch.encode('utf-16-le')
    for i in range(0, len(raw), 2):
        unit = int.from_bytes(raw[i:i+2], 'little')
        _send(0, unit, 4); _send(0, unit, 4 | 2)

# ---- windows
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def windows():
    out = []
    def cb(h, _):
        if u32.IsWindowVisible(h):
            n = u32.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1); u32.GetWindowTextW(h, b, n + 1)
                c = ctypes.create_unicode_buffer(64); u32.GetClassNameW(h, c, 64)
                out.append((h, b.value, c.value))
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    return out

def find(title_starts):
    for h, t, c in windows():
        if c == 'Chrome_WidgetWin_1' and t.startswith(title_starts): return h
    return None

def front(): return u32.GetForegroundWindow()
def cursor():
    p = wintypes.POINT(); u32.GetCursorPos(ctypes.byref(p)); return (p.x, p.y)
def title(h):
    b = ctypes.create_unicode_buffer(512); u32.GetWindowTextW(h, b, 512); return b.value

class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
def idle():
    """Seconds since the last key press or mouse movement on this computer."""
    li = LASTINPUTINFO(); li.cbSize = ctypes.sizeof(li); u32.GetLastInputInfo(ctypes.byref(li))
    return ((k32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0

def focus(h, tries=5):
    for _ in range(tries):
        if front() == h: return True
        _send(VK['ALT']); _send(VK['ALT'], 0, 2)      # lets a background process take the foreground
        u32.ShowWindow(h, 9); u32.SetForegroundWindow(h); time.sleep(0.25 * PACE)
    return front() == h

def place(h, x, y, w, hgt): u32.MoveWindow(h, x, y, w, hgt, True)
def screen(): return u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)

# ---- clipboard (text only)
u32.GetClipboardData.restype = ctypes.c_void_p
k32.GlobalLock.restype = ctypes.c_void_p; k32.GlobalLock.argtypes = [ctypes.c_void_p]
k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
k32.GlobalAlloc.restype = ctypes.c_void_p; k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
u32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
def clip_get():
    for _ in range(10):
        if u32.OpenClipboard(0): break
        time.sleep(0.05)
    else: return None
    try:
        h = u32.GetClipboardData(13)
        if not h: return ''
        p = k32.GlobalLock(h); s = ctypes.wstring_at(p); k32.GlobalUnlock(h); return s
    finally: u32.CloseClipboard()
def clip_set(s):
    for _ in range(10):
        if u32.OpenClipboard(0): break
        time.sleep(0.05)
    else: return
    try:
        u32.EmptyClipboard()
        data = (s + '\0').encode('utf-16-le')
        h = k32.GlobalAlloc(0x0002, len(data)); p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data)); k32.GlobalUnlock(h); u32.SetClipboardData(13, h)
    finally: u32.CloseClipboard()

class NotInFront(Exception): pass
def guard(h):
    if front() != h: raise NotInFront()
