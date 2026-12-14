"""戦闘ロジック（Discordに依存しない）。文言は messages.py、数値は config.py。"""
from __future__ import annotations

import asyncio
import math
import random
from dataclasses import dataclass, field
from typing import Optional, Protocol

from config import (
    SHEATHE_MULT,
    BURN_DAMAGE, CRIT_MULT, KNIFE_SLASH_CHANCE, LOG_LINE_DELAY_SEC, LOG_ROUND_DELAY_SEC,
    PARALYSIS_CHANCE, PARALYSIS_TURNS, SHOOT_CRIT_MULT, STOP_CHANCE,
)
from game.data import POWER_SINGLE, hp_of, MAGIC_ELEMENTS
from game.traits import TRAIT_CRIT, apply_hp_trait
from messages import text

TACKLE_CHARGED_POWER = POWER_SINGLE["大"]
ABSORB_RATE = 0.25          # 吸収：与えたダメージの25%を回復
ABSORB_CRIT_MULT = 2.0       # 吸収のクリティカル時は回復量200%


def skill_flags_of(skill) -> frozenset:
    return skill.flags


def attack_mult(value: int) -> float:
    return 1 + (value - 10) * 0.08


def defense_mult(value: int) -> float:
    return 20 / (10 + value)


@dataclass
class Action:
    skill: object                 # None の場合は「行動しない」
    target: Optional["Unit"] = None
    charge: bool = False


@dataclass
class Unit:
    key: str
    owner_id: int
    name: str
    team: int
    stats: dict
    good: str
    bad: str
    weak: str
    resist: str
    skills: list
    hp: int = 0
    hp_max: int = 0
    uses: dict = field(default_factory=dict)
    burn: int = 0
    sleep: bool = False
    paralysis: int = 0
    stun: int = 0
    slash: bool = False
    tekkeki: bool = False
    threat: int = 0
    charged: bool = False
    sheathe: bool = False
    pending_extra: bool = False
    goods: Optional[list] = None          # 得意属性（攻めの姿勢で2つになる）
    resists: Optional[list] = None        # 耐性属性（オールラウンダーでは群のすべて）
    trait: Optional[str] = None           # 特性
    agi_bonus: int = 0                    # ウォーミングアップ：ラウンドごとに加算されるAGI
    perm_turns: int = 0                   # 天然の治癒力：永続の状態異常が消えるまでの残り
    burn_double: bool = False             # 黒こげ：この火傷のダメージが2倍
    reflect: bool = False         # ディバイン・シールド：次の魔法攻撃を1回反射
    left: bool = False            # 退場済み（以後は敵の対象にもならず、行動もしない）
    taunt: int = 0                # 挑発（期限付き）：被ダメ+10%、敵の攻撃先が自分になる
    shackle: int = 0              # 足枷（期限付き）：AGIが0
    betray: int = 0               # 背信（期限付き）：祝福属性のスキルが使えない
    sleep_turns: int = 0          # 睡眠の残り（期限付き）
    slow: bool = False            # 鈍足（デバフ・永続）：AGI−3、重複しない
    guardian: bool = False        # 守護者の覚悟（バフ）：与ダメ−2.5%、被ダメ−5%
    haste_stacks: int = 0         # ヘイスト（バフ・期限付き）：重なるたびにAGI+3
    haste_turns: int = 0
    regen_turns: int = 0          # 再生（バフ・期限付き）：毎ラウンド最大HPの10%回復
    counter: bool = False         # カウンター（バフ）：このラウンドの間、次の物理攻撃を無効化して1.25倍で返す
    skip_next: bool = False       # カウンターを使ったため、次のターンは行動できない
    shadow: bool = False          # シャドーボクシング（バフ）：次の打撃攻撃のDEX+20
    first_guard: bool = False     # あれ、もう始まってます？：最初のターンだけ、攻撃を1回受けない

    def __post_init__(self):
        self.hp_max = apply_hp_trait(self.trait, hp_of(self.stats))
        self.hp = self.hp_max
        self.first_guard = self.trait == "あれ、もう始まってます？"
        self.uses = {s.name: s.uses for s in self.skills}
        if self.goods is None:
            self.goods = [self.good] if self.good else []
        if self.resists is None:
            self.resists = [self.resist] if self.resist else []

    @property
    def alive(self) -> bool:
        return self.hp > 0 and not self.left

    def statused(self) -> bool:
        return bool(self.burn or self.sleep or self.paralysis or self.stun or self.slash
                    or self.taunt or self.shackle or self.betray)

    def effective_agi(self) -> int:
        if self.shackle:
            return 0
        base = self.stats["AGI"] - (3 if self.slow else 0)
        if self.haste_turns:
            base += 3 * self.haste_stacks
        base += self.agi_bonus
        return max(0, base)

    def status_tags(self) -> list[str]:
        tags = []
        if self.burn:
            tags.append(f"火傷{self.burn}")
        if self.sleep:
            tags.append("睡眠")
        if self.paralysis:
            tags.append(f"麻痺{self.paralysis}")
        if self.stun:
            tags.append("硬直")
        if self.slash:
            tags.append("裂傷")
        if self.tekkeki:
            tags.append("鉄壁")
        if self.reflect:
            tags.append("ディバイン・シールド")
        if self.threat:
            tags.append(f"脅威{self.threat}")
        return tags

    def can_use(self, skill) -> bool:
        if skill.name not in self.uses:
            return False
        left = self.uses[skill.name]
        if left is not None and left <= 0:
            return False
        if self.betray and skill.element == "祝福":
            return False          # 背信：祝福属性のスキルが使えない
        if self.trait == "使徒" and skill.element != "祝福":
            return False          # 使徒：祝福属性以外は使えない
        if "apostle" in skill.flags and self.trait != "使徒":
            return False          # 使徒の技（リザレクションフィールド・サンクチュアリ）は使徒だけ
        if "charge" in skill.flags and self.statused():
            return False          # 状態異常時の飛び蹴りは使用不可
        return True

    def can_act_now(self) -> bool:
        return self.alive and not self.sleep and self.stun == 0


