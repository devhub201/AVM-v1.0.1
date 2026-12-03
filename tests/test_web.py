"""End-to-end test of lc_web against a fake bot module (no Discord, no LXD needed).
Run:  python3 -m pytest -q tests/test_web.py
"""
import asyncio
import base64
import http.client
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lc_web  # noqa: E402

ADMIN = "1000"
USER = "2000"
OTHER = "3000"
PASSWORD = "StrongPass123"


def make_fake(tmp, cfg=None):
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    dbfile = os.path.join(tmp, "vps.db")

    def get_db():
        conn = sqlite3.connect(dbfile)
        return conn

    conn = get_db()
    conn.executescript("""
    CREATE TABLE port_forwards (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, vps_container TEXT, vps_port INTEGER, host_port INTEGER, created_at TEXT);
    CREATE TABLE user_stats (user_id TEXT PRIMARY KEY, invites INTEGER DEFAULT 0, boosts INTEGER DEFAULT 0, credits INTEGER DEFAULT 0);
    CREATE TABLE blacklist (user_id TEXT PRIMARY KEY, reason TEXT);
    CREATE TABLE strikes (user_id TEXT PRIMARY KEY, count INTEGER);
    CREATE TABLE mining_events (id INTEGER PRIMARY KEY AUTOINCREMENT, container_name TEXT, user_id TEXT, severity TEXT, evidence TEXT, action TEXT, created_at TEXT);
    INSERT INTO port_forwards (user_id, vps_container, vps_port, host_port, created_at) VALUES ('2000','free-1',22,41822,'x');
    INSERT INTO user_stats VALUES ('2000', 3, 1, 5);
    INSERT INTO mining_events (container_name, user_id, severity, evidence, action, created_at) VALUES ('free-1','2000','high','xmrig','stopped','2026-12-01');
    """)
    conn.commit()
    conn.close()

    settings = {}
    cmds, state = [], {"snaps": ["snap-a"], "next_port": 45000, "status": {"free-1": "running", "big-2": "stopped"}, "cpu": 0}
    m = types.SimpleNamespace()
    m.logger = __import__("logging").getLogger("t")
    m.BOT_NAME = "Legacy Cloud"
    m.YOUR_SERVER_IP = "103.21.44.18"
    m.MAIN_ADMIN_ID = ADMIN
    m.admin_data = {"admins": [ADMIN]}
    m.is_staff = lambda uid: str(uid) == ADMIN
    m._to_int = lambda v, d=0: int(v) if str(v).isdigit() else d
    base = {"web_port": "0", "web_host": "127.0.0.1", "web_admin_email": "boss@gmail.com", "web_admin_hash": lc_web.hash_password(PASSWORD, 1000)}
    base.update(cfg or {})
    m._cfg = lambda k, d="": base.get(k, d)
    m.get_setting = lambda k, d=None: settings.get(k, d)
    m.set_setting = lambda k, v: settings.__setitem__(k, v)
    m.get_db = get_db
    m.vps_data = {
        USER: [{"container_name": "free-1", "plan_name": "Free VPS", "ram": "2GB", "cpu": "2", "storage": "20GB", "os_version": "ubuntu:22.04",
                "status": "running", "suspended": False, "suspended_reason": "", "created_at": "2026-11-01", "shared_with": [OTHER], "suspension_history": []}],
        ADMIN: [{"container_name": "big-2", "plan_name": "VPS 8", "ram": "8GB", "cpu": "4", "storage": "80GB", "os_version": "debian:12",
                 "status": "stopped", "suspended": False, "suspended_reason": "", "created_at": "2026-11-02", "shared_with": [], "suspension_history": []}],
    }
    m.save_vps_data = lambda: state.setdefault("saves", []).append(1)
    m.log_suspension = lambda c, o, a, r, adm: state.setdefault("susp", []).append((c, a, r))
    m.count_mining_events = lambda h=24: 1
    m.bot = types.SimpleNamespace(loop=loop, command=lambda **kw: (lambda f: f))
    m.lc_nodes_info = lambda: [{"name": "local", "type": "lxc", "local": True, "up": True, "cpu": 12, "ram": 40, "disk": 22, "vps": 2, "error": "", "enabled": True}]

    async def container_state(name):
        state["cpu"] += 2_000_000_000
        return {"status": "Running" if state["status"].get(name) == "running" else "Stopped", "cpu": {"usage": state["cpu"]},
                "memory": {"usage": 512 * 1024 ** 2}, "disk": {"root": {"usage": 3 * 1024 ** 3}}}

    async def execute_lxc(cmd, timeout=120):
        cmds.append(cmd)
        if "/snapshots?recursion=1" in cmd:
            return json.dumps([{"name": f"free-1/{n}", "created_at": "2026-12-01T10:00:0%dZ" % i} for i, n in enumerate(state["snaps"])])
        mt = re.match(r"lxc snapshot (\S+) (\S+)", cmd)
        if mt:
            state["snaps"].append(mt.group(2))
        mt = re.match(r"lxc delete (\S+)/(\S+)", cmd)
        if mt and mt.group(2) in state["snaps"]:
            state["snaps"].remove(mt.group(2))
        mt = re.match(r"lxc (start|stop|restart) (\S+)", cmd)
        if mt:
            state["status"][mt.group(2)] = "stopped" if mt.group(1) == "stop" or "--force" in cmd else "running"
        if "FAILME" in cmd:
            raise Exception("boom")
        return True

    async def run_lxc_exec(c, argv, timeout=25):
        cmds.append(("exec", c, argv))
        if "sleepforever" in argv[-1]:
            raise asyncio.TimeoutError("exec timed out")
        return 0, "hello from " + c + "\n", ""

    async def get_uptime(name):
        return "3 days"

    async def create_port_forward(owner, c, port):
        state["next_port"] += 1
        conn = get_db()
        conn.execute("INSERT INTO port_forwards (user_id, vps_container, vps_port, host_port, created_at) VALUES (?,?,?,?,?)", (owner, c, port, state["next_port"], "now"))
        conn.commit()
        conn.close()
        return state["next_port"]

    async def remove_port_forward(fid, is_admin=False):
        conn = get_db()
        conn.execute("DELETE FROM port_forwards WHERE id=?", (fid,))
        conn.commit()
        conn.close()
        return True, USER

    m.container_state, m.execute_lxc, m.run_lxc_exec = container_state, execute_lxc, run_lxc_exec
    m.get_container_uptime, m.create_port_forward, m.remove_port_forward = get_uptime, create_port_forward, remove_port_forward

    # fake Pterodactyl installer
    ps = {"rec": {}, "st": "", "calls": []}

    async def preflight(c):
        return (True, "ubuntu-22.04") if c == "free-1" else (False, "`big-2` is stopped. Start it first.")

    async def prepare_plan(owner, c, answers, mode, cf=None):
        ps["calls"].append(("plan", mode, cf))
        return {"mode": mode, "ip": m.YOUR_SERVER_IP, "panel_url": "http://103.21.44.18:41900" if mode == "default" else ("http://abc.a.pinggy.link:1234" if mode == "pinggy" else "https://" + cf["panel_domain"]),
                "api_port": 8080, "sftp_port": 2022, "game_ports": []}

    async def start_install(c, owner, requester, answers, plan, channel):
        assert channel is None
        ps["calls"].append(("install", answers["email"], answers["wings"]))
        ps["rec"][c] = {"owner": owner, "mode": plan["mode"], "ip": plan["ip"], "url": plan["panel_url"], "wings": answers["wings"], "status": "running"}
        ps["st"] = "RUN|2|8|PHP and web server"

    async def read_state(c):
        return lc_ptero_parse(ps["st"])

    async def read_log(c, n=25):
        return "line1\nline2 secret-token-123"

    async def read_creds(c):
        return {"url": "http://x", "email": "a@b.co", "username": "admin", "password": "pw123", "mode": "default", "wings": True, "node": True} if ps["st"] == "DONE" else None

    async def launch(c):
        ps["st"] = "RUN|3|8|Database and cache"

    def lc_ptero_parse(line):
        import lc_ptero
        return lc_ptero.parse_state(line)

    import lc_ptero
    m.ptero = types.SimpleNamespace(
        STEPS=lc_ptero.STEPS, preflight=preflight, prepare_plan=prepare_plan, start_install=start_install, launch=launch,
        read_state=read_state, read_log=read_log, read_creds=read_creds, record=lambda c: ps["rec"].get(c, {}),
        mark=lambda c, s: ps["rec"].setdefault(c, {}).__setitem__("status", s), busy=lambda c: False,
        validate_answers=lc_ptero.validate_answers, parse_cf_token=lc_ptero.parse_cf_token, parse_domains=lc_ptero.parse_domains,
        redact=lambda t, s: t.replace("secret-token-123", "***"),
    )
    class AccessError(Exception):
        pass

    m.AccessError = AccessError
    m.PINGGY_TOKEN = ""
    m.PINGGY_HOSTS = ["free.pinggy.io", "a.pinggy.io"]
    m.PINGGY_USER = "tcp"
    m.parse_pinggy_log = lambda t: (lambda x: (x.group(1), int(x.group(2))) if x else None)(re.search(r"tcp://([\w.-]+):(\d+)", t))
    m.sh_install_missing = lambda names: "true"
    tun = {"live": {}, "scripts": []}
    state["tun"] = tun

    async def get_container_status(name):
        return state["status"].get(name, "stopped")

    async def cexec(container, script, timeout, what):
        tun["scripts"].append(script)
        if "pkill" not in script and script.startswith("D=/root/.lc_pinggy; P="):
            port = int(re.match(r"D=\S+ P=(\d+)|D=\S+; P=(\d+)", script.split("\n")[0]).group(0).split("P=")[1].strip(";"))
            if port in tun["live"]:
                return 0, "REUSE\n", ""
            tun["live"][port] = 40000 + port
            return 0, "STARTED\n", ""
        if "pkill" in script:
            port = int(re.search(r"P=(\d+)", script).group(1))
            tun["live"].pop(port, None)
            return 0, "STOPPED\n", ""
        if "##T" in script:
            return 0, "".join(f"##T {pt} 1\ntcp://abc.a.pinggy.link:{pub}\n" for pt, pub in sorted(tun["live"].items())), ""
        return 0, "", ""

    async def ensure_dns(container, host):
        return None

    m.get_container_status, m.cexec, m.ensure_dns = get_container_status, cexec, ensure_dns
    import lc_pinggy
    lc_pinggy.setup(m)
    acc = {"ssh_fail": False}
    state["acc"] = acc

    async def run_ssh_access(c):
        await asyncio.sleep(0.2)
        if acc["ssh_fail"]:
            raise AccessError("Pinggy did not return an address.")
        return {"host": "xyz.a.pinggy.link", "port": 43210, "password": "rootpw-1", "reused": False}

    async def run_sshx_access(c):
        return {"url": "https://sshx.io/s/abc#key", "reused": False}

    m.run_ssh_access, m.run_sshx_access = run_ssh_access, run_sshx_access
    m._ps, m._state, m._cmds = ps, state, cmds
    return m


