"""キャラクリ：本人専用チャンネルの中で、段階式の画面を作る（本人とBotだけが見られる）"""
import asyncio
import random
import time

import discord

from ephemeral import send_ephemeral

from ui_battle import IN_USE
from game.data import (
    ALL_ELEMENTS, ELEMENT_CHOICES, MAX_SKILLS, POINT_POOL, SKILLS, STAT_BONUS_MAX, hp_of,
    STAT_INIT, STAT_KEYS, STAT_LABELS, cost_cap, skills_of_element,
)

STEP_TITLES = ["名前", "ステータス", "属性", "特性", "スキル", "確認"]
SKILL_STEP = 4
TRAIT_TEXT = "特性は未実装です。ごめんなさい🙏（次のバージョンで追加予定）"
RANDOM_NAMES = ["ナナシ", "名もなき旅人", "ヴェール", "リュミナ", "ダグラス", "ミルネ", "カイト", "ソラ"]
COLOR = 0x5865F2


class Draft:
    def __init__(self, record: dict | None = None):
        self.name = ""
        self.stats = dict(STAT_INIT)
        self.good = self.bad = self.weak = self.resist = None
        self.skills: list[str] = []
        self.sel_stat = "STR"
        self.sel_elem = None
        self.sel_skill = None
        if record:
            self.name = record["name"]
            self.stats = dict(record["stats"])
            self.good, self.bad = record["good"], record["bad"]
            self.weak, self.resist = record["weak"], record["resist"]
            self.skills = list(record["skills"])

    @property
    def remaining(self) -> int:
        return POINT_POOL - sum(self.stats[k] - STAT_INIT[k] for k in STAT_KEYS)

    def can_raise(self, k: str) -> bool:
        return self.stats[k] - STAT_INIT[k] < STAT_BONUS_MAX

    @property
    def cap(self) -> int:
        return cost_cap(self.stats["INT"])

    @property
    def cost(self) -> int:
        return sum(SKILLS[n].cost for n in self.skills)

    def to_record(self) -> dict:
        return {
            "name": self.name, "stats": dict(self.stats),
            "good": self.good, "bad": self.bad, "weak": self.weak, "resist": self.resist,
            "skills": list(self.skills),
        }


IDLE_SEC = 20 * 60                     # 放置の時間（20分）
ACTIVE_SESSIONS: list = []             # 作業中のキャラクリ・編集


class Session:
    def __init__(self, storage, user_id: int, channel, edit_id: int | None = None,
                 record: dict | None = None, user=None):
        self.storage = storage
        self.user_id = user_id
        self.user = user              # 放置の案内をDMで送るため
        self.channel = channel        # 本人専用チャンネル
        self.edit_id = edit_id
        self.d = Draft(record)
        self.step = 0
        self.last_active = time.time()
        self.msg: discord.Message | None = None   # 作業中のメッセージ（同じものを書き換える）


# ---------- 表示の部品 ----------
def stat_tag(k: str, v: int) -> str:
    if v == STAT_INIT[k] + STAT_BONUS_MAX:
        return "（最大値）"
    if v == STAT_INIT[k]:
        return "（初期値）"
    return ""


def stat_line(d: "Draft", k: str) -> str:
    v = d.stats[k]
    bonus = v - STAT_INIT[k]
    plus = f" [＋{bonus}]" if bonus > 0 else ""
    extra = f"（実数 HP{hp_of(d.stats)}）" if k == "HP" else ""
    return f"{STAT_LABELS[k]}：**{v}**{plus}{stat_tag(k, v)}{extra}"


def summary_block(d: "Draft") -> str:
    return "\n".join([
        f"名前：{d.name or '-'}",
        f"HP：{hp_of(d.stats)}",
        f"属性：得意 {d.good or '-'}／苦手 {d.bad or '-'}／弱点 {d.weak or '-'}／耐性 {d.resist or '-'}",
        f"スキル：{len(d.skills)}個（コスト {d.cost}/{d.cap}）",
    ])


def _skill_list(d: "Draft") -> str:
    return "\n".join(f"・{n}（{SKILLS[n].describe()}）" for n in d.skills) or "なし"


