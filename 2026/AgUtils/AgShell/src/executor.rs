use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Instant;

use crate::context::load_mise_task_names;
use crate::history::{home_dir, sanitize_for_prompt};
use crate::hooks::{HookContext, HookEvent, HookManager, ShellState};
use crate::infer::{InferStatus, InferenceResult};

const BUILTIN_SKIP_MISE: &[&str] = &[
    "ls", "dir", "cd", "pwd", "cat", "type", "echo", "rm", "del", "cp", "copy", "mv", "move",
    "mkdir", "md", "rmdir", "cls", "clear", "exit", "quit", "git", "node", "npm", "npx", "python",
    "python3", "mise", "pwsh", "powershell", "cmd", "bash", "zsh", "agy", "claude", "gh", "ssh",
    "curl", "wget", "winget", "where", "which", "get-command", "get-childitem", "set-location",
    "start", "cargo", "rustc", "rustup",
];

#[derive(Debug, Clone)]
pub struct BuiltinOutcome {
    pub handled: bool,
    pub exit: bool,
    pub skip_infer: bool,
    pub skip_history: bool,
    pub exit_code: i32,
}

impl BuiltinOutcome {
    pub fn not_handled() -> Self {
        Self {
            handled: false,
            exit: false,
            skip_infer: false,
            skip_history: false,
            exit_code: 0,
        }
    }

    pub fn handled_meta(exit_code: i32) -> Self {
        Self {
            handled: true,
            exit: false,
            skip_infer: true,
            skip_history: true,
            exit_code,
        }
    }
}

pub fn resolve_shell_binary() -> (PathBuf, &'static str) {
    if cfg!(windows) {
        let local_app = std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| home_dir().join("AppData").join("Local"));
        let candidates = [
            local_app
                .join("Microsoft")
                .join("WindowsApps")
                .join("pwsh.exe"),
            PathBuf::from(r"C:\Program Files\PowerShell\7\pwsh.exe"),
        ];
        for c in candidates {
            if c.is_file() {
                return (c, "pwsh");
            }
        }
        return (PathBuf::from("pwsh.exe"), "pwsh");
    }
    let sh = std::env::var("SHELL").unwrap_or_else(|_| "/bin/bash".to_string());
    let kind = if sh.ends_with("zsh") { "zsh" } else { "bash" };
    (PathBuf::from(sh), kind)
}

fn is_simple_command(cmd: &str) -> bool {
    !cmd.chars()
        .any(|c| matches!(c, '|' | '&' | ';' | '<' | '>' | '`' | '\n'))
}

fn exists_on_path(name: &str) -> bool {
    let Some(path_var) = std::env::var_os("PATH") else {
        return false;
    };
    let exts: &[&str] = if cfg!(windows) {
        &["", ".exe", ".cmd", ".bat", ".ps1"]
    } else {
        &[""]
    };
    for dir in std::env::split_paths(&path_var) {
        for ext in exts {
            let candidate = dir.join(format!("{name}{ext}"));
            if candidate.is_file() {
                return true;
            }
        }
    }
    false
}

pub fn maybe_rewrite_mise_command(cmd: &str, cwd: &Path) -> String {
    let trimmed = cmd.trim();
    if trimmed.is_empty() || !is_simple_command(trimmed) {
        return cmd.to_string();
    }
    let mut parts = trimmed.splitn(2, char::is_whitespace);
    let first = parts.next().unwrap_or("");
    let rest = parts.next().map(str::trim).unwrap_or("");

    if first.is_empty()
        || !first
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | ':' | '-'))
    {
        return cmd.to_string();
    }
    let lower = first.to_lowercase();
    if BUILTIN_SKIP_MISE.contains(&lower.as_str())
        || first.contains('/')
        || first.contains('\\')
        || first.contains('.')
        || exists_on_path(first)
    {
        return cmd.to_string();
    }

    let tasks = load_mise_task_names(cwd);
    if !tasks.iter().any(|t| t == first) {
        return cmd.to_string();
    }

    let safe = first.replace('\'', "''");
    if rest.is_empty() {
        format!("mise run '{safe}'")
    } else {
        format!("mise run '{safe}' {rest}")
    }
}

