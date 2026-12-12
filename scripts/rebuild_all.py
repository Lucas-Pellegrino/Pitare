#!/usr/bin/env python3
"""Rebuild complet de l'exe Windows + tous les checks, en UNE commande :

    py -3.12 scripts/rebuild_all.py [--shots] [--skip-tests] [--force-daemon] [--sync]

Etapes (chaque etape est PASS/FAIL, le script sort en 1 si une etape echoue) :
  1. kill des process pitare/pitare_dbg/elementum en cours
  2. daemon embarque : build/bin/elementum.exe present ET patche (routes
     movies/discover, shows/discover, search/torrents) ; sinon pull CI via
     scripts/ensure_daemon.py (--force-daemon = re-pull force, --sync = dispatch CI)
  3. build PyInstaller : py -m PyInstaller --clean --noconfirm pitare.spec
  4. zip pitare-windows-x64.zip
  5. smoke + check live : lance dist/pitare.exe, verifie qu'il tourne encore a
     12 s (pas de crash au lancement), puis attend HTTP 200 sur
     http://127.0.0.1:65220/api/movies/discover?with_genres=28&limit=1
     (daemon embarque bien embarque ET patche), puis tue les process
  6. tests : pytest en 6 groupes paralleles (un run full est tue par le watchdog)
  7. --shots : regenere docs/screenshots via scripts/capture_screenshots.py (offscreen)

Ne compile JAMAIS le daemon en local (voir scripts/ensure_daemon.py).
"""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "pitare.exe"
DAEMON_BIN = ROOT / "build" / "bin" / "elementum.exe"
DAEMON_ROUTES = (b"movies/discover", b"shows/discover", b"search/torrents")

DAEMON_CHECK_URL = "http://127.0.0.1:65220/api/movies/discover?with_genres=28&limit=1"
SMOKE_SECONDS = 12
LIVE_TIMEOUT_S = 40

# suite decoupee en 6 groupes (watchdog : un run full foreground est tue vers 65 %)
TEST_GROUPS = [
    ["tests/test_anime.py", "tests/test_app.py", "tests/test_burst.py", "tests/test_config.py",
     "tests/test_daemon_client.py", "tests/test_design_tokens.py"],
    ["tests/test_episode_dialog.py", "tests/test_episode_queries.py", "tests/test_i18n.py",
     "tests/test_library.py", "tests/test_player.py", "tests/test_player_ipc.py"],
    ["tests/test_player_vlc.py", "tests/test_providers_custom.py", "tests/test_resources.py",
     "tests/test_subtitles.py", "tests/test_ui_anime_detail.py", "tests/test_ui_anime_tab.py"],
    ["tests/test_ui_catalogue.py", "tests/test_ui_command_palette.py", "tests/test_ui_detail_library.py",
     "tests/test_ui_dialogs.py", "tests/test_ui_downloads_view.py", "tests/test_ui_filter_chips.py"],
    ["tests/test_ui_filter_layout.py", "tests/test_ui_hero_banner.py", "tests/test_ui_icons.py",
     "tests/test_ui_library_view.py", "tests/test_ui_media_detail.py", "tests/test_ui_mini_player.py"],
    ["tests/test_ui_queue_panel.py", "tests/test_ui_search_home.py", "tests/test_ui_search_local.py",
     "tests/test_ui_search_sections.py", "tests/test_ui_settings_view.py", "tests/test_ui_shortcuts.py",
     "tests/test_ui_splash.py", "tests/test_ui_subtitle_dialog.py", "tests/test_ui_tabs.py",
     "tests/test_ui_thumbnails.py", "tests/test_ui_toasts.py", "tests/test_workers.py"],
]

failures: list[str] = []


def step(name: str) -> None:
    print(f"\n=== {name} " + "=" * max(0, 60 - len(name)), flush=True)


def ok(name: str) -> None:
    print(f"PASS: {name}", flush=True)


def fail(name: str, detail: str = "") -> None:
    failures.append(name)
    print(f"FAIL: {name} {detail}", flush=True)


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, **kw)


def kill_app_processes() -> None:
    """Tue pitare/pitare_dbg/elementum (un exe/daemon en cours bloque le build)."""
    run(["powershell", "-NoProfile", "-Command",
         "Get-Process pitare,pitare_dbg,elementum -ErrorAction SilentlyContinue | "
         "Stop-Process -Force -ErrorAction SilentlyContinue"])
    time.sleep(1)


def check_daemon(force: bool, sync: bool) -> None:
    step("daemon embarque (build/bin/elementum.exe)")
    args = [sys.executable, "scripts/ensure_daemon.py", "--output", str(DAEMON_BIN)]
    if force:
        args.append("--force")
    if sync:
        args.append("--sync")
    need_pull = force or not DAEMON_BIN.exists()
    if not need_pull:
        blob = DAEMON_BIN.read_bytes()
        need_pull = any(route not in blob for route in DAEMON_ROUTES)
    if need_pull:
        print("pull du daemon CI (artefact elementum-windows-x64)...", flush=True)
        r = run(args)
        if r.returncode != 0:
            fail("daemon", "ensure_daemon.py a echoue")
            return
    blob = DAEMON_BIN.read_bytes()
    missing = [r.decode() for r in DAEMON_ROUTES if r not in blob]
    if missing:
        fail("daemon", f"routes manquantes dans le binaire: {missing}")
        return
    ok(f"daemon OK ({DAEMON_BIN.stat().st_size // (1024 * 1024)} Mo, routes patch presentes)")


