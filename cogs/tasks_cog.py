import discord
from discord.ext import commands, tasks
import datetime
import asyncio
import uuid
import os
import re
import platform
import requests
import aiohttp
import pytz
from jinja2 import Template

from core.config import (
    CONFIG, CATEGORIES, PING_LIMITS, get_ping_limits,
    ADMIN_LOG_CHANNEL, PING_RESET_ALERT_CHANNEL, bot_start_time,
)
from core.storage import SLOTS_FILE, REVOKED_FILE, load_json, save_json
from core.helpers import parse_duration, dm_user
from core.embeds import timestamp_embed, ping_usage_embed, slot_info_embed
from core.checks import has_role, has_admin_or_role
from core.views import RecoveryView, CustomEmojiView, EmojiModal


class Tasks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.check_expired_slots.start()
        self.check_expiry_warnings.start()
        self.daily_ping_reset.start()

    def cog_unload(self):
        self.check_expired_slots.cancel()
        self.check_expiry_warnings.cancel()
        self.daily_ping_reset.cancel()

    @tasks.loop(seconds=60)
    async def check_expired_slots(self, ):
        slots = load_json(SLOTS_FILE)
        now_ts = int(datetime.datetime.utcnow().timestamp())
        to_revoke = []

        for uid, slot in slots.items():
            if not slot.get("held", False) and now_ts > slot["end_ts"]:
                to_revoke.append(uid)

        for uid in to_revoke:
            slot = slots[uid]
            channel = self.bot.get_channel(slot["channel_id"])
            user = self.bot.get_user(int(uid))

            # ✅ Remove roles (tier + access)
            guild = channel.guild if channel else None
            if guild and user:
                try:
                    if slot["plan"] == "standard":
                        role_std = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                        if role_std and role_std in user.roles:
                            await user.remove_roles(role_std)
                    elif slot["plan"] == "elite":
                        role_elite = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                        if role_elite and role_elite in user.roles:
                            await user.remove_roles(role_elite)

                    access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                    if access_role and access_role in user.roles:
                        await user.remove_roles(access_role)
                except Exception as e:
                    print(f"[Slot Expiry Role Removal Error]: {e}")

            # ✅ Notify user
            # ✅ Notify user
            if user:
                await dm_user(
                    user,
                    f"{CONFIG['EMOJIS']['cancel/cross']} Slot Expired",
                    "Your slot has expired and has been deleted. Contact staff to renew.",
                    discord.Color.dark_gray()
                )

            # ✅ Log it
            log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
            if log_chan:
                await log_chan.send(view=timestamp_embed(
                    f"{CONFIG['EMOJIS']['cancel/cross']} Slot Expired & Deleted",
                    f"Slot for {user.mention if user else f'User {uid}'} auto-expired and was deleted."
                ))

            # ✅ Delete channel if it still exists
            if channel:
                try:
                    await channel.delete()
                except Exception as e:
                    print(f"[Channel Delete Error]: {e}")

            # ✅ Remove from slot records
            slots.pop(uid)

        # ✅ Save updated slots file
        save_json(SLOTS_FILE, slots)

    @tasks.loop(minutes=60)
    async def check_expiry_warnings(self, ):
        slots = load_json(SLOTS_FILE)
        now_ts = int(datetime.datetime.utcnow().timestamp())
        warning_threshold = 24 * 3600  # 24 hours in seconds
        warned_users = []

        for uid, slot in slots.items():
            end_ts = slot.get("end_ts", 0)
            if end_ts - now_ts <= warning_threshold and end_ts - now_ts > 0:
                # Skip already warned slots
                if slot.get("warned", False):
                    continue

                user = await self.bot.fetch_user(int(uid))
                channel = self.bot.get_channel(slot['channel_id'])
                if not channel or not user:
                    continue

                # Send warning in slot channel
                await channel.send(view=timestamp_embed(
                    f"{CONFIG['EMOJIS']['warning']} Slot Expiry Warning",
                    f"{user.mention}, your slot will expire in less than 24 hours.\nPlease contact the staff to renew."
                ))

                # Send DM warning
                await dm_user(
                    user,
                    f"{CONFIG['EMOJIS']['warning']} Slot Expiry Warning",
                    "Your slot will expire in less than 24 hours. Contact staff if you'd like to renew.",
                    discord.Color.orange()
                )

                # Log in admin channel
                log_channel = self.bot.get_channel(ADMIN_LOG_CHANNEL)
                if log_channel:
                    await log_channel.send(view=timestamp_embed(
                        f"{CONFIG['EMOJIS']['warning']} Expiry Warning Sent",
                        f"Sent expiry warning to {user.mention} (`{user.id}`) — {channel.mention}"
                    ))

                slot["warned"] = True
                warned_users.append(uid)

            

        if warned_users:
            save_json(SLOTS_FILE, slots)

    @tasks.loop(time=datetime.time(hour=22, minute=0, tzinfo=pytz.utc))
    async def daily_ping_reset(self, ):
        slots = load_json(SLOTS_FILE)
        for uid, slot in slots.items():
            slot["everyone_used"] = 0
            slot["here_used"] = 0


        save_json(SLOTS_FILE, slots)

        alert_chan = self.bot.get_channel(PING_RESET_ALERT_CHANNEL)
        if alert_chan:
            ACCESS_ROLE_ID = CONFIG["ACCESS_ROLE_ID"]

            embed = discord.Embed(
                title="Slot Pings Reset",
                description=(
                    "Hello Merchants! 👋\n\n"
                    "The slot pings have been reset. Please be aware and keep track of your slots accordingly."
                ),
                color=0x2c2f33  # Bright green
            )

        
            embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550614668185630/refresh.png?ex=68927265&is=689120e5&hm=28f5084d078d5f65165e63aeff4c665e09bf2d21fa9af2902084828a791b22aa&")
            embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png?ex=68927275&is=689120f5&hm=8bb84c924d812ee7339fb530faf5695cc3e8c7b445070f6b24449100d7f58c6f&")

        
            embed.set_footer(text="Automated Message")

        
            await alert_chan.send(
                content=f"<@&{ACCESS_ROLE_ID}>",  # pings the Access role
                embed=embed
            )


async def setup(bot):
    await bot.add_cog(Tasks(bot))