fn resolve_cd_target(raw_arg: &str, state: &ShellState) -> PathBuf {
    let home = home_dir();
    let mut target = raw_arg.trim();
    if (target.starts_with('"') && target.ends_with('"') && target.len() >= 2)
        || (target.starts_with('\'') && target.ends_with('\'') && target.len() >= 2)
    {
        target = &target[1..target.len() - 1];
    }
    if target.is_empty() || target == "~" {
        return home;
    }
    if target == "-" {
        return state.prev_cwd.clone();
    }
    if let Some(rest) = target.strip_prefix("~/").or_else(|| target.strip_prefix("~\\")) {
        return home.join(rest);
    }
    let p = Path::new(target);
    if p.is_absolute() {
        p.to_path_buf()
    } else {
        state.cwd.join(p)
    }
}

fn normalize_path(path: &Path) -> PathBuf {
    fs::canonicalize(path).map(|p| {
        #[cfg(windows)]
        {
            let s = p.to_string_lossy();
            if let Some(stripped) = s.strip_prefix(r"\\?\") {
                return PathBuf::from(stripped);
            }
        }
        p
    }).unwrap_or_else(|_| path.to_path_buf())
}

pub fn format_inference_lines(result: &InferenceResult) -> Vec<String> {
    let mut lines = Vec::new();
    let sec = format!(
        " ({:.1}s, {})",
        result.duration_ms as f64 / 1000.0,
        result.model
    );
    lines.push(format!("  作業内容の推測{sec}: {}", result.task));
    if result.commands.is_empty() {
        lines.push("  (コマンド候補なし)".to_string());
    } else {
        lines.push("  提案コマンド:".to_string());
        for (idx, item) in result.commands.iter().enumerate() {
            let reason = if item.reason.is_empty() {
                String::new()
            } else {
                format!("  — {}", item.reason)
            };
            lines.push(format!("    [{}] {}{reason}", idx + 1, item.cmd));
        }
    }
    lines
}

pub fn format_help_text(state: &ShellState) -> String {
    [
        "AgShell (Rust) ヘルプ:".to_string(),
        "  キーバインド:".to_string(),
        "    Ctrl+G       推測されたコマンド候補ピッカーを開く / 閉じる".to_string(),
        "    Ctrl+F       先頭の推測コマンドを入力欄へ挿入 (Alt+Right も可)".to_string(),
        "    Ctrl+R       履歴インクリメンタル検索 (Ctrl+Rで次候補)".to_string(),
        "    Up / Down    統合履歴 (PowerShell + AgShell) を前後移動".to_string(),
        "    Tab          カレントディレクトリのファイル/フォルダ名補完".to_string(),
        "    Ctrl+L       画面クリア".to_string(),
        "  組み込みコマンド:".to_string(),
        "    cd [dir] / ..   ディレクトリ移動 (フック onChdir を発火)".to_string(),
        "    :infer  (:i)    過去の履歴から作業内容と次コマンドを今すぐ推測・表示".to_string(),
        "    :suggest(:s)    最新の推測結果を表示".to_string(),
        "    :history(:h)[n] 直近 n 件のコマンド履歴を表示 (既定 20)".to_string(),
        "    :hooks          ロード済みフック一覧とフックフォルダを表示".to_string(),
        format!(
            "    :model [name]   使用モデル確認 / 変更 (現在: {})",
            state.infer_engine.model()
        ),
        "    :ai [on|off]    バックグラウンド AI 推測の ON/OFF".to_string(),
        "    :help   (:?)    このヘルプを表示".to_string(),
        "    exit / quit     AgShell を終了".to_string(),
        format!("  ユーザフック配置先: {}", state.user_hooks_dir.display()),
    ]
    .join("\n")
}

