"""本人だけに見えるメッセージ（共通チャンネル用）。15分たったら消える。"""
import asyncio

import discord

EPHEMERAL_TTL_SEC = 15 * 60


async def _delete_later(msg: discord.WebhookMessage):
    await asyncio.sleep(EPHEMERAL_TTL_SEC)
    try:
        await msg.delete()
    except discord.HTTPException:
        pass


async def send_ephemeral(i: discord.Interaction, content=None, **kwargs):
    """本人だけに見える案内を出す。15分後に自動で消す（Discordの仕様で、15分を過ぎると消せないため）"""
    if i.response.is_done():
        msg = await i.followup.send(content, ephemeral=True, wait=True, **kwargs)
        asyncio.create_task(_delete_later(msg))
        return msg
    await i.response.send_message(content, ephemeral=True, delete_after=EPHEMERAL_TTL_SEC, **kwargs)
