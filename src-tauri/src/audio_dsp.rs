use serde::Serialize;
use std::fs;
use std::path::Path;

#[derive(Debug, Serialize, Clone)]
pub struct AnalyzedSample {
    pub name: String,
    pub file_path: String,
    pub category: String,
    pub musical_key: String,
    pub bpm: f64,
    pub duration_sec: f64,
    pub map_x: f64,
    pub map_y: f64,
}

fn decode_wav_mono(bytes: &[u8]) -> Option<(u32, Vec<f32>)> {
    if bytes.len() < 44 || &bytes[0..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return None;
    }
    let mut pos = 12;
    let mut audio_format = 1u16;
    let mut num_channels = 1u16;
    let mut sample_rate = 44100u32;
    let mut bits_per_sample = 16u16;
    let mut data_slice: Option<&[u8]> = None;

    while pos + 8 <= bytes.len() {
        let chunk_id = &bytes[pos..pos + 4];
        let chunk_size = u32::from_le_bytes(bytes[pos + 4..pos + 8].try_into().ok()?) as usize;
        let chunk_start = pos + 8;
        let chunk_end = chunk_start.saturating_add(chunk_size).min(bytes.len());

        if chunk_id == b"fmt " && chunk_end - chunk_start >= 16 {
            audio_format = u16::from_le_bytes([bytes[chunk_start], bytes[chunk_start + 1]]);
            num_channels = u16::from_le_bytes([bytes[chunk_start + 2], bytes[chunk_start + 3]]);
            sample_rate = u32::from_le_bytes(bytes[chunk_start + 4..chunk_start + 8].try_into().ok()?);
            bits_per_sample = u16::from_le_bytes([bytes[chunk_start + 14], bytes[chunk_start + 15]]);
        } else if chunk_id == b"data" {
            data_slice = Some(&bytes[chunk_start..chunk_end]);
            break;
        }
        pos = chunk_end + (chunk_size % 2);
    }

    let data = data_slice?;
    let channels = (num_channels.max(1)) as usize;
    let bytes_per_sample = (bits_per_sample / 8).max(1) as usize;
    let frame_size = channels * bytes_per_sample;
    if frame_size == 0 { return None; }

    let frame_count = data.len() / frame_size;
    let mut mono = Vec::with_capacity(frame_count);
    for f in 0..frame_count {
        let base = f * frame_size;
        let sample_val = match (audio_format, bits_per_sample) {
            (1, 16) => i16::from_le_bytes([data[base], data[base + 1]]) as f32 / 32768.0,
            (1, 24) => {
                let b0 = data[base] as i32;
                let b1 = (data[base + 1] as i32) << 8;
                let b2 = (data[base + 2] as i8 as i32) << 16;
                (b0 | b1 | b2) as f32 / 8388608.0
            }
            (1, 32) => i32::from_le_bytes([data[base], data[base + 1], data[base + 2], data[base + 3]]) as f32 / 2147483648.0,
            (3, 32) => f32::from_le_bytes([data[base], data[base + 1], data[base + 2], data[base + 3]]),
            _ => 0.0,
        };
        mono.push(sample_val.clamp(-1.0, 1.0));
    }
    Some((sample_rate, mono))
}

fn estimate_bpm(samples: &[f32], sample_rate: u32, filename: &str) -> f64 {
    let lower = filename.to_lowercase();
    for bpm_cand in 70..=178 {
        if lower.contains(&bpm_cand.to_string()) { return bpm_cand as f64; }
    }
    let duration = samples.len() as f64 / sample_rate.max(1) as f64;
    if duration < 1.2 { return 128.0; }
    let hop = (sample_rate / 100).max(1) as usize;
    let env: Vec<f32> = samples.chunks(hop).map(|c| c.iter().map(|s| s.abs()).sum::<f32>() / c.len() as f32).collect();
    if env.len() < 120 { return 128.0; }
    let mut best_lag = 47usize;
    let mut best_corr = -1.0f32;
    for lag in 36..=75 {
        let mut corr = 0.0f32;
        for i in 0..(env.len() - lag) { corr += env[i] * env[i + lag]; }
        if corr > best_corr { best_corr = corr; best_lag = lag; }
    }
    (6000.0 / best_lag as f64).round().clamp(75.0, 175.0)
}

fn detect_key_from_name(filename: &str) -> String {
    let lower = filename.to_lowercase();
    for (pat, label) in [
        ("f#maj", "F# maj"), ("f# maj", "F# maj"), ("a#min", "A# min"), ("bbmin", "A# min"),
        ("cmin", "C min"), ("c min", "C min"), ("dmin", "D min"), ("d min", "D min"),
        ("emin", "E min"), ("e min", "E min"), ("fmin", "F min"), ("f min", "F min"),
        ("gmin", "G min"), ("g min", "G min"), ("amin", "A min"), ("a min", "A min"),
    ] {
        if lower.contains(pat) { return label.to_string(); }
    }
    "C min".to_string()
}

