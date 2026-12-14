"""募集・対戦セットアップ・行動の受付・対戦の進行（Discord側）"""
import asyncio
import random
import traceback

import discord

from config import (
    SHEATHE_MULT,
    ALTERNATING_INPUT_SEC, CHANNEL_CLOSE_DELAY_SEC, RECRUIT_TIMEOUT_SEC,
    SIMULTANEOUS_INPUT_SEC,
)
from game.data import SKILLS
from game.engine import Action, Battle, Unit
from game.traits import TRAIT_STAT_BONUS, skill_cost
from messages import DEFAULT as M, text
from ephemeral import send_ephemeral

IN_USE: set[int] = set()            # 募集中・対戦中のキャラID（二重使用防止）
CLOSED_CHANNELS: set[int] = set()   # 削除済み・削除予定の進行チャンネル
MODE_NAMES = {"simultaneous": "同時進行法", "alternating": "交互進行法"}
COLOR = 0xE67E22


async def _err(i: discord.Interaction, msg: str):
    await send_ephemeral(i, msg)


def build_unit(cid: int, rec: dict, owner_id: int, team: int) -> Unit:
    stats = dict(rec["stats"])
    trait = rec.get("trait")
    for key, value in TRAIT_STAT_BONUS.get(trait, {}).items():
        stats[key] = stats.get(key, 10) + value
    goods = [g for g in (rec.get("good"), rec.get("good2")) if g]   # オールラウンダーは得意属性なし
    resist = rec["resist"]
    resists = [r for r in (resist if isinstance(resist, list) else [resist]) if r]
    return Unit(
        key=str(cid), owner_id=owner_id, name=rec["name"], team=team, stats=stats,
        good=rec["good"], bad=rec["bad"], weak=rec["weak"], resist=resists[0] if resists else None,
        skills=[SKILLS[n] for n in rec["skills"]],
        goods=goods, resists=resists, trait=trait,
    )


async def delete_channel(channel):
    if channel.id in CLOSED_CHANNELS:
        return
    CLOSED_CHANNELS.add(channel.id)
    try:
        await channel.delete(reason="対戦の進行チャンネルを終了")
    except discord.HTTPException:
        pass


# ---------- 進行チャンネルの終了 ----------
class CloseView(discord.ui.View):
    def __init__(self, channel, host_id: int):
        super().__init__(timeout=CHANNEL_CLOSE_DELAY_SEC + 5)
        self.channel = channel
        self.host_id = host_id

    @discord.ui.button(label=M["btn_close_now"], style=discord.ButtonStyle.danger)
    async def close_now(self, i: discord.Interaction, b):
        if i.user.id != self.host_id:
            return await _err(i, "募集者のみ閉じられます")
        await send_ephemeral(i, M["channel_closed"])
        await delete_channel(self.channel)
        self.stop()


async def finish_channel(channel, host_id: int, own: bool):
    if not own:
        await channel.send("対戦が終了しました。")
        return
    await channel.send(
        M["channel_close_notice"].format(seconds=CHANNEL_CLOSE_DELAY_SEC),
        view=CloseView(channel, host_id),
    )
    await asyncio.sleep(CHANNEL_CLOSE_DELAY_SEC)
    await delete_channel(channel)


# ---------- キャラ選択 ----------
class CharPick(discord.ui.View):
    def __init__(self, chars: list, on_pick):
        super().__init__(timeout=180)
        opts = [discord.SelectOption(label=rec["name"][:100], value=str(cid),
                                     description=f"スキル{len(rec['skills'])}個")
                for cid, rec in chars[:25]]
        sel = discord.ui.Select(placeholder="キャラを選択", options=opts)

        async def cb(i: discord.Interaction):
            await on_pick(i, int(sel.values[0]))
            self.stop()

        sel.callback = cb
        self.add_item(sel)


