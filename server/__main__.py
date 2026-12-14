"""py -3.14 -m server"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from server import db, safety
from server.config import Config
from server.modules import (
    activity, angel, angeladvance, angelglory, angeltrial, arena, artifact, awaken,
    bag, bless, breakthrough, buy, carnival, chat, checkin, clientlog, crusadefight,
    crusaderank,
    crusadeteam, crusadetrain, crusadeworld, devilpalace, events, fightreport,
    friends, gacha, godhood, godsoul, godtower, goldtrial, guide, guild, gve, helper,
    hero, herodevelop, herotrial, level, login, magicgroup, magicko, magicmorale,
    mail, memory, mercenary, mojun, mystery,
    otherplayer, pet, picnic, player, rebirth, rune, runeseal, shop, signet,
    spardaboss, spardadefence, spardaevent, spardafight, spardamine, spardarank,
    spardaworld, starsoul,
    team, toparena, tourboard, tourmaster, tourpoint, train, upgradesoul,
    flipcards, moneycat, openfund, vip,
    cardmaster, firstrecharge, giftcode, turntable, wonderful,
)
from server.net.registry import Registry
from server.net.server import Server
from server.settings import load


log = logging.getLogger("loa")


async def serve_and_announce(server: Server, settings) -> None:
    """Start the listener, then say which address the client will be sent to.

    QuerySrvInfoRes hands the client settings.host:settings.port, which is the
    address the phone or emulator dials - not the bind address. Getting it wrong
    is the single most common reason the login burst never arrives, so it goes
    in the log right under the listening line.
    """
    ready = asyncio.Event()
    task = asyncio.create_task(server.serve(ready))
    await ready.wait()
    log.info(
        "advertising game address %s:%d in QuerySrvInfoRes (edit settings.toml "
        "and restart the server if the phone is on another network)",
        settings.host,
        settings.port,
    )
    await task


def config_root(settings) -> Path:
    """Where the config tables come from: the English copies when configured
    (so names, mail and status texts the server sends are English), else the
    stock tree. The stock .db files are never modified either way."""
    en = settings.english_dir
    if en is None:
        return settings.stock_dir
    if not (Path(en) / "assets/res/data/split").is_dir():
        raise SystemExit(
            f"english_dir {en} has no assets/res/data/split; "
            "run `py -3.14 -m localise.write` first"
        )
    return Path(en)


def build_handlers(registry: Registry, settings) -> dict:
    conn = db.connect(settings.db_path)
    cfg = Config.load(config_root(settings))
    handlers: dict = {}
    handlers.update(login.handlers(registry, settings, conn, cfg))
    handlers.update(player.handlers(registry, settings, conn, cfg))
    handlers.update(guide.handlers(registry, settings, conn, cfg))
    handlers.update(gacha.handlers(registry, settings, conn, cfg))
    handlers.update(level.handlers(registry, settings, conn, cfg))
    handlers.update(team.handlers(registry, settings, conn, cfg))
    handlers.update(angel.handlers(registry, settings, conn, cfg))
    handlers.update(hero.handlers(registry, settings, conn, cfg))
    handlers.update(chat.handlers(registry, settings, conn, cfg))
    handlers.update(checkin.handlers(registry, settings, conn, cfg))
    handlers.update(mail.handlers(registry, settings, conn, cfg))
    handlers.update(buy.handlers(registry, settings, conn, cfg))
    handlers.update(shop.handlers(registry, settings, conn, cfg))
    handlers.update(bag.handlers(registry, settings, conn, cfg))
    handlers.update(train.handlers(registry, settings, conn, cfg))
    handlers.update(activity.handlers(registry, settings, conn, cfg))
    handlers.update(events.handlers(registry, settings, conn, cfg))
    handlers.update(goldtrial.handlers(registry, settings, conn, cfg))
    handlers.update(herotrial.handlers(registry, settings, conn, cfg))
    handlers.update(angeltrial.handlers(registry, settings, conn, cfg))
    handlers.update(rune.handlers(registry, settings, conn, cfg))
    handlers.update(bless.handlers(registry, settings, conn, cfg))
    handlers.update(herodevelop.handlers(registry, settings, conn, cfg))
    handlers.update(mojun.handlers(registry, settings, conn, cfg))
    handlers.update(angelglory.handlers(registry, settings, conn, cfg))
    handlers.update(signet.handlers(registry, settings, conn, cfg))
    handlers.update(breakthrough.handlers(registry, settings, conn, cfg))
    handlers.update(rebirth.handlers(registry, settings, conn, cfg))
    handlers.update(godtower.handlers(registry, settings, conn, cfg))
    handlers.update(artifact.handlers(registry, settings, conn, cfg))
    handlers.update(angeladvance.handlers(registry, settings, conn, cfg))
    # Wave 4 Phase B (plan 2026-11-27, C1).
    handlers.update(upgradesoul.handlers(registry, settings, conn, cfg))
    handlers.update(godsoul.handlers(registry, settings, conn, cfg))
    handlers.update(memory.handlers(registry, settings, conn, cfg))
    handlers.update(awaken.handlers(registry, settings, conn, cfg))
    handlers.update(helper.handlers(registry, settings, conn, cfg))
    handlers.update(godhood.handlers(registry, settings, conn, cfg))
    handlers.update(devilpalace.handlers(registry, settings, conn, cfg))
    handlers.update(runeseal.handlers(registry, settings, conn, cfg))
    handlers.update(starsoul.handlers(registry, settings, conn, cfg))
    handlers.update(pet.handlers(registry, settings, conn, cfg))
    # Wave 5 (plan 2026-11-30, C1).
    handlers.update(fightreport.handlers(registry, settings, conn, cfg))
    handlers.update(arena.handlers(registry, settings, conn, cfg))
    handlers.update(toparena.handlers(registry, settings, conn, cfg))
    handlers.update(guild.handlers(registry, settings, conn, cfg))
    handlers.update(otherplayer.handlers(registry, settings, conn, cfg))
    handlers.update(gve.handlers(registry, settings, conn, cfg))
    # Wave 6 (plan 2026-11-30, C1).
    handlers.update(friends.handlers(registry, settings, conn, cfg))
    handlers.update(picnic.handlers(registry, settings, conn, cfg))
    handlers.update(mercenary.handlers(registry, settings, conn, cfg))
    # Wave 8 (plan 2026-12-01, C1).
    handlers.update(carnival.handlers(registry, settings, conn, cfg))
    # Wave 9 (plan 2026-12-02, C1).
    handlers.update(tourpoint.handlers(registry, settings, conn, cfg))
    handlers.update(tourmaster.handlers(registry, settings, conn, cfg))
    handlers.update(tourboard.handlers(registry, settings, conn, cfg))
    # Wave 11 (plan 2026-12-03, C1).
    handlers.update(magicgroup.handlers(registry, settings, conn, cfg))
    handlers.update(magicko.handlers(registry, settings, conn, cfg))
    handlers.update(magicmorale.handlers(registry, settings, conn, cfg))
    # Wave 12 (plan 2026-12-03, C1).
    handlers.update(spardaworld.handlers(registry, settings, conn, cfg))
    handlers.update(spardamine.handlers(registry, settings, conn, cfg))
    handlers.update(spardadefence.handlers(registry, settings, conn, cfg))
    handlers.update(spardafight.handlers(registry, settings, conn, cfg))
    # Wave 13 (plan 2026-12-04, C1).
    handlers.update(spardaevent.handlers(registry, settings, conn, cfg))
    handlers.update(spardaboss.handlers(registry, settings, conn, cfg))
    handlers.update(spardarank.handlers(registry, settings, conn, cfg))
    # Wave 14 (plan 2026-12-07, C1).
    handlers.update(crusadeworld.handlers(registry, settings, conn, cfg))
    handlers.update(crusadeteam.handlers(registry, settings, conn, cfg))
    handlers.update(crusadefight.handlers(registry, settings, conn, cfg))
    handlers.update(crusadetrain.handlers(registry, settings, conn, cfg))
    handlers.update(crusaderank.handlers(registry, settings, conn, cfg))
    # Wave 17 (plan 2026-12-08, B7): the client Lua error upload.
    handlers.update(clientlog.handlers(registry, settings, conn, cfg))
    # Wave 18 (plan 2026-12-09, C1).
    handlers.update(vip.handlers(registry, settings, conn, cfg))
    handlers.update(openfund.handlers(registry, settings, conn, cfg))
    handlers.update(moneycat.handlers(registry, settings, conn, cfg))
    handlers.update(flipcards.handlers(registry, settings, conn, cfg))
    # Wave 19 (plan 2026-12-09, C1).
    handlers.update(mystery.handlers(registry, settings, conn, cfg))
    # Wave 20 (plan 2026-12-10, C1).
    handlers.update(turntable.handlers(registry, settings, conn, cfg))
    handlers.update(cardmaster.handlers(registry, settings, conn, cfg))
    handlers.update(wonderful.handlers(registry, settings, conn, cfg))
    handlers.update(firstrecharge.handlers(registry, settings, conn, cfg))
    handlers.update(giftcode.handlers(registry, settings, conn, cfg))
    return handlers


def start_safety(path: Path, settings) -> tuple[safety.Options, logging.Handler | None]:
    """S-401: open the log file, then copy player.db before build_handlers
    opens it for play (no copy when there is no database yet)."""
    opts = safety.load_options(path)
    handler = safety.add_file_log(opts.log_file) if opts.log_file else None
    if handler is not None:
        log.info("logging to %s as well as stderr", opts.log_file)
    if safety.backup_db(settings.db_path, opts.backup_dir, opts.keep) is None:
        log.info("no %s yet, nothing to back up", settings.db_path)
    return opts, handler


async def serve_with_backups(server: Server, settings, opts: safety.Options) -> None:
    """serve_and_announce plus a backup every opts.every_hours (0 = none)."""
    task = None
    if opts.every_hours > 0:
        task = asyncio.create_task(safety.periodic_backups(
            settings.db_path, opts.backup_dir, opts.keep, opts.every_hours * 3600))
    try:
        await serve_and_announce(server, settings)
    finally:
        if task is not None:
            task.cancel()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s %(message)s",
        datefmt="%d-%m-%Y %H:%M:%S",
    )
    settings = load(Path("settings.toml"))
    opts, _ = start_safety(Path("settings.toml"), settings)
    registry = Registry.load(settings.stock_dir)
    server = Server(
        registry, settings, build_handlers(registry, settings), bind_host=settings.bind
    )
    try:
        asyncio.run(serve_with_backups(server, settings, opts))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
