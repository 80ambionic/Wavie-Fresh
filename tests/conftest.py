"""Test harness: Wavie Fresh (dist/index.html) in headless Chrome, as the web app or with a
simulated Tauri desktop shell (window.__TAURI__) that keeps written files in memory.

Run:  python3 -m pytest tests -q        (needs Python Playwright and Google Chrome)
"""
import io
import math
import pathlib
import struct
import wave

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = (ROOT / "dist" / "index.html").as_uri()

# A desktop shell good enough for the export paths: dialogs answer what the test set, the file
# system is a dictionary, every call is recorded.
FAKE_TAURI = r"""
(() => {
  const files = {};              // path -> Uint8Array
  const calls = [];
  window.__files = files;
  window.__calls = calls;
  window.__nextOpen = null;      // what dialog.open answers
  window.__nextSave = null;      // what dialog.save answers
  window.__cloud = {};           // service -> folder, for the cloud_folder command
  window.__failWrite = null;     // a substring: writeFile fails for paths containing it
  const rec = (name, args) => calls.push([name, args]);
  const norm = p => String(p).replace(/\\/g, '/');
  window.__TAURI__ = {
    core: {
      invoke: async (cmd, args) => {
        rec('invoke:' + cmd, args);
        if (cmd === 'cloud_folder') return window.__cloud[args.service] ?? null;
        if (cmd === 'analyze_audio_folder') return [];
        if (cmd === 'stage_temp_wav') return '/tmp/WavieFresh/' + args.filename;
        return null;
      },
    },
    dialog: {
      open: async (o) => { rec('dialog.open', o); return window.__nextOpen; },
      save: async (o) => { rec('dialog.save', o); return window.__nextSave; },
    },
    fs: {
      readFile: async (p) => {
        rec('fs.readFile', p);
        const f = files[norm(p)];
        if (!f) throw new Error('No such file: ' + p);
        return new Uint8Array(f);
      },
      writeFile: async (p, data) => {
        rec('fs.writeFile', p);
        if (window.__failWrite && norm(p).includes(window.__failWrite)) throw new Error('Permission denied: ' + p);
        files[norm(p)] = new Uint8Array(data);
      },
      mkdir: async (p, o) => { rec('fs.mkdir', p); },
      exists: async (p) => norm(p) in files,
      readDir: async () => [],
    },
    path: {
      tempDir: async () => '/tmp',
      documentDir: async () => '/docs',
      join: async (...parts) => parts.join('/').replace(/\/+/g, '/'),
    },
    drag: { startDrag: async (o) => { rec('drag.startDrag', o); } },
    sql: { load: async () => ({ execute: async () => ({ rowsAffected: 0 }), select: async () => [] }) },
    process: { relaunch: async () => {} },
  };
})();
"""

CAPTURE_TOASTS = """
window.__toasts = [];
const original = window.showToast;
window.showToast = (message, color) => { window.__toasts.push([String(message), color]); return original(message, color); };
"""


def make_wav(path, seconds=0.5, rate=48000, channels=2, sampwidth=3, freq=220.0, seed=0):
    """A sine (left) and its octave (right), so the two channels differ."""
    n = int(seconds * rate)
    full = 2 ** (8 * sampwidth - 1) - 1
    frames = bytearray()
    for i in range(n):
        for c in range(channels):
            v = 0.5 * math.sin(2 * math.pi * freq * (c + 1) * i / rate + seed)
            s = int(v * full)
            frames += s.to_bytes(sampwidth, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sampwidth)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return pathlib.Path(path).read_bytes()


def read_wav(data: bytes):
    with wave.open(io.BytesIO(data), "rb") as w:
        return {"channels": w.getnchannels(), "bits": 8 * w.getsampwidth(), "rate": w.getframerate(),
                "frames": w.getnframes()}


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])
        yield b
        b.close()


class App:
    def __init__(self, page):
        self.page = page

    def load(self, *paths):
        names = [pathlib.Path(p).name for p in paths]
        before = self.page.evaluate("state.samples.length")
        self.page.set_input_files("#audioUploadInput", [str(p) for p in paths])
        self.page.wait_for_function(f"state.samples.length >= {before + len(paths)}", timeout=15000)
        return self.page.evaluate(
            "names => state.samples.filter(s => names.includes(s.name)).map(s => s.id)", names)

    def select(self, ids):
        self.page.evaluate("ids => { state.selectedIds = new Set(ids); state.activeSampleId = ids[0]; }", ids)

    def ids_of_demo(self, count):
        return self.page.evaluate(f"state.samples.filter(s => !s.isUserUploaded).slice(0, {count}).map(s => s.id)")

    def toasts(self):
        return self.page.evaluate("window.__toasts")

    def files(self):
        return self.page.evaluate("Object.fromEntries(Object.entries(window.__files).map(([k, v]) => [k, Array.from(v)]))")

    def calls(self, prefix=""):
        return [c for c in self.page.evaluate("window.__calls") if c[0].startswith(prefix)]

    def wait_idle(self):
        self.page.wait_for_function("document.getElementById('syncProgressBox').classList.contains('hidden')", timeout=20000)


IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Mobile/15E148")


def open_app(browser, desktop, iphone=False):
    if iphone:
        page = browser.new_page(viewport={"width": 390, "height": 844}, user_agent=IPHONE_UA,
                                is_mobile=True, has_touch=True)
    else:
        page = browser.new_page(viewport={"width": 1400, "height": 900}, accept_downloads=True)
    if desktop:
        page.add_init_script(FAKE_TAURI)
    page.goto(INDEX)
    page.wait_for_function("state.samples.length > 0", timeout=15000)
    page.wait_for_timeout(300)
    page.evaluate(CAPTURE_TOASTS)
    return App(page)


@pytest.fixture
def web(browser):
    app = open_app(browser, desktop=False)
    yield app
    app.page.close()


@pytest.fixture
def desktop(browser):
    app = open_app(browser, desktop=True)
    yield app
    app.page.close()


@pytest.fixture
def iphone(browser):
    """The iPhone app: the Tauri shell inside an iPhone-sized WebKit view."""
    app = open_app(browser, desktop=True, iphone=True)
    yield app
    app.page.close()
