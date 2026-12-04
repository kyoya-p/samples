use std::ffi::OsString;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::context::WorkspaceContext;
use crate::history::{home_dir, now_iso8601, sanitize_for_prompt, HistoryEntry};

pub const DEFAULT_MODEL: &str = "gemini-3.8-flash-low";
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct SuggestedCommand {
    pub cmd: String,
    #[serde(default)]
    pub reason: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct InferenceResult {
    pub task: String,
    pub commands: Vec<SuggestedCommand>,
    #[serde(rename = "durationMs")]
    pub duration_ms: u64,
    pub model: String,
    pub ts: String,
    pub cwd: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InferStatus {
    Idle,
    Running,
    Ready,
    Error,
    Disabled,
}

#[derive(Debug, Clone)]
pub struct InferRequest {
    pub cwd: PathBuf,
    pub agshell_history: Vec<HistoryEntry>,
    pub external_history: Vec<String>,
    pub workspace_context: WorkspaceContext,
}

pub fn resolve_agy_binary() -> PathBuf {
    if cfg!(windows) {
        let home = home_dir();
        let candidates = [
            home.join("AppData")
                .join("Local")
                .join("mise")
                .join("installs")
                .join("antigravity-cli")
                .join("latest")
                .join("agy.exe"),
            home.join("AppData")
                .join("Local")
                .join("mise")
                .join("shims")
                .join("agy.exe"),
        ];
        for c in candidates {
            if c.is_file() {
                return c;
            }
        }
    }
    PathBuf::from("agy")
}

pub fn build_agy_path() -> OsString {
    let home = home_dir();
    let current = std::env::var_os("PATH").unwrap_or_default();
    let current_str = current.to_string_lossy();
    let mut extras = Vec::new();
    for p in [
        home.join("AppData")
            .join("Local")
            .join("mise")
            .join("installs")
            .join("antigravity-cli")
            .join("latest"),
        home.join("AppData")
            .join("Local")
            .join("mise")
            .join("shims"),
    ] {
        if p.is_dir() && !current_str.contains(&*p.to_string_lossy()) {
            extras.push(p);
        }
    }
    if extras.is_empty() {
        return current;
    }
    let mut joined: Vec<PathBuf> = extras;
    joined.extend(std::env::split_paths(&current));
    std::env::join_paths(joined).unwrap_or(current)
}

/// Extract and parse the first balanced JSON object from response text,
/// handling markdown fences and trailing hook text (e.g. timestamps).
pub fn extract_json_object(text: &str) -> Result<Value, String> {
    if text.trim().is_empty() {
        return Err("Empty response text".to_string());
    }
    let cleaned = text
        .replace("```json", "")
        .replace("```JSON", "")
        .replace("```", "");
    let trimmed = cleaned.trim();
    let Some(start) = trimmed.find('{') else {
        return Err("No JSON object found in response".to_string());
    };

    let bytes = trimmed.as_bytes();
    let mut depth: usize = 0;
    let mut in_string = false;
    let mut escaped = false;

    for (idx, &b) in bytes.iter().enumerate().skip(start) {
        if in_string {
            if escaped {
                escaped = false;
            } else if b == b'\\' {
                escaped = true;
            } else if b == b'"' {
                in_string = false;
            }
            continue;
        }
        match b {
            b'"' => in_string = true,
            b'{' => depth += 1,
            b'}' => {
                depth = depth.saturating_sub(1);
                if depth == 0 {
                    let slice = &trimmed[start..=idx];
                    return serde_json::from_str(slice)
                        .map_err(|e| format!("Invalid JSON object: {e}"));
                }
            }
            _ => {}
        }
    }

    Err("Unbalanced JSON object in response".to_string())
}

pub fn build_inference_prompt(req: &InferRequest) -> String {
    let ext_lines: Vec<String> = req
        .external_history
        .iter()
        .rev()
        .take(25)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .map(|c| format!("- {}", sanitize_for_prompt(c)))
        .collect();

    let ag_lines: Vec<String> = req
        .agshell_history
        .iter()
        .rev()
        .take(15)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .map(|e| {
            let cmd = sanitize_for_prompt(&e.cmd);
            let dir = if e.cwd.is_empty() {
                String::new()
            } else {
                format!(" ({})", e.cwd)
            };
            format!("- {cmd} [exit={}]{dir}", e.exit_code)
        })
        .collect();

    let dir_entries = if req.workspace_context.entries.is_empty() {
        "(none)".to_string()
    } else {
        req.workspace_context.entries.join(", ")
    };

    let git_text = match &req.workspace_context.git {
        Some(g) => {
            let st = if g.status_lines.is_empty() {
                "(clean)".to_string()
            } else {
                g.status_lines.join("\n")
            };
            format!("branch: {}\nstatus:\n{st}", g.branch)
        }
        None => "(not a git repo or unavailable)".to_string(),
    };

    let mise_text = if req.workspace_context.mise_tasks.is_empty() {
        "(none)".to_string()
    } else {
        req.workspace_context.mise_tasks.join(", ")
    };

    let ext_block = if ext_lines.is_empty() {
        "(none)".to_string()
    } else {
        ext_lines.join("\n")
    };
    let ag_block = if ag_lines.is_empty() {
        "(none)".to_string()
    } else {
        ag_lines.join("\n")
    };

    [
        "You are an intelligent shell assistant analyzing a developer's command history.",
        "Do NOT invoke any tools, do NOT read files, and do NOT run commands. Answer in 1 turn using ONLY the context below.",
        "",
        &format!("Current working directory: {}", req.cwd.display()),
        &format!("Target shell syntax: {}", req.workspace_context.shell_name),
        &format!("Directory entries: {dir_entries}"),
        &format!("Git: {git_text}"),
        &format!("Available mise tasks: {mise_text}"),
        "",
        "Recent external shell history (oldest to newest):",
        &ext_block,
        "",
        "Recent AgShell session history (oldest to newest):",
        &ag_block,
        "",
        "Task:",
        "1. Infer what the user is currently working on (1 concise Japanese sentence).",
        "2. Suggest 3 to 5 concrete, immediately executable next commands tailored to the current directory and history, with short Japanese reasons.",
        "",
        "Reply with ONLY valid JSON matching this exact schema (no markdown fences, no extra text):",
        r#"{"task":"現在の作業内容の推測（日本語で簡潔に1文）","commands":[{"cmd":"実行コマンド","reason":"理由（簡潔に）"}]}"#,
    ]
    .join("\n")
}

fn normalize_payload(val: &Value) -> Result<(String, Vec<SuggestedCommand>), String> {
    let task = val
        .get("task")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();

    let mut commands = Vec::new();
    let mut seen = std::collections::HashSet::new();
    if let Some(arr) = val.get("commands").and_then(|v| v.as_array()) {
        for item in arr {
            let (cmd, reason) = if let Some(s) = item.as_str() {
                (s.trim().to_string(), String::new())
            } else {
                let c = item
                    .get("cmd")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_string();
                let r = item
                    .get("reason")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .trim()
                    .to_string();
                (c, r)
            };
            if cmd.is_empty() || !seen.insert(cmd.clone()) {
                continue;
            }
            commands.push(SuggestedCommand { cmd, reason });
            if commands.len() >= 5 {
                break;
            }
        }
    }

    if task.is_empty() && commands.is_empty() {
        return Err("Inference returned empty task and commands".to_string());
    }

    Ok((
        if task.is_empty() {
            "直近の履歴から作業内容を推測".to_string()
        } else {
            task
        },
        commands,
    ))
}

#[derive(Debug)]
struct EngineInner {
    model: String,
    enabled: bool,
    timeout_ms: u64,
    status: InferStatus,
    last_result: Option<InferenceResult>,
    last_error: Option<String>,
    request_id: u64,
    cancel_flag: Option<Arc<AtomicBool>>,
}

#[derive(Debug, Clone)]
pub struct InferenceEngine {
    inner: Arc<Mutex<EngineInner>>,
}

impl InferenceEngine {
    pub fn new(model: String, enabled: bool) -> Self {
        Self {
            inner: Arc::new(Mutex::new(EngineInner {
                model,
                enabled,
                timeout_ms: 30_000,
                status: if enabled {
                    InferStatus::Idle
                } else {
                    InferStatus::Disabled
                },
                last_result: None,
                last_error: None,
                request_id: 0,
                cancel_flag: None,
            })),
        }
    }

    pub fn default_model() -> String {
        std::env::var("AGSHELL_MODEL")
            .ok()
            .filter(|s| !s.trim().is_empty())
            .unwrap_or_else(|| DEFAULT_MODEL.to_string())
    }

    pub fn model(&self) -> String {
        self.inner.lock().unwrap().model.clone()
    }

    pub fn set_model(&self, model: String) {
        self.inner.lock().unwrap().model = model;
    }

    pub fn is_enabled(&self) -> bool {
        self.inner.lock().unwrap().enabled
    }

    pub fn set_enabled(&self, enabled: bool) {
        let mut g = self.inner.lock().unwrap();
        g.enabled = enabled;
        if !enabled {
            if let Some(flag) = g.cancel_flag.take() {
                flag.store(true, Ordering::Relaxed);
            }
            g.status = InferStatus::Disabled;
        } else if g.status == InferStatus::Disabled {
            g.status = InferStatus::Idle;
        }
    }

    pub fn status(&self) -> InferStatus {
        self.inner.lock().unwrap().status
    }

    pub fn last_result(&self) -> Option<InferenceResult> {
        self.inner.lock().unwrap().last_result.clone()
    }

    pub fn last_error(&self) -> Option<String> {
        self.inner.lock().unwrap().last_error.clone()
    }

    pub fn cancel(&self) {
        let mut g = self.inner.lock().unwrap();
        g.request_id += 1;
        if let Some(flag) = g.cancel_flag.take() {
            flag.store(true, Ordering::Relaxed);
        }
    }

    pub fn infer_sync(&self, req: InferRequest) -> Result<InferenceResult, String> {
        let cancel_flag = Arc::new(AtomicBool::new(false));
        let (req_id, model, timeout_ms) = {
            let mut g = self.inner.lock().unwrap();
            if !g.enabled {
                g.status = InferStatus::Disabled;
                return Err("Inference is disabled".to_string());
            }
            g.request_id += 1;
            if let Some(prev) = g.cancel_flag.replace(Arc::clone(&cancel_flag)) {
                prev.store(true, Ordering::Relaxed);
            }
            g.status = InferStatus::Running;
            g.last_error = None;
            (g.request_id, g.model.clone(), g.timeout_ms)
        };

        let prompt = build_inference_prompt(&req);
        let agy_bin = resolve_agy_binary();
        let home = home_dir();
        let req_cwd_str = req.cwd.to_string_lossy().to_lowercase();
        let home_str = home.to_string_lossy().to_lowercase();
        let spawn_cwd: &Path = if req_cwd_str.starts_with(&home_str) && req.cwd.is_dir() {
            &req.cwd
        } else {
            &home
        };
        let timeout_sec = (timeout_ms.div_ceil(1000)).max(5);
        let started_at = Instant::now();

        let mut cmd = Command::new(&agy_bin);
        cmd.args([
            "--model",
            &model,
            "--disable-slash-commands",
            "--output-format",
            "json",
            "--print-timeout",
            &format!("{timeout_sec}s"),
            "-p",
            &prompt,
        ])
        .current_dir(spawn_cwd)
        .env("PATH", build_agy_path())
        .env("AGY_USAGE_SAMPLING", "1")
        .env("USAGE_GATE", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
        #[cfg(windows)]
        cmd.creation_flags(CREATE_NO_WINDOW);

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let msg = format!("Failed to launch agy: {e}");
                self.record_error(req_id, &msg);
                return Err(msg);
            }
        };

        let mut stdout_pipe = child.stdout.take();
        let mut stderr_pipe = child.stderr.take();
        let stdout_handle = std::thread::spawn(move || {
            let mut s = String::new();
            if let Some(ref mut r) = stdout_pipe {
                let _ = r.read_to_string(&mut s);
            }
            s
        });
        let stderr_handle = std::thread::spawn(move || {
            let mut s = String::new();
            if let Some(ref mut r) = stderr_pipe {
                let _ = r.read_to_string(&mut s);
            }
            s
        });

        let deadline = Instant::now() + Duration::from_millis(timeout_ms + 5000);
        let exit_status = loop {
            if cancel_flag.load(Ordering::Relaxed) || self.inner.lock().unwrap().request_id != req_id
            {
                let _ = child.kill();
                let _ = child.wait();
                return Err("cancelled".to_string());
            }
            match child.try_wait() {
                Ok(Some(st)) => break st,
                Ok(None) => {
                    if Instant::now() >= deadline {
                        let _ = child.kill();
                        let _ = child.wait();
                        let msg = format!("agy -p timed out ({timeout_sec}s)");
                        self.record_error(req_id, &msg);
                        return Err(msg);
                    }
                    std::thread::sleep(Duration::from_millis(25));
                }
                Err(e) => {
                    let msg = format!("wait failed: {e}");
                    self.record_error(req_id, &msg);
                    return Err(msg);
                }
            }
        };

        let stdout = stdout_handle.join().unwrap_or_default();
        let stderr = stderr_handle.join().unwrap_or_default();

        if self.inner.lock().unwrap().request_id != req_id {
            return Err("superseded".to_string());
        }

        if !exit_status.success() && stdout.trim().is_empty() {
            let msg = stderr
                .lines()
                .next()
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| format!("agy exited with status {exit_status}"));
            self.record_error(req_id, &msg);
            return Err(msg);
        }

        let parsed = (|| -> Result<InferenceResult, String> {
            let outer = extract_json_object(&stdout)?;
            if let Some(st) = outer.get("status").and_then(|v| v.as_str()) {
                if st != "SUCCESS" {
                    return Err(format!("agy status={st}"));
                }
            }
            let inner_text = outer
                .get("response")
                .and_then(|v| v.as_str())
                .unwrap_or(&stdout);
            let inner = extract_json_object(inner_text)?;
            let (task, commands) = normalize_payload(&inner)?;
            Ok(InferenceResult {
                task,
                commands,
                duration_ms: started_at.elapsed().as_millis() as u64,
                model,
                ts: now_iso8601(),
                cwd: req.cwd.display().to_string(),
            })
        })();

        match parsed {
            Ok(result) => {
                let mut g = self.inner.lock().unwrap();
                if g.request_id != req_id {
                    return Err("superseded".to_string());
                }
                g.status = InferStatus::Ready;
                g.last_result = Some(result.clone());
                g.last_error = None;
                Ok(result)
            }
            Err(err) => {
                self.record_error(req_id, &err);
                Err(err)
            }
        }
    }

    fn record_error(&self, req_id: u64, msg: &str) {
        let mut g = self.inner.lock().unwrap();
        if g.request_id == req_id {
            g.status = InferStatus::Error;
            g.last_error = Some(msg.to_string());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::context::GitSummary;

    #[test]
    fn extract_json_handles_plain_fenced_and_trailing_text() {
        let plain = r#"{"task":"テスト確認","commands":[{"cmd":"cargo test","reason":"テスト実行"}]}"#;
        assert_eq!(
            extract_json_object(plain).unwrap()["task"],
            "テスト確認"
        );

        let fenced = "```json\n{\"task\":\"ビルド\",\"commands\":[{\"cmd\":\"cargo build\",\"reason\":\"ビルド\"}]}\n```";
        assert_eq!(
            extract_json_object(fenced).unwrap()["commands"][0]["cmd"],
            "cargo build"
        );

        let trailing = "Here is JSON:\n{\"task\":\"フック確認 \\\"quote\\\"\",\"commands\":[{\"cmd\":\"git status\",\"reason\":\"差分\"}]}\n\n2026-11-24 08:10:00";
        let v = extract_json_object(trailing).unwrap();
        assert_eq!(v["task"], "フック確認 \"quote\"");
        assert_eq!(v["commands"][0]["cmd"], "git status");
    }

    #[test]
    fn build_prompt_includes_context_and_redacts_secrets() {
        let req = InferRequest {
            cwd: PathBuf::from(r"C:\work\AgShell"),
            external_history: vec!["cd AgShell".into(), "token=secretValue".into()],
            agshell_history: vec![HistoryEntry {
                ts: "2026-11-24T00:00:00Z".into(),
                cwd: r"C:\work\AgShell".into(),
                cmd: "cargo test".into(),
                exit_code: 0,
                duration_ms: 100,
            }],
            workspace_context: WorkspaceContext {
                shell_name: "pwsh".into(),
                entries: vec!["Cargo.toml".into(), "src/".into()],
                git: Some(GitSummary {
                    branch: "master".into(),
                    status_lines: vec!["?? Cargo.toml".into()],
                }),
                mise_tasks: vec!["agshell".into(), "test".into()],
            },
        };
        let prompt = build_inference_prompt(&req);
        assert!(prompt.contains(r"C:\work\AgShell"));
        assert!(prompt.contains("cargo test"));
        assert!(!prompt.contains("secretValue"));
        assert!(prompt.contains("Reply with ONLY valid JSON"));
    }
}
