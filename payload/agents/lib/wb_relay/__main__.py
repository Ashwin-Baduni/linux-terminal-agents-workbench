"""The relay's command line, as agent-pair runs it (`agent-pair --help`), or as `python3 -m wb_relay`."""
import sys

from .cli import main

if __name__ == '__main__':
    sys.exit(main())
