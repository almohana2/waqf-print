#!/usr/bin/env python3
"""عميل IPP صغير لطابعة الوقف (جُرّب على Canon iR-ADV C256i III؛ يعمل مع أي طابعة IPP/AirPrint تقبل PDF) — بلا مكتبات خارجية.

إن كانت الطابعة خلف VPN في حاوية (config.NETNS_CONTAINER) فكل اتصال يُنفَّذ بإعادة تشغيل
هذا الملف نفسه داخل فضاء شبكة تلك الحاوية عبر nsenter؛ وإلا فالاتصال مباشر.

  printer.py status                     حالة الطابعة والأحبار والورق
  printer.py print FILE.pdf [copies] [--color] [--duplex]
  printer.py job ID                     حالة مهمة
  printer.py raw FILE.pdf [copies]      بديل: منفذ 9100 مع PJL
"""
import io, json, os, socket, struct, subprocess, sys, http.client
import config

OP_PRINT, OP_GET_JOB, OP_GET_PRINTER = 0x0002, 0x0009, 0x000B
TAG_OP, TAG_JOB, TAG_END = 0x01, 0x02, 0x03
URI = f"ipp://{config.PRINTER_HOST}:{config.IPP_PORT}{config.IPP_PATH}"


def _attr(tag, name, value):
    if isinstance(value, int) and tag in (0x21, 0x23):
        v = struct.pack(">i", value)
    elif isinstance(value, bool):
        v = b"\x01" if value else b"\x00"
    else:
        v = str(value).encode()
    n = name.encode()
    return struct.pack(">bH", tag, len(n)) + n + struct.pack(">H", len(v)) + v


def _request(op, op_attrs, job_attrs=b"", data=b"", groups=False):
    body = struct.pack(">bbHI", 2, 0, op, 1) + bytes([TAG_OP])
    body += _attr(0x47, "attributes-charset", "utf-8") + _attr(0x48, "attributes-natural-language", "en")
    body += _attr(0x45, "printer-uri", URI) + op_attrs
    if job_attrs:
        body += bytes([TAG_JOB]) + job_attrs
    body += bytes([TAG_END]) + data
    # الجسم كملف: http.client يرسله قطعاً، فالمهلة لكل قطعة لا للملف كله (الملفات الكبيرة تُرفع ببطء شديد)
    h = http.client.HTTPConnection(config.PRINTER_HOST, config.IPP_PORT, timeout=300)
    h.request("POST", config.IPP_PATH, io.BytesIO(body), {"Content-Type": "application/ipp", "Content-Length": str(len(body))})
    r = h.getresponse()
    raw = r.read()
    if r.status != 200:
        raise RuntimeError(f"HTTP {r.status}")
    return _groups(raw) if groups else _parse(raw)


def _timeout(nbytes):
    """الملفات الكبيرة تُرفع ببطء (الطابعة تعالج أثناء الاستقبال): دقيقتان + دقيقة لكل ميغابايت، بحد أقصى 40 دقيقة."""
    return min(120 + int(nbytes / 1e6) * 60, 2400)


def _groups(b):
    """قائمة مجموعات job-attributes (لـ Get-Jobs)."""
    i, out, cur, last = 8, [], None, None
    while i < len(b):
        tag = b[i]; i += 1
        if tag == TAG_END:
            break
        if tag < 0x10:
            cur = {} if tag == TAG_JOB else None
            if cur is not None:
                out.append(cur)
            continue
        nl = struct.unpack(">H", b[i:i + 2])[0]; i += 2
        name = b[i:i + nl].decode("utf-8", "replace"); i += nl
        vl = struct.unpack(">H", b[i:i + 2])[0]; i += 2
        v = b[i:i + vl]; i += vl
        if cur is None:
            continue
        val = struct.unpack(">i", v)[0] if tag in (0x21, 0x23) and vl == 4 else v.decode("utf-8", "replace")
        if name:
            last = name; cur[name] = val
    return out


def jobs(which="not-completed"):
    a = _attr(0x44, "which-jobs", which) + _attr(0x21, "limit", 30) + _attr(0x44, "requested-attributes", "job-id") + _attr(0x44, "", "job-state") \
        + _attr(0x44, "", "job-name") + _attr(0x44, "", "job-impressions-completed")
    return {"jobs": _request(0x000A, a, groups=True)}


def cancel(job_id):
    return _request(0x0008, _attr(0x21, "job-id", int(job_id)) + _attr(0x42, "requesting-user-name", "waqf"))


def _parse(b):
    status = struct.unpack(">H", b[2:4])[0]
    i, out, last = 8, {}, None
    while i < len(b):
        tag = b[i]; i += 1
        if tag == TAG_END:
            break
        if tag < 0x10:
            continue
        nl = struct.unpack(">H", b[i:i + 2])[0]; i += 2
        name = b[i:i + nl].decode("utf-8", "replace"); i += nl
        vl = struct.unpack(">H", b[i:i + 2])[0]; i += 2
        v = b[i:i + vl]; i += vl
        if tag in (0x21, 0x23) and vl == 4:
            val = struct.unpack(">i", v)[0]
        elif tag == 0x22:
            val = bool(v[0])
        else:
            val = v.decode("utf-8", "replace")
        if name:
            last = name
            out[name] = val
        elif last:                                   # قيمة إضافية لنفس الخاصية
            if not isinstance(out[last], list):
                out[last] = [out[last]]
            out[last].append(val)
    out["_status"] = status
    return out