class Client:
    n = 0

    def __init__(self, port, ip=None):
        Client.n += 1
        self.port, self.cookie = port, ""
        self.ip = ip or "198.51.100.%d" % (Client.n % 250 + 1)

    def req(self, method, path, body=None, csrf=True, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Cookie": self.cookie} if self.cookie else {}
        h["CF-Connecting-IP"] = self.ip
        if csrf:
            h["X-LC"] = "1"
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body)
            h["Content-Type"] = "application/json"
        c.request(method, path, data, h)
        r = c.getresponse()
        raw = r.read()
        sc = r.getheader("Set-Cookie")
        if sc and sc.startswith("lc_s="):
            self.cookie = sc.split(";")[0]
        try:
            return r.status, json.loads(raw), r
        except ValueError:
            return r.status, raw, r


@pytest.fixture(scope="module")
def env():
    tmp = tempfile.mkdtemp()
    cwd = os.getcwd()
    os.chdir(tmp)
    m = make_fake(tmp)
    lc_web.setup(m)
    port = m.web_server.server_address[1]
    yield m, port
    m.web_server.shutdown()
    os.chdir(cwd)


def login_admin(port):
    c = Client(port)
    s, j, _ = c.req("POST", "/api/login", {"email": "boss@gmail.com", "password": PASSWORD})
    assert s == 200, j
    return c


