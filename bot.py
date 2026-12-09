"""エントリーポイント：パネル設置・スラッシュコマンド"""
import os

import discord
from discord import app_commands
from dotenv import load_dotenv

from game.storage import Storage
from ui_battle import IN_USE, open_battle_setup
from ui_create import start_create, start_edit

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
RECRUIT_CHANNEL_ID = int(os.getenv("RECRUIT_CHANNEL_ID", "0") or 0)
DB_PATH = os.getenv("DB_PATH", "data/battle.db")


class CreatePanel(discord.ui.View):
    """キャラ作成パネル（永続）"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="キャラ作成", style=discord.ButtonStyle.success, custom_id="panel:create")
    async def create(self, i: discord.Interaction, b):
        await start_create(i, i.client.storage)


class BattlePanel(discord.ui.View):
    """バトル開始パネル（永続）"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="バトル開始", style=discord.ButtonStyle.primary, custom_id="panel:battle")
    async def battle(self, i: discord.Interaction, b):
        channel = i.client.get_channel(RECRUIT_CHANNEL_ID) if RECRUIT_CHANNEL_ID else None
        await open_battle_setup(i, i.client.storage, channel)


class BattleBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.storage = Storage(DB_PATH)

    async def setup_hook(self):
        self.add_view(CreatePanel())
        self.add_view(BattlePanel())
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        print(f"ログインしました: {self.user}")


bot = BattleBot()


@bot.tree.command(name="パネル設置", description="キャラ作成・バトル開始のパネルを設置します")
@app_commands.default_permissions(manage_guild=True)
async def setup_panels(i: discord.Interaction):
    await i.response.send_message("パネルを設置します", ephemeral=True)
    await i.channel.send(
        embed=discord.Embed(
            title="🧑‍🎨 キャラ作成",
            description="ボタンを押すと、あなた専用の画面でキャラクターを作れます。",
            color=0x2ECC71,
        ),
        view=CreatePanel(),
    )
    await i.channel.send(
        embed=discord.Embed(
            title="⚔ バトル開始",
            description="キャラを選んで対戦を募集します。募集は募集チャンネルに投稿されます。",
            color=0x3498DB,
        ),
        view=BattlePanel(),
    )


async def char_autocomplete(i: discord.Interaction, current: str):
    rows = i.client.storage.list_by_owner(i.user.id)
    return [
        app_commands.Choice(name=rec["name"][:100], value=str(cid))
        for cid, rec in rows if current.lower() in rec["name"].lower()
    ][:25]


@bot.tree.command(name="スキル編集", description="作成済みキャラのスキルを編集します")
@app_commands.describe(キャラ="編集するキャラ")
@app_commands.autocomplete(キャラ=char_autocomplete)
async def edit_skills(i: discord.Interaction, キャラ: str):
    cid = int(キャラ)
    found = i.client.storage.get(cid)
    if found is None or found[0] != i.user.id:
        return await i.response.send_message("そのキャラは見つからないか、あなたのキャラではありません", ephemeral=True)
    if cid in IN_USE:
        return await i.response.send_message("対戦中・募集中のキャラは編集できません", ephemeral=True)
    await start_edit(i, i.client.storage, cid, found[1])


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN が未設定です（.env を確認してください）")
    bot.run(TOKEN)