def status():
    want = ["printer-state", "printer-state-reasons", "printer-make-and-model", "document-format-supported",
            "marker-names", "marker-levels", "media-ready", "queued-job-count", "printer-is-accepting-jobs", "color-supported", "sides-supported"]
    a = b"".join(_attr(0x44, "requested-attributes" if i == 0 else "", w) for i, w in enumerate(want))
    return _request(OP_GET_PRINTER, a)


def print_pdf(path, copies=1, color=False, duplex=False, user="waqf", title=None):
    data = open(path, "rb").read()
    op = _attr(0x42, "requesting-user-name", user) + _attr(0x42, "job-name", (title or os.path.basename(path))[:80])
    op += _attr(0x49, "document-format", "application/pdf")
    job = _attr(0x21, "copies", int(copies)) + _attr(0x44, "print-color-mode", "color" if color else "monochrome")
    job += _attr(0x44, "sides", "two-sided-long-edge" if duplex else "one-sided")
    job += _attr(0x44, "multiple-document-handling", "separate-documents-collated-copies")
    # مقاس A4 صريح + «fit»: الصفحة كاملة داخل المساحة القابلة للطباعة (الافتراضي auto كان يكبّر ويقصّ الحواف)
    job += _attr(0x44, "media", "iso_a4_210x297mm") + _attr(0x44, "print-scaling", "fit")
    return _request(OP_PRINT, op, job, data)


def job(job_id):
    a = _attr(0x21, "job-id", int(job_id)) + _attr(0x44, "requested-attributes", "job-state") + _attr(0x44, "", "job-state-reasons") \
        + _attr(0x44, "", "job-media-sheets-completed") + _attr(0x44, "", "job-impressions-completed")
    return _request(OP_GET_JOB, a)


def raw(path, copies=1):
    """بديل عبر 9100: PJL + PDF مباشر (يتطلب دعم PDF Direct في الطابعة)."""
    pjl = f"\x1b%-12345X@PJL\r\n@PJL SET COPIES={int(copies)}\r\n@PJL SET QTY={int(copies)}\r\n@PJL SET RENDERMODE=GRAYSCALE\r\n@PJL ENTER LANGUAGE=PDF\r\n".encode()
    s = socket.create_connection((config.PRINTER_HOST, config.RAW_PORT), timeout=30)
    s.sendall(pjl + open(path, "rb").read() + b"\x1b%-12345X")
    s.close()
    return {"_status": 0, "raw": True}


def reachable(port=None):
    try:
        socket.create_connection((config.PRINTER_HOST, port or config.IPP_PORT), timeout=4).close()
        return True
    except OSError:
        return False


# ---------- واجهة للاستدعاء (اختيارياً من داخل netns حاوية VPN) ----------
def _prefix():
    """إن كانت الطابعة تُرى فقط من داخل حاوية VPN (مثل wg-easy) فادخل فضاء شبكتها؛ وإلا اتصل مباشرة."""
    if not getattr(config, "NETNS_CONTAINER", None):
        return []
    pid = subprocess.run(["docker", "inspect", "-f", "{{.State.Pid}}", config.NETNS_CONTAINER], capture_output=True, text=True, timeout=15).stdout.strip()
    return ["nsenter", "-t", pid, "-n"]


def call(*args, timeout=None):
    """يشغّل أمراً من هذا الملف داخل netns حاوية wg-easy ويعيد JSON."""
    if timeout is None:
        timeout = 180
        if args and args[0] in ("print", "raw") and os.path.exists(str(args[1])):
            timeout = _timeout(os.path.getsize(str(args[1]))) + 60
    r = subprocess.run(_prefix() + [sys.executable, os.path.abspath(__file__), "--json", *map(str, args)],
                       capture_output=True, text=True, timeout=timeout)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": (r.stderr or r.stdout or "no output").strip()[-300:]}


def spawn(outfile, *args):
    """يشغّل أمراً في الخلفية (منفصلاً عن البوت) ويكتب نتيجته JSON في outfile. يعيد رقم العملية."""
    f = open(outfile, "w")
    p = subprocess.Popen(_prefix() + [sys.executable, os.path.abspath(__file__), "--json", *map(str, args)],
                         stdout=f, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
    return p.pid


def _main(argv):
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    flags = {a for a in argv if a.startswith("--")}
    pos = [a for a in argv if not a.startswith("--")]
    try:
        cmd = pos[0]
        if cmd == "status":
            out = status()
        elif cmd == "reachable":
            out = {"ipp": reachable(config.IPP_PORT), "raw": reachable(config.RAW_PORT)}
        elif cmd == "print":
            out = print_pdf(pos[1], int(pos[2]) if len(pos) > 2 else 1, "--color" in flags, "--duplex" in flags, title=pos[3] if len(pos) > 3 else None)
        elif cmd == "job":
            out = job(pos[1])
        elif cmd == "jobs":
            out = jobs(pos[1] if len(pos) > 1 else "not-completed")
        elif cmd == "cancel":
            out = cancel(pos[1])
        elif cmd == "raw":
            out = raw(pos[1], int(pos[2]) if len(pos) > 2 else 1)
        else:
            raise SystemExit(__doc__)
    except SystemExit:
        raise
    except Exception as ex:
        out = {"error": repr(ex)}
    print(json.dumps(out, ensure_ascii=False) if as_json else json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if os.environ.get("IN_NETNS") or "--json" in sys.argv:
        _main(sys.argv[1:])
    else:                                            # من الطرفية: ادخل الـ netns تلقائياً
        print(json.dumps(call(*sys.argv[1:]), ensure_ascii=False, indent=1))
