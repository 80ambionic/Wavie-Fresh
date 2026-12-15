//! Finds the local folder that a cloud app (Dropbox, iCloud Drive, Google Drive) keeps in step
//! with the cloud. Files written there are uploaded by that app.
use std::path::{Path, PathBuf};

/// The folders the search starts from.
pub struct Places {
    pub home: Option<PathBuf>,
    /// %APPDATA% on Windows.
    pub appdata: Option<PathBuf>,
    /// %LOCALAPPDATA% on Windows.
    pub local_appdata: Option<PathBuf>,
    /// Drive roots such as G:\ on Windows, where Google Drive mounts.
    pub drive_roots: Vec<PathBuf>,
}

impl Places {
    pub fn from_env() -> Self {
        let var = |name: &str| std::env::var_os(name).filter(|v| !v.is_empty()).map(PathBuf::from);
        let drive_roots = if cfg!(windows) {
            ('D'..='Z').map(|d| PathBuf::from(format!("{d}:\\"))).filter(|p| p.is_dir()).collect()
        } else {
            Vec::new()
        };
        Places {
            home: var("HOME").or_else(|| var("USERPROFILE")),
            appdata: var("APPDATA"),
            local_appdata: var("LOCALAPPDATA"),
            drive_roots,
        }
    }
}

/// The synced folder of "Dropbox", "iCloud Drive" or "Google Drive", if that app is set up here.
pub fn cloud_folder(service: &str, places: &Places) -> Option<PathBuf> {
    match service {
        "Dropbox" => dropbox(places),
        "iCloud Drive" => icloud_drive(places),
        "Google Drive" => google_drive(places),
        _ => None,
    }
}

fn first_dir(candidates: impl IntoIterator<Item = PathBuf>) -> Option<PathBuf> {
    candidates.into_iter().find(|p| p.is_dir())
}

/// Child folders of dir whose names start with prefix, sorted by name.
fn children_starting_with(dir: &Path, prefix: &str) -> Vec<PathBuf> {
    let mut found: Vec<PathBuf> = std::fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .filter(|e| e.file_name().to_string_lossy().starts_with(prefix))
        .map(|e| e.path())
        .filter(|p| p.is_dir())
        .collect();
    found.sort();
    found
}

fn dropbox(places: &Places) -> Option<PathBuf> {
    // Dropbox writes where its folder is to info.json; the personal account comes first.
    let info_files = [
        places.home.as_ref().map(|h| h.join(".dropbox").join("info.json")),
        places.appdata.as_ref().map(|a| a.join("Dropbox").join("info.json")),
        places.local_appdata.as_ref().map(|a| a.join("Dropbox").join("info.json")),
    ];
    for info in info_files.into_iter().flatten() {
        let Ok(text) = std::fs::read_to_string(&info) else { continue };
        let Ok(json) = serde_json::from_str::<serde_json::Value>(&text) else { continue };
        let paths = ["personal", "business"]
            .into_iter()
            .filter_map(|account| json.get(account)?.get("path")?.as_str().map(PathBuf::from));
        if let Some(dir) = first_dir(paths) {
            return Some(dir);
        }
    }
    let home = places.home.as_ref()?;
    first_dir([home.join("Library").join("CloudStorage").join("Dropbox")])
        .or_else(|| children_starting_with(&home.join("Library").join("CloudStorage"), "Dropbox").into_iter().next())
        .or_else(|| first_dir([home.join("Dropbox")]))
}

fn icloud_drive(places: &Places) -> Option<PathBuf> {
    let home = places.home.as_ref()?;
    first_dir([
        home.join("Library").join("Mobile Documents").join("com~apple~CloudDocs"),
        home.join("iCloudDrive"),
    ])
}

