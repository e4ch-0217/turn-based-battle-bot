"""戦闘ロジックの動作確認。Discordなしでランダム行動の対戦を回す。

実行: python tests/test_engine.py
"""
import asyncio
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from game.data import SKILLS  # noqa: E402
import game.engine as engine_mod  # noqa: E402
from game.engine import Action, Battle, Unit  # noqa: E402

SKILL_NAMES = ["ジャブ", "エンバーフレイム", "ファイア", "パワースラッシュ", "拡散弾", "守護", "浄化", "夢魔",
               "飛び蹴り", "隠しナイフ", "通常弾二連撃ち", "フルパワースラッシュ"]


def make_unit(key: str, team: int, owner: int) -> Unit:
    stats = {"HP": 24, "STR": 14, "VIT": 12, "MAT": 14, "MDF": 12, "AGI": 10, "DEX": 16, "LUK": 10, "INT": 12}
    skills = [SKILLS[n] for n in random.sample(SKILL_NAMES, 4)]
    return Unit(key=key, owner_id=owner, name=f"U{key}", team=team, stats=stats,
                good="火", bad="水", weak="木", resist="雷", skills=skills)


class AutoIO:
    """全員をランダムに行動させるダミーの入出力"""

    def __init__(self, units):
        self.units = units

    def _pick(self, u: Unit):
        usable = [s for s in u.skills if u.can_use(s)]
        if not usable:
            return None
        s = random.choice(usable)
        target = None
        if s.scope == "enemy_one":
            enemies = [x for x in self.units if x.team != u.team and x.alive]
            target = random.choice(enemies) if enemies else None
        elif s.scope == "ally_one":
            allies = [x for x in self.units if x.team == u.team and x.alive]
            target = random.choice(allies) if allies else None
        return Action(skill=s, target=target, charge=("charge" in s.flags and random.random() < 0.3))

    async def begin_round(self, actors, turn):
        return {u.key: self._pick(u) for u in actors}

    async def choose(self, unit, extra):
        return self._pick(unit)

    async def say(self, text):
        pass

    async def pick_target(self, unit, enemies):
        return random.choice(enemies)


async def run_once(seed: int, mode: str) -> dict:
    random.seed(seed)
    units = [make_unit("1", 1, 1), make_unit("2", 1, 1), make_unit("3", 2, 2), make_unit("4", 2, 2)]
    io = AutoIO(units)
    result = await Battle(units, io, mode, max_turns=200).run()
    assert result["turns"] <= 200, "上限ターンを超えました"
    return result


async def main():
    engine_mod.LOG_LINE_DELAY_SEC = 0   # テストでは待ち時間をなくす
    engine_mod.LOG_ROUND_DELAY_SEC = 0
    results = {"simultaneous": 0, "alternating": 0}
    for seed in range(200):
        for mode in ("simultaneous", "alternating"):
            await run_once(seed, mode)
            results[mode] += 1
    print(f"OK: {results} の対戦がエラーなく終了しました")


if __name__ == "__main__":
    asyncio.run(main())
