import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lc_ptero as p

import base64, json

def _cf():
    return base64.b64encode(json.dumps({"a": "1" * 32, "t": "2" * 8 + "-aaaa-bbbb-cccc-" + "3" * 12, "s": "c2VjcmV0c2VjcmV0c2VjcmV0"}).encode()).decode()

def test_cf_token():
    t = _cf()
    assert t.startswith("eyJ") and p.parse_cf_token(t) == t
    assert p.parse_cf_token(f"sudo cloudflared service install {t}") == t
    assert p.parse_cf_token("eyJ" + "a" * 60) is None            # not base64 json with a/t/s
    assert p.parse_cf_token("short") is None
    assert p.parse_cf_token("") is None

def test_domains():
    assert p.parse_domains("Panel.Example.com", "https://node.example.com/") == (("panel.example.com", "node.example.com"), None)
    assert p.parse_domains("panel.example.com", "panel.example.com")[1]
    assert p.parse_domains("1.2.3.4", "node.example.com")[1]
    assert p.parse_domains("*.example.com", "node.example.com")[1]
    assert p.parse_domains("a b.example.com", "node.example.com")[1]
    assert p.parse_domains("localhost", "node.example.com")[1]

def test_answers():
    ok, err = p.validate_answers("a@b.co", "", "", "", "yes"); assert err is None and ok["user"] == "admin" and ok["generated"]
    assert p.password_problem(ok["password"]) is None
    assert p.validate_answers("bad", "admin", "", "", "yes")[1]
    assert p.validate_answers("a@b.co", "Ad min", "", "", "yes")[1]
    assert p.validate_answers("a@b.co", "admin", "weak", "", "yes")[1]
    assert p.validate_answers("a@b.co", "admin", "Strong123", "../x", "yes")[1]
    assert p.validate_answers("a@b.co", "admin", "Strong123", "UTC", "maybe")[1]
    assert p.validate_answers("a@b.co", "admin", "Strong123", "UTC", "no")[0]["wings"] is False

def test_state_and_progress():
    assert p.parse_state("RUN|3|9|Database and cache") == {"kind": "run", "idx": 3, "total": 9, "name": "Database and cache"}
    f = p.parse_state("FAIL|4|Panel files|curl a|b (exit 22)"); assert f["kind"] == "fail" and f["msg"] == "curl a|b (exit 22)"
    assert p.parse_state("DONE")["kind"] == "done" and p.parse_state("junk")["kind"] == "none"
    assert "100%" in p.progress_text({"kind": "done"}) and "0%" in p.progress_text({"kind": "none"})
    assert "❌" in p.progress_text(f)

def test_redact():
    assert p.redact("token abc123 end", ["abc123"]) == "token *** end"

def test_env_quoting():
    env = p.build_env({k: "x y'z;$(id)" for k in ["PANEL_URL","PUBLIC_IP","ADMIN_EMAIL","ADMIN_USER","ADMIN_PASS","TZ_NAME","WANT_WINGS","API_PORT","SFTP_PORT","GAME_PORTS","NODE_NAME","BRAND","CF_MODE","CF_TOKEN","PANEL_DOMAIN","WINGS_DOMAIN"]})
    out = subprocess.run(["bash", "-c", env + 'printf %s "$PANEL_URL"'], capture_output=True, text=True).stdout
    assert out == "x y'z;$(id)"

def test_script_syntax():
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
        fh.write(p.INSTALL_SCRIPT)
    r = subprocess.run(["bash", "-n", fh.name], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    for step in ("s_prepare","s_web","s_db","s_files","s_setup","s_tunnel","s_docker","s_wings","s_node","install_heal"):
        assert f"{step}()" in p.INSTALL_SCRIPT

def test_brand():
    assert p.clean_brand("") == "Legacy Cloud Free VPS"
    assert p.clean_brand("My <b>Host</b>'; DROP") == "My bHostb DROP"
    assert len(p.clean_brand("x" * 99)) == 40
    assert p.clean_brand("Legacy Cloud Free VPS") == "Legacy Cloud Free VPS"
    assert "BRAND" in p.build_env({k: "v" for k in ["PANEL_URL","PUBLIC_IP","ADMIN_EMAIL","ADMIN_USER","ADMIN_PASS","TZ_NAME","WANT_WINGS","API_PORT","SFTP_PORT","GAME_PORTS","NODE_NAME","BRAND"]})
