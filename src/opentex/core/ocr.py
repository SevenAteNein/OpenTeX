"""The text of scanned pages: recognized on this computer, by Tesseract.

PyMuPDF has it built in. Where that is missing, as in the Nix package for Linux, the program `tesseract` does it, and Poppler
makes the pictures. What a language needs to be recognized is a file of Tesseract's own, fetched once, unless it came with OpenTeX."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from importlib.resources import files
from pathlib import Path

from . import web
from .compiler import program, tool_env
from .i18n import tr
from .paths import config_dir

SOURCE = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/{}.traineddata"  # Apache 2.0
LANGUAGES = {  # code: how those who speak it call it, size, SHA-256
    "ara": ("العربية", 1432056, "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729"),
    "bul": ("Български", 1675212, "aebc9b0fcc8cfaf8a9f38a02bb7b85052bd850744696a2c11cf0081820e5b21e"),
    "cat": ("Català", 1146012, "250db73cd5b380d2798581295dc12f20d0828cdb335a65d833d12dfdbf57117d"),
    "ces": ("Čeština", 3795684, "934bcaf97ef3348413263331131c9fa7f55f30db333c711929c124fb635f7e1b"),
    "chi_sim": ("简体中文", 2469156, "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730"),
    "chi_tra": ("繁體中文", 2366642, "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b"),
    "cym": ("Cymraeg", 2208919, "7f6ee3374749645a7c92dfe773f5c3d6492194d371712ecfd775edc53c363fb4"),
    "dan": ("Dansk", 2580059, "acb1fd074487a31d1294fcdfd7d7c673467ffd8aeacb2ccd61ebcbf04eb4e2fa"),
    "deu": ("Deutsch", 1525436, "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d"),
    "ell": ("Ελληνικά", 1419514, "4fba8a0b461038d51f1c20d043d4f2ac38c4e778f1b90830847f7bd8fa3ba726"),
    "eng": ("English", 4113088, "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    "est": ("Eesti", 4458101, "515d4a773682b286369511e83fe412bcff16a92a886f99c761c1d760a7e30456"),
    "eus": ("Euskara", 5175921, "40e7418296c355d9fd9ca843d115c51e740089e576e887443e61704823cd6624"),
    "fin": ("Suomi", 7865732, "61a04cd62b507c3d9ae0e1cda399e6715ebf49dea9df47897c8acdcd3bd3e13c"),
    "fra": ("Français", 1130365, "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"),
    "frk": ("Deutsch (Fraktur)", 6423052, "7cd1b541e9d3884b9546a7d292c4f349cdb45ff646b4b43166dfc5099a8ad1a1"),
    "gle": ("Gaeilge", 1181824, "2fe9ba6119aac7e2a20d6cfb69ed91afe9520f41bc7e3a903f84280f2663858d"),
    "glg": ("Galego", 2554555, "7947619c5544d86849f563bd737ad90dbea9f5319fbd838c4747a7a1cd40b260"),
    "grc": ("Ἑλληνική (ancient Greek)", 2246328, "57b735557eeb67503803cf9f99786dd0b62417931352601952a0b1a23b6c4759"),
    "heb": ("עברית", 961404, "11f9e43ab227f786352a50f75c94c2e9906f1baba86d93276da19da7ce0904db"),
    "hin": ("हिन्दी", 1122751, "4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825"),
    "hrv": ("Hrvatski", 4103348, "9e515d9832ce259dbab550b1cc6b998f8b929faf2edacaaca981b05adb130571"),
    "hun": ("Magyar", 5296273, "35067e7cfe102dcdc953f9a758fdfaa6296b17a1ee6d874ee780fa306430b9fb"),
    "isl": ("Íslenska", 2278973, "5ec828c363f3f0062c3caf08216677cf5f3c0c981b05fab445123a16b98f10a9"),
    "ita": ("Italiano", 2701314, "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827"),
    "jpn": ("日本語", 2471260, "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d"),
    "kor": ("한국어", 1677415, "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2"),
    "lat": ("Latina", 3187463, "3859d8ba60404f4b79830622625bbc76fb4ee2808eac1ad360ffa77f0a533328"),
    "lav": ("Latviešu", 2717247, "7d9eaf22254b381f18b806cd6cb647862a397a7221adbce3e22cc421793a8847"),
    "lit": ("Lietuvių", 3154896, "1e383df5b055583bc01cb5764ecdf74c540753f2cb3f8205e7105361da4bc989"),
    "nld": ("Nederlands", 6050296, "ced0e5e046a84c908a6aa7accbef9a232c4a5d9a8276691b81c6ee64d02963f6"),
    "nor": ("Norsk", 3610079, "0451eb4f8049ae78196806bf878a389a2f40f1386fe038568cf4441226ba6ef2"),
    "pol": ("Polski", 4765518, "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2"),
    "por": ("Português", 1982756, "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb"),
    "ron": ("Română", 2376323, "9adfde6b51ba4b97efd10ea37c3070fd3fc2bad7815e81f5c3c198cd96216cc9"),
    "rus": ("Русский", 3861738, "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225"),
    "slk": ("Slovenčina", 4427661, "fbcc400a9c74c6a13d922fcb1211b655d1b165387b675ed75cd2dbd756b974a5"),
    "slv": ("Slovenščina", 3003829, "b937632c17ce5fdf20535d25feec044da10a0c4c8234f4302d5606fd671cf60d"),
    "spa": ("Español", 2294433, "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464"),
    "srp": ("Српски", 2149931, "aa41ae3d9cc705e60d398ab38a5c3cc8b772c0d420c7d4f0859beb13d0e321b6"),
    "swe": ("Svenska", 4167034, "f7304988d41f833efebcc2d529df54b1903ecebbc3da1faabd19a0fddd4fe586"),
    "tur": ("Türkçe", 4550554, "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7"),
    "ukr": ("Українська", 3825102, "d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b"),
    "vie": ("Tiếng Việt", 531275, "79df64caf7bcfb2a27df5042ecb6121e196eada34da774956995747636d5bfa1"),
}
OF_LOCALE = {"ar": "ara", "bg": "bul", "ca": "cat", "cs": "ces", "zh": "chi_sim", "cy": "cym", "da": "dan", "de": "deu", "el": "ell", "en": "eng", "et": "est", "eu": "eus", "fi": "fin", "fr": "fra", "ga": "gle", "gl": "glg", "he": "heb", "hi": "hin", "hr": "hrv", "hu": "hun", "is": "isl", "it": "ita", "ja": "jpn", "ko": "kor", "la": "lat", "lv": "lav", "lt": "lit", "nl": "nld", "no": "nor", "nb": "nor", "pl": "pol", "pt": "por", "ro": "ron", "ru": "rus", "sk": "slk", "sl": "slv", "es": "spa", "sr": "srp", "sv": "swe", "tr": "tur", "uk": "ukr", "vi": "vie"}
DPI = 300
MOST = 40_000_000  # dots of a page's picture


class OcrError(Exception):
    pass


def engine() -> str:
    """What can do it here: "pymupdf", "tesseract", or nothing"""
    try:
        import pymupdf

        if hasattr(pymupdf.Pixmap, "pdfocr_tobytes"):
            return "pymupdf"
    except ImportError:
        pass
    return "tesseract" if program("tesseract") and program("pdftoppm") and program("pdfunite") else ""


def _folders() -> list[Path]:
    given = os.environ.get("OPENTEX_TESSDATA")
    return [*([Path(given)] if given else []), Path(str(files("opentex"))) / "data" / "ocr", config_dir() / "ocr"]


def _of(language: str) -> Path | None:
    return next((f for d in _folders() if (f := d / f"{language}.traineddata").is_file()), None)


def missing(languages: list[str]) -> int:
    """How many bytes have to be fetched first"""
    return sum(LANGUAGES[x][1] for x in languages if x in LANGUAGES and _of(x) is None)


def fetch(language: str, seen=lambda share: None) -> Path:
    """The file for this language. It counts only if it is exactly the one we know."""
    if there := _of(language):
        return there
    _name, size, digest = LANGUAGES[language]
    to = config_dir() / "ocr" / f"{language}.traineddata"
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_suffix(f".{os.getpid()}.part")
    found = hashlib.sha256()
    try:
        with web.fetch(SOURCE.format(language)) as r, part.open("wb") as out:
            have = 0
            while data := r.read(1 << 16):
                have += len(data)
                if have > size:
                    break
                found.update(data)
                out.write(data)
                seen(have / size)
        if found.hexdigest() != digest:
            raise OcrError(tr("What was downloaded for {language} is not what it should be. Try it again later.", language=LANGUAGES[language][0]))
        os.replace(part, to)
    except OSError as e:
        raise OcrError(tr("What is needed to recognize {language} could not be downloaded: {error}", language=LANGUAGES[language][0], error=getattr(e, "reason", None) or e)) from None
    finally:
        part.unlink(missing_ok=True)
    return to


def _command() -> list[str]:
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "opentex"]


def recognize(pdf: Path, pages: list[int], languages: list[str], work: Path, seen=lambda what, share: None) -> Path:
    """A copy of `pdf` in which these pages (from 0) have text. `seen` may raise, to stop it. Other processes do the work: a page
    takes seconds, and the window would stand still meanwhile."""
    languages = [x for x in dict.fromkeys(languages) if x in LANGUAGES] or ["eng"]
    how = engine()
    if not how:
        raise OcrError(tr("Nothing that recognizes text is installed here: neither PyMuPDF nor Tesseract."))
    data = work / "tessdata"
    data.mkdir(exist_ok=True)
    for x in languages:
        name = LANGUAGES[x][0]
        seen(tr("Fetching what is needed for {language}…", language=name), 0.0)
        source = fetch(x, lambda share, name=name: seen(tr("Fetching what is needed for {language}…", language=name), 0.05 * share))
        shutil.copyfile(source, data / source.name)
    out = work / "recognized"
    out.mkdir(exist_ok=True)
    many = max(1, min(4, (os.cpu_count() or 2) // 2, len(pages)))
    env = {**(tool_env() or os.environ), "OMP_THREAD_LIMIT": "1", "TESSDATA_PREFIX": str(data)}
    if not getattr(sys, "frozen", False):
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys([str(Path(str(files("opentex"))).parent), *filter(None, sys.path)]))  # Nix has its packages only there
    kwargs = {"creationflags": 0x08004000} if sys.platform == "win32" else {}  # no window, and not before everything else
    logs = [(out / f"said-{n}").open("wb") for n in range(many)]
    jobs = [
        subprocess.Popen([*_command(), "recognize", str(pdf), str(out), "--pages", ",".join(map(str, pages[n::many])), "--languages", "+".join(languages), "--data", str(data)],
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=logs[n], **kwargs)
        for n in range(many)
    ]  # fmt: skip
    began = last = time.monotonic()
    count = -1
    try:
        while any(j.poll() is None for j in jobs):
            done = len(list(out.glob("page-*.pdf")))
            if done != count:
                count, last = done, time.monotonic()
            elif time.monotonic() - last > 240:
                raise OcrError(tr("Recognizing the text took too long and was stopped."))
            left = (time.monotonic() - began) / done * (len(pages) - done) if done else 0
            more = "  " + tr("About {minutes} min left", minutes=round(left / 60)) if left > 90 else ""
            seen(tr("Recognizing the text of page {n} of {total}…", n=min(done + 1, len(pages)), total=len(pages)) + more, 0.05 + 0.95 * done / len(pages))
            time.sleep(0.1)
    finally:
        for j in jobs:
            if j.poll() is None:
                j.kill()
            j.wait()
        for f in logs:
            f.close()
    made = {int(p.stem[5:]): p for p in out.glob("page-*.pdf")}
    if len(made) < len(pages):
        said = b"".join(p.read_bytes() for p in out.glob("said-*")).decode("utf-8", "replace").strip()
        raise OcrError(tr("The text could not be recognized: {error}", error=said.split("\n")[-1][:300] or "?"))
    return _joined(pdf, made, work / "recognized.pdf", how)


def _joined(pdf: Path, made: dict[int, Path], to: Path, how: str) -> Path:
    if how == "pymupdf":
        import pymupdf

        with pymupdf.open(pdf) as old, pymupdf.open() as new:
            for n in range(len(old)):
                if n in made:
                    with pymupdf.open(made[n]) as page:
                        new.insert_pdf(page)
                else:
                    new.insert_pdf(old, from_page=n, to_page=n)
            new.save(to)
        return to
    parts = []
    folder = to.parent / "parts"
    folder.mkdir(exist_ok=True)
    subprocess.run([program("pdfseparate"), str(pdf), str(folder / "%d.pdf")], env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    for p in sorted(folder.glob("*.pdf"), key=lambda p: int(p.stem)):
        parts.append(str(made.get(int(p.stem) - 1, p)))
    subprocess.run([program("pdfunite"), *parts, str(to)], env=tool_env(), stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    if not to.is_file():
        raise OcrError(tr("The text could not be recognized: {error}", error="pdfunite"))
    return to


# ───────────────────────────── in the other processes ─────────────────────────────


def _sense(text: str) -> tuple[int, float]:
    """How many words this has, and which share of them is made like one: a page that lies on its side, or on its head, gives others"""
    words = re.findall(r"\S{3,}", text)
    good = [w for w in words if re.fullmatch(r"[^\w\s]*(?:[A-ZÀ-Þ]?[a-zß-ÿ]+|[A-ZÀ-Þ]+|\w*[^\W\d_\u0000-\u024f]{2,}\w*)(?:-[^\W\d_]+)*[^\w\s]*", w)]
    return len(words), len(good) / max(1, len(words))


def _stripes(page) -> float:
    """Which way the lines of text run, without reading them: much more than 1 if from left to right, much less if from top to bottom"""
    import pymupdf

    px = page.get_pixmap(dpi=60, colorspace=pymupdf.csGRAY, alpha=False)
    wide, high, data = px.width, px.height, bytes(px.samples)
    if px.stride != wide:
        data = b"".join(data[y * px.stride : y * px.stride + wide] for y in range(high))
    x0, x1, y0, y1 = wide // 12, wide - wide // 12, high // 12, high - high // 12  # without the edges of the paper
    rows = [255 - sum(data[y * wide + x0 : y * wide + x1]) / (x1 - x0) for y in range(y0, y1)]
    columns = [255 - sum(data[y0 * wide + x : y1 * wide : wide]) / (y1 - y0) for x in range(x0, x1)]

    def empty(v: list[float]) -> float:
        """How much of it is white between the first letter and the last one, apart from wide gaps such as between paragraphs"""
        paper = sorted(v)[len(v) // 20]
        full = [n for n, a in enumerate(v) if a > paper + 2.5]
        gaps = [b - a - 1 for a, b in zip(full, full[1:]) if 0 < b - a - 1 < 14]  # noqa: B905 - Python 3.8
        return sum(gaps) / max(1, len(full))

    change = lambda v: sum(abs(a - b) for a, b in zip(v, v[1:])) / max(1, len(v))  # noqa: E731, B905 - Python 3.8
    return (change(rows) / max(0.01, change(columns))) ** 0.5 * (empty(rows) + 0.1) / (empty(columns) + 0.1)


def work_on(pdf: Path, out: Path, pages: list[int], languages: str, data: Path) -> None:
    """Writes out/page-<n>.pdf for each: the page's picture with its text behind it"""
    way = _by_pymupdf if engine() == "pymupdf" else _by_program
    way(pdf, out, pages, languages, data)


