"""キャラクリ：6段階の画面を切り替えて作成する（スキル編集は5段階目だけ）"""
import random

import discord

from game.data import (
    ALL_ELEMENTS, ELEMENT_CHOICES, MAX_SKILLS, POINT_POOL, SKILLS, STAT_BONUS_MAX,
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


class Session:
    def __init__(self, storage, user_id: int, edit_id: int | None = None, record: dict | None = None):
        self.storage = storage
        self.user_id = user_id
        self.edit_id = edit_id
        self.d = Draft(record)


# ---------- 共通 ----------
async def _err(i: discord.Interaction, msg: str):
    await i.response.send_message(msg, ephemeral=True)


def _skill_list(d: Draft) -> str:
    return "\n".join(f"・{n}（{SKILLS[n].describe()}）" for n in d.skills) or "なし"


def make_embed(sess: Session, idx: int) -> discord.Embed:
    d = sess.d
    title = f"スキル編集（{STEP_TITLES[idx]}）" if sess.edit_id else f"キャラクリ {idx + 1}/6：{STEP_TITLES[idx]}"
    e = discord.Embed(title=title, color=COLOR)
    if idx == 0:
        e.description = f"名前：**{d.name or '未入力'}**\n「名前を入力」か「おまかせ」を選んでください"
    elif idx == 1:
        e.description = (f"残りポイント：**{d.remaining}** / {POINT_POOL}\n"
                         f"各ステータスは初期値から最大+{STAT_BONUS_MAX}まで。ポイントを使い切ると次へ進めます")
        e.add_field(name="ステータス", value="\n".join(f"{STAT_LABELS[k]}：**{d.stats[k]}**" for k in STAT_KEYS))
    elif idx == 2:
        e.description = (f"得意：**{d.good or '-'}**　苦手：**{d.bad or '-'}**\n"
                         f"弱点：**{d.weak or '-'}**　耐性：**{d.resist or '-'}**\n\n"
                         "得意と苦手、弱点と耐性はそれぞれ別の属性にしてください")
    elif idx == 3:
        e.description = TRAIT_TEXT
    elif idx == 4:
        e.description = f"コスト：**{d.cost} / {d.cap}**　（{len(d.skills)}/{MAX_SKILLS}）"
        e.add_field(name="選択中のスキル", value=_skill_list(d), inline=False)
    else:
        e.description = "内容を確認して「保存する」を押してください"
        e.add_field(name="名前", value=d.name or "-", inline=True)
        e.add_field(name="HP", value=str(d.stats["HP"] * 5), inline=True)
        e.add_field(name="ステータス", value=" / ".join(f"{k} {d.stats[k]}" for k in STAT_KEYS), inline=False)
        e.add_field(name="属性", value=f"得意 {d.good} ／ 苦手 {d.bad}\n弱点 {d.weak} ／ 耐性 {d.resist}", inline=False)
        e.add_field(name=f"スキル（コスト {d.cost}/{d.cap}）", value=_skill_list(d), inline=False)
    return e


async def go(sess: Session, i: discord.Interaction, idx: int, new: bool = False):
    view = VIEWS[idx](sess)
    emb = make_embed(sess, idx)
    if new:
        await i.response.send_message(embed=emb, view=view, ephemeral=True)
    else:
        await i.response.edit_message(embed=emb, view=view)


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
        self.sess.d.name = self.name_input.value.strip() or random.choice(RANDOM_NAMES)
        await go(self.sess, i, 1, new=True)


class NameView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=900)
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
        super().__init__(timeout=900)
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

    @discord.ui.button(label="＋1", style=discord.ButtonStyle.primary, row=1)
    async def plus(self, i, b):
        d = self.s.d
        k = d.sel_stat
        if d.remaining <= 0:
            return await _err(i, "残りポイントがありません")
        if not d.can_raise(k):
            return await _err(i, f"{k} は上限です")
        d.stats[k] += 1
        await go(self.s, i, 1)

    @discord.ui.button(label="－1", style=discord.ButtonStyle.secondary, row=1)
    async def minus(self, i, b):
        d = self.s.d
        k = d.sel_stat
        if d.stats[k] <= STAT_INIT[k]:
            return await _err(i, f"{k} は初期値より下げられません")
        d.stats[k] -= 1
        await go(self.s, i, 1)

    @discord.ui.button(label="おまかせ", style=discord.ButtonStyle.secondary, row=1)
    async def auto(self, i, b):
        auto_stats(self.s.d)
        await go(self.s, i, 1)

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success, row=1)
    async def nxt(self, i, b):
        if self.s.d.remaining != 0:
            return await _err(i, f"ポイントを使い切ってください（残り {self.s.d.remaining}）")
        await go(self.s, i, 2)


# ---------- 属性 ----------
class ElemView(discord.ui.View):
    SLOTS = [("good", "得意"), ("bad", "苦手"), ("weak", "弱点"), ("resist", "耐性")]

    def __init__(self, sess: Session):
        super().__init__(timeout=900)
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
        super().__init__(timeout=900)
        self.s = sess

    @discord.ui.button(label="次へ", style=discord.ButtonStyle.success)
    async def nxt(self, i, b):
        await go(self.s, i, SKILL_STEP)


# ---------- スキル ----------
class SkillView(discord.ui.View):
    def __init__(self, sess: Session):
        super().__init__(timeout=900)
        self.s = sess
        d = sess.d
        self.elem = discord.ui.Select(
            placeholder="属性を選択（基礎魔法・物理・特殊魔法）",
            options=[discord.SelectOption(label=e, value=e, default=(e == d.sel_elem)) for e in ELEMENT_CHOICES],
            row=0,
        )
        self.elem.callback = self.on_elem
        self.add_item(self.elem)

        cands = [s for s in skills_of_element(d.sel_elem) if s.name not in d.skills] if d.sel_elem else []
        opts = [discord.SelectOption(label=s.name, description=s.describe()[:100], value=s.name,
                                     default=(s.name == d.sel_skill)) for s in cands[:25]]
        if not opts:
            opts = [discord.SelectOption(label="（先に属性を選んでください）", value="none")]
        self.skill = discord.ui.Select(placeholder="技を選択", options=opts, row=1)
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
        super().__init__(timeout=900)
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
        await i.response.edit_message(content=msg, embed=None, view=None)
        self.stop()

    @discord.ui.button(label="スキルを選び直す", style=discord.ButtonStyle.secondary)
    async def back(self, i, b):
        await go(self.s, i, SKILL_STEP)


VIEWS = [NameView, StatView, ElemView, TraitView, SkillView, ConfirmView]


# ---------- 入口 ----------
async def start_create(i: discord.Interaction, storage):
    sess = Session(storage, i.user.id)
    await i.response.send_message(embed=make_embed(sess, 0), view=NameView(sess), ephemeral=True)


async def start_edit(i: discord.Interaction, storage, cid: int, record: dict):
    sess = Session(storage, i.user.id, edit_id=cid, record=record)
    await go(sess, i, SKILL_STEP, new=True)
