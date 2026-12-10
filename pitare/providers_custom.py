"""Définitions de providers personnalisées au format standard Burst JSON.

Le daemon Elementum lit tous les *.json du dossier <work_dir>/providers
(merge par clé, voir vendor/elementum/providers/burst/definitions.go) :
un fichier perso y ajoute/écrase des définitions de providers, appliqué au
prochain démarrage du daemon.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import default_config_dir

# fichiers gérés par le daemon lui-même : jamais proposés comme "perso"
RESERVED_FILES = {"settings.json", "cookies.json", "providers.default.json"}
REFERENCE_FILE = "providers.default.json"  # ensemble embarqué, copiable comme modèle
REPLACEMENT_FILE = "providers.json"  # remplace tout l'ensemble embarqué


def custom_providers_dir() -> Path:
    """Dossier ProvidersDir() du daemon lancé par Pitare (work_dir = config/daemon)."""
    return default_config_dir() / "daemon" / "providers"


def validate_definition_file(path: Path) -> tuple[list[str], str | None]:
    """Valide un fichier de définitions Burst. Retourne (ids, erreur)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], f"JSON invalide : {exc}"
    if not isinstance(data, dict) or not data:
        return [], 'le fichier doit être un objet JSON {"id_provider": {...}} non vide'
    ids = []
    for pid, definition in data.items():
        if not isinstance(definition, dict):
            return [], f"définition de « {pid} » invalide (objet attendu)"
        if not str(definition.get("base_url") or "").strip():
            return [], f"définition de « {pid} » sans base_url"
        ids.append(str(pid))
    return ids, None


def install_definition_file(src: Path, dest_dir: Path) -> Path:
    """Copie un fichier de définitions dans le dossier providers du daemon.

    Nom unique si le fichier existe déjà. Lève ValueError si nom réservé ou contenu invalide.
    """
    src = Path(src)
    if src.name in RESERVED_FILES:
        raise ValueError(f"« {src.name} » est un nom réservé au daemon")
    _ids, err = validate_definition_file(src)
    if err is not None:
        raise ValueError(err)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest.exists():
        stem, i = src.stem, 2
        while (dest_dir / f"{stem}-{i}.json").exists():
            i += 1
        dest = dest_dir / f"{stem}-{i}.json"
    shutil.copyfile(src, dest)
    return dest


def list_custom_files(dest_dir: Path | None = None) -> list[Path]:
    """Fichiers .json perso du dossier providers (réservés exclus), triés par nom."""
    dest_dir = Path(dest_dir) if dest_dir else custom_providers_dir()
    if not dest_dir.is_dir():
        return []
    return sorted(
        (p for p in dest_dir.glob("*.json") if p.name not in RESERVED_FILES),
        key=lambda p: p.name,
    )


def remove_custom_file(dest_dir: Path, name: str) -> bool:
    """Supprime un fichier perso. Refuse toute sortie du dossier (path traversal)."""
    dest_dir = Path(dest_dir)
    if Path(name).name != name or name in RESERVED_FILES:
        return False
    target = dest_dir / name
    if not target.is_file():
        return False
    target.unlink()
    return True
