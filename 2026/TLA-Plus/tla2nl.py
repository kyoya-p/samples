#!/usr/bin/env python3
"""TLA+ specification to Japanese natural language mapping filter."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


def configure_stdio() -> None:
    """Ensure UTF-8 stdin/stdout on Windows consoles and pipes."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ---------------- Data Structures ----------------


@dataclass
class CfgSpec:
    specification: Optional[str] = None
    init: Optional[str] = None
    next: Optional[str] = None
    invariants: List[str] = field(default_factory=list)
    properties: List[str] = field(default_factory=list)


@dataclass
class AssumeItem:
    expr: str
    kind: str  # "assert" | "debug_print"
    line: int
    comment: str = ""


@dataclass
class DefItem:
    name: str
    params: List[str]
    body: str
    kind: str  # "spec" | "init" | "next" | "invariant" | "transition" | "data" | "helper"
    line: int
    comment: str = ""
    raw: str = ""


@dataclass
class TlaModule:
    name: str
    module_comment: str = ""
    extends: List[str] = field(default_factory=list)
    constants: List[str] = field(default_factory=list)
    variables: List[str] = field(default_factory=list)
    recursives: List[str] = field(default_factory=list)
    assumes: List[AssumeItem] = field(default_factory=list)
    definitions: List[DefItem] = field(default_factory=list)


@dataclass
class DomainMap:
    description: str = ""
    identifiers: Dict[str, str] = field(default_factory=dict)
    fields: Dict[str, str] = field(default_factory=dict)
    strings: Dict[str, str] = field(default_factory=dict)
    operators: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: Path) -> "DomainMap":
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            description=str(data.get("description", "")),
            identifiers=dict(data.get("identifiers", {})),
            fields=dict(data.get("fields", {})),
            strings=dict(data.get("strings", {})),
            operators=dict(data.get("operators", {})),
        )


# ---------------- .cfg Parser ----------------


def parse_cfg(text: str) -> CfgSpec:
    """Parse TLC .cfg file for SPECIFICATION, INIT, NEXT, INVARIANT, PROPERTY."""
    cfg = CfgSpec()
    mode: Optional[str] = None
    keywords = {"SPECIFICATION", "INIT", "NEXT", "INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES", "CONSTANT", "CONSTANTS", "CONSTRAINT", "ACTION_CONSTRAINT", "VIEW", "SYMMETRY"}
    for raw_line in text.splitlines():
        line = re.sub(r"\\\*.*$", "", raw_line).strip()
        if not line:
            continue
        tokens = line.split()
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            upper = tok.upper()
            if upper in keywords:
                mode = upper
                idx += 1
                continue
            if mode == "SPECIFICATION":
                cfg.specification = tok
                mode = None
            elif mode == "INIT":
                cfg.init = tok
                mode = None
            elif mode == "NEXT":
                cfg.next = tok
                mode = None
            elif mode in ("INVARIANT", "INVARIANTS"):
                cfg.invariants.append(tok)
            elif mode in ("PROPERTY", "PROPERTIES"):
                cfg.properties.append(tok)
            idx += 1
    return cfg


# ---------------- Layer 1: TLA+ Module Parser ----------------


_MODULE_START_RE = re.compile(r"^-{4,}\s*MODULE\s+([A-Za-z_][A-Za-z0-9_]*)\s*-{4,}\s*$")
_MODULE_END_RE = re.compile(r"^={4,}\s*$")
_DEF_HEAD_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(([^)]*)\))?\s*==(.*)$")
_DECL_HEAD_RE = re.compile(r"^(EXTENDS|CONSTANTS?|VARIABLES?|RECURSIVE|ASSUME)\b(.*)$")


