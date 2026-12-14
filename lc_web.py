"""AxionHost web panel for AVM (v1.0).

Runs inside the bot process (stdlib HTTP server in a thread, bridged to the bot's asyncio loop), so it shares the
bot's database, its node layer (local LXC and SSH nodes) and the Pterodactyl installer. No extra dependency.

Sign in:
  * Admin email + password, set in ./install.sh (stored as a PBKDF2 hash, never plain text)
  * `.weblogin` in Discord: the bot DMs a one-time sign-in link (customers use this)
  * Discord OAuth (optional, needs discord_client_id and discord_client_secret in config.json)

Meant to sit behind a Cloudflare Tunnel: it listens on 127.0.0.1 only. ./install.sh tunnel sets that up.
CLI helper used by the installer:   python3 lc_web.py hash   (reads a password from stdin, prints the stored hash)
"""

import asyncio
import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")
SESSION_DAYS = 14
MAX_BODY = 64 * 1024
SNAP_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
OS_ICON = {"ubuntu": "ubuntu", "debian": "debian", "alma": "alma", "arch": "arch", "fedora": "fedora", "rocky": "rocky"}


# ----------------------------------------------------------------------------- pure helpers (unit tested)
def hash_password(password: str, iters: int = 200_000) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iters)
    return "pbkdf2$%d$%s$%s" % (iters, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt, want = (stored or "").split("$")
        if scheme != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(want))
    except Exception:
        return False


def password_problem(pw: str) -> Optional[str]:
    if len(pw) < 10:
        return "Use at least 10 characters."
    if len(pw) > 128:
        return "That password is too long."
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        return "Mix upper and lower case letters and at least one digit."
    return None


def sign(secret: str, data: Dict[str, Any]) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode().rstrip("=")
    mac = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{mac}"


def unsign(secret: str, token: str) -> Optional[Dict[str, Any]]:
    try:
        raw, mac = token.rsplit(".", 1)
        want = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, want):
            return None
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def first_int(text: Any, default: int = 0) -> int:
    mt = re.search(r"\d+", str(text or ""))
    return int(mt.group()) if mt else default


def os_key(os_version: str) -> str:
    v = (os_version or "").lower()
    for k in OS_ICON:
        if k in v:
            return k
    return "ubuntu"


