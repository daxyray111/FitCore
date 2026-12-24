#!/usr/bin/env python3
"""FitCore Gym System. Run: python server.py  ->  http://localhost:8000"""
import contextlib, csv, hashlib, hmac, io, json, os, random, re, secrets, sqlite3, sys, threading, time, traceback, unicodedata, datetime as dt
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
# With DATABASE_URL set, data lives in Postgres. Otherwise it is a SQLite file (on the volume when hosted).
PG = os.environ.get("DATABASE_URL", "")
if PG: import psycopg
HOSTED = "RAILWAY_ENVIRONMENT" in os.environ
DB = os.path.join(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DATA_DIR") or ROOT, "fitcore-live.db")
SESSIONS = {}        # token -> (username, expiry)
SESSION_SECONDS = 12 * 3600
FAILS = {}           # client address -> recent failed sign-in times
LOCK = threading.Lock()  # one write at a time, so IDs and duplicate checks stay correct

# name: (label, [(column, label, type, options)])   type: text|number|date|select|member
def f(c, l, t="text", o=None): return (c, l, t, o)
PLANS = "@plans"  # options are read from the database
RES = {
 "members": ("Members", [f("code","Member ID","auto"), f("name","Name"), f("phone","Phone"), f("plan","Plan","select",PLANS), f("joined","Joined","date"), f("expires","Expires","date")]),
 "trainers": ("Trainers", [f("name","Name"), f("specialty","Specialty"), f("phone","Phone"), f("joined","Joined","date")]),
 "plans": ("Membership Plans", [f("name","Plan"), f("price","Price (KSh)","number"), f("months","Months","number"), f("perks","Perks")]),
 "programs": ("Workout Plans", [f("name","Program"), f("weeks","Weeks","number"), f("level","Level","select",["All Levels","Beginner","Intermediate","Advanced"])]),
 "enrolments": ("Enrolments", [f("member_id","Member","member"), f("program","Program","select","@programs"), f("start","Start date","date")]),
 "payments": ("Payments", [f("member_id","Member","member"), f("amount","Amount (KSh)","number"), f("date","Date","date"), f("method","Method","select",["Cash","GCash","Card","Bank"]), f("status","Status","select",["Paid","Pending"])]),
 "equipment": ("Equipment", [f("name","Equipment"), f("units","Units","number"), f("unit_label","Unit label","select",["Units","Sets"]), f("status","Status","select",["Available","In Use","Maintenance"])]),
 "classes": ("Class Schedule", [f("name","Class"), f("day","Day","select",["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]), f("time","Time (HH:MM)"), f("trainer","Trainer","select","@trainers"), f("slots","Slots","number")]),
 "attendance": ("Attendance", [f("member_id","Member","member"), f("date","Date","date"), f("time","Time (HH:MM)")]),
}

class Postgres:
    """Lets the queries below, written for SQLite, run on Postgres."""
    def __init__(self): self.conn = psycopg.connect(PG, connect_timeout=10)
    def execute(self, sql, args=()):
        # SQLite's LIKE ignores case and has no escape character; match that.
        return self.conn.execute(sql.replace("?", "%s").replace("LIKE %s", "ILIKE %s ESCAPE ''"), args)
    def commit(self): self.conn.commit()
    def close(self): self.conn.close()

def db():
    if PG: return Postgres()
    return sqlite3.connect(DB, timeout=10)

def q(c, sql, *a):
    cur = c.execute(sql, a); cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]
def one(c, sql, *a): return c.execute(sql, a).fetchone()[0]
def insert(c, sql, args):
    """Runs an INSERT and returns the new row's id."""
    if PG: return c.execute(sql + " RETURNING id", args).fetchone()[0]
    return c.execute(sql, args).lastrowid

def today(c): return dt.date.today()

def schema(c):
    opts = lambda o: [r["name"] for r in q(c, f"SELECT name FROM {o[1:]} ORDER BY id")] if isinstance(o, str) else o
    return {n: (label, [(k, l, t, opts(o)) for k, l, t, o in cols]) for n, (label, cols) in RES.items()}

def programs(c, rows):
    """Member count and average progress come from enrolments."""
    t = today(c)
    for p in rows:
        starts = [dt.date.fromisoformat(r["start"]) for r in q(c, "SELECT start FROM enrolments WHERE program=?", p["name"])]
        done = [min(1, max(0, (t-d).days) / max(1, p["weeks"]*7)) for d in starts]
        p["members"] = len(starts); p["progress"] = round(100*sum(done)/len(done)) if done else 0
    return rows

def live(c):
    t = today(c); cap = int(one(c, "SELECT value FROM settings WHERE key='max_capacity'"))
    here = one(c, "SELECT COUNT(DISTINCT member_id) FROM attendance WHERE date=?", t.isoformat())
    hours = {r["h"]: r["n"] for r in q(c, "SELECT CAST(substr(time,1,2) AS INTEGER) h, COUNT(*) n FROM attendance WHERE date>=? GROUP BY h", (t-dt.timedelta(30)).isoformat())}
    fmt = lambda h: f"{h % 12 or 12} {'AM' if h % 24 < 12 else 'PM'}"
    start = max(range(22), key=lambda h: sum(hours.get(h+i, 0) for i in range(3)))
    return {"capacity": min(100, round(here*100/max(1, cap))), "peak": f"{fmt(start)} - {fmt(start+3)}" if hours else "No check-ins yet"}

def add_months(d, n):
    y, m = divmod(d.year*12 + d.month - 1 + n, 12)
    last = (dt.date(y + (m == 11), (m+1) % 12 + 1, 1) - dt.timedelta(1)).day
    return dt.date(y, m+1, min(d.day, last))

def norm(s):
    """Phones send the same emoji or accent in different ways (a heart with or without U+FE0F). Treat them as one."""
    return unicodedata.normalize("NFC", s).replace("\ufe0f", "")

def clean_username(s): return norm(s).strip().lower()

def valid_username(s):
    # Letters, emoji, symbols and spaces are all fine. Control characters, line breaks and broken code points are not.
    return 3 <= len(s) <= 30 and not any(unicodedata.category(ch) in ("Cc", "Cs", "Zl", "Zp") for ch in s)

USERNAME_RULE = "3-30 characters; letters, emoji, spaces and symbols are all allowed"

def hash_pw(p, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", norm(p).encode(), salt.encode(), 200_000).hex()

def check_pw(p, h):
    salt = h.split("$")[0]
    if hmac.compare_digest(hash_pw(p, salt), h): return True
    # Hashes saved before passwords were normalized used the text exactly as typed.
    return norm(p) != p and hmac.compare_digest(salt + "$" + hashlib.pbkdf2_hmac("sha256", p.encode(), salt.encode(), 200_000).hex(), h)

def admin_username():
    return clean_username(os.environ.get("ADMIN_USERNAME", "")) or "admin"

def initialized():
    if not PG: return os.path.exists(DB)
    c = db()
    try: return one(c, "SELECT to_regclass('users')") is not None
    finally: c.close()

def create_tables(c):
    auto = "SERIAL" if PG else "INTEGER"
    c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    # SQLite gives users a rowid on its own; Postgres needs the column.
    c.execute(f"CREATE TABLE users({'rowid SERIAL, ' if PG else ''}username TEXT PRIMARY KEY, name TEXT, password TEXT{', approved INTEGER NOT NULL DEFAULT 1' if PG else ''})")
    for n, (_, cols) in RES.items():
        defs = ", ".join(f"{k} {'INTEGER' if t in ('number','member') else 'TEXT'}" for k, _, t, _ in cols)
        c.execute(f"CREATE TABLE {n}(id {auto} PRIMARY KEY{'' if PG else ' AUTOINCREMENT'}, {defs})")
    c.execute("ALTER TABLE members ADD last_activity TEXT")

def import_sqlite():
    """Copies an existing SQLite file into an empty Postgres, all or nothing. The file is left as it was."""
    migrate_sqlite()
    old = sqlite3.connect(DB); c = db()
    try:
        create_tables(c)
        for t in ("settings", "users", *RES):
            cur = old.execute(f"SELECT {'rowid AS rowid, ' if t == 'users' else ''}* FROM {t}")
            cols = [d[0] for d in cur.description]
            with c.conn.cursor() as out:
                out.executemany(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join(['%s']*len(cols))})", cur.fetchall())
            if t != "settings":  # new rows must continue after the copied ids
                key = "rowid" if t == "users" else "id"
                c.execute(f"SELECT setval(pg_get_serial_sequence('{t}', '{key}'), COALESCE(MAX({key}), 0) + 1, false) FROM {t}")
        c.commit()
        print(f"Copied existing data from {DB} into Postgres", flush=True)
    finally: old.close(); c.close()

def init():
    if initialized(): return
    if PG and os.path.exists(DB): return import_sqlite()
    random.seed(7); c = db(); T = dt.date.today(); D = dt.timedelta; M = T.replace(day=1)
    ago = lambda n: (T - D(n)).isoformat()
    create_tables(c)
    c.execute("INSERT INTO users(username,name,password) VALUES(?,?,?)", (admin_username(), os.environ.get("ADMIN_NAME", "").strip() or "Spencer", hash_pw(os.environ.get("ADMIN_PASSWORD") or "admin123")))
    for kv in {"gym_name":"FitCore","max_capacity":"440"}.items(): c.execute("INSERT INTO settings VALUES(?,?)", kv)
    def ins(t, *v):
        cols = [x[0] for x in RES[t][1]] + (["last_activity"] if t == "members" else [])
        return insert(c, f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?'*len(cols))})", v)
    for p in [("Monthly",1500,1,"Gym floor access"),("Quarterly",4000,3,"Gym + 4 classes a month"),("Annual",14000,12,"All access + trainer consult")]: ins("plans", *p)
    first = "Juan Ana Mark Liza Paolo Bea Carlo Nina Miguel Joy Ramon Ella Kevin Grace Noel Iris".split()
    last = "Garcia Cruz Bautista Ramos Mendoza Torres Flores Villanueva Aquino Castro Navarro Tan".split()
    ids = []
    for code, name, plan, j, e, a in [("FC-1024","John Dela Cruz","Annual",ago(31),ago(-183),"4"),("FC-1019","Maria Santos","Quarterly",ago(64),ago(-89),"3"),
                                      ("FC-0987","Alex Reyes","Monthly",ago(82),ago(-7),"2"),("FC-0976","Sarah Lim","Annual",ago(125),ago(-240),"1")]:
        ids.append(ins("members", code, name, "0917 000 0000", plan, j, e, f"{T} 0{a}"))
    num = 0
    for i in range(1244):   # 139 joined this month -> +12.5%
        num += 1
        while num in (976, 987, 1019, 1024): num += 1
        j = M + D(random.randrange(T.day)) if i >= 1105 else M - D(random.randrange(1, 500))
        ids.append(ins("members", f"FC-{num:04d}", f"{random.choice(first)} {random.choice(last)}", f"09{random.randrange(10**9):09d}",
                       random.choice(PLANS), j.isoformat(), (T + D(random.randrange(-20, 300))).isoformat(), ""))
    for i in range(24):
        j = M if i >= 22 else M - D(30 + i*20)
        ins("trainers", f"{first[i % len(first)]} {last[(i*5) % len(last)]}", random.choice(["Strength","Cardio","Yoga","CrossFit","Boxing"]), "0918 000 0000", j.isoformat())
    for p in [("Strength Program",12,"Advanced",86,67),("Fat Loss Program",8,"All Levels",24,36),("Muscle Gain",12,"Intermediate",72,60),("Beginner Fitness",4,"Beginner",45,13)]:
        ins("programs", *p[:3])
        for m in random.sample(ids, p[3]): ins("enrolments", m, p[0], ago(p[4]))
    for e in [("Treadmill",12,"Units","Available"),("Bench Press",8,"Units","Available"),("Squat Rack",6,"Units","In Use"),("Dumbbells 5-50kg",4,"Sets","Available"),("Leg Press",4,"Units","Maintenance"),("Cable Machine",6,"Units","In Use")]: ins("equipment", *e)
    for n, d, t in [("HIIT","Monday","07:00"),("Yoga","Tuesday","09:00"),("Spin","Wednesday","18:00"),("Boxing","Thursday","17:00"),("Zumba","Friday","18:30"),("CrossFit","Saturday","08:00")]:
        ins("classes", n, d, t, q(c, "SELECT name FROM trainers ORDER BY RANDOM() LIMIT 1")[0]["name"], 20)
    for month, total in zip([add_months(M, -i) for i in range(5, -1, -1)], [345000,302000,368000,258000,355566,386500]):
        def day(): return month.replace(day=random.randint(1, T.day if month == M else 28)).isoformat()
        while total:
            amt = min(total, random.choice([1500,1500,4000,14000]))
            ins("payments", random.choice(ids), amt, day(), random.choice(["Cash","GCash","Card"]), "Paid"); total -= amt
    for amt in [14000,14000,4000,4000,1500,1500,1500,1500,300]: ins("payments", random.choice(ids), amt, T.isoformat(), "Bank", "Pending")
    for d, n in [(T - D(1), 289), (T, 342)]:
        for m in random.sample(ids, n): ins("attendance", m, d.isoformat(), f"{random.choice([6,7,9,12,15,17,17,17,18,18,18,19,19,19] if d < T else range(min(6, dt.datetime.now().hour), dt.datetime.now().hour+1)):02d}:{random.randrange(60) if d < T else 0:02d}")
    if os.environ.get("DEMO_DATA") == "0":
        for t in ("members", "trainers", "programs", "enrolments", "payments", "equipment", "classes", "attendance"): c.execute(f"DELETE FROM {t}")
    c.commit(); c.close()

def migrate_sqlite():
    """Adds the approval column to older databases; existing accounts stay approved."""
    c = sqlite3.connect(DB, timeout=10); c.row_factory = sqlite3.Row
    if "approved" not in [r["name"] for r in c.execute("PRAGMA table_info(users)")]:
        c.execute("ALTER TABLE users ADD approved INTEGER NOT NULL DEFAULT 1"); c.commit()
    c.close()

def sync_admin_profile():
    """Applies a new or changed ADMIN_USERNAME or ADMIN_NAME on start to the first admin account."""
    want = {"username": clean_username(os.environ.get("ADMIN_USERNAME", "")), "name": os.environ.get("ADMIN_NAME", "").strip()}
    if want["username"] and not valid_username(want["username"]):
        print(f"ADMIN_USERNAME not applied: it must be {USERNAME_RULE}.", flush=True); want["username"] = ""
    c = db()
    try:
        for col, value in want.items():
            key = f"admin_{col}_seen"
            seen = q(c, "SELECT value FROM settings WHERE key=?", key)
            if not value or (seen and seen[0]["value"] == value): continue
            # The account set by an earlier ADMIN_USERNAME, else the one created on first start.
            last = q(c, "SELECT value FROM settings WHERE key='admin_username_seen'")
            admin = (q(c, "SELECT username FROM users WHERE username=?", last[0]["value"]) if last else []) or q(c, "SELECT username FROM users WHERE rowid=1")
            taken = col == "username" and one(c, "SELECT COUNT(*) FROM users WHERE username=?", value)
            if not taken:
                if not admin: print(f"ADMIN_{col.upper()} not applied: the first admin account no longer exists.", flush=True); continue
                c.execute(f"UPDATE users SET {col}=? WHERE username=?", (value, admin[0]["username"]))
                print(f"Admin {col} set from ADMIN_{col.upper()}", flush=True)
            c.execute("DELETE FROM settings WHERE key=?", (key,))
            c.execute("INSERT INTO settings VALUES(?,?)", (key, value))
        c.commit()
    finally: c.close()

def sync_admin_password():
    """Applies a new or changed ADMIN_PASSWORD on start. An unchanged one leaves a password set in Settings alone."""
    pw = os.environ.get("ADMIN_PASSWORD")
    if not pw: return
    c = db()
    try:
        seen = q(c, "SELECT value FROM settings WHERE key='admin_password_seen'")
        if seen and check_pw(pw, seen[0]["value"]): return
        name = admin_username()
        if not c.execute("UPDATE users SET password=? WHERE username=?", (hash_pw(pw), name)).rowcount:
            print(f"ADMIN_PASSWORD not applied: there is no account named {name}. Check ADMIN_USERNAME.", flush=True); return
        c.execute("DELETE FROM settings WHERE key='admin_password_seen'")
        c.execute("INSERT INTO settings VALUES(?,?)", ("admin_password_seen", hash_pw(pw)))
        c.commit(); print(f"Password for {name} set from ADMIN_PASSWORD", flush=True)
    finally: c.close()

def signup(c, body):
    name, user, pw = (str(body.get(k, "")) for k in ("name", "username", "password"))
    name, user = name.strip(), clean_username(user)
    if not 1 <= len(name) <= 60: raise ValueError("Enter your full name")
    if not valid_username(user): raise ValueError(f"Username: {USERNAME_RULE}")
    if not pw: raise ValueError("Enter a password")
    if one(c, "SELECT COUNT(*) FROM users WHERE lower(username)=?", user): raise ValueError("That username is taken")
    if one(c, "SELECT COUNT(*) FROM users WHERE approved=0") >= 20: raise ValueError("Too many requests waiting. Ask an admin.")
    c.execute("INSERT INTO users(username,name,password,approved) VALUES(?,?,?,0)", (user, name, hash_pw(pw)))

def status(exp, t):
    days = (dt.date.fromisoformat(exp) - t).days
    return "Expired" if days < 0 else "Expiring" if days <= 14 else "Active"

def pct(a, b): return round((a-b)*100/b, 1) if b else 0

def dashboard(c, months):
    t = today(c); start = t.replace(day=1); ym = t.isoformat()[:7]
    total = one(c, "SELECT COUNT(*) FROM members"); new = one(c, "SELECT COUNT(*) FROM members WHERE joined>=?", start.isoformat())
    act = lambda d: one(c, "SELECT COUNT(DISTINCT member_id) FROM attendance WHERE date=?", d.isoformat())
    paid = lambda m, s="Paid": one(c, "SELECT COALESCE(SUM(amount),0) FROM payments WHERE substr(date,1,7)=? AND status=?", m, s)
    tr = one(c, "SELECT COUNT(*) FROM trainers"); ntr = one(c, "SELECT COUNT(*) FROM trainers WHERE joined>=?", start.isoformat())
    rev = [{"label": add_months(start, -i).strftime("%b"), "value": paid(add_months(start, -i).isoformat()[:7])} for i in range(months-1, -1, -1)]
    mem = q(c, "SELECT * FROM members ORDER BY COALESCE(last_activity,'') DESC, id DESC LIMIT 4")
    for m in mem: m["status"] = status(m["expires"], t)
    return {"date": t.isoformat(),
      "stats": {"members":[total, pct(total, total-new)], "active":[act(t), pct(act(t), act(t-dt.timedelta(1)))],
                "revenue":[paid(ym), pct(paid(ym), paid(add_months(start,-1).isoformat()[:7]))], "trainers":[tr, pct(tr, tr-ntr), ntr]},
      "members": mem, "programs": programs(c, q(c, "SELECT * FROM programs ORDER BY id LIMIT 4")), "live": live(c), "equipment": q(c, "SELECT * FROM equipment ORDER BY id LIMIT 6"),
      "units": [one(c, "SELECT COALESCE(SUM(units),0) FROM equipment WHERE status='Available'"), one(c, "SELECT COALESCE(SUM(units),0) FROM equipment")],
      "revenue": rev, "pending": paid(ym, "Pending")}

def listing(c, name, search, page, size=12):
    cols = RES[name][1]; join = ""; sel = "x.*"; keys = [f"x.{k}" for k, _, t, _ in cols if t != "member"]
    if any(t == "member" for _, _, t, _ in cols):
        join = "LEFT JOIN members m ON m.id=x.member_id"; sel += ", m.name AS member_name, m.code AS member_code"; keys += ["m.name", "m.code"]
    where = " OR ".join(f"CAST({k} AS TEXT) LIKE ?" for k in keys); args = [f"%{search}%"] * len(keys)
    order = "x.date DESC, x.id DESC" if name in ("payments", "attendance") else "x.id DESC" if name in ("members", "enrolments") else "x.id"
    total = one(c, f"SELECT COUNT(*) FROM {name} x {join} WHERE {where}", *args)
    rows = q(c, f"SELECT {sel} FROM {name} x {join} WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?", *args, size, (page-1)*size)
    if name == "members":
        for r in rows: r["status"] = status(r["expires"], today(c))
    if name == "programs": programs(c, rows)
    return {"rows": rows, "total": total, "size": size}

def validate(c, name, body):
    out = {}
    for k, label, t, opts in schema(c)[name][1]:
        if t == "auto": continue
        v = str(body.get(k, "")).strip()
        if not v and k not in ("phone", "perks"): raise ValueError(f"{label} is required")
        try:
            if t in ("number", "member"): v = int(v); assert 0 <= v <= 1_000_000_000
            if t == "date": v = dt.date.fromisoformat(v).isoformat()
            if t == "select": assert v in opts
            if t == "member": assert one(c, "SELECT COUNT(*) FROM members WHERE id=?", v)
        except (ValueError, AssertionError): raise ValueError(f"Invalid {label}")
        if k == "time":
            try: v = dt.datetime.strptime(v, "%H:%M").strftime("%H:%M")
            except ValueError: raise ValueError("Time must be HH:MM")
        out[k] = v
    return out

def save(c, name, body, rid=None):
    v = validate(c, name, body); t = today(c); old = None
    if name in ("plans", "programs", "trainers") and one(c, f"SELECT COUNT(*) FROM {name} WHERE name=? AND id!=?", v["name"], rid or 0): raise ValueError("That name is already used")
    if name == "attendance" and one(c, "SELECT COUNT(*) FROM attendance WHERE member_id=? AND date=? AND id!=?", v["member_id"], v["date"], rid or 0): raise ValueError("Already checked in for that day")
    if name == "enrolments" and one(c, "SELECT COUNT(*) FROM enrolments WHERE member_id=? AND program=? AND id!=?", v["member_id"], v["program"], rid or 0): raise ValueError("Member is already in that program")
    if rid:
        rows = q(c, f"SELECT * FROM {name} WHERE id=?", rid)
        if not rows: raise ValueError("Record not found")
        old = rows[0]
        c.execute(f"UPDATE {name} SET {','.join(k+'=?' for k in v)} WHERE id=?", (*v.values(), rid))
        if name == "plans": c.execute("UPDATE members SET plan=? WHERE plan=?", (v["name"], old["name"]))
        if name == "trainers": c.execute("UPDATE classes SET trainer=? WHERE trainer=?", (v["name"], old["name"]))
        if name == "programs": c.execute("UPDATE enrolments SET program=? WHERE program=?", (v["name"], old["name"]))
    else:
        if name == "members":
            n = one(c, "SELECT COALESCE(MAX(CAST(substr(code,4) AS INTEGER)),0)+1 FROM members")
            v["code"] = f"FC-{n:04d}"; v["last_activity"] = f"{t} {dt.datetime.now():%H:%M:%S}"
        if name == "attendance":
            exp = one(c, "SELECT expires FROM members WHERE id=?", v["member_id"])
            if status(exp, t) == "Expired": raise ValueError("Membership expired. Record a payment first.")
            c.execute("UPDATE members SET last_activity=? WHERE id=?", (f"{v['date']} {v['time']}", v["member_id"]))
        rid = insert(c, f"INSERT INTO {name}({','.join(v)}) VALUES({','.join('?'*len(v))})", tuple(v.values()))
    # A payment that becomes Paid and covers the plan price renews the membership.
    if name == "payments" and v["status"] == "Paid" and (not old or old["status"] != "Paid"):
        m = q(c, "SELECT m.expires, p.price, p.months FROM members m JOIN plans p ON p.name=m.plan WHERE m.id=?", v["member_id"])
        if m and v["amount"] >= m[0]["price"]:
            base = max(dt.date.fromisoformat(m[0]["expires"]), t)
            c.execute("UPDATE members SET expires=? WHERE id=?", (add_months(base, m[0]["months"]).isoformat(), v["member_id"]))
    return rid

class H(BaseHTTPRequestHandler):
    timeout = 30  # drop stalled connections

    def client(self):
        return (self.headers.get("X-Real-IP") if HOSTED else None) or self.client_address[0]

    def send(self, code, data, ctype="application/json", headers=()):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        safety = [("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")]
        if HOSTED: safety.append(("Strict-Transport-Security", "max-age=31536000"))
        for k, v in [("Content-Type", ctype), ("Content-Length", str(len(body))), *safety, *headers]: self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sid": return v

    def handle_any(self):
        try:
            self.body = {}
            if self.command in ("POST", "PUT"):
                if "application/json" not in self.headers.get("Content-Type", ""): return self.send(415, {"error": "JSON only"})
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 100_000: return self.send(413, {"error": "Request too large"})
                try: self.body = json.loads(self.rfile.read(size) or b"{}")
                except (ValueError, RecursionError): return self.send(400, {"error": "Invalid JSON"})
                if not isinstance(self.body, dict): return self.send(400, {"error": "Invalid request"})
            write = self.command not in ("GET", "HEAD") and self.path.split("?")[0] != "/api/login"
            with LOCK if write else contextlib.nullcontext(): self.route()
        except (ValueError, OverflowError): self.send(400, {"error": "Invalid request"})
        except Exception:
            traceback.print_exc(); self.send(500, {"error": "Server error"})

    def route(self):
        u = urlparse(self.path); p = u.path.strip("/").split("/"); qs = {k: v[0] for k, v in parse_qs(u.query).items()}; m = "GET" if self.command == "HEAD" else self.command
        if p == ["health"]: return self.send(200, {"ok": 1})
        if p[0] != "api":
            name = {"": "index.html", "app.js": "app.js", "style.css": "style.css"}.get(u.path.strip("/"))
            if not name: return self.send(404, {"error": "Not found"})
            ctype = {"html": "text/html", "js": "text/javascript", "css": "text/css"}[name.split(".")[-1]]
            with open(os.path.join(ROOT, "static", name), "rb") as fh: return self.send(200, fh.read(), ctype + "; charset=utf-8")
        body = self.body
        c = db()
        try:
            route = p[1] if len(p) > 1 else ""; rid = int(p[2]) if len(p) > 2 and p[2].isdigit() else None
            if route == "signup" and m == "POST":
                signup(c, body); c.commit(); return self.send(200, {"ok": 1})
            if route == "login" and m == "POST":
                ip = self.client(); recent = [t for t in FAILS.get(ip, []) if time.time() - t < 300]
                if len(recent) >= 5: return self.send(429, {"error": "Too many attempts. Wait 5 minutes."})
                r = q(c, "SELECT * FROM users WHERE username=?", clean_username(str(body.get("username", ""))))
                if not r or not check_pw(str(body.get("password", "")), r[0]["password"]): FAILS[ip] = recent + [time.time()]; return self.send(401, {"error": "Wrong username or password"})
                if not r[0]["approved"]: return self.send(403, {"error": "Your account is waiting for admin approval"})
                sid = secrets.token_urlsafe(32); SESSIONS[sid] = (r[0]["username"], time.time() + SESSION_SECONDS); FAILS.pop(ip, None)
                return self.send(200, {"ok": 1}, headers=[("Set-Cookie", f"sid={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}" + ("; Secure" if HOSTED else ""))])
            user, until = SESSIONS.get(self.token(), (None, 0))
            if until < time.time(): user = None
            if not user: return self.send(401, {"error": "Please sign in"})
            if route == "logout": SESSIONS.pop(self.token(), None); return self.send(200, {"ok": 1})
            if route == "me":
                return self.send(200, {"name": one(c, "SELECT name FROM users WHERE username=?", user), "schema": schema(c), "live": live(c),
                    "settings": {r["key"]: r["value"] for r in q(c, "SELECT * FROM settings") if not r["key"].startswith("admin_")}, "today": today(c).isoformat()})
            if route == "users":
                if m == "GET": return self.send(200, q(c, "SELECT rowid AS id, username, name, approved, username=? AS you FROM users ORDER BY rowid", user))
                target = q(c, "SELECT username FROM users WHERE rowid=?", rid or 0)
                if not target: return self.send(404, {"error": "Account not found"})
                name = target[0]["username"]
                if m == "PUT": c.execute("UPDATE users SET approved=1 WHERE username=?", (name,))
                elif m == "DELETE":
                    if name == user: raise ValueError("You cannot remove your own account")
                    c.execute("DELETE FROM users WHERE username=?", (name,))
                    for sid in [k for k, v in SESSIONS.items() if v[0] == name]: SESSIONS.pop(sid, None)
                c.commit(); return self.send(200, {"ok": 1})
            if route == "dashboard": return self.send(200, dashboard(c, 12 if qs.get("months") == "12" else 6))
            if route == "alerts":
                t = today(c)
                a = [f"{r['name']} expires {r['expires']}" for r in q(c, "SELECT name,expires FROM members WHERE expires BETWEEN ? AND ? ORDER BY expires, id LIMIT 8", t.isoformat(), (t+dt.timedelta(14)).isoformat())]
                a = [f"{r['name']} is under maintenance" for r in q(c, "SELECT name FROM equipment WHERE status='Maintenance'")] + a
                a = [f"{r['name']} is waiting for account approval (Settings)" for r in q(c, "SELECT name FROM users WHERE approved=0")] + a
                return self.send(200, a)
            if route == "search":
                s = qs.get("q", "")
                return self.send(200, [{"page": n, "label": r["name"], "type": RES[n][0]} for n in ("members", "plans", "equipment", "trainers") for r in listing(c, n, s, 1, 4)["rows"]] if s else [])
            if route == "reports":
                return self.send(200, {"Members by plan": sorted(q(c, "SELECT plan AS label, COUNT(*) AS value FROM members GROUP BY plan"), key=lambda r: r["label"]),
                    "Revenue by month (KSh)": q(c, "SELECT substr(date,1,7) AS label, SUM(amount) AS value FROM payments WHERE status='Paid' GROUP BY 1 ORDER BY 1 DESC LIMIT 12"),
                    "Payments by method (KSh)": q(c, "SELECT method AS label, SUM(amount) AS value FROM payments WHERE status='Paid' GROUP BY 1 ORDER BY 1"),
                    "Check-ins by day": q(c, "SELECT date AS label, COUNT(*) AS value FROM attendance GROUP BY 1 ORDER BY 1 DESC LIMIT 7")})
            if route == "export" and len(p) > 2 and p[2] in RES:
                rows = listing(c, p[2], "", 1, 10**6)["rows"]; out = io.StringIO()
                if rows:
                    w = csv.writer(out); w.writerow(rows[0].keys())
                    for r in rows: w.writerow(["'"+x if isinstance(x, str) and x[:1] in "=+-@" else x for x in r.values()])
                return self.send(200, out.getvalue().encode("utf-8-sig"), "text/csv", [("Content-Disposition", f"attachment; filename={p[2]}.csv")])
            if route == "settings" and m == "PUT":
                for k in ("gym_name", "max_capacity"):
                    if k not in body: continue
                    v = str(body[k]).strip()
                    if k == "max_capacity" and not (v.isdigit() and int(v) > 0): raise ValueError("Capacity must be a number above 0")
                    c.execute("UPDATE settings SET value=? WHERE key=?", (v, k))
                if body.get("password"):
                    c.execute("UPDATE users SET password=? WHERE username=?", (hash_pw(str(body["password"])), user))
                    for sid in [k for k in SESSIONS if k != self.token()]: SESSIONS.pop(sid, None)
                c.commit(); return self.send(200, {"ok": 1})
            if route in RES:
                if m == "GET": return self.send(200, listing(c, route, qs.get("q", ""), max(1, int(qs.get("page", 1)))))
                if m == "POST" or (m == "PUT" and rid):
                    rid = save(c, route, body, rid if m == "PUT" else None); c.commit(); return self.send(200, {"id": rid})
                if m == "DELETE" and rid:
                    if route == "members":
                        for t in ("payments", "attendance", "enrolments"): c.execute(f"DELETE FROM {t} WHERE member_id=?", (rid,))
                    if route == "plans" and one(c, "SELECT COUNT(*) FROM members WHERE plan=(SELECT name FROM plans WHERE id=?)", rid): raise ValueError("Members are on this plan. Move them first.")
                    if route == "trainers" and one(c, "SELECT COUNT(*) FROM classes WHERE trainer=(SELECT name FROM trainers WHERE id=?)", rid): raise ValueError("This trainer has classes. Reassign them first.")
                    if route == "programs": c.execute("DELETE FROM enrolments WHERE program=(SELECT name FROM programs WHERE id=?)", (rid,))
                    if not c.execute(f"DELETE FROM {route} WHERE id=?", (rid,)).rowcount: return self.send(404, {"error": "Record not found"})
                    c.commit(); return self.send(200, {"ok": 1})
            self.send(404, {"error": "Not found"})
        except ValueError as e: self.send(400, {"error": str(e)})
        finally: c.close()

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = handle_any
    def log_message(self, *a): pass

if __name__ == "__main__":
    for attempt in range(30):  # Postgres may still be coming up
        try: first_start = not initialized(); break
        except Exception as e:
            if not PG or attempt == 29: raise
            print(f"Waiting for Postgres: {e}", flush=True); time.sleep(2)
    if HOSTED and first_start and not (PG and os.path.exists(DB)):
        if not PG and not os.environ.get("RAILWAY_VOLUME_MOUNT_PATH"): sys.exit("Attach a Railway volume first, or your data will be lost on every deploy.")
        if not os.environ.get("ADMIN_PASSWORD"): sys.exit("Set the ADMIN_PASSWORD variable before the first start.")
    if first_start and not (PG and os.path.exists(DB)) and not valid_username(admin_username()):
        sys.exit(f"ADMIN_USERNAME must be {USERNAME_RULE}.")
    init()
    if not PG: migrate_sqlite()
    sync_admin_profile()
    sync_admin_password()
    port = int(os.environ.get("PORT", 8000))
    print(f"FitCore running on port {port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0" if HOSTED else "127.0.0.1", port), H).serve_forever()
