# Playing LOA on this PC

## Start and stop

From the repo folder:

```powershell
powershell -ExecutionPolicy Bypass -File tools\play.ps1     # server + emulator + game
powershell -ExecutionPolicy Bypass -File tools\stop.ps1     # stops the server (emulator stays up)
```

`play.ps1` starts the emulator `LOA_API30` if it is not running, waits for it to boot, starts the
server in the background and opens the game. Running it again while everything is up only reopens
the game.

## Where things are

| What | Where |
|---|---|
| Your save | `data\player.db` |
| Backups | `data\backups\player-<yyyy-mm-dd-HHMM>.db`, one at every server start and one a day while it runs; the newest 20 are kept |
| Server log | `data\logs\server-<yyyy-mm-dd>.log` (the console output of each `play.ps1` start is in its own `console-<yyyy-mm-dd>-<HHmmss>.*.log` next to it) |
| Client Lua errors | `data\client-errors.log` |

The counts and folders are in `settings.toml` under `[backup]` and `[log]`.

## Restore a backup

1. `tools\stop.ps1` (the server must not be running).
2. Rename the current `data\player.db` to something like `data\backups\player-broken-<date>.db`
   (keep it until you are sure).
3. Copy the backup you want to `data\player.db`.
4. `tools\play.ps1`.

## Start a new world

```powershell
powershell -ExecutionPolicy Bypass -File tools\play.ps1 -FreshWorld
```

It asks you to type `YES` (a piped `YES` works too; `-Yes` skips the question for scripts), moves `data\player.db` to
`data\backups\player-before-fresh-world-<date>.db` (never deleted automatically) and clears the
game's data on the emulator. The clear matters: the game remembers things on the device per
player id (merchant visits, first-time notices, line-ups), and a new world reuses the same id.

## Good to know

- **Don't restart the server in the middle of a fight.** The game reports a fight to the server
  when it ends; if the server is down at that moment the fight may not count. Stop the server
  from the city screen.
- The server only listens on this PC (`127.0.0.1`); the emulator reaches it through `10.0.2.2`.
  To play from a phone on the home Wi-Fi, see the comment at `bind` in `settings.toml`.

## Chapter 1 boss (stage 10022) is hard

A fresh character won it with 3 stars on the first try (25-11-2026) like this:

1. Take the **free draw after the guide**; it gave a 2-star hero.
2. **Grind stage 10012** until your player level is **8**.
3. **Upgrade skills** (the hero skill screen).
4. **Train** with EXP potions: buy them with gold in the shop and use them in training until the
   heroes are around level 17 ("EXP Full").

Stage 1-1 is won with the support hero who joins on his own: tap the glowing cards and advance
the waves quickly.
