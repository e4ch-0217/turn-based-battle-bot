"""バトルバイブル：スキル図鑑・状態異常図鑑・特性図鑑・クリティカル効果（本人だけに見える。結果は15分で消える）"""
import discord

from ephemeral import send_ephemeral
from game.data import ELEMENT_CHOICES, MAGIC_ELEMENTS, PHYS_ELEMENTS, skills_of_element
from messages import ELEMENT_NOTES, PHYS_CONCEPT, PHYS_INTRO, PHYS_TRAITS, SKILL_NOTES

COLOR = 0x9B59B6
CODEX_CHANNEL_NAME = "バトルバイブル"

# ページ分け（基礎魔法・祝福は単体・全体の2ページ。物理・呪怨・吸収は1ページ）
PAGED = set(MAGIC_ELEMENTS) | {"祝福"}
PAGE_SCOPES = {
    0: {"enemy_one", "ally_one", "ally_dead_one", "self"},   # 単体
    1: {"enemy_all", "ally_all"},                              # 全体
}
PAGE_LABELS = {"基礎魔法": ("単体攻撃", "全体攻撃"), "祝福": ("単体", "全体")}


def _page_label(element: str, page: int) -> str:
    names = ("単体攻撃", "全体攻撃") if element in MAGIC_ELEMENTS else ("単体", "全体")
    return names[page]


def _skills_for(element: str, page: int) -> list:
    skills = skills_of_element(element)
    if element in PAGED:
        skills = [s for s in skills if s.scope in PAGE_SCOPES[page]]
    return sorted(skills, key=lambda s: (s.cost, s.name))   # コストの低い順


def phys_block(s) -> str:
    return f"**{s.name}**\n{s.describe()}\n個性:{PHYS_TRAITS.get(s.name, 'とくになし')}"


def build_embed(element: str, page: int = 0) -> discord.Embed:
    label = f"{element}(物理)" if element in PHYS_ELEMENTS else element
    title = f"📖 バトルバイブル：{label}"
    if element in PAGED:
        title += f"（{_page_label(element, page)}）"
    e = discord.Embed(title=title, color=COLOR)
    skills = _skills_for(element, page)
    if element in PHYS_ELEMENTS:
        e.description = f"*{PHYS_CONCEPT.get(element, '')}*\n\n{PHYS_INTRO}"
        lines = [phys_block(s) for s in skills]
    else:
        if element in ELEMENT_NOTES:
            e.description = ELEMENT_NOTES[element]
        lines = []
        for s in skills:
            line = f"**{s.name}**\n{s.describe()}"
            note = SKILL_NOTES.get(s.name)
            if note:
                line += f"\n※{note}"
            lines.append(line)
    # 1024文字を超える場合は、欄を分ける（Discordの欄の上限）
    chunks, cur = [], ""
    for line in lines:
        block = line if not cur else "\n\n" + line
        if len(cur) + len(block) > 1000:
            chunks.append(cur)
            cur = line
        else:
            cur += block
    if cur:
        chunks.append(cur)
    for n, chunk in enumerate(chunks or ["（技はありません）"], 1):
        e.add_field(name=f"{len(skills)}種類" if n == 1 else "（つづき）", value=chunk, inline=False)
    return e


def status_embed() -> discord.Embed:
    e = discord.Embed(title="📖 バトルバイブル：状態異常/呪縛図鑑", color=COLOR)
    e.add_field(name="期限付き（ターン数はスキルごとに決まる）", value=(
        "**挑発**：被ダメージ+10%。敵の単体攻撃が、必ずこの味方に向く\n"
        "**足枷**：AGIが0になる（行動の順番が最後になる）\n"
        "**背信**：祝福属性のスキルが使えなくなる\n"
        "**睡眠**：行動できない。ダメージを受けると目が覚める（クリティカル時は3ターン）\n"
        "**麻痺**：行動の直前に50%で行動できない（クリティカル時は3ターン）\n"
        "**硬直**：次の1回の行動ができない（クリティカル時は1ターン）"), inline=False)
    e.add_field(name="永続（浄化で解除）", value=(
        "**火傷**：毎ラウンド6ダメージ（重なるたびに増える。防御は無視）\n"
        "**裂傷**：斬撃属性の被ダメージが1.5倍"), inline=False)
    e.add_field(name="デバフ（永続・浄化では消えない）", value="**鈍足**：AGI−3。重ねがけはできない", inline=False)
    e.add_field(name="呪縛（セットで付く。解除すると、セットの全員が解除される）", value=(
        "**衰弱**：毎ラウンド最大HPの10%減る\n"
        "**神隠し**：死後、蘇生できない\n"
        "**不癒**：祝福属性による回復ができない\n"
        "※ 浄化では解除されない。儀式中断（自分が付けた呪縛）で解除"), inline=False)
    return e