def login_link(m, port, uid):
    c = Client(port)
    link = m.web_make_link(uid)
    tok = link.split("t=")[1]
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("GET", "/auth/magic?t=" + tok)
    r = conn.getresponse()
    assert r.status == 200 and b"Continue" in r.read()          # GET never consumes the link (chat apps pre-fetch links)
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("POST", "/auth/magic", "t=" + tok, {"Content-Type": "application/x-www-form-urlencoded", "CF-Connecting-IP": c.ip})
    r = conn.getresponse()
    r.read()
    assert r.status == 302
    c.cookie = r.getheader("Set-Cookie").split(";")[0]
    return c, tok


def test_pure_helpers():
    h = lc_web.hash_password("abc", 1000)
    assert lc_web.check_password("abc", h) and not lc_web.check_password("abd", h) and not lc_web.check_password("abc", "junk")
    assert lc_web.password_problem("short") and lc_web.password_problem("alllowercase123") is not None and lc_web.password_problem(PASSWORD) is None
    t = lc_web.sign("k", {"a": 1})
    assert lc_web.unsign("k", t) == {"a": 1} and lc_web.unsign("x", t) is None and lc_web.unsign("k", t[:-2] + "00") is None
    assert lc_web.first_int("8GB") == 8 and lc_web.os_key("debian:12") == "debian" and lc_web.os_key("weird") == "ubuntu"
    lim = lc_web.Limiter()
    assert all(lim.allow("k", 3, 60) for _ in range(3)) and not lim.allow("k", 3, 60)


