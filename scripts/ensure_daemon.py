#!/usr/bin/env python3
"""Garantit que build/bin/elementum.exe est le daemon Elementum PATCHE, pullé de la CI.

Le daemon n'est PAS compilé en local (toolchain cgo/libtorrent -> CI, job
daemon-windows de .github/workflows/build-packages.yml, qui tourne sur les tags
v* et en workflow_dispatch) : on télécharge l'artefact `elementum-windows-x64`
du dernier run CI en succès, et on vérifie que le binaire contient bien les routes
ajoutées par nos patches (extraites automatiquement de patches/elementum/*.patch).

Si les patches locaux sont plus récents que l'artefact (routes manquantes) :
  - sans --sync : erreur explicite (voir le message)
  - avec --sync : déclenche `gh workflow run build-packages.yml` sur la branche
    courante (doit être pushée), attend la fin du run, et pull SON artefact.

Usage :
    py -3.12 scripts/ensure_daemon.py                 # pull si absent/stale
    py -3.12 scripts/ensure_daemon.py --force         # re-pull même si OK
    py -3.12 scripts/ensure_daemon.py --sync            # dispatch CI sur la branche courante si stale
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCH_DIR = ROOT / "patches" / "elementum"
OUTPUT_DEFAULT = ROOT / "build" / "bin" / "elementum.exe"
WORKFLOW = "build-packages.yml"
ARTIFACT = "elementum-windows-x64"
POLL_INTERVAL_S = 30
POLL_TIMEOUT_S = 45 * 60  # le workflow complet prend ~20 min


def run(cmd, capture=True):
    print(f"+ {' '.join(str(c) for c in cmd)}", flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=ROOT, check=True, text=True,
                          capture_output=capture)


def git(*args):
    return run(["git", *args]).stdout.strip()


def repo_slug() -> str:
    url = git("remote", "get-url", "origin")
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    if not m:
        raise RuntimeError(f"remote origin non GitHub: {url}")
    return m.group(1)


def patch_markers() -> list[str]:
    """Routes HTTP ajoutées par nos patches (ex: group.GET("/movies/discover", ...) -> "movies/discover")."""
    markers = set()
    for p in sorted(PATCH_DIR.glob("*.patch")):
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r'group\.(?:GET|POST|PUT|DELETE)\("([^"]+)"', text):
            markers.add(m.group(1).lstrip("/"))
    if not markers:
        raise RuntimeError(f"aucune route trouvée dans {PATCH_DIR}/*.patch")
    return sorted(markers)


def missing_markers(binary: Path, markers: list[str]) -> list[str]:
    data = binary.read_bytes()
    return [m for m in markers if m.encode() not in data]


def patches_digest() -> str:
    """sha256 des patches ordonnés — même calcul que la CI (python3 sorted(glob)),
    embarqué dans le binaire via patch 0008 (//go:embed build_digest.txt)."""
    h = hashlib.sha256()
    for p in sorted(PATCH_DIR.glob("*.patch")):
        h.update(p.read_bytes())
    return h.hexdigest()


def write_buildinfo_module(digest: str) -> None:
    """Écrit pitare/_buildinfo.py (gitignoré, embarqué par PyInstaller) : digest attendu,
    comparé au /api/build_info du daemon déjà lancé (voir daemon/manager.py)."""
    path = ROOT / "pitare" / "_buildinfo.py"
    path.write_text(
        '"""Généré par scripts/ensure_daemon.py — ne pas éditer (gitignoré)."""\n\n'
        f"EXPECTED_PATCHES_DIGEST = {digest!r}\n",
        encoding="utf-8",
    )


def manifest_digest(output: Path) -> str | None:
    """patches_digest du manifest.json accompagnant l'artefact, ou None (artefact ancien)."""
    manifest_path = output.parent / "manifest.json"
    if not manifest_path.exists():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data.get("patches_digest") if isinstance(data, dict) else None


def gh(*args, capture=True):
    return run(["gh", "--repo", repo_slug(), *args], capture=capture)


def find_latest_success_run() -> dict | None:
    out = gh("run", "list", "--workflow", WORKFLOW, "--limit", "30",
             "--json", "databaseId,conclusion,headSha,headBranch,event,createdAt").stdout
    runs = json.loads(out)
    ok = [r for r in runs if r.get("conclusion") == "success"]
    if not ok:
        return None
    head = git("rev-parse", "HEAD")
    for r in ok:  # run correspondant exactement au HEAD courant, si existe
        if r.get("headSha") == head:
            return r
    for r in ok:  # sinon dernier succès de main
        if r.get("headBranch") == "main":
            return r
    return ok[0]


def download_artifact(run_id: int, dest: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="pitare-daemon-"))
    try:
        gh("run", "download", str(run_id), "--name", ARTIFACT, "--dir", tmp)
        exe = tmp / "elementum.exe"
        if not exe.exists():
            hits = list(tmp.rglob("elementum.exe"))
            if not hits:
                raise RuntimeError(f"elementum.exe introuvable dans l'artefact {ARTIFACT} du run {run_id}")
            exe = hits[0]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(exe, dest)
        # manifest.json publié à côté de l'exe par la CI (digest des patches embarqué)
        manifest = tmp / "manifest.json"
        if not manifest.exists():
            hits = list(tmp.rglob("manifest.json"))
            manifest = hits[0] if hits else None
        if manifest is not None:
            shutil.copy2(manifest, dest.parent / "manifest.json")
        return dest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def sync_run_from_current_branch() -> int:
    """Déclenche build-packages.yml sur la branche courante (doit être pushée) et attend le run."""
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        raise RuntimeError("HEAD détaché — checkout une branche avant --sync")
    remote_tip = git("ls-remote", "origin", f"refs/heads/{branch}").split()[0] if git("ls-remote", "origin", f"refs/heads/{branch}") else ""
    head = git("rev-parse", "HEAD")
    if remote_tip != head:
        raise RuntimeError(
            f"--sync exige que la branche soit pushée : origin/{branch} = {remote_tip or 'absente'}, HEAD = {head}\n"
            "  git push d'abord."
        )
    print(f"Dispatch du workflow {WORKFLOW} sur {branch} ({head[:12]})...", flush=True)
    gh("workflow", "run", WORKFLOW, "--ref", branch, capture=False)
    deadline = time.time() + POLL_TIMEOUT_S
    while time.time() < deadline:
        time.sleep(POLL_INTERVAL_S)
        out = gh("run", "list", "--workflow", WORKFLOW, "--limit", "5",
                 "--json", "databaseId,status,conclusion,headSha,headBranch").stdout
        for r in json.loads(out):
            if r.get("headSha") == head and r.get("headBranch") == branch:
                if r.get("status") == "completed":
                    if r.get("conclusion") != "success":
                        raise RuntimeError(f"run CI {r['databaseId']} en échec ({r['conclusion']}) — voir gh run view {r['databaseId']}")
                    return int(r["databaseId"])
        print("... run CI en cours, attente", flush=True)
    raise RuntimeError(f"timeout après {POLL_TIMEOUT_S}s à attendre le run CI dispatché")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output", type=Path, default=OUTPUT_DEFAULT)
    ap.add_argument("--force", action="store_true", help="re-pull même si le binaire présent est déjà OK")
    ap.add_argument("--sync", action="store_true",
                    help="si l'artefact est stale (patches plus récents), dispatcher la CI sur la branche courante et attendre")
    args = ap.parse_args()

    markers = patch_markers()
    print(f"routes attendues (patches/elementum/*.patch): {', '.join(markers)}", flush=True)

    expected = patches_digest()
    if args.output.exists() and not args.force:
        md = manifest_digest(args.output)
        # manifeste présent -> verdict sur le digest ; artefact ancien -> repli sur les routes
        missing = [] if md == expected else (missing_markers(args.output, markers) if md is None else [f"manifest digest {md} != local {expected}"])
        if not missing:
            write_buildinfo_module(expected)
            print(f"OK: {args.output} déjà présent et patché, réutilisé", flush=True)
            return 0
        print(f"binaire présent mais non à jour: {', '.join(missing)}", flush=True)

    run_info = find_latest_success_run()
    if not run_info:
        raise RuntimeError(f"aucun run {WORKFLOW} en succès trouvé — dispatcher le workflow manuellement")
    print(f"pull de l'artefact {ARTIFACT} du run {run_info['databaseId']} "
          f"(sha {str(run_info.get('headSha'))[:12]}, branche {run_info.get('headBranch')})", flush=True)
    download_artifact(int(run_info["databaseId"]), args.output)

    md = manifest_digest(args.output)
    missing = [] if md == expected else (missing_markers(args.output, markers) if md is None else [f"manifest digest {md} != local {expected}"])
    write_buildinfo_module(expected)
    if missing and args.sync:
        run_id = sync_run_from_current_branch()
        download_artifact(run_id, args.output)
        md = manifest_digest(args.output)
        missing = [] if md == expected else (missing_markers(args.output, markers) if md is None else [f"manifest digest {md} != local {expected}"])
    if missing:
        print(f"ERREUR: routes de patches ABSENTES du binaire pullé: {', '.join(missing)}\n"
              f"L'artefact CI est stale par rapport à patches/elementum/. Relance avec --sync "
              f"(branche pushée requise) ou builder un tag v*.", file=sys.stderr)
        return 1
    print(f"OK: {args.output} pullé de la CI et patché ({args.output.stat().st_size} octets)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
