"""Allow running ForgeRoute via `python -m forgeroute`."""

import sys

from forgeroute.cli import main

if __name__ == "__main__":
    sys.exit(main())
