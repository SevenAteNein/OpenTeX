"""Does a built app ask for anything Windows 7 lacks? `python check.py dist/OpenTeX`

Reads what each program and library wants from Windows. It is no substitute for a try on a real one."""

import re
import sys
from pathlib import Path

import pefile

# Functions that came with Windows 8 or later and that compilers and libraries like to use
NEWER = set(
    """GetSystemTimePreciseAsFileTime CreateFile2 WaitOnAddress WakeByAddressSingle WakeByAddressAll PrefetchVirtualMemory
    GetCurrentThreadStackLimits SetThreadDescription GetThreadDescription GetDpiForWindow GetDpiForSystem GetDpiForMonitor
    GetSystemMetricsForDpi SystemParametersInfoForDpi AdjustWindowRectExForDpi GetOverlappedResultEx CopyFile2 MapViewOfFile3
    VirtualAlloc2 GetTempPath2W PathCchCanonicalizeEx PathCchCombineEx PathCchSkipRoot DiscardVirtualMemory ProcessPrng
    GetProcessMitigationPolicy SetProcessMitigationPolicy CreateDXGIFactory2 RoInitialize RoGetActivationFactory
    WindowsCreateString""".split()
)
LIBRARIES = re.compile(r"^(combase|shcore|bcryptprimitives|dcomp|d3d12)\.dll$|^api-ms-win-(?!crt-|core-)", re.I)
APART = re.compile(r"^(ucrtbase|api-ms-win-.*)\.dll$", re.I)  # Microsoft's own, made for Windows 7, too

wrong, count = [], 0
for f in sorted(Path(sys.argv[1]).rglob("*")):
    if f.suffix.lower() not in (".exe", ".dll", ".pyd") or APART.match(f.name):
        continue
    pe, count = pefile.PE(str(f), fast_load=True), count + 1
    head = pe.OPTIONAL_HEADER
    if (head.MajorSubsystemVersion, head.MinorSubsystemVersion) > (6, 1):
        wrong.append(f"{f.name}: made for Windows {head.MajorSubsystemVersion}.{head.MinorSubsystemVersion}")
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    for d in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        names = {i.name.decode() for i in d.imports if i.name} & NEWER
        if names or LIBRARIES.match(d.dll.decode()):
            wrong.append(f"{f.name}: {d.dll.decode()} {' '.join(sorted(names))}")
print(f"{count} files looked at")
sys.exit("\n".join(wrong) if wrong else 0)
