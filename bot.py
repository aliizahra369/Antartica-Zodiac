# -*- coding: utf-8 -*-
"""
Antartica Zodiac Bot
--------------------
- Daily: 4 videos (one per element: fire, earth, air, water), 3 signs each.
- Monthly: 12 videos (one per sign), spread over 3 days, 4 per day:
    * Months with 31 days: days 30, 31 + day 1 of next month
    * Months with 30 days: days 29, 30 + day 1 of next month
    * February: 26, 27, 28 (always, also in leap years)
  On those 3 days only the monthly videos are made (MONTHLY_ALSO_DAILY=0).
- Female voice (edge-tts), vertical 1080x1920 for TikTok.
- Runs in the evening and makes the videos for TOMORROW (DAY_OFFSET=1).
- Output: out/*.mp4 + out/*_caption.txt (title, description, hashtags).
Date/time: Damascus time (UTC+3).
"""
import os, re, json, time, random, asyncio, subprocess, shutil, calendar, math
from datetime import datetime, timedelta, timezone, date

import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ------------------------------------------------------------------ settings
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
GEMINI_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_MODELS", "gemini-3.6-flash,gemini-3.5-flash,gemini-3.7-flash,gemini-3.8-flash,gemini-3.5-flash-lite,gemini-flash-latest").split(",") if m.strip()]
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
VOICE = os.getenv("VOICE", "ar-SA-ZariyahNeural")
VOICE_RATE = os.getenv("VOICE_RATE", "+0%")
MODE = os.getenv("MODE", "auto").strip().lower()          # auto | daily | monthly
FORCE_DATE = os.getenv("FORCE_DATE", "").strip()          # YYYY-MM-DD (test)
MONTHLY_PART = os.getenv("MONTHLY_PART", "").strip()      # 1|2|3 (test, with MODE=monthly)
ONLY = os.getenv("ONLY", "").strip().lower()              # e.g. "fire" or "aries" (test: one video)
if ONLY in ("all", "alle", "*", "-", "كل", "الكل"):
    ONLY = ""
MONTHLY_ALSO_DAILY = os.getenv("MONTHLY_ALSO_DAILY", "0") == "1"
DAY_OFFSET = int(os.getenv("DAY_OFFSET", "1"))            # 1 = make videos for tomorrow
PUBLISH = os.getenv("PUBLISH", "1").strip().lower() in ("1", "yes", "true")
FB_TOKEN = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
FB_PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "").strip()
IG_USER_ID = os.getenv("INSTAGRAM_USER_ID", "").strip()
GRAPH = os.getenv("GRAPH_VERSION", "v27.0").strip()
# Public GitHub Pages repo (same as the news bot) - Instagram downloads the video from there
REELS_TOKEN = os.getenv("REELS_TOKEN", "").strip()
REELS_REPO = os.getenv("REELS_REPO", "aliizahra369/ANTARTICA-REELS").strip()
REELS_PAGES = os.getenv("REELS_PAGES", "https://aliizahra369.github.io/ANTARTICA-REELS").strip()
REELS_DIR = "zodiac"   # own folder, so the news bot's cleanup never touches these files

W, H = 1080, 1920
OUT = "out"
TMP = "tmp"
DAMASCUS = timezone(timedelta(hours=3))

# ------------------------------------------------------------------ zodiac data
SIGNS = {
    "aries":       ("الحمل",   "♈", "fire"),
    "taurus":      ("الثور",   "♉", "earth"),
    "gemini":      ("الجوزاء", "♊", "air"),
    "cancer":      ("السرطان", "♋", "water"),
    "leo":         ("الأسد",   "♌", "fire"),
    "virgo":       ("العذراء", "♍", "earth"),
    "libra":       ("الميزان", "♎", "air"),
    "scorpio":     ("العقرب",  "♏", "water"),
    "sagittarius": ("القوس",   "♐", "fire"),
    "capricorn":   ("الجدي",   "♑", "earth"),
    "aquarius":    ("الدلو",   "♒", "air"),
    "pisces":      ("الحوت",   "♓", "water"),
}
ORDER = list(SIGNS.keys())
ELEMENTS = {
    "fire":  {"ar": "الأبراج النارية",  "emoji": "🔥", "signs": ["aries", "leo", "sagittarius"],
              "c1": (120, 20, 10), "c2": (255, 140, 40)},
    "earth": {"ar": "الأبراج الترابية", "emoji": "🌍", "signs": ["taurus", "virgo", "capricorn"],
              "c1": (40, 60, 20), "c2": (190, 160, 80)},
    "air":   {"ar": "الأبراج الهوائية", "emoji": "💨", "signs": ["gemini", "libra", "aquarius"],
              "c1": (40, 50, 110), "c2": (170, 210, 255)},
    "water": {"ar": "الأبراج المائية",  "emoji": "💧", "signs": ["cancer", "scorpio", "pisces"],
              "c1": (10, 40, 90), "c2": (60, 170, 230)},
}
ELEMENT_ORDER = ["fire", "earth", "air", "water"]
MONTHLY_PARTS = {1: ORDER[0:4], 2: ORDER[4:8], 3: ORDER[8:12]}

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
AR_MONTHS = ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران",
             "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"]
