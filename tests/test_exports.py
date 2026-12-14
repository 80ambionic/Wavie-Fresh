"""Export: single WAV, batch packs, cloud folders and DAW drag, in the web app and the desktop app."""
import io
import re
import zipfile

from conftest import make_wav, read_wav

RESERVED = re.compile(r'[<>:"|?*\x00-\x1f]')


# --- Web app ------------------------------------------------------------------------------------

def test_web_single_export_of_an_untouched_sample_is_the_original_file(web, tmp_path):
    original = make_wav(tmp_path / "Pad_Stereo24.wav", channels=2, sampwidth=3)
    [sid] = web.load(tmp_path / "Pad_Stereo24.wav")
    web.select([sid])
    with web.page.expect_download() as dl:
        web.page.click("#downloadSingleWavBtn")
    assert dl.value.suggested_filename == "Pad_Stereo24.wav"
    assert open(dl.value.path(), "rb").read() == original  # lossless: no re-encode to 16-bit mono


def test_web_single_export_of_a_pitched_sample_keeps_both_channels_at_24_bit(web, tmp_path):
    make_wav(tmp_path / "Lead_Stereo.wav", seconds=0.6, channels=2, sampwidth=2)
    [sid] = web.load(tmp_path / "Lead_Stereo.wav")
    web.select([sid])
    web.page.evaluate("state.pitchSemitones = 12")  # an octave up: half as long
    with web.page.expect_download() as dl:
        web.page.click("#downloadSingleWavBtn")
    info = read_wav(open(dl.value.path(), "rb").read())
    assert info["channels"] == 2
    assert info["bits"] == 24
    assert info["rate"] == 48000
    assert abs(info["frames"] - 0.3 * 48000) < 48000 * 0.02


def test_web_batch_export_downloads_one_zip_holding_every_selected_wav(web, tmp_path):
    make_wav(tmp_path / "Kick_A.wav")
    make_wav(tmp_path / "Snare_B.wav", freq=330)
    ids = web.load(tmp_path / "Kick_A.wav", tmp_path / "Snare_B.wav") + web.ids_of_demo(6)
    web.select(ids)
    with web.page.expect_download() as dl:
        web.page.click('.export-dest-btn[data-dest="Local Storage"]')
    assert dl.value.suggested_filename.endswith(".zip")
    z = zipfile.ZipFile(io.BytesIO(open(dl.value.path(), "rb").read()))
    wavs = [n for n in z.namelist() if n.endswith(".wav")]
    assert len(wavs) == 8  # every selected sample, not just the first six
    for name in wavs:
        assert "/" in name  # organized into folders by the rule
        read_wav(z.read(name))  # each one is a valid WAV
    web.wait_idle()
    assert web.toasts()[-1][1] == "emerald"


# --- Desktop app (Tauri) ------------------------------------------------------------------------

def test_desktop_single_export_saves_where_the_owner_chose(desktop, tmp_path):
    original = make_wav(tmp_path / "Kick_808.wav", channels=2, sampwidth=3)
    [sid] = desktop.load(tmp_path / "Kick_808.wav")
    desktop.select([sid])
    desktop.page.evaluate("window.__nextSave = '/out/My Kick.wav'")
    desktop.page.click("#downloadSingleWavBtn")
    desktop.page.wait_for_function("'/out/My Kick.wav' in window.__files", timeout=10000)
    assert bytes(desktop.files()["/out/My Kick.wav"]) == original
    assert desktop.calls("dialog.save")


def test_desktop_single_export_cancelled_writes_nothing(desktop, tmp_path):
    make_wav(tmp_path / "Kick_808.wav")
    [sid] = desktop.load(tmp_path / "Kick_808.wav")
    desktop.select([sid])
    desktop.page.evaluate("window.__nextSave = null")
    before = len(desktop.toasts())
    desktop.page.click("#downloadSingleWavBtn")
    desktop.page.wait_for_timeout(800)
    assert desktop.files() == {}
    assert not any(color == "emerald" for _, color in desktop.toasts()[before:])