pub fn analyze_wav_file(path: &Path, index: usize) -> Option<AnalyzedSample> {
    let name = path.file_name()?.to_str()?.to_string();
    let bytes = fs::read(path).ok()?;
    let (sample_rate, mono) = decode_wav_mono(&bytes)?;
    if mono.is_empty() { return None; }
    let duration_sec = mono.len() as f64 / sample_rate.max(1) as f64;
    let mut zcr = 0usize;
    let mut rms_sum = 0.0f64;
    for i in 1..mono.len() {
        if (mono[i] >= 0.0 && mono[i - 1] < 0.0) || (mono[i] < 0.0 && mono[i - 1] >= 0.0) { zcr += 1; }
        let v = mono[i] as f64;
        rms_sum += v * v;
    }
    let brightness = (zcr as f64 / mono.len() as f64).clamp(0.0, 1.0);
    let rms_weight = (rms_sum / mono.len() as f64).sqrt().clamp(0.0, 1.0);
    let lower = name.to_lowercase();
    let (category, cx, cy) = if lower.contains("kick") || lower.contains("bd_") { ("Kicks", 0.22, 0.76) }
        else if lower.contains("bass") || lower.contains("808") || lower.contains("sub") { ("Bass", 0.34, 0.84) }
        else if lower.contains("snare") || lower.contains("clap") || lower.contains("rim") { ("Snares", 0.56, 0.54) }
        else if lower.contains("hat") || lower.contains("hh_") || lower.contains("cym") || lower.contains("shaker") { ("Hi-Hats", 0.82, 0.24) }
        else if lower.contains("pad") || lower.contains("atmos") || lower.contains("drone") { ("Pads", 0.30, 0.28) }
        else if lower.contains("fx") || lower.contains("riser") || lower.contains("sweep") || lower.contains("zap") { ("FX", 0.80, 0.72) }
        else if lower.contains("synth") || lower.contains("lead") || lower.contains("pluck") || lower.contains("arp") { ("Synths", 0.64, 0.32) }
        else if brightness > 0.34 && duration_sec < 0.45 { ("Hi-Hats", 0.82, 0.24) }
        else if brightness < 0.09 && duration_sec < 0.9 { ("Kicks", 0.22, 0.76) }
        else if duration_sec > 1.35 && rms_weight < 0.28 { ("Pads", 0.30, 0.28) }
        else { ("Synths", 0.64, 0.32) };

    let angle = (index as f64) * 2.39996;
    let radius = 0.045 + ((index % 6) as f64 / 6.0) * 0.085;
    let map_x = (cx + angle.cos() * radius + (brightness - 0.2) * 0.16).clamp(0.06, 0.94);
    let map_y = (cy + angle.sin() * radius + (rms_weight - 0.25) * 0.15).clamp(0.06, 0.94);

    Some(AnalyzedSample {
        name: name.clone(),
        file_path: path.to_string_lossy().to_string(),
        category: category.to_string(),
        musical_key: detect_key_from_name(&name),
        bpm: estimate_bpm(&mono, sample_rate, &name),
        duration_sec,
        map_x,
        map_y,
    })
}

pub fn scan_directory_recursive(dir: &Path, results: &mut Vec<AnalyzedSample>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let path = entry.path();
        // Symlinked folders are skipped so a link that loops back can't recurse forever.
        let is_link = entry.file_type().map(|t| t.is_symlink()).unwrap_or(false);
        if path.is_dir() { if !is_link { scan_directory_recursive(&path, results); } }
        else if let Some(ext) = path.extension().and_then(|e| e.to_str()) {
            if ext.eq_ignore_ascii_case("wav") {
                if let Some(analyzed) = analyze_wav_file(&path, results.len()) { results.push(analyzed); }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wav(channels: u16, bits: u16, rate: u32, frames: &[Vec<i32>]) -> Vec<u8> {
        let bps = (bits / 8) as usize;
        let mut data = Vec::new();
        for frame in frames {
            for &v in frame {
                data.extend_from_slice(&v.to_le_bytes()[..bps]);
            }
        }
        let mut out = Vec::new();
        out.extend_from_slice(b"RIFF");
        out.extend_from_slice(&(36 + data.len() as u32).to_le_bytes());
        out.extend_from_slice(b"WAVEfmt ");
        out.extend_from_slice(&16u32.to_le_bytes());
        out.extend_from_slice(&1u16.to_le_bytes());
        out.extend_from_slice(&channels.to_le_bytes());
        out.extend_from_slice(&rate.to_le_bytes());
        out.extend_from_slice(&(rate * channels as u32 * bps as u32).to_le_bytes());
        out.extend_from_slice(&(channels * bits / 8).to_le_bytes());
        out.extend_from_slice(&bits.to_le_bytes());
        out.extend_from_slice(b"data");
        out.extend_from_slice(&(data.len() as u32).to_le_bytes());
        out.extend_from_slice(&data);
        out
    }

    #[test]
    fn decodes_24_bit_stereo_from_the_left_channel() {
        let bytes = wav(2, 24, 48000, &[vec![4_194_304, 0], vec![-4_194_304, 0]]);
        let (rate, mono) = decode_wav_mono(&bytes).unwrap();
        assert_eq!(rate, 48000);
        assert_eq!(mono, vec![0.5, -0.5]);
    }

    #[test]
    fn scans_wavs_in_subfolders_and_skips_other_files() {
        let dir = std::env::temp_dir().join(format!("wf-dsp-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(dir.join("Drums/Kicks")).unwrap();
        let frames: Vec<Vec<i32>> = (0..4800).map(|i| vec![((i % 100) as i32 - 50) * 300]).collect();
        fs::write(dir.join("Drums/Kicks/Kick 120bpm Amin.wav"), wav(1, 16, 48000, &frames)).unwrap();
        fs::write(dir.join("Drums/._Kick 120bpm Amin.wav"), b"\x00\x05\x16\x07 not audio").unwrap();
        fs::write(dir.join("notes.txt"), b"hi").unwrap();
        let mut found = Vec::new();
        scan_directory_recursive(&dir, &mut found);
        assert_eq!(found.len(), 1);
        let s = &found[0];
        assert_eq!(s.name, "Kick 120bpm Amin.wav");
        assert_eq!(s.category, "Kicks");
        assert_eq!(s.musical_key, "A min");
        assert_eq!(s.bpm, 120.0);
        assert!((s.duration_sec - 0.1).abs() < 1e-9);
    }
}
