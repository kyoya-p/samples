use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::{SystemTime, UNIX_EPOCH};

use regex_lite::Regex;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct HistoryEntry {
    pub ts: String,
    pub cwd: String,
    pub cmd: String,
    #[serde(rename = "exitCode")]
    pub exit_code: i32,
    #[serde(rename = "durationMs")]
    pub duration_ms: u64,
}

/// Convert UNIX epoch time to UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SS.sssZ`) using
/// Howard Hinnant's civil-from-days algorithm without external dependencies.
pub fn now_iso8601() -> String {
    let dur = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let secs = dur.as_secs() as i64;
    let millis = dur.subsec_millis();

    let days = secs.div_euclid(86_400);
    let rem = secs.rem_euclid(86_400);
    let hour = rem / 3600;
    let minute = (rem % 3600) / 60;
    let second = rem % 60;

    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = y + if month <= 2 { 1 } else { 0 };

    format!(
        "{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}.{millis:03}Z"
    )
}

pub fn home_dir() -> PathBuf {
    std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
}

pub fn get_data_dir() -> PathBuf {
    if let Some(dir) = std::env::var_os("AGSHELL_HOME") {
        if !dir.is_empty() {
            return PathBuf::from(dir);
        }
    }
    home_dir().join(".agshell")
}

pub fn get_agshell_history_path(data_dir: &Path) -> PathBuf {
    data_dir.join("history.jsonl")
}

