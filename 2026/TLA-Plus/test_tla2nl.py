#!/usr/bin/env python3
"""Unit tests for tla2nl.py TLA+ to Japanese natural language mapping filter."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

import tla2nl

ROOT = Path(__file__).resolve().parent


class TestParserAndCfg(unittest.TestCase):
    def test_parse_s1_safe_counter(self) -> None:
        cfg = tla2nl.parse_cfg((ROOT / "s1_safe/Counter.cfg").read_text(encoding="utf-8"))
        mod = tla2nl.parse_tla_module((ROOT / "s1_safe/Counter.tla").read_text(encoding="utf-8"), cfg=cfg)
        self.assertEqual(mod.name, "Counter")
        self.assertIn("Naturals", mod.extends)
        self.assertEqual(mod.constants, ["NumProcs"])
        self.assertEqual(mod.variables, ["count", "pc"])
        self.assertEqual(len(mod.assumes), 1)
        by_name = {d.name: d for d in mod.definitions}
        self.assertEqual(by_name["Init"].kind, "init")
        self.assertEqual(by_name["Next"].kind, "next")
        self.assertEqual(by_name["Spec"].kind, "spec")
        self.assertEqual(by_name["TypeOK"].kind, "invariant")
        self.assertEqual(by_name["FinalCountCorrect"].kind, "invariant")
        self.assertEqual(by_name["Increment"].kind, "transition")

    def test_parse_s2_unsafe_counter(self) -> None:
        cfg = tla2nl.parse_cfg((ROOT / "s2_unsafe/Counter.cfg").read_text(encoding="utf-8"))
        mod = tla2nl.parse_tla_module((ROOT / "s2_unsafe/Counter.tla").read_text(encoding="utf-8"), cfg=cfg)
        self.assertEqual(mod.variables, ["count", "pc", "temp"])
        by_name = {d.name: d for d in mod.definitions}
        self.assertEqual(by_name["Read"].kind, "transition")
        self.assertEqual(by_name["Write"].kind, "transition")

    def test_parse_bschoices_and_cfg(self) -> None:
        cfg = tla2nl.parse_cfg((ROOT / "s3_battlespirits/BSChoices.cfg").read_text(encoding="utf-8"))
        mod = tla2nl.parse_tla_module((ROOT / "s3_battlespirits/BSChoices.tla").read_text(encoding="utf-8"), cfg=cfg)
        self.assertEqual(mod.name, "BSChoices")
        self.assertIn("BSField", mod.extends)
        self.assertEqual(len(cfg.invariants), 7)
        by_name = {d.name: d for d in mod.definitions}
        for inv in cfg.invariants:
            self.assertEqual(by_name[inv].kind, "invariant", msg=f"{inv} should be invariant")
        self.assertEqual(by_name["Init"].kind, "init")
        self.assertEqual(by_name["Next"].kind, "next")
        self.assertEqual(by_name["Spec"].kind, "spec")
        self.assertTrue(any(a.kind == "assert" for a in mod.assumes))
        self.assertTrue(any(a.kind == "debug_print" for a in mod.assumes))

    def test_parse_bsfield_module(self) -> None:
        mod = tla2nl.parse_tla_module((ROOT / "s3_battlespirits/BSField.tla").read_text(encoding="utf-8"))
        self.assertEqual(mod.name, "BSField")
        by_name = {d.name: d for d in mod.definitions}
        for name in ("Colors", "RedReq", "CardIds", "C_S_cost2", "SampleP1", "SampleP2", "InitP1", "InitP2"):
            self.assertIn(name, by_name)


class TestTranslator(unittest.TestCase):
    def setUp(self) -> None:
        self.tr = tla2nl.TlaExprTranslator()

    def test_quantifiers_and_choose(self) -> None:
        self.assertIn("すべてについて", self.tr.translate(r"\A p \in Procs : pc[p] = \"done\""))
        self.assertIn("存在する", self.tr.translate(r"\E p \in Procs : Increment(p)"))
        self.assertIn("1つ選ぶ", self.tr.translate(r"CHOOSE x \in S : x > 0"))
        self.assertIn("任意に1つ選ぶ", self.tr.translate(r"CHOOSE x \in S : TRUE"))

    def test_control_flow(self) -> None:
        res_if = self.tr.translate("IF a < b THEN a ELSE b")
        self.assertIn("もし", res_if)
        self.assertIn("そうでなければ", res_if)

        res_case = self.tr.translate('CASE x = 1 -> "one" [] OTHER -> "other"')
        self.assertIn("場合分け", res_case)
        self.assertIn("それ以外のとき", res_case)

        res_let = self.tr.translate("LET s == 1 + 2 IN s * 3")
        self.assertIn("とおくと", res_let)

    def test_except_function_and_sets(self) -> None:
        exc = self.tr.translate("[pc EXCEPT ![p] = @ + 1]")
        self.assertIn("更新したもの", exc)
        self.assertIn("元の値", exc)

        fn = self.tr.translate(r'[p \in Procs |-> "read"]')
        self.assertIn("写す関数", fn)

        comp = self.tr.translate(r"{ x \in S : x > 0 }")
        self.assertIn("を満たす", comp)
        self.assertIn("の集合", comp)

        smap = self.tr.translate(r"{ x + 1 : x \in S }")
        self.assertIn("に対する", smap)

    def test_nested_quantifier_bullets(self) -> None:
        cfg = tla2nl.parse_cfg((ROOT / "s3_battlespirits/BSChoices.cfg").read_text(encoding="utf-8"))
        mod = tla2nl.parse_tla_module((ROOT / "s3_battlespirits/BSChoices.tla").read_text(encoding="utf-8"), cfg=cfg)
        dmap = tla2nl.DomainMap.from_file(ROOT / "s3_battlespirits/BSChoices.map.json")
        tr = tla2nl.TlaExprTranslator(dmap=dmap)
        type_ok = next(d for d in mod.definitions if d.name == "TypeOK")
        rendered = tr.translate(type_ok.body)
        self.assertIn("- {1, 2} の要素 id のすべてについて、以下のすべてを満たす:\n  - 両プレイヤー盤面[id].ライフ", rendered)
        self.assertIn("  - 両プレイヤー盤面[id].フィールド の要素 f のすべてについて、f.種別 が {「スピリット」, 「ネクサス」} に含まれる かつ f.コア.通常コア数", rendered)

    def test_temporal_and_transitions(self) -> None:
        self.assertIn("変化しない", self.tr.translate("UNCHANGED <<count, temp>>"))
        self.assertIn("次状態の count を count + 1 に更新する", self.tr.translate("count' = count + 1"))
        self.assertIn("弱公平性", self.tr.translate("WF_vars(Next)"))
        self.assertIn("常に", self.tr.translate("Init /\\ [][Next]_vars"))

    def test_strings_preserved(self) -> None:
        out = self.tr.translate('x = "a /\\ b => c"')
        self.assertIn("「a /\\ b => c」", out)


class TestDomainMapAndCLI(unittest.TestCase):
    def test_domain_map_and_bilingual(self) -> None:
        dmap = tla2nl.DomainMap.from_file(ROOT / "s3_battlespirits/BSChoices.map.json")
        tr_jp = tla2nl.TlaExprTranslator(dmap=dmap, bilingual=False)
        tr_bi = tla2nl.TlaExprTranslator(dmap=dmap, bilingual=True)

        out_jp = tr_jp.translate('step = "MAIN" => chooser = active')
        self.assertIn("現在ステップ", out_jp)
        self.assertIn("「メインステップ」", out_jp)
        self.assertIn("現在の選択権プレイヤー", out_jp)
        self.assertNotIn("(step)", out_jp)

        out_bi = tr_bi.translate('step = "MAIN"')
        self.assertIn("現在ステップ(step)", out_bi)
        self.assertIn("「メインステップ(MAIN)」", out_bi)

    def test_cli_modes_and_filters(self) -> None:
        bs_path = str(ROOT / "s3_battlespirits/BSChoices.tla")

        # JSON mode
        proc_json = subprocess.run(
            [sys.executable, str(ROOT / "tla2nl.py"), "--mode", "json", "--section", "invariant", bs_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(proc_json.stdout)
        self.assertEqual(data["module"], "BSChoices")
        inv_names = [d["name"] for d in data["definitions"]]
        self.assertEqual(
            inv_names,
            [
                "TypeOK",
                "CoreConservation",
                "ChooserInvariant",
                "FirstTurnInvariant",
                "FormatInvariant",
                "NoVanishedOnField",
                "BattleInvariant",
            ],
        )

        # Plain + --only + --no-map
        proc_plain = subprocess.run(
            [sys.executable, str(ROOT / "tla2nl.py"), "--mode", "plain", "--no-map", "--only", "^CoreConservation$", bs_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertIn("[INVARIANT] CoreConservation:", proc_plain.stdout)
        self.assertNotIn("コア保存則", proc_plain.stdout)

        # Side-by-side mode
        proc_sbs = subprocess.run(
            [sys.executable, str(ROOT / "tla2nl.py"), "--mode", "side-by-side", "--section", "init", bs_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertIn("```tla", proc_sbs.stdout)
        self.assertIn("初期状態", proc_sbs.stdout)

    def test_stdin_piping(self) -> None:
        src = (ROOT / "s1_safe/Counter.tla").read_text(encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tla2nl.py"), "--mode", "plain", "-"],
            input=src,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertIn("[MODULE] Counter", proc.stdout)
        self.assertIn("[INIT] Init:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