pub fn try_run_builtin(
    line: &str,
    state: &mut ShellState,
    hooks: &HookManager,
    out: &mut dyn Write,
) -> BuiltinOutcome {
    let trimmed = line.trim();
    if trimmed.is_empty() {
        return BuiltinOutcome::handled_meta(0);
    }
    if trimmed == "exit" || trimmed == "quit" {
        return BuiltinOutcome {
            handled: true,
            exit: true,
            skip_infer: true,
            skip_history: true,
            exit_code: 0,
        };
    }
    if trimmed == "clear" || trimmed == "cls" {
        let _ = write!(out, "\x1b[2J\x1b[H");
        let _ = out.flush();
        return BuiltinOutcome::handled_meta(0);
    }

    let is_cd = trimmed == ".."
        || trimmed.eq_ignore_ascii_case("cd")
        || trimmed
            .get(..3)
            .map(|p| p.eq_ignore_ascii_case("cd ") || p.eq_ignore_ascii_case("cd\t"))
            .unwrap_or(false);
    if is_cd {
        let arg = if trimmed == ".." {
            ".."
        } else {
            trimmed[2..].trim()
        };
        let target = normalize_path(&resolve_cd_target(arg, state));
        if !target.exists() {
            let _ = writeln!(out, "cd: パスが存在しません: {}", target.display());
            return BuiltinOutcome {
                handled: true,
                exit: false,
                skip_infer: true,
                skip_history: false,
                exit_code: 1,
            };
        }
        if !target.is_dir() {
            let _ = writeln!(out, "cd: ディレクトリではありません: {}", target.display());
            return BuiltinOutcome {
                handled: true,
                exit: false,
                skip_infer: true,
                skip_history: false,
                exit_code: 1,
            };
        }
        let prev = state.cwd.clone();
        state.prev_cwd = prev.clone();
        state.cwd = target.clone();
        let _ = std::env::set_current_dir(&target);
        let mut chdir_ctx = HookContext {
            cwd: target.display().to_string(),
            prev_cwd: Some(prev.display().to_string()),
            ..Default::default()
        };
        hooks.run(HookEvent::OnChdir, &mut chdir_ctx, Some(state));
        return BuiltinOutcome {
            handled: true,
            exit: false,
            skip_infer: true,
            skip_history: false,
            exit_code: 0,
        };
    }

    if !trimmed.starts_with(':') {
        return BuiltinOutcome::not_handled();
    }

    let mut parts = trimmed.splitn(2, char::is_whitespace);
    let raw_cmd = parts.next().unwrap_or("");
    let cmd = raw_cmd.to_lowercase();
    let arg = parts.next().map(str::trim).unwrap_or("");

    match cmd.as_str() {
        ":help" | ":?" => {
            let _ = writeln!(out, "{}", format_help_text(state));
            BuiltinOutcome::handled_meta(0)
        }
        ":hooks" => {
            let list = hooks.list();
            let _ = writeln!(out, "ロード済みフック ({}件):", list.len());
            for h in list {
                let evs: Vec<&str> = h.events.iter().map(|e| e.as_str()).collect();
                let _ = writeln!(out, "  - {} [{}] ({})", h.name, evs.join(", "), h.source);
            }
            let errs = hooks.load_errors();
            if !errs.is_empty() {
                let _ = writeln!(out, "読み込みエラー:");
                for e in errs {
                    let _ = writeln!(out, "  ! {}: {}", e.path, e.error);
                }
            }
            let _ = writeln!(
                out,
                "ユーザフックディレクトリ: {} (*.json)",
                state.user_hooks_dir.display()
            );
            BuiltinOutcome::handled_meta(0)
        }
        ":history" | ":h" => {
            let count = arg.parse::<usize>().ok().filter(|&n| n > 0).unwrap_or(20);
            let mut combined: Vec<(&str, String, Option<i32>)> = state
                .external_history
                .iter()
                .map(|c| ("ext", c.clone(), None))
                .collect();
            for e in &state.agshell_history {
                combined.push(("ag ", e.cmd.clone(), Some(e.exit_code)));
            }
            let start = combined.len().saturating_sub(count);
            let slice = &combined[start..];
            let _ = writeln!(out, "コマンド履歴 (直近 {}件):", slice.len());
            for (i, (src, c, code)) in slice.iter().enumerate() {
                let code_str = code.map(|x| format!(" [exit={x}]")).unwrap_or_default();
                let _ = writeln!(
                    out,
                    "  {:>3}. [{}] {}{}",
                    i + 1,
                    src,
                    sanitize_for_prompt(c),
                    code_str
                );
            }
            BuiltinOutcome::handled_meta(0)
        }
        ":model" => {
            if arg.is_empty() {
                let _ = writeln!(out, "現在の推測モデル: {}", state.infer_engine.model());
            } else {
                state.infer_engine.set_model(arg.to_string());
                let _ = writeln!(out, "推測モデルを変更しました: {arg}");
            }
            BuiltinOutcome::handled_meta(0)
        }
        ":ai" => {
            let v = arg.to_lowercase();
            if v.is_empty() {
                let _ = writeln!(
                    out,
                    "AI バックグラウンド推測: {} (status={:?})",
                    if state.infer_engine.is_enabled() {
                        "ON"
                    } else {
                        "OFF"
                    },
                    state.infer_engine.status()
                );
            } else if matches!(v.as_str(), "on" | "1" | "true") {
                state.infer_engine.set_enabled(true);
                let _ = writeln!(out, "AI バックグラウンド推測を ON にしました。");
                state.trigger_inference_bg("manual-enable", hooks);
            } else if matches!(v.as_str(), "off" | "0" | "false") {
                state.infer_engine.set_enabled(false);
                let _ = writeln!(out, "AI バックグラウンド推測を OFF にしました。");
            } else {
                let _ = writeln!(out, "使い方: :ai [on|off]");
            }
            BuiltinOutcome::handled_meta(0)
        }
        ":suggest" | ":s" => {
            if state.infer_engine.status() == InferStatus::Running {
                let _ = writeln!(out, "推測処理を実行中です...");
            }
            if let Some(res) = state.infer_engine.last_result() {
                for l in format_inference_lines(&res) {
                    let _ = writeln!(out, "{l}");
                }
            } else if let Some(err) = state.infer_engine.last_error() {
                let _ = writeln!(out, "直近の推測エラー: {err}");
            } else {
                let _ = writeln!(out, "まだ推測結果がありません。`:infer` で実行できます。");
            }
            BuiltinOutcome::handled_meta(0)
        }
        ":infer" | ":i" => {
            let _ = writeln!(
                out,
                "agy ({}) で履歴から作業内容とコマンドを推測中...",
                state.infer_engine.model()
            );
            let _ = out.flush();
            let was_enabled = state.infer_engine.is_enabled();
            if !was_enabled {
                state.infer_engine.set_enabled(true);
            }
            let res = state.trigger_inference_sync("manual", hooks);
            if !was_enabled && state.infer_engine.status() != InferStatus::Ready {
                state.infer_engine.set_enabled(false);
            } else if !was_enabled {
                // Keep last_result visible while restoring disabled flag
                state.infer_engine.set_enabled(false);
            }
            match res {
                Ok(r) => {
                    for l in format_inference_lines(&r) {
                        let _ = writeln!(out, "{l}");
                    }
                    BuiltinOutcome::handled_meta(0)
                }
                Err(e) => {
                    let _ = writeln!(out, "推測に失敗しました: {e}");
                    BuiltinOutcome::handled_meta(1)
                }
            }
        }
        _ => {
            let _ = writeln!(out, "不明なコマンド: {raw_cmd} (:help で一覧表示)");
            BuiltinOutcome::handled_meta(1)
        }
    }
}

