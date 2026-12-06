# -*- coding: utf-8 -*-
"""음악 영상 비주얼. 곡마다 스타일(건반 / LP / 건반+LP / 카세트 릴 / 주파수 막대)을 랜덤으로 바꾸고, 곡 사이는 부드럽게 섞는다.

앨범 영상:  python visual.py album --audio out/vol01.mp3 --tracks out/vol01_tracks.json --out out/vol01.mp4 [--seed 1] [--styles keys,lp,both,cassette,spectrum] [--w 1280 --h 720]
미리보기:   python visual.py preview --style lp --midi a.mid --audio a.mp3 --start 24 --dur 20 --out prev.mp4
건반은 MIDI의 실제 음 길이에 맞춰 눌리고, 주파수 막대는 실제 소리에서 계산한다. 배경은 곡마다 다른 임시 배경(나중에 AI 이미지로 교체)."""
import argparse, json, math, os, random, subprocess
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import pretty_midi as pm

_S = float(os.environ.get("VIDEO_H", "1080")) / 720                 # 화면 높이(기본 1080p). 720 으로 줄이려면 환경변수 VIDEO_H=720
W, H, FPS = int(1280 * _S), int(720 * _S), 24
FONT = str(Path(__file__).parent / "fonts" / "NanumMyeongjo-ExtraBold.ttf")
AMBER = (255, 196, 120)
STYLES = ["keys", "lp", "both", "cassette", "spectrum"]
def F(sz): return ImageFont.truetype(FONT, int(sz))

def background(seed):
    rnd = np.random.RandomState(seed); pal = [([18, 24, 36], [46, 30, 28]), ([16, 28, 30], [40, 34, 24]), ([28, 20, 34], [50, 28, 26]), ([14, 20, 32], [34, 34, 40])][seed % 4]
    y = np.linspace(0, 1, H)[:, None, None]; im = (np.array(pal[0]) * (1 - y) + np.array(pal[1]) * y) * np.ones((H, W, 3))
    img = Image.fromarray(im.astype("uint8")); d = ImageDraw.Draw(img, "RGBA"); cols = [[255, 190, 110], [255, 150, 90], [140, 170, 220], [200, 130, 170]]
    for _ in range(26):
        x, yy, r = rnd.randint(0, W), rnd.randint(40, 420), rnd.randint(18, 70); d.ellipse([x - r, yy - r, x + r, yy + r], fill=tuple(cols[rnd.randint(0, 4)]) + (int(rnd.randint(14, 40)),))
    a = np.asarray(img.filter(ImageFilter.GaussianBlur(14))).astype("float32"); yy, xx = np.ogrid[:H, :W]
    return a * np.clip(1 - .55 * (((xx - W / 2) / (W / 1.25)) ** 2 + ((yy - H / 2) / (H / 1.15)) ** 2), .25, 1)[..., None]

BRIGHT = float(os.environ.get("BG_BRIGHT", "0") or 0)      # 0=기본(어둡고 따뜻하게), 0.9 안팎=밝고 맑게 (겨울 등)
SNOW = os.environ.get("SNOW", "0") == "1"
_SN = np.random.RandomState(7); _SN_N = 130
_SN_X, _SN_S, _SN_R, _SN_P, _SN_A = _SN.rand(_SN_N), .035 + _SN.rand(_SN_N) * .06, 1.2 + _SN.rand(_SN_N) ** 2 * 3.6, _SN.rand(_SN_N) * 6.28, .5 + _SN.rand(_SN_N) * .5
def draw_snow(fr, T):
    """눈 내리는 효과: 결정 입자가 천천히 떨어지며 좌우로 살랑인다 (큰 입자일수록 빠르고 선명)"""
    d = ImageDraw.Draw(fr, "RGBA"); k = H / 720
    for i in range(_SN_N):
        y = ((T * _SN_S[i] * (.6 + _SN_R[i] / 4)) + i / _SN_N) % 1.0 * (H + 20) - 10; x = (_SN_X[i] + .02 * np.sin(T * .6 + _SN_P[i])) % 1.0 * W; r = _SN_R[i] * k
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, int(150 + 90 * _SN_A[i])))


