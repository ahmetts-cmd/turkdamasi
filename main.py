# -*- coding: utf-8 -*-
"""
TURK DAMASI - Modern Turkish Draughts (v2)
Tek dosya Kivy uygulamasi. Android / Pydroid 3 / masaustu.
Calistirmadan once: pip install kivy

v2 yenilikleri:
  - Tas hareket animasyonu, sicrama patlamasi ve sok dalgasi efektleri
  - Sentezlenmis sesler (harici ses dosyasi gerekmez), ses ac/kapa
  - 3 seviyeli yapay zeka (KOLAY / ORTA / ZOR), secilebilir
  - Hatasiz oyun: sadece yasal hamleler, alma zorunlulugu,
    cok sicramali hamlelerde tum yollar secilebilir
  - Modern karanlik arayuz (segment secici, hap butonlar)
"""

import math
import os
import random
import struct
import tempfile
import threading
import time
import wave
from copy import deepcopy

from kivy.config import Config
Config.set("graphics", "maxfps", "60")
Config.set("graphics", "vsync", "1")

from kivy.app import App
from kivy.clock import Clock
from kivy.core.audio import SoundLoader
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.graphics import Color, RoundedRectangle, Rectangle, Ellipse, Line
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.widget import Widget
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup


# ------------------------- RENKLER -------------------------

ACCENT = (0.14, 0.66, 0.58, 1)
GOLD = (0.98, 0.75, 0.30, 1)
TEXT = (0.95, 0.97, 0.99, 1)
NORMAL_TEXT = (0.83, 0.91, 0.96, 1)
WARN = (1.0, 0.55, 0.45, 1)
PANEL = (0.12, 0.22, 0.29, 1)
BG_TOP = (0.06, 0.08, 0.14, 1)
BG_BOTTOM = (0.02, 0.03, 0.06, 1)
CARD_BG = (0.08, 0.11, 0.17, 1)
CHIP_BG = (0.10, 0.15, 0.22, 1)
SEG_BG = (0.05, 0.08, 0.12, 1)
BORDER = (0.17, 0.24, 0.33, 1)
SPARK = (1.0, 0.70, 0.35)
# terfi / dama rengi: tahta ve altin tonlarindan ayrisan mor
PROMO_COL = (0.72, 0.48, 1.0)
# tahta kareleri (ahsap tonlari)
LIGHT_SQ = (0.94, 0.82, 0.62, 1)
DARK_SQ = (0.56, 0.36, 0.20, 1)
CONFETTI = [(0.98, 0.75, 0.30), (0.20, 0.95, 0.68), (1.0, 1.0, 1.0), (0.95, 0.35, 0.35)]


# ------------------------- OYUN MOTORU -------------------------

N = 8
DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))
INF = 10**9
MATE = 100000
AI_MODE = "Bilgisayara karsi"
TWO_MODE = "Iki kisilik"

# seviye: (arama derinligi, dusunme suresi saniye)
LEVELS = {"KOLAY": (2, 0.8), "ORTA": (4, 1.6), "ZOR": (5, 2.2)}  # (derinlik, saniye)
MIN_THINK = 0.45          # yapay zeka en az bu kadar sure "dusunur"
MOTION_PER_SEG = 0.22     # bir sicrama segmentinin sure (sn)
# True = TUDAF: terfi karsi hamleden sonra. False = tas son sıraya ulasinca aaninda dama.
PROMOTE_AFTER_OPP = False


def initial_board():
    """TUDAF dizilisi: beyaz 2-3. sira (satir 6,5), siyah 6-7. sira (satir 1,2).
    1, 4, 5, 8. siralar (satir 7,4,3,0) baslangicta bostur. Beyaz baslar."""
    b = [[None for _ in range(N)] for _ in range(N)]
    for r in (1, 2):
        for c in range(N):
            b[r][c] = "b"
    for r in (5, 6):
        for c in range(N):
            b[r][c] = "w"
    return b


def is_king(piece):
    return bool(piece and len(piece) == 2)


def promote(piece, row):
    if piece == "w" and row == 0:
        return "wk"
    if piece == "b" and row == 7:
        return "bk"
    return piece


def capture_options(board, r, c, piece, captured, last=None):
    """Bir tasin tek adimlik alma secenekleri -> (lr, lc, er, ec, dr, dc).
    captured: bu dizide zaten alinmis tas konumlari (hamle bitene kadar tahtada kalir, engeldir).
    last: onceki sicramanin yonu; ters yone sicramak yasak (TUDAF: 'geri donus yok').
    Adam: ileri ve yana sicrar, geri asla. Dama: her yone."""
    opts = []
    enemy = "b" if piece[0] == "w" else "w"
    king = is_king(piece)
    if king:
        dirs = DIRECTIONS
    elif piece[0] == "w":
        dirs = ((-1, 0), (0, -1), (0, 1))
    else:
        dirs = ((1, 0), (0, -1), (0, 1))
    forbid = (-last[0], -last[1]) if last else None

    for dr, dc in dirs:
        if forbid is not None and (dr, dc) == forbid:
            continue
        nr, nc = r + dr, c + dc
        if king:
            while 0 <= nr < N and 0 <= nc < N and board[nr][nc] is None:
                nr += dr
                nc += dc
            if not (0 <= nr < N and 0 <= nc < N):
                continue
            if board[nr][nc] is None or board[nr][nc][0] != enemy:
                continue
            er, ec = nr, nc
            if (er, ec) in captured:
                continue
            lr, lc = er + dr, ec + dc
            while 0 <= lr < N and 0 <= lc < N and board[lr][lc] is None:
                opts.append((lr, lc, er, ec, dr, dc))
                lr += dr
                lc += dc
        else:
            if not (0 <= nr < N and 0 <= nc < N):
                continue
            target = board[nr][nc]
            if target and target[0] == enemy and (nr, nc) not in captured:
                lr, lc = nr + dr, nc + dc
                if 0 <= lr < N and 0 <= lc < N and board[lr][lc] is None:
                    opts.append((lr, lc, nr, nc, dr, dc))
    return opts


def all_capture_sequences(board, color):
    """Tam alma dizileri: her biri (baslangic_r, baslangic_c, ((nr,nc,er,ec), ...)).
    Bir alma dizisi yarida birakilamaz; her yol ayri bir hamledir."""
    sequences = []

    def walk(r, c, piece, captured, path, start, last):
        opts = capture_options(board, r, c, piece, set(captured), last)
        if not opts:
            if path:
                sequences.append((start[0], start[1], tuple(path)))
            return
        for nr, nc, er, ec, dr, dc in opts:
            # tasi gecici olarak yeni konuma koy; alinan tas tahtada kalir
            board[r][c] = None
            board[nr][nc] = piece
            path.append((nr, nc, er, ec))
            try:
                walk(nr, nc, piece, captured + [(er, ec)], path, start, (dr, dc))
            finally:
                path.pop()
                board[nr][nc] = None
                board[r][c] = piece

    for r in range(N):
        for c in range(N):
            p = board[r][c]
            if p and p[0] == color:
                walk(r, c, p, [], [], (r, c), None)
    return sequences


