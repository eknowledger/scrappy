"""Batocera or a Linux desktop: which folders are used, and that the choice never surprises a Batocera."""
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scrappy import profile as profile_mod
from scrappy.config import DEFAULTS, load_config
from scrappy.controller import Controller
from scrappy.profile import batocera_profile, detect_profile, linux_profile
from scrappy.saver import SaveError, SaveRequest

ES = '<?xml version="1.0"?><systemList><system><name>{}</name><extension>{}</extension></system></systemList>'


def test_a_batocera_is_recognised_by_its_system_folder(tmp_path):
    found = detect_profile(env={}, platform="linux", marker=str(tmp_path))
    assert found == batocera_profile() and found.name == "batocera"
    assert found.defaults == {k: DEFAULTS[k] for k in ("roms_root", "data_dir")}
    assert found.other_gamelist("snes") is None


def test_another_linux_gets_the_desktop_profile_and_other_systems_keep_the_old_values(tmp_path):
    missing = str(tmp_path / "missing")
    assert detect_profile(env={}, platform="linux", marker=missing).name == "linux"
    assert detect_profile(env={}, platform="darwin", marker=missing).name == "batocera"


def test_the_environment_can_choose_and_a_typo_is_ignored(tmp_path):
    marker = str(tmp_path)
    assert detect_profile(env={"SCRAPPY_PROFILE": "Linux"}, platform="linux", marker=marker).name == "linux"
    assert detect_profile(env={"SCRAPPY_PROFILE": "batocera"}, platform="linux", marker=marker + "/no").name == "batocera"
    assert detect_profile(env={"SCRAPPY_PROFILE": "windows"}, platform="linux", marker=marker).name == "batocera"


def test_linux_folders_follow_the_xdg_variables(tmp_path):
    plain = linux_profile(env={"XDG_DATA_HOME": "relative/is/ignored"}, home=tmp_path)
    assert plain.data_dir == str(tmp_path / ".local/share/scrappy") and plain.roms_root == str(tmp_path / "ROMs")
    moved = linux_profile(env={"XDG_DATA_HOME": str(tmp_path / "d")}, home=tmp_path)
    assert moved.data_dir == str(tmp_path / "d" / "scrappy")
    assert moved.gamelist_dirs[0] == str(tmp_path / "d" / "emulationstation" / "gamelists")


@pytest.mark.parametrize("existing, used", [(["roms"], "roms"), (["RetroPie/roms", "roms"], "RetroPie/roms"), (["roms", "ROMs"], "ROMs")])
def test_the_first_known_rom_folder_that_exists_is_used(tmp_path, existing, used):
    for name in existing:
        (tmp_path / name).mkdir(parents=True)
    if (tmp_path / "ROMs").exists() and "ROMs" not in existing:
        pytest.skip("this file system ignores case")
    assert linux_profile(env={}, home=tmp_path).roms_root == str(tmp_path / used)


def test_every_es_systems_file_is_merged(tmp_path):
    home, root = tmp_path / "home [x]", tmp_path / "root"            # brackets must not be read as a pattern
    files = [root / "usr/share/emulationstation/es_systems.cfg", root / "usr/share/emulationstation/es_systems_ports.cfg",
             root / "etc/emulationstation/es_systems.cfg", home / ".emulationstation/es_systems.cfg",
             home / ".config/emulationstation/es_systems_wii.cfg"]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(ES.format("snes", ".sfc"))
    (home / ".config/emulationstation/es_settings.cfg").write_text("<x/>")
    assert linux_profile(env={}, home=home, system_root=root).es_configs == tuple(map(str, files))


def test_emulationstation_may_be_closed_on_a_desktop_only(tmp_path):
    assert linux_profile(env={}, home=tmp_path).es_may_be_closed is True
    assert batocera_profile().es_may_be_closed is False


