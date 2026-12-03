import sys, os, time, datetime, subprocess
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.argv=["bot.py","--once"]
import config
os.makedirs("/tmp/waqf-print-test", exist_ok=True)
config.ALLOW = {"96890000001"}
config.DB="/tmp/waqf-print-test/t.db"; config.FILES="/tmp/waqf-print-test/files"; os.makedirs(config.FILES, exist_ok=True)
for f in ("t.db","t.db-wal","t.db-shm"):
    try: os.remove("/tmp/waqf-print-test/"+f)
    except FileNotFoundError: pass
# ملفات اختبار: PDF 3 صفحات + صورة
subprocess.run(["gs","-q","-o","/tmp/waqf-print-test/files/m1.pdf","-sDEVICE=pdfwrite","-c","showpage showpage showpage"],check=True)
from PIL import Image; Image.new("RGBA",(800,600),(200,30,30,128)).save("/tmp/waqf-print-test/files/m2.png")
import bot, wa, db, printer
config.HOLD=True; config.RELEASE_CODE="4321"; config.HOLD_HOURS=24
bot.log = print
sent=[]; wa.send=lambda to,text,reply_to=None: (sent.append(text), print("  📤", text.replace("\n"," | ")[:230]))[1] is None
wa.download=lambda m,chat,d,name=None: f"/tmp/waqf-print-test/files/{m['id']}"+os.path.splitext(m['filename'])[1]
calls=[]
def fake_call(*a, timeout=0):
    calls.append(a)
    if a[0]=="print": return {"_status":0,"job-id":100+len(calls)}
    if a[0]=="job": return {"_status":0,"job-state":9}
    return {"error":"timed out"}
printer.call=fake_call
import json as _json
def fake_spawn(out, *a):
    open(out,"w").write(_json.dumps(fake_call(*a))); return 999999999
printer.spawn=fake_spawn; bot.SEND_DIR="/tmp/waqf-print-test/send"
MS=[]; wa.messages=lambda chat,limit=30: MS
def msg(i, content="", media=None, fn=None):
    MS.append({"id":i,"timestamp":datetime.datetime.utcnow().isoformat()+"Z","is_from_me":False,"content":content,"media_type":media,"filename":fn})
c=db.connect()
def step(label): print("\n==",label); bot.poll(c); bot.work(c); bot.work(c); bot.housekeeping(c)
step("first run"); time.sleep(0.05)
msg("m1", media="document", fn="doc.pdf"); msg("m2", media="image", fn="pic.png"); step("two files, new user")
time.sleep(0.05); msg("t1","5"); step("digit as name -> refuse")
time.sleep(0.05); msg("t2","أحمد بن سالم"); step("name")
time.sleep(0.05); msg("t3","٩"); step("9 copies = 36 > 30 limit")
time.sleep(0.05); msg("t4","نسختين 2"); step("2 copies -> asks color")
time.sleep(0.05); msg("t4b","هلا"); step("bad color answer")
time.sleep(0.05); msg("t4c","ملوّن"); pass
step("auto orientation (no question) -> asks sides (3-page pdf)")
time.sleep(0.05); msg("t4e","وجهين"); step("duplex -> HELD until present")
time.sleep(0.05); msg("t4f","اطبع 4321"); step("scan printer code -> prints")
step("job completes")
time.sleep(0.05); msg("t5","إحصائياتي"); step("stats")
time.sleep(0.05); msg("m3", media="document", fn="x.docx"); step("docx rejected")
time.sleep(0.05); msg("t6","السلام عليكم"); step("help")
print("\nJOBS:", [tuple(r) for r in c.execute("select id,filename,pages,copies,status,error from jobs")])
print("CALLS:", [a[:4] for a in calls if a[0]!="status"])
