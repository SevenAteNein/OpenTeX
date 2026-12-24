# OpenTeX for Windows 7 and 8

The usual app needs Windows 10: neither Qt 6 nor any Python after 3.8 runs on an older one. This folder makes the same
source run on the last versions that do, Python 3.8 and Qt 5.15 (PySide2):

- `PySide6/` passes PySide2 off as PySide6 and evens out the differences OpenTeX meets.
- `sitecustomize.py` adds what Python's standard library learned after 3.8.
- `requirements.txt` holds the last version of everything for Python 3.8.
- `check.py` looks through the built app for anything Windows 7 lacks.

CI runs the tests with it and builds the app in 64 and 32 bits, on a current Windows, since there is no Windows 7 to be
had there. **It has not been tried on a real Windows 7 yet.**

What to know:

- Windows 7 needs Service Pack 1 and [the Universal C Runtime (KB2999226)](https://support.microsoft.com/kb/2999226).
- The 64-bit version carries TinyTeX. TinyTeX has no 32-bit programs, so the 32-bit version needs a TeX of your own.
- Co-working works within a local network, not from anywhere: iroh is not made for Python 3.8.
- Neither Python 3.8 nor Qt 5.15.2 gets security fixes any more, and nor does Windows 7. OpenTeX only goes online for
  what you ask of it, but on a computer with internet access a current system is the better home.

Windows XP is out of reach. Its last Python is 3.4 and its last Qt 5.6; OpenTeX would have to be written anew for them.

To try it elsewhere, with Python 3.8:

```bash
python3.8 -m pip install -r packaging/legacy/requirements.txt
PYTHONPATH=src:packaging/legacy python3.8 -m opentex
```
