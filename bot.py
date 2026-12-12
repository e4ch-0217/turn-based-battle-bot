"""エントリーポイント：パネル設置・スラッシュコマンド（複数サーバー対応）"""
import os

import discord
from discord import app_commands
from dotenv import load_dotenv

from config import VERSION
from messages import RULES_BODY, RULES_TITLE
from game.storage import Storage
from ui_battle import IN_USE, CharPick, open_battle_setup
from ui_admin import AdminCharView, ranking_embed
from ui_codex import CODEX_CHANNEL_NAME, CodexPanelView, SelectView, codex_panel_embed
from ui_create import char_card, ensure_work_channel, point_to, start_create, start_edit

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
DB_PATH = os.getenv("DB_PATH", "data/battle.db")


class CreatePanel(discord.ui.View):
    """キャラ作成パネル（永続）"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="キャラ作成", style=discord.ButtonStyle.success, custom_id="panel:create")
    async def create(self, i: discord.Interaction, b):
        await start_create(i, i.client.storage)


class BattlePanel(discord.ui.View):
    """バトル開始パネル（永続）。募集先はサーバーごとの設定を使う"""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="バトル開始", style=discord.ButtonStyle.primary, custom_id="panel:battle")
    async def battle(self, i: discord.Interaction, b):
        ch_id = i.client.storage.get_recruit_channel(i.guild_id) if i.guild_id else None
        channel = i.client.get_channel(ch_id) if ch_id else None
        if channel is None:
            return await i.response.send_message(
                "このサーバーの募集チャンネルが未設定です。管理者が募集に使うチャンネルで "
                "`/募集チャンネル設定` を実行してください", ephemeral=True)
        await open_battle_setup(i, i.client.storage, channel)


SETUP_NOTICE = (
    "このサーバーの募集チャンネルが未設定です（または消えています）。\n"
    "募集に使いたいチャンネルで `/募集チャンネル設定` を実行してください。"
    "（サーバー管理の権限が必要です）"
)


async def notify_setup(guild: discord.Guild):
    """未設定の案内を、システムチャンネル→オーナーDMの順に送る（1回だけ）"""
    storage = bot.storage
    if storage.is_notified(guild.id):
        return
    sent = False
    sys_ch = guild.system_channel
    if sys_ch is not None and sys_ch.permissions_for(guild.me).send_messages:
        try:
            await sys_ch.send(SETUP_NOTICE)
            sent = True
        except discord.HTTPException:
            pass
    if not sent:
        try:
            owner = guild.owner or await bot.fetch_user(guild.owner_id)
            await owner.send(f"【{guild.name}】\n{SETUP_NOTICE}")
            sent = True
        except discord.HTTPException:
            pass
    if sent:
        storage.mark_notified(guild.id)


async def check_guild(guild: discord.Guild):
    """募集チャンネルが未設定・消えている場合だけ案内する"""
    ch_id = bot.storage.get_recruit_channel(guild.id)
    if ch_id is not None:
        try:
            await bot.fetch_channel(ch_id)
            return
        except discord.HTTPException:
            pass
    await notify_setup(guild)


class BattleBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.storage = Storage(DB_PATH)

    async def setup_hook(self):
        self.add_view(CreatePanel())
        self.add_view(BattlePanel())
        self.add_view(CodexPanelView())
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        print(f"ログインしました: {self.user}")
        for guild in self.guilds:
            await check_guild(guild)

    async def on_guild_join(self, guild: discord.Guild):
        await check_guild(guild)


bot = BattleBot()


def _is_manager(i: discord.Interaction) -> bool:
    return bool(i.user.guild_permissions.manage_guild)


@bot.tree.command(name="募集チャンネル設定", description="このチャンネルを、このサーバーの募集チャンネルにします")
@app_commands.default_permissions(manage_guild=True)
async def set_recruit(i: discord.Interaction):
    if i.guild_id is None:
        return await i.response.send_message("サーバー内で実行してください", ephemeral=True)
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    i.client.storage.set_recruit_channel(i.guild_id, i.channel_id)
    await i.response.send_message(f"✅ このチャンネルを募集チャンネルに設定しました（{i.channel.mention}）", ephemeral=True)


async def ensure_codex_channel(guild: discord.Guild, category):
    """スキル図鑑チャンネル（一般の人は読むだけ、操作はボタンと選択メニュー）"""
    for ch in guild.text_channels:
        if ch.name == CODEX_CHANNEL_NAME:
            return ch
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(
            view_channel=True, send_messages=False, read_message_history=True),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
    }
    return await guild.create_text_channel(CODEX_CHANNEL_NAME, overwrites=overwrites,
                                           category=category, reason="バトルバイブル")


@bot.tree.command(name="パネル設置", description="キャラ作成・バトル開始のパネルを設置します")
@app_commands.default_permissions(manage_guild=True)
async def setup_panels(i: discord.Interaction):
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    if i.guild_id and i.client.storage.get_recruit_channel(i.guild_id) is None:
        note = "\n⚠ 募集チャンネルが未設定です。`/募集チャンネル設定` を先に実行してください。"
    else:
        note = ""
    await i.response.send_message("パネルを設置します" + note, ephemeral=True)
    await i.channel.send(
        embed=discord.Embed(
            title="🧑‍🎨 キャラ作成",
            description="ボタンを押すと、あなた専用のチャンネルでキャラクターを作れます（他の人には見えません）。",
            color=0x2ECC71,
        ),
        view=CreatePanel(),
    )
    await i.channel.send(
        embed=discord.Embed(
            title="⚔ バトル開始",
            description="キャラを選んで対戦を募集します。募集は、このサーバーの募集チャンネルに投稿されます。",
            color=0x3498DB,
        ),
        view=BattlePanel(),
    )


async def ensure_rules_channel(guild: discord.Guild, category):
    """ルールのチャンネル（一般の人は読むだけ）"""
    for ch in guild.text_channels:
        if ch.name == "ルール":
            return ch
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(
            view_channel=True, send_messages=False, read_message_history=True),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
    }
    return await guild.create_text_channel("ルール", overwrites=overwrites, category=category, reason="ルール")


@bot.tree.command(name="ルール設置", description="ルールのチャンネルを作り、ルールのパネルを置きます（管理者用）")
@app_commands.default_permissions(manage_guild=True)
async def rules_setup(i: discord.Interaction):
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    await i.response.defer(ephemeral=True)
    try:
        ch = await ensure_rules_channel(i.guild, i.channel.category)
        await ch.send(embed=discord.Embed(title=RULES_TITLE, description=RULES_BODY, color=0xF1C40F))
        await i.followup.send(f"ルールを {ch.mention} に置きました", ephemeral=True)
    except discord.HTTPException:
        await i.followup.send("ルールのチャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）", ephemeral=True)


@bot.tree.command(name="バイブル設置", description="バトルバイブルのチャンネルを作り、パネルを置きます（キャラ作成・募集とは別チャンネル）")
@app_commands.default_permissions(manage_guild=True)
async def setup_codex(i: discord.Interaction):
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    await i.response.defer(ephemeral=True)
    try:
        codex_ch = await ensure_codex_channel(i.guild, i.channel.category)
        await codex_ch.send(embed=codex_panel_embed(), view=CodexPanelView())
        await i.followup.send(f"バトルバイブルを {codex_ch.mention} に置きました", ephemeral=True)
    except discord.HTTPException:
        await i.followup.send("スキル図鑑のチャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）", ephemeral=True)


@bot.tree.command(name="スキル編集", description="自分のキャラのステータスとスキルを編集します（専用チャンネルで行う）")
async def edit_skills(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    storage = i.client.storage
    ch = await ensure_work_channel(i.guild, i.user, storage)
    if ch is None:
        return await i.followup.send("専用チャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）", ephemeral=True)
    chars = [(cid, rec) for cid, rec in storage.list_by_owner(i.user.id) if cid not in IN_USE]
    if not chars:
        return await i.followup.send("編集できるキャラがいません（作成していない、または対戦中・募集中のキャラです）", ephemeral=True)

    async def on_pick(pick_i: discord.Interaction, cid: int):
        # 選ばれたあとにも、持ち主と使用状況を確かめる
        rec = storage.get_owned(cid, pick_i.user.id)
        if rec is None or cid in IN_USE:
            return await pick_i.response.edit_message(content="そのキャラは編集できません", view=None)
        await start_edit(pick_i, storage, cid, rec)

    await point_to(i, ch, "スキル編集はこちらで行ってください")
    await ch.send("編集するキャラを選んでください", view=CharPick(chars, on_pick))


@bot.tree.command(name="キャラ確認", description="自分のキャラの内容を見ます（専用チャンネルで表示）")
async def check_char(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    storage = i.client.storage
    ch = await ensure_work_channel(i.guild, i.user, storage)
    if ch is None:
        return await i.followup.send("専用チャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）", ephemeral=True)
    chars = storage.list_by_owner(i.user.id)
    if not chars:
        return await i.followup.send("まだキャラがいません。「キャラ作成」から作ってください", ephemeral=True)

    async def on_pick(pick_i: discord.Interaction, cid: int):
        rec = storage.get_owned(cid, pick_i.user.id)
        if rec is None:
            return await pick_i.response.edit_message(content="そのキャラは見られません", view=None)
        await pick_i.response.edit_message(content=None, embed=char_card(rec), view=None)

    await point_to(i, ch, "キャラ確認はこちらで行ってください")
    await ch.send("確認するキャラを選んでください", view=CharPick(chars, on_pick))


@bot.tree.command(name="バトルバイブル", description="バトルバイブルを属性ごとに見ます（専用チャンネルで表示）")
async def codex(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    ch = await ensure_work_channel(i.guild, i.user, i.client.storage)
    if ch is None:
        return await i.followup.send("専用チャンネルを作れませんでした（Botの「チャンネルの管理」権限を確認してください）", ephemeral=True)
    await point_to(i, ch, "バトルバイブルはこちらで見られます")
    await ch.send("📖 バトルバイブル：属性を選んでください", view=SelectView())


@bot.tree.command(name="勝率ランキング", description="このサーバーのキャラ別勝率（5試合以上）を見ます（管理者用）")
@app_commands.default_permissions(manage_guild=True)
async def ranking(i: discord.Interaction):
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    await i.response.send_message(embed=ranking_embed(i.client.storage, i.guild_id), ephemeral=True)


@bot.tree.command(name="キャラ性能一覧", description="Botに作られたすべてのキャラの性能を見ます（管理者用）")
@app_commands.default_permissions(manage_guild=True)
async def all_chars(i: discord.Interaction):
    if not _is_manager(i):
        return await i.response.send_message("サーバー管理の権限が必要です", ephemeral=True)
    await i.response.send_message("キャラを選んでください", view=AdminCharView(i.client.storage), ephemeral=True)


@bot.tree.command(name="バージョン", description="Botの現在のバージョンを表示します")
async def version_cmd(i: discord.Interaction):
    await i.response.send_message(f"現在のバージョン：v{VERSION}", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN が未設定です（.env を確認してください）")
    bot.run(TOKEN)
