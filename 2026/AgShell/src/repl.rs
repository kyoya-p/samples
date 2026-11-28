use std::fs;
use std::io::{self, BufRead, IsTerminal, Write};
use std::path::Path;
use std::sync::mpsc;

use unicode_width::{UnicodeWidthChar, UnicodeWidthStr};

use crate::executor::{run_external_command, try_run_builtin};
use crate::history::home_dir;
use crate::hooks::{HookContext, HookEvent, HookManager, ShellState};
use crate::infer::InferStatus;
use crate::term::{
    install_ctrl_handler, set_child_running, terminal_cols, KeyCode, RawTerminal, TermEvent,
};

/// Strip ANSI CSI escape sequences from a string.
pub fn strip_ansi(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut chars = s.chars().peekable();
    while let Some(ch) = chars.next() {
        if ch == '\x1b' && chars.peek() == Some(&'[') {
            chars.next();
            for c in chars.by_ref() {
                if ('@'..='~').contains(&c) {
                    break;
                }
            }
            continue;
        }
        out.push(ch);
    }
    out
}

/// Compute visible terminal display width of a string (ignoring ANSI escapes).
pub fn display_width(s: &str) -> usize {
    let plain = strip_ansi(s);
    plain.width()
}

/// Truncate plain text to at most `max_cols` display columns, appending `…` when trimmed.
pub fn truncate_width(s: &str, max_cols: usize) -> String {
    let plain = strip_ansi(s);
    if max_cols == 0 {
        return String::new();
    }
    if plain.width() <= max_cols {
        return plain;
    }

    let limit = max_cols.saturating_sub(1);
    let mut out = String::new();
    let mut w = 0usize;
    for ch in plain.chars() {
        let cw = ch.width().unwrap_or(0);
        if w + cw > limit {
            break;
        }
        out.push(ch);
        w += cw;
    }
    out.push('…');
    out
}

fn shorten_path(dir: &Path) -> String {
    let home = home_dir();
    let dir_s = dir.to_string_lossy();
    let home_s = home.to_string_lossy();
    if dir_s.eq_ignore_ascii_case(&home_s) {
        return "~".to_string();
    }
    let sep = std::path::MAIN_SEPARATOR;
    if dir_s.len() > home_s.len()
        && dir_s[..home_s.len()].eq_ignore_ascii_case(&home_s)
        && dir_s.as_bytes()[home_s.len()] == sep as u8
    {
        return format!("~{}", &dir_s[home_s.len()..]);
    }
    dir_s.into_owned()
}

fn make_prompt(cwd: &Path) -> (String, usize) {
    let short = shorten_path(cwd);
    let styled = format!("\x1b[36m[AgShell]\x1b[0m \x1b[32m{short}\x1b[0m> ");
    let plain = format!("[AgShell] {short}> ");
    (styled, display_width(&plain))
}

pub fn start_repl(state: &mut ShellState, hooks: &HookManager) -> i32 {
    if !io::stdin().is_terminal() || !io::stdout().is_terminal() {
        return run_non_tty_repl(state, hooks);
    }
    run_tty_repl(state, hooks)
}

