mod context;
mod executor;
mod history;
mod hooks;
mod infer;
mod repl;
mod term;

use executor::format_inference_lines;
use history::{
    find_external_history_paths, get_agshell_history_path, get_data_dir,
    get_merged_command_list, load_agshell_history, load_external_history,
};
use hooks::{HookManager, ShellState};
use infer::{InferenceEngine, DEFAULT_MODEL};
use repl::start_repl;

struct CliOptions {
    model: String,
    ai: bool,
    infer_only: bool,
    json: bool,
    help: bool,
}

fn parse_args() -> CliOptions {
    let mut opts = CliOptions {
        model: InferenceEngine::default_model(),
        ai: true,
        infer_only: false,
        json: false,
        help: false,
    };

    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "-h" | "--help" => opts.help = true,
            "--no-ai" => opts.ai = false,
            "--infer-only" => opts.infer_only = true,
            "--json" => opts.json = true,
            "--model" => {
                if let Some(m) = args.next() {
                    opts.model = m;
                }
            }
            _ => {
                if let Some(m) = arg.strip_prefix("--model=") {
                    opts.model = m.to_string();
                }
            }
        }
    }
    opts
}

fn print_usage() {
    println!(
        "\
AgShell (Rust) — 過去のコマンド履歴から作業内容を推測しコマンドを提案する自分用フックシェル

使い方:
  agshell [options]

オプション:
  --infer-only     履歴から作業内容と次コマンドを1回推測して出力し終了
  --json           --infer-only 時に JSON をそのまま出力
  --model <name>   agy -p で使用するモデル (既定: {DEFAULT_MODEL})
  --no-ai          バックグラウンド AI 推測を無効化して起動
  -h, --help       このヘルプを表示"
    );
}

fn main() {
    let opts = parse_args();
    if opts.help {
        print_usage();
        return;
    }

    let cwd = std::env::current_dir().unwrap_or_else(|_| std::path::PathBuf::from("."));
    let data_dir = get_data_dir();
    let history_path = get_agshell_history_path(&data_dir);
    let user_hooks_dir = data_dir.join("hooks");

    let ext_paths = find_external_history_paths();
    let external_history = load_external_history(60, &ext_paths);
    let agshell_history = load_agshell_history(&history_path, 100);
    let nav_history = get_merged_command_list(&agshell_history, &external_history, 200);

    let hooks = HookManager::new();
    hooks.register_builtins();
    hooks.load_external_dir(&user_hooks_dir);

    let infer_engine = InferenceEngine::new(opts.model, opts.ai);

    let mut state = ShellState {
        cwd: cwd.clone(),
        prev_cwd: cwd,
        history_path,
        user_hooks_dir,
        external_history,
        agshell_history,
        nav_history,
        infer_engine,
        ui_tx: None,
    };

    if opts.infer_only {
        state.infer_engine.set_enabled(true);
        match state.trigger_inference_sync("infer-only", &hooks) {
            Ok(result) => {
                if opts.json {
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&result).unwrap_or_else(|_| "{}".into())
                    );
                } else {
                    println!("ディレクトリ: {}", state.cwd.display());
                    for line in format_inference_lines(&result) {
                        println!("{line}");
                    }
                }
            }
            Err(err) => {
                eprintln!("推測に失敗しました: {err}");
                std::process::exit(1);
            }
        }
        return;
    }

    let code = start_repl(&mut state, &hooks);
    std::process::exit(code);
}
