"""スキル図鑑：一般プレイヤーが、ボタンと選択メニューだけで見られる（結果は本人だけに見える）"""
import discord

from game.data import ELEMENT_CHOICES, SCOPE_TEXT, skills_of_element
from messages import ELEMENT_NOTES, PHYS_CONCEPT, PHYS_INTRO, PHYS_TRAITS, SKILL_NOTES
from game.data import PHYS_ELEMENTS

COLOR = 0x9B59B6
CODEX_CHANNEL_NAME = "バトルバイブル"


PHYS_LABEL = {"打撃": "打撃(物理)", "斬撃": "斬撃(物理)", "射撃": "射撃(物理)"}
ATTACK_TEXT = {"enemy_one": "単体攻撃", "enemy_all": "全体攻撃"}


def element_label(element: str) -> str:
    return PHYS_LABEL.get(element, element)


def skill_summary(s) -> str:
    """図鑑に出す、技の説明（例：究極ダメージ・単体攻撃・デッキコスト10・1回使用可能）"""
    tier = s.tier
    if s.power > 0:
        kind = f"{tier}ダメージ・{ATTACK_TEXT[s.scope]}" if tier else f"ダメージ・{ATTACK_TEXT[s.scope]}"
    else:
        target = SCOPE_TEXT[s.scope]
        kind = f"{tier}効果・{target}" if tier else f"効果・{target}"
    uses = "無制限使用可能" if s.uses is None else f"{s.uses}回使用可能"
    return f"{kind}・デッキコスト{s.cost}・{uses}"


def build_embed(element: str) -> discord.Embed:
    skills = sorted(skills_of_element(element), key=lambda s: (-s.cost, s.name))
    is_phys = element in PHYS_ELEMENTS
    label = f"{element}(物理)" if is_phys else element
    e = discord.Embed(title=f"📖 バトルバイブル：{label}", color=COLOR)
    parts = []
    if is_phys:
        parts.append(f"*{PHYS_CONCEPT.get(element, '')}*")
        parts.append(PHYS_INTRO)
    elif element in ELEMENT_NOTES:
        parts.append(ELEMENT_NOTES[element])
    if parts:
        e.description = "\n\n".join(parts)
    lines = []
    for s in skills:
        if is_phys:
            line = f"**{s.name}**\n{s.describe()}\n個性:{PHYS_TRAITS.get(s.name, 'とくになし')}"
        else:
            line = f"**{s.name}**\n{s.describe()}"
            note = SKILL_NOTES.get(s.name)
            if note:
                line += f"\n※{note}"
        lines.append(line)
    e.add_field(name=f"{len(skills)}種類", value="\n\n".join(lines)[:1024], inline=False)
    return e


def codex_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="📖 バトルバイブル",
        description="属性を選ぶと、技の一覧が出ます。\n（見られるのはあなただけです）",
        color=COLOR,
    )


class DetailView(discord.ui.View):
    """技の一覧の画面：「最初に戻る」で属性選択へ"""

    def __init__(self):
        super().__init__(timeout=600)

    @discord.ui.button(label="最初に戻る", style=discord.ButtonStyle.secondary)
    async def back(self, i: discord.Interaction, b):
        await i.response.edit_message(content="属性を選んでください", embed=None, view=SelectView())


class SelectView(discord.ui.View):
    """属性の選択画面（一般プレイヤーが押したときに、本人だけに出す）"""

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
        await i.response.edit_message(content=None, embed=build_embed(el), view=DetailView())


class CodexPanelView(discord.ui.View):
    """図鑑チャンネルに置く常設のパネル（再起動後も動く）"""

    def __init__(self):
        super().__init__(timeout=None)
        sel = discord.ui.Select(
            placeholder="属性を選んでください",
            custom_id="codex:panel",
            options=[discord.SelectOption(label=el, value=el) for el in ELEMENT_CHOICES],
        )
        sel.callback = self.on_select
        self.add_item(sel)

    async def on_select(self, i: discord.Interaction):
        el = i.data["values"][0]
        await i.response.send_message(embed=build_embed(el), view=DetailView(), ephemeral=True)
