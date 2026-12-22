import os

import pytest

from scrappy.gamelist import Gamelist
from scrappy.roms import asset_status, rom_extensions, scan_roms

ES_CFG = """<?xml version="1.0"?>
<systemList>
  <system><name>switch</name><extension>.nsp .NSP .xci</extension></system>
  <system><name>windows</name><extension>.wine .pc</extension></system>
</systemList>
"""


def test_rom_extensions(tmp_path):
    cfg = tmp_path / "es_systems.cfg"
    cfg.write_text(ES_CFG)
    assert rom_extensions("switch", [str(cfg)]) == {".nsp", ".xci"}
    assert rom_extensions("windows", [str(cfg)]) == {".wine", ".pc"}
    assert rom_extensions("nope", [str(cfg)]) == set()


def test_rom_extensions_merges_configs_and_skips_bad_ones(tmp_path):
    base = tmp_path / "es_systems.cfg"
    base.write_text(ES_CFG)
    extra = tmp_path / "es_systems_custom.cfg"
    extra.write_text("<systemList><system><name>switch</name><extension>.nsz</extension></system></systemList>")
    broken = tmp_path / "broken.cfg"
    broken.write_text("<systemList><oops>")
    cfgs = [str(base), str(broken), str(tmp_path / "missing.cfg"), str(extra)]
    assert rom_extensions("switch", cfgs) == {".nsp", ".xci", ".nsz"}


def test_scan_roms(tmp_path):
    (tmp_path / "A.nsp").write_text("x")
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "ignored.nsp").write_text("x")
    (tmp_path / "Sub").mkdir()
    (tmp_path / "Sub" / "B.nsp").write_text("x")
    (tmp_path / "Folder.wine").mkdir()
    (tmp_path / "Folder.wine" / "inside.nsp").write_text("x")
    (tmp_path / ".hidden.nsp").write_text("x")
    (tmp_path / "deep" / "deeper").mkdir(parents=True)
    (tmp_path / "deep" / "deeper" / "C.nsp").write_text("x")
    got = scan_roms(tmp_path, {".nsp", ".wine"}, max_depth=2)
    assert got == ["./A.nsp", "./Folder.wine", "./Sub/B.nsp"]
    assert "./deep/deeper/C.nsp" in scan_roms(tmp_path, {".nsp", ".wine"})      # default depth 3 reaches it