def test_open_endpoints_and_headers(env):
    m, port = env
    c = Client(port)
    s, j, r = c.req("GET", "/healthz")
    assert s == 200 and j["ok"]
    s, j, _ = c.req("GET", "/api/config")
    assert s == 200 and j["password_login"] is True and j["oauth"] is False
    s, raw, r = c.req("GET", "/")
    assert s == 200 and b"<html" in raw.lower() and "Content-Security-Policy" in dict(r.getheaders())
    s, j, _ = c.req("GET", "/api/servers")
    assert s == 401
    s, j, _ = c.req("GET", "/auth/discord")
    assert s == 404                                                    # OAuth not configured


def test_login_rules(env):
    m, port = env
    c = Client(port)
    s, j, _ = c.req("POST", "/api/login", {"email": "boss@gmail.com", "password": PASSWORD}, csrf=False)
    assert s == 403                                                    # CSRF header required
    s, j, _ = c.req("POST", "/api/login", {"email": "boss@gmail.com", "password": "wrong"})
    assert s == 401 and "wrong" in j["error"]
    s, j, _ = c.req("POST", "/api/login", {"email": "x@y.z", "password": PASSWORD})
    assert s == 401
    c = login_admin(port)
    s, j, _ = c.req("GET", "/api/me")
    assert j["admin"] and j["via"] == "password" and j["steps"]
    s, j, _ = c.req("POST", "/api/logout", {})
    assert s == 200
    # brute force lock
    d = Client(port, "203.0.113.9")
    codes = [d.req("POST", "/api/login", {"email": "a@a.aa", "password": "x"})[0] for _ in range(8)]
    assert 429 in codes


def test_magic_link_single_use_and_isolation(env):
    m, port = env
    c, tok = login_link(m, port, USER)
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("POST", "/auth/magic", "t=" + tok, {"Content-Type": "application/x-www-form-urlencoded"})
    r = conn.getresponse()
    r.read()
    assert r.status == 400                                             # already used
    s, j, _ = c.req("GET", "/api/me")
    assert s == 200 and not j["admin"]
    s, j, _ = c.req("GET", "/api/servers")
    assert [x["id"] for x in j["servers"]] == ["free-1"]
    s0 = j["servers"][0]
    assert s0["ram"] == 2 and s0["cpu"] == 2 and s0["disk"] == 20 and s0["port"] == 41822 and s0["os"] == "ubuntu" and s0["status"] == "running"
    s, j, _ = c.req("GET", "/api/servers/big-2")                        # somebody else's server
    assert s == 404
    s, j, _ = c.req("GET", "/api/admin/overview")
    assert s == 403
    s, j, _ = c.req("GET", "/api/servers/free-1")
    assert s == 200 and j["server"]["ramNow"] == 0.5 and j["server"]["up"] == "3 days"