def char_card(rec: dict) -> discord.Embed:
    """キャラの内容を見る画面（/キャラ確認）"""
    d = Draft(rec)
    e = discord.Embed(title=f"🧾 {d.name}", color=COLOR)
    e.add_field(name="HP", value=str(hp_of(d.stats)), inline=True)
    e.add_field(name="ステータス", value="\n".join(stat_line(d, k) for k in STAT_KEYS), inline=False)
    e.add_field(name="属性", value=f"得意 {d.good} ／ 苦手 {d.bad}\n弱点 {d.weak} ／ 耐性 {d.resist}", inline=False)
    e.add_field(name=f"スキル（コスト {d.cost}/{d.cap}）", value=_skill_list(d), inline=False)
    return e


def make_embed(sess: "Session", idx: int) -> discord.Embed:
    d = sess.d
    title = f"スキル編集（{STEP_TITLES[idx]}）" if sess.edit_id else f"キャラクリ {idx + 1}/6：{STEP_TITLES[idx]}"
    e = discord.Embed(title=title, color=COLOR)
    if idx == 0:
        e.description = "キャラクターの名前を決めてください（「名前を入力」か「おまかせ」）"
    elif idx == 1:
        e.description = (f"残りポイント：**{d.remaining}** / {POINT_POOL}"
                         f"（各ステータスは初期値から最大+{STAT_BONUS_MAX}まで。使い切ると次へ進めます）")
        if sess.edit_id:
            e.description += ("\n※未使用のポイントは残して保存できます。"
                              "特性・属性は変更できません。INTを下げてスキルが入らなくなる場合は保存できません")
        e.add_field(name="ステータス", value="\n".join(stat_line(d, k) for k in STAT_KEYS), inline=False)
    elif idx == 2:
        e.description = ("得意と苦手、弱点と耐性は、それぞれ別の属性にしてください\n"
                         f"得意：**{d.good or '-'}**　苦手：**{d.bad or '-'}**\n"
                         f"弱点：**{d.weak or '-'}**　耐性：**{d.resist or '-'}**")
    elif idx == 3:
        e.description = TRAIT_TEXT
    elif idx == 4:
        e.description = (f"残りコスト：**{d.cap - d.cost}**（上限 {d.cap} ／ 使用中 {d.cost}）"
                         f"　{len(d.skills)}/{MAX_SKILLS}個")
        e.add_field(name="選択中のスキル", value=_skill_list(d), inline=False)
        if d.sel_skill:
            sk = SKILLS[d.sel_skill]
            after = d.cap - d.cost - sk.cost
            note = "　※コスト超過（追加できません）" if after < 0 else ""
            e.add_field(name="追加しようとしている技",
                        value=f"{sk.name}（コスト{sk.cost}）→ 追加すると残りコスト **{after}**{note}",
                        inline=False)
    else:
        e.description = "内容を確認して「保存する」を押してください"
        e.add_field(name="名前", value=d.name or "-", inline=True)
        e.add_field(name="HP", value=str(hp_of(d.stats)), inline=True)
        e.add_field(name="ステータス", value=" / ".join(f"{k} {d.stats[k]}" for k in STAT_KEYS), inline=False)
        e.add_field(name="属性", value=f"得意 {d.good} ／ 苦手 {d.bad}\n弱点 {d.weak} ／ 耐性 {d.resist}", inline=False)
        e.add_field(name=f"スキル（コスト {d.cost}/{d.cap}）", value=_skill_list(d), inline=False)
    if idx < 5:
        e.add_field(name="ここまでの設定", value=summary_block(d), inline=False)
    return e


MENU = "menu"   # スキル編集の最初の画面に戻る


def make_view(sess: Session, idx: int):
    """段階の画面を作る（一個前に戻るボタンつき）"""
    view = VIEWS[idx](sess)
    if idx == 0:
        add_cancel(view, sess)
    elif idx < 5:
        add_back(view, sess, idx)
    return view


def add_back(view, sess: Session, idx: int):
    back_row = {1: 3, 4: 4}.get(idx)
    target = MENU if (sess.edit_id and idx in (1, 4)) else idx - 1
    b = discord.ui.Button(label="一個前に戻る", style=discord.ButtonStyle.secondary, row=back_row)

    async def cb(i: discord.Interaction):
        await go_back(sess, i, target)

    b.callback = cb
    view.add_item(b)


def add_cancel(view, sess: Session):
    b = discord.ui.Button(label="キャラクリをやめる", style=discord.ButtonStyle.danger)

    async def cb(i: discord.Interaction):
        await finish_session(sess)
        await i.response.edit_message(content="キャラクリをやめました", embed=None, view=None)

    b.callback = cb
    view.add_item(b)


async def go_back(sess: Session, i: discord.Interaction, target):
    if target == MENU:
        await show_menu(sess, i)
    else:
        await go(sess, i, target)