# ---------- 募集 ----------
class Recruit:
    def __init__(self, storage, channel, host_id: int, size: int, mode: str, max_turns: int | None):
        self.storage = storage
        self.channel = channel          # 募集チャンネル
        self.host_id = host_id
        self.size = size
        self.mode = mode
        self.max_turns = max_turns
        self.entries: list[dict] = []
        self.message: discord.Message | None = None
        self.closed = False
        self.started = False
        self.view = RecruitView(self)

    def team_members(self, team: int) -> list:
        return [e for e in self.entries if e["team"] == team]

    def full(self) -> bool:
        return all(len(self.team_members(t)) >= self.size for t in (1, 2))

    def embed(self) -> discord.Embed:
        turns = f"{self.max_turns}ターン" if self.max_turns else "無制限"
        e = discord.Embed(
            title=f"⚔ 対戦募集 {self.size}v{self.size}",
            description=(f"進行：{MODE_NAMES[self.mode]}　／　上限：{turns}\n"
                         f"参加ボタンでパーティを選べます（{RECRUIT_TIMEOUT_SEC // 60}分で自動的に取り消されます）"),
            color=COLOR,
        )
        for team in (1, 2):
            lines = []
            for en in self.team_members(team):
                rec = self.storage.get(en["char_id"])[1]
                lines.append(f"<@{en['user_id']}> のキャラ「{rec['name']}」")
            lines += ["（空き）"] * (self.size - len(lines))
            e.add_field(name=f"パーティ{team}", value="\n".join(lines), inline=True)
        return e

    async def refresh(self):
        if self.message is not None:
            await self.message.edit(embed=self.embed(), view=None if self.closed else self.view)

    async def add_entry(self, user_id: int, cid: int, team: int):
        self.entries.append({"user_id": user_id, "char_id": cid, "team": team})
        IN_USE.add(cid)

    async def request_join(self, i: discord.Interaction, team: int):
        if self.closed:
            return await _err(i, "この募集は終了しています")
        if any(e["user_id"] == i.user.id and e["team"] != team for e in self.entries):
            return await _err(i, "チーム1とチーム2は掛け持ちできません（参加中のチームに入れてください）")
        if len(self.team_members(team)) >= self.size:
            return await _err(i, "そのパーティは満員です")
        chars = [(cid, rec) for cid, rec in self.storage.list_by_owner(i.user.id) if cid not in IN_USE]
        if not chars:
            return await _err(i, "使えるキャラがいません（未使用のキャラが必要です）")
        pick = CharPick(chars, self._make_join(team))
        await send_ephemeral(i, "参加させるキャラを選んでください", view=pick)

    def _make_join(self, team: int):
        async def on_pick(i: discord.Interaction, cid: int):
            if self.storage.get_owned(cid, i.user.id) is None:
                return await i.response.edit_message(content="そのキャラは参加できません（持ち主が違います）", view=None)
            if (self.closed or cid in IN_USE or len(self.team_members(team)) >= self.size
                    or any(e["user_id"] == i.user.id and e["team"] != team for e in self.entries)):
                return await i.response.edit_message(content="参加できませんでした（満員・使用中・掛け持ちなど）", view=None)
            await self.add_entry(i.user.id, cid, team)
            await i.response.edit_message(content="✅ 参加しました！", view=None)
            await self.refresh()
            if self.full():
                asyncio.create_task(self.start())
        return on_pick

    async def _open_progress_channel(self, units: list):
        """対戦専用の進行チャンネル（全員が閲覧可。書き込みは参加プレイヤーだけ）"""
        guild = self.channel.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=True, send_messages=False, read_message_history=True),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True),
        }
        for u in units:
            overwrites[discord.Object(id=u.owner_id)] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True)
        try:
            ch = await guild.create_text_channel(
                f"対戦-{random.randint(1000, 9999)}", overwrites=overwrites,
                category=self.channel.category, reason="対戦の進行チャンネル")
            return ch, True
        except discord.HTTPException:
            await self.channel.send(text("channel_fallback"))
            return self.channel, False

    async def start(self):
        if self.started:
            return
        self.started = True
        self.closed = True
        await self.refresh()

        units = []
        for team in (1, 2):
            for en in self.team_members(team):
                _, rec = self.storage.get(en["char_id"])
                units.append(build_unit(en["char_id"], rec, en["user_id"], team))

        progress, own = await self._open_progress_channel(units)
        io = DiscordBattleIO(progress, self.mode, units)
        battle = Battle(units, io, self.mode, self.max_turns)
        io.battle = battle
        result = None
        try:
            mentions = " ".join(dict.fromkeys(f"<@{u.owner_id}>" for u in units))
            await io.say(f"{mentions}\n{text('battle_start', mode=MODE_NAMES[self.mode])}")
            result = await battle.run()
        except Exception:
            traceback.print_exc()
            await progress.send("⚠ 対戦中にエラーが起きて中断しました（管理者に連絡してください）")
        finally:
            for en in self.entries:
                IN_USE.discard(en["char_id"])

        if result is not None:
            try:
                self.storage.record_match(
                    self.channel.guild.id, self.mode, result["winner"], result["reason"], result["turns"],
                    [{"char_id": int(u.key), "owner_id": u.owner_id, "team": u.team, "left": u.left,
                      "hp_end": u.hp, "hp_max": u.hp_max} for u in units])
            except Exception:
                traceback.print_exc()
            embed = result_embed(result, units, progress)
            if own:
                await progress.send(embed=embed)     # 進行チャンネルにも結果を残す
            await self.channel.send(embed=embed)     # 募集チャンネルには必ず送る
        await finish_channel(progress, self.host_id, own)

    async def close(self, reason: str):
        if self.started or self.closed:
            return
        self.closed = True
        for en in self.entries:
            IN_USE.discard(en["char_id"])
        self.view.stop()
        if self.message is not None:
            await self.message.edit(content=f"❌ {reason}", embed=None, view=None)