pub fn run_external_command(raw_cmd: &str, cwd: &Path) -> (i32, u64) {
    let (bin, kind) = resolve_shell_binary();
    let cmd = if kind == "pwsh" {
        maybe_rewrite_mise_command(raw_cmd, cwd)
    } else {
        raw_cmd.to_string()
    };

    let args: Vec<&str> = if kind == "pwsh" {
        vec!["-NoLogo", "-NoProfile", "-Command", &cmd]
    } else {
        vec!["-c", &cmd]
    };

    let started = Instant::now();
    let mut command = Command::new(&bin);
    command
        .args(args)
        .current_dir(cwd)
        .env("AGSHELL_ACTIVE", "1")
        .stdin(Stdio::inherit())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit());

    let code = match command.status() {
        Ok(st) => st.code().unwrap_or(1),
        Err(e) => {
            eprintln!("実行エラー ({}): {e}", bin.display());
            1
        }
    };
    (code, started.elapsed().as_millis() as u64)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hooks::Hook;
    use crate::infer::InferenceEngine;
    use std::sync::{Arc, Mutex};
    use std::time::{SystemTime, UNIX_EPOCH};

    struct ChdirSpy(Arc<Mutex<Vec<(String, String)>>>);
    impl Hook for ChdirSpy {
        fn name(&self) -> &str {
            "chdir-spy"
        }
        fn source(&self) -> &str {
            "test"
        }
        fn events(&self) -> Vec<HookEvent> {
            vec![HookEvent::OnChdir]
        }
        fn handle(
            &self,
            _event: HookEvent,
            ctx: &mut HookContext,
            _shell: Option<&mut ShellState>,
            _manager: &HookManager,
        ) {
            self.0
                .lock()
                .unwrap()
                .push((ctx.prev_cwd.clone().unwrap_or_default(), ctx.cwd.clone()));
        }
    }

    #[test]
    fn cd_and_meta_commands_work() {
        let orig = std::env::current_dir().unwrap();
        let base = std::env::temp_dir().join(format!(
            "agshell-exec-{}",
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let sub = base.join("sub");
        fs::create_dir_all(&sub).unwrap();
        let base_norm = normalize_path(&base);
        let sub_norm = normalize_path(&sub);

        let events = Arc::new(Mutex::new(Vec::new()));
        let hooks = HookManager::new();
        hooks.register(Arc::new(ChdirSpy(Arc::clone(&events))));

        let mut state = ShellState {
            cwd: base_norm.clone(),
            prev_cwd: base_norm.clone(),
            history_path: base_norm.join("history.jsonl"),
            user_hooks_dir: base_norm.join("hooks"),
            external_history: vec!["ls".into()],
            agshell_history: vec![],
            nav_history: vec!["ls".into()],
            infer_engine: InferenceEngine::new("gemini-3.8-flash-low".into(), false),
            ui_tx: None,
        };

        let mut out = Vec::new();
        let r1 = try_run_builtin("cd sub", &mut state, &hooks, &mut out);
        assert!(r1.handled);
        assert_eq!(state.cwd, sub_norm);
        assert_eq!(events.lock().unwrap().len(), 1);

        let r2 = try_run_builtin("..", &mut state, &hooks, &mut out);
        assert!(r2.handled);
        assert_eq!(state.cwd, base_norm);
        assert_eq!(events.lock().unwrap().len(), 2);

        out.clear();
        try_run_builtin(":hooks", &mut state, &hooks, &mut out);
        assert!(String::from_utf8_lossy(&out).contains("chdir-spy"));

        out.clear();
        try_run_builtin(":model gemini-4-argon-low", &mut state, &hooks, &mut out);
        assert_eq!(state.infer_engine.model(), "gemini-4-argon-low");

        out.clear();
        try_run_builtin(":ai on", &mut state, &hooks, &mut out);
        assert!(state.infer_engine.is_enabled());

        out.clear();
        try_run_builtin(":help", &mut state, &hooks, &mut out);
        assert!(String::from_utf8_lossy(&out).contains("Ctrl+G"));

        let _ = std::env::set_current_dir(&orig);
        let _ = fs::remove_dir_all(&base);
    }
}