RAIN = os.environ.get("RAIN", "0") == "1"
_RN = np.random.RandomState(11); _RN_N = 150; _RD_N = 46
_RN_X, _RN_S, _RN_L, _RN_A = _RN.rand(_RN_N), 1.1 + _RN.rand(_RN_N) * .9, 14 + _RN.rand(_RN_N) * 30, .25 + _RN.rand(_RN_N) * .4
_RD_X, _RD_Y, _RD_R, _RD_V, _RD_P = _RN.rand(_RD_N), _RN.rand(_RD_N), 3 + _RN.rand(_RD_N) ** 2 * 7, _RN.rand(_RD_N) * .012, _RN.rand(_RD_N) * 90
def draw_rain(fr, T):
    """비 효과: 비스듬한 빗줄기 + 창문 유리에 맺혀 가끔 흘러내리는 물방울 (빗소리 없이 화면만)"""
    ov = Image.new("RGBA", fr.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov); k = H / 720
    for i in range(_RN_N):       # 빗줄기
        y = (T * _RN_S[i] + i / _RN_N * 7.3) % 1.0 * (H + 60) - 30; x = (_RN_X[i] - .05 * T * _RN_S[i]) % 1.0 * W; L = _RN_L[i] * k
        d.line([x, y, x - L * .22, y + L], fill=(205, 225, 245, int(255 * _RN_A[i])), width=max(1, int(1.4 * k)))
    for i in range(_RD_N):       # 유리창 물방울: 가만히 맺혀 있다가 주기적으로 한 번 흘러내림
        cyc = (T + _RD_P[i]) % (38 + i % 7 * 6); slide = min(max(0.0, cyc - 30) * (10 + _RD_V[i] * 1500) * k, 90 * k)
        x = _RD_X[i] * W; y = (_RD_Y[i] * H + slide) % H; r = _RD_R[i] * k
        if slide > 0: d.line([x, y - slide, x, y], fill=(220, 235, 250, 28), width=max(1, int(r * .5)))
        d.ellipse([x - r * .8, y - r, x + r * .8, y + r], fill=(215, 232, 250, 55), outline=(240, 248, 255, 130), width=1)
        d.ellipse([x - r * .35, y - r * .65, x + r * .05, y - r * .2], fill=(255, 255, 255, 170))
    fr.alpha_composite(ov)

FIREWORKS = os.environ.get("FIREWORKS", "0") == "1"
_FW_COLS = [(255, 120, 190), (255, 210, 90), (110, 220, 255), (170, 130, 255), (255, 150, 80), (140, 255, 190)]
def draw_fireworks(fr, T):
    """폭죽/불꽃: 3~4초마다 어딘가에서 터져 방사형 불똥이 퍼졌다가 중력으로 처지며 사라진다 (결정적이라 프레임마다 같은 결과)"""
    d = ImageDraw.Draw(fr, "RGBA"); k = H / 720; per = 2.4
    for n in range(int(T / per) - 2, int(T / per) + 1):
        if n < 0: continue
        rs = np.random.RandomState(n * 7919 + 13)
        for b in range(1 + (n % 2)):          # 가끔 두 발 동시에
            t0 = n * per + b * .35 + rs.rand() * .8; u = T - t0
            if u < 0 or u > 2.6: continue
            cx, cy = (.12 + .76 * rs.rand()) * W, (.1 + .45 * rs.rand()) * H; col = _FW_COLS[rs.randint(0, len(_FW_COLS))]; col2 = _FW_COLS[rs.randint(0, len(_FW_COLS))]
            nP = 96; ang = np.linspace(0, 6.283, nP, endpoint=False) + rs.rand(); sp = (150 + 110 * rs.rand(nP)) * k
            if u < .45:        # 솟아오르는 꼬리
                yy = cy + (1 - u / .45) * 260 * k; d.ellipse([cx - 3 * k, yy - 3 * k, cx + 3 * k, yy + 3 * k], fill=(255, 235, 190, 230)); continue
            e = u - .45; fade = max(0.0, 1 - e / 2.0)
            for j in range(nP):
                r = sp[j] * (1 - np.exp(-e * 2.6)) / 1.0; x = cx + np.cos(ang[j]) * r; y = cy + np.sin(ang[j]) * r + 90 * k * e * e; c = col if j % 3 else col2; s = (4.6 - 2 * e / 2) * k
                d.ellipse([x - s, y - s, x + s, y + s], fill=c + (int(235 * fade),))
                if e < 1.2: x2 = x - np.cos(ang[j]) * r * .12; y2 = y - np.sin(ang[j]) * r * .12; d.ellipse([x2 - s * .6, y2 - s * .6, x2 + s * .6, y2 + s * .6], fill=c + (int(110 * fade),))

