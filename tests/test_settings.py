from pathlib import Path

from server.settings import load

SAMPLE = """
[paths]
stock_dir = ".stock"
db_path = "data/player.db"
apk = "C:/x.apk"

[net]
host = "192.168.1.50"
port = 8112

[account]
username = "stefan"

[player]
guide_id = 0
"""


def test_load_reads_every_field(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE, encoding="utf-8")

    s = load(cfg)

    assert s.stock_dir == Path(".stock")
    assert s.db_path == Path("data/player.db")
    assert s.host == "192.168.1.50"
    assert s.port == 8112
    assert s.username == "stefan"
    assert s.guide_id == 0


def test_load_reads_the_bind_address(tmp_path: Path) -> None:
    """Not "0.0.0.0": that is also the default, so the assertion could not tell
    a value that was read from one that was defaulted."""
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE.replace("port = 8112", "bind = \"127.0.0.1\"\nport = 8112"),
                   encoding="utf-8")
    assert load(cfg).bind == "127.0.0.1"


def test_bind_defaults_to_all_interfaces_when_absent(tmp_path: Path) -> None:
    """An older settings.toml must keep working: Plan A had no [net] bind key."""
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE, encoding="utf-8")
    assert load(cfg).bind == "0.0.0.0"


def test_english_dir_is_read_when_present(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE.replace('apk = "C:/x.apk"', 'apk = "C:/x.apk"\nenglish_dir = "data/en"'),
                   encoding="utf-8")
    assert load(cfg).english_dir == Path("data/en")


def test_english_dir_defaults_to_none(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE, encoding="utf-8")
    assert load(cfg).english_dir is None


def test_client_log_defaults_next_to_the_player_db(tmp_path: Path) -> None:
    """O-W17-11: the client error log goes under the gitignored data/."""
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE, encoding="utf-8")
    assert load(cfg).client_log == Path("data/client-errors.log")


def test_client_log_is_read_when_present(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(SAMPLE.replace('apk = "C:/x.apk"', 'apk = "C:/x.apk"\nclient_log = "logs/c.log"'),
                   encoding="utf-8")
    assert load(cfg).client_log == Path("logs/c.log")


def test_shipped_settings_bind_to_loopback_only() -> None:
    """S-404: the server has no login check, and the emulator reaches the host
    loopback through 10.0.2.2, so the shipped file must not listen on the LAN."""
    shipped = Path(__file__).resolve().parent.parent / "settings.toml"
    assert load(shipped).bind == "127.0.0.1"