AR_MONTHS_INTL = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                  "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

GOLD = (236, 190, 80)
LIGHT_GOLD = (255, 236, 170)
WHITE = (245, 245, 250)
ICE = (170, 220, 255)


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# ------------------------------------------------------------------ dates
def today_damascus():
    if FORCE_DATE:
        return datetime.strptime(FORCE_DATE, "%Y-%m-%d").date()
    return datetime.now(DAMASCUS).date() + timedelta(days=DAY_OFFSET)


def monthly_part_for(d: date):
    """Return 1/2/3 if d is a monthly-video day, else None."""
    last = calendar.monthrange(d.year, d.month)[1]
    if d.day == 1:
        prev = d - timedelta(days=1)
        return None if prev.month == 2 else 3   # February finishes on the 28th itself
    if d.month == 2:
        return {26: 1, 27: 2, 28: 3}.get(d.day)
    if d.day == last - 1:
        return 1
    if d.day == last:
        return 2
    return None


def target_month(d: date):
    t = d + timedelta(days=5)
    return t.year, t.month


def ar_date(d: date):
    return f"{AR_DAYS[d.weekday()]} {d.day} {AR_MONTHS_INTL[d.month-1]} {d.year}"


def ar_month(y, m):
    return f"{AR_MONTHS_INTL[m-1]} ({AR_MONTHS[m-1]}) {y}"


# ------------------------------------------------------------------ AI
def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    a, b = text.find("{"), text.rfind("}")
    if a >= 0 and b > a:
        text = text[a:b+1]
    return json.loads(text)


