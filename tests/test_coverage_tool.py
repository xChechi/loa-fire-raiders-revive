"""tools/coverage.py: every client-sent request id with its status and reason
(plan 2026-12-07-plan-b2-wave16.md, B5)."""

from pathlib import Path

import pytest

from server.net import msgmap
from tools import coverage

STOCK = Path(".stock")
SCRIPTS = STOCK / "assets/scripts"
REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def ids() -> dict[tuple[int, int], str]:
    return msgmap.load(STOCK)


@pytest.fixture(scope="module")
def inv(tmp_path_factory):
    db = tmp_path_factory.mktemp("cov") / "cov.db"
    return coverage.inventory(STOCK, db)


def test_sent_ids_include_request_server_info_and_variable_sends(ids):
    sent, _ = coverage.scan(SCRIPTS, ids)
    assert (148, 2023) in sent  # requestServerInfo, BattleFactoryGuildRes.lua:34
    assert (152, 2025) in sent  # msg="152_2025", CrossGVGBuildInfoPanel.lua:32
    assert (152, 2027) in sent  # msg="152_2027", CrossGVGBuildInfoPanel.lua:36
    assert sent[(152, 2025)].endswith("CrossGVGBuildInfoPanel.lua:32")
    # The awaited Res of requestServerInfo is not a send.
    assert (148, 2024) not in sent


def test_every_unregistered_sent_id_has_a_reason(tmp_path, capsys):
    db = tmp_path / "cov.db"
    assert coverage.main(["--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert "unregistered without a reason: 0" in out
    assert "| `150_2065` |" in out and "another district" in out
    assert "| `9_3115` |" in out and "no msgIDMap.lua entry" in out


def test_counts_add_up(inv):
    c = inv.counts()
    assert c["handled"] + c["placeholder"] + c["zero-stub"] + c["silent"] == c["sent"]
    assert c["sent"] == len(inv.rows) > 0
    assert c["registered"] == c["handled"] + c["placeholder"]
    assert c["without reason"] == 0
    statuses = {r.key: r.status for r in inv.rows}
    assert statuses[(5, 2319)] == "placeholder"  # activity.CLOSED_IDS
    assert statuses[(150, 2059)] == "placeholder"  # hand list: no Res, no red point
    assert statuses[(148, 2001)] == "zero-stub"
    assert statuses[(9, 3115)] == "silent"


def test_indirect_senders_listed(tmp_path):
    lua = tmp_path / "scripts"
    (lua / "a").mkdir(parents=True)
    (lua / "a" / "Picnic.lua").write_text(
        'local cmd = "5_2437"\n'
        "g_socketListener:sendMsg(cmd, {})\n",
        encoding="utf-8",
    )
    (lua / "Bag.lua").write_text(
        '-- g_socketListener:sendMsg("5_2133", {})\n'
        'g_socketListener:sendMsg("5_2131", {id = 1})\n',
        encoding="utf-8",
    )
    ids = msgmap.parse(
        'id_5_2131 = "UseItemReq",\nid_5_2132 = "UseItemRes",\n'
        'id_5_2133 = "KeepMerchantReq",\n'
        'id_5_2437 = "PicnicCreateReq",\nid_5_2438 = "PicnicCreateRes",\n'
    )
    sent, indirect = coverage.scan(lua, ids)
    assert sent == {(5, 2131): "Bag.lua:2"}
    assert indirect == {(5, 2437): "a/Picnic.lua:1"}  # commented 5_2133 is neither


def test_refuses_db_under_data(capsys):
    data = REPO / "data"
    existed = data.exists()
    assert coverage.main(["--db", "data/x.db"]) == 2
    assert not (data / "x.db").exists()
    assert data.exists() == existed
    assert "data/" in capsys.readouterr().err


def test_unanswered_parser_reads_a_logcat_sample():
    sample = (
        "D cocos2d-x debug info: [709.79] [default] ------send_curID------\n"
        "D cocos2d-x debug info: [709.79] [default] id_150_2037\n"
        "D cocos2d-x debug info: [709.96] [default] [MMMsgDispatcher:onNetMessage]"
        " key=150_2038, msg=table: 0xb1c902e0, len=11\n"
    )
    sent, recv = coverage.parse_logcat(sample)
    assert sent == {(150, 2037)} and recv == {(150, 2038)}
    sample2 = sample.replace("key=150_2038", "key=150_2050")
    assert coverage.unanswered([sample2]) == [(150, 2037)]