async def finish_session(sess: Session):
    if sess in ACTIVE_SESSIONS:
        ACTIVE_SESSIONS.remove(sess)


async def go(sess: Session, i: discord.Interaction, idx: int):
    """作業中のメッセージを、次の段階の画面に書き換える"""
    sess.step = idx
    sess.last_active = time.time()
    view = make_view(sess, idx)
    emb = make_embed(sess, idx)
    if sess.msg is None:
        if not i.response.is_done():
            await i.response.defer()
        sess.msg = await sess.channel.send(embed=emb, view=view)
    elif i.response.is_done():
        await sess.msg.edit(embed=emb, view=view)
    else:
        await i.response.edit_message(embed=emb, view=view)


def menu_embed(sess: "Session") -> discord.Embed:
    d = sess.d
    e = discord.Embed(
        title=f"⚙ キャラ編集：{d.name}",
        description="ステータスとスキルは、いつでも変更できます。\n特性・属性は変更できません。",
        color=COLOR,
    )
    e.add_field(name="ステータス", value="\n".join(stat_line(d, k) for k in STAT_KEYS), inline=False)
    e.add_field(name=f"スキル（コスト {d.cost}/{d.cap}）", value=_skill_list(d), inline=False)
    return e


async def show_menu(sess: "Session", i: discord.Interaction, saved: str | None = None):
    view = EditMenuView(sess)
    if i.response.is_done():
        await sess.msg.edit(content=saved, embed=menu_embed(sess), view=view)
    else:
        await i.response.edit_message(content=saved, embed=menu_embed(sess), view=view)


async def _err(i: discord.Interaction, msg: str):
    """キャラクリの案内は、専用チャンネルの通常のメッセージとして出す（消さない）"""
    await i.response.send_message(msg)


# ---------- おまかせ ----------
def auto_stats(d: Draft):
    d.stats = dict(STAT_INIT)
    pts = POINT_POOL
    while pts > 0:
        cands = [k for k in STAT_KEYS if d.can_raise(k)]
        d.stats[random.choice(cands)] += 1
        pts -= 1


def elem_error(d: Draft) -> str | None:
    if not all([d.good, d.bad, d.weak, d.resist]):
        return "4つの属性をすべて選んでください"
    if d.good == d.bad:
        return "得意と苦手は別の属性にしてください"
    if d.weak == d.resist:
        return "弱点と耐性は別の属性にしてください"
    return None


def auto_elems(d: Draft):
    d.good, d.bad = random.sample(ALL_ELEMENTS, 2)
    d.weak, d.resist = random.sample(ALL_ELEMENTS, 2)


def auto_skills(d: Draft):
    d.skills = []
    pool = list(SKILLS.values())
    random.shuffle(pool)
    for s in pool:
        if len(d.skills) >= MAX_SKILLS:
            break
        if s.name in d.skills:
            continue
        if d.cost + s.cost <= d.cap:
            d.skills.append(s.name)


# ---------- 名前 ----------
class NameModal(discord.ui.Modal, title="キャラクター名"):
    name_input = discord.ui.TextInput(label="名前（20文字以内）", max_length=20)

    def __init__(self, sess: Session):
        super().__init__()
        self.sess = sess

    async def on_submit(self, i: discord.Interaction):
        await i.response.defer()
        self.sess.d.name = self.name_input.value.strip() or random.choice(RANDOM_NAMES)
        await go(self.sess, i, 1)


class NameView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess

    @discord.ui.button(label="名前を入力", style=discord.ButtonStyle.primary)
    async def input_name(self, i, b):
        await i.response.send_modal(NameModal(self.s))

    @discord.ui.button(label="おまかせ", style=discord.ButtonStyle.secondary)
    async def auto(self, i, b):
        self.s.d.name = random.choice(RANDOM_NAMES)
        await go(self.s, i, 1)

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success)
    async def nxt(self, i, b):
        if not self.s.d.name:
            return await _err(i, "先に名前を入力してください")
        await go(self.s, i, 1)