def quiet_moves_for(board, r, c, piece):
    moves = []
    if is_king(piece):
        for dr, dc in DIRECTIONS:
            nr, nc = r + dr, c + dc
            while 0 <= nr < N and 0 <= nc < N and board[nr][nc] is None:
                moves.append((r, c, ((nr, nc, None, None),), False))
                nr += dr
                nc += dc
    else:
        # Turk damasinda tas ileri ve yana gider; geriye normal hamle yoktur.
        dirs = ((-1, 0), (0, -1), (0, 1)) if piece == "w" else ((1, 0), (0, -1), (0, 1))
        for dr, dc in dirs:
            nr, nc = r + dr, c + dc
            if 0 <= nr < N and 0 <= nc < N and board[nr][nc] is None:
                moves.append((r, c, ((nr, nc, None, None),), False))
    return moves


def legal_moves(board, color):
    caps = all_capture_sequences(board, color)
    if caps:
        # Alma zorunlu ve en fazla tasi almak zorunlu (TUDAF Kural 3).
        # Ayni sayida tas alan yollar arasinda secim serbest (Kural 2).
        best = max(len(path) for _, _, path in caps)
        return [(r, c, path, True) for r, c, path in caps if len(path) == best]
    out = []
    for r in range(N):
        for c in range(N):
            p = board[r][c]
            if p and p[0] == color:
                out.extend(quiet_moves_for(board, r, c, p))
    return out


def apply_move(board, move):
    r, c, path, is_capture = move
    piece = board[r][c]
    board[r][c] = None
    captured_pieces = []
    cr, cc = r, c
    for nr, nc, er, ec in path:
        if is_capture:
            captured_pieces.append((er, ec, board[er][ec]))
            board[er][ec] = None
        cr, cc = nr, nc
    board[cr][cc] = promote(piece, cr)
    return (r, c, cr, cc, piece, captured_pieces)


def undo_move(board, info):
    r, c, cr, cc, piece, captured = info
    board[cr][cc] = None
    board[r][c] = piece
    for er, ec, p in captured:
        board[er][ec] = p


def count_pieces(board, color):
    return sum(1 for row in board for p in row if p and p[0] == color)


def evaluate(board):
    """Pozitif = siyah lehine. Malzeme + ilerleme + merkez + dama + yan yana destek."""
    score = 0
    for r in range(N):
        for c in range(N):
            p = board[r][c]
            if not p:
                continue
            cen = (7 - (abs(3.5 - r) + abs(3.5 - c))) * 2
            if is_king(p):
                value = 190 + cen
            else:
                prog = (7 - r) if p[0] == "w" else r      # tasin ilerlemesi (0..7)
                value = 100 + prog * 4 + cen
            # dik komsu dost tas: birbirini korur
            for dr, dc in DIRECTIONS:
                nr, nc = r + dr, c + dc
                if 0 <= nr < N and 0 <= nc < N and board[nr][nc] and board[nr][nc][0] == p[0]:
                    value += 3
            score += value if p[0] == "b" else -value
    return score


CODE = {None: ".", "w": "w", "wk": "W", "b": "b", "bk": "B"}
EXACT, LOWER, UPPER = 0, 1, 2


def board_key(board, side):
    return side + "".join(CODE[board[r][c]] for r in range(N) for c in range(N))


def _order_key(mv, side):
    """Siralama: cok tas alan once, sonra ilerleyen ve merkeze yakin hamleler."""
    path = mv[2]
    lr, lc = path[-1][0], path[-1][1]
    prog = (7 - lr) if side == "w" else lr
    cen = -(abs(3.5 - lr) + abs(3.5 - lc))
    return len(path) * 1000 + prog * 10 + cen


def ai_search(board, color, depth, deadline):
    """Zaman sinirli negamax + alfa-beta + gecis tablosu (TT) + hamle siralama.
    Yarida kalan derinlik sonucu kullanilmaz. board ustunde gecici hamle yapip geri alir;
    cagiran kopya gondermelidir. Donen hamle her zaman yasaldir."""
    nodes = 0
    tt = {}
    other_of = {"w": "b", "b": "w"}

    def ordered(moves, side, hint=None):
        out = sorted(moves, key=lambda m: _order_key(m, side), reverse=True)
        if hint is not None and hint in out:
            out.remove(hint)
            out.insert(0, hint)
        return out

    def search(d, alpha, beta, side):
        nonlocal nodes
        nodes += 1
        if nodes % 64 == 0 and time.monotonic() > deadline:
            raise TimeoutError
        moves = legal_moves(board, side)
        if not moves:
            return -MATE - d          # hamlesi kalmadi = kayip (erken kayip daha kotu)
        if d <= 0:
            return evaluate(board) * (1 if side == "b" else -1)

        key = board_key(board, side)
        hint = None
        ent = tt.get(key)
        if ent is not None:
            ed, ev, eflag, ebest = ent
            hint = ebest
            if ed >= d:
                if eflag == EXACT:
                    return ev
                if eflag == LOWER and ev >= beta:
                    return ev
                if eflag == UPPER and ev <= alpha:
                    return ev

        alpha0 = alpha
        best, best_mv = -INF, None
        for mv in ordered(moves, side, hint):
            info = apply_move(board, mv)
            try:
                val = -search(d - 1, -beta, -alpha, other_of[side])
            finally:
                undo_move(board, info)
            if val > best:
                best, best_mv = val, mv
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break
        if best <= alpha0:
            flag = UPPER
        elif best >= beta:
            flag = LOWER
        else:
            flag = EXACT
        tt[key] = (d, best, flag, best_mv)
        return best

    root = legal_moves(board, color)
    if not root:
        return None
    random.shuffle(root)
    best_move = root[0]
    for d in range(1, max(1, min(depth, 8)) + 1):
        try:
            cur_best, cur_val, alpha = None, -INF, -INF
            for mv in ordered(root, color, best_move):
                info = apply_move(board, mv)
                try:
                    val = -search(d - 1, -INF, -alpha, other_of[color])
                finally:
                    undo_move(board, info)
                if cur_best is None or val > cur_val:
                    cur_best, cur_val = mv, val
                if val > alpha:
                    alpha = val
            best_move = cur_best          # bu derinlik tamamlandi
        except TimeoutError:
            break
    return best_move


def _set_android_immersive(on):
    """Android'de durum/gezinme cubugunu gizlemeyi dener. (basari, aciklama) dondurur."""
    try:
        from jnius import autoclass
    except Exception as e:
        return False, "jnius yok (%s)" % e.__class__.__name__
    try:
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        decor = activity.getWindow().getDecorView()
        decor.setSystemUiVisibility((0x1000 | 0x4 | 0x2) if on else 0)
        return True, "immersive"
    except Exception as e:
        return False, "immersive hata: %s" % e.__class__.__name__


