use std::collections::{BTreeSet, HashMap};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const SUBPROCESS_TIMEOUT_MS: u64 = 1500;
const MISE_CACHE_TTL: Duration = Duration::from_secs(10);
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Clone)]
pub struct GitSummary {
    pub branch: String,
    pub status_lines: Vec<String>,
}

#[derive(Debug, Clone)]
pub struct WorkspaceContext {
    pub shell_name: String,
    pub entries: Vec<String>,
    pub git: Option<GitSummary>,
    pub mise_tasks: Vec<String>,
}

fn run_quick(bin: &str, args: &[&str], cwd: &Path, timeout_ms: u64) -> Option<String> {
    let mut cmd = Command::new(bin);
    cmd.args(args)
        .current_dir(cwd)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let mut child = cmd.spawn().ok()?;
    let mut stdout = child.stdout.take();
    let deadline = Instant::now() + Duration::from_millis(timeout_ms);

    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                if !status.success() {
                    return None;
                }
                let mut buf = String::new();
                if let Some(ref mut out) = stdout {
                    let _ = out.read_to_string(&mut buf);
                }
                return Some(buf);
            }
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    return None;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
            Err(_) => return None,
        }
    }
}

fn list_directory_entries(cwd: &Path, limit: usize) -> Vec<String> {
    let Ok(rd) = fs::read_dir(cwd) else {
        return Vec::new();
    };
    let mut items = Vec::new();
    for entry in rd.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if name == ".git" || name == "node_modules" || name == "target" {
            continue;
        }
        let is_dir = entry.file_type().map(|t| t.is_dir()).unwrap_or(false);
        items.push(if is_dir { format!("{name}/") } else { name });
        if items.len() >= limit {
            break;
        }
    }
    items
}

fn get_git_summary(cwd: &Path) -> Option<GitSummary> {
    let out = run_quick("git", &["status", "--short", "--branch"], cwd, SUBPROCESS_TIMEOUT_MS)?;
    let lines: Vec<&str> = out.lines().filter(|l| !l.trim().is_empty()).collect();
    if lines.is_empty() {
        return None;
    }
    let mut branch = String::new();
    let mut status_lines = Vec::new();
    for line in lines {
        if let Some(rest) = line.strip_prefix("## ") {
            branch = rest.trim().to_string();
        } else if status_lines.len() < 15 {
            status_lines.push(line.to_string());
        }
    }
    Some(GitSummary {
        branch,
        status_lines,
    })
}

fn parse_mise_toml_tasks(file_path: &Path) -> Vec<String> {
    let Ok(text) = fs::read_to_string(file_path) else {
        return Vec::new();
    };
    let mut names = BTreeSet::new();
    let mut in_tasks_block = false;
    for raw in text.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            let sec = line[1..line.len() - 1].trim();
            if sec == "tasks" {
                in_tasks_block = true;
            } else if let Some(rest) = sec.strip_prefix("tasks.") {
                in_tasks_block = false;
                let task = rest
                    .split('.')
                    .next()
                    .unwrap_or("")
                    .trim_matches(|c| c == '"' || c == '\'')
                    .trim();
                if !task.is_empty() {
                    names.insert(task.to_string());
                }
            } else {
                in_tasks_block = false;
            }
            continue;
        }
        if in_tasks_block {
            if let Some(eq) = line.find('=') {
                let key = line[..eq].trim();
                if !key.is_empty()
                    && key
                        .chars()
                        .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | ':' | '-'))
                {
                    names.insert(key.to_string());
                }
            }
        }
    }
    names.into_iter().collect()
}

fn find_mise_toml_files(cwd: &Path) -> Vec<PathBuf> {
    let mut found = Vec::new();
    let mut current = cwd.to_path_buf();
    for _ in 0..4 {
        for rel in ["mise.toml", ".mise.toml", ".config/mise.toml"] {
            let candidate = current.join(rel);
            if candidate.is_file() {
                found.push(candidate);
            }
        }
        match current.parent() {
            Some(p) if p != current => current = p.to_path_buf(),
            _ => break,
        }
    }
    found
}

pub fn load_mise_task_names(cwd: &Path) -> Vec<String> {
    static CACHE: OnceLock<Mutex<HashMap<PathBuf, (Instant, Vec<String>)>>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    let key = cwd.to_path_buf();

    if let Ok(guard) = cache.lock() {
        if let Some((ts, tasks)) = guard.get(&key) {
            if ts.elapsed() < MISE_CACHE_TTL {
                return tasks.clone();
            }
        }
    }

    let mut tasks = BTreeSet::new();
    for file in find_mise_toml_files(&key) {
        for t in parse_mise_toml_tasks(&file) {
            tasks.insert(t);
        }
    }

    if let Some(json_str) = run_quick("mise", &["tasks", "--json"], &key, SUBPROCESS_TIMEOUT_MS) {
        if let Ok(serde_json::Value::Array(arr)) = serde_json::from_str(&json_str) {
            for item in arr {
                if let Some(name) = item.get("name").and_then(|v| v.as_str()) {
                    if !name.is_empty() {
                        tasks.insert(name.to_string());
                    }
                }
                if let Some(aliases) = item.get("aliases").and_then(|v| v.as_array()) {
                    for alias in aliases {
                        if let Some(a) = alias.as_str() {
                            if !a.is_empty() {
                                tasks.insert(a.to_string());
                            }
                        }
                    }
                }
            }
        }
    }

    let list: Vec<String> = tasks.into_iter().collect();
    if let Ok(mut guard) = cache.lock() {
        guard.insert(key, (Instant::now(), list.clone()));
    }
    list
}

pub fn collect_workspace_context(cwd: &Path) -> WorkspaceContext {
    let shell_name = if cfg!(windows) {
        "pwsh".to_string()
    } else {
        std::env::var("SHELL")
            .ok()
            .and_then(|s| Path::new(&s).file_name().map(|n| n.to_string_lossy().into_owned()))
            .unwrap_or_else(|| "bash".to_string())
    };

    let entries = list_directory_entries(cwd, 20);
    let git = get_git_summary(cwd);
    let mut mise_tasks = load_mise_task_names(cwd);
    mise_tasks.truncate(25);

    WorkspaceContext {
        shell_name,
        entries,
        git,
        mise_tasks,
    }
}