class RecruitView(discord.ui.View):
    def __init__(self, recruit: Recruit):
        super().__init__(timeout=RECRUIT_TIMEOUT_SEC)
        self.r = recruit

    async def on_timeout(self):
        await self.r.close(f"募集の期限（{RECRUIT_TIMEOUT_SEC // 60}分）が過ぎたため取り消しました")

    @discord.ui.button(label="パーティ1に参加", style=discord.ButtonStyle.primary)
    async def join1(self, i, b):
        await self.r.request_join(i, 1)

    @discord.ui.button(label="パーティ2に参加", style=discord.ButtonStyle.primary)
    async def join2(self, i, b):
        await self.r.request_join(i, 2)

    @discord.ui.button(label="取り消し", style=discord.ButtonStyle.danger)
    async def cancel(self, i, b):
        if i.user.id != self.r.host_id:
            return await _err(i, "募集者のみ取り消せます")
        await send_ephemeral(i, "募集を取り消しました")
        await self.r.close("募集者が取り消しました")


# ---------- 対戦セットアップ（ephemeral） ----------
class TurnModal(discord.ui.Modal, title="最大ターン数"):
    value_input = discord.ui.TextInput(label="ターン数（1以上の整数）", placeholder="例: 15", max_length=3)

    def __init__(self, setup: "BattleSetupView"):
        super().__init__()
        self.setup = setup

    async def on_submit(self, i: discord.Interaction):
        try:
            n = int(self.value_input.value)
        except ValueError:
            return await _err(i, "整数で入力してください")
        if n < 1:
            return await _err(i, "1以上で入力してください")
        self.setup.turns = n
        self.setup._refresh()
        await send_ephemeral(i, f"最大ターンを {n} に設定しました")


