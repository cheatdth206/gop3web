"""AFK: while the app is closed LUMI goes on collecting, for twelve hours at most."""
from __future__ import annotations

from services.lumi import catalog, counters, hero, pets

CAP_MINUTES = 12 * 60
MIN_MINUTES = 5


def rates(best: int, conf: dict) -> dict:
    """What an hour brings, from the furthest stage that was cleared."""
    share = conf["game"]["afk_pct"] / 100
    return {catalog.COIN: int((60 + 7 * best) * share), "exp": int((8 + best * 0.3) * share),
            catalog.STONE: int((3 + best * 0.12) * share)}


def collected(row, conf: dict, now: int) -> tuple[int, dict]:
    minutes = max(0, min(CAP_MINUTES, (now - row.afk_since) // 60))
    return minutes, {code: hourly * minutes // 60 for code, hourly in rates(row.stage_best, conf).items()}


def status(row, conf: dict, now: int) -> dict:
    minutes, loot = collected(row, conf, now)
    return {"minutes": minutes, "cap": CAP_MINUTES, "full": minutes >= CAP_MINUTES, "loot": loot,
            "rates": rates(row.stage_best, conf), "since": row.afk_since, "min": MIN_MINUTES}


def claim(user_id: str, op_key: str) -> dict:
    def change(db, pet, conf, now):
        row = hero.ensure(db, user_id, now)
        minutes, loot = collected(row, conf, now)
        if minutes < MIN_MINUTES:
            raise pets.ActionError("too_early", "LUMI mới ra ngoài thôi. Chờ thêm vài phút nhé.", 409,
                                   wait=max(1, row.afk_since + MIN_MINUTES * 60 - now))
        row.afk_since = now
        given = hero.pay_out(db, pet, loot, now)
        counters.bump(db, user_id, "afk", now)
        return {"minutes": minutes, "given": given}

    return pets.act(user_id, "afk", op_key, {}, change)
