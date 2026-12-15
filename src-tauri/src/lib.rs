mod audio_dsp;
mod cloud;

/// Scans a folder and its subfolders for WAV files and analyses each one (category, key, BPM,
/// length and its place on the map). Runs off the main thread so the window stays responsive.
#[tauri::command]
async fn analyze_audio_folder(folder_path: String) -> Result<Vec<audio_dsp::AnalyzedSample>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut found = Vec::new();
        audio_dsp::scan_directory_recursive(std::path::Path::new(&folder_path), &mut found);
        found
    })
    .await
    .map_err(|e| e.to_string())
}

/// The local folder that "Dropbox", "iCloud Drive" or "Google Drive" keeps in sync, or None when
/// that app isn't set up on this computer. Exports written there are uploaded by the app itself.
#[tauri::command]
fn cloud_folder(service: String) -> Option<String> {
    if cfg!(mobile) {
        return None;
    }
    cloud::cloud_folder(&service, &cloud::Places::from_env()).map(|p| p.to_string_lossy().into_owned())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let builder = tauri::Builder::default();
    #[cfg(desktop)]
    let builder = builder.plugin(tauri_plugin_drag::init());
    builder
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_sql::Builder::default().build())
        .invoke_handler(tauri::generate_handler![analyze_audio_folder, cloud_folder])
        .run(tauri::generate_context!())
        .expect("error while running Wavie Fresh");
}