class BattleSetupView(discord.ui.View):
    def __init__(self, storage, user_id: int, chars: list, channel):
        super().__init__(timeout=600)
        self.storage = storage
        self.user_id = user_id
        self.channel = channel
        self.char_id: int | None = None
        self.size = 1
        self.mode = "simultaneous"
        self.turns = 0

        self.char_sel = discord.ui.Select(
            custom_id="char", placeholder="使うキャラを選択", row=0,
            options=[discord.SelectOption(label=rec["name"][:100], value=str(cid)) for cid, rec in chars[:25]],
        )
        self.size_sel = discord.ui.Select(
            custom_id="size", placeholder="人数", row=1,
            options=[discord.SelectOption(label="1v1", value="1"),
                     discord.SelectOption(label="2v2", value="2"),
                     discord.SelectOption(label="3v3", value="3"),
                     discord.SelectOption(label="4v4", value="4"),
                     discord.SelectOption(label="5v5", value="5")],
        )
        self.mode_sel = discord.ui.Select(
            custom_id="mode", placeholder="進行方式", row=2,
            options=[discord.SelectOption(label=f"同時進行法（入力{SIMULTANEOUS_INPUT_SEC // 60}分{SIMULTANEOUS_INPUT_SEC % 60}秒）", value="simultaneous"),
                     discord.SelectOption(label=f"交互進行法（1キャラ{ALTERNATING_INPUT_SEC}秒）", value="alternating")],
        )
        self.turn_sel = discord.ui.Select(
            custom_id="turn", placeholder="最大ターン", row=3,
            options=[discord.SelectOption(label="無制限", value="0"),
                     discord.SelectOption(label="10ターン", value="10"),
                     discord.SelectOption(label="20ターン", value="20"),
                     discord.SelectOption(label="30ターン", value="30"),
                     discord.SelectOption(label="カスタム（入力）", value="custom")],
        )
        for s in (self.char_sel, self.size_sel, self.mode_sel, self.turn_sel):
            s.callback = self.on_select
            self.add_item(s)
        self._refresh()
        post = discord.ui.Button(label="募集する", style=discord.ButtonStyle.success, row=4)
        post.callback = self.on_post
        self.add_item(post)

    def _refresh(self):
        """選択メニューの表示を、今の選択に合わせる（選んだ内容が見えるように）"""
        char_name = self.storage.get(self.char_id)[1]["name"] if self.char_id is not None else None
        self.char_sel.placeholder = f"キャラ：{char_name}" if char_name else "使うキャラを選択"
        self.size_sel.placeholder = f"人数：{self.size}v{self.size}"
        self.mode_sel.placeholder = f"進行：{MODE_NAMES[self.mode]}"
        self.turn_sel.placeholder = f"最大ターン：{self.turns}ターン" if self.turns else "最大ターン：無制限"
        for opt in self.char_sel.options:
            opt.default = opt.value == str(self.char_id)
        for opt in self.size_sel.options:
            opt.default = opt.value == str(self.size)
        for opt in self.mode_sel.options:
            opt.default = opt.value == self.mode
        for opt in self.turn_sel.options:
            opt.default = opt.value == str(self.turns)

    def summary(self) -> str:
        char = "未選択"
        if self.char_id is not None:
            char = self.storage.get(self.char_id)[1]["name"]
        turns = f"{self.turns}ターン" if self.turns else "無制限"
        return (f"キャラ：**{char}** ／ 人数：**{self.size}v{self.size}** ／ "
                f"進行：**{MODE_NAMES[self.mode]}** ／ 上限：**{turns}**\n募集する場合は「募集する」を押してください")

    async def on_select(self, i: discord.Interaction):
        cid = i.data["custom_id"]
        v = i.data["values"][0]
        if cid == "char":
            self.char_id = int(v)
        elif cid == "size":
            self.size = int(v)
        elif cid == "mode":
            self.mode = v
        elif cid == "turn":
            if v == "custom":
                return await i.response.send_modal(TurnModal(self))
            self.turns = int(v)
        self._refresh()
        await i.response.edit_message(content=self.summary(), view=self)

    async def on_post(self, i: discord.Interaction):
        if self.char_id is None:
            return await _err(i, "キャラを選んでください")
        if self.storage.get_owned(self.char_id, i.user.id) is None:
            return await _err(i, "そのキャラは使えません（持ち主が違います）")
        if self.char_id in IN_USE:
            return await _err(i, "そのキャラは別の対戦で使用中です")
        if self.channel is None:
            return await _err(i, "募集チャンネルが設定されていません（管理者が /募集チャンネル設定 を実行してください）")
        recruit = Recruit(self.storage, self.channel, i.user.id, self.size, self.mode, self.turns or None)
        await recruit.add_entry(i.user.id, self.char_id, 1)
        recruit.message = await self.channel.send(embed=recruit.embed(), view=recruit.view)
        await send_ephemeral(i, f"✅ 募集を投稿しました！\n{recruit.message.jump_url}")
        self.stop()


