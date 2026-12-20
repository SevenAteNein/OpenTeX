"""PyInstaller entry point: `OpenTeX [path]` opens the app, subcommands work too."""

import sys

from opentex.cli import main

if __name__ == "__main__":
    sys.exit(main())
