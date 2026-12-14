"""Theme CSS + apply script. Run: python3 -m pytest -q tests/test_panelui.py"""
import os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lc_panelcss as c
import lc_panelui as u


def test_every_theme_builds():
    for name in c.THEMES:
        out = c.build_css(name)
        assert "!important" in out and out.count("{") == out.count("}"), name


def test_background_url_safety():
    bad = ['https://x.com/a")}body{display:none', "http://x.com/a.png", "javascript:alert(1)", "https://x.com/a b.png", "https://x.com/a(1).png", ""]
    for b in bad:
        assert "url(" not in c.build_css("nebula", bg_url=b), b
    assert 'url("https://cdn.example.com/a.png")' in c.build_css("nebula", bg_url="https://cdn.example.com/a.png")
    assert 'url("/axion-bg.png?v=5")' in c.build_css("nebula", bg_url="/axion-bg.png?v=5")


def test_accent_and_unknown_theme():
    assert "#ff0000" in c.build_css("nope", accent="#ff0000")
    assert c.resolve("nope")["label"] == "Nebula"
    assert c.resolve("mono", "red")["a1"] == "#ffffff"


def test_names_and_images():
    assert u.clean_name("Axion<b>Host") == "AxionbHost"
    assert u.clean_name("") == "AxionHost" and "'" not in u.clean_name("a'b\";$(x)")
    assert u.sniff_image(b"\xff\xd8\xff\xe0abc") == "jpg" and u.sniff_image(b"\x89PNG\r\n\x1a\nxx") == "png"
    assert u.sniff_image(b"RIFF1234WEBPxx") == "webp" and u.sniff_image(b"GIF89a") is None


def test_scripts_syntax_and_run(tmp_path):
    panel = tmp_path / "p"
    (panel / "public").mkdir(parents=True)
    for f in u.LAYOUTS:
        (panel / f).parent.mkdir(parents=True, exist_ok=True)
        (panel / f).write_text("<html><head>\n<title>x</title>\n</head><body></body></html>")
    script = u.build_apply_script(u.state_css(u.default_state()), "Axion'Host", 1).replace(u.PANEL_DIR, str(panel))
    for stamp in (1, 2):
        r = subprocess.run(["bash", "-c", script.replace("?v=1", f"?v={stamp}")], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip().endswith("OK"), r.stderr
    for f in u.LAYOUTS:
        t = (panel / f).read_text()
        assert t.count("axion-theme.css") == 1 and "</head>" in t
    assert (panel / "public/axion-theme.css").read_text().startswith("/* AxionHost panel theme")
    rm = u.build_remove_script().replace(u.PANEL_DIR, str(panel))
    assert subprocess.run(["bash", "-c", rm], capture_output=True, text=True).returncode == 0
    assert not (panel / "public/axion-theme.css").exists()
    for f in u.LAYOUTS:
        assert "axion-theme" not in (panel / f).read_text()
