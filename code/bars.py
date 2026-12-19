# -*- coding: utf-8 -*-
"""Two address bars that autocomplete each other. Two windows, the same page under two names: URLbar1 and URLbar2.
   python bars.py                          THE PIECE: someone types a few words in either bar and lets go;
                                           the two bars go on until Ctrl+C in this terminal
   python bars.py lines=200                the same, stops by itself after 200 lines
   python bars.py hours=3                  the same, stops by itself after three hours (also minutes=20)
   python bars.py hours=3 paper=1          three hours, but only the first hour goes to the printer
   python bars.py start="how to " hours=3 paper=1         the same without a person: the program types the first words
   Every run writes shots/record.txt: all its lines as plain text, laid out like the paper.
   python bars.py run 15 "how to "         a test without a person: fifteen lines from the given words
   other options:  profile=empty (an empty test profile instead of the signed-in Chrome profile)
                   blank (no lines on the pages)   slow (the earlier pace, about 7 s a line)
                   rec (save shots/run.gif, short tests only)
"""
import sys, os, re, time, json, random, threading, subprocess, http.server, datetime, io, shutil, socket, ctypes, queue
from ctypes import wintypes
import ghost, printer
from PIL import ImageGrab
ROOT = os.path.dirname(os.path.abspath(__file__))
NAMES = ['URLbar1', 'URLbar2']        # left and right window: tab title, and (in small letters) the address
PORT = 80                             # 80 keeps the address clean (name.localhost); falls back to 8770 if taken
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = 'Default'   # profile folder of the normal Chrome: Default = the one signed in with the school account. None = an empty test profile
LOG = []          # every line said: dict(t, win, typed, said, gap)
STATE = dict(frames=[], rec=False, prn=None, prn_err=False, show=True, paper_until=None, paper_off=False)
BACK = 5                          # seconds without a hand before a page someone went to gives way to the lines again
STILL = 7                         # seconds without mouse or keyboard before the bars go on (next line 2 s later)
# pace: seconds per typed letter (from, to), wait for the suggestions, pause after the Down key, rest after a line
FAST = dict(letter=(0.028, 0.052), think=0.75, down=0.10, rest=0.45, keys=0.3)     # about 2.4 s a line
SLOW = dict(letter=(0.07, 0.16), think=1.6, down=0.45, rest=0.8, keys=1.0)
P = dict(FAST)
PAPER = queue.Queue()             # the printer gets its lines from its own thread, so it never holds up the typing

# ---------- the page + the lines it may show
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split('?')[0].strip('/')
        if p == 'log.json':
            body = json.dumps(dict(n=len(LOG), show=STATE['show'], lines=LOG[-60:]), ensure_ascii=False).encode('utf-8')
            ct = 'application/json'
        elif p == '':
            host = (self.headers.get('Host') or '').split(':')[0].split('.')[0].lower()
            i = 1 if host == NAMES[1].lower() else 0
            body = io.open(os.path.join(ROOT, 'pages', 'page.html'), encoding='utf-8').read().replace('{{NAME}}', NAMES[i]).replace('{{SIDE}}', ('left', 'right')[i]).encode('utf-8')
            ct = 'text/html; charset=utf-8'
        else: self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type', ct); self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
def serve():
    global PORT
    try: s = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H)
    except OSError: PORT = 8770; s = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
def address(i): return NAMES[i].lower() + '.localhost' + ('' if PORT == 80 else ':%d' % PORT)

# ---------- windows
def chrome_windows(): return [h for h, t, c in ghost.windows() if c == 'Chrome_WidgetWin_1']
def is_mine(h, i): return ghost.title(h).startswith(NAMES[i] + ' - ')

