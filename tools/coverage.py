"""Every client-sent request id with its status and reason.

    py -3.14 -m tools.coverage [--stock .stock] [--runs C:/tmp/loa-run*] [--out <md>]

Plan 2026-12-07-plan-b2-wave16.md, B5. The method of the roadmap
(2026-12-02-roadmap-to-complete.md:43-55) and of Wave 15 (requestServerInfo
senders), made reproducible. "Sent" is a lower bound: static scanning misses
ids built at run time (see "registered but not sent").

1. Sent ids: every live sendMsg("N_M" and requestServerInfo("N_M" under
   .stock/assets/scripts, plus every msg="N_M" assignment (the variable-built
   sends, CrossGVGBuildInfoPanel.lua:29-43), and the same calls naming a Req
   of msgIDMap.lua (sendMsg("LoginAwardReq", SevenCell.lua:74; the client
   maps the name to its id); comments dropped; first file:line.
2. Names from msgIDMap.lua; has_res by msgmap.res_key.
3. Registered: build_handlers with english_dir=None on a fresh empty db in a
   TemporaryDirectory, closed and deleted afterwards. There is no --db: the
   registry needs no player data, so no real db is ever opened.
4. Status: handled / placeholder / zero-stub / silent. Every unregistered id
   needs a REASONS entry, else exit 1.
5. Indirect senders: quoted "N_M" literals naming a Req, or quoted Req names,
   that pass 1 did not catch; reported, not counted as sent.
6. Registered but not sent: handler keys no static send names, marked when
   the indirect pass or activity.CLOSED_IDS accounts for them.
7. Runtime evidence (--runs): sent ids without an answer key in logcat*.txt.
"""

from __future__ import annotations

import argparse
import glob
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

Key = tuple[int, int]

_SEND = re.compile(r"""(?:sendMsg|requestServerInfo)\(\s*["'](\d+)_(\d+)["']""")
_VAR_SEND = re.compile(r"""\bmsg\s*=\s*["'](\d+)_(\d+)["']""")
_LITERAL = re.compile(r"""["'](\d+)_(\d+)["']""")
# Sends by message name (ProtocalManager:getSocketEvent maps a name to its id).
_NAME_SEND = re.compile(r"""(?:sendMsg|requestServerInfo)\(\s*["'](\w+Req)["']""")
_NAME_LITERAL = re.compile(r"""["'](\w+Req)["']""")
_BLOCK_OPEN = re.compile(r"\[(=*)\[")
_LEX = re.compile(r"""--|["'\[]""")
# unans.py (C:/tmp/loa-run28): the client's own send and receive dumps.
_LOG_SENT = re.compile(r"send_curID[^\n]*\n[^\n]*?id_(\d+)_(\d+)")
_LOG_RECV = re.compile(r"onNetMessage\] key=(\d+)_(\d+)")

# Registered ids whose answer is a deliberate placeholder, not the feature.
# activity.CLOSED_IDS is added at run time ("O-R-6: server-run activity, answers closed").
PLACEHOLDERS: dict[Key, str] = {
    (150, 2059): "no Res; red-point slots 58/59 unreachable, sends nothing (activity.py)",
    (150, 2071): "any-player artifact view (roadmap section 3, unchanged)",
}

_W15 = "unreachable: old island war, no stock path (O-R-10, Wave 15)"
_RED = "out of scope: O-R-11 (red envelopes, window never opens)"
_GEMS = "unreachable: gemstones, function 90300 at level 999"
_CHARITY = "unreachable: charity, opener commented out, 90230 blacklisted"
_DISTRICT = "unreachable: another district (Wave 13 plan :157)"
_NO_MAP = "unreachable: no msgIDMap.lua entry, nothing leaves the client"

