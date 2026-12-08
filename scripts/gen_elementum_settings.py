"""Genere pitare/daemon/elementum_default_settings.json depuis le settings.xml
officiel de plugin.video.elementum (memes regles de cast que config.castDefault
du daemon : enum/number -> int, slider -> int/float, bool -> bool, sinon string).

Usage :
    python3 scripts/gen_elementum_settings.py [--settings-xml PATH]
Par defaut, telecharge le settings.xml master de plugin.video.elementum.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "pitare" / "daemon" / "elementum_default_settings.json"
DEFAULT_XML_URL = (
    "https://raw.githubusercontent.com/elgatito/plugin.video.elementum/master/resources/settings.xml"
)


def cast_default(typ: str, opt: str, default: str):
    if typ in ("enum", "number"):
        try:
            return int(default)
        except ValueError:
            return 0
    if typ == "slider":
        try:
            f = float(default)
        except ValueError:
            return 0
        if opt == "float" and f > 0:
            return f
        if opt in ("int", "percent"):
            return int(f)
        return 0
    if typ == "bool":
        return default == "true"
    return default


def parse_settings_xml(xml_text: str) -> dict:
    settings = {}
    root = ET.fromstring(xml_text)
    for el in root.iter("setting"):
        sid = el.get("id")
        if not sid:
            continue
        typ = el.get("type", "")
        default = el.get("default")
        if default is None and typ == "action":
            continue
        settings[sid] = cast_default(typ, el.get("option", ""), default or "")
    return settings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--settings-xml", type=Path, default=None)
    args = parser.parse_args()
    if args.settings_xml:
        xml_text = args.settings_xml.read_text(encoding="utf-8")
    else:
        xml_text = urllib.request.urlopen(DEFAULT_XML_URL, timeout=30).read().decode("utf-8")
    settings = parse_settings_xml(xml_text)
    OUT.write_text(json.dumps(settings, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(settings)} settings par defaut ecrits dans {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