def test_shared_user_can_see_and_power_but_not_own(env):
    m, port = env
    c, _ = login_link(m, port, OTHER)
    s, j, _ = c.req("GET", "/api/servers")
    assert [x["id"] for x in j["servers"]] == ["free-1"] and j["servers"][0]["shared"]
    s, j, _ = c.req("POST", "/api/servers/free-1/exec", {"cmd": "uptime"})
    assert s == 200
    s, j, _ = c.req("POST", "/api/servers/free-1/password", {"password": "abcdefgh12"})
    assert s == 404
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "mine"})
    assert s == 404
    s, j, _ = c.req("GET", "/api/servers/free-1/app")
    assert s == 404


def test_power_exec_password(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("POST", "/api/servers/free-1/power", {"action": "explode"})
    assert s == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/power", {"action": "stop"})
    assert s == 200 and j["status"] == "stopped"
    assert m.vps_data[USER][0]["status"] == "stopped" and m._state["saves"]
    s, j, _ = c.req("POST", "/api/servers/free-1/power", {"action": "start"})
    assert s == 200 and m.vps_data[USER][0]["status"] == "running"
    s, j, _ = c.req("POST", "/api/servers/free-1/exec", {"cmd": "echo hi"})
    assert s == 200 and "hello from free-1" in j["out"] and j["rc"] == 0
    assert ("exec", "free-1", ["bash", "-lc", "echo hi"]) in m._cmds
    s, j, _ = c.req("POST", "/api/servers/free-1/exec", {"cmd": ""})
    assert s == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/exec", {"cmd": "sleepforever"})
    assert s == 504 and "too long" in j["error"]
    s, j, _ = c.req("POST", "/api/servers/free-1/password", {"password": "short"})
    assert s == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/password", {"password": "Sup3r Secret 'pw' $x"})
    assert s == 200
    argv = [x for x in m._cmds if isinstance(x, tuple) and "chpasswd" in x[2][-1]][-1][2][-1]
    assert "Sup3r" not in argv and "'pw'" not in argv                 # never inlined, only base64
    s, j, _ = c.req("POST", "/api/servers/..%2f/power", {"action": "stop"})
    assert s in (404, 400)


def test_snapshots_limits(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("GET", "/api/servers/free-1/snapshots")
    assert j["snapshots"][0]["name"] == "snap-a" and j["max"] == 3
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "Bad Name!"})
    assert s == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "b"})
    assert s == 200
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "b"})
    assert s == 409
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "c"})
    assert s == 200
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots", {"name": "d"})
    assert s == 409 and "3" in j["error"]
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots/nope/restore", {})
    assert s == 404
    s, j, _ = c.req("POST", "/api/servers/free-1/snapshots/b/restore", {})
    assert s == 200 and "lxc restore free-1 b" in m._cmds
    s, j, _ = c.req("DELETE", "/api/servers/free-1/snapshots/b")
    assert s == 200
    s, j, _ = c.req("GET", "/api/servers/free-1/snapshots")
    assert [x["name"] for x in j["snapshots"]] == ["c", "snap-a"] or sorted(x["name"] for x in j["snapshots"]) == ["c", "snap-a"]