def load_bg(path):
    """AI 배경 이미지를 1280x720으로 맞추고 어둡고 따뜻하게, 가장자리를 어둡게 (비주얼과 글자가 잘 보이도록)"""
    im = Image.open(path).convert("RGB").filter(ImageFilter.GaussianBlur(3)); w, h = im.size   # 약한 블러: 혹시 생긴 글자를 읽을 수 없게 + 아날로그 느낌
    r = max(W / w, H / h); im = im.resize((int(w * r) + 1, int(h * r) + 1), Image.LANCZOS)
    ox, oy = (im.width - W) // 2, (im.height - H) // 2; a = np.asarray(im.crop((ox, oy, ox + W, oy + H))).astype("float32") * (BRIGHT or .62)
    a *= (np.array([.98, 1.01, 1.06]) if SNOW else np.array([1.02, 1.0, 1.02])) if BRIGHT else np.array([1.04, 1.0, .93]); yy, xx = np.ogrid[:H, :W]
    return np.clip(a, 0, 255) * np.clip(1 - (.3 if BRIGHT else .6) * (((xx - W / 2) / (W / 1.2)) ** 2 + ((yy - H / 2) / (H / 1.1)) ** 2), .3, 1)[..., None]

def keyboard_layout(lo=36, hi=96, x0=90, x1=W - 90):
    whites = [m for m in range(lo, hi + 1) if m % 12 in (0, 2, 4, 5, 7, 9, 11)]; wk = (x1 - x0) / len(whites); pos = {}
    for i, m in enumerate(whites): pos[m] = (x0 + i * wk, wk, False)
    for m in range(lo, hi + 1):
        if m % 12 in (1, 3, 6, 8, 10) and (m - 1) in pos: pos[m] = (pos[m - 1][0] + wk * .68, wk * .64, True)
    return pos

def draw_keys(fr, pos, h, t, notes, ybase):
    d = ImageDraw.Draw(fr, "RGBA"); act = {}
    for n in notes:
        if n.start <= t:
            e = 1.0 if t <= n.end else max(0.0, 1 - (t - n.end) / .35)
            if e > 0: act[n.pitch] = max(act.get(n.pitch, 0), e * (.6 + .4 * n.velocity / 127))
    for blk in (False, True):
        for m, (x, w, b) in pos.items():
            if b != blk: continue
            hh = h * (.62 if b else 1.0); e = act.get(m, 0); base = (28, 26, 30) if b else (222, 214, 200)
            d.rectangle([x, ybase, x + w - 1.5, ybase + hh + (3 * e if not b else 0)], fill=tuple(int(base[i] * (1 - e) + AMBER[i] * e) for i in range(3)) + (235,), outline=(10, 10, 12, 255))
            if e > .05: d.rectangle([x - 4, ybase - 14 * e, x + w + 2, ybase], fill=AMBER + (int(60 * e),))

def make_record(size, label=(196, 74, 56), num=""):
    S = size * 2; rec = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(rec); d.ellipse([0, 0, S - 1, S - 1], fill=(14, 14, 16, 255))
    for r in range(int(S * .24), int(S * .49), 6): d.ellipse([S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r], outline=(32, 32, 36, 255))
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
    for ang in (35, 215): sd.pieslice([0, 0, S - 1, S - 1], ang - 9, ang + 9, fill=(255, 255, 255, 34))
    rec = Image.alpha_composite(rec, sh.filter(ImageFilter.GaussianBlur(10))); d = ImageDraw.Draw(rec); lr = int(S * .17)
    d.ellipse([S / 2 - lr, S / 2 - lr, S / 2 + lr, S / 2 + lr], fill=label + (255,)); f = F(S * .028)
    d.text((S / 2, S / 2 - S * .06), "B-SIDE NIGHT", font=f, fill=(250, 226, 190), anchor="mm"); d.text((S / 2, S / 2 + S * .075), f"SIDE B · {num}" if num else "SIDE B · 33 RPM", font=f, fill=(250, 226, 190), anchor="mm")
    d.ellipse([S / 2 - 7, S / 2 - 7, S / 2 + 7, S / 2 + 7], fill=(14, 14, 16, 255)); return rec.resize((size, size), Image.LANCZOS)