async def open_battle_setup(i: discord.Interaction, storage, channel):
    chars = [(cid, rec) for cid, rec in storage.list_by_owner(i.user.id) if cid not in IN_USE]
    if not chars:
        return await _err(i, "使えるキャラがいません。先に「キャラ作成」でキャラを作ってください")
    view = BattleSetupView(storage, i.user.id, chars, channel)
    await send_ephemeral(i, content=view.summary(), view=view)


# ---------- 行動の埋め込み（ターンごとに送り直す） ----------
class LeaveConfirm(discord.ui.View):
    def __init__(self, io: "DiscordBattleIO", units: list):
        super().__init__(timeout=60)
        self.io = io
        self.units = units

    @discord.ui.button(label=M["btn_leave_yes"], style=discord.ButtonStyle.danger)
    async def yes(self, i: discord.Interaction, b):
        await i.response.edit_message(content="退場しました", view=None)
        for u in self.units:
            await self.io.leave(u)
        self.stop()

    @discord.ui.button(label=M["btn_leave_no"], style=discord.ButtonStyle.secondary)
    async def no(self, i: discord.Interaction, b):
        await i.response.edit_message(content="やめました", view=None)
        self.stop()


class TurnPrompt(discord.ui.View):
    """行動の埋め込みに付くボタン（行動を選ぶ・退出）"""

    def __init__(self, io: "DiscordBattleIO", units: list, fut, timeout: float):
        super().__init__(timeout=timeout)
        self.io = io
        self.units = units
        self.fut = fut

    @discord.ui.button(label=M["btn_act"], style=discord.ButtonStyle.primary)
    async def act(self, i: discord.Interaction, b):
        mine = [u for u in self.units if u.owner_id == i.user.id and u.alive]
        if not mine:
            return await _err(i, "あなたが操作するキャラではありません")
        if self.fut is not None and self.fut.done():
            return await _err(i, "この行動は受付を終了しています")
        menu = OwnerMenu(self.io, mine, self.fut)
        await send_ephemeral(i, content=menu.summary(), view=menu)

    @discord.ui.button(label=M["btn_leave"], style=discord.ButtonStyle.danger)
    async def leave(self, i: discord.Interaction, b):
        mine = [u for u in self.io.units if u.owner_id == i.user.id and not u.left]
        if not mine:
            return await _err(i, "この試合の参加者ではありません")
        if self.io.battle is None or self.io.battle.ended():
            return await _err(i, "試合は終了しています")
        text = f"{M['leave_confirm']}\n（あなたのキャラ{len(mine)}体が全員退場します）"
        await send_ephemeral(i, text, view=LeaveConfirm(self.io, mine))


class PickTargetView(discord.ui.View):
    """夢魔の対象を、発動したプレイヤーだけが選べる"""

    def __init__(self, enemies: list, owner_id: int, fut):
        super().__init__(timeout=ALTERNATING_INPUT_SEC + 5)
        self.owner_id = owner_id
        self.fut = fut
        sel = discord.ui.Select(
            placeholder="夢魔の対象を選んでください",
            options=[discord.SelectOption(label=e.name, description=f"HP {e.hp}/{e.hp_max}", value=e.key)
                     for e in enemies[:25]],
        )
        sel.callback = self.on_pick
        self.enemies = {e.key: e for e in enemies}
        self.add_item(sel)

    async def on_pick(self, i: discord.Interaction):
        if i.user.id != self.owner_id:
            return await _err(i, "この選択はあなたの番ではありません")
        target = self.enemies.get(i.data["values"][0])
        if not self.fut.done():
            self.fut.set_result(target)
        await i.response.edit_message(content=f"対象：{target.name}", view=None)
        self.stop()