# Every unregistered sent id with why it stays so. Roadmap §2 (:64-78), the
# 37 148_* ids of Wave 15 (2026-12-07-plan-b2-wave15.md:66-108) and the
# Wave 16 additions (verified 07-12-2026).
REASONS: dict[Key, str] = {
    **{(148, c): _W15 for c in (
        2001, 2005, 2087, 2053, 2031, 2089, 2015, 2017, 2019, 2021, 2023, 2025,
        2033, 2063, 2095, 2027, 2029, 2073, 2075, 2077, 2085, 2055, 2059, 2061,
        2065, 2067, 2069, 2071, 2079, 2039, 2045, 2043, 2047, 2049, 2051, 2081,
        2083)},
    (134, 2001): "out of scope: O-R-8 (client error upload, O-W16-2 default off)",
    (211, 2253): "unreachable: needs reporterId, which no Lua sets",
    (211, 2255): "unreachable: debug battle tester (^testFight cheat)",
    (211, 2261): "unreachable: debug battle tester (^testFight cheat)",
    (5, 2021): _NO_MAP,
    (5, 2311): _NO_MAP,
    **{(5, c): _RED for c in range(2079, 2092, 2)},
    (5, 2133): "out of scope: O-R-7 (keep the merchant, VIP >= 14)",
    **{(5, c): _CHARITY for c in range(2853, 2860, 2)},
    (5, 2903): "unreachable: Facebook invite (SDK)",
    **{(5, c): _GEMS for c in range(2917, 2930, 2)},
    (5, 2935): "unreachable: real-name check, 90310 blacklisted",
    (154, 2001): "unreachable: 2048 mini-game, opener commented out, 90290 blacklisted",
    (154, 2003): "unreachable: 2048 mini-game, opener commented out, 90290 blacklisted",
    (150, 2065): _DISTRICT,
    (150, 2069): _DISTRICT,
    (150, 2073): _DISTRICT,
    (150, 2077): _DISTRICT,
    (9, 3115): _NO_MAP,
}


def _strip_comments(lines: list[str]) -> list[str]:
    """Each line with its Lua comments blanked (`--` to the end of the line,
    and `--[[ ... ]]` / `--[==[ ... ]==]` blocks across lines). String-aware:
    `--` inside "..." / '...' (with escapes) or [[...]] / [=[...]=] is kept."""
    out: list[str] = []
    close: str | None = None  # closer of an open long string or block comment
    keep = False  # the open long bracket is a string (kept), not a comment
    for line in lines:
        kept: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if close is not None:
                end = line.find(close, i)
                j = n if end < 0 else end + len(close)
                if keep:
                    kept.append(line[i:j])
                if end >= 0:
                    close = None
                i = j
                continue
            m = _LEX.search(line, i)
            if m is None:
                kept.append(line[i:])
                break
            kept.append(line[i:m.start()])
            i = m.start()
            tok = m.group()
            if tok == "--":
                block = _BLOCK_OPEN.match(line, i + 2)
                if block is None:
                    break
                close, keep = "]" + block.group(1) + "]", False
                i = block.end()
            elif tok == "[":
                block = _BLOCK_OPEN.match(line, i)
                j = i + 1 if block is None else block.end()
                if block is not None:
                    close, keep = "]" + block.group(1) + "]", True
                kept.append(line[i:j])
                i = j
            else:  # a short string: up to the same unescaped quote or line end
                j = i + 1
                while j < n and line[j] != tok:
                    j += 2 if line[j] == "\\" else 1
                j = min(j + 1, n)
                kept.append(line[i:j])
                i = j
        out.append("".join(kept))
    return out


def _lua_files(scripts: Path) -> list[Path]:
    return sorted(Path(scripts).rglob("*.lua"))


def scan(scripts: Path, ids: dict[Key, str]) -> tuple[dict[Key, str], dict[Key, str]]:
    """(sent, indirect): each id with its first `file:line` relative to `scripts`.

    sent: pass 1 (sendMsg / requestServerInfo / msg= literals, by "N_M" id or
    by a Req name of `ids`; a name on several ids counts for each).
    indirect: quoted "N_M" literals or Req names of `ids` that pass 1 did not catch."""
    scripts = Path(scripts)
    by_name: dict[str, list[Key]] = {}
    for k, name in ids.items():
        if name.endswith("Req"):
            by_name.setdefault(name, []).append(k)
    sent: dict[Key, str] = {}
    literals: dict[Key, str] = {}
    for path in _lua_files(scripts):
        rel = path.relative_to(scripts).as_posix()
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for no, line in enumerate(_strip_comments(text.splitlines()), 1):
            for rx, into in ((_SEND, sent), (_VAR_SEND, sent), (_LITERAL, literals)):
                for m in rx.finditer(line):
                    into.setdefault((int(m[1]), int(m[2])), f"{rel}:{no}")
            for rx, into in ((_NAME_SEND, sent), (_NAME_LITERAL, literals)):
                for m in rx.finditer(line):
                    for k in by_name.get(m[1], ()):
                        into.setdefault(k, f"{rel}:{no}")
    indirect = {
        k: where for k, where in literals.items()
        if k not in sent and ids.get(k, "").endswith("Req")
    }
    return sent, indirect