# ---------- ステータス ----------
class StatView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess
        d = sess.d
        self.sel = discord.ui.Select(
            placeholder="振るステータスを選択",
            options=[discord.SelectOption(label=f"{STAT_LABELS[k]}（現在 {d.stats[k]}）", value=k,
                                          default=(k == d.sel_stat)) for k in STAT_KEYS],
            row=0,
        )
        self.sel.callback = self.on_sel
        self.add_item(self.sel)

    async def on_sel(self, i):
        self.s.d.sel_stat = self.sel.values[0]
        await go(self.s, i, 1)

    async def _adjust(self, i: discord.Interaction, delta: int):
        """選んでいるステータスを増減する（残りポイント・上限・初期値の範囲で、動ける分だけ動く）"""
        d = self.s.d
        k = d.sel_stat
        cur = d.stats[k]
        if delta > 0:
            room = min(delta, d.remaining, STAT_INIT[k] + STAT_BONUS_MAX - cur)
            if room <= 0:
                return await _err(i, "残りポイントがないか、上限に達しています")
            d.stats[k] += room
        else:
            room = min(-delta, cur - STAT_INIT[k])
            if room <= 0:
                return await _err(i, f"{k} は初期値より下げられません")
            d.stats[k] -= room
        await go(self.s, i, 1)

    @discord.ui.button(label="－5", style=discord.ButtonStyle.secondary, row=1)
    async def m5(self, i, b):
        await self._adjust(i, -5)

    @discord.ui.button(label="－2", style=discord.ButtonStyle.secondary, row=1)
    async def m2(self, i, b):
        await self._adjust(i, -2)

    @discord.ui.button(label="－1", style=discord.ButtonStyle.secondary, row=1)
    async def m1(self, i, b):
        await self._adjust(i, -1)

    @discord.ui.button(label="＋1", style=discord.ButtonStyle.primary, row=1)
    async def p1(self, i, b):
        await self._adjust(i, 1)

    @discord.ui.button(label="＋2", style=discord.ButtonStyle.primary, row=1)
    async def p2(self, i, b):
        await self._adjust(i, 2)

    @discord.ui.button(label="＋5", style=discord.ButtonStyle.primary, row=2)
    async def p5(self, i, b):
        await self._adjust(i, 5)

    @discord.ui.button(label="おまかせ", style=discord.ButtonStyle.secondary, row=2)
    async def auto(self, i, b):
        auto_stats(self.s.d)
        await go(self.s, i, 1)

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success, row=2)
    async def nxt(self, i, b):
        d = self.s.d
        if d.remaining != 0 and not self.s.edit_id:
            return await _err(i, f"ポイントを使い切ってください（残り {d.remaining}）")
        if self.s.edit_id:
            if d.cost > d.cap:
                return await _err(i, f"INTが下がるとコスト上限が {d.cap} になり、今のスキル（{d.cost}）が入りません。先にスキルを減らしてください")
            if self.s.storage.get_owned(self.s.edit_id, self.s.user_id) is None:
                return await _err(i, "このキャラは保存できません（持ち主が違います）")
            self.s.storage.update(self.s.edit_id, d.to_record())
            return await show_menu(self.s, i, saved="✅ ステータスを保存しました")
        await go(self.s, i, 2)


# ---------- 属性 ----------
class ElemView(discord.ui.View):
    SLOTS = [("good", "得意"), ("bad", "苦手"), ("weak", "弱点"), ("resist", "耐性")]

    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess
        for row, (attr, label) in enumerate(self.SLOTS):
            sel = discord.ui.Select(
                placeholder=f"{label}属性を選択",
                options=[discord.SelectOption(label=e, value=e, default=(getattr(sess.d, attr) == e))
                         for e in ALL_ELEMENTS],
                row=row,
            )
            sel.callback = self._make_cb(attr, sel)
            self.add_item(sel)

    def _make_cb(self, attr: str, sel: discord.ui.Select):
        async def cb(i):
            setattr(self.s.d, attr, sel.values[0])
            await go(self.s, i, 2)
        return cb

    @discord.ui.button(label="おまかせ", style=discord.ButtonStyle.secondary, row=4)
    async def auto(self, i, b):
        auto_elems(self.s.d)
        await go(self.s, i, 2)

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success, row=4)
    async def nxt(self, i, b):
        err = elem_error(self.s.d)
        if err:
            return await _err(i, err)
        await go(self.s, i, 3)


# ---------- 特性（未実装） ----------
class TraitView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success)
    async def nxt(self, i, b):
        await go(self.s, i, SKILL_STEP)