def _by_pymupdf(pdf: Path, out: Path, pages: list[int], languages: str, data: Path) -> None:
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(pdf) as doc:
        for n in pages:
            page = doc[n]
            dpi = min(DPI, int((MOST / max(1, page.rect.width * page.rect.height) * 72 * 72) ** 0.5))
            upright = page.rotation

            def read(turn: int, dpi: int, page=page, upright=upright) -> tuple[bytes, tuple[int, float]]:
                page.set_rotation((upright + turn) % 360)
                made = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False).pdfocr_tobytes(language=languages, tessdata=str(data))  # of a gray one it says nothing
                with pymupdf.open("pdf", made) as it:
                    return made, _sense(it[0].get_text())

            turn = 0
            if _stripes(page) < 0.9:  # the lines run from top to bottom
                turn = max((0, 90, 270), key=lambda t: (lambda its: its[0] * its[1] ** 2)(read(t, 130)[1]))
            made, (many, share) = read(turn, dpi)
            if many > 6 and share < 0.85 and read(turn + 180, 130)[1][1] > share + 0.1:  # on its head
                made, _ = read(turn + 180, dpi)
            part = out / f"part-{n}"
            part.write_bytes(made)
            part.replace(out / f"page-{n}.pdf")


def _by_program(pdf: Path, out: Path, pages: list[int], languages: str, data: Path) -> None:
    for n in pages:
        stem = out / f"part-{n}"
        run = lambda *args: subprocess.run(list(map(str, args)), stdin=subprocess.DEVNULL, capture_output=True, timeout=200)  # noqa: E731
        run(program("pdftoppm"), "-r", DPI, "-gray", "-png", "-singlefile", "-f", n + 1, "-l", n + 1, pdf, stem)
        done = run(program("tesseract"), f"{stem}.png", stem, "-l", languages, "--tessdata-dir", data, "--dpi", DPI, "pdf")
        with contextlib.suppress(OSError):
            Path(f"{stem}.png").unlink()
        if not Path(f"{stem}.pdf").is_file():
            print(done.stderr.decode("utf-8", "replace"), file=sys.stderr)
            return
        Path(f"{stem}.pdf").replace(out / f"page-{n}.pdf")


__all__ = ["LANGUAGES", "OF_LOCALE", "OcrError", "engine", "fetch", "missing", "recognize", "work_on"]