def parse_logcat(text: str) -> tuple[set[Key], set[Key]]:
    """(sent, received) ids of one logcat capture (unans.py's two regexes)."""
    sent = {(int(m[1]), int(m[2])) for m in _LOG_SENT.finditer(text)}
    recv = {(int(m[1]), int(m[2])) for m in _LOG_RECV.finditer(text)}
    return sent, recv


def unanswered(texts) -> list[Key]:
    """Ids sent in any capture whose answer key (cmd + 1) appears in none."""
    sent: set[Key] = set()
    recv: set[Key] = set()
    for text in texts:
        s, r = parse_logcat(text)
        sent |= s
        recv |= r
    return sorted(k for k in sent if (k[0], k[1] + 1) not in recv)


@dataclass
class Row:
    key: Key
    name: str
    status: str  # handled / placeholder / zero-stub / silent
    detail: str  # module, module + placeholder reason, or REASONS text
    sender: str
    has_reason: bool = True


@dataclass
class Inventory:
    rows: list[Row]
    indirect: dict[Key, str]
    ids: dict[Key, str]
    stale_reasons: list[Key]
    unsent: dict[Key, str]  # registered, no static send: key -> module
    closed: frozenset[Key] = frozenset()

    def counts(self) -> dict[str, int]:
        by = {s: sum(r.status == s for r in self.rows)
              for s in ("handled", "placeholder", "zero-stub", "silent")}
        unreg = by["zero-stub"] + by["silent"]
        without = sum(not r.has_reason for r in self.rows)
        return {
            "sent": len(self.rows), **by,
            "registered": by["handled"] + by["placeholder"],
            "unregistered": unreg,
            "with reason": unreg - without,
            "without reason": without,
            "indirect": len(self.indirect),
        }


def _build(stock: Path, db: Path) -> dict:
    """build_handlers on `db`; every connection it opens is closed on return."""
    from server import db as dbmod
    from server.__main__ import build_handlers
    from server.net.registry import Registry
    from server.settings import Settings

    settings = Settings(
        stock_dir=Path(stock), db_path=Path(db), host="127.0.0.1", bind="127.0.0.1",
        port=0, username="coverage", guide_id=0, english_dir=None,
    )
    opened = []
    real = dbmod.connect

    def connect(path):
        opened.append(real(path))
        return opened[-1]

    dbmod.connect = connect
    try:
        return build_handlers(Registry.load(Path(stock)), settings)
    finally:
        dbmod.connect = real
        for conn in opened:
            conn.close()


def inventory(stock: Path) -> Inventory:
    from server.modules import activity
    from server.net import msgmap

    stock = Path(stock)
    ids = msgmap.load(stock)
    sent, indirect = scan(stock / "assets/scripts", ids)
    with tempfile.TemporaryDirectory(prefix="loa-coverage-") as tmp:
        handlers = _build(stock, Path(tmp) / "coverage.db")
    placeholders = dict(PLACEHOLDERS)
    for key in activity.CLOSED_IDS:
        placeholders.setdefault(key, "O-R-6: server-run activity, answers closed")
    rows: list[Row] = []
    for key in sorted(sent):
        name = ids.get(key, "")
        if key in handlers:
            module = getattr(handlers[key], "__module__", "?").rsplit(".", 1)[-1]
            if key in placeholders:
                rows.append(Row(key, name, "placeholder",
                                f"{module}: {placeholders[key]}", sent[key]))
            else:
                rows.append(Row(key, name, "handled", module, sent[key]))
            continue
        status = "zero-stub" if msgmap.res_key(ids, *key) is not None else "silent"
        reason = REASONS.get(key)
        rows.append(Row(key, name, status, reason or "NO REASON", sent[key],
                        has_reason=reason is not None))
    stale = sorted(k for k in REASONS if k not in sent or k in handlers)
    unsent = {
        k: getattr(handlers[k], "__module__", "?").rsplit(".", 1)[-1]
        for k in sorted(handlers) if k not in sent
    }
    return Inventory(rows, indirect, ids, stale, unsent, frozenset(activity.CLOSED_IDS))


