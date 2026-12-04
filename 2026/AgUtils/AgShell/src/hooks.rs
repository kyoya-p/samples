use std::collections::BTreeMap;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{mpsc, Arc, Mutex};
use std::time::{Duration, Instant};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

use serde::Deserialize;
use serde_json::json;

use crate::context::collect_workspace_context;
use crate::executor::resolve_shell_binary;
use crate::history::{append_agshell_history, now_iso8601, HistoryEntry};
use crate::infer::{InferRequest, InferenceEngine, InferenceResult};

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HookEvent {
    OnStart,
    PreExec,
    PostExec,
    OnChdir,
    OnInferStart,
    OnInferResult,
    OnExit,
}

impl HookEvent {
    pub fn as_str(&self) -> &'static str {
        match self {
            HookEvent::OnStart => "onStart",
            HookEvent::PreExec => "preExec",
            HookEvent::PostExec => "postExec",
            HookEvent::OnChdir => "onChdir",
            HookEvent::OnInferStart => "onInferStart",
            HookEvent::OnInferResult => "onInferResult",
            HookEvent::OnExit => "onExit",
        }
    }

    pub fn from_str(s: &str) -> Option<Self> {
        match s {
            "onStart" => Some(HookEvent::OnStart),
            "preExec" => Some(HookEvent::PreExec),
            "postExec" => Some(HookEvent::PostExec),
            "onChdir" => Some(HookEvent::OnChdir),
            "onInferStart" => Some(HookEvent::OnInferStart),
            "onInferResult" => Some(HookEvent::OnInferResult),
            "onExit" => Some(HookEvent::OnExit),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct HookContext {
    pub cwd: String,
    pub prev_cwd: Option<String>,
    pub cmd: Option<String>,
    pub cancel: bool,
    pub exit_code: Option<i32>,
    pub duration_ms: Option<u64>,
    pub skip_infer: bool,
    pub reason: Option<String>,
    pub result: Option<InferenceResult>,
    pub error: Option<String>,
}

impl HookContext {
    pub fn to_json(&self, event: HookEvent) -> serde_json::Value {
        json!({
            "event": event.as_str(),
            "cwd": self.cwd,
            "prevCwd": self.prev_cwd,
            "cmd": self.cmd,
            "cancel": self.cancel,
            "exitCode": self.exit_code,
            "durationMs": self.duration_ms,
            "skipInfer": self.skip_infer,
            "reason": self.reason,
            "result": self.result,
            "error": self.error,
        })
    }
}

pub struct ShellState {
    pub cwd: PathBuf,
    pub prev_cwd: PathBuf,
    pub history_path: PathBuf,
    pub user_hooks_dir: PathBuf,
    pub external_history: Vec<String>,
    pub agshell_history: Vec<HistoryEntry>,
    pub nav_history: Vec<String>,
    pub infer_engine: InferenceEngine,
    pub ui_tx: Option<mpsc::Sender<()>>,
}

impl ShellState {
    pub fn notify_ui(&self) {
        if let Some(tx) = &self.ui_tx {
            let _ = tx.send(());
        }
    }

    pub fn build_infer_request(&self) -> InferRequest {
        let workspace_context = collect_workspace_context(&self.cwd);
        InferRequest {
            cwd: self.cwd.clone(),
            agshell_history: self.agshell_history.clone(),
            external_history: self.external_history.clone(),
            workspace_context,
        }
    }

    pub fn trigger_inference_sync(&self, reason: &str, hooks: &HookManager) -> Result<InferenceResult, String> {
        if !self.infer_engine.is_enabled() {
            return Err("Inference is disabled".to_string());
        }
        let cwd_str = self.cwd.display().to_string();
        let mut start_ctx = HookContext {
            cwd: cwd_str.clone(),
            reason: Some(reason.to_string()),
            ..Default::default()
        };
        hooks.run(HookEvent::OnInferStart, &mut start_ctx, None);
        self.notify_ui();

        let req = self.build_infer_request();
        let res = self.infer_engine.infer_sync(req);

        let mut res_ctx = HookContext {
            cwd: cwd_str,
            reason: Some(reason.to_string()),
            result: res.as_ref().ok().cloned(),
            error: res.as_ref().err().cloned(),
            ..Default::default()
        };
        hooks.run(HookEvent::OnInferResult, &mut res_ctx, None);
        self.notify_ui();
        res
    }

    pub fn trigger_inference_bg(&self, reason: &str, hooks: &HookManager) {
        if !self.infer_engine.is_enabled() {
            return;
        }
        let cwd_snapshot = self.cwd.clone();
        let cwd_str = cwd_snapshot.display().to_string();
        let mut start_ctx = HookContext {
            cwd: cwd_str.clone(),
            reason: Some(reason.to_string()),
            ..Default::default()
        };
        hooks.run(HookEvent::OnInferStart, &mut start_ctx, None);

        let engine = self.infer_engine.clone();
        let hooks_cloned = hooks.clone();
        let ui_tx = self.ui_tx.clone();
        let agshell_history = self.agshell_history.clone();
        let external_history = self.external_history.clone();
        let reason_str = reason.to_string();

        std::thread::spawn(move || {
            let workspace_context = collect_workspace_context(&cwd_snapshot);
            let req = InferRequest {
                cwd: cwd_snapshot,
                agshell_history,
                external_history,
                workspace_context,
            };
            if let Some(tx) = &ui_tx {
                let _ = tx.send(());
            }
            let res = engine.infer_sync(req);
            let mut res_ctx = HookContext {
                cwd: cwd_str,
                reason: Some(reason_str),
                result: res.as_ref().ok().cloned(),
                error: res.as_ref().err().cloned(),
                ..Default::default()
            };
            hooks_cloned.run(HookEvent::OnInferResult, &mut res_ctx, None);
            if let Some(tx) = &ui_tx {
                let _ = tx.send(());
            }
        });
    }
}

pub trait Hook: Send + Sync {
    fn name(&self) -> &str;
    fn source(&self) -> &str;
    fn events(&self) -> Vec<HookEvent>;
    fn handle(
        &self,
        event: HookEvent,
        ctx: &mut HookContext,
        shell: Option<&mut ShellState>,
        manager: &HookManager,
    );
}

#[derive(Debug, Clone)]
pub struct HookInfo {
    pub name: String,
    pub source: String,
    pub events: Vec<HookEvent>,
}

#[derive(Debug, Clone)]
pub struct HookLoadError {
    pub path: String,
    pub error: String,
}

#[derive(Clone, Default)]
pub struct HookManager {
    hooks: Arc<Mutex<Vec<Arc<dyn Hook>>>>,
    load_errors: Arc<Mutex<Vec<HookLoadError>>>,
}

impl HookManager {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register(&self, hook: Arc<dyn Hook>) {
        self.hooks.lock().unwrap().push(hook);
    }

    pub fn register_builtins(&self) {
        self.register(Arc::new(HistoryLoggerHook));
        self.register(Arc::new(AiInferHook));
    }

    pub fn load_external_dir(&self, dir: &Path) {
        if !dir.is_dir() {
            return;
        }
        let Ok(rd) = fs::read_dir(dir) else {
            return;
        };
        let mut files: Vec<PathBuf> = rd
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.is_file() && p.extension().and_then(|s| s.to_str()) == Some("json"))
            .collect();
        files.sort();

        for path in files {
            match ExternalCommandHook::from_file(&path) {
                Ok(h) => self.register(Arc::new(h)),
                Err(err) => self.load_errors.lock().unwrap().push(HookLoadError {
                    path: path.display().to_string(),
                    error: err,
                }),
            }
        }
    }

    pub fn run(&self, event: HookEvent, ctx: &mut HookContext, mut shell: Option<&mut ShellState>) {
        let list = self.hooks.lock().unwrap().clone();
        for hook in list {
            if !hook.events().contains(&event) {
                continue;
            }
            hook.handle(event, ctx, shell.as_deref_mut(), self);
        }
    }

    pub fn list(&self) -> Vec<HookInfo> {
        self.hooks
            .lock()
            .unwrap()
            .iter()
            .map(|h| HookInfo {
                name: h.name().to_string(),
                source: h.source().to_string(),
                events: h.events(),
            })
            .collect()
    }

    pub fn load_errors(&self) -> Vec<HookLoadError> {
        self.load_errors.lock().unwrap().clone()
    }
}

pub struct HistoryLoggerHook;

impl Hook for HistoryLoggerHook {
    fn name(&self) -> &str {
        "history-logger"
    }

    fn source(&self) -> &str {
        "builtin"
    }

    fn events(&self) -> Vec<HookEvent> {
        vec![HookEvent::PostExec]
    }

    fn handle(
        &self,
        event: HookEvent,
        ctx: &mut HookContext,
        shell: Option<&mut ShellState>,
        _manager: &HookManager,
    ) {
        if event != HookEvent::PostExec {
            return;
        }
        let Some(shell) = shell else {
            return;
        };
        let cmd = ctx.cmd.as_deref().unwrap_or("").trim();
        if cmd.is_empty() || cmd.starts_with(':') || cmd == "exit" || cmd == "quit" {
            return;
        }
        let entry = HistoryEntry {
            ts: now_iso8601(),
            cwd: if ctx.cwd.is_empty() {
                shell.cwd.display().to_string()
            } else {
                ctx.cwd.clone()
            },
            cmd: cmd.to_string(),
            exit_code: ctx.exit_code.unwrap_or(0),
            duration_ms: ctx.duration_ms.unwrap_or(0),
        };
        let _ = append_agshell_history(&shell.history_path, &entry);
        shell.agshell_history.push(entry);
        if shell.nav_history.last().map(|s| s.as_str()) != Some(cmd) {
            shell.nav_history.push(cmd.to_string());
        }
    }
}

pub struct AiInferHook;

impl Hook for AiInferHook {
    fn name(&self) -> &str {
        "ai-infer"
    }

    fn source(&self) -> &str {
        "builtin"
    }

    fn events(&self) -> Vec<HookEvent> {
        vec![
            HookEvent::OnStart,
            HookEvent::PostExec,
            HookEvent::OnChdir,
            HookEvent::OnExit,
        ]
    }

    fn handle(
        &self,
        event: HookEvent,
        ctx: &mut HookContext,
        shell: Option<&mut ShellState>,
        manager: &HookManager,
    ) {
        let Some(shell) = shell else {
            return;
        };
        match event {
            HookEvent::OnStart => {
                if shell.infer_engine.is_enabled() {
                    shell.trigger_inference_bg("start", manager);
                }
            }
            HookEvent::PostExec => {
                if shell.infer_engine.is_enabled() && !ctx.skip_infer {
                    shell.trigger_inference_bg("postExec", manager);
                }
            }
            HookEvent::OnChdir => {
                if shell.infer_engine.is_enabled() && !ctx.skip_infer {
                    shell.trigger_inference_bg("chdir", manager);
                }
            }
            HookEvent::OnExit => {
                shell.infer_engine.cancel();
            }
            _ => {}
        }
    }
}

#[derive(Debug, Deserialize)]
struct ExternalHookSpec {
    name: Option<String>,
    events: BTreeMap<String, String>,
}

pub struct ExternalCommandHook {
    name: String,
    source: String,
    commands: Vec<(HookEvent, String)>,
}

impl ExternalCommandHook {
    pub fn from_file(path: &Path) -> Result<Self, String> {
        let raw = fs::read_to_string(path).map_err(|e| format!("read error: {e}"))?;
        let spec: ExternalHookSpec =
            serde_json::from_str(&raw).map_err(|e| format!("json parse error: {e}"))?;
        let name = spec
            .name
            .filter(|s| !s.trim().is_empty())
            .unwrap_or_else(|| {
                path.file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("external-hook")
                    .to_string()
            });
        let mut commands = Vec::new();
        for (k, cmd) in spec.events {
            if let Some(ev) = HookEvent::from_str(&k) {
                if !cmd.trim().is_empty() {
                    commands.push((ev, cmd));
                }
            }
        }
        Ok(Self {
            name,
            source: path.display().to_string(),
            commands,
        })
    }
}

impl Hook for ExternalCommandHook {
    fn name(&self) -> &str {
        &self.name
    }

    fn source(&self) -> &str {
        &self.source
    }

    fn events(&self) -> Vec<HookEvent> {
        self.commands.iter().map(|(e, _)| *e).collect()
    }

    fn handle(
        &self,
        event: HookEvent,
        ctx: &mut HookContext,
        _shell: Option<&mut ShellState>,
        _manager: &HookManager,
    ) {
        let Some((_, hook_cmd)) = self.commands.iter().find(|(e, _)| *e == event) else {
            return;
        };
        let (shell_bin, kind) = resolve_shell_binary();
        let args: Vec<&str> = if kind == "pwsh" {
            vec!["-NoLogo", "-NoProfile", "-Command", hook_cmd]
        } else {
            vec!["-c", hook_cmd]
        };

        let mut command = Command::new(&shell_bin);
        command
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        if !ctx.cwd.is_empty() && Path::new(&ctx.cwd).is_dir() {
            command.current_dir(&ctx.cwd);
        }
        #[cfg(windows)]
        command.creation_flags(CREATE_NO_WINDOW);

        let Ok(mut child) = command.spawn() else {
            return;
        };
        if let Some(mut stdin) = child.stdin.take() {
            let payload = ctx.to_json(event).to_string();
            let _ = stdin.write_all(payload.as_bytes());
        }

        let mut stdout_pipe = child.stdout.take();
        let deadline = Instant::now() + Duration::from_secs(5);
        let status = loop {
            match child.try_wait() {
                Ok(Some(st)) => break Some(st),
                Ok(None) => {
                    if Instant::now() >= deadline {
                        let _ = child.kill();
                        let _ = child.wait();
                        break None;
                    }
                    std::thread::sleep(Duration::from_millis(20));
                }
                Err(_) => break None,
            }
        };

        if status.map(|s| s.success()).unwrap_or(false) && event == HookEvent::PreExec {
            let mut out = String::new();
            if let Some(ref mut r) = stdout_pipe {
                let _ = r.read_to_string(&mut out);
            }
            if let Ok(val) = serde_json::from_str::<serde_json::Value>(out.trim()) {
                if let Some(new_cmd) = val.get("cmd").and_then(|v| v.as_str()) {
                    ctx.cmd = Some(new_cmd.to_string());
                }
                if let Some(cancel) = val.get("cancel").and_then(|v| v.as_bool()) {
                    ctx.cancel = cancel;
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    struct SpyHook;
    impl Hook for SpyHook {
        fn name(&self) -> &str {
            "spy"
        }
        fn source(&self) -> &str {
            "test"
        }
        fn events(&self) -> Vec<HookEvent> {
            vec![HookEvent::PreExec, HookEvent::PostExec]
        }
        fn handle(
            &self,
            event: HookEvent,
            ctx: &mut HookContext,
            _shell: Option<&mut ShellState>,
            _manager: &HookManager,
        ) {
            if event == HookEvent::PreExec {
                if ctx.cmd.as_deref() == Some("alias-me") {
                    ctx.cmd = Some("echo aliased".into());
                } else if ctx.cmd.as_deref() == Some("blocked") {
                    ctx.cancel = true;
                }
            } else if event == HookEvent::PostExec {
                ctx.skip_infer = true;
            }
        }
    }

    #[test]
    fn hook_manager_runs_builtins_and_loads_json_hooks() {
        let tmp = std::env::temp_dir().join(format!(
            "agshell-hooks-{}",
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();
        let hook_file = tmp.join("10-ext.json");
        fs::write(
            &hook_file,
            r#"{"name":"ext-sample","events":{"postExec":"echo ok"}}"#,
        )
        .unwrap();

        let mgr = HookManager::new();
        mgr.register_builtins();
        mgr.register(Arc::new(SpyHook));
        mgr.load_external_dir(&tmp);

        let list = mgr.list();
        assert_eq!(list.len(), 4);
        assert!(list.iter().any(|h| h.name == "history-logger"));
        assert!(list.iter().any(|h| h.name == "ai-infer"));
        assert!(list.iter().any(|h| h.name == "ext-sample"));

        let mut ctx1 = HookContext {
            cmd: Some("alias-me".into()),
            ..Default::default()
        };
        mgr.run(HookEvent::PreExec, &mut ctx1, None);
        assert_eq!(ctx1.cmd.as_deref(), Some("echo aliased"));
        assert!(!ctx1.cancel);

        let mut ctx2 = HookContext {
            cmd: Some("blocked".into()),
            ..Default::default()
        };
        mgr.run(HookEvent::PreExec, &mut ctx2, None);
        assert!(ctx2.cancel);

        let _ = fs::remove_dir_all(&tmp);
    }
}
