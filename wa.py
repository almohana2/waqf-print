"""عميل صغير لـ GOWA (https://github.com/aldinokemal/go-whatsapp-web-multidevice) — stdlib فقط.

يكفي لتبديل مزوّد واتساب أن تعيد كتابة هذا الملف بنفس الدوال:
send · send_file · chats · messages · download · jid · phone_of · ts · now · Logger
"""
import base64, datetime, json, os, re, subprocess, urllib.parse, urllib.request
import config

SIG = "_🤖 رسالة آلية_"
TZ = datetime.timezone(datetime.timedelta(hours=getattr(config, "TZ_HOURS", 0)))
DEVICE = None                       # يضبطه bot.py و web.py من config.WA_DEVICE


def api(path, body=None, timeout=90):
    auth = base64.b64encode(f"{config.GOWA_USER}:{config.GOWA_PASS}".encode()).decode()
    hdr = {"content-type": "application/json", "Authorization": "Basic " + auth}
    if DEVICE:
        path += ("&" if "?" in path else "?") + "device_id=" + urllib.parse.quote(DEVICE, safe="")
    req = urllib.request.Request(config.GOWA_URL + path, data=json.dumps(body).encode() if body is not None else None, headers=hdr)
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def jid(x):
    """رقم محلي/دولي → JID فردي؛ JID جاهز يُعاد كما هو."""
    x = str(x).strip()
    if "@" in x:
        return x
    d = re.sub(r"\D", "", x)
    if len(d) == config.LOCAL_DIGITS:
        d = config.COUNTRY_CODE + d
    return f"{d}@s.whatsapp.net"


def phone_of(j):
    return (j or "").split("@")[0].split(":")[0]


def ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def now():
    return datetime.datetime.now(TZ)


def send(to, text, reply_to=None):
    """يرسل نصاً. يعيد True عند النجاح. الرد المقتبس يسقط للإرسال العادي إن فشل."""
    body = {"phone": jid(to), "message": text}
    if reply_to:
        body["reply_message_id"] = reply_to
    r = api("/send/message", body)
    if r.get("code") != "SUCCESS" and reply_to:
        r = api("/send/message", {"phone": jid(to), "message": text})
    return r.get("code") == "SUCCESS"


def send_file(to, path, caption=""):
    url = config.GOWA_URL + "/send/file" + ("?device_id=" + urllib.parse.quote(DEVICE, safe="") if DEVICE else "")
    r = subprocess.run(["curl", "-sS", "-m", "120", "-u", f"{config.GOWA_USER}:{config.GOWA_PASS}",
                        "--form-string", f"phone={jid(to)}", "--form-string", f"caption={caption}", "-F", f"file=@{path}", url],
                       capture_output=True, text=True)
    return '"code":"SUCCESS"' in r.stdout


def chats(max_pages=5):
    out = []
    for off in range(0, 100 * max_pages, 100):
        d = api(f"/chats?limit=100&offset={off}").get("results", {}).get("data") or []
        out += d
        if len(d) < 100:
            break
    return out


def messages(chat, limit=40, offset=0):
    """رسائل محادثة، الأقدم أولاً. الحقول: id, content, timestamp, is_from_me, media_type, filename."""
    d = api(f"/chat/{urllib.parse.quote(jid(chat))}/messages?limit={min(limit, 100)}&offset={offset}").get("results", {}).get("data") or []
    return sorted(d, key=lambda m: m.get("timestamp", ""))


def download(msg, chat, dest_dir, name=None):
    """ينزّل وسائط رسالة من حاوية GOWA إلى dest_dir ويعيد المسار."""
    os.makedirs(dest_dir, exist_ok=True)
    ext = os.path.splitext(msg.get("filename") or "")[1] or {"image": ".jpg", "document": ".pdf"}.get(msg.get("media_type"), "")
    dst = os.path.join(dest_dir, (name or msg["id"]) + ext)
    if os.path.exists(dst):
        return dst
    r = api(f"/message/{msg['id']}/download?phone={urllib.parse.quote(jid(chat))}")
    m = re.search(r"to\s+(statics/\S+)", r.get("message", ""))
    if r.get("code") != "SUCCESS" or not m:
        raise RuntimeError(f"download failed: {r}")
    data = subprocess.run(["docker", "exec", config.GOWA_CONTAINER, "cat", "/app/" + m.group(1)], capture_output=True, timeout=60, check=True).stdout
    with open(dst, "wb") as f:
        f.write(data)
    return dst


class Logger:
    def __init__(self, path, dry=False):
        self.path, self.dry = path, dry

    def __call__(self, msg):
        line = f"{now():%F %T} {msg}"
        print(line)
        if not self.dry:
            with open(self.path, "a") as f:
                f.write(line + "\n")