def _k(key: Key) -> str:
    return f"{key[0]}_{key[1]}"


def render(inv: Inventory, runtime: list[Key] | None, runs: list[str]) -> str:
    c = inv.counts()
    out = ["# Client-sent request ids", "",
           '"Sent" is a lower bound from static scanning of the Lua scripts; ids '
           'built at run time are missed (see "Registered but not sent").', "",
           "| id | name | status | module or reason | sender |",
           "|---|---|---|---|---|"]
    for r in inv.rows:
        out.append(f"| `{_k(r.key)}` | {r.name or '-'} | {r.status} | {r.detail} "
                   f"| `{r.sender}` |")
    out += ["", "## Referenced, sender indirect", "",
            "Quoted literals naming a Req with no direct sender; not counted as sent.", "",
            "| id | name | first literal |", "|---|---|---|"]
    for key in sorted(inv.indirect):
        out.append(f"| `{_k(key)}` | {inv.ids.get(key, '-')} | `{inv.indirect[key]}` |")
    out += ["", "## Registered but not sent", "",
            "Handlers no static send names; `accounted by` shows the indirect pass "
            "or activity.CLOSED_IDS, `-` for neither.", "",
            "| id | name | module | accounted by |", "|---|---|---|---|"]
    for key, module in inv.unsent.items():
        marks = []
        if key in inv.indirect:
            marks.append(f"indirect `{inv.indirect[key]}`")
        if key in inv.closed:
            marks.append("CLOSED_IDS")
        out.append(f"| `{_k(key)}` | {inv.ids.get(key, '-')} | {module} "
                   f"| {', '.join(marks) or '-'} |")
    if runtime is not None:
        out += ["", "## Runtime: sent without an answer key", "",
                f"Run folders: {', '.join(runs) or 'none matched'}", ""]
        out += [f"- `{_k(k)}` {inv.ids.get(k, '-')}" for k in runtime] or ["- none"]
    if inv.stale_reasons:
        out += ["", "## Stale REASONS entries (registered or no longer sent)", ""]
        out += [f"- `{_k(k)}`" for k in inv.stale_reasons]
    out += ["", "## Counts", "",
            f"- sent: {c['sent']}",
            f"- registered: {c['registered']} (handled {c['handled']}, "
            f"placeholder {c['placeholder']})",
            f"- unregistered: {c['unregistered']} (zero-stub {c['zero-stub']}, "
            f"silent {c['silent']})",
            f"- unregistered with a reason: {c['with reason']}",
            f"- unregistered without a reason: {c['without reason']}",
            f"- referenced, sender indirect: {c['indirect']}",
            f"- registered but not sent: {len(inv.unsent)}"]
    if runtime is not None:
        out.append(f"- runtime sent without an answer: {len(runtime)}")
    return "\n".join(out) + "\n"


def _run_dirs(patterns: list[str]) -> list[str]:
    dirs: list[str] = []
    for pat in patterns:
        for d in sorted(Path(p).as_posix() for p in glob.glob(pat)):
            if Path(d).is_dir() and d not in dirs:
                dirs.append(d)
    return dirs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools.coverage", description=__doc__.splitlines()[0])
    ap.add_argument("--stock", type=Path, default=REPO / ".stock")
    ap.add_argument("--runs", action="append", default=[],
                    help="glob of run folders whose logcat*.txt are scanned")
    ap.add_argument("--out", type=Path, help="also write the Markdown here")
    args = ap.parse_args(argv)
    inv = inventory(args.stock)
    runtime = None
    runs: list[str] = []
    if args.runs:
        runs = _run_dirs(args.runs)
        texts = (f.read_text(encoding="utf-8", errors="replace")
                 for d in runs for f in sorted(Path(d).rglob("logcat*.txt")))
        runtime = unanswered(texts)
    text = render(inv, runtime, runs)
    sys.stdout.write(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    bad = [r for r in inv.rows if not r.has_reason]
    if bad:
        print("unregistered sent ids without a REASONS entry: "
              + ", ".join(_k(r.key) for r in bad), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