def draw_record(fr, rec, size, cx, cy, tl, arm=True):
    sh = Image.new("RGBA", fr.size, (0, 0, 0, 0)); ImageDraw.Draw(sh).ellipse([cx - size / 2 - 14, cy - size / 2 + 8, cx + size / 2 + 14, cy + size / 2 + 30], fill=(0, 0, 0, 120))
    fr.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14))); fr.alpha_composite(rec.rotate(-tl * 360 * .555, resample=Image.BICUBIC), (int(cx - size / 2), int(cy - size / 2)))
    if not arm: return
    d = ImageDraw.Draw(fr, "RGBA"); px, py = cx + size * .62, cy - size * .55
    d.line([(px, py), (cx + size * .22, cy - size * .08)], fill=(200, 196, 190, 255), width=7); d.ellipse([px - 16, py - 16, px + 16, py + 16], fill=(120, 116, 112, 255))

def draw_cassette(fr, cx, cy, tl, prog, title):
    d = ImageDraw.Draw(fr, "RGBA"); w, h = 500, 320; x0, y0 = cx - w / 2, cy - h / 2
    d.rounded_rectangle([x0 + 8, y0 + 14, x0 + w + 8, y0 + h + 14], 18, fill=(0, 0, 0, 110))
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 18, fill=(60, 56, 54, 255), outline=(20, 18, 18, 255), width=3)
    d.rounded_rectangle([x0 + 28, y0 + 22, x0 + w - 28, y0 + 140], 10, fill=(232, 214, 176, 255)); d.rectangle([x0 + 28, y0 + 22, x0 + w - 28, y0 + 50], fill=(196, 74, 56, 255))
    d.text((cx, y0 + 38), "SIDE B", font=F(18), fill=(250, 230, 200), anchor="mm"); d.text((cx, y0 + 96), title, font=F(24), fill=(60, 40, 30), anchor="mm")
    d.rounded_rectangle([x0 + 70, y0 + 165, x0 + w - 70, y0 + 255], 40, fill=(26, 24, 24, 255))
    for side, frac in ((-1, 1 - prog), (1, prog)):         # 테이프가 감기며 왼쪽 릴은 줄고 오른쪽 릴은 커짐
        rx = cx + side * 105; ry = y0 + 210; r = 20 + 22 * frac
        d.ellipse([rx - r, ry - r, rx + r, ry + r], fill=(70, 46, 34, 255)); d.ellipse([rx - 18, ry - 18, rx + 18, ry + 18], fill=(225, 220, 210, 255))
        for k in range(6):
            a = tl * 2 * math.pi * 1.1 * (1 if side > 0 else 1) + k * math.pi / 3; d.line([(rx + 5 * math.cos(a), ry + 5 * math.sin(a)), (rx + 17 * math.cos(a), ry + 17 * math.sin(a))], fill=(40, 38, 38, 255), width=4)
        d.ellipse([rx - 5, ry - 5, rx + 5, ry + 5], fill=(40, 38, 38, 255))
    d.polygon([(x0 + 150, y0 + h), (x0 + 175, y0 + h - 40), (x0 + w - 175, y0 + h - 40), (x0 + w - 150, y0 + h)], fill=(40, 38, 36, 255))

def spectrum_bars(audio, sr, t, prev, nb=56):
    i = int(t * sr); seg = audio[i:i + 2048]
    if len(seg) < 2048: seg = np.pad(seg, (0, 2048 - len(seg)))
    mag = np.abs(np.fft.rfft(seg * np.hanning(2048))); fr = np.fft.rfftfreq(2048, 1 / sr); edges = np.geomspace(60, 6500, nb + 1); out = np.zeros(nb)
    for k in range(nb):
        m = (fr >= edges[k]) & (fr < edges[k + 1]); out[k] = mag[m].mean() if m.any() else 0
    out = np.log1p(out * 5) / 4.5; out = np.clip(out, 0, 1); return np.maximum(out, prev * .86)

def draw_spectrum(fr, bars):
    d = ImageDraw.Draw(fr, "RGBA"); n = len(bars); cw, ch = fr.size; x0, x1, yb = 10, cw - 10, ch - 90; bw = (x1 - x0) / n
    for k, v in enumerate(bars):
        h = 8 + v * 270; x = x0 + k * bw; d.rounded_rectangle([x + 2, yb - h, x + bw - 2, yb], 3, fill=AMBER + (int(120 + 110 * v),))
        d.rounded_rectangle([x + 2, yb + 6, x + bw - 2, yb + 6 + h * .22], 3, fill=AMBER + (40,))      # 바닥 반사