# ------------------------- SESLER -------------------------

SR = 22050


def _tone(freq, dur, vol=0.5, kind="sine", sweep=0.0, decay=6.0):
    n = int(SR * dur)
    out = [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / SR
        f = freq * (1.0 + sweep * (t / dur))
        phase += 2 * math.pi * f / SR
        s = math.sin(phase)
        if kind == "triangle":
            s = 2 / math.pi * math.asin(s)
        attack = min(1.0, i / (0.003 * SR))
        env = attack * math.exp(-decay * t / dur)
        out[i] = s * env * vol
    return out


def _noise(dur, vol=0.3, decay=10.0, seed=1):
    rnd = random.Random(seed)
    n = int(SR * dur)
    out = [0.0] * n
    lp = 0.0
    for i in range(n):
        t = i / SR
        lp = 0.6 * lp + 0.4 * rnd.uniform(-1.0, 1.0)
        out[i] = lp * math.exp(-decay * t / dur) * vol
    return out


def _mix(parts):
    """parts: [(gecikme_sn, ornekler), ...] -> tek parca."""
    total = 0
    for d, s in parts:
        total = max(total, int(d * SR) + len(s))
    buf = [0.0] * total
    for d, s in parts:
        o = int(d * SR)
        for i, v in enumerate(s):
            buf[o + i] += v
    return buf


def _build_sfx():
    return {
        "select": _tone(880, 0.05, 0.25, decay=8),
        "move": _mix([(0, _tone(300, 0.10, 0.45, sweep=-0.35, decay=7)),
                      (0, _noise(0.025, 0.25, decay=12, seed=3))]),
        "capture": _mix([(0, _tone(190, 0.20, 0.55, sweep=-0.5, decay=5)),
                         (0, _noise(0.09, 0.35, decay=8, seed=5)),
                         (0.05, _tone(1320, 0.22, 0.16, decay=5)),
                         (0.10, _tone(1760, 0.18, 0.10, decay=6))]),
        "promote": _mix([(i * 0.09, _tone(f, 0.22, 0.30, kind="triangle", decay=4))
                         for i, f in enumerate((523, 659, 784, 1046, 1318))]),
        "illegal": _mix([(0, _tone(150, 0.16, 0.35, kind="triangle", decay=3)),
                         (0.18, _tone(120, 0.18, 0.35, kind="triangle", decay=3))]),
        "undo": _tone(620, 0.09, 0.3, sweep=-0.4, decay=5),
        "button": _tone(700, 0.04, 0.18, decay=8),
        "win": _mix([(i * 0.11, _tone(f, 0.32, 0.30, kind="triangle", decay=3))
                     for i, f in enumerate((523, 659, 784, 1046))]
                    + [(0.46, _tone(1046, 0.9, 0.22, decay=2.5)),
                       (0.46, _tone(1318, 0.9, 0.18, decay=2.5)),
                       (0.46, _tone(784, 0.9, 0.18, decay=2.5))]),
        "lose": _mix([(i * 0.2, _tone(f, 0.3, 0.3, kind="triangle", decay=3))
                      for i, f in enumerate((392, 330, 262, 196))]),
    }


def _write_wav(path, buf):
    scale = 0.85 * 32767
    ints = [int(max(-1.0, min(1.0, v)) * scale) for v in buf]
    data = struct.pack("<%dh" % len(ints), *ints)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)


class Sfx:
    """Sesleri calisma aninda sentezleyip WAV olarak yazar. Ses yoksa oyun sessiz devam eder."""

    def __init__(self, folder):
        self.enabled = True
        self.sounds = {}
        try:
            os.makedirs(folder, exist_ok=True)
            for name, buf in _build_sfx().items():
                path = os.path.join(folder, name + ".wav")
                _write_wav(path, buf)
                snd = SoundLoader.load(path)
                if snd is not None:
                    self.sounds[name] = snd
        except Exception:
            self.sounds = {}

    def play(self, name):
        if not self.enabled:
            return
        snd = self.sounds.get(name)
        if snd is None:
            return
        try:
            snd.stop()
            snd.play()
        except Exception:
            pass


# ------------------------- GORSEL BILESENLER -------------------------

class Pill(ButtonBehavior, Label):
    """Yuvarlak kenarli, dokunma geri bildirimli buton. active=True ise vurgulu gorunur."""

    def __init__(self, text, bg=PANEL, **kwargs):
        super().__init__(text=text, **kwargs)
        self.base = bg
        self.active = False
        self.bold = True
        self.font_size = sp(12)
        self.color = TEXT
        self.halign = "center"
        self.valign = "middle"
        self.bind(size=self._fit)
        with self.canvas.before:
            self._tint = Color(*bg)
            self._body = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        self.bind(pos=self._paint, size=self._paint, state=self._paint)
        self._paint()

    def _fit(self, *_):
        self.text_size = self.size

    def _paint(self, *_):
        self._body.pos = self.pos
        self._body.size = self.size
        if self.active:
            c = ACCENT
        elif self.state == "down":
            c = tuple(v * 0.75 for v in self.base[:3]) + (1.0,)
        else:
            c = self.base
        self._tint.rgba = c

    def set_active(self, on):
        self.active = on
        self._paint()


def _lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(4))


class Card(BoxLayout):
    """Yuvarlak koseli, ince kenarlikli panel."""

    def __init__(self, bg=CARD_BG, radius=18, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(*BORDER)
            self._edge = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
            Color(*bg)
            self._body = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._upd, size=self._upd)

    def _upd(self, *_):
        self._edge.pos = self.pos
        self._edge.size = self.size
        self._body.pos = (self.x + dp(1), self.y + dp(1))
        self._body.size = (max(0, self.width - dp(2)), max(0, self.height - dp(2)))