class Limiter:
    """Sliding window per key."""

    def __init__(self):
        self.hits: Dict[str, List[float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float) -> bool:
        now = time.time()
        with self.lock:
            lst = [t for t in self.hits.get(key, []) if now - t < window]
            if len(lst) >= limit:
                self.hits[key] = lst
                return False
            lst.append(now)
            self.hits[key] = lst
            if len(self.hits) > 5000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < window}
            return True


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ----------------------------------------------------------------------------- bot integration
def setup(m):
    cfg = lambda k, d="": m._cfg(k, d)  # noqa: E731
    if cfg("web_enable", "true").lower() in ("0", "false", "no", "off"):
        m.logger.info("Web panel disabled (web_enable=false)")
        return
    host = cfg("web_host", "127.0.0.1")
    port = m._to_int(cfg("web_port", "8088"), 8088)
    domain = cfg("web_domain").strip().lower()
    public_url = (cfg("web_url") or (f"https://{domain}" if domain else f"http://{m.YOUR_SERVER_IP or '127.0.0.1'}:{port}")).rstrip("/")
    secure_cookie = public_url.startswith("https://")
    brand = m.BOT_NAME
    limiter = Limiter()
    magic: Dict[str, Tuple[str, float]] = {}
    cpu_last: Dict[str, Tuple[float, float]] = {}
    up_cache: Dict[str, Tuple[float, str]] = {}
    magic_lock = threading.Lock()

    def secret() -> str:
        s = m.get_setting("web_secret")
        if not s:
            s = secrets.token_hex(32)
            m.set_setting("web_secret", s)
        return s

    def version() -> str:
        return str(m.get_setting("web_ver", "1"))

    # config.json is the source of truth for the admin account: the newest value wins at every start
    admin_email = cfg("web_admin_email").strip().lower()
    admin_hash = cfg("web_admin_hash").strip()
    if admin_email and admin_hash:
        if m.get_setting("web_admin_email") != admin_email or m.get_setting("web_admin_hash_cfg") != admin_hash:
            m.set_setting("web_admin_email", admin_email)
            m.set_setting("web_admin_hash", admin_hash)
            m.set_setting("web_admin_hash_cfg", admin_hash)

    def db():
        conn = m.get_db()
        conn.execute("CREATE TABLE IF NOT EXISTS web_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, who TEXT, action TEXT, target TEXT, detail TEXT)")
        return conn

    def audit(who: str, action: str, target: str = "", detail: str = ""):
        try:
            conn = db()
            conn.execute("INSERT INTO web_audit (at, who, action, target, detail) VALUES (?, ?, ?, ?, ?)",
                         (datetime.now().isoformat(timespec="seconds"), who, action, target, detail[:300]))
            conn.commit()
            conn.close()
        except Exception:
            m.logger.exception("web audit failed")

    def call(coro, timeout: float = 60):
        try:
            loop = m.bot.loop
        except Exception:
            coro.close()
            raise ApiError(503, "The bot is still starting. Try again in a few seconds.")
        try:
            return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)
        except asyncio.TimeoutError:
            raise ApiError(504, "That took too long. The node may be busy.")
        except ApiError:
            raise
        except TimeoutError:
            raise ApiError(504, "That took too long. The node may be busy.")

    # ------------------------------------------------------------------ data access
    def find(name: str) -> Tuple[str, Dict[str, Any]]:
        for owner, lst in list(m.vps_data.items()):
            for v in lst:
                if v.get("container_name") == name:
                    return owner, v
        raise ApiError(404, "Server not found.")

    def can_view(uid: str, owner: str, v: Dict[str, Any]) -> bool:
        return m.is_staff(uid) or uid == owner or uid in [str(x) for x in v.get("shared_with", [])]

    def can_own(uid: str, owner: str) -> bool:
        return m.is_staff(uid) or uid == owner

    def access(uid: str, name: str, owner_only: bool = False) -> Tuple[str, Dict[str, Any]]:
        if not NAME_RE.match(name or ""):
            raise ApiError(404, "Server not found.")
        owner, v = find(name)
        ok = can_own(uid, owner) if owner_only else can_view(uid, owner, v)
        if not ok:
            raise ApiError(404, "Server not found.")     # do not reveal that it exists
        return owner, v

    def not_suspended(uid: str, v: Dict[str, Any]):
        if v.get("suspended") and not m.is_staff(uid):
            raise ApiError(403, "This server is suspended" + (f": {v.get('suspended_reason')}" if v.get("suspended_reason") else "."))

    def ssh_port(name: str) -> Optional[int]:
        conn = db()
        row = conn.execute("SELECT host_port FROM port_forwards WHERE vps_container=? AND vps_port=22 ORDER BY id LIMIT 1", (name,)).fetchone()
        conn.close()
        return int(row[0]) if row else None

    def forwards(name: str) -> List[Dict[str, Any]]:
        conn = db()
        rows = conn.execute("SELECT id, vps_port, host_port, created_at FROM port_forwards WHERE vps_container=? ORDER BY id", (name,)).fetchall()
        conn.close()
        ext = getattr(m, "external_address", None)
        return [{"id": r[0], "vps_port": r[1], "host_port": r[2], "created": r[3],
                 "address": ext(r[2]) if ext else ""} for r in rows]

    def base_view(uid: str, owner: str, v: Dict[str, Any]) -> Dict[str, Any]:
        name = v["container_name"]
        node = v.get("node") or "local"
        out = {
            "id": name, "name": name, "os": os_key(v.get("os_version", "")), "os_version": v.get("os_version", ""),
            "ip": m.YOUR_SERVER_IP or "", "port": ssh_port(name), "node": node, "plan": v.get("plan_name") or "Custom",
            "ram": first_int(v.get("ram"), 1), "cpu": first_int(v.get("cpu"), 1), "disk": first_int(v.get("storage"), 10),
            "status": (v.get("status") or "stopped"), "suspended": bool(v.get("suspended")),
            "suspended_reason": v.get("suspended_reason") or "", "created": v.get("created_at"),
            "mine": uid == owner, "shared": uid != owner and uid in [str(x) for x in v.get("shared_with", [])],
        }
        if m.is_staff(uid) and uid != owner:
            out["owner"] = owner
        return out

    async def live_state(name: str) -> Dict[str, Any]:
        st = await m.container_state(name)
        if not st:
            return {}
        res: Dict[str, Any] = {"status": str(st.get("status", "")).lower()}
        mem = (st.get("memory") or {}).get("usage")
        if mem is not None:
            res["ram_used"] = round(mem / 1024 ** 3, 2)
        root = ((st.get("disk") or {}).get("root") or {}).get("usage")
        if root is not None:
            res["disk_used"] = round(root / 1024 ** 3, 1)
        cpu = (st.get("cpu") or {}).get("usage")
        if cpu is not None:
            now = time.time()
            prev = cpu_last.get(name)
            cpu_last[name] = (now, cpu)
            if prev and now - prev[0] > 0.5 and cpu >= prev[1]:
                res["cpu_pct"] = round(min(100.0, (cpu - prev[1]) / 1e9 / (now - prev[0]) * 100), 1)
        return res

    def apply_live(view: Dict[str, Any], live: Dict[str, Any]):
        if live.get("status"):
            view["status"] = "running" if live["status"] == "running" else "stopped"
        view["cpuNow"] = live.get("cpu_pct", 0)
        view["ramNow"] = live.get("ram_used", 0)
        view["diskNow"] = live.get("disk_used", 0)

    def jbody(h) -> Dict[str, Any]:
        n = int(h.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ApiError(413, "Request too large.")
        if not n:
            return {}
        try:
            data = json.loads(h.rfile.read(n) or b"{}")
        except ValueError:
            raise ApiError(400, "Invalid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Invalid JSON.")
        return data

    # ------------------------------------------------------------------ session
    def issue_session(uid: str, via: str, name: str = "", avatar: str = "") -> str:
        return sign(secret(), {"u": uid, "via": via, "n": name, "a": avatar, "v": version(), "e": int(time.time()) + SESSION_DAYS * 86400})

    def session_of(h) -> Optional[Dict[str, Any]]:
        jar = h.headers.get("Cookie", "")
        tok = None
        for part in jar.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "lc_s":
                tok = v
        if not tok:
            return None
        data = unsign(secret(), tok)
        if not data or data.get("e", 0) < time.time() or data.get("v") != version():
            return None
        return data

    def cookie(token: str, max_age: int) -> str:
        return f"lc_s={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}" + ("; Secure" if secure_cookie else "")

    # ------------------------------------------------------------------ endpoints
    def api_me(uid, sess, h, body):
        return {"id": uid, "name": sess.get("n") or ("Admin" if sess.get("via") == "password" else uid), "avatar": sess.get("a", ""),
                "admin": m.is_staff(uid), "brand": brand, "via": sess.get("via"), "version": VERSION,
                "steps": list(m.ptero.STEPS) if hasattr(m, "ptero") else [], "max_snaps": max_snaps(), "max_forwards": max_forwards(), "ptero": hasattr(m, "ptero")}

    def max_snaps() -> int:
        return max(1, m._to_int(m.get_setting("web_max_snaps", "3"), 3))

    def max_forwards() -> int:
        return max(1, m._to_int(m.get_setting("web_max_forwards", "8"), 8))

    def servers_for(uid: str, everything: bool = False) -> List[Tuple[str, Dict[str, Any]]]:
        out = []
        for owner, lst in list(m.vps_data.items()):
            for v in lst:
                if (everything and m.is_staff(uid)) or can_view(uid, owner, v):
                    out.append((owner, v))
        return out

    def api_servers(uid, sess, h, body):
        items = servers_for(uid, everything=False)
        views = [base_view(uid, o, v) for o, v in items]

        async def gather():
            return await asyncio.gather(*[asyncio.wait_for(live_state(x["id"]), 8) for x in views], return_exceptions=True)
        lives = call(gather(), 30) if views else []
        for vw, lv in zip(views, lives):
            apply_live(vw, lv if isinstance(lv, dict) else {})
            if hasattr(m, "ptero"):
                rec = m.ptero.record(vw["id"])
                if rec:
                    vw["app"] = {"state": "active" if rec.get("status") == "done" else "installing", "url": rec.get("url")}
        return {"servers": views}

    def api_server(uid, sess, h, body, name):
        owner, v = access(uid, name)
        vw = base_view(uid, owner, v)
        apply_live(vw, call(live_state(name), 15))
        if vw["status"] == "running":
            hit = up_cache.get(name)
            if not hit or time.time() - hit[0] > 60:       # `uptime` runs a command inside the server, so poll it once a minute
                try:
                    hit = (time.time(), (call(m.get_container_uptime(name), 12) or "")[:40])
                except ApiError:
                    hit = (time.time(), "")
                up_cache[name] = hit
            vw["up"] = hit[1]
        return {"server": vw}

    def api_power(uid, sess, h, body, name):
        owner, v = access(uid, name)
        not_suspended(uid, v)
        action = str(body.get("action", ""))
        if action not in ("start", "stop", "restart", "kill"):
            raise ApiError(400, "Unknown action.")
        cmd = {"start": f"lxc start {name}", "stop": f"lxc stop {name}", "restart": f"lxc restart {name}", "kill": f"lxc stop {name} --force"}[action]
        try:
            call(m.execute_lxc(cmd, timeout=150), 160)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"The node said: {str(exc)[:200]}")
        v["status"] = "stopped" if action in ("stop", "kill") else "running"
        try:
            m.save_vps_data()
        except Exception:
            m.logger.exception("save_vps_data failed after web power action")
        audit(uid, "power:" + action, name)
        return {"ok": True, "status": v["status"]}

    def api_exec(uid, sess, h, body, name):
        owner, v = access(uid, name)
        not_suspended(uid, v)
        cmd = str(body.get("cmd", "")).strip()
        if not cmd or len(cmd) > 2000 or "\x00" in cmd:
            raise ApiError(400, "Type a command (up to 2000 characters).")
        if not limiter.allow("exec:" + uid, 40, 60):
            raise ApiError(429, "Slow down a little.")
        try:
            rc, out, err = call(m.run_lxc_exec(name, ["bash", "-lc", cmd], timeout=30), 40)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"Could not run that: {str(exc)[:200]}")
        text = (out + (("\n" + err) if err.strip() else ""))
        audit(uid, "exec", name, cmd[:200])
        return {"rc": rc, "out": text[-16000:]}

    def api_password(uid, sess, h, body, name):
        owner, v = access(uid, name, owner_only=True)
        not_suspended(uid, v)
        pw = str(body.get("password", ""))
        if not 8 <= len(pw) <= 64 or not pw.isprintable() or "\n" in pw:
            raise ApiError(400, "Use 8 to 64 printable characters.")
        b64 = base64.b64encode(pw.encode()).decode()
        try:
            rc, out, err = call(m.run_lxc_exec(name, ["bash", "-c", f"echo \"root:$(echo {b64} | base64 -d)\" | chpasswd"], timeout=25), 35)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"Could not change it: {str(exc)[:200]}")
        if rc != 0:
            raise ApiError(502, "The server refused the change: " + (err or out)[-160:])
        audit(uid, "root-password", name)
        return {"ok": True}

    def snapshots_of(name: str) -> List[Dict[str, Any]]:
        try:
            raw = call(m.execute_lxc(f"lxc query /1.0/instances/{name}/snapshots?recursion=1", timeout=30), 40)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(501, f"Snapshots are not available on this node: {str(exc)[:160]}")
        try:
            items = json.loads(raw) if isinstance(raw, str) and raw else []
        except ValueError:
            items = []
        out = []
        for it in items:
            nm = str(it.get("name", "")).split("/")[-1]
            out.append({"name": nm, "created": it.get("created_at", "")})
        return sorted(out, key=lambda x: x["created"], reverse=True)

    def api_snaps(uid, sess, h, body, name):
        owner, v = access(uid, name)
        return {"snapshots": snapshots_of(name), "max": max_snaps()}

    def api_snap_create(uid, sess, h, body, name):
        owner, v = access(uid, name, owner_only=True)
        not_suspended(uid, v)
        snap = str(body.get("name") or "").strip().lower() or "snap-" + datetime.now().strftime("%Y%m%d-%H%M%S")
        if not SNAP_RE.match(snap):
            raise ApiError(400, "Snapshot names use lowercase letters, digits and dashes.")
        cur = snapshots_of(name)
        if len(cur) >= max_snaps() and not m.is_staff(uid):
            raise ApiError(409, f"You can keep {max_snaps()} snapshots. Delete one first.")
        if any(c["name"] == snap for c in cur):
            raise ApiError(409, "A snapshot with that name already exists.")
        try:
            call(m.execute_lxc(f"lxc snapshot {name} {snap}", timeout=180), 190)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"Snapshot failed: {str(exc)[:200]}")
        audit(uid, "snapshot", name, snap)
        return {"ok": True, "name": snap}

    def api_snap_restore(uid, sess, h, body, name, snap):
        owner, v = access(uid, name, owner_only=True)
        not_suspended(uid, v)
        if not SNAP_RE.match(snap):
            raise ApiError(404, "Snapshot not found.")
        if not any(c["name"] == snap for c in snapshots_of(name)):
            raise ApiError(404, "Snapshot not found.")
        try:
            call(m.execute_lxc(f"lxc restore {name} {snap}", timeout=240), 250)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"Restore failed: {str(exc)[:200]}")
        audit(uid, "snapshot-restore", name, snap)
        return {"ok": True}

    def api_snap_delete(uid, sess, h, body, name, snap):
        owner, v = access(uid, name, owner_only=True)
        if not SNAP_RE.match(snap):
            raise ApiError(404, "Snapshot not found.")
        try:
            call(m.execute_lxc(f"lxc delete {name}/{snap}", timeout=120), 130)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, f"Delete failed: {str(exc)[:200]}")
        audit(uid, "snapshot-delete", name, snap)
        return {"ok": True}

    def api_forwards(uid, sess, h, body, name):
        access(uid, name)
        return {"forwards": forwards(name), "ip": m.YOUR_SERVER_IP or "", "max": max_forwards()}

    def api_forward_add(uid, sess, h, body, name):
        owner, v = access(uid, name, owner_only=True)
        not_suspended(uid, v)
        port_ = first_int(body.get("port"), 0)
        if not 1 <= port_ <= 65535:
            raise ApiError(400, "Port must be between 1 and 65535.")
        if len(forwards(name)) >= max_forwards() and not m.is_staff(uid):
            raise ApiError(409, f"Limit reached ({max_forwards()} forwards).")
        host_port = call(m.create_port_forward(owner, name, port_), 60)
        if not host_port:
            raise ApiError(502, "Could not open that port. No free port, or the node refused.")
        audit(uid, "forward-add", name, f"{port_}->{host_port}")
        return {"ok": True, "host_port": host_port}

    def api_forward_delete(uid, sess, h, body, name, fid):
        owner, v = access(uid, name, owner_only=True)
        rows = [f for f in forwards(name) if str(f["id"]) == fid]
        if not rows:
            raise ApiError(404, "Forward not found.")
        if rows[0]["vps_port"] == 22:
            raise ApiError(409, "The SSH forward cannot be removed here.")
        ok, _ = call(m.remove_port_forward(int(fid), m.is_staff(uid)), 60)
        if not ok:
            raise ApiError(502, "Could not remove that forward.")
        audit(uid, "forward-delete", name, fid)
        return {"ok": True}

    # ---- Pterodactyl
    def need_ptero():
        if not hasattr(m, "ptero"):
            raise ApiError(501, "The Pterodactyl installer is not loaded on this bot.")
        return m.ptero

    def app_state(name: str, check: bool = False) -> Dict[str, Any]:
        p = need_ptero()
        rec = p.record(name)
        total = len(p.STEPS)
        res: Dict[str, Any] = {"state": "none", "step": 0, "total": total, "steps": list(p.STEPS)}
        if check:
            try:
                ok, msg = call(p.preflight(name), 60)
                res["ready"], res["ready_msg"] = bool(ok), ("" if ok else msg)
            except ApiError as exc:
                res["ready"], res["ready_msg"] = False, exc.message
        if not rec:
            return res
        st = call(p.read_state(name), 30)
        kind = st.get("kind")
        res.update({"mode": rec.get("mode"), "url": rec.get("url"), "wings": bool(rec.get("wings")), "ip": rec.get("ip")})
        if kind == "unreachable":
            res["state"] = "unreachable"
        elif kind == "run":
            res.update(state="installing", step=st["idx"], total=st.get("total", total), name=st.get("name"))
        elif kind == "fail":
            log = call(p.read_log(name, 14), 30)
            res.update(state="failed", step=st["idx"], error=p.redact(st.get("msg", ""), []), log=p.redact(log, [])[-900:])
        elif kind == "done":
            if rec.get("status") != "done":
                p.mark(name, "done")
            res.update(state="active", step=total)
        else:
            res.update(state="installing", step=0)
        return res

    def api_app(uid, sess, h, body, name):
        access(uid, name, owner_only=True)
        return {"app": app_state(name, check=True if h.path.endswith("check=1") else False)}

    def api_app_install(uid, sess, h, body, name):
        owner, v = access(uid, name, owner_only=True)
        not_suspended(uid, v)
        p = need_ptero()
        if not limiter.allow("ptero:" + uid, 6, 3600):
            raise ApiError(429, "Too many install attempts. Try again later.")
        if p.busy(name) or app_state(name)["state"] == "installing":
            raise ApiError(409, "An install is already running on this server.")
        answers, problem = p.validate_answers(str(body.get("email", "")), str(body.get("user", "")), str(body.get("password", "")),
                                               str(body.get("tz", "")), "yes" if body.get("wings", True) else "no")
        if problem:
            raise ApiError(400, problem)
        mode = body.get("mode") if body.get("mode") in ("cloudflare", "pinggy") else "default"
        cf = None
        if mode == "cloudflare":
            tok = p.parse_cf_token(str(body.get("cf_token", "")))
            if not tok:
                raise ApiError(400, "That is not a Cloudflare tunnel token. It is the long text starting with eyJ.")
            doms, problem = p.parse_domains(str(body.get("panel_fqdn", "")), str(body.get("wings_fqdn", "")))
            if problem:
                raise ApiError(400, problem)
            cf = {"cf_token": tok, "panel_domain": doms[0], "wings_domain": doms[1]}
        ok, info = call(p.preflight(name), 60)
        if not ok:
            raise ApiError(400, info)
        try:
            plan = call(p.prepare_plan(owner, name, answers, mode, cf), 280)
            call(p.start_install(name, owner, uid, answers, plan, None), 120)
        except ApiError:
            raise
        except Exception as exc:
            m.logger.exception("web ptero start failed")
            raise ApiError(502, str(exc)[:240])
        audit(uid, "ptero-install", name, mode)
        return {"ok": True, "generated_password": answers["password"] if answers.get("generated") else None, "app": app_state(name)}

    def api_app_retry(uid, sess, h, body, name):
        access(uid, name, owner_only=True)
        p = need_ptero()
        if p.busy(name):
            raise ApiError(409, "Already running.")
        try:
            call(p.launch(name), 60)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, str(exc)[:240])
        audit(uid, "ptero-retry", name)
        return {"ok": True, "app": app_state(name)}

    def api_app_creds(uid, sess, h, body, name):
        access(uid, name, owner_only=True)
        c = call(need_ptero().read_creds(name), 30)
        if not c:
            raise ApiError(404, "No login saved yet. The install may still be running.")
        audit(uid, "ptero-creds", name)
        return {"creds": {k: c.get(k) for k in ("url", "email", "username", "password", "mode", "wings_domain", "wings", "node")}}

    # ---- admin
    def need_admin(uid: str):
        if not m.is_staff(uid):
            raise ApiError(403, "Admins only.")

    def api_admin_overview(uid, sess, h, body):
        need_admin(uid)
        allv = servers_for(uid, everything=True)
        run = sum(1 for _, v in allv if v.get("status") == "running")
        sus = sum(1 for _, v in allv if v.get("suspended"))
        users = len({o for o, _ in allv})
        nodes = m.lc_nodes_info() if hasattr(m, "lc_nodes_info") else []
        try:
            mining = m.count_mining_events(24)
        except Exception:
            mining = 0
        conn = db()
        pending = conn.execute("SELECT COUNT(*) FROM web_audit WHERE at >= ?", (datetime.now().strftime("%Y-%m-%dT00:00:00"),)).fetchone()[0]
        conn.close()
        return {"servers": len(allv), "running": run, "suspended": sus, "users": users, "nodes": nodes, "mining24": mining, "actions_today": pending}

    def api_admin_servers(uid, sess, h, body):
        need_admin(uid)
        q = (urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("q", [""])[0] or "").lower()
        out = []
        for o, v in servers_for(uid, everything=True):
            vw = base_view(uid, o, v)
            vw["owner"] = o
            if q and q not in vw["name"].lower() and q not in o:
                continue
            out.append(vw)
        return {"servers": out[:300]}

    def api_admin_suspend(uid, sess, h, body, name):
        need_admin(uid)
        owner, v = find(name)
        reason = (str(body.get("reason", "")).strip() or "No reason given")[:200]
        try:
            call(m.execute_lxc(f"lxc stop {name} --force", timeout=120), 130)
        except Exception:
            pass
        v["status"], v["suspended"], v["suspended_reason"] = "stopped", True, reason
        v.setdefault("suspension_history", []).append({"time": datetime.now().isoformat(), "reason": reason, "by": "web:" + uid})
        m.save_vps_data()
        m.log_suspension(name, owner, "suspend", reason, uid)
        audit(uid, "suspend", name, reason)
        return {"ok": True}

    def api_admin_unsuspend(uid, sess, h, body, name):
        need_admin(uid)
        owner, v = find(name)
        v["suspended"], v["suspended_reason"] = False, ""
        m.save_vps_data()
        m.log_suspension(name, owner, "unsuspend", "", uid)
        try:
            call(m.execute_lxc(f"lxc start {name}", timeout=150), 160)
            v["status"] = "running"
            m.save_vps_data()
        except Exception:
            pass
        audit(uid, "unsuspend", name)
        return {"ok": True}

    def api_admin_users(uid, sess, h, body):
        need_admin(uid)
        conn = db()
        stats = {r[0]: r for r in conn.execute("SELECT user_id, invites, boosts, credits FROM user_stats").fetchall()}
        banned = {r[0]: r[1] for r in conn.execute("SELECT user_id, reason FROM blacklist").fetchall()}
        strikes = {r[0]: r[1] for r in conn.execute("SELECT user_id, count FROM strikes").fetchall()}
        conn.close()
        out = []
        for o, lst in sorted(m.vps_data.items(), key=lambda kv: -len(kv[1])):
            s = stats.get(o)
            out.append({"id": o, "servers": len(lst), "running": sum(1 for v in lst if v.get("status") == "running"),
                        "invites": s[1] if s else 0, "boosts": s[2] if s else 0, "credits": s[3] if s else 0,
                        "strikes": strikes.get(o, 0), "banned": o in banned, "ban_reason": banned.get(o, "")})
        return {"users": out[:500]}

    def api_admin_mining(uid, sess, h, body):
        need_admin(uid)
        conn = db()
        rows = conn.execute("SELECT container_name, user_id, severity, evidence, action, created_at FROM mining_events ORDER BY id DESC LIMIT 60").fetchall()
        conn.close()
        return {"events": [{"server": r[0], "user": r[1], "severity": r[2], "evidence": (r[3] or "")[:300], "action": r[4], "at": r[5]} for r in rows]}

    def api_admin_audit(uid, sess, h, body):
        need_admin(uid)
        conn = db()
        rows = conn.execute("SELECT at, who, action, target, detail FROM web_audit ORDER BY id DESC LIMIT 100").fetchall()
        conn.close()
        return {"audit": [{"at": r[0], "who": r[1], "action": r[2], "target": r[3], "detail": r[4]} for r in rows]}

    def api_admin_limits(uid, sess, h, body):
        need_admin(uid)
        for key, lo, hi in (("web_max_snaps", 1, 20), ("web_max_forwards", 1, 50)):
            if key in body:
                n = first_int(body[key], -1)
                if not lo <= n <= hi:
                    raise ApiError(400, f"{key} must be {lo} to {hi}.")
                m.set_setting(key, str(n))
        audit(uid, "limits", "", json.dumps({k: body[k] for k in body if k.startswith("web_")})[:200])
        return {"max_snaps": max_snaps(), "max_forwards": max_forwards()}

    def api_admin_password(uid, sess, h, body):
        need_admin(uid)
        if sess.get("via") != "password":
            raise ApiError(403, "Sign in with the admin email and password to change it.")
        if not check_password(str(body.get("current", "")), m.get_setting("web_admin_hash", "")):
            raise ApiError(403, "Current password is wrong.")
        new = str(body.get("new", ""))
        problem = password_problem(new)
        if problem:
            raise ApiError(400, problem)
        m.set_setting("web_admin_hash", hash_password(new))
        m.set_setting("web_ver", str(int(version()) + 1))       # signs everyone out
        audit(uid, "admin-password")
        return {"ok": True, "relogin": True}

    def api_admin_signout_all(uid, sess, h, body):
        need_admin(uid)
        m.set_setting("web_ver", str(int(version()) + 1))
        audit(uid, "signout-all")
        return {"ok": True}

    # ------------------------------------------------------------------ router
    ROUTES: List[Tuple[str, "re.Pattern", Any, bool]] = []

    def route(method: str, pattern: str, fn, admin: bool = False):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn, admin))

    S = r"([A-Za-z0-9][A-Za-z0-9_.-]{0,62})"
    # ---------- remote access: SSH over Pinggy, SSHX, extra Pinggy tunnels ----------
    # These can take 30-90 s (installing OpenSSH, waiting for Pinggy), and Cloudflare cuts requests at 100 s,
    # so each action runs as a background job on the bot loop and the page polls for the result.
    access_jobs: Dict[Tuple[str, str], Dict[str, Any]] = {}
    access_jobs_lock = threading.Lock()

    def job_clean():
        now = time.time()
        for k in [k for k, j in access_jobs.items() if now - j["ts"] > 900]:
            access_jobs.pop(k, None)

    def job_public(j):
        return {"state": j["state"], "result": j.get("result"), "error": j.get("error")}

    def start_job(uid: str, name: str, kind: str, factory):
        key = (name, kind)
        with access_jobs_lock:
            job_clean()
            cur = access_jobs.get(key)
            if cur and cur["state"] == "running":
                return job_public(cur)
            if not limiter.allow(f"access:{uid}", 12, 600):
                raise ApiError(429, "Too many connect attempts. Wait a few minutes.")
            job = {"state": "running", "ts": time.time(), "uid": uid}
            access_jobs[key] = job
        try:
            loop = m.bot.loop
        except Exception:
            job["state"], job["error"] = "error", "The bot is still starting. Try again in a few seconds."
            return job_public(job)

        async def runner():
            try:
                job["result"] = await asyncio.wait_for(factory(), 170)
                job["state"] = "done"
            except asyncio.TimeoutError:
                job["state"], job["error"] = "error", "That took too long. Try again."
            except Exception as exc:
                job["state"] = "error"
                job["error"] = re.sub(r"[`]+", "", str(exc))[:400] or "Something went wrong."
                if not isinstance(exc, getattr(m, "AccessError", ())) and not isinstance(exc, getattr(getattr(m, "pinggy", None), "TunnelError", ())):
                    m.logger.exception("web access job failed")
            job["ts"] = time.time()
        asyncio.run_coroutine_threadsafe(runner(), loop)
        return job_public(job)

    def get_job(uid: str, name: str, kind: str):
        with access_jobs_lock:
            j = access_jobs.get((name, kind))
            if not j or j["uid"] != uid:
                return {"state": "none"}
            return job_public(j)

    def api_access_start(uid, sess, h, body, name, kind):
        owner, v = access(uid, name)
        not_suspended(uid, v)
        c = v["container_name"]
        if kind == "ssh":
            fac = lambda: m.run_ssh_access(c)
        elif kind == "sshx":
            fac = lambda: m.run_sshx_access(c)
        else:
            raise ApiError(404, "Unknown access type.")
        audit(uid, "access-" + kind, name, "")
        return start_job(uid, name, kind, fac)

    def api_access_get(uid, sess, h, body, name, kind):
        access(uid, name)
        if kind not in ("ssh", "sshx"):
            raise ApiError(404, "Unknown access type.")
        return get_job(uid, name, kind)

    def need_pinggy():
        if not getattr(m, "pinggy", None):
            raise ApiError(503, "Pinggy tunnels are not available on this host.")
        return m.pinggy

    def api_tunnels(uid, sess, h, body, name):
        owner, v = access(uid, name)
        p = need_pinggy()
        if v.get("suspended") and not m.is_staff(uid):
            return {"tunnels": [], "token": bool(getattr(m, "PINGGY_TOKEN", "")), "running": False}
        running = call(m.get_container_status(v["container_name"]), 20) == "running"
        items = call(p.listing(v["container_name"]), 30) if running else []
        return {"tunnels": items, "token": bool(getattr(m, "PINGGY_TOKEN", "")), "running": running}

    def api_tunnel_add(uid, sess, h, body, name):
        owner, v = access(uid, name)
        not_suspended(uid, v)
        p = need_pinggy()
        try:
            port = int(body.get("port"))
        except (TypeError, ValueError):
            raise ApiError(400, "Enter a port number between 1 and 65535.")
        if not limiter.allow("tunnel:" + uid, 20, 600):
            raise ApiError(429, "Too many tunnel changes. Wait a few minutes.")
        try:
            call(p.start(v["container_name"], port), 150)
            found = call(p.wait_address(v["container_name"], port, 25), 40)
        except p.TunnelError as exc:
            raise ApiError(400, str(exc))
        audit(uid, "tunnel-add", name, str(port))
        return {"ok": True, "tunnel": found, "pending": found is None}

    def api_tunnel_delete(uid, sess, h, body, name, port):
        owner, v = access(uid, name)
        not_suspended(uid, v)
        p = need_pinggy()
        try:
            call(p.stop(v["container_name"], int(port)), 30)
        except p.TunnelError as exc:
            raise ApiError(400, str(exc))
        audit(uid, "tunnel-remove", name, port)
        return {"ok": True}

    route("GET", "/api/me", api_me)
    route("GET", "/api/servers", api_servers)
    route("GET", f"/api/servers/{S}", api_server)
    route("POST", f"/api/servers/{S}/power", api_power)
    route("POST", f"/api/servers/{S}/exec", api_exec)
    route("POST", f"/api/servers/{S}/password", api_password)
    route("GET", f"/api/servers/{S}/snapshots", api_snaps)
    route("POST", f"/api/servers/{S}/snapshots", api_snap_create)
    route("POST", f"/api/servers/{S}/snapshots/([a-z0-9-]+)/restore", api_snap_restore)
    route("DELETE", f"/api/servers/{S}/snapshots/([a-z0-9-]+)", api_snap_delete)
    route("GET", f"/api/servers/{S}/forwards", api_forwards)
    route("POST", f"/api/servers/{S}/forwards", api_forward_add)
    route("DELETE", f"/api/servers/{S}/forwards/([0-9]+)", api_forward_delete)
    route("POST", f"/api/servers/{S}/access/(ssh|sshx)", api_access_start)
    route("GET", f"/api/servers/{S}/access/(ssh|sshx)", api_access_get)
    route("GET", f"/api/servers/{S}/tunnels", api_tunnels)
    route("POST", f"/api/servers/{S}/tunnels", api_tunnel_add)
    route("DELETE", f"/api/servers/{S}/tunnels/([0-9]+)", api_tunnel_delete)
    route("GET", f"/api/servers/{S}/app", api_app)
    route("POST", f"/api/servers/{S}/app/install", api_app_install)
    route("POST", f"/api/servers/{S}/app/retry", api_app_retry)
    route("GET", f"/api/servers/{S}/app/creds", api_app_creds)
    route("GET", "/api/admin/overview", api_admin_overview, True)
    route("GET", "/api/admin/servers", api_admin_servers, True)
    route("POST", f"/api/admin/servers/{S}/suspend", api_admin_suspend, True)
    route("POST", f"/api/admin/servers/{S}/unsuspend", api_admin_unsuspend, True)
    route("GET", "/api/admin/users", api_admin_users, True)
    route("GET", "/api/admin/mining", api_admin_mining, True)
    route("GET", "/api/admin/audit", api_admin_audit, True)
    route("POST", "/api/admin/limits", api_admin_limits, True)
    route("POST", "/api/admin/password", api_admin_password, True)
    route("POST", "/api/admin/signout-all", api_admin_signout_all, True)

    def read_index() -> bytes:
        with open(os.path.join(WEB_DIR, "index.html"), "rb") as fh:
            return fh.read().replace(b"{{BRAND}}", brand.encode())

    MAGIC_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Sign in</title>
