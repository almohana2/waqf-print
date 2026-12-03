"""قاعدة بيانات وقف الطباعة (SQLite). لا حذف: الإلغاء بالحالة فقط."""
import os, sqlite3, time
import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  phone TEXT PRIMARY KEY, name TEXT, created_at REAL NOT NULL,
  blocked INTEGER NOT NULL DEFAULT 0, daily_pages INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL, msg_id TEXT UNIQUE,
  filename TEXT, path TEXT, pages INTEGER, copies INTEGER, color INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,           -- awaiting_name|awaiting_copies|queued|printing|done|failed|cancelled|rejected
  error TEXT, ipp_job INTEGER, created_at REAL NOT NULL, printed_at REAL, file_purged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS jobs_phone ON jobs(phone, created_at);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, phone TEXT, job_id INTEGER, kind TEXT NOT NULL, detail TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
-- سجل الوقف المالي: المبالغ بالبيسة. لا حذف: الإلغاء بـ deleted_at
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,   -- donation|expense
  amount INTEGER NOT NULL, title TEXT NOT NULL, note TEXT, public INTEGER NOT NULL DEFAULT 1, deleted_at REAL);
CREATE TABLE IF NOT EXISTS requests(   -- «اطلب طابعة لمسجدك»
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, name TEXT, phone TEXT, masjid TEXT, place TEXT, note TEXT, handled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS otps(phone TEXT PRIMARY KEY, code TEXT NOT NULL, expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0, sent_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, phone TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL);
"""


def connect():
    os.makedirs(os.path.dirname(config.DB), exist_ok=True)
    c = sqlite3.connect(config.DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    have = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    for col, typ in (("src", "TEXT"), ("orient", "TEXT"), ("color_set", "INTEGER"), ("sides", "TEXT")):   # ترحيل: أسئلة اللون والاتجاه
        if col not in have:
            c.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
    if "direct" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:          # مستثنى من الحضور: يُطبع فوراً
        c.execute("ALTER TABLE users ADD COLUMN direct INTEGER NOT NULL DEFAULT 0")
    if "unlimited" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:       # بلا حدود: لا حد يومي ولا حد لصفحات الملف
        c.execute("ALTER TABLE users ADD COLUMN unlimited INTEGER NOT NULL DEFAULT 0")
    return c


def event(c, kind, phone=None, job_id=None, detail=None):
    c.execute("INSERT INTO events(ts,phone,job_id,kind,detail) VALUES(?,?,?,?,?)", (time.time(), phone, job_id, kind, detail))


def kv_get(c, k, default=None):
    r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def kv_set(c, k, v):
    c.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def pages_today(c, phone, day_start):
    r = c.execute("SELECT COALESCE(SUM(pages*copies),0) n FROM jobs WHERE phone=? AND created_at>=? AND status IN('held','queued','printing','done')",
                  (phone, day_start)).fetchone()
    return r["n"]