class BattleIO(Protocol):
    battle: object

    async def begin_round(self, actors: list, turn: int) -> Optional[dict]: ...
    async def choose(self, unit: Unit, extra: bool) -> Optional[Action]: ...
    async def say(self, text: str) -> None: ...
    async def pick_target(self, unit: Unit, enemies: list) -> Optional[Unit]: ...


class Battle:
    def __init__(self, units: list, io: BattleIO, mode: str, max_turns: Optional[int] = None):
        self.units = units
        self.io = io
        self.mode = mode                  # "simultaneous" / "alternating"
        self.max_turns = max_turns
        self.turn = 0
        self.logs: list[str] = []
        self.round_summary: list[str] = []   # 今ラウンドの行動の要約
        self.prev_summary: list[str] = []    # 前ラウンドの要約（行動の埋め込みに表示）
        self.end_reason: Optional[str] = None
        self.pending_sleep: list = []        # 木のクリティカル：夢魔の発動待ち（発動した人）
        self.curses: list = []               # 呪縛：{kind, caster, members}
        self.first_used_teams: set = set()   # 見様見真似：技を使ったチーム

    # ---------- ログ ----------
    def log(self, key: str, skill: Optional[str] = None, **values):
        self.logs.append(text(key, skill=skill, **values))

    def summarize(self, line: str):
        self.round_summary.append(line)

    async def flush(self):
        # 1行ずつ送り、行の間に待ち時間を入れる（ターンの区切りは長めに待つ）
        for line in self.logs:
            await self.io.say(line)
            await asyncio.sleep(LOG_ROUND_DELAY_SEC if line.startswith("━━") else LOG_LINE_DELAY_SEC)
        self.logs.clear()

    # ---------- 状態 ----------
    def alive_teams(self) -> set:
        return {u.team for u in self.units if u.alive}

    def ended(self) -> bool:
        return len(self.alive_teams()) <= 1

    async def leave(self, unit: Unit):
        """退場。以後は対象にもならず、行動もしない。"""
        if unit.left:
            return
        unit.left = True
        self.log("leave_done", user=unit.name)
        self.summarize(f"{unit.name}：退場")
        if self.ended() and self.end_reason is None:
            self.end_reason = "退場により決着"
        await self.flush()

    # ---------- 進行 ----------
    def _start_traits(self):
        """試合開始時に発動する特性"""
        for u in self.units:
            if u.trait != "飛ばしていこう！！！" or not u.alive:
                continue
            self.log("start_haste", user=u.name)
            for a in self.units:
                if a.team == u.team and a.alive:
                    a.haste_stacks += 1
                    a.haste_turns = 2          # 1ターン目と2ターン目
                    self.log("haste_gain", target=a.name)

    async def run(self) -> dict:
        self._start_traits()
        while not self.ended():
            if self.max_turns and self.turn >= self.max_turns:
                break
            self.turn += 1
            self.log("round_header", turn=self.turn)

            for u in [x for x in self.units if x.alive and x.burn]:
                dmg = BURN_DAMAGE * u.burn * (2 if u.burn_double else 1)
                self._raw_damage(u, dmg)
                self.log("burn_tick", user=u.name, damage=dmg, hp=u.hp)
                self.summarize(f"{u.name}：火傷 {dmg}")
            await self.flush()
            if self.ended():
                break

            actors = [u for u in self.units if u.can_act_now()]
            preset = await self.io.begin_round(actors, self.turn)   # 同時進行法のみ事前入力

            order = sorted([u for u in self.units if u.alive], key=lambda u: self._order_key(u, preset))
            for u in order:
                if self.ended():
                    break
                if u.alive:
                    await self._take_turn(u, preset)

            for u in self.units:          # 麻痺はラウンドごとに減少
                if u.paralysis:
                    u.paralysis -= 1
                # 期限付きの状態異常は、ラウンドの終わりに1ずつ減る
                for attr in ("taunt", "shackle", "betray"):
                    if getattr(u, attr):
                        setattr(u, attr, getattr(u, attr) - 1)
                if u.sleep_turns:
                    u.sleep_turns -= 1
                    if u.sleep_turns == 0:
                        u.sleep = False
                if u.regen_turns and u.alive:
                    heal = round(u.hp_max * 0.10)
                    before = u.hp
                    u.hp = min(u.hp_max, u.hp + heal)
                    self.log("regen_tick", user=u.name, heal=u.hp - before, hp=u.hp)
                    u.regen_turns -= 1
                if u.haste_turns:
                    u.haste_turns -= 1
                    if u.haste_turns == 0:
                        u.haste_stacks = 0
                for c in self._curses_of(u):
                    if c["kind"] == "衰弱" and u.alive:
                        dmg = round(u.hp_max * 0.10)
                        self._raw_damage(u, dmg)
                        self.log("curse_tick", user=u.name, damage=dmg, hp=u.hp)
                if u.perm_turns:
                    u.perm_turns -= 1
                    if u.perm_turns == 0:
                        u.burn = 0
                        u.burn_double = False
                        u.slash = False
                if u.trait == "ウォーミングアップ" and ("火" in u.goods or "火" in u.resists):
                    u.agi_bonus += 2
                u.counter = False
                u.first_guard = False
                if u.skip_next:
                    u.skip_next = False
                    u.stun = 1

            self.prev_summary = self.round_summary
            self.round_summary = []
        await self.flush()
        return self._result()

    def _order_key(self, u: Unit, preset: Optional[dict]):
        a = preset.get(u.key) if preset else None
        if a is not None and a.skill is not None and a.skill.scope == "self":
            tier = 0                       # 先制フェーズ：自分だけに効くスキルは、AGIに関係なく最初
        elif a is not None and a.skill is not None and "first" in a.skill.flags:
            tier = 1
        else:
            tier = 2
        return (tier, -u.effective_agi(), -u.stats["LUK"], random.random())

    async def _take_turn(self, u: Unit, preset: Optional[dict]):
        if u.sleep:
            self.log("skip_sleep", user=u.name)
            self.summarize(f"{u.name}：眠っていて動けず")
            await self.flush()
            return
        if u.stun:
            u.stun = 0
            if u.trait == "意地っ張り":
                dmg = max(1, round(POWER_SINGLE["極小"] * defense_mult(u.stats["VIT"])))
                dealt = self._hit(u, dmg)
                self.log("stun_hit", user=u.name, damage=dealt, hp=u.hp)
                self.summarize(f"{u.name}：意地っ張りで硬直せず、{dealt} ダメージ")
            else:
                self.log("skip_stun", user=u.name)
                self.summarize(f"{u.name}：硬直で動けず")
                await self.flush()
                return
        if u.paralysis and random.random() < PARALYSIS_CHANCE:
            self.log("skip_paralysis", user=u.name)
            self.summarize(f"{u.name}：麻痺で動けず")
            await self.flush()
            return

        action = preset.get(u.key) if preset is not None else await self.io.choose(u, False)
        if not u.alive:
            return
        if action is None:
            self.log("no_input", user=u.name)
            self.summarize(f"{u.name}：未入力（不発）")
            await self.flush()
            return

        while True:
            self._act(u, action)
            await self.flush()
            await self._process_pending()
            extra = u.pending_extra
            u.pending_extra = False
            if not extra or self.ended() or not u.alive:
                break
            self.log("extra_action", user=u.name)
            await self.flush()
            action = await self.io.choose(u, True)
            if action is None or not u.alive:
                break

    async def _process_pending(self):
        """クリティカルで発動する夢魔：発動したプレイヤーが、相手1人を選ぶ"""
        while self.pending_sleep:
            who = self.pending_sleep.pop(0)
            enemies = [e for e in self.units if e.team != who.team and e.alive]
            if not enemies:
                continue
            self.log("use", skill="夢魔", user=who.name)
            target = await self.io.pick_target(who, enemies)
            if target is None or target not in enemies:
                target = random.choice(enemies)     # 時間切れはランダム
            self._set_sleep(target)
            self.log("apply_sleep", target=target.name)
            await self.flush()

    def _act(self, u: Unit, action: Action):
        if action.skill is None:
            self.summarize(f"{u.name}：行動しない")
            return
        self._resolve(u, action)

    # ---------- 行動 ----------
    def _resolve(self, u: Unit, action: Action):
        s = action.skill
        if s.name not in u.uses:
            return
        if not u.can_use(s):
            self.log("cannot_use", skill=s.name, user=u.name)
            self.summarize(f"{u.name}：{s.name}（使えない）")
            return

        if "charge" in s.flags and action.charge:      # 飛び蹴りの助走
            if u.charged:
                return
            self._consume(u, s)
            u.charged = True
            self.log("charge", user=u.name)
            self.summarize(f"{u.name}：助走")
            return

        if s.scope == "enemy_one":
            taunted = [e for e in self.units if e.team != u.team and e.alive and e.taunt > 0]
            if taunted and (action.target is None or action.target not in taunted):
                action = Action(skill=action.skill, target=taunted[0], charge=action.charge)
        if s.scope == "ally_dead_one":
            if (action.target is None or action.target.alive or action.target.left
                    or action.target.team != u.team or self._has_curse(action.target, "神隠し")):
                self.log("miss_target", skill=s.name, user=u.name)
                self.summarize(f"{u.name}：{s.name}（不発）")
                return
        elif s.scope in ("enemy_one", "ally_one") and (action.target is None or not action.target.alive):
            self.log("miss_target", skill=s.name, user=u.name)
            self.summarize(f"{u.name}：{s.name}（不発）")
            return

        self._maybe_copy(u, s)
        targets = self._targets(u, s, action.target)
        self._consume(u, s)
        self.log("use", skill=s.name, user=u.name)
        total = 0

        if s.name == "納刀":
            u.sheathe = True
            self.log("sheathe_gain", user=u.name)
        elif s.name == "浄化":
            for t in targets:
                self._cleanse(t)
                self.log("cleanse", target=t.name)
        elif s.name == "守護":
            u.tekkeki = True
            self.log("tekkeki_gain", user=u.name)
        elif "reflect" in s.flags:
            u.reflect = True
            self.log("reflect_gain", user=u.name)
        elif s.name == "夢魔":
            for t in targets:
                self._set_sleep(t)
                self.log("apply_sleep", target=t.name)
        elif s.name == "ビーコンレイ":
            t = targets[0]
            self._set_timed(t, "taunt", 2)
            self.log("apply_taunt", target=t.name)
            if t is u:
                u.guardian = True
                self.log("guardian_gain", user=u.name)
        elif s.name in ("トラバサミ", "群衆縛鎖"):
            for t in targets:
                self._set_timed(t, "shackle", 1)
                self.log("apply_shackle", target=t.name)
        elif s.name == "教唆":
            for t in targets:
                self._set_timed(t, "betray", 1)
                self.log("apply_betray", target=t.name)
        elif s.name == "泥沼":
            for t in targets:
                if t.trait == "馬鹿は風邪をひかない":
                    self.log("immune", target=t.name)
                    continue
                t.slow = True
                self.log("apply_slow", target=t.name)
        elif s.name == "ディバインフィールド":
            for t in targets:
                t.reflect = True
                self.log("reflect_gain", user=t.name)
        elif s.name in ("ホーリーヘイスト", "セラフィックヘイスト"):
            turns = 3 if s.name == "ホーリーヘイスト" else 2
            for t in targets:
                t.haste_stacks += 1
                t.haste_turns = turns + 1
                self.log("haste_gain", target=t.name)
        elif s.name in ("ホーリーブレス", "セラフィックブレス", "ホーリーブレッシング", "セラフィックブレッシング"):
            amount = 25 if s.name in ("ホーリーブレス", "ホーリーブレッシング") else 50
            for t in targets:
                if not t.alive:
                    continue
                if self._has_curse(t, "不癒"):
                    self.log("heal_blocked", target=t.name)
                    continue
                before = t.hp
                t.hp = min(t.hp_max, t.hp + amount)
                self.log("heal_ally", target=t.name, heal=t.hp - before, hp=t.hp)
        elif s.name in ("ホーリーリザレクション", "セラフィックリザレクション"):
            rate = 0.25 if s.name == "ホーリーリザレクション" else 0.50
            t = targets[0]
            t.hp = max(1, round(t.hp_max * rate))
            t.sleep = False
            self.log("revive", target=t.name, hp=t.hp)
        elif s.name == "カウンター":
            u.counter = True
            u.skip_next = True
            self.log("counter_gain", user=u.name)
        elif s.name == "シャドーボクシング":
            u.shadow = True
            self.log("shadow_gain", user=u.name)
        elif s.name == "共鳴":
            t = targets[0]
            self._add_curse("衰弱", u, [u, t])
            self.log("apply_curse", user=u.name, target=t.name)
        elif s.name == "儀式中断":
            before = len(self.curses)
            self.curses = [c for c in self.curses if c["caster"] != u.key]
            self.log("curse_cleared", user=u.name, count=before - len(self.curses))
        elif s.name == "睡魔":
            t = targets[0]
            chance = 25 + 2.5 * u.stats["LUK"]
            if random.random() * 100 < chance:
                self._set_sleep(t)
                self.log("apply_sleep", target=t.name)
            else:
                self.log("sleep_failed", target=t.name)
        elif "dispel_enemy" in skill_flags_of(s):
            for t in targets:
                t.reflect = False
                t.counter = False
                t.sheathe = False
                self.log("dispel", target=t.name)
        elif "revive_team" in skill_flags_of(s):
            # 戦闘不能の味方も含め、チーム全員を最大HPの50%にする（神隠しの呪縛の味方は蘇生しない）
            for a in self.units:
                if a.team != u.team or a.left:
                    continue
                if not a.alive and self._has_curse(a, "神隠し"):
                    continue
                a.hp = max(1, round(a.hp_max * 0.50))
                a.sleep = False
                self.log("revive", target=a.name, hp=a.hp)
        elif "sanctuary" in skill_flags_of(s):
            for a in self.units:
                if a.team != u.team or not a.alive:
                    continue
                self._cleanse(a)
                a.slow = False
                before = a.hp
                a.hp = min(a.hp_max, a.hp + round(a.hp_max * 0.50))
                self.log("heal_ally", target=a.name, heal=a.hp - before, hp=a.hp)
                a.reflect = True
                a.regen_turns = 2
                a.haste_stacks += 1
                a.haste_turns = 2 + 1
            for e in self.units:
                if e.team != u.team and e.alive:
                    e.reflect = False
                    e.counter = False
                    e.sheathe = False
            for k in u.uses:
                u.uses[k] = 0            # サンクチュアリを使ったキャラは、以降すべての技が使えない
            self.log("sanctuary", user=u.name)
        elif s.name == "リジェネフィールド":
            for t in targets:
                t.regen_turns = 3
                self.log("regen_gain", target=t.name)
        elif "knife" in s.flags:
            for t in targets:
                if self._dodge_first(t):
                    continue
                if random.random() < KNIFE_SLASH_CHANCE:
                    t.slash = True
                    self.log("apply_slash", target=t.name)
                else:
                    self.log("slash_failed")
        else:
            for _ in range(s.hits):
                for t in targets:
                    if not t.alive:
                        continue
                    dealt = self._strike(u, t, s)
                    total += dealt
                    if dealt > 0 and "stop_chance" in s.flags and random.random() < STOP_CHANCE:
                        t.stun = 1
                        self.log("stop_hit", target=t.name)

        names = "・".join(t.name for t in targets) if targets else ""
        line = f"{u.name}：{s.name}"
        if names and s.power:
            line += f" → {names} {total}"
        self.summarize(line)

    def _targets(self, u: Unit, s, target: Optional[Unit]) -> list:
        if s.scope == "self":
            return [u]
        if s.scope == "enemy_all":
            return [e for e in self.units if e.team != u.team and e.alive]
        if s.scope == "ally_all":
            return [a for a in self.units if a.team == u.team and a.alive]
        if s.scope == "ally_dead_one":
            return [target]
        if s.scope in ("enemy_one", "ally_one"):
            return [target]
        return []

    def _consume(self, u: Unit, s):
        if u.uses[s.name] is not None:
            u.uses[s.name] -= 1

    def _dodge_first(self, t: Unit) -> bool:
        if not t.first_guard:
            return False
        t.first_guard = False
        self.log("first_guard", target=t.name)
        return True

    @staticmethod
    def _ibushi(u: Unit, s) -> bool:
        return u.trait == "いぶし銀" and s.kind == "magic" and s.element in MAGIC_ELEMENTS

    def _crit_chance(self, u: Unit, s) -> float:
        if self._ibushi(u, s):
            return 0.0
        dex = u.stats["DEX"] + (50 if "dash50" in s.flags else 0)
        if u.shadow and s.kind == "phys" and s.element == "打撃":
            dex += 20                       # シャドーボクシング：次の打撃のDEX+20
        rate = dex / 2                       # DEX ÷ 2（%）
        if u.trait in TRAIT_CRIT and TRAIT_CRIT[u.trait][0] == s.element:
            rate += TRAIT_CRIT[u.trait][1]   # 属性のクリティカル率アップ（特性）
        if s.element == "射撃":
            rate *= 2 ** u.threat            # 脅威の命中率：射撃のクリティカル率が2倍ずつ
        return min(100.0, rate) / 100

    def _strike(self, u: Unit, t: Unit, s) -> int:
        if self._dodge_first(t):
            return 0
        phys = s.kind == "phys"
        base = TACKLE_CHARGED_POWER if ("charge" in s.flags and u.charged) else s.power
        if "half" in s.flags:
            base = math.ceil(base / 2)

        atk = attack_mult(u.stats["STR" if phys else "MAT"])
        dfn = defense_mult(t.stats["VIT" if phys else "MDF"])
        el_a = 1.15 if s.element in u.goods else (0.9 if s.element == u.bad else 1.0)
        el_d = 1.3 if s.element == t.weak else (0.8 if s.element in t.resists else 1.0)

        crit = random.random() < self._crit_chance(u, s)
        mult = 1.0
        if crit and phys:
            mult *= CRIT_MULT
        if crit and s.element == "射撃":
            mult *= SHOOT_CRIT_MULT
        if s.element == "斬撃":
            if t.slash:
                mult *= 1.5
            if u.sheathe:
                mult *= SHEATHE_MULT
                u.sheathe = False

        if self._ibushi(u, s):
            mult *= 1.1                       # いぶし銀：基本魔法のダメージ+10%
        if t.taunt:
            mult *= 1.1                       # 挑発中は被ダメージ+10%
        if u.guardian:
            mult *= 0.975                     # 守護者の覚悟：与ダメ−2.5%
        if t.guardian:
            mult *= 0.95                      # 守護者の覚悟：被ダメ−5%
        dmg = max(1, round(base * atk * dfn * el_a * el_d * mult))

        # 反射：魔法攻撃（基礎・吸収）を、1回だけ攻撃側に返す（物理は対象外）
        is_magic = s.kind in ("magic", "special") and s.power > 0
        if t.reflect and is_magic:
            t.reflect = False                      # 1回だけ反射（複数回攻撃は1回目だけ）
            self.log("reflect", target=t.name, damage=dmg)
            # 反射されたダメージは、攻撃したキャラだけが受ける
            back_dealt = self._hit(u, dmg)
            if back_dealt:
                self.log("hit", target=u.name, damage=back_dealt, hp=u.hp)
                if "absorb" in s.flags:            # 吸収の回復は、反射した側（シールドの持ち主）が得る
                    heal = round(back_dealt * ABSORB_RATE * (ABSORB_CRIT_MULT if crit else 1.0))
                    before = t.hp
                    t.hp = min(t.hp_max, t.hp + heal)
                    self.log("absorb", user=t.name, heal=t.hp - before, hp=t.hp)
            if crit:
                self.log("crit", skill=s.name, user=t.name)
                # 反射した側（シールドの持ち主）がクリティカルを成功させたのと同じ処理
                self._crit_effect(t, u, s)
            return 0

        if t.counter and phys:
            t.counter = False
            t.skip_next = False              # カウンターが成功したら、次のターンの硬直はなし
            back = round(dmg * 1.25)
            self.log("counter", target=t.name, damage=back)
            back_dealt = self._hit(u, back)
            if back_dealt:
                self.log("hit", target=u.name, damage=back_dealt, hp=u.hp)
            return 0
        if u.shadow and phys and s.element == "打撃":
            u.shadow = False
        if crit:
            self.log("crit", skill=s.name, user=u.name)
        dealt = self._hit(t, dmg)
        if dealt:
            self.log("hit", target=t.name, damage=dealt, hp=t.hp)
        if dealt and "absorb" in s.flags:
            heal = round(dealt * ABSORB_RATE * (ABSORB_CRIT_MULT if crit else 1.0))
            before = u.hp
            u.hp = min(u.hp_max, u.hp + heal)
            self.log("absorb", user=u.name, heal=u.hp - before, hp=u.hp)
        if crit:
            self._crit_effect(u, t, s)
        return dealt

    def _hit(self, t: Unit, dmg: int) -> int:
        if t.tekkeki and t.hp - dmg <= 0:
            t.tekkeki = False
            self.log("tekkeki", target=t.name)
            return 0
        dealt = min(dmg, t.hp)
        t.hp -= dealt
        t.sleep = False
        return dealt

    def _raw_damage(self, t: Unit, dmg: int):
        t.hp = max(0, t.hp - dmg)
        t.sleep = False

    def _cleanse(self, t: Unit):
        """状態異常を全部消す（デバフの鈍足は消さない）"""
        t.burn = 0
        t.sleep = False
        t.sleep_turns = 0
        t.paralysis = 0
        t.stun = 0
        t.slash = False
        t.taunt = 0
        t.shackle = 0
        t.betray = 0

    def _set_timed(self, t: Unit, attr: str, turns: int):
        """期限付きの状態異常。ラウンド中に付けたとき、そのラウンドの終わりも1回含めて、turns ラウンド続く"""
        setattr(t, attr, turns + 1)

    def _apply_perm(self, t: Unit):
        """天然の治癒力の持ち主が永続の状態異常を受けたら、2ラウンドで消える期限を付ける"""
        if t.trait == "天然の治癒力" and not t.perm_turns:
            t.perm_turns = 2

    def _plasma(self, target: Unit, kind: str):
        """プラズマスパーク：敵が麻痺なら火傷を、火傷なら麻痺を付ける（再帰はしない）"""
        if not target.alive:
            return
        holders = [h for h in self.units if h.alive and h.trait == "プラズマスパーク" and h.team != target.team]
        if not holders:
            return
        if kind == "paralysis":
            target.burn += 1
            self._apply_perm(target)
            self.log("plasma", target=target.name, kind="火傷")
        else:
            target.paralysis += PARALYSIS_TURNS
            self.log("plasma", target=target.name, kind="麻痺")

    def _maybe_copy(self, u: Unit, s):
        """見様見真似：相手チームが最初に使った技を、持ち主がこの試合の間、覚える"""
        if u.team in self.first_used_teams:
            return
        self.first_used_teams.add(u.team)
        for h in self.units:
            if h.team != u.team and h.trait == "見様見真似" and s.name not in h.uses:
                h.skills.append(s)
                h.uses[s.name] = s.uses
                self.log("copy_skill", user=h.name, skill=s.name)

    def _add_curse(self, kind: str, caster: Unit, members: list):
        self.curses.append({"kind": kind, "caster": caster.key, "members": {m.key for m in members}})

    def _curses_of(self, u: Unit) -> list:
        return [c for c in self.curses if u.key in c["members"]]

    def _has_curse(self, u: Unit, kind: str) -> bool:
        return any(c["kind"] == kind for c in self._curses_of(u))

    def _set_sleep(self, t: Unit):
        t.sleep = True
        t.sleep_turns = 3 + 1

    def _crit_effect(self, u: Unit, t: Unit, s):
        """属性ごとのクリティカル時効果（仕様書 v2.3）"""
        el = s.element
        if el == "火":
            t.burn += 1
            if u.trait == "黒こげ":
                t.burn_double = True
            self._apply_perm(t)
            self.log("apply_burn", target=t.name)
            self._plasma(t, "burn")
        elif el == "水":
            # 浄化を発動（味方全体の状態異常とデバフを解除）
            self.log("use", skill="浄化", user=u.name)
            allies = [a for a in self.units if a.team == u.team and a.alive]
            for a in allies:
                self._cleanse(a)
            self.log("cleanse_all")
            if u.trait == "湧き水":
                for a in allies:
                    a.regen_turns = 3
                    self.log("regen_gain", target=a.name)
            elif u.trait == "通り水":
                for a in allies:
                    a.haste_stacks += 1
                    a.haste_turns = 2 + 1
                    self.log("haste_gain", target=a.name)
        elif el == "木":
            self.pending_sleep.append(u)     # 発動はこの行動のあと、発動したプレイヤーが対象を選ぶ
        elif el == "風":
            u.pending_extra = True
            self.log("extra_gain", user=u.name)
            if u.trait == "かまいたち" and t.alive:
                t.slash = True
                self._apply_perm(t)
                self.log("apply_slash", target=t.name)
        elif el == "土":
            u.tekkeki = True
            self.log("tekkeki_gain", user=u.name)
        elif el == "雷":
            t.paralysis += PARALYSIS_TURNS + (2 if u.trait == "後引く痺れ" else 0)
            self.log("apply_paralysis", target=t.name)
            self._plasma(t, "paralysis")
        elif el == "打撃":
            t.stun = 1
            self.log("apply_stun", target=t.name)
        elif el == "斬撃":
            t.slash = True
            self._apply_perm(t)
            self.log("apply_slash", target=t.name)
        elif el == "射撃":
            u.threat += 1
            self.log("threat_gain", user=u.name, stack=u.threat)

    # ---------- 結果 ----------
    def _result(self) -> dict:
        teams = self.alive_teams()
        if len(teams) == 1:
            return {"winner": teams.pop(), "reason": self.end_reason or "全滅", "turns": self.turn}
        if not teams:
            return {"winner": None, "reason": self.end_reason or "相打ち", "turns": self.turn}

        def score(team: int):
            alive = [u for u in self.units if u.team == team and u.alive]
            return (len(alive), sum(u.hp for u in alive))

        a, b = score(1), score(2)
        winner = 1 if a > b else (2 if b > a else None)
        return {"winner": winner, "reason": "上限ターン（生存人数 → HP合計）", "turns": self.turn}