def test_port_forwards(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("POST", "/api/servers/free-1/forwards", {"port": 99999})
    assert s == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/forwards", {"port": 25565})
    assert s == 200 and j["host_port"] > 45000
    s, j, _ = c.req("GET", "/api/servers/free-1/forwards")
    ports = {f["vps_port"] for f in j["forwards"]}
    assert ports == {22, 25565} and j["ip"] == "103.21.44.18"
    fid = [f["id"] for f in j["forwards"] if f["vps_port"] == 25565][0]
    ssh = [f["id"] for f in j["forwards"] if f["vps_port"] == 22][0]
    s, j, _ = c.req("DELETE", f"/api/servers/free-1/forwards/{ssh}")
    assert s == 409
    s, j, _ = c.req("DELETE", f"/api/servers/free-1/forwards/{fid}")
    assert s == 200
    s, j, _ = c.req("DELETE", "/api/servers/free-1/forwards/99999")
    assert s == 404


def test_pterodactyl_flow(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("GET", "/api/servers/free-1/app?check=1")
    assert j["app"]["state"] == "none" and j["app"]["ready"] is True and len(j["app"]["steps"]) == 9
    bad = {"mode": "default", "email": "nope", "user": "admin", "password": "", "tz": "Asia/Kolkata", "wings": True}
    s, j, _ = c.req("POST", "/api/servers/free-1/app/install", bad)
    assert s == 400 and "email" in j["error"].lower()
    s, j, _ = c.req("POST", "/api/servers/free-1/app/install", dict(bad, email="a@b.co", mode="cloudflare", cf_token="notatoken", panel_fqdn="p.x.com", wings_fqdn="w.x.com"))
    assert s == 400 and "eyJ" in j["error"]
    good = dict(bad, email="a@b.co")
    s, j, _ = c.req("POST", "/api/servers/free-1/app/install", good)
    assert s == 200 and j["generated_password"] and j["app"]["state"] == "installing" and j["app"]["step"] == 2
    assert ("install", "a@b.co", True) in m._ps["calls"]
    m._ps["st"] = "FAIL|3|Database and cache|mysql did not start secret-token-123"
    s, j, _ = c.req("GET", "/api/servers/free-1/app")
    assert j["app"]["state"] == "failed" and "secret-token-123" not in j["app"]["log"]
    s, j, _ = c.req("POST", "/api/servers/free-1/app/retry", {})
    assert s == 200 and j["app"]["step"] == 3
    s, j, _ = c.req("GET", "/api/servers/free-1/app/creds")
    assert s == 404
    m._ps["st"] = "DONE"
    s, j, _ = c.req("GET", "/api/servers/free-1/app")
    assert j["app"]["state"] == "active" and m._ps["rec"]["free-1"]["status"] == "done"
    s, j, _ = c.req("GET", "/api/servers/free-1/app/creds")
    assert s == 200 and j["creds"]["password"] == "pw123"
    # the list shows the app badge, and a stopped server is refused up front
    s, j, _ = c.req("GET", "/api/servers")
    assert j["servers"][0]["app"]["state"] == "active"
    a, _ = login_link(m, port, ADMIN)
    s, j, _ = a.req("POST", "/api/servers/big-2/app/install", good)
    assert s == 400 and "stopped" in j["error"]


def test_pterodactyl_cloudflare_mode(env):
    m, port = env
    m._ps["rec"].pop("free-1", None)
    m._ps["st"] = ""
    c, _ = login_link(m, port, USER)
    tok = base64.urlsafe_b64encode(json.dumps({"a": "acct" * 8, "t": "tunnel" * 6, "s": "secret" * 7}).encode()).decode().rstrip("=")
    body = {"mode": "cloudflare", "email": "a@b.co", "user": "admin", "password": "Abcdef12345", "tz": "Asia/Kolkata", "wings": False,
            "cf_token": tok, "panel_fqdn": "panel.example.com", "wings_fqdn": "node.example.com"}
    s, j, _ = c.req("POST", "/api/servers/free-1/app/install", body)
    assert s == 200 and j["generated_password"] is None and j["app"]["mode"] == "cloudflare"
    kinds = [x for x in m._ps["calls"] if x[0] == "plan"][-1]
    assert kinds[1] == "cloudflare" and kinds[2]["panel_domain"] == "panel.example.com"


def wait_job(c, path):
    import time
    for _ in range(40):
        s, j, _ = c.req("GET", path)
        if j.get("state") != "running":
            return s, j
        time.sleep(0.15)
    raise AssertionError("job never finished")


def test_ssh_and_sshx_access(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("POST", "/api/servers/free-1/access/ssh", {})
    assert s == 200 and j["state"] == "running"
    s, j = wait_job(c, "/api/servers/free-1/access/ssh")
    assert j["state"] == "done" and j["result"]["port"] == 43210 and j["result"]["password"] == "rootpw-1"
    s, j, _ = c.req("POST", "/api/servers/free-1/access/sshx", {})
    s, j = wait_job(c, "/api/servers/free-1/access/sshx")
    assert j["state"] == "done" and j["result"]["url"].startswith("https://sshx.io/")
    m._state["acc"]["ssh_fail"] = True
    c.req("POST", "/api/servers/free-1/access/ssh", {})
    s, j = wait_job(c, "/api/servers/free-1/access/ssh")
    assert j["state"] == "error" and "Pinggy" in j["error"]
    # someone who cannot see the server learns nothing, and another user cannot read this user's result
    o, _ = login_link(m, port, "9999")
    assert o.req("POST", "/api/servers/free-1/access/ssh", {})[0] == 404
    assert o.req("GET", "/api/servers/free-1/access/sshx")[0] == 404
    t, _ = login_link(m, port, OTHER)      # shared user may connect, but never reads the owner's earlier credentials
    assert t.req("GET", "/api/servers/free-1/access/sshx")[1]["state"] == "none"
    # suspended servers are refused
    m.vps_data[USER][0]["suspended"] = True
    try:
        assert c.req("POST", "/api/servers/free-1/access/sshx", {})[0] == 403
    finally:
        m.vps_data[USER][0]["suspended"] = False


def test_pinggy_tunnels(env):
    m, port = env
    c, _ = login_link(m, port, USER)
    s, j, _ = c.req("GET", "/api/servers/free-1/tunnels")
    assert s == 200 and j["tunnels"] == [] and j["running"] is True
    assert c.req("POST", "/api/servers/free-1/tunnels", {"port": "abc"})[0] == 400
    assert c.req("POST", "/api/servers/free-1/tunnels", {"port": 70000})[0] == 400
    s, j, _ = c.req("POST", "/api/servers/free-1/tunnels", {"port": 22})
    assert s == 400 and "SSH" in j["error"]
    s, j, _ = c.req("POST", "/api/servers/free-1/tunnels", {"port": 25565})
    assert s == 200 and j["tunnel"]["host"] == "abc.a.pinggy.link" and j["tunnel"]["public_port"] == 65565
    s, j, _ = c.req("GET", "/api/servers/free-1/tunnels")
    assert [t["port"] for t in j["tunnels"]] == [25565]
    assert c.req("DELETE", "/api/servers/free-1/tunnels/25565")[0] == 200
    assert c.req("GET", "/api/servers/free-1/tunnels")[1]["tunnels"] == []
    # a stopped server cannot start a tunnel
    a, _ = login_link(m, port, ADMIN)
    s, j, _ = a.req("POST", "/api/servers/big-2/tunnels", {"port": 25565})
    assert s == 400 and "Start" in j["error"]


def test_pinggy_scripts_are_valid_shell():
    import lc_pinggy, subprocess
    for sc in (lc_pinggy.start_script(25565, ["free.pinggy.io", "a.pinggy.io"], "tcp"), lc_pinggy.stop_script(25565), lc_pinggy.LIST_SCRIPT):
        r = subprocess.run(["sh", "-n"], input=sc, text=True, capture_output=True)
        assert r.returncode == 0, r.stderr
    got = lc_pinggy.parse_listing("##T 80 1\ntcp://x.a.pinggy.link:1234\n\n##T 25565 0\nssh: connect failed\n", lambda t: ("x.a.pinggy.link", 1234) if "1234" in t else None)
    assert got[0]["port"] == 80 and got[0]["public_port"] == 1234 and got[1]["alive"] is False and "failed" in got[1]["error"]


def test_pterodactyl_pinggy_mode(env):
    m, port = env
    m._ps["rec"].pop("free-1", None)
    m._ps["st"] = ""
    c, _ = login_link(m, port, USER)
    body = {"mode": "pinggy", "email": "a@b.co", "user": "admin", "password": "Abcdef12345", "tz": "Asia/Kolkata", "wings": True}
    s, j, _ = c.req("POST", "/api/servers/free-1/app/install", body)
    assert s == 200
    assert [x for x in m._ps["calls"] if x[0] == "plan"][-1][1] == "pinggy"


def test_kernel_modules_setting(tmp_path):
    """The container start fails on a VPS when linux.kernel_modules lists modules (no modprobe). Setting controls it."""
    import ast, shutil, subprocess
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "avm_bot.py")).read()
    tree = ast.parse(src)
    keep = [n for n in tree.body if (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "LXC_DEFAULT_MODULES")
            or (isinstance(n, ast.FunctionDef) and n.name == "lxc_kernel_modules")]
    assert len(keep) == 2
    ns = {"re": re, "shutil": shutil, "subprocess": subprocess, "get_setting": lambda k, d=None: ns["cfg"].get(k, d), "cfg": {}, "file": {},
          "_cfg": lambda k, d="": ns["file"].get(k, d)}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "avm_bot", "exec"), ns)
    f = ns["lxc_kernel_modules"]
    ns["cfg"]["lxc_kernel_modules"] = "off"
    assert f() == ""
    ns["cfg"]["lxc_kernel_modules"] = "overlay, br_netfilter;rm -rf /"
    assert f() == "overlay,br_netfilter,rm", f()   # custom list keeps plain module names only
    ns["cfg"]["lxc_kernel_modules"] = "auto"
    ns["file"]["lxc_kernel_modules"] = "off"      # config.json (./install.sh set ...) wins
    assert f() == ""
    ns["file"].clear()
    ns["shutil"] = type("S", (), {"which": staticmethod(lambda n: None)})
    assert f() == "", "no modprobe means no module list"


