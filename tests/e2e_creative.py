"""Browser steps for Media Library, Music Workspace and Game Workspace."""
import base64
import io
import json
import math
import struct
import sys
import os
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_lib import *  # noqa: E402,F403
import zlib  # noqa: E402


def shot(name):
    if SHOTS:
        g.wait_for_timeout(250)
        g.screenshot(path="%s/%s-c-%s.png" % (SHOTS, MODE, name))


def picture(w, h, seed=0):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)     # noqa: E731
    rows = b"".join(b"\0" + b"".join(bytes(((x * 255 // w + seed) & 255, y * 255 // h, (seed * 3 + 90) & 255)) for x in range(w)) for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def drums(bpm, secs, gain=0.8, rate=16000):
    out, seed = bytearray(), 1
    per = 60 / bpm
    for i in range(int(secs * rate)):
        t = i / rate
        fr, bi = (t / per % 1) * per, int(t / per) % 4
        seed = seed * 16807 % 2147483647
        n = seed / 1073741823 - 1
        v = (math.sin(2 * math.pi * 55 * fr) * math.exp(-fr * 18) if bi % 2 == 0 else n * math.exp(-fr * 25) * .7) + n * math.exp(-(t / per * 2 % 1) * per * 30) * .15
        out += struct.pack("<h", int(max(-1, min(1, v * gain)) * 32000))
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(bytes(out))
    return b.getvalue()


def put(folder, name, data):
    api("POST", "/api/fs/mkdir", {"path": folder, "parents": True})
    return g.evaluate("""async ([f, n, b]) => { const r = await fetch('/api/fs/upload?folder=' + encodeURIComponent(f) + '&name=' + encodeURIComponent(n), {method: 'PUT', headers: {'X-Pocket': localStorage.getItem('pos.key')}, body: Uint8Array.from(atob(b), c => c.charCodeAt(0))}); return (await r.json()).path; }""", [folder, name, base64.b64encode(data).decode()])


def text(path, body):
    return api("POST", "/api/fs/write", {"path": path, "text": body, "force": True})


def nav(label):
    click(".win.on nav.side button:has-text('%s')" % label)


def fits():
    """Nothing reaches past the side of the window, and touch targets are large enough."""
    bad = g.evaluate("""() => { const w = document.querySelector('.win.on'), r = w.getBoundingClientRect(), out = [];
      for (const e of w.querySelectorAll('.win-body button, .win-body input, .win-body select, .win-body h2, .win-body h3, .win-body textarea')) { const b = e.getBoundingClientRect(); if (!b.width || e.closest('nav.side,.cr-crop,.cr-scroll,.keybar,.fmt')) continue;
        if (b.right > r.right + 1 || b.left < r.left - 1) out.push('over: ' + e.tagName + ' ' + (e.textContent || e.placeholder || e.ariaLabel).slice(0, 30));
        if (e.tagName === 'BUTTON' && b.height < 30) out.push('small: ' + (e.textContent || e.ariaLabel).slice(0, 30)); } return out; }""")
    assert not bad, bad[:6]


def wtext():
    return g.inner_text(".win.on .win-body")


PIX = HOME + "/Pictures/" + run


@step("media: find pictures and sound, with previews made in the browser")
def _():
    for n in range(5):
        put(PIX, "shot-%d.png" % n, picture(120 + n * 40, 90, n * 40))
    put(PIX, "loop.wav", drums(120, 2))
    text(PIX + "/logo.svg", "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'><script>parent.document.title='bad'</script><circle cx='5' cy='5' r='4' fill='teal'/></svg>")
    app("media")
    wait(lambda: g.query_selector(".win.on .cr-tile[title*='shot-4']"), what="scan result")
    wait(lambda: len(g.query_selector_all(".win.on .cr-tile img")) >= 6, what="previews")
    wait(lambda: sum(i["thumb"] for i in api("GET", "/api/media/list?q=" + run)["items"]) >= 6, what="previews stored in iSH")
    assert g.title() != "bad"
    fits()
    shot("media")
    nav("Audio")
    wait(lambda: [x.inner_text() for x in g.query_selector_all(".win.on .cr-name")] == ["loop.wav"], what="audio only")


@step("media: open, swipe and zoom, then add to an album")
def _():
    app("media", {"path": PIX + "/shot-2.png"})
    g.wait_for_selector(".win.on .cr-stage img")
    first = g.inner_text(".cr-viewer .doc-name")
    shot("viewer")
    drag = """([dx, n]) => { const s = document.querySelector('.cr-stage'), r = s.getBoundingClientRect(), y = r.top + r.height / 2, x = r.left + r.width / 2;
      const f = (t, id, x, y) => s.dispatchEvent(new PointerEvent(t, {pointerId: id, clientX: x, clientY: y, bubbles: true, pointerType: 'touch', isPrimary: id === 1}));
      if (n === 2) { f('pointerdown', 1, x - 20, y); f('pointerdown', 2, x + 20, y); f('pointermove', 1, x - 60, y); f('pointermove', 2, x + 60, y); f('pointerup', 2, x + 60, y); f('pointerup', 1, x - 60, y); }
      else { f('pointerdown', 1, x, y); f('pointermove', 1, x + dx / 2, y); f('pointermove', 1, x + dx, y); f('pointerup', 1, x + dx, y); } }"""
    g.evaluate(drag, [-120, 1])
    wait(lambda: g.inner_text(".cr-viewer .doc-name") != first, what="next picture after a swipe")
    g.evaluate(drag, [120, 1])
    wait(lambda: g.inner_text(".cr-viewer .doc-name") == first, what="back again")
    g.wait_for_selector(".cr-stage img")
    g.evaluate(drag, [0, 2])
    assert float(re.search(r"scale\(([\d.]+)", g.get_attribute(".cr-stage img", "style")).group(1)) > 2.5
    g.focus(".cr-viewer")
    g.keyboard.press("ArrowRight")
    wait(lambda: g.inner_text(".cr-viewer .doc-name") != first, what="arrow key")
    g.keyboard.press("ArrowLeft")
    click(".cr-viewer [aria-label=Favourite]")
    wait(lambda: api("GET", "/api/media/list?fav=1&q=" + run)["total"] == 1, what="favourite saved")
    click(".cr-viewer [aria-label=Details]")
    assert "200 × 90" in g.inner_text("dialog[open]") and "No location" in g.inner_text("dialog[open]")
    dlg(None, "Done")
    click(".cr-viewer [aria-label=More]")
    menu("Add to album")
    menu("New album")
    dlg("Refs " + run, "Create")
    wait(lambda: any(a["n"] == 1 for a in api("GET", "/api/media/info")["albums"] if a["name"] == "Refs " + run), what="album")


@step("media: edit a picture and save a copy, the original unchanged")
def _():
    src = put(PIX, "edit me.png", picture(200, 100, 0))
    before = api("GET", "/api/fs/hash?path=" + src.replace(" ", "%20"))["hashes"]["md5"]
    app("media", {"path": src})
    g.wait_for_selector(".win.on .cr-stage img")
    click(".cr-viewer [aria-label='Edit picture']")
    g.wait_for_selector(".cr-cv")
    click(".cr-edit [aria-label='Rotate right']")
    g.select_option(".cr-edit label:has-text('Crop shape') select", "1")
    wait(lambda: "100 × 100" in g.inner_text(".cr-edit .note"), what="square crop")
    g.fill(".cr-edit label:has-text('Longest side') input", "50")
    fits()
    shot("edit")
    click(".cr-edit button:text-is('Save a copy')")
    wait(lambda: "edited" in (g.inner_text(".cr-viewer .doc-name") if g.query_selector(".cr-viewer .doc-name") else ""), what="copy opened")
    m = api("GET", "/api/media/meta?path=" + (PIX + "/edit me edited.png").replace(" ", "%20"))["meta"]
    assert (m["w"], m["h"]) == (50, 50), m
    assert api("GET", "/api/fs/hash?path=" + src.replace(" ", "%20"))["hashes"]["md5"] == before
    assert g.evaluate("""async p => { const i = new Image(); i.src = '/api/media/file?path=' + encodeURIComponent(p); await i.decode(); const {draw, NOOP} = await import(new URL('creative/images.js', document.querySelector('script[src*=\"js/main.js\"]').src).href);
      const px = (o) => { const c = draw(i, {...NOOP, crop: [0,0,1,1], ...o}); return [c.width, c.height, ...c.getContext('2d').getImageData(2, 2, 1, 1).data.slice(0, 2)]; };
      const a = px({}), r = px({rot: 90}), f = px({flipH: true}); return a[0] === 200 && r[0] === 100 && r[1] === 200 && a[3] < 20 && r[3] > 230 && a[2] < 20 && f[2] > 230; }""", src), "rotation and mirroring"


@step("media: replace an original, then rename and trash in a batch")
def _():
    src = put(PIX, "swap.png", picture(80, 60, 3))
    app("media", {"path": src})
    g.wait_for_selector(".win.on .cr-stage img")
    click(".cr-viewer [aria-label='Edit picture']")
    g.wait_for_selector(".cr-cv")
    click(".cr-edit label:has-text('Black and white')")
    click(".cr-edit button:text-is('Replace original')")
    dlg(None, "Replace")
    wait(lambda: not g.query_selector(".cr-edit"), what="saved")
    assert any(t["path"] == src for t in api("GET", "/api/fs/trash")["items"])
    click(".cr-viewer [aria-label='Back to the library']")
    g.fill(".win.on input[type=search]", run)
    wait(lambda: len(g.query_selector_all(".win.on .cr-tile")) >= 8, what="search")
    click(".win.on [aria-label='Select items']")
    for n in (0, 1):
        click(".win.on .cr-tile[title$='shot-%d.png']" % n)
    click(".win.on .foot button:text-is('Actions')")
    menu("Rename in sequence")
    dlg("ref", "Rename")
    wait(lambda: api("GET", "/api/media/list?q=ref-0")["total"] == 2, what="two renamed")


MUS = HOME + "/Music/Projects/"


@step("music: theory gives the right notes, keys, tunings and syllables")
def _():
    app("music", {"view": "keys"})
    g.wait_for_selector(".cr-wheel")
    r = g.evaluate("""async () => { const n = performance.getEntriesByType('resource').map(r => r.name), T = await import(new URL('creative/theory.js', document.querySelector('script[src*=\"js/main.js\"]').src).href), J = await import(new URL('creative/files.js', document.querySelector('script[src*=\"js/main.js\"]').src).href);
      return { fs: T.scale('F#', 'minor').join(' '), eb: T.scale('Eb', 'major').join(' '), cam: [T.camelot(0, false), T.camelot(9, true), T.camelot(6, true), T.camelot(11, false)].join(' '),
        chords: T.chordsIn('A', 'minor').map(c => c.name).join(' '), e2: T.freq(T.midi('E2')).toFixed(2), c2: T.freq(T.midi(T.TUNINGS['6 string guitar']['Drop C'].split(' ')[0])).toFixed(2),
        bar: T.barMs(120, T.parseSig('7/8')), delay: T.beatMs(149).toFixed(2), tap: T.tapTempo([0, 500, 1000, 1500, 2600, 3100]), bad: T.progression('Am | H7').bad.join(), prog: T.progression('Am F | C').chords.map(c => c.beats).join(),
        syl: ['burning', 'everything', 'walked', 'wanted', 'ashes', 'serious', "didn't", 'machines'].map(T.syllables).join(' '), json: [J.jsonProblem('{"a": 1,\\n "b": [1, 2,]}'), J.jsonProblem('{"a":1,"a":2}').duplicate, J.jsonProblem('[1, {"x": "\\\\u00e9"}]')],
        uni: T.TONICS.every(t => Object.keys(T.SCALES).every(s => T.scale(t, s).every((n, i) => T.pc(n) === (T.pc(t) + T.SCALES[s][1][i]) % 12))) }; }""")
    assert r["fs"] == "F# G# A B C# D E" and r["eb"] == "Eb F G Ab Bb C D" and r["uni"], r
    assert r["cam"] == "8B 8A 11A 1B" and r["chords"] == "Am Bdim C Dm Em F G", r
    assert r["e2"] == "82.41" and r["c2"] == "65.41" and r["bar"] == 1750 and r["delay"] == "402.68" and r["tap"] == 120, r
    assert r["bad"] == "H7" and r["prog"] == "2,2,4" and r["syl"] == "2 3 1 2 2 3 2 2", r
    assert r["json"][0]["line"] == 2 and "comma" in r["json"][0]["message"] and r["json"][1] and r["json"][2] is None, r["json"]
    fits()
    shot("keys")
    for t in ("Tempo and time", "Tunings", "Chord sketch", "Metronome", "Compare bounces"):
        nav(t)
        g.wait_for_timeout(150)
        fits()
        shot(t.split()[0].lower())


@step("music: project, track, checklist, notes and lyrics are real files")
def _():
    app("music")
    click(".win.on button:has-text('New project')")
    g.select_option("dialog[open] select", "ep")
    dlg("Demo " + run, "Create project")
    for t in ("First light", "Second wind"):
        click(".win.on button:text-is('Add track')")
        dlg(t, "Add track")
        g.wait_for_selector(".win.on h2:has-text('%s')" % t)
        if t == "First light":
            click(".win.on [aria-label='All tracks']")
    g.fill(".win.on label:has-text('BPM') input", "149")
    g.fill(".win.on label:has-text('Length') input", "3:45")
    g.fill(".win.on label:has-text('Key') input", "F# minor")
    click(".win.on label:has-text('Main idea recorded')")
    g.fill(".win.on .cr-card textarea", "Make the drop shorter")
    g.wait_for_selector(".win.on .cr-save[data-s=saved]")
    fits()
    shot("track")
    P1 = MUS + "Demo " + run
    d = json.loads(read(P1 + "/project.json"))
    t = d["tracks"][1]
    assert (t["bpm"], t["length"], t["key"], sum(c["done"] for c in t["checklist"])) == (149, 225, "F# minor", 1), t
    assert read(P1 + "/" + t["notes"]) == "Make the drop shorter"
    click(".win.on button:text-is('Lyrics')")
    g.wait_for_selector(".cr-lyr")
    click(".win.on .fmt button:text-is('Verse')")
    g.keyboard.type("Burning everything tonight\nAshes")
    assert g.eval_on_selector_all(".cr-gut div", "x => x.map(e => e.textContent.trim())") == ["", "7", "2"]
    g.wait_for_selector(".win.on .cr-save[data-s=saved]")
    assert read(P1 + "/" + json.loads(read(P1 + "/project.json"))["tracks"][1]["lyrics"]) == "[Verse 1]\nBurning everything tonight\nAshes"
    fits()
    shot("lyrics")
    click(".win.on [aria-label='Back to the track']")
    click(".win.on [aria-label='All tracks']")
    click(".win.on [aria-label='Move Second wind up']")
    wait(lambda: json.loads(read(P1 + "/project.json"))["tracks"][0]["title"] == "Second wind", what="new order")
    wait(lambda: "3:45 total (1 without a length)" in wtext(), what="3:45 total (1 without a length)")
    fits()
    shot("tracks")


@step("music: a change made elsewhere is never overwritten")
def _():
    p = MUS + "Conflict " + run
    api("POST", "/api/music/create", {"name": "Conflict " + run, "kind": "single"})
    app("music", {"project": p})
    g.wait_for_selector(".win.on h2:has-text('Conflict')")
    text(p + "/project.json", '{"name": "Changed by hand", "tracks": [{"title": "No id"}], "mine": 7}')
    click(".win.on button:text-is('Add track')")
    dlg("Lost?", "Add track")
    g.wait_for_selector("dialog[open]:has-text('changed on disk')")
    errors[:] = [e for e in errors if "409" not in e]
    assert "Changed by hand" in read(p + "/project.json")
    dlg(None, "Keep mine as a copy")
    wait(lambda: any("my copy" in i["name"] for i in api("GET", "/api/fs/list?path=" + p.replace(" ", "%20"))["items"]), what="copy")
    g.wait_for_selector(".win.on h2:has-text('Changed by hand')")
    assert json.loads(read(p + "/project.json"))["mine"] == 7


@step("music: a damaged project file is explained, not discarded")
def _():
    p, bad = MUS + "Broken " + run, '{\n  "name": "x",\n  "tracks": [\n    {"title": "a"},\n  ]\n}\n'
    api("POST", "/api/fs/mkdir", {"path": p, "parents": True})
    text(p + "/project.json", bad)
    app("music")
    click(".win.on .pitem:has-text('Broken')")
    g.wait_for_selector(".cr-problem")
    assert "Line 5" in wtext() and "comma" in wtext(), wtext()
    shot("problem")
    assert read(p + "/project.json") == bad
    text(p + "/project.json", bad.replace("},", "}"))
    click(".win.on button:text-is('Try again')")
    g.wait_for_selector(".win.on h2:text-is('x')")


@step("music: tempo estimate, loudness and A/B from real files")
def _():
    a, c = put(W + "/bounces", "a.wav", drums(149, 12)), put(W + "/bounces", "b.wav", drums(149, 12, 0.4))
    app("music", {"view": "tempo"})
    click(".win.on button:has-text('Estimate from a file')")
    click("dialog[open] .pick button:has-text('Up one folder')")
    for n in (run, "bounces", "a.wav"):
        click("dialog[open] .pick button:has-text('%s')" % n)
    g.wait_for_selector(".win.on b:has-text('Estimate')", timeout=60000)
    est = float(re.search(r"Estimate: ([\d.]+)", wtext()).group(1))
    assert min(abs(est - 149), abs(est - 74.5)) < .4, est
    shot("estimate")
    r = g.evaluate("""async ([a, b]) => { const n = performance.getEntriesByType('resource').map(r => r.name), A = await import(new URL('creative/audio.js', document.querySelector('script[src*=\"js/main.js\"]').src).href);
      const f = p => '/api/media/file?path=' + encodeURIComponent(p), x = await A.decode(f(a), 48000), y = await A.decode(f(b), 48000), i = await A.loudness(x), j = await A.loudness(y); return [i.lufs, j.lufs, x.duration]; }""", [a, c])
    assert abs(r[0] - r[1] - 6.02) < .2 and abs(r[2] - 12) < .01, r
    p = MUS + "AB " + run
    api("POST", "/api/fs/mkdir", {"path": p, "parents": True})
    text(p + "/project.json", json.dumps({"name": "AB", "tracks": [{"id": "t", "title": "T", "files": [a, {"path": c, "label": "quiet"}]}]}))
    app("music", {"project": p, "track": "t"})
    click(".win.on button:has-text('Compare versions')")
    wait(lambda: wtext().count("LUFS") == 2, 40, "both measured")
    wait(lambda: "Turned down 6.0 dB" in wtext(), what="Turned down 6.0 dB")
    click(".win.on button:text-is('Play')")
    wait(lambda: re.search(r"0:0[1-9] of", wtext()), what="playing")
    click(".win.on button:has-text('Switch to B')")
    click(".win.on button:has-text('Loop to here')")
    end = g.evaluate("() => document.querySelector('.win.on .row .mono').textContent")
    g.wait_for_timeout(2500)
    now = g.evaluate("() => document.querySelector('.win.on .row .mono').textContent")
    assert int(now[2:4]) <= int(end[2:4]) + 1, (end, now)
    fits()
    shot("ab")
    click(".win.on button:text-is('Pause')")


@step("music: metronome keeps time and chords play after a tap")
def _():
    app("music", {"view": "metro"})
    g.fill(".win.on .cr-bpm", "240")
    r = g.evaluate("""async () => { const n = performance.getEntriesByType('resource').map(r => r.name), A = await import(new URL('creative/audio.js', document.querySelector('script[src*=\"js/main.js\"]').src).href); const t = [];
      const k = new A.Clock((at) => { t.push(at); return .125; }); await k.start(); const s = performance.now(); while (performance.now() - s < 1200) { const b = performance.now(); while (performance.now() - b < 60); await new Promise(r => setTimeout(r, 5)); } k.stop(); return t.slice(1).map((x, i) => x - t[i]); }""")
    assert len(r) >= 8 and all(abs(x - .125) < 1e-6 for x in r), r
    click(".win.on .cr-tap")
    g.wait_for_selector(".cr-dots i.on")
    click(".win.on .cr-tap")
    wait(lambda: g.inner_text(".win.on .cr-tap") == "Start", what="stopped")
    nav("Chord sketch")
    g.fill(".win.on textarea", "D5 | F5 G5 | Bb | Zz")
    wait(lambda: "Not understood: Zz" in wtext(), what="Not understood: Zz")
    click(".win.on button:text-is('Play')")
    g.wait_for_selector(".cr-prog .cr-chip.on")
    click(".win.on button:text-is('Stop')")


GAME = W + "/tomb"
CFG = '; Engine configuration file.\nconfig_version=5\n\n[application]\n\nconfig/name="Tomb"\nconfig/features=PackedStringArray("4.3", "Mobile")\nrun/main_scene="res://main.tscn"\n\n[display]\n; keep this comment\nwindow/size/viewport_width=640\nwindow/stretch/enabled=false\n\n[input]\n\njump={\n"deadzone": 0.5,\n"events": []\n}\n'


def game(view=None, name="Tomb"):
    app("gamedev", {"project": GAME, "view": view} if view else {"project": GAME})
    g.wait_for_selector(".win.on .side button:has-text('Overview')")


def saved():
    g.wait_for_timeout(250)      # a change is noticed first, then written
    g.wait_for_selector(".win.on .cr-save[data-s=saved]")


@step("games: open a Godot project and say plainly what can't run here")
def _():
    put(GAME, "art.png", picture(32, 32))
    put(GAME, "spare.png", picture(32, 32, 50))
    text(GAME + "/project.godot", CFG)
    text(GAME + "/main.tscn", '[gd_scene format=3]\n[ext_resource path="res://art.png" id="1"]\n[ext_resource path="res://gone.ogg" id="2"]\n')
    api("POST", "/api/projects/add", {"path": GAME, "name": "Tomb"})
    app("gamedev")
    click(".win.on .pitem:has-text('Tomb')")
    g.wait_for_selector(".win.on >> text=can’t run in iSH")
    wait(lambda: "Godot 4.3" in wtext(), what="Godot 4.3")
    fits()
    shot("g-overview")
    nav("Assets")
    g.wait_for_selector(".win.on .pitem:has-text('spare.png')")
    assert "Not used" in g.inner_text(".win.on .pitem:has-text('spare.png')") and "Not used" not in g.inner_text(".win.on .pitem:has-text('art.png')")
    click(".win.on .pitem:has-text('art.png')")
    g.fill("dialog[open] label:has-text('Licence') input", "CC0")
    dlg(None, "Save")
    saved()
    assert json.loads(read(GAME + "/design/assets.json"))["assets"] == {"art.png": {"licence": "CC0"}}
    fits()
    shot("g-assets")
    click(".win.on .cr-chip:has-text('Missing')")
    g.wait_for_selector(".win.on .pitem:has-text('gone.ogg')")


@step("games: design document, characters, linked world entries and the plan")
def _():
    game("design")
    click(".win.on button:text-is('Survival horror')")
    g.wait_for_selector(".cr-doc")
    assert "## Tension curve" in read(GAME + "/design/design-document.md")
    fits()
    shot("g-design")
    nav("Characters")
    for n in ("Warden", "Moth"):
        click(".win.on button:has-text('Add')")
        dlg(n, "Add")
        g.wait_for_selector(".win.on h2:text-is('%s')" % n)
        if n == "Moth":
            g.fill(".win.on [aria-label='Stat health']", "40")
            fits()
            shot("g-character")
        click(".win.on [aria-label='All characters']")
    wait(lambda: "Compare stats" in wtext(), what="Compare stats")
    saved()
    nav("World")
    click(".win.on button:has-text('Add')")
    menu("Place")
    dlg("Bell tower", "Add")
    g.fill(".win.on .win-body textarea", "Home of the [[Moth]] and the [[Choir]].")
    g.wait_for_selector(".win.on .cr-chip:has-text('Moth')")
    click(".win.on button:text-is('Create “Choir”')")
    g.wait_for_selector(".win.on h2:text-is('Choir')")
    wait(lambda: "Mentioned by Bell tower" in wtext(), what="Mentioned by Bell tower")
    fits()
    shot("g-world")
    saved()
    nav("Plan")
    for n in ("Lantern light", "Door sounds"):
        click(".win.on .cr-hd button:has-text('Add')")
        g.fill("dialog[open] input", n)
        g.select_option("dialog[open] select >> nth=0", index=1)
        dlg(None, "Add")
    click(".win.on .cr-item:has-text('Lantern light') [aria-label='Move to Doing']")
    if MODE == "portrait":
        click(".win.on .cr-seg button:has-text('Doing')")
    click(".win.on .cr-item:has-text('Lantern light') [aria-label='Move to Done']")
    saved()
    wait(lambda: "1 of 2 done" in wtext(), what="1 of 2 done")
    fits()
    shot("g-plan")
    assert [i["state"] for i in json.loads(read(GAME + "/design/board.json"))["items"]] == ["done", "backlog"]


@step("games: write, check and play branching dialogue")
def _():
    game("dialogue")
    click(".win.on button:text-is('Add the example')")
    g.wait_for_selector(".win.on h2:has-text('locked cellar')")
    wait(lambda: "No problems" in wtext(), what="example is clean")
    fits()
    shot("g-nodes")
    click(".win.on .cr-seg2 button:text-is('Play')")
    click(".win.on button:text-is('What is behind the cellar door?')")
    click(".win.on button:text-is('Knock back.')")
    wait(lambda: "fear = 3" in wtext(), what="fear = 3")
    click(".win.on button:text-is('Continue')")
    wait(lambda: "The street is not" in wtext(), what="The street is not")      # the branch for fear >= 3
    fits()
    shot("g-play")
    click(".win.on button:text-is('Continue')")
    wait(lambda: "conversation is over" in wtext(), what="conversation is over")
    click(".win.on .cr-seg2 button:text-is('Map')")
    fits()
    shot("g-map")
    click(".win.on .cr-seg2 button:text-is('Nodes')")
    click(".win.on .pitem:has-text('iron key')")
    click(".win.on button:text-is('Add choice')")
    g.fill(".win.on [aria-label='Choice 3']", "Look up.")
    wait(lambda: "1 problem" in wtext(), what="dead end reported")
    g.fill(".win.on .cr-card label:has-text('Only offer this if') input >> nth=0", "has_key and")
    assert "missing" in g.inner_text(".win.on .cr-card label:has-text('Only offer this if') >> nth=0")
    g.fill(".win.on .cr-card label:has-text('Only offer this if') input >> nth=0", "not has_key")
    fits()
    shot("g-node")
    click(".win.on .cr-seg2 button:text-is('Check')")
    wait(lambda: "leads nowhere" in wtext(), what="leads nowhere")
    shot("g-check")
    saved()
    d = json.loads(read(GAME + "/design/dialogue/example-the-locked-cellar.json"))
    assert [c["text"] for c in d["nodes"][2]["choices"]][-1] == "Look up."
    r = g.evaluate("""async () => { const n = performance.getEntriesByType('resource').map(r => r.name), D = await import(new URL('creative/dialogue.js', document.querySelector('script[src*=\"js/main.js\"]').src).href); const v = d => D.validate(d).map(p => (p.node || '') + ': ' + p.text).join('|');
      const N = (id, o) => ({ id, text: 't', ...o });
      const conds = [['a and b', {a: true, b: 0}, false], ['not a or b > 2', {a: true, b: 3}, true], ['(a or b) and not c', {a: 1, b: 0, c: false}, true], ['s == "x y"', {s: 'x y'}, true], ['a >= -1.5', {a: -1}, true]].every(([c, s, w]) => D.test(c, s) === w);
      const bad = ['a and', '(a', 'a b', '1 +', ''].every(c => { try { D.parse(c); return false; } catch { return true; } });
      return { conds, bad, loop: v({ start: 'a', nodes: [N('a', {next: 'b'}), N('b', {next: 'a'})] }), lost: v({ start: 'a', nodes: [N('a', {next: 'END'}), N('z', {next: 'END'}), N('m', {next: 'nope'}), N('d', {})] }), set: D.showSet(D.parseSet('fear += 1, k = true')) }; }""")
    assert r["conds"] and r["bad"] and r["set"] == "fear += 1, k = true", r
    assert "can never end" in r["loop"] and "z: Nothing leads here" in r["lost"] and "“nope”, which does not exist" in r["lost"] and "d: Dead end" in r["lost"], r
    click(".win.on [aria-label='All conversations']")
    click(".win.on button:has-text('Make a loader')")
    wait(lambda: "NOT TESTED IN GODOT" in (read(GAME + "/design/dialogue/pocket_dialogue.gd") or ""), what="loader file")


@step("games: edit a data table with type checks")
def _():
    text(GAME + "/loot.json", '[\n\t{"id": "knife", "damage": 5, "rare": false},\n\t{"id": "knife", "damage": "lots", "rare": true}\n]\n')
    game("tables")
    click(".win.on .pitem:has-text('loot.json')")
    g.wait_for_selector(".cr-table.edit")
    wait(lambda: "to check" in wtext(), what="problems")
    wait(lambda: "damage should be" in wtext(), what="damage should be")
    g.fill(".win.on tr[data-i='0'] input[aria-label=damage]", "7")
    fits()
    shot("g-table")
    saved()
    t = read(GAME + "/loot.json")
    assert '\t\t"damage": 7' in t and '"lots"' in t, t
    text(GAME + "/big.json", '[{"id": 12345678901234567890}]')
    click(".win.on [aria-label='All tables']")
    g.wait_for_selector(".win.on .pitem:has-text('big.json')")
    click(".win.on .pitem:has-text('big.json')")
    g.wait_for_selector(".cr-problem:has-text('15 digits')")
    assert read(GAME + "/big.json") == '[{"id": 12345678901234567890}]'


@step("games: change a setting and nothing else in project.godot")
def _():
    game("settings")
    click(".win.on .pitem:has-text('project.godot')")
    g.fill(".win.on [aria-label='window/size/viewport_width']", "1280")
    click(".win.on .cr-setrow:has-text('stretch') .check")
    fits()
    shot("g-settings")
    click(".win.on button:text-is('Save 2 changes')")
    wait(lambda: read(GAME + "/project.godot") == CFG.replace("640", "1280").replace("enabled=false", "enabled=true"), what="exact edit")
    g.wait_for_selector(".win.on button:text-is('No changes')")
    text(GAME + "/project.godot", read(GAME + "/project.godot") + "\n[mine]\nx=1\n")
    g.fill(".win.on [aria-label='config/name']", 'The "Tomb"')
    click(".win.on button:text-is('Save 1 change')")
    g.wait_for_selector("dialog[open]:has-text('changed on disk')")
    errors[:] = [e for e in errors if "409" not in e]
    dlg(None, "Load it again")
    click(".win.on button:text-is('Save 1 change')")
    wait(lambda: 'config/name="The \\"Tomb\\""' in read(GAME + "/project.godot") and "[mine]" in read(GAME + "/project.godot"), what="both changes kept")


@step("games: export a game bible and keep a damaged file safe")
def _():
    game("export")
    click(".win.on button:text-is('Make Markdown')")
    g.wait_for_selector(".win.on >> text=Saved design/export/")
    f = [i for i in api("GET", "/api/fs/list?path=" + GAME + "/design/export")["items"]][0]["path"]
    b = read(f)
    for want in ("Tension curve", "## Moth", "**Choir**", "- [x] Lantern light", "locked cellar", "| art.png | CC0 |"):
        assert want in b, (want, b[-1500:])
    click(".win.on button:text-is('Make a web page')")
    wait(lambda: any(i["name"].endswith(".html") for i in api("GET", "/api/fs/list?path=" + GAME + "/design/export")["items"]), what="html")
    fits()
    shot("g-export")
    text(GAME + "/design/characters.json", '{"items": [\n {"name": "x"\n}')
    nav("Characters")
    g.wait_for_selector(".cr-problem")
    wait(lambda: "Line 3" in wtext(), what="Line 3")
    assert read(GAME + "/design/characters.json") == '{"items": [\n {"name": "x"\n}'
