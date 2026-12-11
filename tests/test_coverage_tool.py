"""tools/coverage.py: every client-sent request id with its status and reason
(plan 2026-12-07-plan-b2-wave16.md, B5)."""

import tempfile
from pathlib import Path

import pytest

from server.net import msgmap
from tools import coverage

REPO = Path(__file__).resolve().parents[1]
STOCK = REPO / ".stock"
SCRIPTS = STOCK / "assets/scripts"


@pytest.fixture(scope="module")
def ids() -> dict[tuple[int, int], str]:
    return msgmap.load(STOCK)


@pytest.fixture(scope="module")
def inv():
    return coverage.inventory(STOCK)


def test_sent_ids_include_request_server_info_and_variable_sends(ids):
    sent, _ = coverage.scan(SCRIPTS, ids)
    assert (148, 2023) in sent  # requestServerInfo, BattleFactoryGuildRes.lua:34
    assert (152, 2025) in sent  # msg="152_2025", CrossGVGBuildInfoPanel.lua:32
    assert (152, 2027) in sent  # msg="152_2027", CrossGVGBuildInfoPanel.lua:36
    assert sent[(152, 2025)].endswith("CrossGVGBuildInfoPanel.lua:32")
    # The awaited Res of requestServerInfo is not a send.
    assert (148, 2024) not in sent


def test_every_unregistered_sent_id_has_a_reason(capsys):
    assert coverage.main([]) == 0
    out = capsys.readouterr().out
    assert "unregistered without a reason: 0" in out
    assert "| `150_2065` |" in out and "another district" in out
    assert "| `9_3115` |" in out and "no msgIDMap.lua entry" in out
    assert "lower bound" in out.split("|", 1)[0]  # said in the header


def test_real_stock_counts(inv):
    c = inv.counts()
    assert (c["sent"], c["registered"], c["unregistered"]) == (443, 374, 69)
    assert len(inv.unsent) == 6
    # Wave 17 B7: 134_2001 is registered (clientlog), so it has no reason left.
    assert {r.key: r.status for r in inv.rows}[(134, 2001)] == "handled"
    assert (134, 2001) not in coverage.REASONS
    # Wave 19 C1: 5_2133 is registered (mystery), so it has no reason left.
    assert {r.key: r.status for r in inv.rows}[(5, 2133)] == "handled"
    assert (5, 2133) not in coverage.REASONS
    # Wave 20 C1: the 13 ids moved out of activity.CLOSED_IDS are handled.
    wave20 = [(5, c) for c in (2819, 2821, 2947, 2949, 2749, 2751, 2753, 2755,
                               2319, 2321, 2595, 2329, 2037)]
    statuses = {r.key: r.status for r in inv.rows}
    assert {statuses[k] for k in wave20} == {"handled"}
    assert inv.stale_reasons == []


def test_registered_but_not_sent_listed(inv, capsys):
    assert coverage.main([]) == 0
    out = capsys.readouterr().out
    section = out.split("## Registered but not sent", 1)[1].split("\n## ", 1)[0]
    rows = [ln for ln in section.splitlines() if ln.startswith("| `")]
    assert len(rows) == 6
    for key, note in inv.unsent.items():
        assert f"| `{key[0]}_{key[1]}` |" in section
    # Each row marks whether the indirect pass or CLOSED_IDS accounts for it.
    assert all(("indirect" in ln) or ("CLOSED_IDS" in ln) or ("| - |" in ln) for ln in rows)


def test_counts_add_up(inv):
    c = inv.counts()
    assert c["handled"] + c["placeholder"] + c["zero-stub"] + c["silent"] == c["sent"]
    assert c["sent"] == len(inv.rows) > 0
    assert c["registered"] == c["handled"] + c["placeholder"]
    assert c["without reason"] == 0
    statuses = {r.key: r.status for r in inv.rows}
    assert statuses[(5, 2885)] == "placeholder"  # activity.CLOSED_IDS
    assert statuses[(150, 2059)] == "placeholder"  # hand list: no Res, no red point
    assert statuses[(148, 2001)] == "zero-stub"
    assert statuses[(9, 3115)] == "silent"


def test_150_2071_counts_as_handled(inv):
    statuses = {r.key: r.status for r in inv.rows}
    assert statuses[(150, 2071)] == "handled"  # O-W21-6: bots own no artifact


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


def test_sends_by_message_name_are_counted(tmp_path):
    lua = tmp_path / "scripts"
    lua.mkdir()
    (lua / "Seven.lua").write_text(
        'g_socketManager:sendMsg( "LoginAwardReq",  { award_index = 1 })\n'
        '-- g_socketManager:sendMsg("KeepMerchantReq", {})\n'
        'g_socketManager:sendMsg("Usertrace(Req", {})\n'  # not in the map: nothing leaves
        'sendMsg("UseItemRes", {})\n',  # a Res name is never a send
        encoding="utf-8",
    )
    (lua / "Des.lua").write_text(
        'local u = "a--b"; g_socketListener:sendMsg("LevelResetReq", { level = 1 })\n'
        "requestServerInfo('UseItemReq', {})\n"
        'local cmd = "PicnicCreateReq"\n',
        encoding="utf-8",
    )
    ids = msgmap.parse(
        'id_5_2131 = "UseItemReq",\nid_5_2132 = "UseItemRes",\n'
        'id_5_2133 = "KeepMerchantReq",\n'
        'id_5_2043 = "LoginAwardReq",\nid_5_2044 = "LoginAwardRes",\n'
        'id_5_2141 = "LevelResetReq",\n'
        'id_5_2437 = "PicnicCreateReq",\nid_5_2438 = "PicnicCreateRes",\n'
    )
    sent, indirect = coverage.scan(lua, ids)
    assert sent == {(5, 2141): "Des.lua:1", (5, 2131): "Des.lua:2",
                    (5, 2043): "Seven.lua:1"}
    assert indirect == {(5, 2437): "Des.lua:3"}  # a quoted Req name, no direct send