fn execute_line(line: &str, state: &mut ShellState, hooks: &HookManager) -> (bool, i32) {
    let trimmed = line.trim();
    if trimmed.is_empty() {
        return (false, 0);
    }

    let mut pre_ctx = HookContext {
        cwd: state.cwd.display().to_string(),
        cmd: Some(trimmed.to_string()),
        ..Default::default()
    };
    hooks.run(HookEvent::PreExec, &mut pre_ctx, Some(state));
    if pre_ctx.cancel {
        return (false, 0);
    }
    let effective_cmd = pre_ctx.cmd.unwrap_or_else(|| trimmed.to_string());

    let mut stdout = io::stdout();
    let builtin = try_run_builtin(&effective_cmd, state, hooks, &mut stdout);
    if builtin.handled {
        if !builtin.skip_history {
            let mut post_ctx = HookContext {
                cwd: state.cwd.display().to_string(),
                cmd: Some(effective_cmd),
                exit_code: Some(builtin.exit_code),
                duration_ms: Some(0),
                skip_infer: builtin.skip_infer,
                ..Default::default()
            };
            hooks.run(HookEvent::PostExec, &mut post_ctx, Some(state));
        }
        return (builtin.exit, builtin.exit_code);
    }

    let (exit_code, duration_ms) = run_external_command(&effective_cmd, &state.cwd);
    let mut post_ctx = HookContext {
        cwd: state.cwd.display().to_string(),
        cmd: Some(effective_cmd),
        exit_code: Some(exit_code),
        duration_ms: Some(duration_ms),
        skip_infer: false,
        ..Default::default()
    };
    hooks.run(HookEvent::PostExec, &mut post_ctx, Some(state));
    (false, exit_code)
}

fn run_non_tty_repl(state: &mut ShellState, hooks: &HookManager) -> i32 {
    let stdin = io::stdin();
    let mut last_code = 0;
    for line_res in stdin.lock().lines() {
        let Ok(line) = line_res else { break };
        let (should_exit, code) = execute_line(&line, state, hooks);
        last_code = code;
        if should_exit {
            break;
        }
    }
    let mut exit_ctx = HookContext {
        cwd: state.cwd.display().to_string(),
        ..Default::default()
    };
    hooks.run(HookEvent::OnExit, &mut exit_ctx, Some(state));
    last_code
}

fn build_status_hint(state: &ShellState, max_cols: usize) -> String {
    let engine = &state.infer_engine;
    if !engine.is_enabled() {
        return truncate_width(
            "  ⏸ AI推測OFF (:ai on で有効化 / :help で一覧)",
            max_cols,
        );
    }
    match engine.status() {
        InferStatus::Running => truncate_width(
            &format!("  ⏳ 推測中... ({} で履歴から作業内容を解析)", engine.model()),
            max_cols,
        ),
        InferStatus::Ready => {
            if let Some(res) = engine.last_result() {
                let top = res
                    .commands
                    .first()
                    .map(|c| format!(" │ 次: {}", c.cmd))
                    .unwrap_or_default();
                return truncate_width(
                    &format!("  💡 {}{top}  [Ctrl+G:候補 / Ctrl+F:挿入]", res.task),
                    max_cols,
                );
            }
            truncate_width("  💡 履歴待機中 (:infer で推測 / :help でヘルプ)", max_cols)
        }
        InferStatus::Error => {
            let err = engine.last_error().unwrap_or_else(|| "error".to_string());
            truncate_width(
                &format!("  ⚠ 推測失敗: {err}  [:infer で再試行]"),
                max_cols,
            )
        }
        InferStatus::Disabled => truncate_width(
            "  ⏸ AI推測OFF (:ai on で有効化 / :help で一覧)",
            max_cols,
        ),
        InferStatus::Idle => {
            truncate_width("  💡 履歴待機中 (:infer で推測 / :help でヘルプ)", max_cols)
        }
    }
}

