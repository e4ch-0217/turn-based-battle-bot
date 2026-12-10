"""スキル図鑑：属性を選ぶと、その属性の技の一覧を出す（本人だけに見える）"""
import discord

from game.data import ELEMENT_CHOICES, skills_of_element
from messages import ELEMENT_NOTES, SKILL_NOTES

COLOR = 0x9B59B6


def build_embed(element: str) -> discord.Embed:
    skills = sorted(skills_of_element(element), key=lambda s: (-s.cost, s.name))
    desc = f"{len(skills)}種類"
    if element in ELEMENT_NOTES:
        desc = f"**クリティカル時の効果**\n{ELEMENT_NOTES[element]}\n\n{desc}"
    e = discord.Embed(title=f"📖 スキル図鑑：{element}", description=desc, color=COLOR)
    for s in skills:
        note = SKILL_NOTES.get(s.name, "")
        value = s.describe() + (f"\n{note}" if note else "")
        e.add_field(name=s.name, value=value, inline=False)
    return e


class CodexView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
        self.sel = discord.ui.Select(
            placeholder="属性を選んでください",
            options=[discord.SelectOption(label=el, value=el) for el in ELEMENT_CHOICES],
        )
        self.sel.callback = self.on_select
        self.add_item(self.sel)

    async def on_select(self, i: discord.Interaction):
        await i.response.edit_message(embed=build_embed(self.sel.values[0]), view=self)