CW, CH, WS = 800, 460, 2          # 위젯 캔버스(2배 크기로 그린 뒤 줄여 선명하게) -> 실제 400x230
MARGIN = int(48 * _S)

class Scene:
    def __init__(self, style, notes, title, seed, dur, corner="br", bg_path=None):
        self.style, self.notes, self.title, self.dur, self.corner = style, notes, title, dur, corner
        self.bg = load_bg(bg_path) if bg_path and os.path.exists(bg_path) else background(seed); self.pos = keyboard_layout(36, 96, 0, CW); self.bars = np.zeros(56)
        self.rec = make_record(400 if style == "lp" else 280) if style in ("lp", "both") else None
    def widget(self, tl, audio, sr, t_abs):
        w = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); s = self.style; R = self.corner == "br"      # 모서리 쪽으로 붙여 정렬
        if s == "keys": draw_keys(w, self.pos, 170, tl, self.notes, CH - 200)
        elif s == "lp": draw_record(w, self.rec, 400, CW - 250 if R else 250, CH * .5, tl)
        elif s == "both": draw_record(w, self.rec, 280, CW - 190 if R else 190, CH * .32, tl); draw_keys(w, self.pos, 110, tl, self.notes, CH - 140)
        elif s == "cassette": draw_cassette(w, CW - 255 if R else 255, CH / 2, tl, min(1, tl / max(1, self.dur)), self.title)
        elif s == "spectrum": self.bars = spectrum_bars(audio, sr, t_abs, self.bars); draw_spectrum(w, self.bars)
        return w.resize((int(CW // WS * _S), int(CH // WS * _S)), Image.LANCZOS)
    def base(self, tl, grain):
        z = 1 + .03 * min(1, tl / max(1, self.dur)); a = self.bg
        if z > 1:
            im = Image.fromarray(a.astype("uint8")).resize((int(W * z), int(H * z)), Image.BILINEAR); ox, oy = int(W * (z - 1) / 2), int(H * (z - 1) / 2); a = np.asarray(im.crop((ox, oy, ox + W, oy + H))).astype("float32")
        return Image.fromarray(np.clip(a + grain, 0, 255).astype("uint8")).convert("RGBA")
    def frame(self, tl, grain, audio=None, sr=16000, t_abs=0):
        fr = self.base(tl, grain); wd = self.widget(tl, audio, sr, t_abs)
        right = self.corner == "br"; wx = W - MARGIN - wd.width if right else MARGIN; wy = H - MARGIN - wd.height
        d = ImageDraw.Draw(fr, "RGBA")       # 제목은 좌상단에 작게 (우하단은 유튜브 워터마크 자리)
        sh = Image.new("RGBA", wd.size, (0, 0, 0, 0)); fr.alpha_composite(wd, (int(wx), int(wy)))
        d.text((MARGIN, MARGIN + int(30 * _S)), self.title, font=F(26 * _S), fill=(250, 236, 214, 235), anchor="ls")
        if getattr(self, "title_en", ""): d.text((MARGIN, MARGIN + int(58 * _S)), self.title_en, font=F(17 * _S), fill=(235, 220, 196, 200), anchor="ls")
        return fr

def load_audio(path, sr=16000):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)

def encoder(audio, out, start=None, dur=None, w=W, h=H):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if start is not None: cmd += ["-ss", str(start), "-t", str(dur)]
    cmd += ["-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k"]
    if dur: cmd += ["-t", str(dur)]
    if (w, h) != (W, H): cmd[cmd.index("-c:v"):cmd.index("-c:v")] = ["-vf", f"scale={w}:{h}"]
    return subprocess.Popen(cmd + [out], stdin=subprocess.PIPE)

def grains(): 
    rnd = np.random.RandomState(1); return [rnd.randn(H // 2, W // 2, 1).repeat(2, 0).repeat(2, 1).astype("float32") * 2.2 for _ in range(6)]

def render_album(audio, tracks, out, seed=1, styles=None, base_dir=".", w=W, h=H, xfade=6.0, blend=1.5, corners="bl"):
    styles = styles or STYLES; rnd = random.Random(seed); sr = 16000; a16 = load_audio(audio, sr); gr = grains(); last = None; scenes = []
    for t in tracks:
        st = rnd.choice([s for s in styles if s != last] or styles); last = st; t["style"] = st
        mid = os.path.join(base_dir, t["midi"]); notes = [n for i in pm.PrettyMIDI(mid).instruments for n in i.notes]
        corner = corners if corners in ("br", "bl") else rnd.choice(["br", "bl"]); t["corner"] = corner
        scenes.append((t["start"], Scene(st, notes, t["title"], seed * 100 + t["i"], t["dur"], corner, os.path.join(base_dir, t["bg"]) if t.get("bg") else None), t["start"] + t["dur"]))
    total = len(a16) / sr; p = encoder(audio, out, w=w, h=h); bounds = [tracks[i + 1]["start"] + xfade / 2 for i in range(len(tracks) - 1)] + [1e9]
    for k in range(int(total * FPS)):
        T = k / FPS; g = gr[k % 6]
        def fr(j): return scenes[j][1].frame(max(0, T - scenes[j][0]), g, a16, sr, T).convert("RGB")
        near = next((j for j in range(len(bounds) - 1) if abs(T - bounds[j]) < blend / 2), None)
        if near is not None:       # 곡이 바뀌는 지점: 두 장면을 부드럽게 섞음
            f = Image.blend(fr(near), fr(near + 1), (T - bounds[near] + blend / 2) / blend)
        else:
            f = fr(next(j for j, bb in enumerate(bounds) if T < bb))
        p.stdin.write(np.asarray(f.convert("RGB")).tobytes())
        if k % (FPS * 300) == 0: print(f"  {T / 60:.0f}/{total / 60:.0f}분", flush=True)
    p.stdin.close(); p.wait(); print("완료:", out)

LABELS = [(196, 74, 56), (190, 138, 62), (66, 112, 104), (140, 86, 112), (84, 96, 140)]
def _ease(x): x = min(1, max(0, x)); return x * x * (3 - 2 * x)
def _arm_geom(size, cx, cy):
    P = (cx + size * .62, cy - size * .55); L = math.hypot(P[0] - (cx + size * .22), P[1] - (cy - size * .08))
    def ang_for(r):      # 바늘 끝이 레코드 중심에서 r 만큼 떨어지는 각도
        best = min((abs(math.hypot(P[0] + L * math.cos(t) - cx, P[1] + L * math.sin(t) - cy) - r), t) for t in np.linspace(1.2, 3.2, 2000)); return best[1]
    return P, L, ang_for(size * .47), ang_for(size * .23)
def draw_lp(w, rec, size, cx, cy, ang_deg, geom, theta, lift, alpha, dy):
    P, L, _, _ = geom; cy += dy
    if alpha <= 0: return
    P = (P[0], P[1] + dy); tip = (P[0] + L * math.cos(theta), P[1] + L * math.sin(theta))
    layer = Image.new("RGBA", w.size, (0, 0, 0, 0)); draw_record(layer, rec, size, cx, cy, ang_deg / (360 * .555), arm=False)
    sh = Image.new("RGBA", w.size, (0, 0, 0, 0)); o = 6 + 34 * lift
    ImageDraw.Draw(sh).line([(P[0] + o, P[1] + o), (tip[0] + o, tip[1] + o)], fill=(0, 0, 0, int(90 - 40 * lift)), width=9); layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5 + 8 * lift)))
    d = ImageDraw.Draw(layer, "RGBA"); d.line([P, tip], fill=(206, 202, 196, 255), width=7); d.ellipse([P[0] - 16, P[1] - 16, P[0] + 16, P[1] + 16], fill=(120, 116, 112, 255))
    hx, hy = tip; d.ellipse([hx - 10, hy - 10, hx + 10, hy + 10], fill=(150, 146, 142, 255))
    if alpha < 1: layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    w.alpha_composite(layer)
D0, D1, END = .4, 1.1, 3.0        # 처음에만: 바늘 내리기 시작/착지(초), 앨범 끝나기 전 바늘 올리는 시점
def needle_sfx(audio, out, bounds, total, vol=1.0):
    """처음 바늘 착지(아주 작은 툭 + 지지직)와, 곡 사이 홈 구간을 지나는 은은한 지직임만 합성해 원래 소리 위에 얹는다."""
    SR = 48000; raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", audio, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2).copy(); rnd = np.random.RandomState(5)
    def add(t, sig):
        i = int(t * SR)
        if i < 0 or i >= len(x): return
        sig = sig[:len(x) - i]; x[i:i + len(sig)] += (sig * vol)[:, None]
    def thump(dur, f, amp):
        t = np.arange(int(SR * dur)) / SR; return amp * np.sin(2 * np.pi * f * t * (1 - .3 * t / dur)) * np.exp(-t / (dur / 4))
    def crackle(dur, amp, env):
        n = int(SR * dur); e = env(n); sig = np.zeros(n)
        for i in np.flatnonzero(rnd.rand(n) < 70 / SR * (1 + 2 * e)): sig[i] = rnd.randn() * amp * (.3 + rnd.rand())
        return (np.convolve(sig, np.hanning(5), "same") + rnd.randn(n) * amp * .08) * e
    c = crackle(1.2, .03, lambda n: np.exp(-np.arange(n) / SR / .5)); c[:9600] += thump(.2, 90, .05); add(D1, c)           # 맨 처음 바늘 착지
    for b in bounds: add(b - 1.5, crackle(3.0, .022, lambda n: np.sin(np.linspace(0, np.pi, n)) ** 2))                   # 곡 사이 홈 구간(살짝 지직)
    c = crackle(.4, .02, lambda n: np.exp(-np.arange(n) / SR / .15)); c[:4800] += thump(.1, 110, .03); add(total - END, c)  # 마지막에 바늘 올림
    __import__("soundfile").write(out, np.clip(x, -1, 1), SR)
def render_lp(audio, tracks, out, base_dir=".", w=W, h=H, xfade=6.0, blend=1.5, t0=None, t1=None, sfx=True, caps=False):
    """LP 한 장이 앨범 내내 계속 돈다: 처음에 판이 올라오고 바늘이 내려앉은 뒤, 바늘은 홈을 따라 천천히 안쪽으로 이동. 곡이 바뀔 땐 제목만 바뀌고(홈 사이를 지나는 은은한 지직임) 마지막에 바늘이 올라간다."""
    sr = 16000; a16 = load_audio(audio, sr); gr = grains(); size = 400; cx, cy = 250, CH * .5; geom = _arm_geom(size, cx, cy); th_out, th_in = geom[2], geom[3]; th_rest = th_out + .5
    scenes = [Scene("lp", [], t["title"], 700 + t["i"], t["dur"], "bl", os.path.join(base_dir, t["bg"]) if t.get("bg") else None) for t in tracks]; rec = make_record(size); n = len(tracks)
    total = len(a16) / sr; B = [tracks[i + 1]["start"] + xfade / 2 for i in range(n - 1)] + [total]; bounds = B[:-1] + [1e9]; S = [0.0] + B[:-1]; e0 = total - END
    if sfx: mixed = out + ".sfx.wav"; needle_sfx(audio, mixed, B[:-1], total); audio = mixed
    t0 = 0 if t0 is None else t0; t1 = total if t1 is None else min(t1, total); p = encoder(audio, out, t0, t1 - t0, w, h) if (t0 or t1 < total) else encoder(audio, out, w=w, h=h); ang = 0.0
    for k in range(int(t0 * FPS), int(t1 * FPS)):
        T = k / FPS; g = gr[k % 6]
        def base(j): return scenes[j].base(max(0, T - tracks[j]["start"]), g)
        near = next((j for j in range(n - 1) if abs(T - bounds[j]) < blend / 2), None)
        f = Image.blend(base(near), base(near + 1), (T - bounds[near] + blend / 2) / blend) if near is not None else base(next(j for j, bb in enumerate(bounds) if T < bb))
        wd = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); fr = f.convert("RGBA")
        if SNOW: draw_snow(fr, T)
        if RAIN: draw_rain(fr, T)
        if FIREWORKS: draw_fireworks(fr, T)
        d = ImageDraw.Draw(fr, "RGBA")
        alpha = _ease(T / .8); spd = _ease(T / 1.6) * (1 - .75 * _ease((T - (e0 + .5)) / 2.0)); ang += spd / FPS * 360 * .555
        if T < D0: th, lift = th_rest, 1.0
        elif T < D1: th = th_rest + (th_out - th_rest) * _ease((T - D0) / (D1 - D0)); lift = 1 - _ease((T - D1 + .3) / .3)
        elif T < e0: th, lift = th_out + (th_in - th_out) * (T - D1) / max(1, e0 - D1), 0.0
        else: x = T - e0; th = th_in + (th_rest - th_in) * _ease((x - .4) / .8); lift = _ease(x / .4)
        draw_lp(wd, rec, size, cx, cy, ang, geom, th, lift, alpha, (1 - alpha) * 70)
        for j in range(n):          # 곡 제목: 이전 제목이 사라진 뒤 새 제목이 나타남
            ta = int(235 * _ease((T - (S[j] + (.3 if j else 1.0))) / 1.0) * (1 - _ease((T - (B[j] - 1.6)) / .7) if j < n - 1 else 1))
            if ta > 0: d.text((MARGIN, MARGIN + int(30 * _S)), tracks[j]["title"], font=F(26 * _S), fill=(250, 236, 214, ta), anchor="ls")
            if ta > 0 and tracks[j].get("title_en"): d.text((MARGIN, MARGIN + int(58 * _S)), tracks[j]["title_en"], font=F(17 * _S), fill=(235, 220, 196, int(ta * .85)), anchor="ls")
        if caps:            # 곡 시작 3초 뒤 7초간 한 줄 서사(천천히 나타났다 사라짐)
            for j in range(n):
                c0 = S[j] + (4.0 if not j else 3.5); ca = int(200 * _ease((T - c0) / 1.5) * (1 - _ease((T - (c0 + 5.5)) / 1.5)))
                if ca > 0 and tracks[j].get("cap"):
                    d.text((MARGIN, MARGIN + int(92 * _S)), tracks[j]["cap"], font=F(20 * _S), fill=(240, 226, 204, ca), anchor="ls")
                    if tracks[j].get("cap_en"): d.text((MARGIN, MARGIN + int(118 * _S)), tracks[j]["cap_en"], font=F(14 * _S), fill=(225, 210, 188, int(ca * .8)), anchor="ls")
        wd = wd.resize((int(CW // WS * _S), int(CH // WS * _S)), Image.LANCZOS); fr.alpha_composite(wd, (MARGIN, H - MARGIN - wd.height))
        p.stdin.write(np.asarray(fr.convert("RGB")).tobytes())
        if k % (FPS * 300) == 0: print(f"  {T / 60:.0f}/{total / 60:.0f}분", flush=True)
    p.stdin.close(); p.wait()
    if sfx:
        try: os.remove(mixed)
        except OSError: pass
    print("완료:", out)

def render_preview(style, midi, audio, start, dur, title, out):
    notes = [n for i in pm.PrettyMIDI(midi).instruments for n in i.notes]; a16 = load_audio(audio); gr = grains(); sc = Scene(style, notes, title, 3, dur); p = encoder(audio, out, start, dur)
    for k in range(int(dur * FPS)): p.stdin.write(np.asarray(sc.frame(k / FPS, gr[k % 6], a16, 16000, start + k / FPS).convert("RGB")).tobytes())
    p.stdin.close(); p.wait(); print("완료:", out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["album", "preview"]); ap.add_argument("--audio", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tracks", default=""); ap.add_argument("--seed", type=int, default=1); ap.add_argument("--styles", default=",".join(STYLES)); ap.add_argument("--corner", default="bl", choices=["br", "bl", "random"], help="비주얼 위치: 우하단/좌하단/곡마다 랜덤"); ap.add_argument("--w", type=int, default=W); ap.add_argument("--h", type=int, default=H); ap.add_argument("--lp", action="store_true", help="LP 한 가지 스타일만 (바늘 내려오기/곡 바뀔 때 판 교체)"); ap.add_argument("--captions", action="store_true", help="LP 영상에 곡마다 한 줄 서사 표시"); ap.add_argument("--no-sfx", action="store_true", help="LP 바늘 효과음 끄기"); ap.add_argument("--t0", type=float, default=None); ap.add_argument("--t1", type=float, default=None)
    ap.add_argument("--style", default="keys", choices=STYLES); ap.add_argument("--midi", default=""); ap.add_argument("--start", type=float, default=0); ap.add_argument("--dur", type=float, default=20); ap.add_argument("--title", default="밤 열한 시의 피아노")
    a = ap.parse_args()
    if a.mode == "album":
        tr = json.load(open(a.tracks, encoding="utf-8"))
        if a.lp: render_lp(a.audio, tr, a.out, os.path.dirname(os.path.abspath(a.tracks)), a.w, a.h, t0=a.t0, t1=a.t1, sfx=not a.no_sfx, caps=a.captions); raise SystemExit
        render_album(a.audio, tr, a.out, a.seed, a.styles.split(","), os.path.dirname(os.path.abspath(a.tracks)), a.w, a.h, corners=a.corner)
        json.dump(tr, open(a.out + ".styles.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    else:
        render_preview(a.style, a.midi, a.audio, a.start, a.dur, a.title, a.out)