def test_admin_features(env):
    m, port = env
    a = login_admin(port)
    s, j, _ = a.req("GET", "/api/admin/overview")
    assert j["servers"] == 2 and j["users"] == 2 and j["nodes"][0]["name"] == "local" and j["mining24"] == 1
    s, j, _ = a.req("GET", "/api/admin/servers?q=free")
    assert [x["id"] for x in j["servers"]] == ["free-1"] and j["servers"][0]["owner"] == USER
    s, j, _ = a.req("POST", "/api/admin/servers/free-1/suspend", {"reason": "mining"})
    assert s == 200 and m.vps_data[USER][0]["suspended"] and m._state["susp"][-1] == ("free-1", "suspend", "mining")
    u, _ = login_link(m, port, USER)
    s, j, _ = u.req("POST", "/api/servers/free-1/power", {"action": "start"})
    assert s == 403 and "mining" in j["error"]
    s, j, _ = u.req("GET", "/api/servers")
    assert j["servers"][0]["suspended"] is True
    s, j, _ = a.req("POST", "/api/admin/servers/free-1/unsuspend", {})
    assert s == 200 and not m.vps_data[USER][0]["suspended"]
    s, j, _ = a.req("GET", "/api/admin/users")
    row = [x for x in j["users"] if x["id"] == USER][0]
    assert row["servers"] == 1 and row["invites"] == 3 and row["credits"] == 5
    s, j, _ = a.req("GET", "/api/admin/mining")
    assert j["events"][0]["server"] == "free-1"
    s, j, _ = a.req("POST", "/api/admin/limits", {"web_max_snaps": 99})
    assert s == 400
    s, j, _ = a.req("POST", "/api/admin/limits", {"web_max_snaps": 5})
    assert s == 200 and j["max_snaps"] == 5
    s, j, _ = a.req("GET", "/api/admin/audit")
    acts = [x["action"] for x in j["audit"]]
    assert "suspend" in acts and "login" in acts