# ---------- スキル ----------
class SkillView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess
        d = sess.d
        self.elem = discord.ui.Select(
            placeholder="属性を選択（基礎魔法・物理・特殊魔法）",
            options=[discord.SelectOption(label=e, value=e, default=(e == d.sel_elem)) for e in ELEMENT_CHOICES],
            row=0,
        )
        self.elem.callback = self.on_elem
        self.add_item(self.elem)

        remaining = d.cap - d.cost
        cands = [s for s in skills_of_element(d.sel_elem) if s.name not in d.skills] if d.sel_elem else []
        opts = []
        for s in cands[:25]:
            over = "　※超過" if s.cost > remaining else ""
            opts.append(discord.SelectOption(
                label=f"{s.name}（コスト{s.cost}）{over}"[:100],
                description=s.describe()[:100], value=s.name, default=(s.name == d.sel_skill)))
        if not opts:
            opts = [discord.SelectOption(label="（先に属性を選んでください）", value="none")]
        self.skill = discord.ui.Select(placeholder="技を選択（コストつき）", options=opts, row=1)
        self.skill.callback = self.on_skill
        self.add_item(self.skill)

    async def on_elem(self, i):
        self.s.d.sel_elem = self.elem.values[0]
        self.s.d.sel_skill = None
        await go(self.s, i, SKILL_STEP)

    async def on_skill(self, i):
        v = self.skill.values[0]
        self.s.d.sel_skill = None if v == "none" else v
        await go(self.s, i, SKILL_STEP)

    @discord.ui.button(label="追加", style=discord.ButtonStyle.primary, row=2)
    async def add(self, i, b):
        d = self.s.d
        if not d.sel_skill:
            return await _err(i, "技を選んでください")
        if len(d.skills) >= MAX_SKILLS:
            return await _err(i, f"スキルは最大{MAX_SKILLS}つまでです")
        sk = SKILLS[d.sel_skill]
        if d.cost + sk.cost > d.cap:
            return await _err(i, f"コスト上限 {d.cap} を超えるため追加できません")
        d.skills.append(sk.name)
        d.sel_skill = None
        await go(self.s, i, SKILL_STEP)

    @discord.ui.button(label="最後を外す", style=discord.ButtonStyle.danger, row=2)
    async def remove(self, i, b):
        if self.s.d.skills:
            self.s.d.skills.pop()
        await go(self.s, i, SKILL_STEP)

    @discord.ui.button(label="おまかせ", style=discord.ButtonStyle.secondary, row=2)
    async def auto(self, i, b):
        auto_skills(self.s.d)
        await go(self.s, i, SKILL_STEP)

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success, row=3)
    async def nxt(self, i, b):
        if not self.s.d.skills:
            return await _err(i, "スキルを1つ以上選んでください")
        await go(self.s, i, 5)


# ---------- 確認 ----------
class ConfirmView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=None)
        self.s = sess

    @discord.ui.button(label="保存する", style=discord.ButtonStyle.success)
    async def save(self, i, b):
        data = self.s.d.to_record()
        if self.s.edit_id:
            if self.s.storage.get_owned(self.s.edit_id, self.s.user_id) is None:
                return await i.response.edit_message(content="このキャラは保存できません（持ち主が違います）", embed=None, view=None)
            self.s.storage.update(self.s.edit_id, data)
            msg = "✅ スキルを更新しました"
        else:
            self.s.storage.create(self.s.user_id, data)
            msg = f"✅ キャラ「{data['name']}」を作成しました！"
        await finish_session(self.s)
        await i.response.edit_message(content=msg, embed=None, view=None)
        self.stop()

    @discord.ui.button(label="スキルを選び直す", style=discord.ButtonStyle.secondary)
    async def back(self, i, b):
        await go(self.s, i, SKILL_STEP)


VIEWS = [NameView, StatView, ElemView, TraitView, SkillView, ConfirmView]


async def expire_session(sess: Session):
    """放置された作業を止める。名前を決めた後なら、本人にDMで途中までの内容を送る"""
    await finish_session(sess)
    if sess.msg is not None:
        try:
            await sess.msg.delete()
        except discord.HTTPException:
            pass
    if sess.edit_id is None and sess.d.name and sess.step >= 1 and sess.user is not None:
        e = discord.Embed(
            title="作業を中止しました",
            description=f"「{sess.d.name}」は作成中に放置されたので作業が中止されました",
            color=COLOR,
        )
        e.add_field(name="ステータス", value="\n".join(stat_line(sess.d, k) for k in STAT_KEYS), inline=False)
        try:
            await sess.user.send(embed=e)
        except discord.HTTPException:
            pass


async def idle_loop():
    """20分操作がない作業を止める（1分ごとに確認）"""
    while True:
        await asyncio.sleep(60)
        now = time.time()
        for sess in list(ACTIVE_SESSIONS):
            if now - sess.last_active >= IDLE_SEC:
                await expire_session(sess)