def open_windows(have=(None, None)):
    """Two browser windows on the same page; together they fill the screen, left half and right half."""
    r = wintypes.RECT(); ghost.u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)       # screen minus taskbar
    W, Hh = r.right - r.left, r.bottom - r.top; half = W // 2
    who = ['--profile-directory=' + PROFILE] if PROFILE else ['--user-data-dir=' + os.path.join(ROOT, 'profiles', 'bar'), '--no-first-run']
    mine = []
    for i in range(2):
        old = [have[i]] if have[i] and alive(have[i]) else [h for h in chrome_windows() if is_mine(h, i)]
        if not old:
            subprocess.Popen([CHROME] + who + ['--no-default-browser-check', '--disable-features=Translate', '--new-window', 'http://%s/' % address(i)])
            for _ in range(60):
                time.sleep(0.5); old = [h for h in chrome_windows() if is_mine(h, i)]
                if old: break
            else: raise SystemExit('could not open the window ' + NAMES[i])
        mine.append(old[0])
    for i, h in enumerate(mine):                      # 7 px = the invisible window border of Windows; hides the gap
        ghost.u32.ShowWindow(h, 9); ghost.place(h, r.left + i * half - 7, r.top, half + 14, Hh + 7)
    time.sleep(1.0); return mine

def alive(h): return bool(ghost.u32.IsWindow(h))
def still_there(hw):
    """A bar's window was closed: opens it again in its place. Both closed = somebody wants to end: returns None."""
    if all(alive(h) for h in hw): return hw
    time.sleep(4)                                     # time to close the second one too
    if not any(alive(h) for h in hw): return None
    note('reopened', window=[NAMES[i] for i, h in enumerate(hw) if not alive(h)])
    return open_windows(hw)

def shot(tag):
    p = os.path.join(ROOT, 'shots', tag + '.png'); ImageGrab.grab().save(p); return p