def test_admin_password_change_signs_everyone_out(env):
    m, port = env
    a = login_admin(port)
    s, j, _ = a.req("POST", "/api/admin/password", {"current": "bad", "new": "NewStrongPass9"})
    assert s == 403
    s, j, _ = a.req("POST", "/api/admin/password", {"current": PASSWORD, "new": "weak"})
    assert s == 400
    u, _ = login_link(m, port, USER)
    s, j, _ = a.req("POST", "/api/admin/password", {"current": PASSWORD, "new": "NewStrongPass9"})
    assert s == 200 and j["relogin"]
    assert a.req("GET", "/api/me")[0] == 401 and u.req("GET", "/api/me")[0] == 401
    d = Client(port)
    assert d.req("POST", "/api/login", {"email": "boss@gmail.com", "password": PASSWORD})[0] == 401
    assert d.req("POST", "/api/login", {"email": "boss@gmail.com", "password": "NewStrongPass9"})[0] == 200


def test_config_is_source_of_truth_at_start():
    tmp = tempfile.mkdtemp()
    os.chdir(tmp)
    m = make_fake(tmp)
    m.set_setting("web_admin_email", "old@x.com")
    m.set_setting("web_admin_hash", lc_web.hash_password("OldPassword1x", 1000))
    m.set_setting("web_admin_hash_cfg", "stale")
    lc_web.setup(m)
    try:
        assert m.get_setting("web_admin_email") == "boss@gmail.com"
        c = Client(m.web_server.server_address[1])
        assert c.req("POST", "/api/login", {"email": "boss@gmail.com", "password": PASSWORD})[0] == 200
    finally:
        m.web_server.shutdown()


def test_disabled_flag():
    tmp = tempfile.mkdtemp()
    os.chdir(tmp)
    m = make_fake(tmp, {"web_enable": "false"})
    lc_web.setup(m)
    assert not hasattr(m, "web_server")