def _strip_comments_preserve_lines(source: str) -> Tuple[List[str], Dict[int, str]]:
    """Strip (* ... *) and \\* comments while preserving line numbers and capturing pure-comment lines."""
    lines = source.splitlines()
    code_lines: List[str] = []
    line_comments: Dict[int, str] = {}

    in_block = 0
    block_buf: List[str] = []

    for lineno, line in enumerate(lines, start=1):
        out: List[str] = []
        i = 0
        n = len(line)
        in_str = False
        inline_comment_parts: List[str] = []

        while i < n:
            if in_block > 0:
                if line[i : i + 2] == "(*":
                    in_block += 1
                    i += 2
                elif line[i : i + 2] == "*)":
                    in_block -= 1
                    i += 2
                    if in_block == 0:
                        text = " ".join(block_buf).strip()
                        if text:
                            inline_comment_parts.append(text)
                        block_buf.clear()
                else:
                    if not block_buf:
                        block_buf.append("")
                    block_buf[-1] += line[i]
                    i += 1
                continue

            ch = line[i]
            if in_str:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(line[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                i += 1
                continue

            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
                continue

            if line[i : i + 2] == "(*":
                in_block += 1
                block_buf.append("")
                i += 2
                continue

            if line[i : i + 2] == "\\*":
                inline_comment_parts.append(line[i + 2 :].strip())
                break

            out.append(ch)
            i += 1

        if in_block > 0 and block_buf:
            block_buf.append("")

        code_text = "".join(out).rstrip()
        code_lines.append(code_text)

        if not code_text.strip():
            # Pure comment line (or closing line of pure block comment)
            if inline_comment_parts:
                line_comments[lineno] = " ".join(p for p in inline_comment_parts if p).strip()

    return code_lines, line_comments


def _is_data_literal(body: str) -> bool:
    s = body.strip()
    if not s:
        return False
    if re.fullmatch(r"\d+", s) or re.fullmatch(r'"(?:[^"\\]|\\.)*"', s):
        return True
    if s.startswith("<<") and s.endswith(">>"):
        return True
    if s.startswith("{") and s.endswith("}") and "\\in" not in s and ":" not in s:
        return True
    if s.startswith("[") and s.endswith("]") and "|->" in s and "\\in" not in s and "EXCEPT" not in s:
        return True
    return False


def _classify_definition(name: str, params: List[str], body: str, cfg: Optional[CfgSpec]) -> str:
    if cfg:
        if cfg.specification and name == cfg.specification:
            return "spec"
        if cfg.init and name == cfg.init:
            return "init"
        if cfg.next and name == cfg.next:
            return "next"
        if name in cfg.invariants or name in cfg.properties:
            return "invariant"

    if name == "Spec":
        return "spec"
    if name == "Init":
        return "init"
    if name == "Next":
        return "next"
    if name == "TypeOK" or name.endswith("Invariant") or name.endswith("Correct"):
        return "invariant"
    if re.search(r"\bUNCHANGED\b", body) or re.search(r"\b[A-Za-z_][A-Za-z0-9_]*'", body):
        return "transition"
    if not params and _is_data_literal(body):
        return "data"
    return "helper"


def parse_tla_module(source: str, cfg: Optional[CfgSpec] = None) -> TlaModule:
    """Parse a TLA+ module into structured metadata, assumes, and definitions."""
    code_lines, pure_comments = _strip_comments_preserve_lines(source)

    module_name = "Unknown"
    started = False
    module_comment_parts: List[str] = []
    pending_comments: List[str] = []
    seen_first_item = False

    mod = TlaModule(name=module_name)

    cur_kind: Optional[str] = None
    cur_name: str = ""
    cur_params: List[str] = []
    cur_line: int = 1
    cur_comment: str = ""
    cur_body_lines: List[str] = []
    cur_raw_lines: List[str] = []

    def flush_current() -> None:
        nonlocal cur_kind, cur_name, cur_params, cur_line, cur_comment, cur_body_lines, cur_raw_lines
        if cur_kind is None:
            return
        while cur_body_lines and not cur_body_lines[0].strip():
            cur_body_lines.pop(0)
        body_text = "\n".join(cur_body_lines).rstrip()
        raw_text = "\n".join(cur_raw_lines).strip()
        if cur_kind == "EXTENDS":
            parts = [p.strip() for p in body_text.split(",") if p.strip()]
            mod.extends.extend(parts)
        elif cur_kind in ("CONSTANT", "CONSTANTS"):
            parts = [p.strip() for p in body_text.split(",") if p.strip()]
            mod.constants.extend(parts)
        elif cur_kind in ("VARIABLE", "VARIABLES"):
            parts = [p.strip() for p in body_text.split(",") if p.strip()]
            mod.variables.extend(parts)
        elif cur_kind == "RECURSIVE":
            parts = [p.strip() for p in body_text.split(",") if p.strip()]
            mod.recursives.extend(parts)
        elif cur_kind == "ASSUME":
            kind = "debug_print" if re.search(r"\bPrintT\b", body_text) else "assert"
            mod.assumes.append(AssumeItem(expr=body_text, kind=kind, line=cur_line, comment=cur_comment))
        elif cur_kind == "DEF":
            kind = _classify_definition(cur_name, cur_params, body_text, cfg)
            mod.definitions.append(
                DefItem(
                    name=cur_name,
                    params=cur_params,
                    body=body_text,
                    kind=kind,
                    line=cur_line,
                    comment=cur_comment,
                    raw=raw_text,
                )
            )
        cur_kind = None
        cur_name = ""
        cur_params = []
        cur_body_lines = []
        cur_raw_lines = []
        cur_comment = ""

    raw_lines = source.splitlines()
    for lineno, line in enumerate(code_lines, start=1):
        stripped = line.strip()
        if not started:
            m_start = _MODULE_START_RE.match(stripped)
            if m_start:
                mod.name = m_start.group(1)
                started = True
            continue

        if _MODULE_END_RE.match(stripped):
            flush_current()
            break

        if not stripped:
            if lineno in pure_comments and pure_comments[lineno]:
                if not seen_first_item:
                    module_comment_parts.append(pure_comments[lineno])
                else:
                    pending_comments.append(pure_comments[lineno])
            continue

        # Check top-level declarations/definitions (starting at column 0)
        is_top_col = len(line) == len(line.lstrip())
        if is_top_col:
            m_decl = _DECL_HEAD_RE.match(line)
            if m_decl:
                flush_current()
                if not seen_first_item:
                    mod.module_comment = "\n".join(module_comment_parts).strip()
                    seen_first_item = True
                cur_kind = m_decl.group(1)
                cur_line = lineno
                cur_comment = " ".join(pending_comments).strip()
                pending_comments.clear()
                cur_body_lines = [m_decl.group(2).strip()]
                cur_raw_lines = [raw_lines[lineno - 1]]
                continue

            m_def = _DEF_HEAD_RE.match(line)
            if m_def:
                flush_current()
                if not seen_first_item:
                    mod.module_comment = "\n".join(module_comment_parts).strip()
                    seen_first_item = True
                cur_kind = "DEF"
                cur_name = m_def.group(1)
                param_str = m_def.group(2)
                cur_params = [p.strip() for p in param_str.split(",") if p.strip()] if param_str else []
                cur_line = lineno
                cur_comment = " ".join(pending_comments).strip()
                pending_comments.clear()
                cur_body_lines = [m_def.group(3).strip()]
                cur_raw_lines = [raw_lines[lineno - 1]]
                continue

        if cur_kind is not None:
            cur_body_lines.append(line.rstrip())
            cur_raw_lines.append(raw_lines[lineno - 1])

    flush_current()
    if not mod.module_comment and module_comment_parts:
        mod.module_comment = "\n".join(module_comment_parts).strip()
    return mod


# ---------------- Layer 2: Tokenizer & Expression Translator ----------------


@dataclass
class Tok:
    kind: str  # "STR" | "NUM" | "OP" | "KW" | "ID"
    val: str
    line: int = 0
    col: int = 0


_KEYWORDS = {
    "IF",
    "THEN",
    "ELSE",
    "CASE",
    "OTHER",
    "LET",
    "IN",
    "CHOOSE",
    "EXCEPT",
    "DOMAIN",
    "SUBSET",
    "UNION",
    "UNCHANGED",
    "TRUE",
    "FALSE",
    "BOOLEAN",
}

_TWO_CHAR_OPS = (
    "<<",
    ">>",
    "<=>",
    "=>",
    "/\\",
    "\\/",
    "|->",
    "->",
    "..",
    "/=",
    "<=",
    ">=",
    "[]",
    "==",
)

_BS_OPS = ("\\notin", "\\in", "\\cup", "\\cap", "\\A", "\\E", "\\div", "\\mod", "\\")


def tokenize(expr: str) -> List[Tok]:
    """Tokenize a TLA+ expression while preserving string literals intact."""
    toks: List[Tok] = []
    i = 0
    n = len(expr)
    line = 1
    col = 0

    def adv(count: int) -> None:
        nonlocal i, line, col
        for k in range(count):
            if expr[i + k] == "\n":
                line += 1
                col = 0
            else:
                col += 1
        i += count

    while i < n:
        ch = expr[i]
        if ch.isspace():
            adv(1)
            continue
        if ch == '"':
            j = i + 1
            while j < n:
                if expr[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if expr[j] == '"':
                    j += 1
                    break
                j += 1
            toks.append(Tok("STR", expr[i:j], line, col))
            adv(j - i)
            continue

        # Multi-character operators (longest match)
        matched_op: Optional[str] = None
        for op in ("<=>", "|->", "<<", ">>", "=>", "/\\", "\\/", "->", "..", "/=", "<=", ">=", "[]", "=="):
            if expr.startswith(op, i):
                matched_op = op
                break
        if matched_op is not None:
            toks.append(Tok("OP", matched_op, line, col))
            adv(len(matched_op))
            continue

        if ch == "\\":
            for bop in _BS_OPS:
                if expr.startswith(bop, i):
                    end = i + len(bop)
                    # Avoid splitting \in inside \integer if any
                    if bop.isalpha() or (len(bop) > 1 and bop[1:].isalpha()):
                        if end < n and (expr[end].isalnum() or expr[end] == "_"):
                            continue
                    toks.append(Tok("OP", bop, line, col))
                    adv(end - i)
                    matched_op = bop
                    break
            if matched_op is not None:
                continue

        if ch in "=<>+-*/~:#,.()[]{}|'!@_":
            toks.append(Tok("OP", ch, line, col))
            adv(1)
            continue

        if ch.isdigit():
            j = i
            while j < n and expr[j].isdigit():
                j += 1
            toks.append(Tok("NUM", expr[i:j], line, col))
            adv(j - i)
            continue

        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (expr[j].isalnum() or expr[j] == "_"):
                j += 1
            word = expr[i:j]
            if word in _KEYWORDS:
                toks.append(Tok("KW", word, line, col))
            else:
                toks.append(Tok("ID", word, line, col))
            adv(j - i)
            continue

        toks.append(Tok("OP", ch, line, col))
        adv(1)
    return toks


def _match_open_close(toks: Sequence[Tok], start: int) -> int:
    """Given toks[start] is an opening bracket, return matching closing index."""
    open_v = toks[start].val
    close_v = {"(": ")", "[": "]", "{": "}", "<<": ">>"}[open_v]
    depth = 0
    for i in range(start, len(toks)):
        if toks[i].kind == "OP" and toks[i].val == open_v:
            depth += 1
        elif toks[i].kind == "OP" and toks[i].val == close_v:
            depth -= 1
            if depth == 0:
                return i
    return len(toks) - 1


def _split_top_level(toks: Sequence[Tok], sep_vals: Sequence[str], sep_kinds: Sequence[str] = ("OP", "KW")) -> List[List[Tok]]:
    """Split token slice on sep_vals only when bracket/keyword nesting depth is 0."""
    parts: List[List[Tok]] = []
    cur: List[Tok] = []
    bdepth = 0
    kdepth = 0  # IF..ELSE, LET..IN, CASE
    i = 0
    n = len(toks)
    while i < n:
        t = toks[i]
        if t.kind == "OP" and t.val in ("(", "[", "{", "<<"):
            bdepth += 1
        elif t.kind == "OP" and t.val in (")", "]", "}", ">>"):
            bdepth = max(0, bdepth - 1)
        elif bdepth == 0:
            if t.kind == "KW" and t.val in ("IF", "LET"):
                kdepth += 1
            elif t.kind == "KW" and t.val in ("ELSE", "IN") and kdepth > 0:
                kdepth -= 1

        if bdepth == 0 and kdepth == 0 and t.kind in sep_kinds and t.val in sep_vals:
            parts.append(cur)
            cur = []
        else:
            cur.append(t)
        i += 1
    parts.append(cur)
    return parts


def _split_bullets(toks: Sequence[Tok], op: str) -> List[List[Tok]]:
    """Split a leading /\\ or \\/ bullet list respecting TLA+ offside-rule indentation."""
    anchor = toks[0]
    parts: List[List[Tok]] = []
    cur: List[Tok] = []
    bdepth = 0
    kdepth = 0
    for t in toks[1:]:
        if t.kind == "OP" and t.val in ("(", "[", "{", "<<"):
            bdepth += 1
        elif t.kind == "OP" and t.val in (")", "]", "}", ">>"):
            bdepth = max(0, bdepth - 1)
        elif bdepth == 0:
            if t.kind == "KW" and t.val in ("IF", "LET"):
                kdepth += 1
            elif t.kind == "KW" and t.val in ("ELSE", "IN") and kdepth > 0:
                kdepth -= 1

        if (
            bdepth == 0
            and kdepth == 0
            and t.kind == "OP"
            and t.val == op
            and (t.col == anchor.col or t.line == anchor.line)
        ):
            parts.append(cur)
            cur = []
        else:
            cur.append(t)
    parts.append(cur)
    return parts


def _quote(s: str) -> str:
    """Wrap text in Japanese corner brackets unless already wrapped as a single quote."""
    if len(s) >= 2 and s.startswith("「") and s.endswith("」"):
        depth = 0
        for idx, ch in enumerate(s):
            if ch == "「":
                depth += 1
            elif ch == "」":
                depth -= 1
                if depth == 0 and idx < len(s) - 1:
                    return f"「{s}」"
        if depth == 0:
            return s
    return f"「{s}」"


def _find_top_level(toks: Sequence[Tok], val: str, kind: str = "OP", start: int = 0) -> int:
    bdepth = 0
    kdepth = 0
    for i in range(start, len(toks)):
        t = toks[i]
        if t.kind == "OP" and t.val in ("(", "[", "{", "<<"):
            bdepth += 1
        elif t.kind == "OP" and t.val in (")", "]", "}", ">>"):
            bdepth = max(0, bdepth - 1)
        elif bdepth == 0:
            if t.kind == "KW" and t.val in ("IF", "LET"):
                kdepth += 1
            elif t.kind == "KW" and t.val in ("ELSE", "IN") and kdepth > 0:
                if val == t.val and kind == "KW" and kdepth == 1:
                    return i
                kdepth -= 1
                continue
        if bdepth == 0 and kdepth == 0 and t.kind == kind and t.val == val:
            return i
    return -1


class TlaExprTranslator:
    """Recursive TLA+ expression translator to Japanese natural language."""

    def __init__(self, dmap: Optional[DomainMap] = None, bilingual: bool = False) -> None:
        self.dmap = dmap or DomainMap()
        self.bilingual = bilingual

    def _map_word(self, orig: str, jp: Optional[str]) -> str:
        if not jp:
            return orig
        return f"{jp}({orig})" if self.bilingual else jp

    def map_id(self, name: str) -> str:
        return self._map_word(name, self.dmap.identifiers.get(name))

    def map_op(self, name: str) -> str:
        builtin = {"Cardinality": "要素数", "PrintT": "出力"}
        jp = self.dmap.operators.get(name) or self.dmap.identifiers.get(name) or builtin.get(name)
        return self._map_word(name, jp)

    def map_field(self, name: str) -> str:
        return self._map_word(name, self.dmap.fields.get(name))

    def map_string(self, raw_tok: str) -> str:
        inner = raw_tok[1:-1] if len(raw_tok) >= 2 else raw_tok
        jp = self.dmap.strings.get(inner)
        if jp:
            return f"「{jp}({inner})」" if self.bilingual else f"「{jp}」"
        return f"「{inner}」" if inner else "空文字"

    def translate(self, expr: str, indent: int = 0) -> str:
        toks = tokenize(expr)
        if not toks:
            return ""
        return self._tr_toks(toks, indent=indent)

    def _strip_outer_parens(self, toks: Sequence[Tok]) -> Sequence[Tok]:
        while (
            len(toks) >= 2
            and toks[0].kind == "OP"
            and toks[0].val == "("
            and _match_open_close(toks, 0) == len(toks) - 1
        ):
            toks = toks[1:-1]
        return toks

    def _tr_toks(self, toks: Sequence[Tok], indent: int = 0) -> str:
        toks = self._strip_outer_parens(toks)
        if not toks:
            return ""

        # 1. Leading or multiple bullet /\ or \/
        if toks[0].kind == "OP" and toks[0].val in ("/\\", "\\/"):
            op = toks[0].val
            parts = _split_bullets(toks, op)
            parts = [p for p in parts if p]
            if len(parts) == 1:
                return self._tr_toks(parts[0], indent=indent)
            header = "以下のすべてを満たす:" if op == "/\\" else "以下のいずれかを満たす:"
            pad = "  " * indent
            bullets = []
            for p in parts:
                sub = self._tr_toks(p, indent=indent + 1)
                bullets.append(f"{pad}- {sub}")
            return header + "\n" + "\n".join(bullets)

        # 2. Quantifiers \A, \E, CHOOSE
        if toks[0].kind == "OP" and toks[0].val in ("\\A", "\\E"):
            q = toks[0].val
            colon_idx = _find_top_level(toks, ":", "OP", start=1)
            if colon_idx != -1:
                header_toks = toks[1:colon_idx]
                body_toks = toks[colon_idx + 1 :]
                header_str = self._tr_binding_list(header_toks)
                body_str = self._tr_toks(body_toks, indent=indent)
                if q == "\\A":
                    return f"{header_str} のすべてについて、{body_str}"
                return f"{header_str} の中に{_quote(body_str)}を満たすものが存在する"

        if toks[0].kind == "KW" and toks[0].val == "CHOOSE":
            colon_idx = _find_top_level(toks, ":", "OP", start=1)
            if colon_idx != -1:
                header_str = self._tr_binding_list(toks[1:colon_idx])
                body_toks = toks[colon_idx + 1 :]
                if len(body_toks) == 1 and body_toks[0].kind == "KW" and body_toks[0].val == "TRUE":
                    return f"{header_str} から任意に1つ選ぶ"
                body_str = self._tr_toks(body_toks, indent=indent)
                return f"{header_str} から{_quote(body_str)}を満たすものを1つ選ぶ"

        # 3. IF ... THEN ... ELSE ...
        if toks[0].kind == "KW" and toks[0].val == "IF":
            then_idx = _find_top_level(toks, "THEN", "KW", start=1)
            if then_idx != -1:
                else_idx = _find_top_level(toks, "ELSE", "KW", start=then_idx + 1)
                if else_idx != -1:
                    c_str = self._tr_toks(toks[1:then_idx], indent=indent)
                    t_str = self._tr_toks(toks[then_idx + 1 : else_idx], indent=indent + 1)
                    e_str = self._tr_toks(toks[else_idx + 1 :], indent=indent + 1)
                    if "\n" in t_str or "\n" in e_str:
                        pad = "  " * indent
                        return f"もし{_quote(c_str)}ならば:\n{pad}  {t_str}\n{pad}そうでなければ:\n{pad}  {e_str}"
                    return f"もし{_quote(c_str)}ならば{_quote(t_str)}、そうでなければ{_quote(e_str)}"

        # 4. CASE ... [] ...
        if toks[0].kind == "KW" and toks[0].val == "CASE":
            branches = _split_top_level(toks[1:], ["[]"], ("OP",))
            rendered: List[str] = []
            pad = "  " * indent
            for br in branches:
                arr_idx = _find_top_level(br, "->", "OP")
                if arr_idx == -1:
                    rendered.append(f"{pad}- {self._tr_toks(br, indent=indent + 1)}")
                    continue
                cond_t = br[:arr_idx]
                val_t = br[arr_idx + 1 :]
                val_s = self._tr_toks(val_t, indent=indent + 1)
                if len(cond_t) == 1 and cond_t[0].kind == "KW" and cond_t[0].val == "OTHER":
                    rendered.append(f"{pad}- それ以外のとき: {val_s}")
                else:
                    cond_s = self._tr_toks(cond_t, indent=indent + 1)
                    rendered.append(f"{pad}- 「{cond_s}」のとき: {val_s}")
            if len(rendered) <= 2 and all("\n" not in r for r in rendered):
                return "場合分け: " + " / ".join(r.strip().lstrip("- ") for r in rendered)
            return "場合分け:\n" + "\n".join(rendered)

        # 5. LET ... IN ...
        if toks[0].kind == "KW" and toks[0].val == "LET":
            in_idx = _find_top_level(toks, "IN", "KW", start=1)
            if in_idx != -1:
                defs_str = self._tr_let_defs(toks[1:in_idx], indent=indent + 1)
                body_str = self._tr_toks(toks[in_idx + 1 :], indent=indent)
                if "\n" in defs_str or "\n" in body_str:
                    pad = "  " * indent
                    return f"ローカル定義:\n{defs_str}\n{pad}のもとで、{body_str}"
                return f"（{defs_str} とおくと）{body_str}"

        # 6. Top-level <=> or =>
        for imp_op, imp_jp in (("<=>", "は次の条件と同値である:"), ("=>", "ならば")):
            parts = _split_top_level(toks, [imp_op], ("OP",))
            if len(parts) > 1:
                rendered_parts = [self._tr_toks(p, indent=indent) for p in parts]
                if imp_op == "=>":
                    return " ならば ".join(rendered_parts)
                return " は次と同値: ".join(rendered_parts)

        # 7. Top-level \/ or /\ (inline without leading bullet)
        for logic_op, logic_jp in (("\\/", " または "), ("/\\", " かつ ")):
            parts = _split_top_level(toks, [logic_op], ("OP",))
            if len(parts) > 1:
                rendered_parts = [self._tr_toks(p, indent=indent) for p in parts]
                if any("\n" in r for r in rendered_parts):
                    header = "以下のすべてを満たす:" if logic_op == "/\\" else "以下のいずれかを満たす:"
                    pad = "  " * indent
                    return header + "\n" + "\n".join(f"{pad}- {r}" for r in rendered_parts)
                return logic_jp.join(rendered_parts)

        # 8. UNCHANGED
        if toks[0].kind == "KW" and toks[0].val == "UNCHANGED":
            target = self._tr_toks(toks[1:], indent=indent)
            return f"{target} は変化しない"

        # 9. Temporal [][Next]_vars
        if (
            len(toks) >= 6
            and toks[0].kind == "OP"
            and toks[0].val == "[]"
            and toks[1].kind == "OP"
            and toks[1].val == "["
        ):
            close_idx = _match_open_close(toks, 1)
            if close_idx + 2 < len(toks) and toks[close_idx + 1].val == "_":
                act_str = self._tr_toks(toks[2:close_idx], indent=indent)
                var_str = self._tr_toks(toks[close_idx + 2 :], indent=indent)
                return f"常に「{act_str}」に従う（{var_str} の不変ステップを許容）"

        # 10. Binary relational / set operators (lowest to highest precedence)
        rel_ops = [
            ("=", " = "),
            ("#", " ≠ "),
            ("/=", " ≠ "),
            ("<=", " ≤ "),
            (">=", " ≥ "),
            ("<", " < "),
            (">", " > "),
            ("\\in", " ∈ "),
            ("\\notin", " ∉ "),
        ]
        for op, jp in rel_ops:
            idx = _find_top_level(toks, op, "OP")
            if idx > 0:
                lhs_toks = toks[:idx]
                rhs_toks = toks[idx + 1 :]
                lhs = self._tr_toks(lhs_toks, indent=indent)
                rhs = self._tr_toks(rhs_toks, indent=indent)
                if op == "=" and len(lhs_toks) >= 2 and lhs_toks[-1].val == "'":
                    var_name = self._tr_toks(lhs_toks[:-1], indent=indent)
                    return f"次状態の {var_name} を {rhs} に更新する"
                if op == "\\in":
                    return f"{lhs} が {rhs} に含まれる"
                if op == "\\notin":
                    return f"{lhs} が {rhs} に含まれない"
                return f"{lhs}{jp}{rhs}"

        for set_op, set_jp in (("\\cup", " ∪ "), ("\\cap", " ∩ "), ("\\", " から次を除いた集合: ")):
            parts = _split_top_level(toks, [set_op], ("OP",))
            if len(parts) > 1:
                rendered_parts = [self._tr_toks(p, indent=indent) for p in parts]
                if set_op == "\\":
                    return f"{rendered_parts[0]} から {' と '.join(rendered_parts[1:])} を除いた集合"
                return set_jp.join(rendered_parts)

        # Range a..b
        idx = _find_top_level(toks, "..", "OP")
        if idx > 0:
            lhs = self._tr_toks(toks[:idx], indent=indent)
            rhs = self._tr_toks(toks[idx + 1 :], indent=indent)
            return f"{lhs}〜{rhs} の整数"

        # Arithmetic + - * /
        for arith_op in ("+", "-"):
            # Skip unary minus
            parts = _split_top_level(toks, [arith_op], ("OP",))
            if len(parts) > 1 and all(len(p) > 0 for p in parts):
                return f" {arith_op} ".join(self._tr_toks(p, indent=indent) for p in parts)

        for arith_op in ("*", "/", "\\div", "\\mod"):
            parts = _split_top_level(toks, [arith_op], ("OP",))
            if len(parts) > 1 and all(len(p) > 0 for p in parts):
                disp = "÷" if arith_op == "\\div" else ("mod" if arith_op == "\\mod" else arith_op)
                return f" {disp} ".join(self._tr_toks(p, indent=indent) for p in parts)

        # Prefix unary operators: ~, SUBSET, UNION, DOMAIN
        if toks[0].kind == "OP" and toks[0].val == "~":
            inner = self._tr_toks(toks[1:], indent=indent)
            return f"{inner} ではない"
        if toks[0].kind == "KW" and toks[0].val == "SUBSET":
            return f"{self._tr_toks(toks[1:], indent=indent)} の部分集合全体"
        if toks[0].kind == "KW" and toks[0].val == "UNION":
            return f"{self._tr_toks(toks[1:], indent=indent)} の全要素の和集合"
        if toks[0].kind == "KW" and toks[0].val == "DOMAIN":
            return f"{self._tr_toks(toks[1:], indent=indent)} の定義域"

        return self._tr_postfix(toks, indent=indent)

    def _tr_binding_list(self, toks: Sequence[Tok]) -> str:
        groups = _split_top_level(toks, [","], ("OP",))
        out: List[str] = []
        for g in groups:
            in_idx = _find_top_level(g, "\\in", "OP")
            if in_idx != -1:
                vars_part = ", ".join(self.map_id(t.val) for t in g[:in_idx] if t.kind == "ID")
                set_part = self._tr_toks(g[in_idx + 1 :])
                out.append(f"{set_part} の要素 {vars_part}")
            else:
                out.append(self._tr_toks(g))
        return "、".join(out)

    def _tr_let_defs(self, toks: Sequence[Tok], indent: int = 1) -> str:
        # Split local definitions on == boundaries
        eq_positions = [i for i, t in enumerate(toks) if t.kind == "OP" and t.val == "=="]
        if not eq_positions:
            return self._tr_toks(toks, indent=indent)
        # Find start index of each local definition
        starts: List[int] = [0]
        for eq_i in eq_positions[1:]:
            # Backtrack over optional (params) and name
            pos = eq_i - 1
            if pos >= 0 and toks[pos].val == ")":
                depth = 1
                pos -= 1
                while pos >= 0 and depth > 0:
                    if toks[pos].val == ")":
                        depth += 1
                    elif toks[pos].val == "(":
                        depth -= 1
                    pos -= 1
            if pos >= 0 and toks[pos].kind == "ID":
                starts.append(pos)
        starts.append(len(toks))

        items: List[str] = []
        pad = "  " * indent
        for idx in range(len(starts) - 1):
            chunk = toks[starts[idx] : starts[idx + 1]]
            eq_i = next((i for i, t in enumerate(chunk) if t.kind == "OP" and t.val == "=="), -1)
            if eq_i == -1:
                continue
            lhs = "".join(t.val for t in chunk[:eq_i])
            rhs = self._tr_toks(chunk[eq_i + 1 :], indent=indent)
            items.append(f"{pad}- {lhs} = {rhs}")
        if len(items) == 1 and "\n" not in items[0]:
            return items[0].strip().lstrip("- ")
        return "\n".join(items)

    def _tr_postfix(self, toks: Sequence[Tok], indent: int = 0) -> str:
        # Handle postfix chain: atom (args) / [idx] / .field / '
        n = len(toks)
        if n == 0:
            return ""

        # Parse base atom
        idx = 0
        t0 = toks[0]
        if t0.kind == "OP" and t0.val in ("{", "[", "<<"):
            end = _match_open_close(toks, 0)
            base = self._tr_bracket_expr(toks[: end + 1], indent=indent)
            idx = end + 1
        elif t0.kind == "OP" and t0.val == "(":
            end = _match_open_close(toks, 0)
            base = f"({self._tr_toks(toks[1:end], indent=indent)})"
            idx = end + 1
        elif t0.kind == "ID" and (t0.val.startswith("WF_") or t0.val.startswith("SF_")) and n > 2 and toks[1].val == "(":
            end = _match_open_close(toks, 1)
            fair_kind = "弱公平性" if t0.val.startswith("WF_") else "強公平性"
            var_name = self.map_id(t0.val[3:])
            act_str = self._tr_toks(toks[2:end], indent=indent)
            base = f"{var_name} に関する「{act_str}」の{fair_kind}"
            idx = end + 1
        elif t0.kind == "ID" and n > 1 and toks[1].kind == "OP" and toks[1].val == "(":
            end = _match_open_close(toks, 1)
            args = _split_top_level(toks[2:end], [","], ("OP",))
            arg_strs = [self._tr_toks(a, indent=indent) for a in args if a]
            op_name = self.map_op(t0.val)
            base = f"{op_name}({', '.join(arg_strs)})"
            idx = end + 1
        else:
            base = self._tr_atom(t0)
            idx = 1

        # Postfix chain
        while idx < n:
            tk = toks[idx]
            if tk.kind == "OP" and tk.val == ".":
                if idx + 1 < n and toks[idx + 1].kind == "ID":
                    base = f"{base}.{self.map_field(toks[idx + 1].val)}"
                    idx += 2
                    continue
            if tk.kind == "OP" and tk.val == "[":
                end = _match_open_close(toks, idx)
                inner = self._tr_toks(toks[idx + 1 : end], indent=indent)
                base = f"{base}[{inner}]"
                idx = end + 1
                continue
            if tk.kind == "OP" and tk.val == "'":
                base = f"次状態の {base}"
                idx += 1
                continue
            if tk.kind == "OP" and tk.val == "(":
                end = _match_open_close(toks, idx)
                args = _split_top_level(toks[idx + 1 : end], [","], ("OP",))
                arg_strs = [self._tr_toks(a, indent=indent) for a in args if a]
                base = f"{base}({', '.join(arg_strs)})"
                idx = end + 1
                continue
            # Fallback for remaining unexpected tokens
            rest = " ".join(self._tr_atom(x) for x in toks[idx:])
            return f"{base} {rest}".strip()

        return base

    def _tr_bracket_expr(self, toks: Sequence[Tok], indent: int = 0) -> str:
        open_v = toks[0].val
        inner = toks[1:-1]

        if open_v == "<<":
            if not inner:
                return "()"
            elems = _split_top_level(inner, [","], ("OP",))
            return "(" + ", ".join(self._tr_toks(e, indent=indent) for e in elems if e) + ")"

        if open_v == "{":
            if not inner:
                return "空集合"
            colon_idx = _find_top_level(inner, ":", "OP")
            if colon_idx != -1:
                lhs = inner[:colon_idx]
                rhs = inner[colon_idx + 1 :]
                in_idx = _find_top_level(lhs, "\\in", "OP")
                if in_idx != -1:
                    # { x \in S : P }
                    var_s = self._tr_binding_list(lhs)
                    pred_s = self._tr_toks(rhs, indent=indent)
                    return f"{_quote(pred_s)}を満たす {var_s} の集合"
                # { expr : x \in S }
                expr_s = self._tr_toks(lhs, indent=indent)
                bind_s = self._tr_binding_list(rhs)
                return f"{bind_s} に対する{_quote(expr_s)}の集合"
            elems = _split_top_level(inner, [","], ("OP",))
            return "{" + ", ".join(self._tr_toks(e, indent=indent) for e in elems if e) + "}"

        if open_v == "[":
            # 1. EXCEPT: [f EXCEPT ![k] = v, ...]
            exc_idx = _find_top_level(inner, "EXCEPT", "KW")
            if exc_idx != -1:
                base_s = self._tr_toks(inner[:exc_idx], indent=indent)
                updates = _split_top_level(inner[exc_idx + 1 :], [","], ("OP",))
                upd_strs: List[str] = []
                for u in updates:
                    eq_i = _find_top_level(u, "=", "OP")
                    if eq_i == -1:
                        upd_strs.append(self._tr_toks(u, indent=indent))
                        continue
                    path_toks = u[:eq_i]
                    if path_toks and path_toks[0].val == "!":
                        path_toks = path_toks[1:]
                    path_s = self._tr_except_path(path_toks)
                    val_s = self._tr_toks(u[eq_i + 1 :], indent=indent)
                    upd_strs.append(f"{path_s} を {val_s} に")
                return f"{base_s} の {', '.join(upd_strs)}更新したもの"

            # 2. Function literal [x \in S |-> expr]
            bar_idx = _find_top_level(inner, "|->", "OP")
            if bar_idx != -1:
                lhs = inner[:bar_idx]
                if _find_top_level(lhs, "\\in", "OP") != -1:
                    bind_s = self._tr_binding_list(lhs)
                    val_s = self._tr_toks(inner[bar_idx + 1 :], indent=indent)
                    return f"{bind_s} を{_quote(val_s)}に写す関数"

                # 3. Record literal [k1 |-> v1, k2 |-> v2]
                fields_toks = _split_top_level(inner, [","], ("OP",))
                pairs: List[str] = []
                for ft in fields_toks:
                    bi = _find_top_level(ft, "|->", "OP")
                    if bi != -1:
                        k_name = "".join(t.val for t in ft[:bi])
                        k_s = self.map_field(k_name)
                        v_s = self._tr_toks(ft[bi + 1 :], indent=indent)
                        pairs.append(f"{k_s}: {v_s}")
                    else:
                        pairs.append(self._tr_toks(ft, indent=indent))
                return "{" + ", ".join(pairs) + "}"

            # 4. Function set [S -> T]
            arr_idx = _find_top_level(inner, "->", "OP")
            if arr_idx != -1:
                dom_s = self._tr_toks(inner[:arr_idx], indent=indent)
                rng_s = self._tr_toks(inner[arr_idx + 1 :], indent=indent)
                return f"{dom_s} から {rng_s} への関数全体"

            return "[" + self._tr_toks(inner, indent=indent) + "]"

        return self._tr_toks(inner, indent=indent)

    def _tr_except_path(self, toks: Sequence[Tok]) -> str:
        parts: List[str] = []
        i = 0
        n = len(toks)
        while i < n:
            if toks[i].val == "." and i + 1 < n:
                parts.append("." + self.map_field(toks[i + 1].val))
                i += 2
            elif toks[i].val == "[":
                end = _match_open_close(toks, i)
                parts.append("[" + self._tr_toks(toks[i + 1 : end]) + "]")
                i = end + 1
            else:
                parts.append(self._tr_atom(toks[i]))
                i += 1
        return "".join(parts)

    def _tr_atom(self, t: Tok) -> str:
        if t.kind == "STR":
            return self.map_string(t.val)
        if t.kind == "KW":
            if t.val == "TRUE":
                return "真"
            if t.val == "FALSE":
                return "偽"
            if t.val == "BOOLEAN":
                return "真偽値(TRUE/FALSE)"
            return t.val
        if t.kind == "ID":
            if t.val == "Nat":
                return "自然数(0以上)"
            if t.val == "Int":
                return "整数"
            return self.map_id(t.val)
        if t.kind == "OP" and t.val == "@":
            return "元の値"
        return t.val


# ---------------- Formatters & Filtering ----------------


_SECTION_ORDER = [
    ("meta", "モジュール概要・宣言"),
    ("assume", "前提・表明 (ASSUME)"),
    ("init", "初期状態 (Init)"),
    ("invariant", "不変条件 (INVARIANT)"),
    ("transition", "状態遷移 (Next / Transitions)"),
    ("helper", "ルール関数・ヘルパー"),
    ("data", "定数・サンプルデータ"),
    ("spec", "仕様全体 (Spec)"),
]


def _def_section(d: DefItem) -> str:
    if d.kind == "next":
        return "transition"
    return d.kind


def _filter_items(
    mod: TlaModule,
    sections: set[str],
    only_re: Optional[re.Pattern[str]],
) -> Tuple[bool, List[AssumeItem], List[DefItem]]:
    show_all = "all" in sections
    include_meta = show_all or "meta" in sections

    assumes: List[AssumeItem] = []
    if show_all or "assume" in sections:
        for a in mod.assumes:
            if only_re and not only_re.search(a.expr) and not only_re.search(a.comment):
                continue
            assumes.append(a)

    defs: List[DefItem] = []
    for d in mod.definitions:
        sec = _def_section(d)
        if not show_all and sec not in sections:
            continue
        if only_re and not only_re.search(d.name):
            continue
        defs.append(d)

    return include_meta, assumes, defs


def format_output(
    mod: TlaModule,
    tr: TlaExprTranslator,
    mode: str,
    sections: set[str],
    only_re: Optional[re.Pattern[str]],
) -> str:
    include_meta, assumes, defs = _filter_items(mod, sections, only_re)

    if mode == "json":
        payload = {
            "module": mod.name,
            "module_comment": mod.module_comment,
            "extends": mod.extends,
            "constants": [tr.map_id(c) for c in mod.constants],
            "variables": [{"name": v, "nl": tr.map_id(v)} for v in mod.variables],
            "assumes": [
                {
                    **asdict(a),
                    "nl": tr.translate(a.expr),
                }
                for a in assumes
            ],
            "definitions": [
                {
                    "name": d.name,
                    "params": d.params,
                    "kind": d.kind,
                    "line": d.line,
                    "comment": d.comment,
                    "body": d.body,
                    "nl": tr.translate(d.body),
                }
                for d in defs
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    if mode == "plain":
        out_lines: List[str] = []
        if include_meta and not only_re:
            out_lines.append(f"[MODULE] {mod.name}")
            if mod.variables:
                out_lines.append("[VARIABLES] " + ", ".join(tr.map_id(v) for v in mod.variables))
        for a in assumes:
            tag = "DEBUG_PRINT" if a.kind == "debug_print" else "ASSUME"
            nl = " ".join(tr.translate(a.expr).splitlines())
            out_lines.append(f"[{tag}] L{a.line}: {nl}")
        for d in defs:
            sig = d.name + (f"({', '.join(d.params)})" if d.params else "")
            nl = " ".join(tr.translate(d.body).splitlines())
            out_lines.append(f"[{d.kind.upper()}] {sig}: {nl}")
        return "\n".join(out_lines)

    # Markdown or side-by-side
    lines: List[str] = [f"# TLA+ 仕様の自然言語マッピング: `{mod.name}`"]
    if include_meta and not only_re:
        lines.append("")
        lines.append("## モジュール概要・宣言")
        if mod.module_comment:
            lines.append(f"- **概要**: {mod.module_comment}")
        if mod.extends:
            lines.append(f"- **継承モジュール (`EXTENDS`)**: {', '.join(mod.extends)}")
        if mod.constants:
            lines.append("- **定数 (`CONSTANT`)**: " + ", ".join(tr.map_id(c) for c in mod.constants))
        if mod.variables:
            lines.append("- **状態変数 (`VARIABLE`)**: " + ", ".join(tr.map_id(v) for v in mod.variables))

    if assumes:
        lines.append("")
        lines.append("## 前提・表明 (`ASSUME`)")
        asserts = [a for a in assumes if a.kind == "assert"]
        prints = [a for a in assumes if a.kind == "debug_print"]
        for a in asserts:
            note = f" （{a.comment}）" if a.comment else ""
            if mode == "side-by-side":
                lines.append(f"### L{a.line}{note}")
                lines.append("```tla")
                lines.append(f"ASSUME {a.expr}")
                lines.append("```")
                lines.append(tr.translate(a.expr))
            else:
                lines.append(f"- **L{a.line}**{note}: {tr.translate(a.expr)}")
        if prints:
            lines.append(f"- *TLC デバッグ出力 (`PrintT`)*: {len(prints)} 件")
            if mode == "side-by-side":
                for p in prints:
                    lines.append(f"  - L{p.line}: `{p.expr}`")

    for sec_key, sec_title in _SECTION_ORDER:
        if sec_key in ("meta", "assume"):
            continue
        sec_defs = [d for d in defs if _def_section(d) == sec_key]
        if not sec_defs:
            continue
        lines.append("")
        lines.append(f"## {sec_title}")
        for d in sec_defs:
            sig = d.name + (f"({', '.join(d.params)})" if d.params else "")
            mapped_name = tr.map_op(d.name) if d.params else tr.map_id(d.name)
            title = f"`{sig}`" if mapped_name == d.name else f"{mapped_name} (`{sig}`)"
            lines.append("")
            lines.append(f"### {title}")
            if d.comment:
                lines.append(f"> {d.comment}")
            if mode == "side-by-side":
                lines.append("```tla")
                lines.append(d.raw or f"{sig} == {d.body}")
                lines.append("```")
            lines.append(tr.translate(d.body))

    return "\n".join(lines).rstrip() + "\n"


# ---------------- CLI Entrypoint ----------------


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="TLA+ 仕様 (.tla) を日本語の自然言語仕様へ変換するフィルタ"
    )
    p.add_argument(
        "input",
        nargs="?",
        default="-",
        help="入力 .tla ファイルパス (省略または '-' で標準入力)",
    )
    p.add_argument("--map", dest="map_path", help="ドメイン用語マッピング JSON パス")
    p.add_argument("--no-map", action="store_true", help="同ディレクトリの *.map.json 自動読込を無効化")
    p.add_argument("--cfg", dest="cfg_path", help="TLC .cfg ファイルパス")
    p.add_argument("--no-cfg", action="store_true", help="同ディレクトリの *.cfg 自動読込を無効化")
    p.add_argument(
        "--section",
        default="all",
        help="出力セクション (カンマ区切り: all,meta,assume,init,transition,invariant,helper,data,spec)",
    )
    p.add_argument("--only", help="定義名または ASSUME に対する正規表現フィルタ")
    p.add_argument(
        "--mode",
        choices=["md", "side-by-side", "plain", "json"],
        default="md",
        help="出力形式 (既定: md)",
    )
    p.add_argument(
        "--bilingual",
        action="store_true",
        help="ドメイン辞書で置換した識別子を「日本語(元の識別子)」で併記する",
    )
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_stdio()
    args = build_arg_parser().parse_args(argv)

    input_path: Optional[Path] = None
    if args.input == "-":
        source = sys.stdin.read()
    else:
        input_path = Path(args.input)
        source = input_path.read_text(encoding="utf-8")

    # Resolve .cfg
    cfg: Optional[CfgSpec] = None
    if not args.no_cfg:
        cfg_file: Optional[Path] = Path(args.cfg_path) if args.cfg_path else None
        if cfg_file is None and input_path is not None:
            cand = input_path.with_suffix(".cfg")
            if cand.exists():
                cfg_file = cand
        if cfg_file is not None and cfg_file.exists():
            cfg = parse_cfg(cfg_file.read_text(encoding="utf-8"))

    # Resolve domain mapping JSON
    dmap: Optional[DomainMap] = None
    if not args.no_map:
        map_file: Optional[Path] = Path(args.map_path) if args.map_path else None
        if map_file is None and input_path is not None:
            cand = input_path.with_suffix(".map.json")
            if cand.exists():
                map_file = cand
        if map_file is not None and map_file.exists():
            dmap = DomainMap.from_file(map_file)

    mod = parse_tla_module(source, cfg=cfg)
    tr = TlaExprTranslator(dmap=dmap, bilingual=args.bilingual)
    sections = {s.strip().lower() for s in args.section.split(",") if s.strip()}
    only_re = re.compile(args.only) if args.only else None

    result = format_output(mod, tr, mode=args.mode, sections=sections, only_re=only_re)
    sys.stdout.write(result)
    if not result.endswith("\n"):
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
