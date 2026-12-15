"""The interface shows file names as text, never as markup."""
from conftest import make_wav


def test_a_file_name_with_markup_is_shown_as_text(web, tmp_path):
    evil = '<img src=x onerror="window.__ran=1">.wav'
    path = tmp_path / "evil.wav"
    make_wav(path)
    before = web.page.evaluate("state.samples.length")
    web.page.set_input_files("#audioUploadInput", files=[{
        "name": evil, "mimeType": "audio/wav", "buffer": path.read_bytes()}])
    web.page.wait_for_function(f"state.samples.length > {before}", timeout=15000)
    sid = web.page.evaluate("name => state.samples.find(s => s.name === name).id", evil)
    web.page.evaluate("id => { state.selectedIds = new Set([id]); state.activeSampleId = id; renderSelectedBatchList(); }", sid)
    web.page.evaluate("showToast(state.samples.find(s => s.id === state.activeSampleId).name, 'cyan')")
    web.page.wait_for_timeout(300)
    assert web.page.evaluate("window.__ran") is None
    assert evil in web.page.inner_text("#selectedSamplesList")
    assert web.page.locator("#selectedSamplesList img").count() == 0