def test_desktop_batch_export_writes_every_file_and_never_overwrites(desktop, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    make_wav(tmp_path / "a" / "Kick Same.wav", freq=60)
    make_wav(tmp_path / "b" / "Kick Same.wav", freq=70)  # same name, different sound
    ids = desktop.load(tmp_path / "a" / "Kick Same.wav", tmp_path / "b" / "Kick Same.wav")
    assert len(ids) == 2
    desktop.select(ids)
    desktop.page.evaluate("window.__nextOpen = '/Exports'")
    desktop.page.click('.export-dest-btn[data-dest="Local Storage"]')
    desktop.wait_idle()
    written = [p for p in desktop.files() if p.startswith("/Exports/")]
    assert len(written) == 2, written  # the second one is numbered, not written over the first
    assert len(set(written)) == 2
    for p in written:
        assert read_wav(bytes(desktop.files()[p]))["channels"] == 2


def test_desktop_batch_export_keeps_files_already_in_the_folder(desktop, tmp_path):
    make_wav(tmp_path / "Kick_Keep.wav")
    [sid] = desktop.load(tmp_path / "Kick_Keep.wav")
    desktop.select([sid])
    # What the first export would write, already there from an earlier export.
    desktop.page.evaluate("window.__nextOpen = '/Exports'")
    desktop.page.click('.export-dest-btn[data-dest="Local Storage"]')
    desktop.wait_idle()
    first = [p for p in desktop.files() if p.startswith("/Exports/")]
    desktop.page.click('.export-dest-btn[data-dest="Local Storage"]')
    desktop.wait_idle()
    after = [p for p in desktop.files() if p.startswith("/Exports/")]
    assert len(first) == 1 and len(after) == 2


def test_desktop_batch_export_reports_failures_honestly(desktop, tmp_path):
    make_wav(tmp_path / "Kick_Fine.wav")
    make_wav(tmp_path / "Snare_Broken.wav", freq=330)
    ids = desktop.load(tmp_path / "Kick_Fine.wav", tmp_path / "Snare_Broken.wav")
    desktop.select(ids)
    desktop.page.evaluate("window.__nextOpen = '/Exports'; window.__failWrite = 'Snare_Broken'")
    desktop.page.click('.export-dest-btn[data-dest="Local Storage"]')
    desktop.wait_idle()
    message, color = desktop.toasts()[-1]
    assert color != "emerald"
    assert "1 of 2" in message
    assert desktop.page.evaluate("state.exportLogs[0].status") != "EXPORTED"
    assert any(p.endswith("Kick_Fine.wav") for p in desktop.files())


def test_desktop_export_names_are_safe_on_windows_and_mac(desktop, tmp_path):
    make_wav(tmp_path / "Kick: Big? Boom.wav")
    [sid] = desktop.load(tmp_path / "Kick: Big? Boom.wav")
    desktop.select([sid])
    desktop.page.evaluate("window.__nextOpen = 'C:\\\\Exports'")
    desktop.page.click('.export-dest-btn[data-dest="Local Storage"]')
    desktop.wait_idle()
    [path] = list(desktop.files())
    assert path.startswith("C:/Exports/")
    assert not RESERVED.search(path[len("C:/Exports/"):])


def test_desktop_cloud_export_writes_into_the_services_folder(desktop, tmp_path):
    make_wav(tmp_path / "Kick_Cloud.wav")
    [sid] = desktop.load(tmp_path / "Kick_Cloud.wav")
    desktop.select([sid])
    desktop.page.evaluate("window.__cloud = { 'Dropbox': '/Users/me/Dropbox' }")
    desktop.page.click('.export-dest-btn[data-dest="Dropbox"]')
    desktop.wait_idle()
    written = list(desktop.files())
    assert len(written) == 1 and written[0].startswith("/Users/me/Dropbox/Wavie Fresh/")
    assert desktop.page.evaluate("state.exportLogs[0]")["status"] == "EXPORTED"


def test_desktop_cloud_export_without_the_service_says_so_and_writes_nothing(desktop, tmp_path):
    make_wav(tmp_path / "Kick_Cloud.wav")
    [sid] = desktop.load(tmp_path / "Kick_Cloud.wav")
    desktop.select([sid])
    logs_before = desktop.page.evaluate("state.exportLogs.length")
    desktop.page.click('.export-dest-btn[data-dest="Google Drive"]')
    desktop.page.wait_for_timeout(800)
    assert desktop.files() == {}
    assert "Google Drive" in desktop.toasts()[-1][0]
    assert desktop.toasts()[-1][1] != "emerald"
    assert desktop.page.evaluate("state.exportLogs.length") == logs_before  # no pretend "SYNCED"


def test_desktop_drag_to_daw_stages_the_pitched_wav_as_a_file(desktop, tmp_path):
    make_wav(tmp_path / "Lead_Drag.wav", channels=2, sampwidth=2)
    [sid] = desktop.load(tmp_path / "Lead_Drag.wav")
    desktop.select([sid])
    desktop.page.evaluate("state.pitchSemitones = 2")
    desktop.page.dispatch_event("#dawDragHandle", "mousedown")
    desktop.page.wait_for_function("window.__calls.some(c => c[0] === 'drag.startDrag')", timeout=10000)
    [[_, opts]] = desktop.calls("drag.startDrag")
    staged = opts["item"][0]
    assert staged in desktop.files()
    assert read_wav(bytes(desktop.files()[staged]))["channels"] == 2
    assert not desktop.calls("invoke:stage_temp_wav")  # no giant number arrays over IPC
