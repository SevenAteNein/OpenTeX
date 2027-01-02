"""TeX log parser: turns a .log (and .blg / Biber output) into diagnostics.

Errors, warnings, and bad boxes get a file and line by tracking the "(./file.tex"
open/close stack. Handles pdfTeX, XeTeX, LuaTeX, and Tectonic logs (79-column
wrapped lines, `-file-line-error` style, nonstop-mode help text), LaTeX,
package, and class warnings with `(pkg)` continuation lines, missing files and
packages, runaway arguments, fatal errors, BibTeX and Biber messages.

Ported from TexIt's `packages/core/src/logparser.ts`.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import asdict, dataclass
from typing import Iterable

from .paths import extname, normalize_path

SEVERITIES = ("error", "warning", "info", "badbox")


@dataclass
class Diagnostic:
    severity: str  # error | warning | info | badbox
    message: str
    file: str | None = None  # project-relative
    line: int | None = None  # 1-based
    context: str | None = None
    raw: str | None = None
    code: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


WRAP = 79

STARTS_MESSAGE = re.compile(
    r"^(?:! |l\.\d+ |LaTeX(?: Font)? (?:Warning|Error|Info)|Package \S+ (?:Warning|Error|Info)"
    r"|Class \S+ (?:Warning|Error|Info)|(?:Over|Under)full \\[hv]box|\((?:\.{0,2}/|[A-Za-z]:[\\/])|\[\d+\] \S+:\d+> )"
)
FILE_LINE_ERROR = re.compile(r"^((?:[A-Za-z]:[\\/]|\.{1,2}[\\/]|/)?[^:\n]*?\.[A-Za-z][\w-]*):(\d+): (.*)$")
ERROR_BOILERPLATE = re.compile(
    r"^(?:See the LaTeX manual or LaTeX Companion for explanation\.|Type {1,2}H <return> {1,2}for immediate help\."
    r"|For immediate help type H <return>\.|Type X to quit or <RETURN> to proceed,"
    r"|or enter new name\. \(Default extension: \w*\)|Enter file name:|<read \*>"
    r"|\*\*\* \(cannot \\read from terminal in nonstop modes\)|\s*\.\.\.\s*|! Emergency stop\.|)\s*$"
)
SYSTEM_PATH = re.compile(
    r"(?:^|/)(?:texmf[\w.-]*|texlive|miktex|tectonic|\.texlive\d*)(?:/|$)"
    r"|/tex/(?:latex|generic|plain|context|luatex|xetex|xelatex)/",
    re.I,
)
ABSOLUTE = re.compile(r"^(?:/|[A-Za-z]:/)")


def _looks_wrapped(line: str) -> bool:
    if len(line) == WRAP:
        return not line.endswith("...")
    if len(line) > WRAP or len(line) < WRAP / 4:
        return False
    if line.isascii():
        return False
    # pdfTeX counts bytes, XeTeX/LuaTeX count characters.
    return len(line.encode("utf-8")) == WRAP


def unwrap_log_lines(log: str) -> list[str]:
    """Split into lines and re-join the lines TeX wrapped at 79 columns."""
    raw = log.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[list[str]] = []
    prev_wrapped = False
    for line in raw:
        if prev_wrapped and out and not STARTS_MESSAGE.match(line):
            out[-1].append(line)
        else:
            out.append([line])
        prev_wrapped = _looks_wrapped(line)
    return ["".join(parts) for parts in out]


# ───────────────────────────── path resolution ─────────────────────────────


def _clean_recorded(recorded: str) -> str:
    p = recorded.strip()
    if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
        p = p[1:-1]
    if p.startswith("file://"):
        p = p[7:]
    return p.replace("\\", "/")


def resolve_project_path(recorded: str, project_paths: Iterable[str]) -> str | None:
    """Map a path from a log / synctex file to a project-relative path (longest suffix match)."""
    project_paths = list(project_paths)
    cleaned = _clean_recorded(recorded)
    norm = normalize_path(cleaned)
    if not norm or not project_paths:
        return None
    is_abs = bool(ABSOLUTE.match(cleaned))
    best, best_len, ci_best, ci_best_len = None, -1, None, -1
    lower = norm.lower()
    for pp in project_paths:
        q = normalize_path(pp)
        if not q:
            continue
        if q == norm:
            return pp
        if len(q) > best_len and norm.endswith("/" + q):
            best, best_len = pp, len(q)
        ql = q.lower()
        if len(ql) > ci_best_len and (ql == lower or lower.endswith("/" + ql)):
            ci_best, ci_best_len = pp, len(ql)
    if best is not None:
        # A distribution file (…/texmf-dist/tex/latex/…/foo.sty) only matches a project file in the same subfolder.
        if is_abs and SYSTEM_PATH.search(cleaned) and "/" not in normalize_path(best):
            return None
        return best
    if ci_best is not None and not (is_abs and SYSTEM_PATH.search(cleaned)):
        return ci_best
    # `\input{chapters/intro}` may be recorded without its extension.
    if not extname(norm):
        return resolve_project_path(cleaned + ".tex", project_paths)
    return None


_DIST_EXT = re.compile(r"^(?:sty|cls|clo|def|fd|cfg|ldf|dfu|bbx|cbx|lbx|map|enc|code\.tex)$")


def _guess_project_path(recorded: str) -> str | None:
    cleaned = _clean_recorded(recorded)
    if ABSOLUTE.match(cleaned) or SYSTEM_PATH.search(cleaned):
        return None
    if _DIST_EXT.match(extname(cleaned)) and not cleaned.startswith("./"):
        return None
    return normalize_path(cleaned) or None


# ───────────────────────────── classification ─────────────────────────────

_ERROR_RULES: list[tuple[str, str]] = [
    (r"^Undefined control sequence", "undefined-control-sequence"),
    (r"^I can't find file|^I couldn't open file name|Cannot find file|not found: using draft setting", "missing-file"),
    (r"Unknown graphics extension", "unknown-graphics-extension"),
    (r"Environment \S+ undefined", "undefined-environment"),
    (r"\\begin\{[^}]*\} (?:on input line \d+ )?ended by \\end", "environment-mismatch"),
    (r"^Missing \$ inserted|^Display math should end with \$\$|^Bad math environment delimiter", "missing-dollar"),
    (r"^Extra \}, or forgotten|^Too many \}'s|^Argument of \S+ has an extra \}", "extra-brace"),
    (r"^Missing [{}] inserted", "missing-brace"),
    (r"^Extra alignment tab", "extra-alignment-tab"),
    (r"^Misplaced alignment tab", "misplaced-alignment-tab"),
    (r"Missing \\begin\{document\}", "missing-begin-document"),
    (r"There's no line here to end", "no-line-to-end"),
    (r"Something's wrong--perhaps a missing \\item", "missing-item"),
    (r"Lonely \\item--perhaps a missing list environment", "missing-list-environment"),
    (r"^Emergency stop", "emergency-stop"),
    (r"Fatal error occurred", "fatal-error"),
    (r"^Paragraph ended before|^File ended while scanning|^Forbidden control sequence found", "runaway-argument"),
    (r"^TeX capacity exceeded", "capacity-exceeded"),
    (r"^Double (?:superscript|subscript)", "double-script"),
    (r"^Missing number", "missing-number"),
    (r"^Illegal unit of measure", "illegal-unit"),
    (r"Command \\\S+ already defined", "command-already-defined"),
    (r"Unicode character|Invalid UTF-8", "unicode-character"),
    (r"Option clash for package", "option-clash"),
    (r"Can be used only in preamble", "preamble-only"),
    (r"Undefined color", "undefined-color"),
    (r"(?i)not loadable|cannot be found|Font \S+ not found|font not found", "font-not-found"),
    (r"^Undefined (?:index|tag)|Not in outer par mode", "latex-error"),
    (r"^LaTeX(?:3)? Error:", "latex-error"),
    (r"^Package \S+ Error:", "package-error"),
    (r"^Class \S+ Error:", "class-error"),
]
_ERROR_RULES_C = [(re.compile(p), c) for p, c in _ERROR_RULES]


def error_code(msg: str) -> str:
    f = re.search(r"File [`'\"]([^'\"`]+)['\"`] not found", msg)
    if f:
        return "missing-package" if re.search(r"\.(?:sty|cls)$", f.group(1), re.I) else "missing-file"
    for rx, code in _ERROR_RULES_C:
        if rx.search(msg):
            return code
    return "tex-error"


def warning_code(body: str, source: str) -> tuple[str, str]:
    def w(code: str) -> tuple[str, str]:
        return code, "warning"

    if re.search(r"^(?:Hyper )?[Rr]eference [`'\"].*?['\"`] on page .* undefined", body):
        return w("undefined-reference")
    if re.search(r"^Citation [`'\"].*?['\"`](?: on page .*)? undefined", body):
        return w("undefined-citation")
    if re.search(r"There were undefined (?:references|citations)", body):
        return w("undefined-references")
    if re.search(r"Label [`'\"].{0,2000}?['\"`] multiply defined", body):
        return w("multiply-defined-label")
    if re.search(r"There were multiply[- ]defined labels", body):
        return w("multiply-defined-labels")
    if re.search(r"Please \(?re\)?run (?:Biber|BibTeX)", body, re.I):
        return "rerun-bibliography", "info"
    if re.search(r"Rerun to get|may have changed\. Rerun|Please rerun LaTeX|has changed\.\s*Rerun|Rerun LaTeX", body, re.I):
        return "rerun-needed", "info"
    if source == "LaTeX Font":
        return w("font-warning")
    for pat, code in (
        (r"float specifier changed", "float-specifier"),
        (r"Float too large", "float-too-large"),
        (r"Unused global option", "unused-option"),
        (r"Token not allowed in a PDF string", "pdf-string"),
        (r"Empty bibliography|Empty [`']thebibliography'", "empty-bibliography"),
        (r"No \\author given", "missing-author"),
        (r"Marginpar on page", "marginpar-moved"),
        (r"Font shape .* undefined|Some font shapes were not available|Size substitutions", "font-warning"),
    ):
        if re.search(pat, body):
            return w(code)
    if source.startswith("Package"):
        return w("package-warning")
    if source.startswith("Class"):
        return w("class-warning")
    return w("latex-warning")


# ───────────────────────────── parser ─────────────────────────────

_BRACKET = re.compile(r"[()]")
_FILE_TOKEN = re.compile(r"[^\s()\"<>\[\]{}]+")


def _looks_like_file(tok: str) -> bool:
    if "/" in tok:
        return bool(re.search(r"[A-Za-z]", tok)) and not tok.startswith(("http:", "https:")) and not re.match(r"^\d+/\d+$", tok)
    if re.match(r"^[A-Za-z]:\\", tok):
        return True
    if len(tok) > 255:  # no system has longer names
        return False
    return bool(re.match(r"^[\w.+-]*[A-Za-z_][\w.+-]*\.[A-Za-z][\w-]*$", tok)) and not re.match(r"^(?:e\.g|i\.e|cf|etc|vs)\.?$", tok, re.I)


def _parse_parens(line: str, stack: list[str | None], is_project_token) -> None:
    k = 0
    while bracket := _BRACKET.search(line, k):
        k = bracket.end()
        if bracket[0] == ")":
            if stack:
                stack.pop()
            continue
        path: str | None = None
        if line.startswith('"', k):
            q = line.find('"', k + 1)
            if q > k + 1:
                path, k = line[k + 1 : q], q + 1
        else:
            m = _FILE_TOKEN.match(line, k)
            if m and (_looks_like_file(m.group(0)) or (re.match(r"^[\w.+-]{2,}$", m.group(0)) and is_project_token(m.group(0)))):
                path, k = m.group(0), m.end()
        stack.append(path)


def parse_latex_log(log: str, project_paths: Iterable[str] = (), main_path: str | None = None) -> list[Diagnostic]:
    lines = unwrap_log_lines(log)
    project_paths = list(project_paths)
    cache: dict[str, str | None] = {}
    named: dict[str, list[str]] = {}  # only files of the same name can be meant
    for p in project_paths:
        named.setdefault(posixpath.basename(normalize_path(p)).lower(), []).append(p)

    def resolve(raw: str) -> str | None:
        if raw not in cache:
            name = posixpath.basename(normalize_path(_clean_recorded(raw))).lower()
            cache[raw] = resolve_project_path(raw, [*named.get(name, ()), *named.get(name + ".tex", ())]) if project_paths else _guess_project_path(raw)
        return cache[raw]

    def is_project_token(tok: str) -> bool:
        return bool(project_paths) and resolve(tok) is not None

    stack: list[str | None] = []

    def top_file() -> str | None:
        for f in reversed(stack):
            if f is not None:
                return f
        return None

    def locate(explicit: str | None = None) -> tuple[str | None, bool]:
        raw = explicit if explicit is not None else top_file()
        if raw is None:
            return main_path, True
        r = resolve(raw)
        if r:
            return r, True
        for f in reversed(stack):
            if f is None or f == raw:
                continue
            rf = resolve(f)
            if rf:
                return rf, False
        return main_path, False

    out: list[Diagnostic] = []
    seen: set[str] = set()
    state = {"errors": 0, "runaway": None}

    def push(d: Diagnostic) -> None:
        key = f"{d.severity}|{d.file or ''}|{d.line or ''}|{d.code or ''}|{d.message}"
        if key in seen:
            return
        seen.add(key)
        if d.severity == "error":
            state["errors"] += 1
        out.append(d)

    def make(severity, message, code, loc, line, raw, context=None) -> Diagnostic:
        d = Diagnostic(severity=severity, message=message.strip(), code=code)
        file, exact = loc
        if file:
            d.file = file
        if line is not None and line > 0 and exact:
            d.line = line
        if context and context.strip():
            d.context = context.rstrip()
        d.raw = raw[:2000] + "…" if len(raw) > 2000 else raw
        return d

    def handle_error(i: int, message: str, explicit_file: str | None = None, explicit_line: int | None = None) -> int:
        msg = message
        j = i + 1
        pm = re.match(r"^(?:Package|Class|Module) (\S+) Error:", msg)
        pkg = pm.group(1) if pm else None
        while j < len(lines):
            l = lines[j]
            if pkg and l.startswith(f"({pkg})"):
                msg += " " + l[len(pkg) + 2 :].strip()
            elif re.match(r"^LaTeX(?:3)? Error:", message) and re.match(r"^ {2,}\S", l):
                msg += " " + l.strip()
            else:
                break
            j += 1
        msg = re.sub(r"\s+", " ", msg).strip()
        code = "runaway-argument" if state["runaway"] else error_code(msg)
        if code in ("emergency-stop", "fatal-error") and state["errors"] > 0:
            state["runaway"] = None
            return i
        ctx: list[str] = []
        line_no = explicit_line
        last = j - 1
        found = False
        for k in range(j, min(len(lines), j + 40)):
            l = lines[k]
            lm = re.match(r"^l\.(\d+)( .*)?$", l)
            if lm:
                if line_no is None:
                    line_no = int(lm.group(1))
                ctx.append(l)
                last = k
                if k + 1 < len(lines) and not re.match(r"^(?:! |l\.\d)", lines[k + 1]):
                    ctx.append(lines[k + 1])
                    last = k + 1
                found = True
                break
            if l.startswith("! ") and not l.startswith("! Emergency stop"):
                break
            if FILE_LINE_ERROR.match(l) and "Emergency stop" not in l:
                break
            if re.match(r"^(?:LaTeX|Package \S+|Class \S+) Warning:|^(?:Over|Under)full \\", l):
                break
            if not ERROR_BOILERPLATE.match(l):
                ctx.append(l)
        if found:
            k = last + 1
            help_limit = min(len(lines), k + 12)
            stop = re.compile(r"^(?:! |\((?:\.{0,2}/|/|[A-Za-z]:)|(?:LaTeX|Package \S+|Class \S+) Warning:|(?:Over|Under)full \\)")
            while k < help_limit and lines[k].strip() != "" and not stop.match(lines[k]):
                k += 1
            last = k if (k < help_limit and lines[k].strip() == "") else k - 1
        else:
            ctx = ctx[:3]
            last = j - 1
        context = ((state["runaway"] + "\n") if state["runaway"] else "") + "\n".join(ctx)
        state["runaway"] = None
        push(make("error", msg, code, locate(explicit_file), line_no, "\n".join(lines[i : last + 1]), context))
        return last

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            i += 1
            continue

        # ── TeX errors ──
        if line.startswith("! "):
            i = handle_error(i, line[2:]) + 1
            continue
        m = FILE_LINE_ERROR.match(line)
        if m:
            i = handle_error(i, m.group(3), m.group(1), int(m.group(2))) + 1
            continue
        if re.match(r"^Runaway (?:argument|definition|preamble|text)\?", line):
            nxt = lines[i + 1] if i + 1 < len(lines) else None
            state["runaway"] = line + (("\n" + nxt) if nxt is not None and not nxt.startswith("! ") else "")
            if nxt is not None and not nxt.startswith("! "):
                i += 1
            i += 1
            continue

        # ── Tectonic / latexmk style "error: file:line: message" ──
        m = re.match(r"^(error|warning): (?:([^\s:]+(?:/[^\s:]+)*):(\d+): )?(.+)$", line)
        if m and not line.startswith("warning: accessing absolute path"):
            severity = "error" if m.group(1) == "error" else "warning"
            loc = locate(m.group(2))
            if severity == "error":
                code = error_code(m.group(4))
            else:
                code = warning_code(re.sub(r"^(?:LaTeX|Package \S+|Class \S+) Warning: ", "", m.group(4)), "LaTeX")[0]
            push(make(severity, m.group(4), code, loc if m.group(2) else (loc[0], False), int(m.group(3)) if m.group(3) else None, line))
            i += 1
            continue

        # ── Bad boxes ──
        m = re.match(r"^(Over|Under)full \\([hv])box \(([^)]*)\) (.*)$", line)
        if m:
            lm = re.search(r"lines? (\d+)", m.group(4))
            ctx = []
            k = i + 1
            limit = min(len(lines), k + 8)
            while (
                k < limit and lines[k].strip() != "" and not re.match(r"^(?:! |LaTeX |Package |Class |(?:Over|Under)full |\[\d)", lines[k])
            ):
                ctx.append(lines[k])
                k += 1
            consumed_to = k if (k < len(lines) and lines[k].strip() == "") else k - 1
            code = f"{m.group(1).lower()}full-{m.group(2)}box"
            push(
                make(
                    "badbox", line, code, locate(), int(lm.group(1)) if lm else None, "\n".join(lines[i : consumed_to + 1]), "\n".join(ctx)
                )
            )
            i = consumed_to + 1
            continue

        # ── LaTeX / package / class warnings ──
        m = re.match(r"^(LaTeX(?: Font)?|LaTeX3|Package (\S+)|Class (\S+)|Module (\S+)) Warning: (.*)$", line)
        if m:
            source = m.group(1)
            name = m.group(2) or m.group(3) or m.group(4) or ("Font" if source == "LaTeX Font" else None)
            body = m.group(5)
            k = i + 1
            while k < len(lines):
                l = lines[k]
                if name and l.startswith(f"({name})"):
                    body += " " + l[len(name) + 2 :].strip()
                elif not name and re.match(r"^ {2,}\S", l):
                    body += " " + l.strip()
                else:
                    break
                k += 1
            body = re.sub(r"\s+", " ", body).strip()
            lm = re.search(r"on input line (\d+)", body) or re.search(r"\bat lines? (\d+)", body) or re.search(r"\bline (\d+)\b", body)
            code, severity = warning_code(body, source)
            push(make(severity, f"{source} Warning: {body}", code, locate(), int(lm.group(1)) if lm else None, "\n".join(lines[i:k])))
            i = k
            continue

        # ── Engine warnings ──
        m = re.match(r"^(pdfTeX|XeTeX|LuaTeX|xdvipdfmx)(?: warning| Warning|:warning)(?: \(([^)]*)\))?: ?(.*)$", line)
        if m:
            line_no = None
            ctx = []
            k = i + 1
            limit = min(len(lines), k + 6)
            while k < limit:
                l = lines[k]
                lm = re.match(r"^l\.(\d+)", l)
                if lm:
                    line_no = int(lm.group(1))
                    ctx.append(l)
                    break
                if not re.match(r"^(?:<[^>]*>|\s)", l) or l.strip() == "":
                    k = i
                    break
                ctx.append(l)
                k += 1
            if line_no is None:
                k = i
            code = "duplicate-destination" if "destination with the same identifier" in m.group(3) else "engine-warning"
            push(
                make("warning", line, code, locate(), line_no, "\n".join(lines[i : k + 1]), "\n".join(ctx) if line_no is not None else None)
            )
            i = k + 1
            continue
        if re.match(r"^Missing character: There is no (.+?) in font (.+?)!?$", line):
            push(make("warning", line, "missing-character", locate(), None, line))
            i += 1
            continue
        m = re.match(r"^\(\\end occurred (inside a group at level \d+|when \\\w+ on line \d+ was incomplete)\)", line)
        if m:
            code = "unclosed-group" if m.group(1).startswith("inside") else "incomplete-conditional"
            push(make("warning", line[1 : line.rfind(")")], code, (main_path, False), None, line))
            i += 1
            continue
        if line.startswith("No pages of output."):
            push(make("warning", line, "no-output", locate(), None, line))
            i += 1
            continue

        # ── Biber ──
        m = re.match(r"^\[\d+\] [^>]*> (WARN|ERROR|FATAL) - (.*)$", line)
        if m:
            text = m.group(2).strip()
            severity = "warning" if m.group(1) == "WARN" else "error"
            fm = re.search(r"(?<![^\s,'\"])([^\s,'\"]+?\.bib)(?:_\d+(?:\.utf8)?)?['\"]?,? line (\d+)", text)
            code = "biber-error" if severity == "error" else "biber-warning"
            if "I didn't find a database entry for" in text:
                code = "missing-bib-entry"
            elif re.search(r"Cannot find|not found", text, re.I) and ".bib" in text:
                code = "missing-file"
            loc = (resolve(fm.group(1)), True) if fm else (None, False)
            push(make(severity, text, code, loc, int(fm.group(2)) if fm else None, line))
            i += 1
            continue

        # ── BibTeX (.blg) ──
        m = re.match(r"^Warning--(.*)$", line)
        if m:
            line_no, file, k = None, None, i
            nxt = lines[i + 1] if i + 1 < len(lines) else None
            lm = re.match(r"^--line (\d+) of file (.+)$", nxt) if nxt is not None else None
            if lm:
                line_no, file, k = int(lm.group(1)), lm.group(2).strip(), i + 1
            code = "missing-bib-entry" if "I didn't find a database entry" in m.group(1) else "bibtex-warning"
            loc = (resolve(file), True) if file else (None, False)
            push(make("warning", m.group(1), code, loc, line_no, "\n".join(lines[i : k + 1])))
            i = k + 1
            continue
        m = re.match(r"^(.*)---line (\d+) of file (.+)$", line)
        if m:
            ctx = []
            k = i + 1
            while k < len(lines) and lines[k].startswith(" : "):
                ctx.append(lines[k])
                k += 1
            if k < len(lines) and lines[k].startswith("I'm skipping whatever remains"):
                k += 1
            push(
                make(
                    "error",
                    m.group(1).strip(),
                    "bibtex-error",
                    (resolve(m.group(3).strip()), True),
                    int(m.group(2)),
                    "\n".join(lines[i:k]),
                    "\n".join(ctx),
                )
            )
            i = k
            continue
        if re.match(r"^I couldn't open (?:database|style|auxiliary) file (.+)$", line) or re.match(
            r"^I found no (\\\w+) (?:command|commands)---while reading file (.+)$", line
        ):
            code = "missing-file" if "couldn't open" in line else "bibtex-error"
            push(make("error", line.strip(), code, (None, False), None, line))
            i += 1
            continue

        _parse_parens(line, stack, is_project_token)
        i += 1
    return out