fn complete_path_token(
    buf: &[char],
    cursor: usize,
    cwd: &Path,
) -> Option<(Vec<char>, usize, Vec<String>)> {
    let before: String = buf[..cursor].iter().collect();
    let after: String = buf[cursor..].iter().collect();

    let token_start = before
        .rfind(char::is_whitespace)
        .map(|i| i + 1)
        .unwrap_or(0);
    let token = &before[token_start..];
    let clean_token = token.trim_start_matches(['\'', '"']);

    let sep_idx = clean_token.rfind(['/', '\\']);
    let (dir_part, base_part) = match sep_idx {
        Some(idx) => (&clean_token[..=idx], &clean_token[idx + 1..]),
        None => ("", clean_token),
    };

    let search_dir = if dir_part.is_empty() {
        cwd.to_path_buf()
    } else {
        cwd.join(dir_part)
    };
    let rd = fs::read_dir(&search_dir).ok()?;

    let base_lower = base_part.to_lowercase();
    let mut matches = Vec::new();
    for entry in rd.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if name.to_lowercase().starts_with(&base_lower) {
            let is_dir = entry.file_type().map(|t| t.is_dir()).unwrap_or(false);
            let mut item = format!("{dir_part}{name}");
            if is_dir {
                item.push(std::path::MAIN_SEPARATOR);
            }
            matches.push(item);
        }
    }
    matches.sort();
    if matches.is_empty() {
        return None;
    }

    let replacement = if matches.len() == 1 {
        matches[0].clone()
    } else {
        let mut lcp: Vec<char> = matches[0].chars().collect();
        for m in &matches[1..] {
            let m_chars: Vec<char> = m.chars().collect();
            let mut j = 0;
            while j < lcp.len() && j < m_chars.len() && lcp[j] == m_chars[j] {
                j += 1;
            }
            lcp.truncate(j);
        }
        lcp.into_iter().collect()
    };

    let quoted = if replacement.contains(' ') {
        format!("\"{replacement}\"")
    } else {
        replacement
    };
    let next_before = format!("{}{}", &before[..token_start], quoted);
    let next_cursor = next_before.chars().count();
    let next_buf: Vec<char> = format!("{next_before}{after}").chars().collect();
    Some((next_buf, next_cursor, matches))
}

