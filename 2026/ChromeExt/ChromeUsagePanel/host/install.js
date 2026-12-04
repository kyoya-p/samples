// 🤖[AI 生成・編集を含む (Antigravity)]
// Chrome / Edge Native Messaging Host (com.kyoya.usage_panel) を HKCU レジストリに登録/解除する
// Claude 版・Antigravity 版の2拡張機能 ID を両方 allowed_origins に登録する
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { execFileSync } = require('child_process');

const HOST_NAME = 'com.kyoya.usage_panel';
const HOST_DIR = __dirname;
const MANIFEST_JSON = path.join(HOST_DIR, `${HOST_NAME}.json`);
const HOST_CMD = path.join(HOST_DIR, 'host.cmd');
const EXT_MANIFESTS = [
  { name: 'claude', path: path.join(path.dirname(HOST_DIR), 'claude', 'manifest.json') },
  { name: 'agy', path: path.join(path.dirname(HOST_DIR), 'agy', 'manifest.json') },
];

const CONFIG_JSON = path.join(HOST_DIR, 'host.config.json');

// 🤖 AI変更: ツール(AgUtils)の絶対パスを --tools-root または環境変数 USAGE_TOOLS_ROOT で受け取る（相対パス推定はしない）
function resolveToolsRoot(args) {
  const i = args.indexOf('--tools-root');
  const v = (i >= 0 && args[i + 1]) || process.env.USAGE_TOOLS_ROOT;
  if (!v) throw new Error('--tools-root <AgUtils の絶対パス>（または環境変数 USAGE_TOOLS_ROOT）が必要です');
  const root = path.resolve(v);
  for (const t of ['ClaudeCodeTools', 'AgyTools']) {
    if (!fs.existsSync(path.join(root, t))) throw new Error(`${path.join(root, t)} が存在しません`);
  }
  return root;
}

const REG_KEYS = [
  `HKCU\\Software\\Google\\Chrome\\NativeMessagingHosts\\${HOST_NAME}`,
  `HKCU\\Software\\Microsoft\\Edge\\NativeMessagingHosts\\${HOST_NAME}`,
];

function computeExtensionIdFromKey(keyB64) {
  const der = Buffer.from(keyB64, 'base64');
  const hash = crypto.createHash('sha256').update(der).digest('hex').slice(0, 32);
  return [...hash].map(c => String.fromCharCode(97 + parseInt(c, 16))).join('');
}

function main() {
  const args = process.argv.slice(2);
  if (args.includes('--uninstall')) {
    for (const regKey of REG_KEYS) {
      try {
        execFileSync('reg', ['delete', regKey, '/f'], { stdio: 'pipe' });
        console.log('Removed:', regKey);
      } catch {
        console.log('Not present:', regKey);
      }
    }
    return;
  }

  const toolsRoot = resolveToolsRoot(args);
  fs.writeFileSync(CONFIG_JSON, JSON.stringify({ toolsRoot }, null, 2) + '\n', 'utf8');
  console.log('Written host config:', CONFIG_JSON, '(toolsRoot=' + toolsRoot + ')');

  const origins = [];
  for (const item of EXT_MANIFESTS) {
    const extManifest = JSON.parse(fs.readFileSync(item.path, 'utf8'));
    if (!extManifest.key) {
      throw new Error(`"key" field not found in ${item.path}`);
    }
    const extId = computeExtensionIdFromKey(extManifest.key);
    origins.push(`chrome-extension://${extId}/`);
    console.log(`Extension ID (${item.name}):`, extId);
  }

  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--extra-id' && args[i + 1]) {
      origins.push(`chrome-extension://${args[i + 1]}/`);
      i++;
    }
  }

  const hostManifest = {
    name: HOST_NAME,
    description: 'AI Usage Panel Native Messaging Host (Claude Code & Antigravity)',
    path: HOST_CMD,
    type: 'stdio',
    allowed_origins: [...new Set(origins)],
  };

  fs.writeFileSync(MANIFEST_JSON, JSON.stringify(hostManifest, null, 2) + '\n', 'utf8');
  console.log('Written host manifest:', MANIFEST_JSON);

  for (const regKey of REG_KEYS) {
    execFileSync('reg', ['add', regKey, '/ve', '/t', 'REG_SZ', '/d', MANIFEST_JSON, '/f'], { stdio: 'inherit' });
    console.log('Registered:', regKey);
  }
}

if (require.main === module) {
  main();
}

module.exports = { computeExtensionIdFromKey, HOST_NAME, MANIFEST_JSON, HOST_CMD };