fn google_drive(places: &Places) -> Option<PathBuf> {
    if let Some(home) = places.home.as_ref() {
        for account in children_starting_with(&home.join("Library").join("CloudStorage"), "GoogleDrive") {
            if let Some(dir) = first_dir([account.join("My Drive")]) {
                return Some(dir);
            }
        }
    }
    // Google Drive for desktop on Windows mounts as a drive letter (G: by default).
    if let Some(dir) = first_dir(places.drive_roots.iter().map(|root| root.join("My Drive"))) {
        return Some(dir);
    }
    first_dir(places.home.iter().map(|h| h.join("Google Drive")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("wf-cloud-{}-{}", name, std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn places(home: &std::path::Path) -> Places {
        Places { home: Some(home.to_path_buf()), appdata: None, local_appdata: None, drive_roots: vec![] }
    }

    #[test]
    fn nothing_installed_finds_nothing() {
        let home = scratch("none");
        for service in ["Dropbox", "iCloud Drive", "Google Drive", "Box"] {
            assert_eq!(cloud_folder(service, &places(&home)), None, "{service}");
        }
    }

    #[test]
    fn dropbox_uses_the_path_in_info_json() {
        let home = scratch("dbx-info");
        let synced = home.join("Elsewhere").join("My Dropbox");
        fs::create_dir_all(&synced).unwrap();
        fs::create_dir_all(home.join(".dropbox")).unwrap();
        let info = serde_json::json!({ "personal": { "path": synced.to_string_lossy() } });
        fs::write(home.join(".dropbox/info.json"), info.to_string()).unwrap();
        fs::create_dir_all(home.join("Dropbox")).unwrap(); // a decoy: info.json wins
        assert_eq!(cloud_folder("Dropbox", &places(&home)), Some(synced));
    }

    #[test]
    fn dropbox_on_a_mac_with_file_provider() {
        let home = scratch("dbx-cs");
        let synced = home.join("Library/CloudStorage/Dropbox");
        fs::create_dir_all(&synced).unwrap();
        assert_eq!(cloud_folder("Dropbox", &places(&home)), Some(synced));
    }

    #[test]
    fn dropbox_info_json_in_windows_appdata() {
        let home = scratch("dbx-win");
        let appdata = home.join("AppData/Roaming");
        let synced = home.join("D/Dropbox (Studio)");
        fs::create_dir_all(appdata.join("Dropbox")).unwrap();
        fs::create_dir_all(&synced).unwrap();
        let info = serde_json::json!({ "business": { "path": synced.to_string_lossy() } });
        fs::write(appdata.join("Dropbox/info.json"), info.to_string()).unwrap();
        let p = Places { appdata: Some(appdata), ..places(&home) };
        assert_eq!(cloud_folder("Dropbox", &p), Some(synced));
    }

    #[test]
    fn icloud_drive_on_mac_and_windows() {
        let mac = scratch("icloud-mac");
        let docs = mac.join("Library/Mobile Documents/com~apple~CloudDocs");
        fs::create_dir_all(&docs).unwrap();
        assert_eq!(cloud_folder("iCloud Drive", &places(&mac)), Some(docs));

        let win = scratch("icloud-win");
        fs::create_dir_all(win.join("iCloudDrive")).unwrap();
        assert_eq!(cloud_folder("iCloud Drive", &places(&win)), Some(win.join("iCloudDrive")));
    }

    #[test]
    fn google_drive_my_drive_on_a_mac() {
        let home = scratch("gd-mac");
        let account = home.join("Library/CloudStorage/GoogleDrive-me@example.com");
        fs::create_dir_all(account.join("Shared drives")).unwrap();
        fs::create_dir_all(account.join("My Drive")).unwrap();
        assert_eq!(cloud_folder("Google Drive", &places(&home)), Some(account.join("My Drive")));
    }

    #[test]
    fn google_drive_letter_on_windows() {
        let home = scratch("gd-win");
        let g = home.join("G");
        fs::create_dir_all(g.join("My Drive")).unwrap();
        let p = Places { drive_roots: vec![home.join("E"), g.clone()], ..places(&home) };
        assert_eq!(cloud_folder("Google Drive", &p), Some(g.join("My Drive")));
    }
}