class OwnerMenu(discord.ui.View):
    def __init__(self, io: "DiscordBattleIO", units: list, fut):
        super().__init__(timeout=300)
        self.io = io
        self.units = units
        self.fut = fut
        self.idx = 0
        self.skill = None
        self.target = None
        self.charge = False
        self.render()

    @property
    def unit(self) -> Unit:
        return self.units[self.idx]

    def summary(self) -> str:
        return f"行動を選択中：**{self.unit.name}**（{self.idx + 1}/{len(self.units)}）"

    def render(self):
        self.clear_items()
        u = self.unit
        opts = [discord.SelectOption(label="行動しない", value="__none__", default=self.skill is None)]
        for s in u.skills:
            if u.can_use(s):
                opts.append(discord.SelectOption(
                    label=s.name, description=s.describe(skill_cost(self.unit.trait, s))[:100], value=s.name,
                    default=(self.skill is not None and self.skill.name == s.name)))
        sel = discord.ui.Select(custom_id=f"skill:{self.idx}", placeholder=f"{u.name}：技を選択", options=opts[:25], row=0)
        sel.callback = self.on_select
        self.add_item(sel)

        if self.skill is not None and "charge" in self.skill.flags and not u.charged:
            ch = discord.ui.Select(
                custom_id=f"charge:{self.idx}", placeholder="通常攻撃 / 助走をつける", row=1,
                options=[discord.SelectOption(label="通常攻撃", value="0", default=not self.charge),
                         discord.SelectOption(label="助走をつける（このターンは攻撃しない）", value="1",
                                              default=self.charge)])
            ch.callback = self.on_select
            self.add_item(ch)

        if self.skill is not None and self.skill.scope in ("enemy_one", "ally_one", "ally_dead_one"):
            if self.skill.scope == "enemy_one":
                pool = self._enemies()
            elif self.skill.scope == "ally_dead_one":
                pool = [x for x in self.io.units if x.team == self.unit.team and not x.alive and not x.left]
            else:
                pool = self._allies()
            tg_opts = [discord.SelectOption(label=x.name, description=f"HP {x.hp}/{x.hp_max}", value=x.key,
                                            default=(self.target is x)) for x in pool[:25]]
            if not tg_opts:
                tg_opts = [discord.SelectOption(label="対象がいません", value="__none__")]
            tg = discord.ui.Select(custom_id=f"target:{self.idx}", placeholder="対象を選択", options=tg_opts, row=2)
            tg.callback = self.on_select
            self.add_item(tg)

        btn = discord.ui.Button(label="この行動で確定", style=discord.ButtonStyle.success, row=3)
        btn.callback = self.on_confirm
        self.add_item(btn)

    def _enemies(self) -> list:
        enemies = [x for x in self.io.units if x.team != self.unit.team and x.alive]
        taunted = [x for x in enemies if x.taunt > 0]
        return taunted or enemies        # 挑発中の敵がいれば、その敵しか選べない

    def _allies(self) -> list:
        return [x for x in self.io.units if x.team == self.unit.team and x.alive]

    async def on_select(self, i: discord.Interaction):
        cid, _, idx = i.data["custom_id"].partition(":")
        if idx != str(self.idx):         # 前のキャラの画面からの操作は無視して、今の画面を出し直す
            return await i.response.edit_message(content=self.summary(), view=self)
        v = i.data["values"][0]
        if cid == "skill":
            self.skill = None if v == "__none__" else SKILLS[v]
            self.target = None
            self.charge = False
        elif cid == "charge":
            self.charge = v == "1"
        elif cid == "target":
            self.target = next((x for x in self.io.units if x.key == v), None)
        self.render()
        await i.response.edit_message(content=self.summary(), view=self)

    async def on_confirm(self, i: discord.Interaction):
        if self.skill is None:
            action = Action(skill=None)
        else:
            if self.skill.scope in ("enemy_one", "ally_one", "ally_dead_one") and self.target is None:
                return await _err(i, "対象を選んでください")
            action = Action(skill=self.skill, target=self.target, charge=self.charge)
        self.io.submit(self.fut, self.unit, action)
        self.idx += 1
        if self.idx >= len(self.units):
            self.stop()
            return await i.response.edit_message(content="✅ 行動を確定しました", view=None)
        self.skill = None
        self.target = None
        self.charge = False
        self.render()
        await i.response.edit_message(content=self.summary(), view=self)