class EditMenuView(discord.ui.View):
    """スキル編集の最初の画面：ステータスかスキルを選ぶ"""

    def __init__(self, sess: "Session"):
        super().__init__(timeout=None)
        self.s = sess

    @discord.ui.button(label="ステータスを振り直す", style=discord.ButtonStyle.primary)
    async def stat(self, i, b):
        await go(self.s, i, 1)

    @discord.ui.button(label="スキルを編集", style=discord.ButtonStyle.primary)
    async def skill(self, i, b):
        await go(self.s, i, SKILL_STEP)

    @discord.ui.button(label="キャラを削除", style=discord.ButtonStyle.danger)
    async def delete(self, i, b):
        if self.s.edit_id is None:
            return await _err(i, "このキャラは削除できません")
        if self.s.edit_id in IN_USE:
            return await _err(i, "対戦中・募集中のキャラは削除できません")
        await i.response.edit_message(
            content=f"「{self.s.d.name}」を削除しますか？\nこの操作は取り消せません（ステータスとスキルも消えます）",
            embed=None, view=DeleteConfirmView(self.s))

    @discord.ui.button(label="閉じる", style=discord.ButtonStyle.secondary)
    async def close(self, i, b):
        await i.response.edit_message(content="編集を終了しました", embed=None, view=None)
        self.stop()


class DeleteConfirmView(discord.ui.View):
    """削除の最終確認（もう一度押したときだけ消す）"""

    def __init__(self, sess: "Session"):
        super().__init__(timeout=120)
        self.s = sess

    @discord.ui.button(label="削除する", style=discord.ButtonStyle.danger)
    async def yes(self, i, b):
        if self.s.edit_id in IN_USE:
            return await i.response.edit_message(content="対戦中・募集中のキャラは削除できません", view=None)
        if not self.s.storage.delete_owned(self.s.edit_id, self.s.user_id):
            return await i.response.edit_message(content="このキャラは削除できません（持ち主が違うか、すでに消えています）", view=None)
        await i.response.edit_message(content=f"🗑 「{self.s.d.name}」を削除しました", view=None)
        self.stop()

    @discord.ui.button(label="やめる", style=discord.ButtonStyle.secondary)
    async def no(self, i, b):
        await show_menu(self.s, i, saved="削除をやめました")
        self.stop()


async def point_to(i: discord.Interaction, ch: discord.TextChannel, text: str):
    """専用チャンネルへの案内。すでにそのチャンネルにいるときは、案内を出さない"""
    if i.channel_id == ch.id:
        await i.delete_original_response()
    else:
        await send_ephemeral(i, f"{text}：{ch.mention}")


# ---------- 本人専用チャンネル ----------
async def ensure_work_channel(guild: discord.Guild, user: discord.Member, storage):
    """本人専用チャンネルを返す。なければ作る（本人とBotだけが見られる）。失敗時は None"""
    cid = storage.get_user_channel(guild.id, user.id)
    if cid:
        ch = guild.get_channel(cid)
        if ch is None:
            try:
                ch = await guild.fetch_channel(cid)
            except discord.HTTPException:
                ch = None
        if ch is not None:
            return ch
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                              manage_messages=True, manage_channels=True),
    }
    try:
        ch = await guild.create_text_channel(
            f"キャラクリ-{user.name}"[:90], overwrites=overwrites,
            reason="本人専用のキャラクリ・スキル編集チャンネル")
    except discord.HTTPException:
        return None
    storage.set_user_channel(guild.id, user.id, ch.id)
    return ch


# ---------- 入口 ----------
async def start_create(i: discord.Interaction, storage):
    await i.response.defer(ephemeral=True)
    ch = await ensure_work_channel(i.guild, i.user, storage)
    if ch is None:
        return await send_ephemeral(i, "専用チャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）")
    await point_to(i, ch, "キャラクリはこちらで行ってください")
    sess = Session(storage, i.user.id, ch, user=i.user)
    ACTIVE_SESSIONS.append(sess)
    sess.msg = await ch.send(embed=make_embed(sess, 0), view=make_view(sess, 0))


async def start_edit(i: discord.Interaction, storage, cid: int, record: dict):
    sess = Session(storage, i.user.id, i.channel, edit_id=cid, record=record, user=i.user)
    ACTIVE_SESSIONS.append(sess)
    if not i.response.is_done():
        await i.response.defer()
    sess.msg = await sess.channel.send(embed=menu_embed(sess), view=EditMenuView(sess))
