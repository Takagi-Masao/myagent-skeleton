"""python -m myagent.gui  ==  python -m myagent gui"""
from __future__ import annotations

import sys

from ..cli import main

if __name__ == "__main__":
    sys.exit(main(["gui", *sys.argv[1:]]))