fn run_tty_repl(state: &mut ShellState, hooks: &HookManager) -> i32 {
    install_ctrl_handler();

    let (ui_tx, ui_rx) = mpsc::channel::<()>();
    state.ui_tx = Some(ui_tx);

    let mut start_ctx = HookContext {
        cwd: state.cwd.display().to_string(),
        ..Default::default()
    };
    hooks.run(HookEvent::OnStart, &mut start_ctx, Some(state));

    let mut stdout = io::stdout();
    let _ = writeln!(
        stdout,
        "\x1b[36mAgShell (Rust)\x1b[0m started (history: external={}, agshell={}, model={})",
        state.external_history.len(),
        state.agshell_history.len(),
        state.infer_engine.model()
    );
    let _ = writeln!(
        stdout,
        "\x1b[2mヒント: Ctrl+G で候補ピッカー / Ctrl+F で先頭候補挿入 / :help でコマンド一覧\x1b[0m"
    );
    let _ = stdout.flush();

    let Ok(mut raw) = RawTerminal::enter() else {
        return run_non_tty_repl(state, hooks);
    };

    let mut buffer: Vec<char> = Vec::new();
    let mut cursor: usize = 0;
    let mut hist_index: Option<usize> = None;
    let mut draft_buffer: Vec<char> = Vec::new();
    let mut below_lines_drawn: usize = 0;
    let mut picker_open = false;
    let mut picker_index: usize = 0;
    let mut search_mode = false;
    let mut search_query = String::new();
    let mut search_offset: usize = 0;

    let clear_below = |out: &mut io::Stdout, drawn: &mut usize| {
        if *drawn == 0 {
            return;
        }
        let mut seq = String::new();
        for _ in 0..*drawn {
            seq.push_str("\n\r\x1b[2K");
        }
        seq.push_str(&format!("\x1b[{}A", *drawn));
        let _ = out.write_all(seq.as_bytes());
        let _ = out.flush();
        *drawn = 0;
    };

    let find_search_match = |query: &str, offset: usize, nav: &[String]| -> String {
        if query.is_empty() {
            return String::new();
        }
        let q = query.to_lowercase();
        let mut hits = 0usize;
        for cmd in nav.iter().rev() {
            if cmd.to_lowercase().contains(&q) {
                if hits == offset {
                    return cmd.clone();
                }
                hits += 1;
            }
        }
        String::new()
    };

    let render = |out: &mut io::Stdout,
                  state: &ShellState,
                  buffer: &[char],
                  cursor: usize,
                  below_lines_drawn: &mut usize,
                  picker_open: bool,
                  picker_index: &mut usize,
                  search_mode: bool,
                  search_query: &str,
                  search_offset: usize| {
        let cols = terminal_cols();
        clear_below(out, below_lines_drawn);

        if search_mode {
            let matched = find_search_match(search_query, search_offset, &state.nav_history);
            let line = format!("(reverse-i-search)'{search_query}': {matched}");
            let truncated = truncate_width(&line, cols.saturating_sub(1));
            let _ = write!(out, "\r\x1b[2K{truncated}");
            let _ = out.flush();
            return;
        }

        let (prompt_styled, prompt_width) = make_prompt(&state.cwd);
        let buf_str: String = buffer.iter().collect();
        let before_cursor: String = buffer[..cursor].iter().collect();
        let total_width = prompt_width + display_width(&buf_str);
        let can_draw_below = total_width < cols.saturating_sub(1);

        let _ = write!(out, "\r\x1b[2K{prompt_styled}{buf_str}");
        let cursor_col = (prompt_width + display_width(&before_cursor) + 1).min(cols);

        if picker_open {
            let mut lines = Vec::new();
            match state.infer_engine.status() {
                InferStatus::Running => {
                    lines.push(format!(
                        "  \x1b[33m⏳ 推測中 ({})... 完了すると自動で更新されます [Esc:閉じる]\x1b[0m",
                        state.infer_engine.model()
                    ));
                }
                _ => {
                    if let Some(res) = state.infer_engine.last_result() {
                        lines.push(format!(
                            "  \x1b[36m┌ 作業推測:\x1b[0m {}",
                            truncate_width(&res.task, cols.saturating_sub(16).max(20))
                        ));
                        if res.commands.is_empty() {
                            lines.push("  \x1b[2m│ (候補なし — r で再推測)\x1b[0m".to_string());
                        } else {
                            if *picker_index >= res.commands.len() {
                                *picker_index = res.commands.len() - 1;
                            }
                            for (i, item) in res.commands.iter().enumerate() {
                                let selected = i == *picker_index;
                                let mark = if selected { "\x1b[36m>\x1b[0m" } else { " " };
                                let reason = if item.reason.is_empty() {
                                    String::new()
                                } else {
                                    format!(" — {}", item.reason)
                                };
                                let raw = format!("[{}] {}{reason}", i + 1, item.cmd);
                                let text = truncate_width(&raw, cols.saturating_sub(8).max(20));
                                if selected {
                                    lines.push(format!("  │ {mark} \x1b[1;32m{text}\x1b[0m"));
                                } else {
                                    lines.push(format!("  │ {mark} {text}"));
                                }
                            }
                        }
                        lines.push(
                            "  \x1b[2m└ [↑↓/1-5:選択  Enter:入力欄へ挿入  r:再推測  Esc:閉じる]\x1b[0m"
                                .to_string(),
                        );
                    } else {
                        let msg = state
                            .infer_engine
                            .last_error()
                            .map(|e| format!("エラー: {e}"))
                            .unwrap_or_else(|| "まだ推測結果がありません".to_string());
                        lines.push(format!(
                            "  \x1b[33m{} [r:推測実行 / Esc:閉じる]\x1b[0m",
                            truncate_width(&msg, cols.saturating_sub(4))
                        ));
                    }
                }
            }

            if can_draw_below && !lines.is_empty() {
                let mut seq = String::new();
                for l in &lines {
                    seq.push_str(&format!("\n\r\x1b[2K{l}"));
                }
                seq.push_str(&format!("\x1b[{}A\r", lines.len()));
                if cursor_col > 1 {
                    seq.push_str(&format!("\x1b[{}C", cursor_col - 1));
                }
                let _ = out.write_all(seq.as_bytes());
                *below_lines_drawn = lines.len();
            }
            let _ = out.flush();
            return;
        }

        if can_draw_below {
            let hint = build_status_hint(state, cols.saturating_sub(2));
            let mut seq = format!("\n\r\x1b[2K\x1b[2m{hint}\x1b[0m\x1b[1A\r");
            if cursor_col > 1 {
                seq.push_str(&format!("\x1b[{}C", cursor_col - 1));
            }
            let _ = out.write_all(seq.as_bytes());
            *below_lines_drawn = 1;
        }
        let _ = out.flush();
    };

    render(
        &mut stdout,
        state,
        &buffer,
        cursor,
        &mut below_lines_drawn,
        picker_open,
        &mut picker_index,
        search_mode,
        &search_query,
        search_offset,
    );

    let mut last_exit_code = 0;

    loop {
        let mut need_redraw = false;
        while ui_rx.try_recv().is_ok() {
            need_redraw = true;
        }
        if need_redraw {
            render(
                &mut stdout,
                state,
                &buffer,
                cursor,
                &mut below_lines_drawn,
                picker_open,
                &mut picker_index,
                search_mode,
                &search_query,
                search_offset,
            );
        }

        let Some(ev) = raw.poll_event(50) else {
            continue;
        };

        let key = match ev {
            TermEvent::Resize => {
                render(
                    &mut stdout,
                    state,
                    &buffer,
                    cursor,
                    &mut below_lines_drawn,
                    picker_open,
                    &mut picker_index,
                    search_mode,
                    &search_query,
                    search_offset,
                );
                continue;
            }
            TermEvent::Key(k) => k,
        };

        let ctrl = key.ctrl;
        let alt = key.alt;

        if search_mode {
            match key.code {
                KeyCode::Char('r') if ctrl => {
                    search_offset += 1;
                }
                KeyCode::Esc => {
                    search_mode = false;
                }
                KeyCode::Char('c') | KeyCode::Char('g') if ctrl => {
                    search_mode = false;
                }
                KeyCode::Enter => {
                    let matched =
                        find_search_match(&search_query, search_offset, &state.nav_history);
                    search_mode = false;
                    if !matched.is_empty() {
                        buffer = matched.chars().collect();
                        cursor = buffer.len();
                    }
                }
                KeyCode::Backspace => {
                    search_query.pop();
                    search_offset = 0;
                }
                KeyCode::Char(ch) if !ctrl && !alt => {
                    search_query.push(ch);
                    search_offset = 0;
                }
                _ => {}
            }
            render(
                &mut stdout,
                state,
                &buffer,
                cursor,
                &mut below_lines_drawn,
                picker_open,
                &mut picker_index,
                search_mode,
                &search_query,
                search_offset,
            );
            continue;
        }

        if picker_open {
            let cmd_count = state
                .infer_engine
                .last_result()
                .map(|r| r.commands.len())
                .unwrap_or(0);
            let mut handled_picker = true;
            match key.code {
                KeyCode::Esc => picker_open = false,
                KeyCode::Char('g') | KeyCode::Char('c') if ctrl => picker_open = false,
                KeyCode::Up | KeyCode::Char('k') if !ctrl => {
                    if cmd_count > 0 {
                        picker_index = if picker_index == 0 {
                            cmd_count - 1
                        } else {
                            picker_index - 1
                        };
                    }
                }
                KeyCode::Down | KeyCode::Char('j') if !ctrl => {
                    if cmd_count > 0 {
                        picker_index = (picker_index + 1) % cmd_count;
                    }
                }
                KeyCode::Enter => {
                    if let Some(res) = state.infer_engine.last_result() {
                        if let Some(item) = res.commands.get(picker_index) {
                            buffer = item.cmd.chars().collect();
                            cursor = buffer.len();
                        }
                    }
                    picker_open = false;
                }
                KeyCode::Char(c) if ('1'..='9').contains(&c) && !ctrl => {
                    let idx = (c as usize) - ('1' as usize);
                    if let Some(res) = state.infer_engine.last_result() {
                        if let Some(item) = res.commands.get(idx) {
                            buffer = item.cmd.chars().collect();
                            cursor = buffer.len();
                            picker_open = false;
                        }
                    }
                }
                KeyCode::Char('r') | KeyCode::Char('R') if !ctrl => {
                    let prev_enabled = state.infer_engine.is_enabled();
                    if !prev_enabled {
                        state.infer_engine.set_enabled(true);
                    }
                    state.trigger_inference_bg("picker-refresh", hooks);
                    if !prev_enabled {
                        state.infer_engine.set_enabled(false);
                    }
                }
                _ => {
                    picker_open = false;
                    handled_picker = false;
                }
            }
            if handled_picker {
                render(
                    &mut stdout,
                    state,
                    &buffer,
                    cursor,
                    &mut below_lines_drawn,
                    picker_open,
                    &mut picker_index,
                    search_mode,
                    &search_query,
                    search_offset,
                );
                continue;
            }
        }

        if ctrl {
            match key.code {
                KeyCode::Char('c') => {
                    clear_below(&mut stdout, &mut below_lines_drawn);
                    let _ = write!(stdout, "^C\r\n");
                    let _ = stdout.flush();
                    buffer.clear();
                    cursor = 0;
                    hist_index = None;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('d') if buffer.is_empty() => {
                    clear_below(&mut stdout, &mut below_lines_drawn);
                    let _ = write!(stdout, "\r\n");
                    let _ = stdout.flush();
                    break;
                }
                KeyCode::Char('g') => {
                    picker_open = !picker_open;
                    picker_index = 0;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('f') if cursor == buffer.len() => {
                    if let Some(res) = state.infer_engine.last_result() {
                        if let Some(first) = res.commands.first() {
                            let cur: String = buffer.iter().collect();
                            if cur.trim().is_empty() || first.cmd.starts_with(&cur) {
                                buffer = first.cmd.chars().collect();
                                cursor = buffer.len();
                                render(
                                    &mut stdout,
                                    state,
                                    &buffer,
                                    cursor,
                                    &mut below_lines_drawn,
                                    picker_open,
                                    &mut picker_index,
                                    search_mode,
                                    &search_query,
                                    search_offset,
                                );
                            }
                        }
                    }
                    continue;
                }
                KeyCode::Char('r') => {
                    search_mode = true;
                    search_query.clear();
                    search_offset = 0;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('l') => {
                    clear_below(&mut stdout, &mut below_lines_drawn);
                    let _ = write!(stdout, "\x1b[2J\x1b[H");
                    let _ = stdout.flush();
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('a') => {
                    cursor = 0;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('e') => {
                    cursor = buffer.len();
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('u') => {
                    buffer.drain(..cursor);
                    cursor = 0;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('k') => {
                    buffer.truncate(cursor);
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                KeyCode::Char('w') => {
                    let mut pos = cursor;
                    while pos > 0 && buffer[pos - 1].is_whitespace() {
                        pos -= 1;
                    }
                    while pos > 0 && !buffer[pos - 1].is_whitespace() {
                        pos -= 1;
                    }
                    buffer.drain(pos..cursor);
                    cursor = pos;
                    render(
                        &mut stdout,
                        state,
                        &buffer,
                        cursor,
                        &mut below_lines_drawn,
                        picker_open,
                        &mut picker_index,
                        search_mode,
                        &search_query,
                        search_offset,
                    );
                    continue;
                }
                _ => {}
            }
        }

        if alt && key.code == KeyCode::Right && cursor == buffer.len() {
            if let Some(res) = state.infer_engine.last_result() {
                if let Some(first) = res.commands.first() {
                    let cur: String = buffer.iter().collect();
                    if cur.trim().is_empty() || first.cmd.starts_with(&cur) {
                        buffer = first.cmd.chars().collect();
                        cursor = buffer.len();
                    }
                }
            }
            render(
                &mut stdout,
                state,
                &buffer,
                cursor,
                &mut below_lines_drawn,
                picker_open,
                &mut picker_index,
                search_mode,
                &search_query,
                search_offset,
            );
            continue;
        }

        match key.code {
            KeyCode::Enter => {
                let line: String = buffer.iter().collect();
                picker_open = false;
                search_mode = false;
                clear_below(&mut stdout, &mut below_lines_drawn);
                let _ = write!(stdout, "\r\n");
                let _ = stdout.flush();
                buffer.clear();
                cursor = 0;
                hist_index = None;
                draft_buffer.clear();

                if !line.trim().is_empty() {
                    raw.suspend();
                    set_child_running(true);
                    let (should_exit, code) = execute_line(&line, state, hooks);
                    set_child_running(false);
                    last_exit_code = code;
                    if should_exit {
                        break;
                    }
                    let _ = raw.resume();
                }
            }
            KeyCode::Tab => {
                if let Some((next_buf, next_cur, matches)) =
                    complete_path_token(&buffer, cursor, &state.cwd)
                {
                    buffer = next_buf;
                    cursor = next_cur;
                    if matches.len() > 1 {
                        clear_below(&mut stdout, &mut below_lines_drawn);
                        let preview: Vec<&str> = matches.iter().take(12).map(|s| s.as_str()).collect();
                        let _ = write!(stdout, "\r\n{}\r\n", preview.join("  "));
                    }
                }
            }
            KeyCode::Up => {
                if !state.nav_history.is_empty() {
                    let next_idx = match hist_index {
                        None => {
                            draft_buffer = buffer.clone();
                            state.nav_history.len() - 1
                        }
                        Some(i) => i.saturating_sub(1),
                    };
                    hist_index = Some(next_idx);
                    buffer = state.nav_history[next_idx].chars().collect();
                    cursor = buffer.len();
                }
            }
            KeyCode::Down => {
                if let Some(i) = hist_index {
                    if i + 1 < state.nav_history.len() {
                        let next_idx = i + 1;
                        hist_index = Some(next_idx);
                        buffer = state.nav_history[next_idx].chars().collect();
                    } else {
                        hist_index = None;
                        buffer = draft_buffer.clone();
                    }
                    cursor = buffer.len();
                }
            }
            KeyCode::Left => {
                if cursor > 0 {
                    cursor -= 1;
                }
            }
            KeyCode::Right => {
                if cursor < buffer.len() {
                    cursor += 1;
                }
            }
            KeyCode::Home => cursor = 0,
            KeyCode::End => cursor = buffer.len(),
            KeyCode::Backspace => {
                if cursor > 0 {
                    buffer.remove(cursor - 1);
                    cursor -= 1;
                }
            }
            KeyCode::Delete => {
                if cursor < buffer.len() {
                    buffer.remove(cursor);
                }
            }
            KeyCode::Char(ch) if !ctrl && !alt => {
                if !ch.is_control() {
                    buffer.insert(cursor, ch);
                    cursor += 1;
                    hist_index = None;
                }
            }
            _ => {}
        }

        render(
            &mut stdout,
            state,
            &buffer,
            cursor,
            &mut below_lines_drawn,
            picker_open,
            &mut picker_index,
            search_mode,
            &search_query,
            search_offset,
        );
    }

    let mut exit_ctx = HookContext {
        cwd: state.cwd.display().to_string(),
        ..Default::default()
    };
    hooks.run(HookEvent::OnExit, &mut exit_ctx, Some(state));
    last_exit_code
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn display_width_and_truncate_handle_cjk_and_ansi() {
        assert_eq!(display_width("abc"), 3);
        assert_eq!(display_width("作業"), 4);
        assert_eq!(display_width("\x1b[36m[AgShell]\x1b[0m 日本語"), 16);
        assert_eq!(truncate_width("abcdef", 4), "abc…");
        assert_eq!(truncate_width("作業内容テスト", 7), "作業内…");
        assert_eq!(truncate_width("\x1b[32mhello\x1b[0m", 10), "hello");
    }
}