def _name_stock(tmp_path, send):
    stock = tmp_path / "stock"
    (stock / msgmap.MAP_RELPATH).parent.mkdir(parents=True)
    (stock / msgmap.MAP_RELPATH).write_text(
        'id_77_2001 = "NobodyReq",\nid_77_2002 = "NobodyRes",\n', encoding="utf-8")
    (stock / "assets/scripts").mkdir(parents=True)
    (stock / "assets/scripts/A.lua").write_text(send, encoding="utf-8")
    return stock


def test_name_send_of_a_registered_id_is_sent_and_registered(tmp_path, monkeypatch):
    stock = _name_stock(tmp_path, 'g_socketManager:sendMsg("NobodyReq", {})\n')
    monkeypatch.setattr(coverage, "_build", lambda stock, db: {(77, 2001): print})
    inv = coverage.inventory(stock)
    c = inv.counts()
    assert (c["sent"], c["registered"], c["unregistered"]) == (1, 1, 0)
    assert inv.rows[0].sender == "A.lua:1" and inv.unsent == {}


def test_exit_1_when_an_unregistered_id_is_sent_only_by_name(tmp_path, monkeypatch, capsys):
    stock = _name_stock(tmp_path, 'g_socketListener:sendMsg( "NobodyReq", {})\n')
    monkeypatch.setattr(coverage, "_build", lambda stock, db: {})
    assert coverage.main(["--stock", str(stock)]) == 1
    captured = capsys.readouterr()
    assert "| `77_2001` | NobodyReq |" in captured.out and "NO REASON" in captured.out
    assert "77_2001" in captured.err


def test_real_stock_name_sends(ids):
    sent, _ = coverage.scan(SCRIPTS, ids)
    assert sent[(5, 2043)].endswith("seven/SevenCell.lua:74")  # LoginAwardReq
    assert sent[(11, 2001)].startswith("app/game/view/ui/chatRoom/ChatRoom.lua:")  # TalkSpeakReq
    assert sent[(5, 2207)].endswith("des/DesBuyPanel.lua:223")  # g_socketListener, LevelResetReq


def _sent_of(tmp_path, text):
    lua = tmp_path / "scripts"
    lua.mkdir(exist_ok=True)
    (lua / "X.lua").write_text(text, encoding="utf-8")
    return coverage.scan(lua, {})[0]


def test_dashes_inside_a_string_are_not_a_comment(tmp_path):
    sent = _sent_of(tmp_path, 'local u="http://x--y"; sendMsg("5_2133")\n')
    assert (5, 2133) in sent
    sent = _sent_of(tmp_path, "local u='a\\'--b'; sendMsg('5_2135')\n")
    assert (5, 2135) in sent
    sent = _sent_of(tmp_path, 'local u=[[x--y]]; sendMsg("5_2137")\n')
    assert (5, 2137) in sent
    sent = _sent_of(tmp_path, 'local u=[=[x\n--]]y]=]; sendMsg("5_2139")\n')
    assert (5, 2139) in sent


def test_block_comment_opener_inside_a_string_is_not_a_comment(tmp_path):
    sent = _sent_of(tmp_path, 'y = "--[[ q"\nsendMsg("5_2133")\n')
    assert (5, 2133) in sent


def test_real_block_comments_hide_sends(tmp_path):
    sent = _sent_of(tmp_path, '--[==[\nsendMsg("5_2133")\n]] still\n]==]\nsendMsg("5_2131")\n')
    assert sent == {(5, 2131): "X.lua:5"}
    sent = _sent_of(tmp_path, '--[[ sendMsg("5_2133") ]] sendMsg("5_2135")\n')
    assert sent == {(5, 2135): "X.lua:1"}


def test_db_option_is_gone_and_never_opens_the_file(tmp_path):
    existing = tmp_path / "player.db"
    existing.write_bytes(b"not touched")
    with pytest.raises(SystemExit) as e:
        coverage.main(["--db", str(existing)])
    assert e.value.code == 2
    assert existing.read_bytes() == b"not touched"
    target = tmp_path / "data" / "player.db"
    with pytest.raises(SystemExit) as e:
        coverage.main(["--db", str(target.resolve())])
    assert e.value.code == 2
    assert not target.parent.exists()


def test_leaves_no_db_behind(tmp_path, monkeypatch):
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    seen = []
    real = coverage._build

    def spy(stock, db):
        seen.append(Path(db))
        return real(stock, db)

    monkeypatch.setattr(coverage, "_build", spy)
    coverage.inventory(STOCK)
    assert len(seen) == 1 and scratch in seen[0].parents
    assert list(scratch.iterdir()) == []


def test_exit_1_when_an_unregistered_sent_id_has_no_reason(tmp_path, monkeypatch, capsys):
    stock = tmp_path / "stock"
    (stock / msgmap.MAP_RELPATH).parent.mkdir(parents=True)
    (stock / msgmap.MAP_RELPATH).write_text(
        'id_77_2001 = "NobodyReq",\nid_77_2002 = "NobodyRes",\n', encoding="utf-8")
    (stock / "assets/scripts").mkdir(parents=True)
    (stock / "assets/scripts/A.lua").write_text('sendMsg("77_2001", {})\n', encoding="utf-8")
    monkeypatch.setattr(coverage, "_build", lambda stock, db: {})
    assert coverage.main(["--stock", str(stock)]) == 1
    captured = capsys.readouterr()
    assert "| `77_2001` |" in captured.out and "NO REASON" in captured.out
    assert "77_2001" in captured.err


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