<body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b0d;color:#f4f4f5;font:16px system-ui"><form method=post action=/auth/magic style="text-align:center;padding:24px">
<h1 style="font-size:22px;margin:0 0 6px">%s</h1><p style="color:#a1a1aa;margin:0 0 20px">Continue to open your control panel.</p><input type=hidden name=t value="%s">
<button style="background:#ff7a1a;border:0;color:#111;font:600 16px system-ui;padding:13px 26px;border-radius:12px">Continue</button></form>"""

    class Handler(BaseHTTPRequestHandler):
        server_version = "AxionPanel"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            return

        def ip(self) -> str:
            # behind the Cloudflare tunnel the real client is in CF-Connecting-IP (only trusted from loopback)
            if self.client_address[0] in ("127.0.0.1", "::1"):
                return (self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or self.client_address[0])
            return self.client_address[0]

        def send(self, status: int, body: bytes, ctype: str, headers: Optional[Dict[str, str]] = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com data:; img-src 'self' data: https:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def json(self, status: int, data: Any, headers: Optional[Dict[str, str]] = None):
            self.send(status, json.dumps(data).encode(), "application/json", headers)

        def redirect(self, to: str, headers: Optional[Dict[str, str]] = None):
            self.send_response(302)
            self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()

        def handle_any(self, method: str):
            path = urllib.parse.urlparse(self.path).path
            try:
                if method == "GET" and path == "/":
                    return self.send(200, read_index(), "text/html; charset=utf-8")
                if method == "GET" and path == "/app.js":
                    with open(os.path.join(WEB_DIR, "app.js"), "rb") as fh:
                        return self.send(200, fh.read(), "application/javascript; charset=utf-8")
                if method == "GET" and path == "/healthz":
                    return self.json(200, {"ok": True, "version": VERSION})
                if method == "GET" and path == "/favicon.svg":
                    return self.send(200, b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#ff7a1a"/><path d="M9 8h4v12h10v4H9z" fill="#111"/></svg>', "image/svg+xml")
                if path == "/api/login" and method == "POST":
                    return self.login()
                if path == "/auth/magic":
                    return self.magic(method)
                if path == "/auth/discord" and method == "GET":
                    return self.oauth_start()
                if path == "/auth/discord/callback" and method == "GET":
                    return self.oauth_callback()
                if path == "/api/logout" and method == "POST":
                    self.need_csrf()
                    return self.json(200, {"ok": True}, {"Set-Cookie": cookie("", 0)})
                if path == "/api/config" and method == "GET":
                    return self.json(200, {"brand": brand, "oauth": bool(cfg("discord_client_id") and cfg("discord_client_secret")),
                                           "password_login": bool(m.get_setting("web_admin_hash")), "version": VERSION, "authed": session_of(self) is not None})
                if not path.startswith("/api/"):
                    return self.json(404, {"error": "Not found."})
                sess = session_of(self)
                if not sess:
                    return self.json(401, {"error": "Sign in first."})
                uid = str(sess["u"])
                if method != "GET":
                    self.need_csrf()
                for meth, rx, fn, admin in ROUTES:
                    mt = rx.match(path)
                    if meth == method and mt:
                        if admin:
                            need_admin(uid)
                        body = jbody(self) if method in ("POST", "PATCH", "PUT") else {}
                        if method == "DELETE" and int(self.headers.get("Content-Length") or 0):
                            self.rfile.read(int(self.headers.get("Content-Length")))
                        return self.json(200, fn(uid, sess, self, body, *mt.groups()))
                return self.json(404, {"error": "Not found."})
            except ApiError as exc:
                return self.json(exc.status, {"error": exc.message})
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception:
                m.logger.exception("web panel error on %s %s", method, path)
                try:
                    return self.json(500, {"error": "Something went wrong on the server. It was logged."})
                except Exception:
                    return

        def need_csrf(self):
            if self.headers.get("X-LC") != "1":
                raise ApiError(403, "Missing request header.")

        def do_GET(self):
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

        def do_DELETE(self):
            self.handle_any("DELETE")

        # ---- sign in
        def login(self):
            self.need_csrf()
            if not limiter.allow("login:" + self.ip(), 6, 300):
                raise ApiError(429, "Too many attempts. Wait a few minutes.")
            body = jbody(self)
            email, pw = str(body.get("email", "")).strip().lower(), str(body.get("password", ""))
            want_email, want_hash = m.get_setting("web_admin_email", ""), m.get_setting("web_admin_hash", "")
            good = bool(want_hash) and hmac.compare_digest(email.encode(), want_email.encode())
            good = check_password(pw, want_hash if want_hash else "x$1$AA==$AA==") and good
            if not good:
                audit("anon", "login-failed", self.ip(), email[:80])
                time.sleep(0.4)
                raise ApiError(401, "Email or password is wrong.")
            uid = str(m.MAIN_ADMIN_ID)
            audit(uid, "login", self.ip(), "password")
            return self.json(200, {"ok": True}, {"Set-Cookie": cookie(issue_session(uid, "password", "Admin"), SESSION_DAYS * 86400)})

        def magic(self, method: str):
            if method == "GET":
                t = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("t", [""])[0]
                safe = re.sub(r"[^A-Za-z0-9_-]", "", t)[:80]
                return self.send(200, (MAGIC_PAGE % (brand, safe)).encode(), "text/html; charset=utf-8")
            if not limiter.allow("magic:" + self.ip(), 10, 300):
                raise ApiError(429, "Too many attempts.")
            n = min(int(self.headers.get("Content-Length") or 0), 512)
            form = urllib.parse.parse_qs(self.rfile.read(n).decode(errors="ignore"))
            t = (form.get("t") or [""])[0]
            with magic_lock:
                rec = magic.pop(t, None)
            if not rec or rec[1] < time.time():
                return self.send(400, b"<body style='font:16px system-ui;background:#0b0b0d;color:#eee;padding:30px'>This link expired or was already used. Send <b>.weblogin</b> to the bot again.", "text/html; charset=utf-8")
            audit(rec[0], "login", self.ip(), "magic-link")
            self.redirect("/", {"Set-Cookie": cookie(issue_session(rec[0], "discord-link"), SESSION_DAYS * 86400)})

        def oauth_start(self):
            cid = cfg("discord_client_id")
            if not cid or not cfg("discord_client_secret"):
                return self.json(404, {"error": "Discord sign-in is not set up."})
            state = secrets.token_urlsafe(16)
            q = urllib.parse.urlencode({"client_id": cid, "redirect_uri": public_url + "/auth/discord/callback", "response_type": "code", "scope": "identify", "state": state, "prompt": "none"})
            self.redirect("https://discord.com/oauth2/authorize?" + q, {"Set-Cookie": f"lc_o={state}; Path=/; HttpOnly; SameSite=Lax; Max-Age=600" + ("; Secure" if secure_cookie else "")})

        def oauth_callback(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            code, state = (qs.get("code") or [""])[0], (qs.get("state") or [""])[0]
            jar = {k.strip(): v for k, _, v in (p.partition("=") for p in self.headers.get("Cookie", "").split(";"))}
            if not code or not state or not hmac.compare_digest(state, jar.get("lc_o", "")):
                raise ApiError(400, "Sign-in expired. Go back and try again.")
            try:
                c1 = http.client.HTTPSConnection("discord.com", timeout=15)
                c1.request("POST", "/api/v10/oauth2/token", urllib.parse.urlencode({"client_id": cfg("discord_client_id"), "client_secret": cfg("discord_client_secret"), "grant_type": "authorization_code", "code": code, "redirect_uri": public_url + "/auth/discord/callback"}),
                           {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "AxionPanel (avm, 1.0)"})
                tok = json.loads(c1.getresponse().read())
                c2 = http.client.HTTPSConnection("discord.com", timeout=15)
                c2.request("GET", "/api/v10/users/@me", headers={"Authorization": "Bearer " + tok["access_token"], "User-Agent": "AxionPanel (avm, 1.0)"})
                me = json.loads(c2.getresponse().read())
                uid = str(me["id"])
            except Exception:
                m.logger.exception("discord oauth failed")
                raise ApiError(502, "Discord did not answer. Try again.")
            avatar = f"https://cdn.discordapp.com/avatars/{uid}/{me['avatar']}.png?size=64" if me.get("avatar") else ""
            audit(uid, "login", self.ip(), "discord-oauth")
            self.redirect("/", {"Set-Cookie": cookie(issue_session(uid, "discord", me.get("global_name") or me.get("username", ""), avatar), SESSION_DAYS * 86400)})

    def make_link(uid: str) -> str:
        tok = secrets.token_urlsafe(24)
        with magic_lock:
            for k in [k for k, (_, e) in magic.items() if e < time.time()]:
                magic.pop(k, None)
            magic[tok] = (uid, time.time() + 300)
        return f"{public_url}/auth/magic?t={tok}"

    m.web_make_link = make_link

    # ------------------------------------------------------------------ Discord command: one-time link
    try:
        from discord.ext import commands as _cmds

        @m.bot.command(name="weblogin", aliases=["webpanel", "dashboard"])
        @_cmds.cooldown(1, 20, _cmds.BucketType.user)
        async def weblogin(ctx):
            """DM a one-time sign-in link to the web panel."""
            uid = str(ctx.author.id)
            if uid in m.vps_data and not m.vps_data[uid] and not m.is_staff(uid):
                return await ctx.send(embed=m.create_error_embed("No servers yet", "You do not have a server on the panel yet."))
            if not m.vps_data.get(uid) and not m.is_staff(uid) and not any(uid in [str(x) for x in v.get("shared_with", [])] for lst in m.vps_data.values() for v in lst):
                return await ctx.send(embed=m.create_error_embed("No servers yet", "You do not have a server on the panel yet."))
            link = make_link(uid)
            try:
                await ctx.author.send(embed=m.create_info_embed("Your sign-in link", f"{link}\n\nValid for 5 minutes, works once. Do not share it."))
                if ctx.guild:
                    await ctx.send(embed=m.create_info_embed("Check your DMs", "I sent you a private sign-in link."))
            except Exception:
                with magic_lock:
                    magic.pop(link.split("t=")[-1], None)
                await ctx.send(embed=m.create_error_embed("Could not DM you", "Open your DMs from this server (Privacy settings) and try again."))
    except Exception:
        m.logger.exception("could not register .weblogin")

    # ------------------------------------------------------------------ start
    try:
        srv = ThreadingHTTPServer((host, port), Handler)
        srv.daemon_threads = True
    except OSError as exc:
        m.logger.error("Web panel could not listen on %s:%s: %s", host, port, exc)
        return
    threading.Thread(target=srv.serve_forever, name="lc-web", daemon=True).start()
    m.web_server = srv
    m.logger.info("AxionHost web panel on http://%s:%s (public %s)", host, port, public_url)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hash":
        pw = sys.stdin.readline().rstrip("\n")
        problem = password_problem(pw)
        if problem:
            print(problem, file=sys.stderr)
            raise SystemExit(2)
        print(hash_password(pw))
    elif len(sys.argv) > 1 and sys.argv[1] == "check":
        pw = sys.stdin.readline().rstrip("\n")
        raise SystemExit(0 if password_problem(pw) is None else 2)
    else:
        print(__doc__)
