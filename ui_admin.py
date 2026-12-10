"""管理者向け：勝率ランキング・全キャラの性能一覧"""
import discord

from ui_create import char_card

MIN_GAMES = 5
PAGE = 25


def ranking_embed(storage, guild_id: int) -> discord.Embed:
    rows = storage.ranking(guild_id, MIN_GAMES)
    e = discord.Embed(
        title="🏆 キャラ別勝率ランキング（このサーバー）",
        description=(f"{MIN_GAMES}試合以上のキャラを表示\n"
                     "勝率＝勝ち ÷ 試合数（引き分けは試合数に含む）"),
        color=0xF1C40F,
    )
    if not rows:
        e.add_field(name="集計できません", value=f"{MIN_GAMES}試合以上のキャラがまだいません", inline=False)
        return e
    lines = []
    for n, (cid, total, wins) in enumerate(rows, 1):
        found = storage.get(cid)
        name = found[1]["name"] if found else "（削除済み）"
        rate = wins / total * 100
        lines.append(f"{n}. {name}　**{rate:.1f}%**（{wins}勝 / {total}試合）")
    e.add_field(name="ランキング", value="\n".join(lines)[:1024], inline=False)
    return e


class AdminCharView(discord.ui.View):
    """全キャラの性能を見る（管理者用・ページ切り替え付き）"""

    def __init__(self, storage):
        super().__init__(timeout=600)
        self.storage = storage
        self.rows = storage.list_all()
        self.page = 0
        self.render()

    def page_count(self) -> int:
        return max(1, (len(self.rows) + PAGE - 1) // PAGE)

    def render(self):
        self.clear_items()
        chunk = self.rows[self.page * PAGE:(self.page + 1) * PAGE]
        if chunk:
            opts = [discord.SelectOption(label=d["name"][:100], description=f"持ち主ID {owner}"[:100],
                                         value=str(cid)) for cid, owner, d in chunk]
            sel = discord.ui.Select(placeholder=f"キャラを選択（{self.page + 1}/{self.page_count()}ページ）",
                                    options=opts, row=0)
            sel.callback = self.on_pick
            self.add_item(sel)
        if self.page_count() > 1:
            prev = discord.ui.Button(label="前へ", style=discord.ButtonStyle.secondary,
                                     disabled=self.page == 0, row=1)
            nxt = discord.ui.Button(label="次へ", style=discord.ButtonStyle.secondary,
                                    disabled=self.page >= self.page_count() - 1, row=1)
            prev.callback = self.prev
            nxt.callback = self.next
            self.add_item(prev)
            self.add_item(nxt)

    async def on_pick(self, i: discord.Interaction):
        cid = int(i.data["values"][0])
        found = self.storage.get(cid)
        if found is None:
            return await i.response.edit_message(content="見つかりません（削除されています）", embed=None, view=self)
        owner, data = found
        await i.response.edit_message(content=f"持ち主：<@{owner}>", embed=char_card(data), view=self)

    async def prev(self, i: discord.Interaction):
        self.page -= 1
        self.render()
        await i.response.edit_message(view=self)

    async def next(self, i: discord.Interaction):
        self.page += 1
        self.render()
        await i.response.edit_message(view=self)