def buff_embed() -> discord.Embed:
    e = discord.Embed(title="📖 バトルバイブル：バフ/デバフ図鑑", color=COLOR)
    e.add_field(name="バフ", value=(
        "**鉄壁**：次に受ける、HPが0以下になる攻撃を1回無効にする（HPは減らない）。火傷・衰弱などには効かない\n"
        "**反射**：次に受ける魔法攻撃（基礎魔法・吸収）を1回だけ、攻撃してきた相手に同じダメージで返す。複数回攻撃は1回目だけ\n"
        "**納刀**：次の斬撃の威力が×1.3（使ったら消える）\n"
        "**脅威の命中率**：射撃のクリティカル率が2倍ずつ重なる（クリティカル率×2^重ね、上限100%）。射撃でクリティカルするたびに1重なる\n"
        "**守護者の覚悟**：与えるダメージ×0.975（−2.5%）、受けるダメージ×0.95（−5%）。試合中ずっと続く\n"
        "**ヘイスト**：AGI+3。重なるたびにさらに+3（持続のターン数は技による：ホーリーヘイスト3ターン、セラフィックヘイスト2ターン）\n"
        "**再生**：毎ラウンド、最大HPの10%回復（持続は技による：リジェネフィールド3ターン、サンクチュアリ2ターン）\n"
        "**カウンター**：次の物理攻撃（全体含む）を無効にし、その威力×1.25を攻撃者に返す。このラウンドの間有効\n"
        "**シャドーボクシング**：次の打撃攻撃のDEX+20（クリティカル率は上限100%）"), inline=False)
    e.add_field(name="デバフ", value=(
        "**鈍足**：AGI−3。永続で、重ねがけはできない（特性「馬鹿は風邪をひかない」では付かない）"), inline=False)
    return e


def crit_embed() -> discord.Embed:
    e = discord.Embed(title="📖 バトルバイブル：クリティカル効果", color=COLOR)
    e.add_field(name="基礎魔法", value="\n".join(f"**{el}**：{ELEMENT_NOTES[el]}" for el in MAGIC_ELEMENTS), inline=False)
    e.add_field(name="物理", value=(
        "**打撃**：先行したターンにクリティカルが出た場合、敵の行動を中止し、硬直を与える\n"
        "**斬撃**：相手に裂傷を付ける\n"
        "**射撃**：威力が3倍になる。クリティカルするたびに、次のクリティカル率が2倍になる（脅威の命中率）"), inline=False)
    return e


def trait_embed() -> discord.Embed:
    from game.traits import TRAIT_DESC, TRAITS
    e = discord.Embed(title="📖 バトルバイブル：特性図鑑", color=COLOR)
    lines = [f"**{t}**：{TRAIT_DESC.get(t, '')}" for t in TRAITS]
    pages = [""]
    for line in lines:                      # 1欄は1024字まで。超える前に次の欄へ
        if pages[-1] and len(pages[-1]) + len(line) + 2 > 1024:
            pages.append("")
        pages[-1] += ("\n\n" if pages[-1] else "") + line
    for n, page in enumerate(pages, 1):
        e.add_field(name=f"特性（{n}）", value=page, inline=False)
    return e


def codex_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="📖 バトルバイブル",
        description="見たいものを選んでください。\n（見られるのはあなただけです）",
        color=COLOR,
    )


class DetailView(discord.ui.View):
    """技の一覧：ページ切り替え（ある属性のみ）と、最初に戻る"""

    def __init__(self, element: str, page: int = 0):
        super().__init__(timeout=600)
        self.element = element
        self.page = page
        if element in PAGED:
            names = ("単体攻撃", "全体攻撃") if element in MAGIC_ELEMENTS else ("単体", "全体")
            sel = discord.ui.Select(
                placeholder="ページを選んでください",
                options=[discord.SelectOption(label=n, value=str(k), default=(k == page))
                         for k, n in enumerate(names)],
                row=0,
            )
            sel.callback = self.on_page
            self.add_item(sel)

    async def on_page(self, i: discord.Interaction):
        page = int(i.data["values"][0])
        await i.response.edit_message(embed=build_embed(self.element, page), view=DetailView(self.element, page))

    @discord.ui.button(label="最初に戻る", style=discord.ButtonStyle.secondary, row=1)
    async def back(self, i: discord.Interaction, b):
        await i.response.edit_message(content="属性を選んでください", embed=None, view=SkillSelectView())


class SkillSelectView(discord.ui.View):
    """スキル図鑑：属性を選ぶ"""

    def __init__(self):
        super().__init__(timeout=600)
        sel = discord.ui.Select(
            placeholder="属性を選んでください",
            options=[discord.SelectOption(label=el, value=el) for el in ELEMENT_CHOICES],
        )
        sel.callback = self.on_select
        self.add_item(sel)

    async def on_select(self, i: discord.Interaction):
        el = i.data["values"][0]
        await i.response.edit_message(content=None, embed=build_embed(el, 0), view=DetailView(el, 0))


class BibleRootView(discord.ui.View):
    """バトルバイブルの最初の画面（一般の人が押す。常設のパネルにもなる）"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="スキル図鑑", style=discord.ButtonStyle.primary, custom_id="bible:skill")
    async def skill(self, i: discord.Interaction, b):
        await send_ephemeral(i, "属性を選んでください", view=SkillSelectView())

    @discord.ui.button(label="状態異常/呪縛図鑑", style=discord.ButtonStyle.primary, custom_id="bible:status")
    async def status(self, i: discord.Interaction, b):
        await send_ephemeral(i, embed=status_embed())

    @discord.ui.button(label="バフ/デバフ図鑑", style=discord.ButtonStyle.primary, custom_id="bible:buff")
    async def buff(self, i: discord.Interaction, b):
        await send_ephemeral(i, embed=buff_embed())

    @discord.ui.button(label="特性図鑑", style=discord.ButtonStyle.primary, custom_id="bible:trait")
    async def trait(self, i: discord.Interaction, b):
        await send_ephemeral(i, embed=trait_embed())

    @discord.ui.button(label="クリティカル効果", style=discord.ButtonStyle.primary, custom_id="bible:crit")
    async def crit(self, i: discord.Interaction, b):
        await send_ephemeral(i, embed=crit_embed())
