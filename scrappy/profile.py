"""Where things are on this machine: Batocera, or EmulationStation on an ordinary Linux desktop.

A profile holds the facts that differ between the two: the ROM folder, the program's own folder, the ``es_systems.cfg`` files, and the
places outside the ROM folder where EmulationStation may keep a game list. File names, picture sizes, tags and the reload address are
the same on both and stay where they are (``media.py``, ``images.py``, ``controller.py``).

``detect_profile()`` is called once, by ``app.main``. Everything below it (``load_config``, ``Controller``) uses Batocera's values unless
it is given others, so tests and tools do not depend on the machine they run on.
"""
from __future__ import annotations

import glob
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import DEFAULTS
from .roms import DEFAULT_ES_CONFIGS

log = logging.getLogger(__name__)

BATOCERA_MARKER = "/userdata/system"                  # exists on every Batocera, and nowhere else
ROM_FOLDERS = ("ROMs", "RetroPie/roms", "roms")       # in the home folder; the first one that exists is used


@dataclass(frozen=True)
class Profile:
    name: str
    roms_root: str
    data_dir: str
    es_configs: tuple = ()                            # es_systems.cfg files, all of them are merged
    gamelist_dirs: tuple = ()                         # folders with <system>/gamelist.xml, read by ES when the ROM folder has none

    @property
    def es_may_be_closed(self) -> bool:
        """On a desktop Scrappy is often used without EmulationStation. On a Batocera ES is always there, so silence is a fault."""
        return self.name == "linux"

    @property
    def defaults(self) -> dict:
        """The settings whose default depends on the machine, for ``load_config(defaults=...)``."""
        return {"roms_root": self.roms_root, "data_dir": self.data_dir}

    def other_gamelist(self, system: str) -> Optional[Path]:
        """The game list ES keeps for `system` outside the ROM folder, if there is one."""
        for folder in self.gamelist_dirs:
            path = Path(folder) / system / "gamelist.xml"
            if path.is_file():
                return path
        return None


def batocera_profile() -> Profile:
    return Profile("batocera", DEFAULTS["roms_root"], DEFAULTS["data_dir"], tuple(DEFAULT_ES_CONFIGS))


def _xdg(env, name: str, home: Path, fallback: str) -> Path:
    """An XDG base folder. The specification says that a relative value must be ignored."""
    value = env.get(name) or ""
    return Path(value) if os.path.isabs(value) else home / fallback


def linux_profile(env=None, home=None, system_root="/") -> Profile:
    env = os.environ if env is None else env
    home = Path(home) if home is not None else Path.home()
    config = _xdg(env, "XDG_CONFIG_HOME", home, ".config") / "emulationstation"
    data = _xdg(env, "XDG_DATA_HOME", home, ".local/share")
    old = home / ".emulationstation"
    folders = [Path(system_root) / "usr/share/emulationstation", Path(system_root) / "etc/emulationstation", old, config]
    configs = [path for folder in folders for path in sorted(glob.glob(os.path.join(glob.escape(str(folder)), "es_systems*.cfg")))]
    roms = next((home / name for name in ROM_FOLDERS if (home / name).is_dir()), home / ROM_FOLDERS[0])
    return Profile("linux", str(roms), str(data / "scrappy"), tuple(configs),
                   (str(data / "emulationstation" / "gamelists"), str(old / "gamelists")))


def detect_profile(env=None, platform=None, marker=BATOCERA_MARKER) -> Profile:
    """``SCRAPPY_PROFILE`` (batocera or linux) if set, else Linux when this is a Linux machine that is not a Batocera."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    wanted = (env.get("SCRAPPY_PROFILE") or "").strip().lower()
    if wanted and wanted not in ("batocera", "linux"):
        log.warning("SCRAPPY_PROFILE=%s is not batocera or linux, so it is ignored", wanted)
        wanted = ""
    if not wanted:
        wanted = "linux" if platform.startswith("linux") and not os.path.isdir(marker) else "batocera"
    return linux_profile(env) if wanted == "linux" else batocera_profile()