pub fn find_external_history_paths() -> Vec<PathBuf> {
    let home = home_dir();
    let mut candidates = Vec::new();

    if cfg!(windows) {
        let app_data = std::env::var_os("APPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("AppData").join("Roaming"));
        candidates.push(
            app_data
                .join("Microsoft")
                .join("Windows")
                .join("PowerShell")
                .join("PSReadLine")
                .join("ConsoleHost_history.txt"),
        );
    }
    candidates.push(home.join(".bash_history"));
    candidates.push(home.join(".zsh_history"));

    candidates.into_iter().filter(|p| p.is_file()).collect()
}

/// Redact obvious inline secrets/tokens before sending commands to `agy -p`.
pub fn sanitize_for_prompt(cmd: &str) -> String {
    static RE_OAUTH: OnceLock<Regex> = OnceLock::new();
    static RE_KV: OnceLock<Regex> = OnceLock::new();
    static RE_FLAG: OnceLock<Regex> = OnceLock::new();
    static RE_BEARER: OnceLock<Regex> = OnceLock::new();

    let re_oauth = RE_OAUTH.get_or_init(|| Regex::new(r"(?i)(oauth2:)[^\s@'\x22]+").unwrap());
    let re_kv = RE_KV.get_or_init(|| {
        Regex::new(r"(?i)(\b(?:password|passwd|pwd|token|secret|api_?key|authorization)\s*[=:]\s*)([^\s'\x22]+|'[^']*'|\x22[^\x22]*\x22)").unwrap()
    });
    let re_flag = RE_FLAG.get_or_init(|| {
        Regex::new(r"(?i)(--?(?:password|token|secret|api-?key)\s+)([^\s'\x22]+|'[^']*'|\x22[^\x22]*\x22)").unwrap()
    });
    let re_bearer =
        RE_BEARER.get_or_init(|| Regex::new(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+").unwrap());

    let s = re_oauth.replace_all(cmd, "${1}***");
    let s = re_kv.replace_all(&s, "${1}***");
    let s = re_flag.replace_all(&s, "${1}***");
    let s = re_bearer.replace_all(&s, "${1}***");
    s.into_owned()
}

fn parse_external_line(line: &str) -> String {
    let trimmed = line.trim();
    if trimmed.is_empty() {
        return String::new();
    }
    if let Some(rest) = trimmed.strip_prefix(':') {
        if let Some(semi) = rest.find(';') {
            let meta = &rest[..semi];
            if meta.split(':').all(|part| part.trim().chars().all(|c| c.is_ascii_digit())) {
                return rest[semi + 1..].trim().to_string();
            }
        }
    }
    trimmed.to_string()
}

pub fn load_external_history(limit: usize, paths: &[PathBuf]) -> Vec<String> {
    let mut collected = Vec::new();
    for path in paths {
        let Ok(content) = fs::read_to_string(path) else {
            continue;
        };
        for raw in content.lines() {
            let parsed = parse_external_line(raw);
            if parsed.is_empty() {
                continue;
            }
            if collected.last().map(|s: &String| s.as_str()) != Some(parsed.as_str()) {
                collected.push(parsed);
            }
        }
    }
    if limit > 0 && collected.len() > limit {
        collected.split_off(collected.len() - limit)
    } else {
        collected
    }
}

pub fn load_agshell_history(path: &Path, limit: usize) -> Vec<HistoryEntry> {
    let Ok(content) = fs::read_to_string(path) else {
        return Vec::new();
    };
    let mut entries = Vec::new();
    for line in content.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if let Ok(entry) = serde_json::from_str::<HistoryEntry>(trimmed) {
            if !entry.cmd.trim().is_empty() {
                entries.push(entry);
            }
        }
    }
    if limit > 0 && entries.len() > limit {
        entries.split_off(entries.len() - limit)
    } else {
        entries
    }
}

pub fn append_agshell_history(path: &Path, entry: &HistoryEntry) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut file = OpenOptions::new().create(true).append(true).open(path)?;
    let line = serde_json::to_string(entry)
        .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
    writeln!(file, "{line}")?;
    Ok(())
}

pub fn get_merged_command_list(
    agshell: &[HistoryEntry],
    external: &[String],
    max_items: usize,
) -> Vec<String> {
    let mut merged = Vec::new();
    let mut push_unique = |cmd: &str| {
        let text = cmd.trim();
        if text.is_empty() {
            return;
        }
        if merged.last().map(|s: &String| s.as_str()) != Some(text) {
            merged.push(text.to_string());
        }
    };

    for cmd in external {
        push_unique(cmd);
    }
    for entry in agshell {
        push_unique(&entry.cmd);
    }

    if max_items > 0 && merged.len() > max_items {
        merged.split_off(merged.len() - max_items)
    } else {
        merged
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitize_redacts_secrets() {
        let raw = "git clone https://oauth2:secret123@example.com/repo.git --token=abc999 password=mySecret";
        let cleaned = sanitize_for_prompt(raw);
        assert!(!cleaned.contains("secret123"));
        assert!(!cleaned.contains("abc999"));
        assert!(!cleaned.contains("mySecret"));
        assert!(cleaned.contains("oauth2:***"));
    }

    #[test]
    fn append_load_and_merge_history() {
        let tmp = std::env::temp_dir().join(format!(
            "agshell-hist-{}",
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let hist_path = tmp.join("history.jsonl");
        let _ = fs::create_dir_all(&tmp);

        let e1 = HistoryEntry {
            ts: now_iso8601(),
            cwd: tmp.display().to_string(),
            cmd: "ls".to_string(),
            exit_code: 0,
            duration_ms: 12,
        };
        let e2 = HistoryEntry {
            ts: now_iso8601(),
            cwd: tmp.display().to_string(),
            cmd: "git status".to_string(),
            exit_code: 0,
            duration_ms: 25,
        };

        append_agshell_history(&hist_path, &e1).unwrap();
        append_agshell_history(&hist_path, &e2).unwrap();
        OpenOptions::new()
            .append(true)
            .open(&hist_path)
            .unwrap()
            .write_all(b"invalid-json\n")
            .unwrap();

        let loaded = load_agshell_history(&hist_path, 10);
        assert_eq!(loaded.len(), 2);
        assert_eq!(loaded[0].cmd, "ls");
        assert_eq!(loaded[1].cmd, "git status");

        let merged = get_merged_command_list(
            &loaded,
            &["pwsh".into(), "ls".into(), "ls".into()],
            50,
        );
        assert_eq!(merged, vec!["pwsh", "ls", "git status"]);

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn iso8601_format_valid() {
        let ts = now_iso8601();
        assert_eq!(ts.len(), 24);
        assert!(ts.ends_with('Z'));
        assert_eq!(&ts[4..5], "-");
        assert_eq!(&ts[10..11], "T");
    }
}
