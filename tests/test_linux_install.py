"""deploy/linux/install.sh and the Arch package: run for real into a temporary folder, never into the home of whoever runs the tests."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "deploy" / "linux" / "install.sh"
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="installs on Linux")


def run(home, *args, **env):
    clean = {k: v for k, v in os.environ.items() if k not in ("DESTDIR", "PYTHONPATH")}
    return subprocess.run([str(SCRIPT), *args], capture_output=True, text=True, timeout=60, env={**clean, "HOME": str(home), **env})


def files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def test_install_run_update_and_uninstall(tmp_path):
    assert run(tmp_path).returncode == 0
    local = tmp_path / ".local"
    outside = [f for f in files(local) if not f.startswith("share/scrappy-es/")]
    assert outside == ["bin/scrappy", "share/applications/scrappy.desktop", "share/icons/hicolor/256x256/apps/scrappy.png"]
    wanted = sorted(str(p.relative_to(REPO)) for p in (REPO / "scrappy").rglob("*.py"))
    assert files(local / "share/scrappy-es") == sorted(wanted + ["icon.png"])
    desktop = (local / "share/applications/scrappy.desktop").read_text()
    assert f"Exec={local}/bin/scrappy\n" in desktop and "@" not in desktop

    trap = tmp_path / "elsewhere"                                 # a folder with a module of the same name
    (trap / "scrappy").mkdir(parents=True)
    (trap / "scrappy" / "__init__.py").write_text("raise SystemExit('the wrong scrappy')")
    help_text = subprocess.run([str(local / "bin/scrappy"), "--help"], cwd=trap, capture_output=True, text=True, timeout=60,
                               env={**os.environ, "SCRAPPY_PYTHON": sys.executable})
    assert help_text.returncode == 0 and "--demo" in help_text.stdout, help_text.stderr

    (local / "share/scrappy-es/scrappy/removed_module.py").write_text("")
    data = local / "share" / "scrappy" / "config.json"            # the user's own folder is another one
    data.parent.mkdir()
    data.write_text("{}")
    assert run(tmp_path).returncode == 0
    assert not (local / "share/scrappy-es/scrappy/removed_module.py").exists()
    assert run(tmp_path, "--uninstall").returncode == 0
    assert files(local) == ["share/scrappy/config.json"]


def test_a_package_build_writes_only_below_destdir(tmp_path):
    home, dest = tmp_path / "home", tmp_path / "pkg"
    home.mkdir()
    assert run(home, "--prefix", "/usr", DESTDIR=str(dest)).returncode == 0
    assert files(home) == [] and (dest / "usr/bin/scrappy").stat().st_mode & 0o777 == 0o755
    assert "/usr/share/scrappy-es" in (dest / "usr/bin/scrappy").read_text() and str(dest) not in (dest / "usr/bin/scrappy").read_text()


@pytest.mark.parametrize("args", [["--prefix"], ["--prefix", "relative"], ["--prefix", "/a b"], ["--prefix", "/a|b"], ["--what"]])
def test_bad_options_change_nothing(tmp_path, args):
    assert run(tmp_path, *args).returncode == 2 and files(tmp_path) == []


@pytest.mark.parametrize("name", ["bin/scrappy", "share/scrappy-es/notes.txt"])
@pytest.mark.parametrize("action", [[], ["--uninstall"]])
def test_files_of_another_program_are_left_alone(tmp_path, name, action):
    other = tmp_path / ".local" / name
    other.parent.mkdir(parents=True)
    other.write_text("something else")
    assert run(tmp_path, *action).returncode == 1
    assert files(tmp_path) == [f".local/{name}"] and other.read_text() == "something else"


def test_the_arch_package_uses_the_installer_and_the_changelog_version():
    body = (REPO / "packaging/arch/PKGBUILD").read_text()
    version = re.search(r"^## \[(\d[\d.]*)\]", (REPO / "CHANGELOG.md").read_text(), re.M)[1]
    assert f"pkgver={version}\n" in body and "deploy/linux/install.sh" in body
    if shutil.which("bash"):
        assert subprocess.run(["bash", "-n", str(REPO / "packaging/arch/PKGBUILD")], timeout=30).returncode == 0