def _add_long_field(e: discord.Embed, name: str, value: str, sep: str):
    """1欄は1024字までなので、長いときは区切りのよい所で複数の欄に分ける"""
    chunks = []
    for part in value.split(sep):
        part = part[:1024]
        if chunks and len(chunks[-1]) + len(sep) + len(part) <= 1024:
            chunks[-1] += sep + part
        else:
            chunks.append(part)
    for n, chunk in enumerate(chunks):
        e.add_field(name=name if n == 0 else "\u200b", value=chunk, inline=False)


# ---------- 対戦中の入出力 ----------
class DiscordBattleIO:
    def __init__(self, channel, mode: str, units: list):
        self.channel = channel
        self.mode = mode
        self.units = units
        self.battle: Battle | None = None
        self.pending: dict = {}
        self.expected: set = set()
        self.event: asyncio.Event | None = None
        self.current = None           # (unit, future)：交互進行法で入力待ちのキャラ

    async def say(self, body: str):
        for start in range(0, len(body), 1900):
            await self.channel.send(body[start:start + 1900])

    async def pick_target(self, unit: Unit, enemies: list):
        fut = asyncio.get_running_loop().create_future()
        view = PickTargetView(enemies, unit.owner_id, fut)
        await self.channel.send(
            f"<@{unit.owner_id}> {unit.name} の「夢魔」の対象を選んでください（{ALTERNATING_INPUT_SEC}秒）",
            view=view)
        try:
            return await asyncio.wait_for(fut, ALTERNATING_INPUT_SEC)
        except asyncio.TimeoutError:
            return None
        finally:
            view.stop()

    def _prev_text(self) -> str:
        prev = self.battle.prev_summary if self.battle else []
        return "\n".join(f"・{line}" for line in prev) or "（なし）"

    def _status_text(self, units: list | None = None) -> str:
        blocks = []
        for u in self.units if units is None else units:
            if u.left:
                blocks.append(f"**{u.name}**　退場")
                continue
            if not u.alive:
                blocks.append(f"{u.name}-ダウン")
                continue
            lines = [f"**{u.name}**　HP:{u.hp}/{u.hp_max}", f"得意属性：{'・'.join(u.goods) or 'なし'}"]
            ailments = []
            if u.burn:
                ailments.append(f"火傷×{u.burn}")
            if u.slash:
                ailments.append("裂傷")
            if u.sleep:
                ailments.append(f"睡眠（残り{u.sleep_turns - 1}ターン）")
            if u.paralysis:
                ailments.append(f"麻痺（残り{u.paralysis}ターン）")
            if u.stun:
                ailments.append("硬直（残り1ターン）")
            if u.taunt:
                ailments.append(f"挑発（残り{u.taunt - 1}ターン）")
            if u.shackle:
                ailments.append(f"足枷（残り{u.shackle - 1}ターン）")
            if u.betray:
                ailments.append(f"背信（残り{u.betray - 1}ターン）")
            if ailments:
                lines.append("状態異常：" + "・".join(ailments))
            curses = []
            for c in self.battle.curses if self.battle else []:
                if u.key in c["members"] and c["kind"] not in curses:
                    curses.append(c["kind"])
            if curses:
                lines.append("呪縛：" + "・".join(curses))
            debuffs = []
            if u.slow:
                debuffs.append("鈍足")
            if debuffs:
                lines.append("デバフ：" + "・".join(debuffs))
            buffs = []
            if u.first_guard:
                buffs.append("あれ、もう始まってます？（1回回避）")
            if u.tekkeki:
                buffs.append("鉄壁")
            if u.sheathe:
                buffs.append(f"納刀（次の斬撃×{SHEATHE_MULT}）")
            if u.reflect:
                buffs.append("反射")
            if u.threat:
                buffs.append(f"脅威の命中率（×{2 ** u.threat}）")
            if u.guardian:
                buffs.append("守護者の覚悟")
            if u.counter:
                buffs.append("カウンター")
            if u.shadow:
                buffs.append("シャドーボクシング（次の打撃：DEX+20）")
            if u.haste_turns:
                buffs.append(f"ヘイスト×{u.haste_stacks}（残り{u.haste_turns - 1}ターン）")
            if u.regen_turns:
                buffs.append(f"再生（残り{u.regen_turns}ターン）")
            if buffs:
                lines.append("バフ：" + "・".join(buffs))
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def _embed(self, turn: int, suffix: str = "") -> discord.Embed:
        e = discord.Embed(title=text("prompt_title", turn=turn, mode=MODE_NAMES[self.mode]) + suffix,
                          color=COLOR)
        _add_long_field(e, M["prompt_prev_title"], self._prev_text(), "\n")
        teams = [[u for u in self.units if u.team == t] for t in (1, 2)]
        if max(len(members) for members in teams) >= 4:     # 4v4・5v5はパーティごとに分ける
            for n, members in enumerate(teams, 1):
                title = f"{M['prompt_status_title']}：パーティ{n}"
                _add_long_field(e, title, self._status_text(members), "\n\n")
        else:
            _add_long_field(e, M["prompt_status_title"], self._status_text(), "\n\n")
        return e

    @staticmethod
    def _done(embed: discord.Embed) -> discord.Embed:
        embed.title = f"{embed.title or ''}　{M['prompt_done']}"
        embed.color = 0x95A5A6
        return embed

    async def leave(self, unit: Unit):
        if self.battle is None or unit.left:
            return
        self.expected.discard(unit.key)
        self.pending.pop(unit.key, None)
        if self.current is not None and self.current[0] is unit and not self.current[1].done():
            self.current[1].set_result(None)
        await self.battle.leave(unit)
        if self.event is not None and self.expected <= set(self.pending):
            self.event.set()

    def submit(self, fut, unit: Unit, action):
        if fut is not None:
            if not fut.done():
                fut.set_result(action)
            return
        self.pending[unit.key] = action
        if self.event is not None and self.expected <= set(self.pending):
            self.event.set()

    async def begin_round(self, actors: list, turn: int):
        if self.mode != "simultaneous" or not actors:
            return None
        self.pending = {}
        self.expected = {u.key for u in actors}
        self.event = asyncio.Event()
        view = TurnPrompt(self, actors, None, SIMULTANEOUS_INPUT_SEC + 10)
        embed = self._embed(turn)
        msg = await self.channel.send(content=f"全員の行動を選んでください（{SIMULTANEOUS_INPUT_SEC // 60}分"
                                              f"{SIMULTANEOUS_INPUT_SEC % 60}秒。全員確定で即処理）",
                                      embed=embed, view=view)
        try:
            await asyncio.wait_for(self.event.wait(), SIMULTANEOUS_INPUT_SEC)
        except asyncio.TimeoutError:
            pass
        view.stop()
        self.event = None
        await msg.edit(content=None, embed=self._done(embed), view=None)
        return dict(self.pending)

    async def choose(self, unit: Unit, extra: bool):
        fut = asyncio.get_running_loop().create_future()
        self.current = (unit, fut)
        view = TurnPrompt(self, [unit], fut, ALTERNATING_INPUT_SEC + 10)
        label = "追加行動" if extra else "行動"
        turn = self.battle.turn if self.battle else 0
        embed = self._embed(turn, f"（{unit.name} の{label}）")
        msg = await self.channel.send(content=f"<@{unit.owner_id}> {unit.name}の{label}を選んでください（{ALTERNATING_INPUT_SEC}秒）",
                                      embed=embed, view=view)
        try:
            result = await asyncio.wait_for(fut, ALTERNATING_INPUT_SEC)
        except asyncio.TimeoutError:
            result = None
        finally:
            view.stop()
            self.current = None
        await msg.edit(content=None, embed=self._done(embed), view=None)
        return result


def result_embed(result: dict, units: list, progress) -> discord.Embed:
    names = {1: "パーティ1", 2: "パーティ2"}
    if result["winner"]:
        head = text("result_win", team=names[result["winner"]], reason=result["reason"])
    else:
        head = text("result_draw", reason=result["reason"])
    e = discord.Embed(title="対戦結果", description=f"{head}\n{result['turns']}ターン"
                                                    f"　／　進行：{progress.mention}", color=COLOR)
    lines = [f"{u.name}（{names[u.team]}）" + ("退場" if u.left else f"HP {u.hp}/{u.hp_max}") for u in units]
    e.add_field(name="最終状態", value="\n".join(lines)[:1024] or "-", inline=False)
    return e
