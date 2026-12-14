"""lc_playit against a fake playit.gg API (aiohttp). Run: python3 -m pytest -q tests/test_playit.py"""
import asyncio, json, os, sys, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from aiohttp import web
import lc_playit as pl


class Fake:
    def __init__(self):
        self.tunnels, self.deleted, self.fail_create = {}, [], None
        self.polls = 0

    async def handle(self, req):
        path = req.path
        body = await req.json()
        if path.startswith("/v1") or path == "/tunnels/delete":
            if req.headers.get("Authorization") != "Agent-Key SECRET":
                return web.json_response({"status": "error", "data": {"type": "auth", "data": "InvalidAgentKey"}})
        if path == "/claim/setup":
            self.polls += 1
            return web.json_response({"status": "success", "data": "UserAccepted" if self.polls > 1 else "WaitingForUser"})
        if path == "/claim/exchange":
            return web.json_response({"status": "success", "data": {"secret_key": "SECRET"}})
        if path == "/v1/agents/rundata":
            tl = [{"id": i, "name": t["name"], "display_address": f"{t['name']}.gl.joinmc.link", "agent_config": t["origin"]["data"]["config"]}
                  for i, t in self.tunnels.items()]
            return web.json_response({"status": "success", "data": {"agent_id": "agent-1", "tunnels": tl}})
        if path == "/v1/tunnels/create":
            if self.fail_create:
                return web.json_response({"status": "fail", "data": self.fail_create})
            tid = f"t{len(self.tunnels) + 1}"
            self.tunnels[tid] = body
            return web.json_response({"status": "success", "data": {"id": tid}})
        if path == "/tunnels/delete":
            self.deleted.append(body["tunnel_id"]); self.tunnels.pop(body["tunnel_id"], None)
            return web.json_response({"status": "success", "data": None})
        return web.json_response({"status": "error", "data": "nope"}, status=404)


def make_m():
    store = {}
    m = types.SimpleNamespace()
    m.YOUR_SERVER_IP = "1.2.3.4"
    m.PREFIX = "."
    m.logger = types.SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, exception=lambda *a, **k: None)
    m.get_setting = lambda k, d=None: store.get(k, d)
    m.set_setting = lambda k, v: store.__setitem__(k, v)
    m.MAIN_ADMIN_ID = "1"
    class Grp:
        def command(self, *a, **k): return lambda f: f
    class Bot:
        def group(self, *a, **k):
            def deco(f):
                g = Grp(); g.f = f; return g
            return deco
        def command(self, *a, **k): return lambda f: f
    m.bot = Bot()
    m.is_admin = lambda: (lambda f: f)
    m.is_main_admin = lambda: (lambda f: f)
    calls = {"removed": []}
    async def create_port_forward(uid, c, port): return 40000 + port % 100
    async def remove_port_forward(fid, is_admin=False): return (True, "ok")
    m.create_port_forward, m.remove_port_forward = create_port_forward, remove_port_forward
    m.get_db = None
    return m, store


@pytest.fixture
def api(monkeypatch):
    fake = Fake()
    async def start():
        app = web.Application(); app.router.add_route("*", "/{tail:.*}", fake.handle)
        runner = web.AppRunner(app); await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0); await site.start()
        return runner, site._server.sockets[0].getsockname()[1]
    loop = asyncio.new_event_loop()
    runner, port = loop.run_until_complete(start())
    monkeypatch.setattr(pl, "API_BASE", f"http://127.0.0.1:{port}")
    yield fake, loop
    loop.run_until_complete(runner.cleanup()); loop.close()


def test_tunnel_body_shapes():
    b = pl.tunnel_body("a", 40001, "minecraft", "lc-40001")
    assert b["ports"] == {"type": "tunnel-type", "details": "minecraft-java"}
    f = {x["name"]: x["value"] for x in b["origin"]["data"]["config"]["fields"]}
    assert f == {"local_ip": "127.0.0.1", "local_port": "40001"} and b["origin"]["data"]["agent_id"] == "a"
    assert pl.tunnel_body("a", 1, "both", "n")["ports"]["type"] == "custom-both"
    assert pl.kind_for(25565) == "minecraft" and pl.kind_for(19132) == "bedrock" and pl.kind_for(22) == "both"


def test_api_errors(api):
    fake, loop = api
    with pytest.raises(pl.PlayitError) as e:
        loop.run_until_complete(pl.api_call("/v1/agents/rundata", {}, "WRONG"))
    assert "InvalidAgentKey" in e.value.code
    fake.fail_create = "RequiresPlayitPremium"
    with pytest.raises(pl.PlayitError) as e:
        loop.run_until_complete(pl.api_call("/v1/tunnels/create", {}, "SECRET"))
    assert "Premium" in str(e.value)


def test_provision_and_drop(api):
    fake, loop = api
    m, store = make_m()
    pl.setup(m)
    store["playit_secret"] = "SECRET"
    pw = m.create_port_forward
    hp = loop.run_until_complete(pw("u", "c", 25565))
    assert hp == 40065
    assert m.external_address(hp) == f"lc-{hp}.gl.joinmc.link"
    assert m.external_address(55555) == "1.2.3.4:55555"           # no tunnel: falls back to ip:port
    tid = json.loads(store["playit_map"])[str(hp)]["tunnel_id"]
    assert fake.tunnels[tid]["ports"]["details"] == "minecraft-java"
    loop.run_until_complete(m.playit.drop(hp))
    assert fake.deleted == [tid] and "playit_map" in store and str(hp) not in json.loads(store["playit_map"])


def test_creation_failure_keeps_forward(api):
    fake, loop = api
    m, store = make_m()
    pl.setup(m)
    store["playit_secret"] = "SECRET"
    fake.fail_create = "RequiresVerifiedAccount"
    m.bot.fetch_user = None
    hp = loop.run_until_complete(m.create_port_forward("u", "c", 22))   # must not raise
    assert hp and m.external_address(hp) == f"1.2.3.4:{hp}"


def test_link_existing(api):
    fake, loop = api
    m, store = make_m()
    pl.setup(m)
    store["playit_secret"] = "SECRET"
    fake.tunnels["x1"] = {"name": "hand", "origin": {"data": {"config": {"fields": [{"name": "local_port", "value": "40100"}]}}}}
    assert loop.run_until_complete(m.playit.link_existing(40100)) == "hand.gl.joinmc.link"
    with pytest.raises(pl.PlayitError):
        loop.run_until_complete(m.playit.link_existing(40999))


def test_disabled_without_key(api):
    fake, loop = api
    m, store = make_m()
    pl.setup(m)
    hp = loop.run_until_complete(m.create_port_forward("u", "c", 22))
    assert fake.tunnels == {} and m.external_address(hp) == f"1.2.3.4:{hp}"


def test_install_script_syntax(tmp_path):
    import subprocess
    f = tmp_path / "i.sh"; f.write_text(pl.INSTALL_SCRIPT)
    assert subprocess.run(["bash", "-n", str(f)]).returncode == 0
