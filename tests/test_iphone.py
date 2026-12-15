"""On iPhone there are no folder pickers, no DAW and no desktop cloud folders: exports go to the
app's Documents folder, which the Files app shows under On My iPhone > Wavie Fresh."""
from conftest import make_wav, read_wav


def test_export_wav_saves_into_documents_without_a_dialog(iphone, tmp_path):
    original = make_wav(tmp_path / "Kick 808.wav")
    (sid,) = iphone.load(tmp_path / "Kick 808.wav")
    iphone.select([sid])
    iphone.page.click("#downloadSingleWavBtn")
    iphone.page.wait_for_function("Object.keys(window.__files).some(p => p.startsWith('/docs/'))", timeout=10000)
    assert iphone.calls("dialog") == []
    assert bytes(iphone.files()["/docs/Kick 808.wav"]) == original
    message, color = iphone.toasts()[-1]
    assert color == "emerald" and "Files app" in message


def test_batch_export_goes_to_documents_without_a_picker(iphone, tmp_path):
    make_wav(tmp_path / "Kick A.wav")
    make_wav(tmp_path / "Snare B.wav", freq=440)
    ids = iphone.load(tmp_path / "Kick A.wav", tmp_path / "Snare B.wav")
    iphone.select(ids)
    iphone.page.evaluate("executeBatchExport('Local Storage')")
    iphone.wait_idle()
    written = [p for p in iphone.files() if p.endswith(".wav")]
    assert len(written) == 2 and all(p.startswith("/docs/") for p in written)
    assert iphone.calls("dialog") == []
    assert read_wav(bytes(iphone.files()[written[0]]))["channels"] == 2


def test_desktop_only_controls_are_hidden(iphone):
    for selector in ["#dawDragHandle", "#scanFolderBtn",
                     '[data-dest="Dropbox"]', '[data-dest="iCloud Drive"]', '[data-dest="Google Drive"]']:
        assert not iphone.page.is_visible(selector), selector
    assert iphone.page.is_visible('[data-dest="Local Storage"]')
    assert iphone.page.is_visible("#downloadSingleWavBtn")
    width = iphone.page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"page is {width}px wide on a 390px phone"