def test_scan_roms_is_sorted_case_insensitively_and_skips_hidden_dirs(tmp_path):
    for name in ("b.nsp", "C.nsp", "a.nsp", "notes.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / ".Trash").mkdir()
    (tmp_path / ".Trash" / "gone.nsp").write_text("x")
    assert scan_roms(tmp_path, {".nsp"}) == ["./a.nsp", "./b.nsp", "./C.nsp"]


def test_scan_roms_matches_extensions_case_insensitively(tmp_path):
    (tmp_path / "Upper.NSP").write_text("x")
    assert scan_roms(tmp_path, {".nsp"}) == ["./Upper.NSP"]


def test_scan_roms_missing_dir_is_empty(tmp_path):
    assert scan_roms(tmp_path / "nope", {".nsp"}) == []


def test_scan_roms_follows_symlinked_dirs(tmp_path):
    share = tmp_path / "share"
    (share / "Game One").mkdir(parents=True)
    (share / "Game One" / "one.nsp").write_text("x")
    system = tmp_path / "switch"
    system.mkdir()
    (system / "switch").symlink_to(share, target_is_directory=True)   # like /userdata/roms/switch/switch
    assert scan_roms(system, {".nsp"}) == ["./switch/Game One/one.nsp"]


def test_scan_roms_survives_symlink_cycles(tmp_path):
    system = tmp_path / "switch"
    (system / "Sub").mkdir(parents=True)
    (system / "Sub" / "B.nsp").write_text("x")
    (system / "Sub" / "loop").symlink_to(system, target_is_directory=True)   # points at an ancestor
    (system / "self").symlink_to(system / "self", target_is_directory=True)  # points at itself
    assert scan_roms(system, {".nsp"}, max_depth=10) == ["./Sub/B.nsp"]


def test_scan_roms_skips_broken_symlinks(tmp_path):
    (tmp_path / "ok.nsp").write_text("x")
    (tmp_path / "dangling.nsp").symlink_to(tmp_path / "missing.nsp")
    assert scan_roms(tmp_path, {".nsp"}) == ["./ok.nsp"]


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions as non-root")
def test_scan_roms_ignores_unreadable_dirs(tmp_path):
    (tmp_path / "A.nsp").write_text("x")
    locked = tmp_path / "Locked"
    locked.mkdir()
    (locked / "B.nsp").write_text("x")
    locked.chmod(0)
    try:
        assert scan_roms(tmp_path, {".nsp"}) == ["./A.nsp"]
    finally:
        locked.chmod(0o755)


def test_asset_status(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "A-image.jpg").write_bytes(b"jpg")
    xml = tmp_path / "gamelist.xml"
    xml.write_text(
        '<?xml version="1.0"?><gameList><game><path>./A.nsp</path><desc>d</desc>'
        "<image>./images/A-image.jpg</image><marquee>./images/A-marquee.png</marquee></game></gameList>"
    )
    st = asset_status(tmp_path, Gamelist(xml), "./A.nsp")
    assert st["desc"] is True and st["image"] is True
    assert st["marquee"] is False          # tag present but file missing
    assert st["thumbnail"] is False and st["video"] is False
    assert st["complete"] is False
    none = asset_status(tmp_path, Gamelist(xml), "./B.nsp")
    assert not any(none[k] for k in ("desc", "image", "thumbnail", "marquee", "video"))


def test_asset_status_complete_when_everything_present(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "videos").mkdir()
    for rel in ("images/A-image.jpg", "images/A-thumb.png", "images/A-marquee.png", "videos/A-video.mp4"):
        (tmp_path / rel).write_bytes(b"x")
    xml = tmp_path / "gamelist.xml"
    xml.write_text(
        '<?xml version="1.0"?><gameList><game><path>./A.nsp</path><desc>d</desc>'
        "<image>./images/A-image.jpg</image><thumbnail>./images/A-thumb.png</thumbnail>"
        "<marquee>./images/A-marquee.png</marquee><video>./videos/A-video.mp4</video></game></gameList>"
    )
    st = asset_status(tmp_path, Gamelist(xml), "./A.nsp")
    assert st == {"desc": True, "image": True, "thumbnail": True, "marquee": True, "video": True, "complete": True}


def test_asset_status_blank_values_and_directories_do_not_count(tmp_path):
    (tmp_path / "images" / "A-image.jpg").mkdir(parents=True)     # a directory is not an image file
    xml = tmp_path / "gamelist.xml"
    xml.write_text(
        '<?xml version="1.0"?><gameList><game><path>./A.nsp</path><desc>  </desc>'
        "<image>./images/A-image.jpg</image><video/></game></gameList>"
    )
    st = asset_status(tmp_path, Gamelist(xml), "./A.nsp")
    assert st["desc"] is False and st["image"] is False and st["video"] is False


def test_asset_status_zero_byte_media_counts_as_missing(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "A-image.jpg").write_bytes(b"")              # left behind by a failed write
    (tmp_path / "images" / "A-thumb.png").write_bytes(b"x")
    xml = tmp_path / "gamelist.xml"
    xml.write_text(
        '<?xml version="1.0"?><gameList><game><path>./A.nsp</path><desc>d</desc>'
        "<image>./images/A-image.jpg</image><thumbnail>./images/A-thumb.png</thumbnail></game></gameList>"
    )
    st = asset_status(tmp_path, Gamelist(xml), "./A.nsp")
    assert st["image"] is False and st["thumbnail"] is True


def test_scan_roms_lists_a_game_on_several_discs_once(tmp_path):
    """EmulationStation hides the files an .m3u, .cue or .gdi names; without that each disc and each track would look like a game."""
    discs = tmp_path / "Long Game"
    discs.mkdir()
    (tmp_path / "Long Game.m3u").write_text("# discs\nLong Game\\Disc 1.cue\nLong Game/Disc 2.cue\nLong Game/gone.cue\n")
    for n in (1, 2):
        (discs / f"Disc {n}.cue").write_text(f'FILE "Disc {n} (Track 1).bin" BINARY\n  TRACK 01 MODE2/2352\nfile Track2-{n}.bin BINARY\n')
        (discs / f"Disc {n} (Track 1).bin").write_text("x")
        (discs / f"Track2-{n}.bin").write_text("x")
    (tmp_path / "Dream.gdi").write_text('2\n1 0 4 2352 "track 01.bin" 0\n2 600 0 2352 track02.bin 0\n')
    (tmp_path / "track 01.bin").write_text("x")
    (tmp_path / "track02.bin").write_text("x")
    (tmp_path / "Clone.ccd").write_text("x")
    (tmp_path / "Clone.img").write_text("x")
    (tmp_path / "Alone.bin").write_text("x")
    exts = {".m3u", ".cue", ".bin", ".gdi", ".ccd", ".img"}
    assert scan_roms(tmp_path, exts) == ["./Alone.bin", "./Clone.ccd", "./Dream.gdi", "./Long Game.m3u"]


def test_a_disc_list_that_names_itself_or_cannot_be_read_hides_nothing(tmp_path):
    (tmp_path / "Loop.m3u").write_text("Loop.m3u\n")
    (tmp_path / "Bad.cue").write_bytes(b"\xff\xfeFILE\x00")
    (tmp_path / "Folder.cue").mkdir()
    (tmp_path / "Game.bin").write_text("x")
    assert scan_roms(tmp_path, {".m3u", ".cue", ".bin"}) == ["./Bad.cue", "./Folder.cue", "./Game.bin", "./Loop.m3u"]