def ask_gemini(prompt):
    if not GEMINI_API_KEY:
        raise RuntimeError("no GEMINI_API_KEY")
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"}}
    last = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(3):
            try:
                r = requests.post(url, json=body, timeout=90,
                                  headers={"x-goog-api-key": GEMINI_API_KEY,
                                           "Content-Type": "application/json"})
                if r.status_code in (429, 500, 502, 503, 504):
                    last = f"{model}: HTTP {r.status_code}"
                    log("Gemini busy:", last, "retry", attempt + 1)
                    time.sleep(10 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    last = f"{model}: HTTP {r.status_code} {r.text[:300]}"
                    log("Gemini error:", last)
                    break
                data = r.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return _extract_json(text)
            except Exception as e:
                last = f"{model}: {e}"
                log("Gemini exception:", last)
                time.sleep(5)
    raise RuntimeError(f"Gemini failed: {last}")


def ask_claude(prompt):
    if not ANTHROPIC_API_KEY:
        raise RuntimeError("no ANTHROPIC_API_KEY")
    import anthropic
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model=CLAUDE_MODEL, max_tokens=8000,
        messages=[{"role": "user", "content": prompt + "\n\nأجب بكائن JSON فقط بدون أي نص آخر."}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return _extract_json(text)


def ask_ai(prompt):
    if os.getenv("MOCK_AI"):
        return json.load(open(os.getenv("MOCK_AI"), encoding="utf-8"))
    try:
        return ask_gemini(prompt)
    except Exception as e:
        log("Gemini not available -> Claude:", e)
        return ask_claude(prompt)


STYLE = """أنت كاتب أبراج محترف لقناة "Antartica Zodiac" (أبراج أنتاركتيكا).
اكتب بالعربية الفصحى السهلة، بأسلوب دافئ وإيجابي ومتوازن، مناسب للنطق بصوت مذيعة.
لا تكتب أرقاماً بالأرقام داخل الجمل الطويلة إلا أرقام الحظ. لا تستعمل رموزاً تعبيرية ولا علامات تنسيق.
تجنب التنبؤات المخيفة أو الطبية الجازمة؛ في الصحة اكتب نصائح عامة فقط.
هذا المحتوى للترفيه فقط."""


def prompt_daily(element, d):
    signs = ELEMENTS[element]["signs"]
    names = "، ".join(SIGNS[s][0] for s in signs)
    keys = ", ".join(signs)
    return f"""{STYLE}

اكتب توقعات يوم {ar_date(d)} للأبراج: {names}.
لكل برج اكتب فقرات قصيرة (جملتان إلى ثلاث جمل لكل قسم)، حتى يكون كل برج حوالي دقيقة عند القراءة.

أعد JSON بهذا الشكل بالضبط، والمفاتيح بالإنجليزية كما هي ({keys}):
{{
  "signs": {{
    "<key>": {{
      "energy": "الطاقة العامة لليوم",
      "love": "الحب: للمتزوجين ثم للعزاب",
      "work_money": "العمل والمال",
      "lucky_number": "رقم واحد",
      "lucky_color": "لون واحد",
      "tip": "نصيحة اليوم في جملة واحدة"
    }}
  }},
  "title": "عنوان جذاب قصير للفيديو (أقل من 70 حرفاً)"
}}"""


def prompt_monthly(sign, y, m):
    name = SIGNS[sign][0]
    return f"""{STYLE}

اكتب توقعات برج {name} لشهر {ar_month(y, m)} بالتفصيل.
كل قسم من ثلاث إلى أربع جمل.

أعد JSON بهذا الشكل بالضبط:
{{
  "energy": "الطاقة العامة للشهر",
  "love_married": "الحب للمتزوجين",
  "love_single": "الحب للعزاب",
  "work": "العمل",
  "money": "المال",
  "health": "الصحة (نصائح عامة)",
  "family": "العائلة والأصدقاء",
  "travel": "السفر",
  "lucky_number": "رقم",
  "lucky_color": "لون",
  "lucky_day": "يوم من أيام الأسبوع",
  "lucky_stone": "حجر",
  "compatible": "أكثر الأبراج توافقاً هذا الشهر (برجان أو ثلاثة) مع جملة قصيرة",
  "tip": "نصيحة الشهر",
  "title": "عنوان جذاب قصير للفيديو (أقل من 70 حرفاً)"
}}"""


# ------------------------------------------------------------------ fonts & drawing
def find_font(candidates, size):
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.RAQM)
            except Exception:
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


AR_BOLD = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
           "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
AR_REG = ["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
          "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
SYM = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
       "/usr/share/fonts/truetype/noto/NotoSansSymbols-Regular.ttf"]
LATIN_BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"]


def ar_kwargs():
    try:
        return {"direction": "rtl", "language": "ar"} if ImageFont.core.HAVE_RAQM else {}
    except Exception:
        return {}


def text_w(draw, txt, font, **kw):
    b = draw.textbbox((0, 0), txt, font=font, **kw)
    return b[2] - b[0]


def wrap_ar(draw, text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    kw = ar_kwargs()
    for w_ in words:
        test = (cur + " " + w_).strip()
        if text_w(draw, test, font, **kw) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def draw_center(draw, y, txt, font, fill, shadow=True, rtl=True):
    kw = ar_kwargs() if rtl else {}
    w_ = text_w(draw, txt, font, **kw)
    x = (W - w_) // 2
    if shadow:
        draw.text((x + 3, y + 3), txt, font=font, fill=(0, 0, 0), **kw)
    draw.text((x, y), txt, font=font, fill=fill, **kw)


_BG_CACHE = {}


def star_background(c1, c2, seed):
    key = (c1, c2, seed)
    if key in _BG_CACHE:
        return _BG_CACHE[key].copy()
    from PIL import ImageChops
    rnd = random.Random(seed)
    # vertical gradient: deep night (top) -> element tint (bottom)
    grad = Image.linear_gradient("L").resize((W, H))
    top = Image.new("RGB", (W, H), (8, 6, 26))
    bottom = Image.new("RGB", (W, H), tuple(int(v * 0.55) for v in c1))
    img = Image.composite(bottom, top, grad)
    # nebula glow
    glow = Image.new("RGB", (W // 4, H // 4), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for _ in range(6):
        cx, cy = rnd.randint(0, W // 4), rnd.randint(0, H // 4)
        r = rnd.randint(60, 130)
        col = c2 if rnd.random() < 0.5 else (110, 60, 190)
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(int(v * 0.35) for v in col))
    glow = glow.filter(ImageFilter.GaussianBlur(40)).resize((W, H))
    img = ImageChops.add(img, glow)
    d = ImageDraw.Draw(img)
    for _ in range(900):
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        r = rnd.choice([1, 1, 1, 2, 2, 3])
        b = rnd.randint(140, 255)
        col = rnd.choice([(b, b, b), (b, b, 255), (255, b, int(b * 0.7))])
        d.ellipse([x - r / 2, y - r / 2, x + r / 2, y + r / 2], fill=col)
    for _ in range(14):  # sparkles
        x, y, L = rnd.randint(40, W - 40), rnd.randint(40, H - 40), rnd.randint(10, 24)
        d.polygon([(x, y - L), (x + L * .15, y - L * .15), (x + L, y), (x + L * .15, y + L * .15),
                   (x, y + L), (x - L * .15, y + L * .15), (x - L, y), (x - L * .15, y - L * .15)],
                  fill=(255, 245, 210))
    _BG_CACHE[key] = img
    return img.copy()


def zodiac_ring(img, cx, cy, r, highlight=None):
    d = ImageDraw.Draw(img)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=GOLD, width=6)
    d.ellipse([cx - r + 90, cy - r + 90, cx + r - 90, cy + r - 90], outline=GOLD, width=4)
    f = find_font(SYM, 54)
    for i, s in enumerate(ORDER):
        a = math.radians(-90 + i * 30)
        x, y = cx + (r - 45) * math.cos(a), cy + (r - 45) * math.sin(a)
        g = SIGNS[s][1] + "︎"
        col = LIGHT_GOLD if s == highlight else GOLD
        b = d.textbbox((0, 0), g, font=f)
        d.text((x - (b[2] - b[0]) / 2 - b[0], y - (b[3] - b[1]) / 2 - b[1]), g, font=f, fill=col)


def brand_footer(img):
    d = ImageDraw.Draw(img)
    f = find_font(LATIN_BOLD, 40)
    draw_center(d, H - 120, "ANTARTICA ZODIAC", f, GOLD, rtl=False)
    f2 = find_font(AR_REG, 30)
    draw_center(d, H - 70, "للترفيه فقط", f2, (200, 200, 215))


def paste_logo(img, cx, cy, size):
    if os.path.exists("logo.png"):
        lg = Image.open("logo.png").convert("RGBA").resize((size, size))
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size, size], fill=255)
        img.paste(lg, (cx - size // 2, cy - size // 2), mask)
        return True
    return False


def slide_intro(path, top, title, subtitle, element, seed):
    e = ELEMENTS[element]
    img = star_background(e["c1"], e["c2"], seed)
    if not paste_logo(img, W // 2, 620, 560):
        zodiac_ring(img, W // 2, 620, 300)
    d = ImageDraw.Draw(img)
    draw_center(d, 1010, top, find_font(AR_BOLD, 64), GOLD)
    y = 1110
    for line in wrap_ar(d, title, find_font(AR_BOLD, 76), W - 140):
        draw_center(d, y, line, find_font(AR_BOLD, 76), WHITE)
        y += 110
    draw_center(d, y + 20, subtitle, find_font(AR_REG, 46), ICE)
    brand_footer(img)
    img.save(path)


def slide_sign(path, sign, line2, seed):
    name, glyph, element = SIGNS[sign]
    e = ELEMENTS[element]
    img = star_background(e["c1"], e["c2"], seed)
    zodiac_ring(img, W // 2, 700, 420, highlight=sign)
    d = ImageDraw.Draw(img)
    f = find_font(SYM, 300)
    g = glyph + "︎"
    b = d.textbbox((0, 0), g, font=f)
    d.text((W / 2 - (b[2] - b[0]) / 2 - b[0], 700 - (b[3] - b[1]) / 2 - b[1]), g, font=f, fill=LIGHT_GOLD)
    draw_center(d, 1220, "برج " + name, find_font(AR_BOLD, 110), GOLD)
    draw_center(d, 1390, line2, find_font(AR_REG, 50), WHITE)
    brand_footer(img)
    img.save(path)


def slide_text(path, sign, heading, body, seed):
    name, glyph, element = SIGNS[sign]
    e = ELEMENTS[element]
    img = star_background(e["c1"], e["c2"], seed)
    # dark card
    card = Image.new("RGBA", (W - 100, H - 520), (5, 4, 20, 170))
    img.paste(card, (50, 300), card)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([50, 300, W - 50, H - 220], radius=40, outline=GOLD, width=4)
    fg = find_font(SYM, 90)
    gg = glyph + "︎"
    bb = d.textbbox((0, 0), gg, font=fg)
    d.text((W / 2 - (bb[2] - bb[0]) / 2 - bb[0], 120), gg, font=fg, fill=LIGHT_GOLD)
    draw_center(d, 225, "برج " + name, find_font(AR_BOLD, 56), GOLD)
    draw_center(d, 360, heading, find_font(AR_BOLD, 74), GOLD)
    d.line([W / 2 - 160, 470, W / 2 + 160, 470], fill=GOLD, width=3)
    size = 60
    while size >= 38:
        f = find_font(AR_REG, size)
        lines = wrap_ar(d, body, f, W - 200)
        lh = int(size * 1.75)
        if len(lines) * lh <= H - 520 - 260:
            break
        size -= 4
    total = len(lines) * lh
    y = 510 + max(0, ((H - 220 - 60) - 510 - total) // 2)
    for line in lines:
        draw_center(d, y, line, f, WHITE, shadow=False)
        y += lh
    brand_footer(img)
    img.save(path)


# ------------------------------------------------------------------ TTS & video
async def _tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate=VOICE_RATE).save(path)


def tts(text, path):
    if os.getenv("MOCK_TTS"):
        secs = max(1.5, len(text) / 18)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{secs:.1f}", path])
        return
    for attempt in range(4):
        try:
            asyncio.run(_tts(text, path))
            if os.path.getsize(path) > 1000:
                return
        except Exception as e:
            log("TTS retry", attempt + 1, e)
            time.sleep(4)
    raise RuntimeError("TTS failed")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        log("CMD FAILED:", " ".join(cmd))
        log(r.stderr[-2000:])
        raise RuntimeError("ffmpeg failed")


def make_segment(img, text, out_mp4, pad=0.6):
    mp3 = out_mp4.replace(".mp4", ".mp3")
    tts(text, mp3)
    dur = audio_duration(mp3) + pad
    run(["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-t", f"{dur:.2f}", "-i", img, "-i", mp3,
         "-vf", f"scale={W}:{H},format=yuv420p", "-af", "apad,aresample=44100",
         "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
         "-crf", "24", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
         out_mp4])


def audio_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def concat(parts, out):
    lst = out + ".txt"
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{os.path.abspath(p)}'\n")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
         "-movflags", "+faststart", out])
    os.remove(lst)


SUBSCRIBE = ("هذه التوقعات للترفيه فقط. إذا أعجبك الفيديو فلا تنس المتابعة والاشتراك "
             "في قناة أبراج أنتاركتيكا، واكتب لنا برجك في التعليقات.")



# ------------------------------------------------------------------ publishing (Facebook / Instagram)
def fb_upload(video, caption):
    if not (FB_TOKEN and FB_PAGE_ID):
        log("Facebook: skipped (no FACEBOOK_PAGE_TOKEN / FACEBOOK_PAGE_ID)")
        return None
    url = f"https://graph-video.facebook.com/{GRAPH}/{FB_PAGE_ID}/videos"
    for attempt in range(3):
        try:
            with open(video, "rb") as f:
                r = requests.post(url, data={"description": caption, "access_token": FB_TOKEN},
                                  files={"source": (os.path.basename(video), f, "video/mp4")}, timeout=600)
            if r.status_code == 200 and "id" in r.json():
                log("Facebook: uploaded, video id", r.json()["id"])
                return r.json()["id"]
            log("Facebook upload failed:", r.status_code, r.text[:400])
            if '"code":190' in r.text:
                return None  # token problem, retry is useless
        except Exception as e:
            log("Facebook exception:", e)
        time.sleep(15)
    return None


def _ig_wait_publish(cid):
    base = f"https://graph.facebook.com/{GRAPH}"
    for _ in range(60):  # up to ~10 min processing
        time.sleep(10)
        st = requests.get(f"{base}/{cid}", params={"fields": "status_code,status",
                                                   "access_token": FB_TOKEN}, timeout=60).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            return False, f"processing: {st}"
    else:
        return False, "processing timeout"
    r = requests.post(f"{base}/{IG_USER_ID}/media_publish",
                      data={"creation_id": cid, "access_token": FB_TOKEN}, timeout=60)
    if r.status_code == 200 and "id" in r.json():
        return True, r.json()["id"]
    return False, f"publish: {r.status_code} {r.text[:400]}"


def _ig_resumable(video, caption):
    """Method 1: upload the file directly to Instagram (resumable upload)."""
    base = f"https://graph.facebook.com/{GRAPH}"
    size = os.path.getsize(video)
    last = ""
    for up_url in ("https://rupload.facebook.com/ig-api-upload/{cid}",
                   "https://rupload.facebook.com/ig-api-upload/" + GRAPH + "/{cid}"):
        r = requests.post(f"{base}/{IG_USER_ID}/media", data={
            "media_type": "REELS", "upload_type": "resumable", "caption": caption,
            "share_to_feed": "true", "access_token": FB_TOKEN}, timeout=60)
        if r.status_code != 200 or "id" not in r.json():
            return False, f"container: {r.status_code} {r.text[:400]}"
        cid = r.json()["id"]
        with open(video, "rb") as f:
            r = requests.post(up_url.format(cid=cid),
                              headers={"Authorization": f"OAuth {FB_TOKEN}", "offset": "0",
                                       "file_size": str(size)},
                              data=f, timeout=600)
        if r.status_code == 200:
            return _ig_wait_publish(cid)
        last = f"upload: {r.status_code} {r.text[:300]}"
    return False, last


def ig_copy(video):
    """Instagram needs: no edit lists, moov first, closed GOP, AAC 48 kHz 128k."""
    out = video.replace(".mp4", "_ig.mp4")
    run(["ffmpeg", "-y", "-i", video,
         "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
         "-r", "30", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-flags", "+cgop",
         "-preset", "veryfast", "-crf", "23", "-maxrate", "8M", "-bufsize", "16M",
         "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
         "-movflags", "+faststart", "-use_editlist", "0", out])
    return out


def _fb_source_url(fb_video_id):
    """Public mp4 address of the video we already posted on Facebook."""
    base = f"https://graph.facebook.com/{GRAPH}"
    for _ in range(30):  # up to ~5 min until Facebook has processed it
        try:
            j = requests.get(f"{base}/{fb_video_id}", params={"fields": "source",
                             "access_token": FB_TOKEN}, timeout=60).json()
            if j.get("source"):
                return j["source"]
        except Exception:
            pass
        time.sleep(10)
    return None


def _ig_from_url(video_url, caption):
    """Method 2: Instagram downloads the video from a public address."""
    base = f"https://graph.facebook.com/{GRAPH}"
    r = requests.post(f"{base}/{IG_USER_ID}/media", data={
        "media_type": "REELS", "video_url": video_url, "caption": caption,
        "share_to_feed": "true", "access_token": FB_TOKEN}, timeout=60)
    if r.status_code != 200 or "id" not in r.json():
        return False, f"container: {r.status_code} {r.text[:400]}"
    return _ig_wait_publish(r.json()["id"])


def _gh(method, path, **kw):
    return requests.request(method, f"https://api.github.com/repos/{REELS_REPO}/{path}",
                            headers={"Authorization": f"Bearer {REELS_TOKEN}",
                                     "Accept": "application/vnd.github+json"}, timeout=180, **kw)


def _ig_via_github_pages(video, caption):
    """Method used by the news bot (works): put the video on GitHub Pages, give the URL to Instagram."""
    import base64
    name = datetime.now(timezone.utc).strftime("zodiac_%Y%m%d_%H%M%S.mp4")
    path = f"contents/{REELS_DIR}/{name}"
    content = base64.b64encode(open(video, "rb").read()).decode()
    r = _gh("PUT", path, json={"message": f"add {name}", "content": content})
    if r.status_code not in (200, 201):
        return False, f"GitHub upload: {r.status_code} {r.text[:300]}"
    sha = r.json().get("content", {}).get("sha")
    url = f"{REELS_PAGES}/{REELS_DIR}/{name}"
    size = os.path.getsize(video)
    try:
        ok = False
        for _ in range(42):  # wait until GitHub Pages serves the file (max ~7 min)
            time.sleep(10)
            try:
                h = requests.head(url, timeout=20, allow_redirects=True)
                if h.status_code == 200 and int(h.headers.get("Content-Length", "0") or 0) >= size * 0.9:
                    ok = True
                    break
            except Exception:
                pass
        if not ok:
            return False, f"GitHub Pages did not publish the file in time: {url}"
        log("Instagram: video is public at", url)
        last = ""
        for attempt in (1, 2):   # Meta sometimes fails once, then works a minute later
            r = requests.post(f"https://graph.facebook.com/{GRAPH}/{IG_USER_ID}/media", data={
                "media_type": "REELS", "video_url": url, "caption": caption,
                "share_to_feed": "true", "access_token": FB_TOKEN}, timeout=60)
            if r.status_code == 200 and "id" in r.json():
                ok, info = _ig_wait_publish(r.json()["id"])
                if ok:
                    return True, info
                last = info
            else:
                last = f"container: {r.status_code} {r.text[:300]}"
            log(f"Instagram (GitHub Pages) attempt {attempt} failed:", last)
            if attempt == 1:
                time.sleep(60)
        return False, last
    finally:
        try:
            if sha:
                _gh("DELETE", path, json={"message": f"remove {name}", "sha": sha})
        except Exception as e:
            log("GitHub cleanup skipped:", e)


def ig_upload(video, caption, fb_video_id=None):
    if not (FB_TOKEN and IG_USER_ID):
        log("Instagram: skipped (no FACEBOOK_PAGE_TOKEN / INSTAGRAM_USER_ID)")
        return
    igv = None
    try:
        igv = ig_copy(video)
        log("Instagram: compatible copy ready (%.1f MB)" % (os.path.getsize(igv) / 1e6))
        if REELS_TOKEN:
            ok, info = _ig_via_github_pages(igv, caption)
            if ok:
                log("Instagram: published (GitHub Pages), media id", info)
                return
            log("Instagram GitHub Pages method failed:", info)
            if '"code":190' in str(info):
                return
        else:
            log("Instagram: no REELS_TOKEN - GitHub Pages method skipped")
        ok, info = _ig_resumable(igv, caption)
        if ok:
            log("Instagram: published (direct upload), media id", info)
            return
        log("Instagram direct upload failed:", info)
        if '"code":190' in str(info):
            return
        if fb_video_id:
            src = _fb_source_url(fb_video_id)
            if src:
                ok, info = _ig_from_url(src, caption)
                if ok:
                    log("Instagram: published (via Facebook video), media id", info)
                    return
                log("Instagram via Facebook video failed:", info)
            else:
                log("Instagram: Facebook video address not available")
    except Exception as e:
        log("Instagram exception:", e)
    finally:
        if igv and os.path.exists(igv):
            os.remove(igv)


def publish(video, caption_file):
    if not PUBLISH:
        log("Publishing off (test run) - video only")
        return
    caption = open(caption_file, encoding="utf-8").read()
    fb_id = fb_upload(video, caption)
    ig_upload(video, caption, fb_id)

# ------------------------------------------------------------------ builders
def build_daily(element, d, idx):
    e = ELEMENTS[element]
    log("Daily video:", element)
    data = ask_ai(prompt_daily(element, d))
    work = os.path.join(TMP, f"daily_{element}")
    os.makedirs(work, exist_ok=True)
    seed = d.toordinal() * 10 + idx
    parts = []
    title = (data.get("title") or f"حظك اليوم - {e['ar']}").strip()
    names = "، ".join(SIGNS[s][0] for s in e["signs"])

    img = f"{work}/00.png"
    slide_intro(img, "حظك اليوم", e["ar"], ar_date(d), element, seed)
    intro_txt = f"أهلاً بكم في أبراج أنتاركتيكا. هذه توقعات {e['ar']}: {names}، ليوم {ar_date(d)}."
    make_segment(img, intro_txt, f"{work}/00.mp4"); parts.append(f"{work}/00.mp4")

    n = 1
    for s in e["signs"]:
        info = data["signs"].get(s) or {}
        name = SIGNS[s][0]
        lucky = f"رقم الحظ {info.get('lucky_number','')} • اللون {info.get('lucky_color','')}"
        img = f"{work}/{n:02d}.png"; slide_sign(img, s, lucky, seed)
        make_segment(img, f"برج {name}.", f"{work}/{n:02d}.mp4", pad=0.3); parts.append(f"{work}/{n:02d}.mp4"); n += 1
        for key, head, spoken in [("energy", "الطاقة العامة", "الطاقة العامة."),
                                  ("love", "الحب", "في الحب."),
                                  ("work_money", "العمل والمال", "في العمل والمال.")]:
            body = (info.get(key) or "").strip()
            if not body:
                continue
            img = f"{work}/{n:02d}.png"; slide_text(img, s, head, body, seed)
            make_segment(img, f"{spoken} {body}", f"{work}/{n:02d}.mp4"); parts.append(f"{work}/{n:02d}.mp4"); n += 1
        tip = (info.get("tip") or "").strip()
        img = f"{work}/{n:02d}.png"
        slide_text(img, s, "نصيحة اليوم", f"{tip} — {lucky}", seed)
        spoken = f"رقم حظك اليوم {info.get('lucky_number','')}، ولونك {info.get('lucky_color','')}. ونصيحة اليوم: {tip}"
        make_segment(img, spoken, f"{work}/{n:02d}.mp4"); parts.append(f"{work}/{n:02d}.mp4"); n += 1

    img = f"{work}/99.png"
    slide_intro(img, "تابعونا يومياً", "أبراج أنتاركتيكا", "@antarticazodiac", element, seed)
    make_segment(img, SUBSCRIBE, f"{work}/99.mp4", pad=1.0); parts.append(f"{work}/99.mp4")

    name_file = f"{d.isoformat()}_{idx}_daily_{element}"
    out = os.path.join(OUT, name_file + ".mp4")
    concat(parts, out)
    tags = " ".join("#برج_" + SIGNS[s][0] for s in e["signs"])
    caption = (f"{title}\n\n{e['emoji']} حظك اليوم {ar_date(d)} - {e['ar']}: {names}\n"
               f"للترفيه فقط ✨\n\n#أبراج #حظك_اليوم #الأبراج {tags} #antarticazodiac #horoscope")
    cap_file = os.path.join(OUT, name_file + "_caption.txt")
    with open(cap_file, "w", encoding="utf-8") as f:
        f.write(caption)
    log("Ready:", out)
    publish(out, cap_file)


def build_monthly(sign, d, idx):
    y, m = target_month(d)
    name, glyph, element = SIGNS[sign]
    log("Monthly video:", sign, y, m)
    data = ask_ai(prompt_monthly(sign, y, m))
    work = os.path.join(TMP, f"monthly_{sign}")
    os.makedirs(work, exist_ok=True)
    seed = d.toordinal() * 100 + idx
    parts = []
    title = (data.get("title") or f"توقعات برج {name} لشهر {ar_month(y, m)}").strip()

    img = f"{work}/00.png"
    slide_sign(img, sign, f"توقعات شهر {ar_month(y, m)}", seed)
    make_segment(img, f"أهلاً بكم في أبراج أنتاركتيكا. توقعات برج {name} لشهر {AR_MONTHS_INTL[m-1]} {y}.",
                 f"{work}/00.mp4"); parts.append(f"{work}/00.mp4")
    sections = [("energy", "الطاقة العامة", "الطاقة العامة لهذا الشهر."),
                ("love_married", "الحب للمتزوجين", "في الحب، للمتزوجين."),
                ("love_single", "الحب للعزاب", "وللعزاب."),
                ("work", "العمل", "في العمل."),
                ("money", "المال", "في المال."),
                ("health", "الصحة", "في الصحة."),
                ("family", "العائلة والأصدقاء", "العائلة والأصدقاء."),
                ("travel", "السفر", "في السفر."),
                ("compatible", "التوافق", "أكثر الأبراج توافقاً معك هذا الشهر."),
                ("tip", "نصيحة الشهر", "ونصيحة الشهر.")]
    n = 1
    for key, head, spoken in sections:
        body = (data.get(key) or "").strip()
        if not body:
            continue
        img = f"{work}/{n:02d}.png"; slide_text(img, sign, head, body, seed)
        make_segment(img, f"{spoken} {body}", f"{work}/{n:02d}.mp4"); parts.append(f"{work}/{n:02d}.mp4"); n += 1
        if key == "travel":
            lucky = (f"رقم الحظ: {data.get('lucky_number','')}\nاللون: {data.get('lucky_color','')}\n"
                     f"اليوم: {data.get('lucky_day','')}\nالحجر: {data.get('lucky_stone','')}")
            img = f"{work}/{n:02d}.png"
            slide_text(img, sign, "حظك هذا الشهر", lucky.replace("\n", " • "), seed)
            spoken_l = (f"رقم حظك {data.get('lucky_number','')}، ولونك {data.get('lucky_color','')}، "
                        f"ويومك {data.get('lucky_day','')}، وحجرك {data.get('lucky_stone','')}.")
            make_segment(img, spoken_l, f"{work}/{n:02d}.mp4"); parts.append(f"{work}/{n:02d}.mp4"); n += 1

    img = f"{work}/99.png"
    slide_intro(img, "تابعونا يومياً", "أبراج أنتاركتيكا", "@antarticazodiac", element, seed)
    make_segment(img, SUBSCRIBE, f"{work}/99.mp4", pad=1.0); parts.append(f"{work}/99.mp4")

    name_file = f"{d.isoformat()}_{idx}_monthly_{sign}"
    out = os.path.join(OUT, name_file + ".mp4")
    concat(parts, out)
    caption = (f"{title}\n\n{glyph} توقعات برج {name} لشهر {ar_month(y, m)}\nللترفيه فقط ✨\n\n"
               f"#أبراج #برج_{name} #توقعات_الشهر #الأبراج #antarticazodiac #horoscope")
    cap_file = os.path.join(OUT, name_file + "_caption.txt")
    with open(cap_file, "w", encoding="utf-8") as f:
        f.write(caption)
    log("Ready:", out)
    publish(out, cap_file)


# ------------------------------------------------------------------ main
def main():
    d = today_damascus()
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    part = monthly_part_for(d)
    mode = MODE if MODE in ("auto", "daily", "monthly") else "auto"
    if mode == "auto":
        mode = "monthly" if part else "daily"
    if mode == "monthly" and not part:
        part = int(MONTHLY_PART or 1)
    if MONTHLY_PART and mode == "monthly":
        part = int(MONTHLY_PART)
    log(f"Date (Damascus): {d}  mode: {mode}  monthly part: {part}")

    jobs = []
    if mode == "monthly":
        jobs += [("monthly", s) for s in MONTHLY_PARTS[part]]
        if MONTHLY_ALSO_DAILY:
            jobs += [("daily", e) for e in ELEMENT_ORDER]
    else:
        jobs += [("daily", e) for e in ELEMENT_ORDER]
    if ONLY:
        jobs = [j for j in jobs if j[1] == ONLY] or jobs[:1]

    ok = 0
    for i, (kind, what) in enumerate(jobs, 1):
        try:
            if kind == "daily":
                build_daily(what, d, i)
            else:
                build_monthly(what, d, i)
            ok += 1
        except Exception as e:
            log("FAILED:", kind, what, e)
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"Done: {ok}/{len(jobs)} videos")
    if ok == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
   