def frame(force=False):
    if STATE['rec']:
        W, Hh = ghost.screen(); STATE['n'] = STATE.get('n', 0) + 1
        if STATE['n'] % 2 and not force: return
        STATE['frames'].append(ImageGrab.grab(bbox=(0, 0, W, Hh)).resize((960, Hh // 2)).quantize(64))

# ---------- one turn in one address bar
def turn(h, text, seen, shots=None, already=False):
    if not ghost.focus(h): raise ghost.NotInFront()
    if not already:                                   # already = a person has just typed these words here
        ghost.key('L', 'CTRL'); time.sleep(0.25 * P['keys'])
        for ch in text:
            ghost.guard(h); ghost.char(ch); time.sleep(random.uniform(*P['letter'])); frame()
        time.sleep(P['think']); frame(True)
    if shots: shot(shots + '_a_typed')
    pick = None
    for n in range(6):
        ghost.guard(h); ghost.key('DOWN'); time.sleep(P['down']); frame(True)
        ghost.clip_set('\x00none'); ghost.key('A', 'CTRL'); ghost.key('C', 'CTRL'); got = ''
        for _ in range(15):                           # the copy lands a moment later: look until it is there
            got = ghost.clip_get() or ''
            if not got.startswith('\x00'): break
            time.sleep(0.02)
        got = got.strip()
        if shots and n == 0: shot(shots + '_b_down')
        ok = got and not got.startswith('\x00') and got.lower() != text.strip().lower() and got.lower() not in seen \
             and not got.startswith('http') and ' ' in got
        print('   down x%d -> %r %s' % (n + 1, got, '' if ok else '(skip)'), flush=True)
        if ok: pick = got; break
    ghost.key('END'); time.sleep(0.3 * P['keys']); frame(True)
    return pick

def next_line(h, q, seen, start, already=False, shots=None):
    """Types q and takes what the bar offers. When the bar has nothing new: the last word alone, then two words from
       a line said earlier, then the opening words. Returns (typed, line, gap); gap = the chain broke before this line."""
    tries = [(q, False)]; w = q.split()
    if len(w) > 1: tries.append((w[-1] + ' ', False))
    old = [e['said'] for e in LOG[:-1]]
    for s in random.sample(old, min(3, len(old))): tries.append((' '.join(s.split()[:2]) + ' ', True))
    tries.append((start.strip() + ' ', True))
    for k, (t, gap) in enumerate(tries):
        if k: print('   nothing new, trying %r' % t, flush=True)
        pick = turn(h, t, seen, shots=shots if k == 0 else None, already=already and k == 0)
        if pick: return t, pick, gap
    return q, None, False

# ---------- someone presses Enter or clicks a suggestion: the page leaves
def searched(h):
    """The words of the Google results page in window h, or ''."""
    m = re.match(r'(.+) - Google (Search|\u641c\u7d22|\u641c\u5c0b)( - |$)', ghost.title(h)); return m.group(1).strip() if m else ''

def follow(h, i):
    """Window h (bar i) has left its page. Waits until nobody has touched anything for BACK seconds, then goes back.
       Returns the words that were searched for ('' = they went to some website: nothing to say)."""
    words = ''; t0 = time.time()
    while alive(h) and not is_mine(h, i):
        words = searched(h) or words
        if ghost.idle() >= BACK and time.time() - t0 >= BACK: break
        time.sleep(0.2)
    for way in ('back', 'address'):                   # a page further on or a new tab: one step back is not enough
        if not alive(h) or is_mine(h, i): break
        if not ghost.focus(h): raise ghost.NotInFront()
        if way == 'back': ghost.key('LEFT', 'ALT')
        else:
            ghost.key('L', 'CTRL'); time.sleep(0.2)
            for ch in 'http://%s/' % address(i): ghost.guard(h); ghost.char(ch)
            ghost.key('DELETE'); ghost.key('ENTER')
        for _ in range(15):
            time.sleep(0.2)
            if not alive(h) or is_mine(h, i): break
    return words

# ---------- a person starts, the program takes over
def wait_for_person(hw, quiet=3.0):
    """Empties both address bars and waits. Returns (words, True, bar) once someone has typed in either bar and then
       left keyboard and mouse alone for `quiet` seconds: the words are still in that bar (0 left, 1 right).
       Returns (words, False, bar) when they pressed Enter or clicked a suggestion: the words are a whole line already.
       Returns (None, False, 0) when a window was closed."""
    def arm(w):
        if ghost.focus(hw[w]): ghost.key('L', 'CTRL'); ghost.key('BACK')
        time.sleep(0.8)
    arm(1); arm(0); touched = False; shots_n = 0
    print('waiting: type a few words in either address bar, then let go', flush=True)
    while True:
        time.sleep(0.2); idle = ghost.idle()
        if not all(alive(h) for h in hw): return None, False, 0
        if idle < 0.5: touched = True
        if touched and ghost.front() in hw and shots_n < 150: shots_n += 1; frame(True)
        gone = next((w for w in (0, 1) if not is_mine(hw[w], w)), None)
        if gone is not None:                          # they pressed Enter or clicked: their line is the first line
            try: words = follow(hw[gone], gone)
            except ghost.NotInFront: time.sleep(5); continue
            if words: return words, False, gone
            arm(gone); touched = False; continue
        if not (touched and idle >= quiet): continue
        touched = False
        if ghost.front() not in hw: continue
        w = hw.index(ghost.front())
        ghost.key('DELETE')                           # drops Chrome's own inline completion, keeps what was typed
        ghost.clip_set('\x00none'); ghost.key('A', 'CTRL'); ghost.key('C', 'CTRL'); time.sleep(0.15)
        got = (ghost.clip_get() or '').strip()
        if got and not got.startswith('\x00') and not got.startswith('http') and '.localhost' not in got: return got, True, w
        arm(w); touched = False                       # nothing typed yet: stay in the bar they are in

# ---------- records
def archive():
    """Moves the previous run's files into shots/run_<date_time>/ so a new run never overwrites them."""
    S = os.path.join(ROOT, 'shots'); old = [f for f in os.listdir(S) if os.path.isfile(os.path.join(S, f))]
    if not old: return
    d = os.path.join(S, datetime.datetime.fromtimestamp(max(os.path.getmtime(os.path.join(S, f)) for f in old)).strftime('run_%m%d_%H%M'))
    os.makedirs(d, exist_ok=True)
    for f in old: shutil.move(os.path.join(S, f), os.path.join(d, f))
    if os.path.isfile(os.path.join(ROOT, 'receipt.json')): shutil.copy(os.path.join(ROOT, 'receipt.json'), d)

def note(kind, **more):
    """One line in shots/log.jsonl: everything that happens, with date and time."""
    e = dict(t=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), kind=kind, **more)
    with io.open(os.path.join(ROOT, 'shots', 'log.jsonl'), 'a', encoding='utf-8') as f: f.write(json.dumps(e, ensure_ascii=False) + '\n')
    if kind != 'line': print('   [%s] %s' % (kind, more or ''), flush=True)

def save_receipt():
    json.dump(LOG, io.open(os.path.join(ROOT, 'receipt.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def to_paper(fn, *a):
    if STATE['prn'] and not STATE['paper_off']: PAPER.put((fn, a))

def paper_worker():
    while True:
        fn, a = PAPER.get()
        try: fn(*a, path=STATE['prn'])
        except Exception as ex:
            if not STATE['prn_err']: STATE['prn_err'] = True; note('printer_error', error=str(ex))
        PAPER.task_done()

def say(win, typed, said, gap):
    t = datetime.datetime.now().strftime('%H:%M:%S')
    LOG.append(dict(t=t, win=win, typed=typed, said=said, gap=gap))
    note('line', win=win, typed=typed, said=said, gap=gap)
    if len(LOG) <= 200 or len(LOG) % 25 == 0: save_receipt()
    rec = os.path.join(ROOT, 'shots', 'record.txt'); new = not os.path.isfile(rec)
    with io.open(rec, 'a', encoding='utf-8') as f: f.write(('\ufeff' if new else '') + printer.text(said, win == 'right', t, gap))
    if STATE['paper_until'] and time.time() > STATE['paper_until'] and not STATE['paper_off']:
        to_paper(printer.feed, 4); STATE['paper_off'] = True; note('paper_off', lines_on_paper=len(LOG) - 1)
    if gap: to_paper(printer.feed, 2)
    to_paper(printer.entry, said, win == 'right', t)

# ---------- the run
def run(n, start, record=False, long=False, minutes=None, paper=None):
    """long = made to be left alone for hours: stays awake, takes its windows back, never stops by itself."""
    archive(); STATE['prn'] = printer.find(); STATE['rec'] = record and not long
    STATE['show'] = 'blank' not in sys.argv
    if STATE['prn']: threading.Thread(target=paper_worker, daemon=True).start()
    hw = open_windows(); keep = ghost.clip_get(); seen = set(); q = start; already = False
    note('start', start=start, printer=bool(STATE['prn']), profile=PROFILE or 'empty test profile', address=address(0) + ' / ' + address(1))
    if long: ghost.k32.SetThreadExecutionState(0x80000003)           # keep computer and screen awake
    t_end = None; i = 0; last_shot = time.time(); mouse = dict(pos=ghost.cursor(), t=0.0)
    def theirs(w, words):
        """A line somebody chose in bar w: it is said like any other line, and the other bar goes on from it."""
        nonlocal q, i
        if not LOG or LOG[-1]['said'].lower() != words.lower(): seen.add(words.lower()); say(('left', 'right')[w], words, words, False)
        q = ' '.join(words.split()[-2:]) + ' '
        if i % 2 == w: i += 1
    def away(): return next((w for w in (0, 1) if alive(hw[w]) and not is_mine(hw[w], w)), None)
    try:
        to_paper(printer.init)
        if start is None:
            while True:
                q, already, w = wait_for_person(hw)
                if q: break
                hw = still_there(hw)                  # a window was closed while waiting
                if hw is None: note('closed', by='both windows were closed'); return
            start = q
            note('person', typed=q, enter=not already, win=('left', 'right')[w]); i = w
            if not already: theirs(w, q)
            mouse.update(pos=ghost.cursor(), t=0.0)   # they have already let go: no second wait for the mouse
        if minutes: t_end = time.time() + minutes * 60
        if paper: STATE['paper_until'] = time.time() + paper * 3600
        while (n is None or len(LOG) < n) and not (t_end and time.time() > t_end):
            if long:                                  # someone moved the mouse: hands off until it has been still for STILL seconds
                paused = False
                while True:
                    p = ghost.cursor()
                    if p != mouse['pos']: mouse.update(pos=p, t=time.time())
                    quiet = time.time() - mouse['t'] >= STILL and (not paused or ghost.idle() >= STILL)   # a person still typing counts
                    if quiet or away() is not None: break
                    if not paused: paused = True; note('paused', why='the mouse moved; going on after %d s without a hand' % STILL)
                    time.sleep(0.2)
                if time.time() - last_shot > 900: last_shot = time.time(); shot('at_' + datetime.datetime.now().strftime('%H%M'))
            if long:
                hw = still_there(hw)
                if hw is None: note('closed', by='both windows were closed'); break
                w = away()
                if w is not None:
                    try: words = follow(hw[w], w)
                    except ghost.NotInFront: note('interrupted', front=ghost.title(ghost.front())[:60]); time.sleep(5); continue
                    note('followed', win=('left', 'right')[w], words=words); already = False
                    mouse.update(pos=ghost.cursor(), t=0.0)
                    if words: theirs(w, words)
                    continue
            win = 'left' if i % 2 == 0 else 'right'; print('%s types %r' % (win, q), flush=True)
            try:
                typed, pick, gap = next_line(hw[i % 2], q, seen, start, already=already, shots=('t%02d' % i) if i < 2 else None)
            except ghost.NotInFront:
                if not long: raise
                already = False
                if not all(alive(h) for h in hw): continue           # closed, not covered: no need to wait
                note('interrupted', front=ghost.title(ghost.front())[:60]); time.sleep(20); continue
            already = False
            if not pick:
                if not long: print('   nothing new, stop'); break
                note('stuck', typed=q); seen.clear(); time.sleep(60); continue
            seen.add(pick.lower()); say(win, typed, pick, gap)
            q = ' '.join(pick.split()[-2:]) + ' '; i += 1; time.sleep(P['rest']); frame(True); frame(True)
        shot('end')
    except KeyboardInterrupt: note('stopped', by='terminal')
    except ghost.NotInFront:
        print('STOPPED: another window came to the front; nothing was typed elsewhere.')
    finally:
        if long: ghost.k32.SetThreadExecutionState(0x80000000)
        if keep is not None: ghost.clip_set(keep)
        save_receipt(); note('end', lines=len(LOG)); to_paper(printer.feed, 4)
        if STATE['prn']: PAPER.join()
        if STATE['frames']:
            f = STATE['frames']; f[0].save(os.path.join(ROOT, 'shots', 'run.gif'), save_all=True, append_images=f[1:], duration=180, loop=0)

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); serve(); minutes = None; lines = None; paper = None; first = None
    for a in sys.argv[1:]:
        if a.startswith('profile='): PROFILE = None if a[8:] == 'empty' else a[8:]
        if a.startswith('lines='): lines = int(a[6:])
        if a.startswith('paper='): paper = float(a[6:])
        if a.startswith('start='): first = a[6:].strip() + ' '
        if a.startswith('minutes='): minutes = float(a[8:])
        if a.startswith('hours='): minutes = float(a[6:]) * 60
    words = [a for a in sys.argv[1:] if '=' not in a and a not in ('rec', 'blank', 'slow')]; rec = 'rec' in sys.argv
    if 'slow' in sys.argv: P.update(SLOW)
    ghost.PACE = P['keys']
    if words[:1] == ['run']: run(int(words[1]), words[2] if len(words) > 2 else 'how to ', record=rec, minutes=minutes, paper=paper)
    elif words[:1] == ['wait']: run(int(words[1]) if len(words) > 1 else 12, None, record=rec, minutes=minutes)
    else: run(lines, first, long=True, minutes=minutes, paper=paper)
