"""Telecharge le binaire Elementum pour une plateforme, pour embarquer dans un paquet.

Usage : python scripts/fetch_elementum.py --platform-key linux_arm64 --dest build/bin
Cles possibles : linux_arm64, linux_amd64, windows_amd64.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pitare.updater import PLATFORM_DIRS, download_release


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform-key", required=True, choices=sorted(PLATFORM_DIRS))
    parser.add_argument("--dest", required=True, type=Path)
    args = parser.parse_args()
    path, tag = download_release(args.platform_key, args.dest)
    print(f"Elementum {tag} installe dans {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
