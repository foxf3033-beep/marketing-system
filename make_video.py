import os, sys, json, subprocess, datetime, urllib.request, urllib.error
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "out")
os.makedirs(OUT, exist_ok=True)
DRY = os.environ.get("DRY_RUN") == "1"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
VOICE = os.environ.get("TTS_VOICE", "ar-SA-HamedNeural")
BOT_HANDLE = "@New_62_bot"


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()


def probe(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
               "-show_entries", "stream=width,height:format=duration",
               "-of", "json", path])
    j = json.loads(out)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


# ---------- 1) اختيار المقطع ----------
clips = json.loads(read("clips/clips.json"))
clip = clips[datetime.date.today().timetuple().tm_yday % len(clips)]
clip_path = os.path.join(ROOT, "clips", clip["file"])
W, H, D = probe(clip_path)
print("المقطع:", clip["file"], W, H, round(D, 1))

# ---------- 2) كتابة النصوص عبر Gemini ----------
def gemini(prompt):
    key = os.environ["GEMINI_API_KEY"]
    models = [os.environ.get("GEMINI_MODEL"), "gemini-3.5-flash-lite",
              "gemini-3.5-flash", "gemini-3.1-flash-lite"]
    last = None
    for m in [x for x in models if x]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
        body = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
        }).encode()
        req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.load(r)
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            print("النموذج:", m)
            return json.loads(text)
        except Exception as e:
            last = e
            print("فشل النموذج", m, type(e).__name__)
    raise SystemExit(f"تعذّر الاتصال بـ Gemini: {last}")


max_words = max(18, int(D * 2.6))
prompt = f"""{read('brand.md')}

{read('skills/hook-writer.md')}

{read('skills/script-writer.md')}

المهمة: فيديو قصير مدته نحو {int(D)} ثانية. موضوعه: {clip['topic']}
أعد JSON فقط بهذه المفاتيح:
- hook1: السطر الأول من الهوك (3 إلى 5 كلمات)
- hook2: السطر الثاني من الهوك (3 إلى 5 كلمات، ينتهي بسؤال أو تشويق)
- voice: النص الصوتي كاملًا، لا يزيد عن {max_words} كلمة، يبدأ بالهوك ويصف ما يظهر في الفيديو ثم يذكر البوت
- caption: كابشن للنشر من سطرين مع 3 هاشتاقات
عربية بسيطة، بلا وعود كاذبة، وبلا أرقام حسابات."""

if DRY:
    t = {"hook1": "موعد التسليم بعد ساعة", "hook2": "والملف بصيغة خاطئة؟",
         "voice": "اختبار", "caption": "نص تجريبي\n#طلاب_السودان"}
else:
    t = gemini(prompt)
print(json.dumps(t, ensure_ascii=False, indent=1))

# ---------- 3) الصوت ----------
voice = os.path.join(OUT, "voice.mp3")
have_voice = False
try:
    if DRY:
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
             "-t", "8", "-q:a", "9", voice])
    else:
        run(["edge-tts", "--voice", VOICE, "--text", t["voice"], "--write-media", voice])
    have_voice = True
    vd = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "csv=p=0", voice]))
except Exception as e:
    print("تعذّر إنشاء الصوت، سيُنشر الفيديو بدون صوت:", e)
    vd = 0

# ---------- 4) صور النصوص ----------
def font(sz):
    return ImageFont.truetype(FONT, int(sz), layout_engine=ImageFont.Layout.RAQM)


def put(d, text, cx, cy, sz, fill="white", ltr=False):
    d.text((cx, cy), text, font=font(sz), fill=fill, anchor="mm",
           direction="ltr" if ltr else "rtl", language=None if ltr else "ar")


# الهوك
hook = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(hook)
d.rounded_rectangle((W * .035, H * .13, W * .965, H * .29), radius=W * .04, fill=(15, 30, 25, 235))
put(d, t["hook1"], W / 2, H * .185, W * .07)
put(d, t["hook2"], W / 2, H * .235, W * .07, "#ffd54a")
hook.save(os.path.join(OUT, "hook.png"))

# البطاقة الختامية
cta = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(cta)
d.rounded_rectangle((W * .03, H * .75, W * .97, H * .93), radius=W * .05, fill=(20, 100, 70, 255))
put(d, "جرّب البوت مجانًا", W / 2, H * .795, W * .065)
put(d, "3 استخدامات يوميًا", W / 2, H * .842, W * .052, "#d9f2e6")
d.rounded_rectangle((W * .17, H * .875, W * .83, H * .92), radius=W * .055, fill=(255, 255, 255, 255))
put(d, BOT_HANDLE, W / 2, H * .8975, W * .06, "#14644a", ltr=True)
cta.save(os.path.join(OUT, "cta.png"))

# ---------- 5) التركيب ----------
lead = float(clip.get("cta_lead", 0.9))
freeze = max(3.0, vd - D + 1.2)
total = D + freeze
final = os.path.join(OUT, f"video_{datetime.date.today().isoformat()}.mp4")
cmd = ["ffmpeg", "-y", "-i", clip_path, "-i", os.path.join(OUT, "hook.png"),
       "-i", os.path.join(OUT, "cta.png")]
if have_voice:
    cmd += ["-i", voice]
fc = (f"[0:v]tpad=stop_mode=clone:stop_duration={freeze:.2f},fps=30[b];"
      f"[b][1:v]overlay=0:0:enable='between(t,0,3.5)'[v1];"
      f"[v1][2:v]overlay=0:0:enable='gte(t,{max(D - lead, 0):.2f})',format=yuv420p[out]")
maps = ["-map", "[out]"]
if have_voice:
    fc += ";[3:a]apad[a]"
    maps += ["-map", "[a]", "-c:a", "aac"]
cmd += ["-filter_complex", fc] + maps + ["-t", f"{total:.2f}", "-c:v", "libx264",
        "-preset", "fast", "-crf", "22", "-movflags", "+faststart", final]
run(cmd)
print("تم إنشاء:", final)

# ---------- 6) النشر في قناة تيليجرام ----------
token = os.environ.get("TELEGRAM_BOT_TOKEN")
chat = os.environ.get("TELEGRAM_CHAT_ID")
if DRY or not token or not chat:
    print("تخطّي النشر في تيليجرام (لا توجد مفاتيح).")
else:
    caption = (t["caption"].strip() + "\n\n" + BOT_HANDLE)[:1000]
    res = subprocess.run(
        ["curl", "-s", "-F", f"chat_id={chat}", "-F", f"caption={caption}",
         "-F", "supports_streaming=true", "-F", f"video=@{final}",
         f"https://api.telegram.org/bot{token}/sendVideo"],
        capture_output=True, text=True)
    ok = '"ok":true' in res.stdout
    print("نشر تيليجرام:", "نجح" if ok else "فشل - " + res.stdout[:200])
    if not ok:
        sys.exit(1)
