"""First recharge 首充 (plan B2 Wave 20 A1 core; B4 adds the 5_2329 handler).

O-W20-8: "paid" is `vip_xp > 0`, the client's own reading of vip_xp as the
cumulative recharged diamonds (ClientPlayer.lua:19): the first diamond spent or
voucher used. RoleData:getFirstRewardStatus (RoleData.lua:1908-1925) gives 1
while ClientPlayer.paid_user (field 29) is false, else 2 while
QueryMyselfRes.first_recharge_reward (field 19) is non-empty, 3 after
(RoleData.lua:1109-1122). At status 2 FirstRechargeUI sends 5_2329
(FirstRechargeUI.lua:132-149).

The pack is variables FIRST_DEPOSIT_REWARD = drop 900: four groups of
probability 1 with one drop_base row each (read 10-12-2026), so the preview the
login sends equals what the claim pays (settled 8). reward() refuses a drop
that breaks that.
"""

from __future__ import annotations

from server.config import Config
from server.modules import drops

REWARD_KEY = "FIRST_DEPOSIT_REWARD"


def paid(row) -> bool:
    """O-W20-8: any VIP exp at all makes the player a paid user."""
    return int(row["vip_xp"]) > 0


def reward(cfg: Config) -> list[tuple[int, int, int]]:
    """The first-deposit pack as (category, refer, amount) triples, in
    drop_group order. Raises KeyError when the variable is missing or empty and
    ValueError when any group is not certain (probability 1, one row)."""
    raw = cfg.variable(REWARD_KEY)
    if raw is None or raw == "":
        raise KeyError(f"variables.{REWARD_KEY} is missing")
    drop = int(raw)
    for group in cfg.drop_groups(drop):
        probability = float(group["probability"] or 0)
        rows = cfg.drop_rows(int(group["drop_group_id"]))
        if probability != 1.0 or len(rows) != 1:
            raise ValueError(
                f"{REWARD_KEY} drop {drop} group {group['drop_group_id']}: probability"
                f" {probability!r} with {len(rows)} rows is not deterministic"
            )
    return drops.as_triples(drops.roll(cfg, drop))
