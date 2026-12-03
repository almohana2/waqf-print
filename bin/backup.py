#!/usr/bin/env python3
"""نسخة احتياطية يومية متّسقة من قاعدة وقف الطباعة (sqlite backup API) + الإعدادات. cron 02:15."""
import os, sqlite3, shutil, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = f"{ROOT}/data/print.db"; DST = os.environ.get("BACKUP_DIR", f"{ROOT}/backups")
os.makedirs(DST, exist_ok=True)
day = datetime.date.today().isoformat()
out = f"{DST}/print-{day}.db"
s = sqlite3.connect(SRC); d = sqlite3.connect(out); s.backup(d); d.close(); s.close()
ok = sqlite3.connect(out).execute("PRAGMA integrity_check").fetchone()[0]
for f in ("config.py",):
    shutil.copy2(f"{ROOT}/{f}", f"{DST}/{f}")
print(day, os.path.getsize(out), ok)
