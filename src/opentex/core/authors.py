r"""Who wrote a document, and where they work.

Every journal's class has commands of its own for that: \affiliation, \address, \institute, \IEEEauthorblockA, \SetAuthorBlock …
LaTeX itself has a plain form, in which each author has lines, and which every other format can show:

    \author{Ada Example \\ Department of Physics, Lisbon \\ \texttt{ada@example.edu} \and Ben Sample \\ …}

`read` understands the commands, `plain` puts a document into the plain form, and `commands` writes those of AMS-LaTeX and
REVTeX. What is said of a document besides, for whom it was edited or its subject, becomes a line like the keywords.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_SPACE = re.compile(r"(?:\s|%[^\n]*\n)*")
_ORCID = re.compile(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]")
_MAIL = re.compile(r"(?:\\_|[\w.+-])+@(?:\\_|[\w-])+(?:\.[\w-]+)+")

_AUTHOR = ("author", "authorsnames", "SetAuthorBlock")
_PLACE = ("affiliation", "affil", "address", "altaffiliation", "alsoaffiliation", "curraddr")
_OTHER = ("institute", "authorsaffiliations", "email", "ead", "Email", "orcid", "ORCID", "corresp", "cortext", "authornote", "noaffiliation", "homepage", "urladdr", "thanks")
_SUBJECT = {"subjclass": "Mathematics Subject Classification", "editor": "Editor", "dedicatory": ""}
_ALL = (*_AUTHOR, *_PLACE, *_OTHER)
_COMMAND = re.compile(rf"\\(?P<name>{'|'.join(sorted({*_ALL, *_SUBJECT}, key=len, reverse=True))})(?![A-Za-z])\*?")

# A key that joins an author to a place: $^{1,2}$, \textsuperscript{1}, \inst{1}.
_KEY = re.compile(r"(?:(?<!\s)\s+)?(?:\$\s*\^\s*(?:\{(?P<a>[^{}$]*(?:\{\\?\w+\}[^{}$]*)?)\}|(?P<b>\\?\w+|\*))\s*\$|\\(?:textsuperscript|inst|IEEEauthorrefmark)\s*\{(?P<c>[^{}]*)\})")


@dataclass
class Author:
    name: str
    lines: list[str] = field(default_factory=list)  # where they work, in the document's own words
    mails: list[str] = field(default_factory=list)
    orcid: str = ""
    notes: list[str] = field(default_factory=list)  # for a footnote at the name
    keys: list[str] = field(default_factory=list)

    @property
    def detailed(self) -> bool:
        return bool(self.lines or self.mails or self.orcid)


# ── pieces of TeX ──


def _end(tex: str, at: int, pair: str = "{}") -> int:
    """Where the group that begins at `at` ends, or -1."""
    depth, braces, i = 0, 0, at
    while i < len(tex):
        c = tex[i]
        if c == "\\":
            i += 2
            continue
        if c == "%":
            i = tex.find("\n", i)
            if i < 0:
                return -1
            continue
        if pair != "{}" and c in "{}":
            braces += 1 if c == "{" else -1
        elif c == pair[0] and not braces:
            depth += 1
        elif c == pair[1] and not braces:
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return -1


def _split(tex: str, at: re.Pattern) -> list[str]:
    """`tex` in pieces, at what is not within braces."""
    out, begin, depth, i = [], 0, 0, 0
    while i < len(tex):
        if not depth and (m := at.match(tex, i)) and m.end() > i:
            out.append(tex[begin:i])
            begin = i = m.end()
            continue
        if tex[i] == "\\":
            i += 2
            continue
        depth += {"{": 1, "}": -1}.get(tex[i], 0)
        i += 1
    return [*out, tex[begin:]]


_AND = re.compile(r"\\(?:and|And|AND)(?![A-Za-z])")
_LINE = re.compile(r"\\\\\*?(?:\s*\[[^\]]*\])?|\\newline(?![A-Za-z])")
_NAMES = re.compile(r"\s*,?\s*(?:\band\b|\\&)\s+|\s*,\s*")
_COMMA = re.compile(r",")


def _clean(tex: str) -> str:
    """One line, without comments and what only spaces."""
    tex = re.sub(r"(?<!\\)%[^\n]*\n\s*", "", tex + "\n")
    tex = re.sub(r"\\(?:qquad|quad|hfill|hfil|centering|small|footnotesize|normalsize|large|itshape|upshape|par|noindent|relax)(?![A-Za-z])", " ", tex)
    return re.sub(r"(?<!\s)\s+(?=,)", "", re.sub(r"\s+", " ", tex)).strip().strip(",").strip()


_PARTS = re.compile(
    r"\\(?:institution|department|division|orgdiv|orgname|orgaddress|city|state|country|postcode|streetaddress|street|position|address|addressline)(?![A-Za-z])\s*(?:\[[^\]]*\]\s*)?(?=\{)"
)


def _place(tex: str) -> str:
    """The words of a place, which some classes want in parts: \\institution{…}\\city{…}, or city={…}."""
    if re.match(r"\s*\w+\s*=\s*\{", tex):
        got = []
        for part in _split(tex, _COMMA):
            if (m := re.match(r"\s*\w+\s*=\s*", part)) and (value := part[m.end() :].strip()):
                got.append(value[1:-1] if value[0] == "{" and _end(value, 0) == len(value) else value)
        return _clean(", ".join(got))
    while m := _PARTS.search(tex):
        end = _end(tex, m.end())
        if end < 0:
            break
        tex = f"{tex[: m.start()]}, {tex[m.end() + 1 : end - 1]}, {tex[end:]}"
    tex = " ".join(_split(tex, _LINE)) if re.search(r",\s*\\\\", tex) else ", ".join(x for x in (_clean(y) for y in _split(tex, _LINE)) if x)
    return _clean(re.sub(r"[\s,]+", lambda m: m[0][m[0].rfind(",", 0, m[0].rfind(",")) + 1 :] if "," in m[0] else m[0], tex))


def _keys(tex: str) -> list[str]:
    return [k for k in (re.sub(r"[\\${}\s]", "", x) for x in tex.split(",")) if k]


def _own_keys(tex: str) -> tuple[str, list[str]]:
    found = [k for m in _KEY.finditer(tex) for k in _keys(m["a"] or m["b"] or m["c"] or "")]
    return _KEY.sub("", tex), found


def _mails(tex: str) -> tuple[str, list[str]]:
    """The text without the addresses in it, and these."""
    got: list[str] = []

    def take(m: re.Match) -> str:
        got.append(m[1].replace("\\_", "_"))
        return " "

    tex = re.sub(rf"\\href\s*\{{mailto:({_MAIL.pattern})\}}\s*\{{(?:[^{{}}]|\{{[^{{}}]*\}})*\}}", take, tex)
    tex = re.sub(rf"\\(?:email|Email|texttt|url|nolinkurl|mbox)\s*\{{\s*({_MAIL.pattern})\s*\}}", take, tex)
    tex = re.sub(rf"(?<![\w{{:])({_MAIL.pattern})", take, tex)
    if got:
        tex = re.sub(r"\(\s*\)|\b[Ee]-?mails?\s*:?\s*$|\b[Ee]-?mails?\s*:\s*(?=[,;]|\s*$)", "", tex.strip())
    return tex, list(dict.fromkeys(got))


def _sentence(tex: str) -> bool:
    """A note, rather than a line of an address."""
    return bool(re.search(r"\b(?:is|are|was|were|should|contributed|supported)\b", tex))


# ── reading ──


def _commands(tex: str, names: set[str]) -> list[tuple[int, int, str, str, list[str]]]:
    """(from, to, name, option, arguments) of the commands for the authors, none of them within another."""
    out, at = [], 0
    while m := _COMMAND.search(tex, at):
        at = m.end()
        line = tex[tex.rfind("\n", 0, m.start()) + 1 : m.start()]
        if m["name"] not in names or re.search(r"(?<!\\)%", line):
            continue
        if m["name"] == "thanks" and line.strip():  # of the title, or of an author; by itself it is AMS-LaTeX's
            continue
        end, option, args = m.end(), "", []
        many = {"SetAuthorBlock": 2}.get(m["name"], 0 if m["name"] == "noaffiliation" else 1)
        while len(args) < many:
            begin = _SPACE.match(tex, end).end()
            if tex[begin : begin + 1] == "[" and not args and not option and (stop := _end(tex, begin, "[]")) > 0:
                option, end = tex[begin + 1 : stop - 1], stop
            elif tex[begin : begin + 1] == "{" and (stop := _end(tex, begin)) > 0:
                args.append(tex[begin + 1 : stop - 1])
                end = stop
            else:
                break
        if len(args) == many:
            out.append((m.start(), end, m["name"], option, args))
            at = end
    return out


def _with_notes(name: str) -> tuple[str, list[str]]:
    """The name, without the footnotes at it."""
    notes: list[str] = []
    while m := re.search(r"\\(?:thanks|footnote)\s*(?=\{)", name):
        end = _end(name, m.end())
        if end < 0:
            break
        notes.append(_clean(name[m.end() + 1 : end - 1]))
        name = name[: m.start()] + name[end:]
    return name, notes


def _block(tex: str, known: dict[str, str], ieee: bool) -> list[Author]:
    r"""What is within one \author{…}. Places that it defines by a number go into `known`."""
    people: list[Author] = []
    tex = re.sub(r"\\IEEEmembership\s*\{[^{}]*\}", "", tex)
    for chunk in _split(tex, _AND):
        if "\\Name" in chunk:  # JMLR
            here = [Author(_clean(m[1])) for m in re.finditer(r"\\Name\s*\{((?:[^{}]|\{[^{}]*\})*)\}", chunk)]
            rest = re.sub(r"\\Name\s*\{(?:[^{}]|\{[^{}]*\})*\}", "", chunk)
            mails = re.findall(r"\\Email\s*\{([^{}]*)\}", rest)
            for a, mail in zip(here, mails):  # noqa: B905
                a.mails.append(mail.strip().replace("\\_", "_"))
            where = _place(re.sub(r"\\Email\s*\{[^{}]*\}|\\addr(?![A-Za-z])|\\nametag\s*\{[^{}]*\}", "", rest))
            for a in here:
                a.lines += [where] if where else []
            people += here
            continue
        blocks = re.search(r"\\IEEEauthorblockN\s*(?=\{)", chunk)
        if blocks and (end := _end(chunk, blocks.end())) > 0:
            names, rest = chunk[blocks.end() + 1 : end - 1], chunk[end:]
            lines = []
            while (m := re.search(r"\\IEEEauthorblockA\s*(?=\{)", rest)) and (end := _end(rest, m.end())) > 0:
                lines += _split(re.sub(r"\\textit\s*\{([^{}]*)\}", r"\1", rest[m.end() + 1 : end - 1]), _LINE)
                rest = rest[end:]
        else:
            names, *lines = _split(chunk, _LINE)
        names, notes = _with_notes(names)
        several = ieee or bool(_KEY.search(names))
        mine: list[Author] = []
        for one in _split(names, _NAMES) if several else [names]:
            one, keys = _own_keys(one)
            one = _clean(one).strip("~, ")
            if one:
                mine.append(Author(one, keys=keys))
            elif mine:  # the number behind a comma
                mine[-1].keys += keys
        if not mine:
            continue
        mine[0].notes += notes
        for line in lines:
            keyed = [m for m in _KEY.finditer(line)]
            if keyed and not line[: keyed[0].start()].strip():
                for i, m in enumerate(keyed):  # places that say whose they are
                    words = line[m.end() : keyed[i + 1].start() if i + 1 < len(keyed) else len(line)]
                    for k in _keys(m["a"] or m["b"] or m["c"] or ""):
                        known[k] = words
                continue
            line, mails = _mails(line)
            orcid = _ORCID.search(line)
            where = "" if orcid else _clean(line)
            for a in mine:
                a.mails += mails
                a.orcid = orcid[0] if orcid else a.orcid
                a.lines += [where] if where else []
        people += mine
    return people


def _several_places(tex: str) -> dict[str, str]:
    r"""\institute{… \and …}: the places by their numbers, which are counted, or written before them."""
    out: dict[str, str] = {}
    for n, part in enumerate(_split(tex, _AND), 1):
        keyed = [m for m in _KEY.finditer(part)]
        if not keyed:
            out[str(n)] = part
        for i, m in enumerate(keyed):
            for k in _keys(m["a"] or m["b"] or m["c"] or ""):
                out[k] = part[m.end() : keyed[i + 1].start() if i + 1 < len(keyed) else len(part)]
    return out


def _put(a: Author, place: str) -> None:
    if "ORCID" in place and (m := _ORCID.search(place)):
        a.orcid = m[0]
        return
    place, mails = _mails(place)
    a.mails += [m for m in mails if m not in a.mails]
    if (words := _place(place)) and words not in a.lines:
        a.lines.append(words)


def class_of(tex: str) -> str:
    m = re.search(r"^[^%\n]*\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", tex, re.M)
    return m[1].strip() if m else ""


def read(tex: str, but: tuple[str, ...] = (), kind: str | None = None) -> tuple[list[Author], list[tuple[int, int]], list[str]]:
    """The authors, which parts of the text said so, and what else is said of the document. `but`: commands to leave alone.
    `kind` is the class that the commands were written for, if the text has another by now."""
    names = {n for n in (*_ALL, *_SUBJECT) if n not in but and not re.search(rf"\\(?:re|provide)?(?:new)?command\*?\s*\{{?\s*\\{n}(?![A-Za-z])|\\def\s*\\{n}(?![A-Za-z])", tex)}
    kind = class_of(tex) if kind is None else kind
    begin = re.search(r"^[^%\n]*\\begin\s*\{document\}", tex, re.M)
    body = re.compile(r"^[^%\n]*\\(?:section|chapter|part)(?![A-Za-z])", re.M).search(tex, begin.end() if begin else 0)
    found = _commands(tex[: body.start() if body else len(tex)], names)
    if not any(n in _AUTHOR for _, _, n, _, _ in found):
        return [], [], []
    group = kind.startswith("revtex") or kind == "achemso"  # there a place is that of all authors since the last one
    people: list[Author] = []
    known: dict[str, str] = {}  # places by their numbers
    notes: dict[str, str] = {}
    waiting: list[Author] = []
    spans, about, to_all = [], [], ""
    for start, end, name, option, args in found:
        text = args[0] if args else ""
        used = True
        if name == "author":
            new = _block(text, known, kind == "IEEEtran")
            if _ORCID.search(option):
                for a in new:
                    a.orcid = _ORCID.search(option)[0]
            elif option and len(new) == 1 and kind != "mnras" and re.fullmatch(r"[\w$\\*,{}\s]+", option):
                new[0].keys += _keys(option)
            for a in new:
                while m := re.search(r"\\corref\s*\{([^{}]*)\}|\\(?:orcidID|orcidlink)\s*\{([^{}]*)\}", a.name):
                    a.keys += [f"cor:{k}" for k in _keys(m[1] or "")]
                    a.orcid = m[2] or a.orcid
                    a.name = (a.name[: m.start()] + a.name[m.end() :]).strip()
            waiting = [] if waiting and any(x.lines for x in waiting) else waiting
            people += new
            waiting += new
        elif name == "authorsnames":
            each = [_keys(k.strip("{} ")) for k in _split(option, _COMMA)] if option else []
            new = [Author(_clean(n)) for n in _split(text, _COMMA) if n.strip()]
            for a, k in zip(new, each):  # noqa: B905
                a.keys = k
            people += new
        elif name == "SetAuthorBlock":
            who = re.sub(r"\\CorrespondingAuthor(?:\s*\{[^{}]*\})?", "", text)
            a = Author(_clean(_with_notes(who)[0]))
            place, a.mails = _mails(args[1])
            a.lines = [x for x in [_place(place)] if x]
            people.append(a)
        elif name in _PLACE:
            if option and re.fullmatch(r"[\w$\\*\s]+", option) and name != "altaffiliation":
                known.update({k: text for k in _keys(option)})
            else:
                for a in (waiting if group and name != "altaffiliation" else people[-1:]) or people[-1:]:
                    _put(a, text)
        elif name == "noaffiliation":
            waiting = []
        elif name == "authorsaffiliations":
            known.update({str(n): x.strip().strip("{}") for n, x in enumerate((y for y in _split(text, _COMMA) if y.strip()), 1)})
        elif name == "institute":
            many = _several_places(text)
            if any(set(a.keys) & set(many) for a in people):
                known.update(many)
            else:
                to_all = text
                if len(many) > 1:
                    to_all = "\\\\".join(many.values())
        elif name in ("email", "Email", "ead"):
            if people and option != "url":
                people[-1].mails.append(text.strip().replace("\\_", "_"))
            else:
                used = bool(people)
        elif name in ("orcid", "ORCID"):
            used = bool(people and _ORCID.search(text))
            if used:
                people[-1].orcid = _ORCID.search(text)[0]
        elif name in ("homepage", "urladdr"):
            used = bool(people)
            if used:
                people[-1].lines.append(f"\\url{{{text.strip()}}}")
        elif name == "cortext":
            notes.update({f"cor:{k}": _clean(text) for k in _keys(option) or [""]})
        elif name == "corresp":
            notes.update({k: _clean(text) for k in _keys(option) or [""]})
        elif name == "thanks":
            used = bool(people)
            if used:
                people[-1].notes.append(_clean(text))
        elif name == "authornote":
            used = bool(people)
            if used:
                people[-1 if kind == "acmart" else 0].notes.append(_clean(text))
        else:
            word = _SUBJECT[name]
            if name == "subjclass" and option:
                word = f"{option.strip()} {word}"
            about.append(f"\\textbf{{{word}:}} {_clean(text)}" if word else f"\\emph{{{_clean(text)}}}")
        if used:
            spans.append((start, end))
    if items := re.search(r"\\begin\{affiliations\}(.*?)\\end\{affiliations\}", tex, re.S):  # Nature
        places = [x for x in re.split(r"\\item(?![A-Za-z])", items[1])[1:] if x.strip()]
        if any(set(a.keys) & {str(n + 1) for n in range(len(places))} for a in people):
            known.update({str(n): x for n, x in enumerate(places, 1)})
            spans.append(items.span())
    for a in people:
        left = []
        for k in a.keys:
            if k in known:
                _put(a, known[k])
            elif k in notes:
                a.notes.append(notes[k])
            elif not k.startswith("cor:"):
                left.append(k)
        if to_all:
            _put(a, to_all)
        if left:  # nothing says what it means
            signs = ",".join(f"$\\{k}$" if re.fullmatch(r"[A-Za-z]{2,}", k) else k for k in left)
            a.name += f"\\textsuperscript{{{signs}}}"
    if "" in notes and people:
        people[0].notes.append(notes[""])
    return people, sorted(spans), about


# ── writing ──

_SPECIAL = re.compile(r"\\(?:Name|IEEEauthorblockN|IEEEmembership|corref|orcidID|orcidlink|AND|And)(?![A-Za-z])")


def _shown(mail: str) -> str:
    return re.sub(r"(?<!\\)([_&%#$])", r"\\\1", mail)


def _one(a: Author, linked: bool) -> str:
    lines = [a.name + "".join(f"\\thanks{{{n}}}" for n in a.notes), *a.lines]
    for mail in dict.fromkeys(a.mails):
        shown = f"\\texttt{{{_shown(mail)}}}"
        lines.append(f"\\href{{mailto:{mail}}}{{{shown}}}" if linked and _MAIL.fullmatch(mail) else shown)
    if a.orcid:
        lines.append(f"\\href{{https://orcid.org/{a.orcid}}}{{ORCID {a.orcid}}}" if linked else f"ORCID {a.orcid}")
    return " \\\\ ".join(lines)


def replace(tex: str, spans: list[tuple[int, int]], new: str) -> str:
    """`new` where the first of `spans` was, and none of the others."""
    out, at = "", 0
    for i, (start, end) in enumerate(spans):
        while end < len(tex) and tex[end] in " \t":
            end += 1
        if i and tex[end : end + 1] == "\n" and not tex[tex.rfind("\n", 0, start) + 1 : start].strip():  # nothing else is in that line
            end += 1
        out += tex[at:start] + ("" if i else new)
        at = end
    return out + tex[at:]


def in_one(people: list[Author], linked: bool = False) -> str:
    return "\\author{" + " \\and ".join(_one(a, linked) for a in people) + "}"


def plain(tex: str, linked: bool = True) -> tuple[str, list[str]]:
    """The document with its authors in LaTeX's plain form, and what else was said of it, a paragraph each."""
    people, spans, about = read(tex)
    own = [tex[a:b] for a, b in spans]
    if not people or not (about or any(not re.match(r"\\author(?![A-Za-z])", x) or _KEY.search(x) or _SPECIAL.search(x) for x in own)):
        return tex, []  # they are in it already
    return replace(tex, spans, in_one(people, linked)), about


def _places(lines: list[str]) -> list[str]:
    """One place in several lines, or several places: each of those has a comma, as in Department of Physics, Lisbon."""
    return lines if len(lines) < 2 or all("," in x for x in lines) else [", ".join(lines)]


def commands(people: list[Author], fmt: str) -> str:
    """The authors as AMS-LaTeX or REVTeX wants them."""
    out = []
    for a in people:
        where, mail = ("address", "email") if fmt == "amslatex" else ("affiliation", "email")
        out.append(f"\\author{{{a.name}{''.join(f'{chr(92)}thanks{{{n}}}' for n in a.notes) if fmt == 'revtex' else ''}}}")
        places = [*_places(a.lines), *([f"ORCID {a.orcid}"] if a.orcid else [])]
        mails = [f"\\{mail}{{{_shown(m)}}}" for m in dict.fromkeys(a.mails)]
        put = [f"\\{where}{{{x}}}" for x in places]
        out += [*put, *mails] if fmt == "amslatex" else [*mails, *put]
        if fmt == "amslatex":
            out += [f"\\thanks{{{n}}}" for n in a.notes]
    return "\n".join(out)