def test_the_settings_use_the_profile_and_the_file_still_wins(tmp_path):
    prof = linux_profile(env={}, home=tmp_path)
    cfg = load_config(defaults=prof.defaults)
    assert cfg["roms_root"] == prof.roms_root and cfg.path == Path(prof.data_dir) / "config.json"
    assert cfg["search_timeout"] == DEFAULTS["search_timeout"]
    cfg.path.parent.mkdir(parents=True)
    cfg.path.write_text('{"roms_root": "/mnt/games", "data_dir": "relative"}')
    cfg = load_config(defaults=prof.defaults)
    assert cfg["roms_root"] == "/mnt/games" and cfg["data_dir"] == prof.data_dir and prof.data_dir in cfg.warnings[0]


@pytest.fixture
def desktop(tmp_path):
    """A home folder as EmulationStation leaves it: one system whose list is outside the ROM folder."""
    snes = tmp_path / "ROMs" / "snes"
    snes.mkdir(parents=True)
    (snes / "Game.sfc").write_text("x")
    conf = tmp_path / ".config" / "emulationstation"
    conf.mkdir(parents=True)
    (conf / "es_systems.cfg").write_text(ES.format("snes", ".sfc"))
    other = tmp_path / ".local/share/emulationstation/gamelists/snes/gamelist.xml"
    other.parent.mkdir(parents=True)
    other.write_text("<gameList><game><path>./Game.sfc</path><name>Kept</name></game></gameList>")
    prof = linux_profile(env={}, home=tmp_path)
    calls = []
    ctl = Controller(load_config(defaults=prof.defaults), es_configs=prof.es_configs, other_gamelist=prof.other_gamelist,
                     es_running=lambda: True, es_reload=lambda: calls.append(1) or True, sleep=lambda s: None)
    return ctl, snes, other, calls


def request(snes):
    return SaveRequest(system_dir=snes, rom_path="./Game.sfc", fields={"name": "New"})


def test_a_list_outside_the_rom_folder_is_never_hidden_by_a_new_one(desktop):
    ctl, snes, other, calls = desktop
    row, = ctl.rows("snes")
    assert row.rom_path == "./Game.sfc" and str(other) in row.problem
    with pytest.raises(SaveError, match="does not edit"):
        ctl.save(request(snes))
    assert not (snes / "gamelist.xml").exists() and calls == []


def test_a_list_in_the_rom_folder_is_used_as_on_a_batocera(desktop):
    ctl, snes, other, calls = desktop
    other.rename(snes / "gamelist.xml")
    row, = ctl.rows("snes")
    assert row.problem == "" and row.title == "Kept"
    assert ctl.save(request(snes)).es_reloaded and "<name>New</name>" in (snes / "gamelist.xml").read_text()


def test_the_window_starts_with_the_detected_profile(tmp_path, monkeypatch):
    """app.main hands the profile's folders to the settings and to the controller."""
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from scrappy import app, controller
    seen = {}

    class Stop(Exception):
        pass

    def fake(cfg, es_configs=None, other_gamelist=None, es_may_be_closed=False):
        seen.update(cfg=cfg, es=es_configs, other=other_gamelist, closed=es_may_be_closed)
        raise Stop

    prof = linux_profile(env={}, home=tmp_path)
    monkeypatch.setattr(profile_mod, "detect_profile", lambda: prof)
    monkeypatch.setattr(controller, "Controller", fake)
    monkeypatch.setattr("scrappy.ui.widgets.show_message", lambda *a, **k: None)
    monkeypatch.setattr("PyQt5.QtWidgets.QApplication", MagicMock())     # a second real one in this process crashes Qt
    monkeypatch.setattr(app, "app_icon", lambda: None)
    monkeypatch.setattr(app, "install_excepthooks", lambda: None)
    monkeypatch.setattr(app, "setup_logging", lambda *a: None)
    assert app.main([]) == 1
    assert seen["cfg"]["data_dir"] == prof.data_dir and seen["es"] == prof.es_configs and seen["other"] == prof.other_gamelist
    assert seen["closed"] is True