class Backdrop(Widget):
    """Dikey gradyan arka plan."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(pos=self._draw, size=self._draw)

    def _draw(self, *_):
        self.canvas.before.clear()
        steps = 32
        with self.canvas.before:
            for i in range(steps):
                col = _lerp(BG_TOP, BG_BOTTOM, i / float(steps))
                Color(*col)
                h = self.height / steps + 1
                Rectangle(pos=(self.x, self.y + self.height - (i + 1) * self.height / steps),
                          size=(self.width, h))


class BoardWidget(Widget):
    def __init__(self, game, **kwargs):
        super().__init__(**kwargs)
        self.game = game
        self.cell = 0
        self.base_left = 0
        self._static_key = None
        self._piece_key = None
        self.board_left = 0
        self.board_bottom = 0
        self.bind(pos=self.redraw, size=self.redraw)
        self.redraw()

    # tahta koordinatlari: sutun c, satir r (0 = ust). board_pos ust-asagi satir kullanir.
    def board_pos(self, x, y):
        return (self.board_left + x * self.cell,
                self.board_bottom + (8 - y) * self.cell)

    def center(self, r, c):
        return self.board_pos(c + 0.5, r + 0.5)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        if self.cell <= 0:
            return True
        c = math.floor((touch.x - self.base_left) / self.cell)
        r = 7 - math.floor((touch.y - self.board_bottom) / self.cell)
        if 0 <= r < 8 and 0 <= c < 8:
            self.game.tap_square(r, c)
        return True

    def draw_piece(self, cx, cy, d, piece, alpha=1.0):
        cell = self.cell
        Color(0, 0, 0, 0.38 * alpha)
        Ellipse(pos=(cx - d / 2 + dp(2), cy - d / 2 - dp(3)), size=(d, d))
        if piece[0] == "w":
            base, ring, gloss = (.93, .95, .98), (.62, .70, .78), 0.22
        else:
            base, ring, gloss = (.055, .075, .11), (.37, .48, .56), 0.10
        if is_king(piece):
            # dama: govdeye altin ton karistir, halkayi kalinlastir
            ring = PROMO_COL          # govde kendi renginde kalir, sadece halka mor olur
        Color(base[0], base[1], base[2], alpha)
        Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
        Color(1, 1, 1, gloss * alpha)
        Ellipse(pos=(cx - d * 0.26, cy + d * 0.06), size=(d * 0.42, d * 0.30))
        Color(ring[0], ring[1], ring[2], alpha)
        Line(circle=(cx, cy, d * .39), width=max(1, cell * .025))
        if is_king(piece):
            # taç, tasin kendi rengiyle; mor kontur sayesinde her iki renkte de okunur
            crown = (0.97, 0.98, 1.0) if piece[0] == "w" else (0.10, 0.12, 0.16)
            cw, ch = d * .42, d * .27
            pts = [cx - cw / 2, cy - ch * .25,
                   cx - cw / 2, cy + ch * .45,
                   cx - cw * .18, cy + ch * .12,
                   cx, cy + ch * .55,
                   cx + cw * .18, cy + ch * .12,
                   cx + cw / 2, cy + ch * .45,
                   cx + cw / 2, cy - ch * .25]
            base_line = [cx - cw / 2, cy - ch * .25, cx + cw / 2, cy - ch * .25]
            Color(PROMO_COL[0], PROMO_COL[1], PROMO_COL[2], alpha)
            Line(points=pts, width=max(1, cell * .07))
            Line(points=base_line, width=max(1, cell * .07))
            Color(crown[0], crown[1], crown[2], alpha)
            Line(points=pts, width=max(1, cell * .035))
            Line(points=base_line, width=max(1, cell * .035))

    def _draw_static(self, size, cell):
        """Degismeyen kisim: cerceve ve kareler. Sadece boyut/secim degisince yeniden cizilir."""
        g = self.game
        self.canvas.before.clear()
        with self.canvas.before:
            Color(0.98, 0.75, 0.30, 0.07)
            RoundedRectangle(pos=(self.board_left - dp(12), self.board_bottom - dp(12)),
                             size=(size + dp(24), size + dp(24)), radius=[dp(22)])
            Color(0.015, 0.025, 0.045, 1)
            RoundedRectangle(pos=(self.board_left - dp(5), self.board_bottom - dp(5)),
                             size=(size + dp(10), size + dp(10)), radius=[dp(16)])
            for r in range(8):
                for c in range(8):
                    x = self.board_left + c * cell
                    y = self.board_bottom + (7 - r) * cell
                    light = (r + c) % 2 == 0
                    Color(*(LIGHT_SQ if light else DARK_SQ))
                    Rectangle(pos=(x, y), size=(cell, cell))
                    if g.last_move and (r, c) in g.last_move:
                        Color(0.98, 0.85, 0.35, 0.28)
                        Rectangle(pos=(x, y), size=(cell, cell))
                    if g.selected == (r, c):
                        Color(0.12, 0.82, 0.70, 0.42)
                        Rectangle(pos=(x, y), size=(cell, cell))

    def redraw(self, *_):
        g = self.game
        size = min(self.width, self.height)
        if size <= 0:
            self.cell = 0
            return
        cell = size / 8.0
        self.cell = cell
        self.base_left = self.x + (self.width - size) / 2.0
        self.board_bottom = self.y + (self.height - size) / 2.0
        self.board_left = self.base_left + g.shake_px

        key = (round(size, 1), round(self.board_left, 1), round(self.board_bottom, 1),
               g.last_move, g.selected)
        if key != self._static_key:
            self._static_key = key
            self._draw_static(size, cell)

        pulse = 0.5 + 0.5 * math.sin(g.phase * 5.0)
        targets = g.target_squares()
        show_caps = g.is_human_turn() and not g.animating and not g.game_over
        capturable = g.capturable if show_caps else set()
        anim = g.anim
        dest = anim["pts"][-1] if anim else None
        hidden_sq = set()
        preview = None
        if g.selected is not None and g.partial_path:
            hidden_sq.add(g.selected)
            for nr, nc, er, ec in g.partial_path:
                hidden_sq.add((er, ec))
            lr, lc = g.partial_path[-1][0], g.partial_path[-1][1]
            preview = (lr, lc, g.board[g.selected[0]][g.selected[1]])

        piece_key = (round(size, 1), round(self.board_left, 1), round(self.board_bottom, 1),
                     tuple(tuple(row) for row in g.board), dest, frozenset(hidden_sq))
        if piece_key != self._piece_key:
            self._piece_key = piece_key
            self.canvas.after.clear()
            with self.canvas.after:
                for r in range(8):
                    for c in range(8):
                        p = g.board[r][c]
                        if not p or (r, c) == dest or (r, c) in hidden_sq:
                            continue
                        cx, cy = self.center(r, c)
                        self.draw_piece(cx, cy, cell * 0.76, p, 1.0)

        self.canvas.clear()
        with self.canvas:
            # zorunlu alma uyarisi (nabiz)
            for (r, c) in capturable:
                x = self.board_left + c * cell
                y = self.board_bottom + (7 - r) * cell
                Color(1.0, 0.40, 0.30, 0.16 + 0.12 * pulse)
                Rectangle(pos=(x, y), size=(cell, cell))

            # hedef noktalari (nabiz atan)
            for (r, c) in targets:
                cx, cy = self.center(r, c)
                Color(0.20, 0.95, 0.68, 0.18 + 0.12 * pulse)
                Ellipse(pos=(cx - cell * 0.40, cy - cell * 0.40), size=(cell * 0.80, cell * 0.80))
                Color(0.20, 0.95, 0.68, 0.85)
                Ellipse(pos=(cx - cell * 0.12, cy - cell * 0.12), size=(cell * 0.24, cell * 0.24))

            # terfi bekleyen taslar: halka
            for side_p, (qr, qc) in g.pending.items():
                cur = g.board[qr][qc]
                if cur and cur[0] == side_p and len(cur) == 1:
                    qcx, qcy = self.center(qr, qc)
                    Color(PROMO_COL[0], PROMO_COL[1], PROMO_COL[2], 0.45 + 0.4 * pulse)
                    Line(circle=(qcx, qcy, cell * (0.44 + 0.04 * pulse)), width=max(1, cell * 0.05))

            # taslar
            for r in range(8):
                for c in range(8):
                    p = g.board[r][c]
                    if not p or (r, c) == dest or (r, c) in hidden_sq:
                        continue
                    cx, cy = self.center(r, c)
                    if g.selected == (r, c):
                        Color(0.12, 0.82, 0.70, 0.35 + 0.25 * pulse)
                        Line(circle=(cx, cy, cell * (0.46 + 0.03 * pulse)),
                             width=max(1, cell * 0.035))
                    if (r, c) in capturable:
                        Color(1.0, 0.45, 0.35, 0.5 + 0.4 * pulse)
                        Line(circle=(cx, cy, cell * 0.47), width=max(1, cell * 0.035))

            # ara durak onizlemesi: tas son inis karesinde
            if preview is not None:
                pr, pc, ppiece = preview
                pcx, pcy = self.center(pr, pc)
                Color(0.20, 0.95, 0.68, 0.6 + 0.3 * pulse)
                Line(circle=(pcx, pcy, cell * (0.46 + 0.03 * pulse)), width=max(1, cell * 0.035))
                self.draw_piece(pcx, pcy, cell * 0.76, ppiece, 1.0)

            # hareket halindeki tas ve alinan taslarin solusu
            if anim:
                segs = anim["segs"]
                m = min(1.0, anim["t"] / (MOTION_PER_SEG * segs))
                pos_f = m * segs
                i = min(segs - 1, int(pos_f))
                raw = pos_f - i
                lf = raw * raw * (3.0 - 2.0 * raw)
                (r0, c0), (r1, c1) = anim["pts"][i], anim["pts"][i + 1]
                fr = r0 + (r1 - r0) * lf
                fc = c0 + (c1 - c0) * lf
                mx, my = self.board_pos(fc + 0.5, fr + 0.5)
                arc = math.sin(math.pi * raw)
                my += arc * cell * 0.42
                self.draw_piece(mx, my, cell * 0.76 * (1 + 0.12 * arc), anim["piece"], 1.0)
                for k, (er, ec, p) in enumerate(anim["captured"]):
                    q = min(1.0, max(0.0, (pos_f - k - 0.3) / 0.4))
                    if q >= 1.0:
                        continue
                    cx, cy = self.center(er, ec)
                    self.draw_piece(cx, cy, cell * 0.76 * (1 - 0.5 * q), p, 1 - q)

            # sok dalgalari
            for rg in g.rings:
                q = rg["t"] / rg["max"]
                if q < 0:
                    continue
                px, py = self.board_pos(rg["x"], rg["y"])
                Color(rg["col"][0], rg["col"][1], rg["col"][2], 0.7 * (1 - q))
                Line(circle=(px, py, cell * (0.2 + 0.7 * q)), width=max(1, cell * 0.03))

            # parcaciklar
            for pt in g.particles:
                a = max(0.0, pt["life"] / pt["max"])
                px, py = self.board_pos(pt["x"], pt["y"])
                s = cell * pt["size"] * (0.5 + 0.5 * a)
                Color(pt["col"][0], pt["col"][1], pt["col"][2], a)
                Ellipse(pos=(px - s / 2, py - s / 2), size=(s, s))


# ------------------------- UYGULAMA -------------------------

class TurkishDraughtsApp(App):
    def build(self):
        self.title = "Türk Damasi"
        Window.clearcolor = (0.025, 0.04, 0.065, 1)

        self.sfx = Sfx(self._sfx_dir())
        self.board = initial_board()
        self.turn = "w"
        self.mode = AI_MODE
        self.level = "ORTA"
        self.selected = None
        self.partial_path = []        # cok sicramali hamlede secilen ara sicramalar
        self.current_moves = []
        self.legal = []
        self.must_capture = False
        self.capturable = set()
        self.history = []
        self.busy = False
        self.busy_label = ""
        self.animating = False
        self.game_over = False
        self.game_token = 0           # yeni oyunda eski dusunme sonuclarini gecersiz kilar
        self.last_move = None
        self.anim = None
        self.particles = []
        self.rings = []
        self.shake_amp = 0.0
        self.shake_px = 0.0
        self.phase = 0.0
        self._flash_ev = None
        self.fullscreen = False
        self.pending = {}                       # terfi bekleyen taslar: {"w": (r, c)}
        self.rep_counts = {self._pos_key(): 1}  # ayni konum tekrar sayaci (3 kez = beraberlik)

        root = FloatLayout()
        root.add_widget(Backdrop(size_hint=(1, 1)))
        content = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10), size_hint=(1, 1))
        root.add_widget(content)
        self.header = self.make_header()
        content.add_widget(self.header)

        self.status_card = Card(size_hint_y=None, height=dp(42), padding=[dp(14), dp(2)])
        self.status = Label(text="", font_size=sp(14), bold=True, color=NORMAL_TEXT,
                            halign="center", valign="middle")
        self.status.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.status_card.add_widget(self.status)
        content.add_widget(self.status_card)

        board_card = Card(padding=dp(8))
        self.board_widget = BoardWidget(self, size_hint=(1, 1))
        board_card.add_widget(self.board_widget)
        content.add_widget(board_card)

        self.score_row = self.make_score_row()
        content.add_widget(self.score_row)
        self.controls = self.make_controls()
        content.add_widget(self.controls)
        self.exit_btn = Pill("KÜÇÜLT", bg=(0.12, 0.20, 0.30, 1), size_hint=(None, None),
                             size=(dp(104), dp(36)), pos_hint={"right": 0.98, "top": 0.99})
        self.exit_btn.bind(on_release=lambda *_: self.toggle_fullscreen())
        root.add_widget(self.exit_btn)
        self._set_immersive_layout(False)
        self.refresh()
        Clock.schedule_interval(self._tick, 1 / 60.0)
        return root

    def _sfx_dir(self):
        try:
            base = self.user_data_dir
        except Exception:
            base = tempfile.gettempdir()
        return os.path.join(base, "turk_damasi_sfx")

    def make_header(self):
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(64))
        title = Label(text="[b]TÜRK DAMASI[/b]", markup=True, font_size=sp(26),
                      color=GOLD, size_hint_y=.62, halign="left", valign="bottom")
        title.bind(size=lambda w, s: setattr(w, "text_size", s))
        sub = Label(text="STRATEJİ  •  ZEKA  •  GELENEK", font_size=sp(10),
                    color=(.52, .68, .75, 1), size_hint_y=.38, halign="left", valign="top")
        sub.bind(size=lambda w, s: setattr(w, "text_size", s))
        box.add_widget(title)
        box.add_widget(sub)
        return box

    def _chip(self, text_color):
        card = Card(bg=CHIP_BG, radius=12, padding=[dp(8), 0])
        lbl = Label(text="", font_size=sp(12), bold=True, color=text_color,
                    halign="center", valign="middle")
        lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        card.add_widget(lbl)
        return card, lbl

    def make_score_row(self):
        row = BoxLayout(spacing=dp(8), size_hint_y=None, height=dp(40))
        card_w, self.score_w = self._chip((0.96, 0.97, 0.98, 1))
        card_m, self.move_lbl = self._chip((0.68, 0.77, 0.83, 1))
        card_b, self.score_b = self._chip((0.70, 0.76, 0.86, 1))
        row.add_widget(card_w)
        row.add_widget(card_m)
        row.add_widget(card_b)
        return row

    def make_controls(self):
        outer = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(190), spacing=dp(8))

        row1 = BoxLayout(spacing=dp(8), size_hint_y=None, height=dp(38))
        self.mode_btn = Pill("MOD: BİLGİSAYAR", bg=(0.12, 0.20, 0.30, 1))
        self.mode_btn.bind(on_release=self.change_mode)
        self.sound_btn = Pill("SES: AÇIK", bg=(0.12, 0.20, 0.30, 1), size_hint_x=.7)
        self.sound_btn.bind(on_release=self.toggle_sound)
        self.full_btn = Pill("TAM EKRAN", bg=(0.12, 0.20, 0.30, 1), size_hint_x=.9)
        self.full_btn.bind(on_release=self.toggle_fullscreen)
        row1.add_widget(self.mode_btn)
        row1.add_widget(self.sound_btn)
        row1.add_widget(self.full_btn)

        caption = Label(text="ZORLUK", font_size=sp(10), bold=True, color=(.52, .68, .75, 1),
                        size_hint_y=None, height=dp(16), halign="left", valign="middle")
        caption.bind(size=lambda w, s: setattr(w, "text_size", s))

        seg = Card(bg=SEG_BG, radius=16, size_hint_y=None, height=dp(50),
                   padding=dp(5), spacing=dp(5))
        self.level_btns = {}
        for name in LEVELS:
            b = Pill(name, bg=(0.12, 0.17, 0.25, 1))
            b.bind(on_release=lambda w, n=name: self.set_level(n))
            self.level_btns[name] = b
            seg.add_widget(b)

        self.row3 = BoxLayout(spacing=dp(8), size_hint_y=None, height=dp(50))
        self.undo_btn = Pill("GERİ AL", bg=(0.16, 0.22, 0.32, 1))
        self.undo_btn.bind(on_release=lambda *_: self.undo())
        self.hint_btn = Pill("İPUCU", bg=(0.12, 0.38, 0.34, 1))
        self.hint_btn.bind(on_release=lambda *_: self.hint())
        self.new_btn = Pill("YENİ OYUN", bg=(0.66, 0.40, 0.14, 1))
        self.new_btn.bind(on_release=lambda *_: self.new_game())

        outer.add_widget(row1)
        outer.add_widget(caption)
        outer.add_widget(seg)
        outer.add_widget(self.row3)
        self._paint_levels()
        self._update_actions()
        return outer

    def _update_actions(self):
        """Ipucu yalnizca bilgisayara karsi modda gorunur."""
        self.row3.clear_widgets()
        if self.mode == TWO_MODE:
            items = [self.undo_btn, self.new_btn]
        else:
            items = [self.undo_btn, self.hint_btn, self.new_btn]
        for w in items:
            self.row3.add_widget(w)

    def _walk(self, w):
        yield w
        for ch in w.children:
            for x in self._walk(ch):
                yield x

    def _set_immersive_layout(self, on):
        """Oyun modu: ust bolumleri gizler, tahta ekranin tamamini kaplar."""
        parts = ((self.header, dp(64)), (self.status_card, dp(42)),
                 (self.score_row, dp(40)), (self.controls, dp(190)))
        for w, h in parts:
            w.height = 0 if on else h
            w.opacity = 0 if on else 1
            for x in self._walk(w):
                x.disabled = on
        self.exit_btn.opacity = 1 if on else 0
        self.exit_btn.disabled = not on

    def toggle_fullscreen(self, *_):
        want = not self.fullscreen
        notes = []
        try:
            Window.fullscreen = "auto" if want else False
            notes.append("pencere modu ayarlandi")
        except Exception as e:
            notes.append("pencere hatasi: %s" % e.__class__.__name__)
        ok, info = _set_android_immersive(want)
        notes.append(info)
        self.fullscreen = want
        self.full_btn.set_active(want)
        self._set_immersive_layout(want)
        self.sfx.play("button")
        self.board_widget.redraw()

    # ---- ayarlar ----    # ---- ayarlar ----

    def change_mode(self, *_):
        self.mode = TWO_MODE if self.mode == AI_MODE else AI_MODE
        self.mode_btn.text = "MOD: " + ("2 OYUNCU" if self.mode == TWO_MODE else "BİLGİSAYAR")
        self._update_actions()
        self.sfx.play("button")
        self.new_game()

    def toggle_sound(self, *_):
        self.sfx.enabled = not self.sfx.enabled
        self.sound_btn.text = "SES: AÇIK" if self.sfx.enabled else "SES: KAPALI"
        self.sfx.play("button")

    def set_level(self, name):
        self.level = name
        self._paint_levels()
        self.sfx.play("button")
        self.flash("SEVİYE: " + name + "  (sonraki hamleden itibaren)")

    def _paint_levels(self):
        for name, b in self.level_btns.items():
            b.set_active(name == self.level)

    # ---- durum ve gorunum ----

    def is_human_turn(self):
        return not (self.mode == AI_MODE and self.turn == "b")

    def can_input(self):
        return (not (self.busy or self.animating or self.game_over)) and self.is_human_turn()

    def refresh(self):
        self.legal = [] if self.game_over else legal_moves(self.board, self.turn)
        self.must_capture = any(m[3] for m in self.legal)
        self.capturable = {(m[0], m[1]) for m in self.legal if m[3]}
        white = count_pieces(self.board, "w")
        black = count_pieces(self.board, "b")
        self.score_w.text = f"BEYAZ  {white} taş"
        self.score_b.text = f"SİYAH  {black} taş"
        self.move_lbl.text = f"Hamle {len(self.history)}"
        if not self.game_over:
            if self.busy:
                self.status.text = self.busy_label
            else:
                head = ("SIRA SENDE  •  Beyaz taşlar" if self.turn == "w"
                        else "SIRA SİYAHDA  •  Siyah taşlar")
                if self.must_capture and self.is_human_turn():
                    head += "  •  ALMA ZORUNLU"
                self.status.text = head
            self.status.color = NORMAL_TEXT
        self.board_widget.redraw()

    def flash(self, msg, color=NORMAL_TEXT):
        if self._flash_ev is not None:
            self._flash_ev.cancel()
        self.status.text = msg
        self.status.color = color
        self._flash_ev = Clock.schedule_once(self._end_flash, 1.5)

    def _end_flash(self, dt):
        self._flash_ev = None
        self.refresh()

    def shake(self, amount):
        self.shake_amp = max(self.shake_amp, amount)

    def target_squares(self):
        if self.selected is None or not self.can_input():
            return set()
        k = len(self.partial_path)
        prefix = tuple(self.partial_path)
        out = set()
        for mv in self.current_moves:
            if len(mv[2]) > k and mv[2][:k] == prefix:
                out.add(mv[2][k][0:2])
        return out

    def burst(self, x, y, col, n=14, strength=3.0):
        for _ in range(n):
            ang = random.uniform(0, 2 * math.pi)
            spd = random.uniform(0.4, 1.0) * strength
            life = random.uniform(0.45, 0.85)
            self.particles.append({"x": x, "y": y,
                                   "vx": math.cos(ang) * spd,
                                   "vy": math.sin(ang) * spd - 1.2,
                                   "life": life, "max": life,
                                   "col": col, "size": random.uniform(0.04, 0.09)})
        self.rings.append({"x": x, "y": y, "t": 0.0, "max": 0.45, "col": col})

    # ---- zamanlayici: animasyon, parcaciklar, sarsinti, dusunme noktalari ----

    def _tick(self, dt):
        dt = min(dt, 0.05)
        self.phase += dt

        if self.busy and self._flash_ev is None and not self.game_over:
            txt = self.busy_label + "." * (int(self.phase * 3) % 4)
            if txt != self.status.text:
                self.status.text = txt

        a = self.anim
        if a is not None:
            a["t"] += dt
            motion = MOTION_PER_SEG * a["segs"]
            m = min(1.0, a["t"] / motion)
            # alinan taslar jumper ustunden gectiginde (segmentin ortasi) patlar
            done_segs = min(a["segs"], int(m * a["segs"] + 0.5))
            while a["burst"] < done_segs and a["burst"] < len(a["captured"]):
                er, ec, _ = a["captured"][a["burst"]]
                a["burst"] += 1
                self.sfx.play("capture")
                self.burst(ec + 0.5, er + 0.5, SPARK, n=16, strength=3.4)
            if a["t"] >= motion + 0.05:
                self.anim = None
                if a["promoted"]:
                    pr, pc = a["promoted"]
                    if self.board[pr][pc] in ("w", "b"):
                        self.board[pr][pc] = self.board[pr][pc] + "k"
                    self.sfx.play("promote")
                    self.burst(pc + 0.5, pr + 0.5, PROMO_COL, n=26, strength=4.4)
                    self.rings.append({"x": pc + 0.5, "y": pr + 0.5, "t": -0.1, "max": 0.7,
                                       "col": PROMO_COL})
                self._after_move()

        for pt in self.particles:
            pt["life"] -= dt
            pt["x"] += pt["vx"] * dt
            pt["y"] += pt["vy"] * dt
            pt["vy"] += 5.0 * dt
        self.particles = [p for p in self.particles if p["life"] > 0]
        for rg in self.rings:
            rg["t"] += dt
        self.rings = [rg for rg in self.rings if rg["t"] < rg["max"]]

        if self.shake_amp > 0.001:
            self.shake_amp *= math.exp(-dt * 10.0)
            self.shake_px = dp(8) * self.shake_amp * math.sin(self.phase * 60.0)
        elif self.shake_px:
            self.shake_px = 0.0
            self.shake_amp = 0.0

        busy_fx = (self.anim is not None or bool(self.particles) or bool(self.rings)
                   or self.shake_px != 0.0)
        pulse_only = (self.selected is not None or (bool(self.capturable) and self.is_human_turn()))
        self._frame = getattr(self, "_frame", 0) + 1
        # hareket/efekt varsa her kare; sadece nabiz varsa 30 kare/sn (daha az is)
        if (busy_fx or (pulse_only and self._frame % 2 == 0)) and self.board_widget.cell > 0:
            self.board_widget.redraw()

    # ---- hamle yurutme ----

    def tap_square(self, r, c):
        if not self.can_input():
            return

        if self.selected is not None:
            if (r, c) == self.selected:
                self.clear_selection()
                self.refresh()
                return
            k = len(self.partial_path)
            prefix = tuple(self.partial_path)
            cands = [mv for mv in self.current_moves
                     if len(mv[2]) > k and mv[2][:k] == prefix]
            nxt = [mv for mv in cands if mv[2][k][0:2] == (r, c)]
            if nxt:
                done = [mv for mv in nxt if len(mv[2]) == k + 1]
                if done:
                    self.execute_move(done[0], len(self.partial_path))
                    return
                entry = nxt[0][2][k]
                self.partial_path.append(entry)
                self.sfx.play("capture")
                self.burst(entry[3] + 0.5, entry[2] + 0.5, SPARK, n=16, strength=3.4)
                self.refresh()
                return

        p = self.board[r][c]
        if p and p[0] == self.turn:
            self.select(r, c)
            return
        if self.selected is not None:
            self.invalid_tap()

    def select(self, r, c):
        self.partial_path = []
        moves = [m for m in self.legal if (m[0], m[1]) == (r, c)]
        if not moves:
            self.clear_selection()
            self.refresh()
            self.shake(0.4)
            self.sfx.play("illegal")
            msg = ("ALMA ZORUNLU  •  alabilen bir taş seç" if self.must_capture
                   else "Bu taşın hamlesi yok")
            self.flash(msg, WARN)
            return
        self.selected = (r, c)
        self.current_moves = moves
        self.sfx.play("select")
        self.refresh()

    def invalid_tap(self):
        self.shake(0.5)
        self.sfx.play("illegal")
        if self.partial_path:
            msg = "Sıçrama zincirini tamamla: parlayan kareye dokun"
        elif self.must_capture:
            msg = "ALMA ZORUNLU  •  parlayan hedeflerden birine dokun"
        else:
            msg = "Geçersiz hedef"
        self.flash(msg, WARN)

    def clear_selection(self):
        self.selected = None
        self.current_moves = []
        self.partial_path = []

    def execute_move(self, move, start_k=0):
        """Yasal bir hamleyi uygular ve animasyonunu baslatir. Sira degisimi hemen yapilir."""
        mover = self.turn
        opp = "b" if mover == "w" else "w"
        self.history.append((deepcopy(self.board), mover, dict(self.pending)))
        self.clear_selection()
        pts = [(move[0], move[1])] + [(nr, nc) for nr, nc, _, _ in move[2]]
        _, _, cr, cc, piece, captured = apply_move(self.board, move)
        # Terfi: apply_move terfiyi aninda yapti. Ayara gore ya hemen kalir,
        # ya da (TUDAF) karsi hamle bitene kadar adam olarak bekletilir.
        promote_sq = None
        if not is_king(piece) and is_king(self.board[cr][cc]):
            # apply_move terfiyi aninda yapti. Ayara gore ya geri alinip bekletilir ya da hemen kalir.
            if PROMOTE_AFTER_OPP:
                self.board[cr][cc] = piece
                self.pending[mover] = (cr, cc)
            else:
                promote_sq = (cr, cc)
        if opp in self.pending:
            pr, pc = self.pending.pop(opp)
            if self.board[pr][pc] == opp:
                promote_sq = (pr, pc)   # kural: karsi hamle bitince kral olur (animasyon sonunda)
        self.last_move = (pts[0], pts[-1])
        self.turn = opp
        k = self._pos_key()
        self.rep_counts[k] = self.rep_counts.get(k, 0) + 1
        self.animating = True
        self.anim = {"piece": piece, "pts": pts, "captured": captured,
                     "segs": len(pts) - 1, "t": start_k * MOTION_PER_SEG,
                     "burst": start_k, "promoted": promote_sq}
        if not captured:
            self.sfx.play("move")
        self.refresh()

    def _after_move(self):
        self.animating = False
        if self.check_game_end():
            self.refresh()
            return
        self.refresh()
        if self.mode == AI_MODE and self.turn == "b":
            self.start_ai()

    def _pos_key(self):
        return (tuple(tuple(row) for row in self.board), self.turn)

    def check_game_end(self):
        # Beraberlik (TUDAF): her tarafta bir tas kaldi, ya da ayni konum 3 kez olustu
        whites, blacks = count_pieces(self.board, "w"), count_pieces(self.board, "b")
        if (whites == 1 and blacks == 1) or self.rep_counts.get(self._pos_key(), 0) >= 3:
            self.game_over = True
            self.sfx.play("button")
            self.status.text = "BERABERE"
            self.status.color = GOLD
            Clock.schedule_once(lambda dt: self.show_result("BERABERE"), 0.9)
            return True
        if legal_moves(self.board, self.turn):
            return False
        self.game_over = True
        winner = "w" if self.turn == "b" else "b"
        if self.mode == AI_MODE:
            won = winner == "w"
            msg = "KAZANDIN!" if won else "BİLGİSAYAR KAZANDI"
        else:
            won = True
            msg = ("BEYAZ" if winner == "w" else "SİYAH") + " KAZANDI!"
        self.sfx.play("win" if won else "lose")
        if won:
            for _ in range(10):
                self.burst(random.uniform(0.5, 7.5), random.uniform(0.5, 7.5),
                           random.choice(CONFETTI), n=8, strength=2.6)
        self.status.text = msg
        self.status.color = GOLD
        Clock.schedule_once(lambda dt: self.show_result(msg), 0.9)
        return True

    def show_result(self, msg):
        content = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        content.add_widget(Label(text=msg, font_size=sp(22), bold=True, color=GOLD))
        b = Pill("YENİ OYUN", bg=(.55, .34, .12, 1), size_hint_y=None, height=dp(46))
        content.add_widget(b)
        pop = Popup(title="Oyun tamamlandı", content=content,
                    size_hint=(.8, .34), auto_dismiss=True)
        b.bind(on_release=lambda *_: (pop.dismiss(), self.new_game()))
        pop.open()

    # ---- yapay zeka ----

    def start_ai(self):
        self.busy = True
        self.busy_label = "BİLGİSAYAR DÜŞÜNÜYOR"
        self.refresh()
        token = self.game_token
        board_copy = deepcopy(self.board)
        depth, seconds = LEVELS[self.level]

        def worker():
            t0 = time.monotonic()
            mv = ai_search(board_copy, "b", depth, t0 + seconds)
            rest = MIN_THINK - (time.monotonic() - t0)
            if rest > 0:
                time.sleep(rest)
            Clock.schedule_once(lambda dt: self.finish_ai(token, mv), 0)

        threading.Thread(target=worker, daemon=True).start()

    def finish_ai(self, token, move):
        if token != self.game_token:
            return
        self.busy = False
        if self.game_over:
            self.refresh()
            return
        if move is None:
            self.check_game_end()
            self.refresh()
            return
        self.execute_move(move)

    def hint(self):
        if self.mode == TWO_MODE or not self.can_input() or not self.legal:
            return
        self.busy = True
        self.busy_label = "İPUCU HESAPLANIYOR"
        self.refresh()
        token = self.game_token
        board_copy = deepcopy(self.board)
        color = self.turn

        def worker():
            mv = ai_search(board_copy, color, 3, time.monotonic() + 0.8)
            Clock.schedule_once(lambda dt: self.finish_hint(token, mv), 0)

        threading.Thread(target=worker, daemon=True).start()

    def finish_hint(self, token, mv):
        if token != self.game_token:
            return
        self.busy = False
        if mv is None or self.game_over:
            self.refresh()
            return
        self.selected = (mv[0], mv[1])
        self.current_moves = [m for m in self.legal if (m[0], m[1]) == self.selected]
        self.partial_path = []
        self.refresh()
        self.flash("İPUCU: Parlayan taşı seç, hedef karelere dokun", ACCENT)

    # ---- geri al / yeni oyun ----

    def undo(self):
        if not self.history or self.busy or self.animating:
            return
        # Bilgisayara karsi oynarken insan sirasindaysa son iki hamleyi geri al.
        count = 2 if (self.mode == AI_MODE and self.turn == "w" and len(self.history) >= 2) else 1
        for _ in range(count):
            if self.history:
                self.board, self.turn, self.pending = self.history.pop()
        self.rep_counts = {}
        for b, t, _ in self.history:
            hk = (tuple(tuple(row) for row in b), t)
            self.rep_counts[hk] = self.rep_counts.get(hk, 0) + 1
        hk = self._pos_key()
        self.rep_counts[hk] = self.rep_counts.get(hk, 0) + 1
        self.game_over = False
        self.last_move = None
        self.clear_selection()
        self.sfx.play("undo")
        self.refresh()

    def new_game(self, *_):
        self.game_token += 1
        self.board = initial_board()
        self.turn = "w"
        self.history = []
        self.pending = {}
        self.rep_counts = {self._pos_key(): 1}
        self.busy = False
        self.busy_label = ""
        self.animating = False
        self.anim = None
        self.game_over = False
        self.last_move = None
        self.particles = []
        self.rings = []
        self.clear_selection()
        self.refresh()


if __name__ == "__main__":
    TurkishDraughtsApp().run()
