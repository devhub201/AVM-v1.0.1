"""Drive the real panel UI in Chromium against the fake bot. Writes screenshots to /tmp/web-*.png.
Run: python3 tests/shots_web.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import test_web as T, lc_web
from playwright.sync_api import sync_playwright

tmp = tempfile.mkdtemp(); os.chdir(tmp)
m = T.make_fake(tmp); lc_web.setup(m)
port = m.web_server.server_address[1]; base = f"http://127.0.0.1:{port}"
errors = []
with sync_playwright() as p:
    b = p.chromium.launch()
    def page(w=1440, h=900, **kw):
        c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, **kw); pg = c.new_page()
        pg.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e))); return pg
    pg = page(); pg.goto(base); pg.wait_for_selector("#lform"); pg.screenshot(path="/tmp/web-1-login.png")
    pg.fill("#le", "boss@gmail.com"); pg.fill("#lp", "wrong-pass"); pg.click("#lform button"); pg.wait_for_selector("#lerr:not(:empty)")
    assert "wrong" in pg.inner_text("#lerr"); pg.fill("#lp", T.PASSWORD); pg.click("#lform button")
    pg.wait_for_selector(".srv"); pg.wait_for_timeout(900); pg.screenshot(path="/tmp/web-2-overview.png")
    assert "Welcome back" in pg.inner_text(".ov")
    pg.click(".srv >> nth=0"); pg.wait_for_selector(".sh"); pg.wait_for_timeout(4200); pg.screenshot(path="/tmp/web-3-server.png")
    # console
    pg.click("[data-tab=console]"); pg.wait_for_selector("#tin"); pg.fill("#tin", "echo hi"); pg.press("#tin", "Enter")
    pg.wait_for_selector("#tout :text('hello from free-1')"); pg.screenshot(path="/tmp/web-4-console.png")
    # network
    pg.click("[data-tab=network]"); pg.wait_for_selector("#fwp"); pg.fill("#fwp", "25565"); pg.press("#fwp", "Enter")
    pg.wait_for_selector("td:has-text('103.21.44.18:4500')"); pg.screenshot(path="/tmp/web-5-network.png")
    # snapshots
    pg.click("[data-tab=snapshots]"); pg.wait_for_selector("[data-snap]"); pg.click("[data-snap]"); pg.fill("#askv", "ui-test"); pg.click(".modal [data-ok]")
    pg.wait_for_selector("td b:text-is('ui-test')"); pg.screenshot(path="/tmp/web-6-snaps.png")
    # apps wizard -> cloudflare mode -> default -> install
    pg.click("[data-tab=apps]"); pg.wait_for_selector("#wzform"); pg.click("[data-wzmode=cloudflare]"); pg.wait_for_selector("#wz_cf_token"); pg.screenshot(path="/tmp/web-7-apps-cf.png")
    pg.click("[data-wzmode=default]"); pg.fill("#wz_email", "peter@gmail.com"); pg.click("#wzform [type=submit]")
    pg.wait_for_selector(".modal h3:has-text('Save your panel password')"); pg.click(".modal .btn.pri"); pg.wait_for_selector(".prog"); pg.screenshot(path="/tmp/web-8-installing.png")
    m._ps["st"] = "DONE"; pg.wait_for_selector("[data-creds]", timeout=15000); pg.click("[data-creds]"); pg.wait_for_selector(".modal h3:has-text('Panel login')"); pg.screenshot(path="/tmp/web-9-creds.png"); pg.click(".modal .btn.pri")
    pg.click("[data-tab=settings]"); pg.click("[data-sub=security]"); pg.screenshot(path="/tmp/web-10-settings.png")
    # admin
    pg.click("[data-go=admin]"); pg.wait_for_selector(".node"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/web-11-admin.png")
    pg.click("[data-adm=servers]"); pg.wait_for_selector("[data-sus]"); pg.click("[data-sus] >> nth=0"); pg.fill("#askv", "abuse"); pg.click(".modal [data-ok]")
    pg.wait_for_selector("[data-unsus]"); pg.screenshot(path="/tmp/web-12-admin-servers.png"); pg.click("[data-unsus]"); pg.wait_for_selector("[data-sus] >> nth=1")
    for n, t in enumerate(("users", "mining", "audit", "settings")):
        pg.click(f"[data-adm={t}]"); pg.wait_for_timeout(450); pg.screenshot(path=f"/tmp/web-13{'abcd'[n]}-admin-{t}.png")
    pg.click("[data-go=account]"); pg.wait_for_selector(".prof"); pg.screenshot(path="/tmp/web-16-account.png")
    pg.click("[data-go=servers]"); pg.wait_for_selector(".srv"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/web-17-servers.png")
    pg.keyboard.press("Control+k"); pg.wait_for_selector(".pal"); pg.screenshot(path="/tmp/web-18-search.png"); pg.keyboard.press("Escape")
    # mobile + magic-link customer
    link = m.web_make_link(T.USER); tok = link.split("t=")[1]
    mob = page(390, 844); mob.goto(f"{base}/auth/magic?t={tok}"); mob.click("button"); mob.wait_for_selector(".srv"); mob.wait_for_timeout(700); mob.screenshot(path="/tmp/web-14-mobile.png")
    assert not mob.query_selector("[data-go=admin]"), "customer must not see Admin"
    mob.click(".srv >> nth=0"); mob.wait_for_selector(".sh"); mob.wait_for_timeout(1200); mob.screenshot(path="/tmp/web-15-mobile-server.png")
    b.close()
m.web_server.shutdown()
errors = [e for e in errors if "favicon" not in e and "fonts.g" not in e and "ERR_" not in e]
assert sum("401" in e for e in errors) <= 1, "only the deliberate wrong-password 401 is allowed"
errors = [e for e in errors if "401" not in e]
print("CONSOLE ERRORS:", errors or "none")
sys.exit(1 if errors else 0)