def build_exe() -> None:
    step("build PyInstaller")
    r = run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "pitare.spec"])
    if r.returncode != 0 or not EXE.exists():
        fail("build", "PyInstaller a echoue ou dist/pitare.exe absent")
        return
    ok(f"build OK ({EXE.stat().st_size // (1024 * 1024)} Mo)")


def make_zip() -> None:
    step("zip pitare-windows-x64.zip")
    r = run(["powershell", "-NoProfile", "-Command",
             f"Compress-Archive -Path '{EXE}' -DestinationPath 'pitare-windows-x64.zip' -Force"])
    if r.returncode != 0 or not (ROOT / "pitare-windows-x64.zip").exists():
        fail("zip")
        return
    ok("zip OK")


def smoke_and_live() -> None:
    """Lance l'exe : smoke (tourne encore a SMOKE_SECONDS) + check live du daemon
    embarque (HTTP 200 sur /api/movies/discover, preuve que le patch 0003 est embarque)."""
    step(f"smoke + daemon live ({SMOKE_SECONDS}s puis GET /api/movies/discover)")
    kill_app_processes()
    proc = subprocess.Popen([str(EXE)], cwd=ROOT)
    try:
        time.sleep(SMOKE_SECONDS)
        if proc.poll() is not None:
            fail("smoke", f"l'exe est sorti avant {SMOKE_SECONDS}s (rc={proc.returncode})")
            return
        ok(f"smoke OK (l'exe tourne encore a {SMOKE_SECONDS}s)")
        deadline = time.monotonic() + LIVE_TIMEOUT_S
        status = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                fail("live", f"l'exe est sorti en cours de check (rc={proc.returncode})")
                return
            try:
                with urllib.request.urlopen(DAEMON_CHECK_URL, timeout=3) as resp:
                    status = resp.status
                    body = resp.read(200)
                if status == 200 and b'"items"' in body:
                    ok("daemon live OK (HTTP 200, /api/movies/discover repond avec des items)")
                    return
            except Exception:
                pass
            time.sleep(1)
        fail("live", f"pas de HTTP 200 sur {DAEMON_CHECK_URL} en {LIVE_TIMEOUT_S}s (dernier status={status})")
    finally:
        proc.kill()
        kill_app_processes()


def run_tests() -> None:
    step("tests (6 groupes paralleles)")
    env = dict(os.environ)
    env["QT_QPA_FONTDIR"] = "/c/Windows/Fonts"

    def one(group: list[str]) -> tuple[list[str], subprocess.CompletedProcess]:
        return group, run([sys.executable, "-m", "pytest", *group, "-q"], capture_output=True, text=True, env=env)

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(TEST_GROUPS)) as ex:
        results = list(ex.map(one, TEST_GROUPS))
    # Verdict sur le RESUME pytest, pas sur le returncode : un "QThread: Destroyed
    # while thread is still running" preexistant a la fermeture fait sortir pytest
    # avec un RC non nul meme quand tout est passe.
    import re
    import tempfile

    fail_log = Path(tempfile.gettempdir()) / "pitare_rebuild_test_fail.log"
    bad = 0
    for group, r in results:
        out = r.stdout or ""
        tail = out.strip().splitlines()
        summary = next((l for l in reversed(tail) if "passed" in l or "failed" in l or "error" in l), "?")
        m = re.search(r"(\d+) passed", out)
        has_failures = re.search(r"\b\d+ (failed|error)", out) is not None
        if m and not has_failures:
            print(f"  PASS {group[0]}... : {summary}", flush=True)
        else:
            bad += 1
            print(f"  FAIL {group[0]}... : {summary}", flush=True)
            with fail_log.open("a", encoding="utf-8") as f:
                f.write(f"\n===== {group[0]} (rc={r.returncode}) =====\n{out}\n{r.stderr}\n")
    if bad:
        fail("tests", f"{bad} groupe(s) en echec (voir {fail_log})")
    else:
        ok("tests OK (6/6 groupes)")


def run_shots() -> None:
    step("captures docs/screenshots (offscreen)")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_QPA_FONTDIR"] = "/c/Windows/Fonts"
    r = run([sys.executable, "scripts/capture_screenshots.py"], env=env)
    if r.returncode != 0:
        fail("shots", "capture_screenshots.py a echoue")
    else:
        ok("shots OK")


def main() -> int:
    args = sys.argv[1:]
    do_shots = "--shots" in args
    do_tests = "--skip-tests" not in args
    force = "--force-daemon" in args
    sync = "--sync" in args

    print(f"rebuild_all : python={sys.executable}", flush=True)
    kill_app_processes()
    ok("process pitare/elementum tues")
    check_daemon(force=force, sync=sync)
    if not failures:
        build_exe()
    if not failures:
        make_zip()
    if not failures:
        smoke_and_live()
    if do_tests and not failures:
        run_tests()
    if do_shots and not failures:
        run_shots()

    print("\n" + "=" * 60, flush=True)
    if failures:
        print(f"ECHEC — etapes en echec: {', '.join(failures)}", flush=True)
        return 1
    print("TOUT EST VERT : exe rebuildé, daemon embarqué vérifié en live, tests OK"
          + (", captures à jour" if do_shots else ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
