import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const HTML_PATH = path.join(ROOT, "tla2nl.html");

function extractScripts(html) {
  const scripts = {};
  const re = /<script\s+id="([^"]+)">([\s\S]*?)<\/script>/g;
  let m;
  while ((m = re.exec(html)) !== null) {
    scripts[m[1]] = m[2];
  }
  return scripts;
}

function loadSandbox() {
  const html = fs.readFileSync(HTML_PATH, "utf-8");
  const scripts = extractScripts(html);
  assert.ok(scripts["tla2nl-presets"], "tla2nl-presets script block missing");
  assert.ok(scripts["tla2nl-engine"], "tla2nl-engine script block missing");
  assert.ok(scripts["tla2nl-ui"], "tla2nl-ui script block missing");

  // Compile all script blocks to verify zero JS syntax errors
  for (const [id, code] of Object.entries(scripts)) {
    new vm.Script(code, { filename: `tla2nl.html#${id}` });
  }

  const sandbox = { globalThis: null, console };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(scripts["tla2nl-presets"], sandbox);
  vm.runInContext(scripts["tla2nl-engine"], sandbox);
  vm.runInContext(scripts["tla2nl-ui"], sandbox); // guarded for non-browser
  return sandbox;
}

test("embedded presets match workspace files", () => {
  const { TLA2NL_PRESETS } = loadSandbox();
  assert.equal(
    TLA2NL_PRESETS.bschoices.tla,
    fs.readFileSync(path.join(ROOT, "s3_battlespirits/BSChoices.tla"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.bschoices.fieldTla,
    fs.readFileSync(path.join(ROOT, "s3_battlespirits/BSField.tla"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.bschoices.cfg,
    fs.readFileSync(path.join(ROOT, "s3_battlespirits/BSChoices.cfg"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.bschoices.mapJson,
    fs.readFileSync(path.join(ROOT, "s3_battlespirits/BSChoices.map.json"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.bsfield.tla,
    fs.readFileSync(path.join(ROOT, "s3_battlespirits/BSField.tla"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.counter_safe.tla,
    fs.readFileSync(path.join(ROOT, "s1_safe/Counter.tla"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.counter_safe.cfg,
    fs.readFileSync(path.join(ROOT, "s1_safe/Counter.cfg"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.counter_unsafe.tla,
    fs.readFileSync(path.join(ROOT, "s2_unsafe/Counter.tla"), "utf-8")
  );
  assert.equal(
    TLA2NL_PRESETS.counter_unsafe.cfg,
    fs.readFileSync(path.join(ROOT, "s2_unsafe/Counter.cfg"), "utf-8")
  );
});

test("parseCfg and parseTlaModule classify BSChoices and Counter", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();

  const bsCfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const bsMod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.bschoices.tla, bsCfg);
  assert.equal(bsMod.name, "BSChoices");
  assert.equal(bsCfg.invariants.length, 7);
  const bsByName = Object.fromEntries(bsMod.definitions.map((d) => [d.name, d]));
  for (const inv of bsCfg.invariants) {
    assert.equal(bsByName[inv].kind, "invariant");
  }
  assert.equal(bsByName.Init.kind, "init");
  assert.equal(bsByName.Next.kind, "next");
  assert.equal(bsByName.Spec.kind, "spec");

  const cCfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.counter_safe.cfg);
  const cMod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.counter_safe.tla, cCfg);
  const cByName = Object.fromEntries(cMod.definitions.map((d) => [d.name, d]));
  assert.equal(cByName.TypeOK.kind, "invariant");
  assert.equal(cByName.FinalCountCorrect.kind, "invariant");
  assert.equal(cByName.Increment.kind, "transition");
});

test("expression translator handles core TLA+ constructs", () => {
  const { Tla2Nl } = loadSandbox();
  const tr = new Tla2Nl.TlaExprTranslator();

  assert.match(tr.translate(String.raw`\A p \in Procs : pc[p] = "done"`), /すべてについて/);
  assert.match(tr.translate(String.raw`\E p \in Procs : Increment(p)`), /存在する/);
  assert.match(tr.translate(String.raw`CHOOSE x \in S : x > 0`), /1つ選ぶ/);
  assert.match(tr.translate(String.raw`CHOOSE x \in S : TRUE`), /任意に1つ選ぶ/);
  assert.match(tr.translate("IF a < b THEN a ELSE b"), /もし.*ならば.*そうでなければ/);
  assert.match(tr.translate('CASE x = 1 -> "one" [] OTHER -> "other"'), /場合分け.*それ以外のとき/);
  assert.match(tr.translate("LET s == 1 + 2 IN s * 3"), /とおくと/);
  assert.match(tr.translate("[pc EXCEPT ![p] = @ + 1]"), /更新したもの/);
  assert.match(tr.translate("[pc EXCEPT ![p] = @ + 1]"), /元の値/);

  const fn = tr.translate(String.raw`[p \in Procs |-> "read"]`);
  assert.match(fn, /写す関数/);
  assert.ok(!fn.includes("「「"), "should avoid double Japanese corner brackets");

  assert.match(tr.translate(String.raw`{ x \in S : x > 0 }`), /を満たす.*の集合/);
  assert.match(tr.translate(String.raw`{ x + 1 : x \in S }`), /に対する.*の集合/);
  assert.match(tr.translate("UNCHANGED <<count, temp>>"), /変化しない/);
  assert.equal(tr.translate("count' = count + 1"), "次状態の count を count + 1 に更新する");
  assert.match(tr.translate("WF_vars(Next)"), /弱公平性/);
  assert.match(tr.translate(String.raw`Init /\ [][Next]_vars`), /常に/);
  assert.match(tr.translate(String.raw`x = "a /\ b => c"`), /「a \/\\ b => c」/);
});

test("BSChoices nested TypeOK bullets, domain map, bilingual, and formatters", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.bschoices.tla, cfg);
  const dmap = JSON.parse(TLA2NL_PRESETS.bschoices.mapJson);

  const tr = new Tla2Nl.TlaExprTranslator(dmap, false);
  const trBi = new Tla2Nl.TlaExprTranslator(dmap, true);

  const typeOk = mod.definitions.find((d) => d.name === "TypeOK");
  const rendered = tr.translate(typeOk.body);
  assert.ok(
    rendered.includes("- {1, 2} の要素 id のすべてについて、以下のすべてを満たす:\n  - 両プレイヤー盤面[id].ライフ"),
    "TypeOK should preserve nested bullet indentation under quantifier"
  );

  const biOut = trBi.translate('step = "MAIN"');
  assert.ok(biOut.includes("現在ステップ(step)"));
  assert.ok(biOut.includes("「メインステップ(MAIN)」"));

  // Output modes
  const secs = new Set(["invariant"]);
  const jsonStr = Tla2Nl.formatTextOutput(mod, tr, "json", secs, null, false);
  const parsed = JSON.parse(jsonStr);
  assert.equal(parsed.module, "BSChoices");
  assert.equal(parsed.definitions.length, 7);

  const plain = Tla2Nl.formatTextOutput(mod, tr, "plain", new Set(["all"]), /^CoreConservation$/, false);
  assert.match(plain, /\[INVARIANT\] CoreConservation:/);

  const sbs = Tla2Nl.formatTextOutput(mod, tr, "side-by-side", new Set(["init"]), null, false);
  assert.match(sbs, /```tla/);

  const md = Tla2Nl.formatTextOutput(mod, tr, "md", secs, null, false);
  assert.match(md, /## 不変条件/);
});

test("nlTextToHtml builds nested ul/li and escapes HTML safely", () => {
  const { Tla2Nl } = loadSandbox();
  const sample = "以下のすべてを満たす:\n- <script>alert(1)</script>\n  - ネスト項目 <<x>>";
  const html = Tla2Nl.nlTextToHtml(sample);
  assert.ok(!html.includes("<script>"), "raw <script> tag must be escaped");
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(html.includes("<ul><li>&lt;script&gt;alert(1)&lt;/script&gt;<ul><li>ネスト項目 &lt;&lt;x&gt;&gt;</li></ul></li></ul>"));
});

test("layout enforces 50/50 left-source and right-translation panes", () => {
  const html = fs.readFileSync(HTML_PATH, "utf-8");
  assert.match(html, /grid-template-columns:\s*1fr\s+1fr\s*;/);
  assert.ok(html.includes('id="lineGutter"'));
  assert.ok(html.includes('id="tlaHighlight"'));
  assert.ok(html.includes("左: ソース"));
  assert.ok(html.includes("右: 和訳"));
});

test("highlightTla highlights keywords, variables, constants, operators, strings, comments", () => {
  const { Tla2Nl } = loadSandbox();
  const sample = [
    "---- MODULE Demo ----",
    "\\* IF VARIABLES should stay comment",
    "CONSTANT NumProcs",
    "VARIABLES turn, step",
    'Init == step = "MAIN" /\\ turn = 1 (* IF *)',
    "Next == IF turn = 1 THEN step' = \"END\" ELSE UNCHANGED <<turn, step>>",
  ].join("\n");
  const out = Tla2Nl.highlightTla(sample, {
    variables: new Set(["turn", "step"]),
    constants: new Set(["NumProcs"]),
    definitions: new Set(["Init", "Next"]),
  });
  assert.ok(out.includes('<span class="hl-kw">MODULE</span>'));
  assert.ok(out.includes('<span class="hl-kw">VARIABLES</span>'));
  assert.ok(out.includes('<span class="hl-kw">IF</span>'));
  assert.ok(out.includes('<span class="hl-kw">UNCHANGED</span>'));
  assert.match(out, /<span class="hl-const sym-ref"[^>]*>NumProcs<\/span>/);
  assert.match(out, /<span class="hl-var sym-ref"[^>]*>turn<\/span>/);
  assert.match(out, /<span class="hl-var sym-ref"[^>]*>step<\/span>/);
  assert.match(out, /<span class="hl-var sym-ref"[^>]*>step&#39;<\/span>/);
  assert.match(out, /<span class="hl-def sym-ref"[^>]*>Init<\/span>/);
  assert.ok(out.includes('<span class="hl-op">/\\</span>'));
  assert.ok(out.includes('<span class="hl-str">&quot;MAIN&quot;</span>'));
  assert.ok(out.includes('<span class="hl-comment">\\* IF VARIABLES should stay comment</span>'));
  assert.ok(out.includes('<span class="hl-comment">(* IF *)</span>'));

  const xss = Tla2Nl.highlightTla("<script>alert(1)</script>");
  assert.ok(!xss.includes("<script>"));
});

test("nlTextToHtml highlights mapped variable terms when highlightOpts provided", () => {
  const { Tla2Nl } = loadSandbox();
  const text = "現在ステップ = 「メインステップ」";
  const plain = Tla2Nl.nlTextToHtml(text);
  assert.ok(!plain.includes("hl-var-nl"));

  const hl = Tla2Nl.nlTextToHtml(text, { varTerms: ["現在ステップ"] });
  assert.ok(hl.includes('<span class="hl-var-nl">現在ステップ</span>'));
  assert.ok(hl.includes('<span class="hl-str-nl">「メインステップ」</span>'));
});

test("buildSymbolIndex and findSymbolAtOffset support Go to Definition", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.bschoices.tla, cfg);
  const symIdx = Tla2Nl.buildSymbolIndex(mod);

  assert.equal(symIdx.Init.kind, "init");
  assert.ok(symIdx.Init.line > 1);
  assert.equal(symIdx.turn.kind, "var");
  assert.ok(symIdx.turn.line > 1);
  assert.equal(symIdx.Reduction.kind, "helper");

  const sample = [
    "---- MODULE Jump ----",
    "CONSTANT NumProcs",
    "VARIABLES count, step",
    "Helper(x) == x + NumProcs",
    "\\* comment Helper",
    'Next == step\' = "MAIN" /\\ count = Helper(count) /\\ p.count = 1',
  ].join("\n");
  const m2 = Tla2Nl.parseTlaModule(sample, null);
  const idx2 = Tla2Nl.buildSymbolIndex(m2);
  assert.equal(idx2.NumProcs.line, 2);
  assert.equal(idx2.count.line, 3);
  assert.equal(idx2.step.line, 3);
  assert.equal(idx2.Helper.line, 4);

  assert.equal(Tla2Nl.findSymbolAtOffset(sample, sample.indexOf("step'") + 1, idx2), "step");
  assert.equal(Tla2Nl.findSymbolAtOffset(sample, sample.indexOf("step'") + 4, idx2), "step");
  assert.equal(Tla2Nl.findSymbolAtOffset(sample, sample.indexOf("Helper(count)") + 2, idx2), "Helper");
  assert.equal(Tla2Nl.findSymbolAtOffset(sample, sample.indexOf("comment Helper") + 9, idx2), null);
  assert.equal(Tla2Nl.findSymbolAtOffset(sample, sample.indexOf("p.count") + 3, idx2), null);

  const hlSrc = Tla2Nl.highlightTla(sample, {
    variables: new Set(m2.variables),
    constants: new Set(m2.constants),
    definitions: new Set(m2.definitions.map((d) => d.name)),
  });
  assert.ok(hlSrc.includes('data-sym="step"'));
  assert.ok(hlSrc.includes('data-sym="Helper"'));

  const nlHtml = Tla2Nl.nlTextToHtml("現在ステップ と コスト軽減量", {
    symMap: [
      { term: "現在ステップ", sym: "step", kind: "var" },
      { term: "コスト軽減量", sym: "Reduction", kind: "def" },
    ],
  });
  assert.ok(nlHtml.includes('class="hl-var-nl sym-ref" data-sym="step"'));
  assert.ok(nlHtml.includes('class="hl-def-nl sym-ref" data-sym="Reduction"'));
});

test("findSymbolReferences lists references excluding declaration, comments, strings, and fields", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.bschoices.tla, cfg);

  const redRefs = Tla2Nl.findSymbolReferences(TLA2NL_PRESETS.bschoices.tla, "Reduction", mod);
  assert.ok(redRefs.defLine > 1);
  assert.ok(redRefs.refs.length >= 4, "Reduction should be referenced in SummonCost and ASSUMEs");
  assert.ok(redRefs.refs.every((r) => !r.isDef && r.line !== redRefs.defLine));

  const stepRefs = Tla2Nl.findSymbolReferences(TLA2NL_PRESETS.bschoices.tla, "step", mod);
  assert.ok(stepRefs.refs.some((r) => r.lineText.includes("step'")), "primed step' should be listed as reference");
  assert.ok(stepRefs.refs.every((r) => r.enclosing !== "DECLARATION"));

  const sample = [
    "---- MODULE Refs ----",
    "VARIABLES count",
    "Helper(x) == x + count",
    "\\* count in comment",
    'Init == count = 0 /\\ p.count = 1 /\\ s = "count"',
  ].join("\n");
  const m2 = Tla2Nl.parseTlaModule(sample, null);
  const cRefs = Tla2Nl.findSymbolReferences(sample, "count", m2);
  assert.equal(cRefs.refs.length, 2);
  assert.equal(cRefs.refs[0].line, 3);
  assert.equal(cRefs.refs[0].enclosing, "Helper");
  assert.equal(cRefs.refs[1].line, 5);
  assert.equal(cRefs.refs[1].enclosing, "Init");
  assert.equal(sample.slice(cRefs.refs[1].offset, cRefs.refs[1].offset + cRefs.refs[1].length), "count");
});

test("translateSourceLine translates cursor lines across headers, bullets, primed updates, and comments", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.bschoices.tla, cfg);
  const dmap = JSON.parse(TLA2NL_PRESETS.bschoices.mapJson);
  const tr = new Tla2Nl.TlaExprTranslator(dmap, false);

  const lines = TLA2NL_PRESETS.bschoices.tla.replace(/\r\n/g, "\n").split("\n");
  const modLine = lines.findIndex((l) => l.startsWith("---- MODULE")) + 1;
  const extLine = lines.findIndex((l) => l.startsWith("EXTENDS")) + 1;
  const varLine = lines.findIndex((l) => l.startsWith("VARIABLES")) + 1;
  const flashLine = lines.findIndex((l) => l.includes('step\' = "FLASH_TIMING"')) + 1;
  const condLine = lines.findIndex((l) => l.includes("turn = 1 => step \\notin")) + 1;
  const emptyLine = lines.findIndex((l) => l.trim() === "") + 1;

  assert.match(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, modLine, mod, tr).nl, /モジュール「BSChoices」/);
  assert.match(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, extLine, mod, tr).nl, /継承/);
  assert.match(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, varLine, mod, tr).nl, /状態変数の宣言.*現在ステップ/);
  assert.match(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, flashLine, mod, tr).nl, /次状態の 現在ステップ を 「フラッシュタイミング」 に更新する/);
  assert.match(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, condLine, mod, tr).nl, /ターン数 = 1 ならば 現在ステップ/);
  assert.equal(Tla2Nl.translateSourceLine(TLA2NL_PRESETS.bschoices.tla, emptyLine, mod, tr).nl, "（空行）");

  const html = fs.readFileSync(HTML_PATH, "utf-8");
  assert.ok(!html.includes("ブラウザ単体・オフライン動作版"));
  assert.ok(!html.includes('id="cursorLineBox"'));
  assert.ok(!html.includes('id="refPanel"'));
});

test("resolveSymbolAtOffset and scoped findSymbolReferences resolve local symbols like srcs", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const bsTla = TLA2NL_PRESETS.bschoices.tla.replace(/\r\n/g, "\n");
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(bsTla, cfg);
  const symIdx = Tla2Nl.buildSymbolIndex(mod);

  // 1. In PlaysForCard: DistsNRec(needN, srcs, avN) -> srcs defined in PlaysForCard's LET
  const playUseOff = bsTla.indexOf("DistsNRec(needN, srcs, avN)") + "DistsNRec(needN, ".length + 1;
  const playRes = Tla2Nl.resolveSymbolAtOffset(bsTla, playUseOff, mod, symIdx);
  assert.ok(playRes);
  assert.equal(playRes.name, "srcs");
  assert.equal(playRes.scopeDef, "PlaysForCard");
  assert.equal(playRes.kind, "local");
  const playLines = bsTla.split("\n");
  assert.ok(playLines[playRes.line - 1].includes("srcs == CoreSrcs(p)"));

  // 2. In CoreMoves: CoreMovesFrom(p, s, avN, avS) ... s \in srcs -> srcs defined in CoreMoves's LET
  const cmBlock = bsTla.indexOf("CoreMoves(p) ==");
  const cmUseOff = bsTla.indexOf("s \\in srcs", cmBlock) + "s \\in ".length + 1;
  const cmRes = Tla2Nl.resolveSymbolAtOffset(bsTla, cmUseOff, mod, symIdx);
  assert.ok(cmRes);
  assert.equal(cmRes.name, "srcs");
  assert.equal(cmRes.scopeDef, "CoreMoves");
  assert.ok(playLines[cmRes.line - 1].includes("LET srcs == CoreSrcs(p)"));
  assert.notEqual(cmRes.line, playRes.line);

  // 3. In DistsNRec: cap == Min(total, avN[s]) ... srcs -> srcs is parameter on DistsNRec header line
  const dnBlock = bsTla.indexOf("DistsNRec(total, srcs, avN) ==");
  const dnUseOff = bsTla.indexOf("IF srcs = {}", dnBlock) + "IF ".length + 1;
  const dnRes = Tla2Nl.resolveSymbolAtOffset(bsTla, dnUseOff, mod, symIdx);
  assert.ok(dnRes);
  assert.equal(dnRes.name, "srcs");
  assert.equal(dnRes.scopeDef, "DistsNRec");
  assert.equal(dnRes.kind, "param");
  assert.ok(playLines[dnRes.line - 1].startsWith("DistsNRec(total, srcs, avN) =="));

  // 4. Scoped findSymbolReferences for PlaysForCard's srcs
  const playRefs = Tla2Nl.findSymbolReferences(bsTla, "srcs", mod, "PlaysForCard");
  assert.equal(playRefs.defLine, playRes.line);
  assert.ok(playRefs.refs.length >= 2);
  assert.ok(playRefs.refs.every((r) => r.enclosing === "PlaysForCard" && r.line !== playRes.line));

  // 5. highlightTla & nlTextToHtml emit data-target-line for local srcs
  const scopedLocals = mod.definitions.map(Tla2Nl.buildLocalSymbolsForDef);
  const hl = Tla2Nl.highlightTla(bsTla, {
    variables: new Set(mod.variables),
    constants: new Set(mod.constants),
    definitions: new Set(mod.definitions.map((d) => d.name)),
    scopedLocals,
  });
  assert.ok(hl.includes(`data-sym="srcs" data-target-line="${playRes.line}" data-scope="PlaysForCard"`));

  const nl = Tla2Nl.nlTextToHtml("DistsNRec(needN, srcs, avN)", {
    symMap: [{ term: "srcs", sym: "srcs", kind: "local", targetLine: playRes.line, scopeDef: "PlaysForCard" }],
  });
  assert.ok(nl.includes(`class="hl-local-nl sym-ref" data-sym="srcs" data-target-line="${playRes.line}" data-scope="PlaysForCard"`));
});

test("hover cursor styles and hitTestHighlightSymbol are wired for jumpable symbols", () => {
  const html = fs.readFileSync(HTML_PATH, "utf-8");
  assert.ok(html.includes("textarea.code-editor.cursor-jump"));
  assert.ok(html.includes(".sym-ref.sym-hover"));
  assert.ok(html.includes("function hitTestHighlightSymbol"));
});

test("computeJumpScrollTop aligns target line center with clicked mouse Y coordinate", () => {
  const { Tla2Nl } = loadSandbox();
  // 1. Mid-file jump aligns destination line center with anchorClientY
  const s = Tla2Nl.computeJumpScrollTop({
    lineNum: 258,
    lineHeight: 20,
    paddingTop: 12,
    clientHeight: 700,
    scrollHeight: 9000,
    editorTop: 100,
    anchorClientY: 450,
  });
  const destCenterScreenY = 100 + 12 + (258 - 0.5) * 20 - s;
  assert.equal(destCenterScreenY, 450);

  // 2. Clamps to 0 near top of file
  assert.equal(
    Tla2Nl.computeJumpScrollTop({
      lineNum: 2,
      lineHeight: 20,
      paddingTop: 12,
      clientHeight: 700,
      scrollHeight: 9000,
      editorTop: 100,
      anchorClientY: 500,
    }),
    0
  );

  // 3. Clamps to scrollHeight - clientHeight near bottom of file
  assert.equal(
    Tla2Nl.computeJumpScrollTop({
      lineNum: 448,
      lineHeight: 20,
      paddingTop: 12,
      clientHeight: 700,
      scrollHeight: 9000,
      editorTop: 100,
      anchorClientY: 200,
    }),
    8300
  );

  // 4. Fallback when anchorClientY is null (e.g. jumpBack button)
  assert.equal(
    Tla2Nl.computeJumpScrollTop({
      lineNum: 100,
      lineHeight: 20,
      paddingTop: 12,
      clientHeight: 700,
      scrollHeight: 9000,
      editorTop: 100,
      anchorClientY: null,
    }),
    (100 - 4) * 20
  );

  // 5. Click/dblclick handlers pass e.clientY into jump functions
  const html = fs.readFileSync(HTML_PATH, "utf-8");
  assert.ok(html.includes("jumpToTargetLine(resolved.name, resolved.line, cursorLine, resolved.scopeDef, e.clientY)"));
  assert.ok(html.includes("jumpToDefinition(sym, fromLine, e.clientY)"));
  assert.ok(html.includes("jumpToSourceLine(line, e.clientY)"));
});

test("computePopoverPosition and refPopover enumerate references on definition click", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  // 1. Default placement below cursor (spread to normalize VM realm Object prototype)
  assert.deepEqual(
    {
      ...Tla2Nl.computePopoverPosition({
        anchorX: 120,
        anchorY: 300,
        popWidth: 520,
        popHeight: 200,
        viewportWidth: 1440,
        viewportHeight: 900,
      }),
    },
    { left: 96, top: 314 }
  );

  // 2. Flips above cursor near bottom edge
  assert.deepEqual(
    {
      ...Tla2Nl.computePopoverPosition({
        anchorX: 120,
        anchorY: 820,
        popWidth: 520,
        popHeight: 200,
        viewportWidth: 1440,
        viewportHeight: 900,
      }),
    },
    { left: 96, top: 606 }
  );

  // 3. Clamps within viewport horizontally
  assert.deepEqual(
    {
      ...Tla2Nl.computePopoverPosition({
        anchorX: 1400,
        anchorY: 200,
        popWidth: 520,
        popHeight: 200,
        viewportWidth: 1440,
        viewportHeight: 900,
      }),
    },
    { left: 908, top: 214 }
  );

  // 4. C_S_cost2 references in BSField exclude declaration and list SampleP1/InitP1 occurrences,
  //    while BSChoices references include ASSUME L146
  const fieldTla = TLA2NL_PRESETS.bsfield.tla;
  const fieldMod = Tla2Nl.parseTlaModule(fieldTla, null);
  const fieldRefs = Tla2Nl.findSymbolReferences(fieldTla, "C_S_cost2", fieldMod);
  assert.ok(fieldRefs.defLine > 1);
  assert.equal(fieldRefs.refs.length, 2);
  assert.deepEqual(
    Array.from(fieldRefs.refs, (r) => r.enclosing),
    ["SampleP1", "InitP1"]
  );

  const bsTla = TLA2NL_PRESETS.bschoices.tla;
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(bsTla, cfg);
  assert.ok(mod.extends.includes("BSField"));
  const redRefs = Tla2Nl.findSymbolReferences(bsTla, "Reduction", mod);
  assert.ok(redRefs.refs.length >= 4);

  // 5. Floating #refPopover and Field tab exist (and removed sticky #cursorLineBox / #refPanel stay absent)
  const html = fs.readFileSync(HTML_PATH, "utf-8");
  assert.ok(html.includes('id="refPopover"'));
  assert.ok(html.includes('id="editorField"'));
  assert.ok(html.includes('data-tab="field"'));
  assert.ok(html.includes("function showReferencesPopover"));
  assert.ok(!html.includes('id="cursorLineBox"'));
  assert.ok(!html.includes('id="refPanel"'));
});

test("extractBsBoards dynamically extracts SampleP1/P2 and InitP1/P2 playmat boards", () => {
  const { TLA2NL_PRESETS, Tla2Nl } = loadSandbox();
  const fieldTla = TLA2NL_PRESETS.bsfield.tla;
  const fieldMod = Tla2Nl.parseTlaModule(fieldTla, null);

  // 1. Standalone BSField extraction (sourceTab === "tla")
  const standaloneBoards = Tla2Nl.extractBsBoards(fieldMod, fieldTla);
  assert.equal(standaloneBoards.length, 2);
  assert.equal(standaloneBoards[0].p1.sourceTab, "tla");

  // 2. BSChoices + extraModules (sourceTab === "field")
  const bsTla = TLA2NL_PRESETS.bschoices.tla;
  const cfg = Tla2Nl.parseCfg(TLA2NL_PRESETS.bschoices.cfg);
  const mod = Tla2Nl.parseTlaModule(bsTla, cfg);
  const boards = Tla2Nl.extractBsBoards(mod, bsTla, [{ mod: fieldMod, source: fieldTla, tab: "field" }]);

  assert.equal(boards.length, 2);
  assert.equal(boards[0].id, "sample");
  assert.equal(boards[1].id, "init");

  const s = boards[0];
  assert.equal(s.p1.sourceTab, "field");
  assert.equal(s.p1.field[0].sourceTab, "field");
  assert.equal(s.p1.life, 5);
  assert.deepEqual({ ...s.p1.reserve }, { n: 2, s: 1 });
  assert.equal(s.p1.field.length, 3);
  assert.deepEqual({ ...s.p1.symCount }, { R: 3, B: 0 });
  assert.deepEqual(Array.from(s.p1.readyIds), ["f1"]);
  const p1HandCosts = Object.fromEntries(Array.from(s.p1.hand, (c) => [c.id, c.actualCost]));
  assert.deepEqual(p1HandCosts, {
    S_cost2: 1,
    S_cost4: 2,
    N_cost2: 1,
    M_main1: 1,
    M_flash: 1,
  });

  assert.equal(s.p2.life, 5);
  assert.deepEqual({ ...s.p2.reserve }, { n: 1, s: 1 });
  assert.equal(s.p2.field.length, 3);
  assert.deepEqual({ ...s.p2.symCount }, { R: 0, B: 3 });
  assert.deepEqual(Array.from(s.p2.readyIds), ["o1"]);
  assert.equal(s.p2.hand[0].actualCost, 1);

  // Counter preset returns empty boards
  const cntMod = Tla2Nl.parseTlaModule(TLA2NL_PRESETS.counter_safe.tla, Tla2Nl.parseCfg(TLA2NL_PRESETS.counter_safe.cfg));
  assert.equal(Tla2Nl.extractBsBoards(cntMod, TLA2NL_PRESETS.counter_safe.tla).length, 0);

  // Live edit check: changing SampleP1 life in BSField updates extracted board dynamically
  const editedField = fieldTla.replace("life    |-> 5,", "life    |-> 3,");
  const editedFieldMod = Tla2Nl.parseTlaModule(editedField, null);
  const editedBoards = Tla2Nl.extractBsBoards(mod, bsTla, [{ mod: editedFieldMod, source: editedField, tab: "field" }]);
  assert.equal(editedBoards[0].p1.life, 3);
});
