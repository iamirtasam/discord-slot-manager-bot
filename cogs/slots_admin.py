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


class SlotsAdmin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="create", aliases=["cr", "c"])
    @commands.has_permissions(administrator=True)
    async def create(self, ctx, user: discord.Member, duration: int, unit: str, plan: str, *, slot_name: str):
        plan = plan.lower()
        if plan not in CATEGORIES:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid plan/category.\n"
                                                      f"Valid plans are: `{', '.join(CATEGORIES.keys())}`"  ))
            view.add_item(container)
            return await ctx.send(view=view)

        try:
            dur_seconds = parse_duration(duration, unit)
        except ValueError as e:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(str(e)))
            view.add_item(container)
            return await ctx.send(view=view)

        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)

        # Prevent duplicate slots per user
        if str(user.id) in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User already has an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        # Create channel overwrites
        guild = ctx.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),  # Hide for everyone by default
            user: discord.PermissionOverwrite(
                read_messages=True, send_messages=True, mention_everyone=True,
                embed_links=True, attach_files=True, use_external_emojis=True
            ),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.get_role(CONFIG["EVERYONE_ROLE_ID"]): discord.PermissionOverwrite(read_messages=False),  # HiddenRole can't view
            guild.get_role(CONFIG["MEMBER_ROLE_ID"]): discord.PermissionOverwrite(read_messages=True, send_messages=False),  # VisibleRole can view only
        }


        category = guild.get_channel(CATEGORIES[plan])
        if not category:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Category ID for `{plan}` not found."))
            view.add_item(container)
            return await ctx.send(view=view)

    
        emoji = "ৎ୭・・" if plan == "elite" else "ৎ୭・・"
        channel_name = f"{emoji}{slot_name}".lower().replace(" ", "-")

        channel = await guild.create_text_channel(channel_name, overwrites=overwrites, category=category)
            # Assign roles based on plan
        try:
            if plan == "standard":
                role_standard = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                if role_standard:
                    await user.add_roles(role_standard)
            elif plan == "elite":
                role_elite = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role_elite:
                    await user.add_roles(role_elite)
            access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
            if access_role:
                await user.add_roles(access_role)
        except Exception as e:
            print(f"[Role Assignment Error] Could not assign role(s) to {user}: {e}")



        now_ts = int(datetime.datetime.utcnow().timestamp())
        end_ts = now_ts + dur_seconds

        # Save slot data
        slots[str(user.id)] = {
            "recovery_key": str(uuid.uuid4()).split("-")[0].upper(),
            "channel_id": channel.id,
            "start_ts": now_ts,
            "end_ts": end_ts,
            "plan": plan,
            "ping_limits": get_ping_limits(plan, dur_seconds),
            "everyone_used": 0,
            "here_used": 0,
            "held": False,
            "welcome_msg_id": None,
            "sticky_msg_id": None
        }
        save_json(SLOTS_FILE, slots)
        await dm_user(
            user,
            "🔐 Your Recovery Key",
            f"||**`{slots[str(user.id)]['recovery_key']}`**||\nKeep this key safe! It's your only way to recover your slot.",
            color=discord.Color.green()
        )


        # Send welcome embed with timestamps
        welcome_msg = await channel.send(view=slot_info_embed(slots[str(user.id)], user, channel))
        slots[str(user.id)]["welcome_msg_id"] = welcome_msg.id
        save_json(SLOTS_FILE, slots)

        # Send confirmation to ctx
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot created for {user.mention} in {channel.mention}"))
        view.add_item(container)
        await ctx.send(view=view)

        # Log creation in admin channel
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['correct/tick']} Slot Created",
                f"Slot `{channel.name}` created for {user.mention} by {ctx.author.mention}\nPlan: {plan.title()}\nExpires: <t:{end_ts}:F>"
            ))

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def transfer(self, ctx, old_user: discord.Member, new_user: discord.Member):
        slots = load_json(SLOTS_FILE)
        uid_old = str(old_user.id)
        uid_new = str(new_user.id)

        if uid_old not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} Old user has no active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        if uid_new in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} New user already has a slot."))
            view.add_item(container)
            return await ctx.send(view=view)


        guild = ctx.guild
        slot_data = slots[uid_old]
        channel = guild.get_channel(slot_data["channel_id"])

        # Update permissions
        if channel:
            try:
                await channel.set_permissions(old_user, overwrite=None)
                await channel.set_permissions(new_user, read_messages=True, send_messages=True, mention_everyone=True,
                                              embed_links=True, attach_files=True, use_external_emojis=True)
            except Exception as e:
                print(f"[Channel Permission Transfer Error]: {e}")

        # Remove old user’s roles
        try:
            roles_to_remove = [
                CONFIG["STANDARD_ROLE_ID"],
                CONFIG["ELITE_ROLE_ID"],
                CONFIG["ACCESS_ROLE_ID"]
            ]
            for rid in roles_to_remove:
                role = guild.get_role(rid)
                if role in old_user.roles:
                    await old_user.remove_roles(role)
        except Exception as e:
            print(f"[Old Role Removal Error]: {e}")

        # Add same plan-based roles to new user
        try:
            if slot_data["plan"] == "standard":
                role = guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                if role:
                    await new_user.add_roles(role)
            elif slot_data["plan"] == "elite":
                role = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role:
                    await new_user.add_roles(role)

            access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
            if access_role:
                await new_user.add_roles(access_role)
        except Exception as e:
            print(f"[New Role Assignment Error]: {e}")

        # Transfer data
        slots[uid_new] = slots.pop(uid_old)

        # Generate new recovery key for new user
        new_key = str(uuid.uuid4()).split("-")[0].upper()
        slots[uid_new]["recovery_key"] = new_key
        save_json(SLOTS_FILE, slots)

        # DM the recovery key to new user
        await dm_user(
            new_user,
            "🔐 Your New Recovery Key",
            f"||**`{new_key}`**||\nKeep this key safe! It's your only way to recover your slot.",
            color=discord.Color.green()
        )


        save_json(SLOTS_FILE, slots)

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot successfully transferred from {old_user.mention} to {new_user.mention}."))
        view.add_item(container)
        await ctx.send(view=view)

        # Log to admin channel
        log_chan = self.bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['correct/tick']} Slot Transferred",
                f"Slot from {old_user.mention} ➜ {new_user.mention}\nChannel: {channel.mention if channel else 'Unknown'}"
            ))

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def rename(self, ctx, user: discord.Member, *, new_name: str):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        channel = self.bot.get_channel(slot["channel_id"])

        if not channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
            view.add_item(container)
            return await ctx.send(view=view)

        new_name = new_name.lower().replace(" ", "-")
        await channel.edit(name=new_name)

        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['rename/pencil']} Slot Renamed", f"Slot has been renamed to `{new_name}` by staff."))
        await dm_user(user, f"{CONFIG['EMOJIS']['rename/pencil']} Slot Renamed", f"Your slot has been renamed to `{new_name}` by the staff.", discord.Color.orange())

    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Renamed slot for {user.mention} to `{new_name}`."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def move(self, ctx, user: discord.Member, new_plan: str):
        new_plan = new_plan.lower()
        if new_plan not in CATEGORIES:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid plan. Choose from: elite, standard"))
            view.add_item(container)
            return await ctx.send(view=view)

        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} User does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        channel = self.bot.get_channel(slot["channel_id"])
        new_category = ctx.guild.get_channel(CATEGORIES[new_plan])

        if not channel or not new_category:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Channel or new category not found."))
            view.add_item(container)
            return await ctx.send(view=view)

        await channel.edit(category=new_category)
        slot["plan"] = new_plan
        save_json(SLOTS_FILE, slots)

        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['refresh']} Slot Moved", f"Your slot has been moved to `{new_plan.title()}` plan."))
        await dm_user(user, f"{CONFIG['EMOJIS']['refresh']} Slot Moved", f"Your slot has been moved to `{new_plan.title()}` plan by staff.", discord.Color.blurple())


        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Moved slot of {user.mention} to `{new_plan.title()}`."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def extend(self, ctx, user: discord.Member, duration: int, unit: str):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cross']} User does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        try:
            dur_seconds = parse_duration(duration, unit)
        except ValueError as e:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(str(e),))
            view.add_item(container)
            return await ctx.send(view=view)

        # Extend the slot
        slot_data = slots[uid]
        slot_data["end_ts"] += dur_seconds
        save_json(SLOTS_FILE, slots)

        # DM the user
        await dm_user(
            user,
            "⏳ Slot Extended",
            f"Your slot has been extended by **{duration} {unit}**.\nNew Expiry: <t:{slot_data['end_ts']}:F>",
            color=discord.Color.green()
        )

        # Send updated welcome embed in the slot channel
        channel = ctx.guild.get_channel(slot_data["channel_id"])
        if channel:
            try:
                new_msg = await channel.send(view=slot_info_embed(slot_data, user, channel))
                slot_data["welcome_msg_id"] = new_msg.id
                save_json(SLOTS_FILE, slots)
            except Exception as e:
                print(f"[Extend Embed Error]: {e}")

        # Confirm to admin
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot for {user.mention} extended by **{duration} {unit}**."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def deleteslot(self, ctx, user: discord.Member):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} {user.mention} does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        channel = self.bot.get_channel(slot["channel_id"])

        # Delete the slot channel if it exists
        if channel:
            try:
                await channel.delete(reason=f"Slot deleted by {ctx.author}")
            except Exception as e:
                print(f"[DeleteSlot Channel Error]: {e}")

        # Remove roles
        try:
            if slot["plan"] == "standard":
                role = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                if role and role in user.roles:
                    await user.remove_roles(role)
            elif slot["plan"] == "elite":
                role = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role and role in user.roles:
                    await user.remove_roles(role)
            access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
            if access_role and access_role in user.roles:
                await user.remove_roles(access_role)
        except Exception as e:
            print(f"[DeleteSlot Role Error]: {e}")

        # Remove from JSON
        slots.pop(uid)
        save_json(SLOTS_FILE, slots)

        # DM the user
        await dm_user(user, f"{CONFIG['EMOJIS']['cancel/cross']} Slot Deleted",
                      f"Your slot has been permanently deleted by staff.")

        # Log it
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['cancel/cross']} Slot Deleted",
                f"Slot for {user.mention} permanently deleted by {ctx.author.mention}."
            ))

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot for {user.mention} has been deleted and removed from records."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def clean(self, ctx, user: discord.Member):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} This user does not have a slot record."))
            view.add_item(container)
            return await ctx.send(view=view)

    
        slot = slots[uid]
        channel_id = slot.get("channel_id")
        channel = self.bot.get_channel(channel_id)

        if channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} The slot channel still exists. Use `=revoke` or `=transfer` if needed."))
            view.add_item(container)
            return await ctx.send(view=view)

        # Channel doesn't exist, clean from file
        slots.pop(uid)
        save_json(SLOTS_FILE, slots)

        # Log in admin channel
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                "🧹 Slot Record Cleaned",
                f"Slot data for {user.mention} was cleaned because their channel no longer exists."
            ))

    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot data for {user.mention} has been cleaned from records."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command(name="setpings")
    @commands.has_permissions(administrator=True)
    async def setpings(self, ctx, user: discord.Member, here: int, here_label: str, everyone: int, everyone_label: str):
        """
        Usage: =setpings @user <here_count> here <everyone_count> everyone
        Example: =setpings @John 3 here 1 everyone
        """
        if here_label.lower() != "here" or everyone_label.lower() != "everyone":
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Usage: `=setpings @user <here> here <everyone> everyone`"))
            view.add_item(container)
            return await ctx.send(view=view)

        if here < 0 or everyone < 0:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Ping counts cannot be negative."))
            view.add_item(container)
            return await ctx.send(view=view)

        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} {user.mention} does not have an active slot."))
            view.add_item(container)
            return await ctx.send(view=view)



        slots[uid]["ping_limits"] = {"here": here, "everyone": everyone}
        save_json(SLOTS_FILE, slots)

        channel = self.bot.get_channel(slots[uid]["channel_id"])
        if channel:
            await channel.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['refresh']} Ping Limits Updated",
                f"Your ping limits have been updated by staff.\n`@here` → `{here}` | `@everyone` → `{everyone}`"
            ))

        await dm_user(user, f"{CONFIG['EMOJIS']['refresh']} Ping Limits Updated",
                      f"Your slot ping limits have been updated.\n`@here` → `{here}` | `@everyone` → `{everyone}`",
                      discord.Color.blurple())

        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['refresh']} Ping Limits Set",
                f"{user.mention}'s pings set by {ctx.author.mention}\n`@here` → `{here}` | `@everyone` → `{everyone}`"
            ))

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Ping limits for {user.mention} set to `{here}x @here` and `{everyone}x @everyone`."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def pingsreset(self, ctx):
        slots = load_json(SLOTS_FILE)
        updated_count = 0

        for uid, slot in slots.items():
            slot["everyone_used"] = 0
            slot["here_used"] = 0
            channel = self.bot.get_channel(slot["channel_id"])
            if not channel:
                continue

            try:
                def preserve(msg):
                    return msg.id == slot.get("welcome_msg_id")
                await channel.purge(limit=1000, check=lambda m: not preserve(m))
            except Exception:
                pass

            try:
                view = ping_usage_embed(0, 0, slot)
                msg = await channel.send(view=view)
                slot["sticky_msg_id"] = msg.id
                updated_count += 1
            except Exception:
                pass

        save_json(SLOTS_FILE, slots)

        alert_chan = self.bot.get_channel(PING_RESET_ALERT_CHANNEL)
        if alert_chan:
            # First ping the role so it gets notified
            await alert_chan.send(f"<@&{CONFIG['ACCESS_ROLE_ID']}>")  # Role mention outside embed

            # Then send the embed log
            await alert_chan.send(view=timestamp_embed(
                "> **Manual Ping Reset**",
                f"-# Ping counters for all active slots have been reset manually.\n-# **{updated_count}** slot channels updated."
            ))

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Manual ping reset completed for **{updated_count}** slots."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def genslotkey(self, ctx):
        slots = load_json(SLOTS_FILE)
        success_count = 0
        failed_users = []

        for uid in slots:
            try:
                slot_data = slots[uid]  # Always fetch fresh reference

                # Generate key if missing
                if "recovery_key" not in slot_data or not slot_data["recovery_key"]:
                    slot_data["recovery_key"] = str(uuid.uuid4()).split("-")[0].upper()

                user = await self.bot.fetch_user(int(uid))
                await dm_user(
                    user,
                    "🔐 Your Recovery Key",
                    f"||**`{slot_data['recovery_key']}`**||\nKeep this key safe! It's your only way to recover your slot.",
                    color=discord.Color.green()
                )
                success_count += 1

            except Exception as e:
                failed_users.append(uid)

        save_json(SLOTS_FILE, slots)  # Save new keys!

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Sent recovery keys to **{success_count}** users.\n"
                                                  f"{CONFIG['EMOJIS']['cross']} Failed to send to `{len(failed_users)}` users (DMs off or blocked)."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def sendrecoverypanel(self, ctx):
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(
            f"## {CONFIG['EMOJIS']['staff']} Tier Recovery System\n"
            "If you've lost access to your channel, you can use your **Private Recovery Key** to initiate a recovery.\n\n"
            "**Click the button below to begin the process.**"
        ))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay("-# Slot Key System • Recovery Panel"))
        view.add_item(container)
        await ctx.send(view=view)
        await ctx.send(view=RecoveryView())

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def resendinfo(self, ctx):
        slots = load_json(SLOTS_FILE)
        updated = 0

        for uid, slot in slots.items():
            user = self.bot.get_user(int(uid))
            channel = self.bot.get_channel(slot.get("channel_id"))

            if not user or not channel:
                continue

            # Delete old welcome message
            old_welcome_id = slot.get("welcome_msg_id")
            if old_welcome_id:
                try:
                    old_msg = await channel.fetch_message(old_welcome_id)
                    await old_msg.delete()
                except:
                    pass

            # Send new welcome embed
            new_msg = await channel.send(view=slot_info_embed(slot, user, channel))
            slot["welcome_msg_id"] = new_msg.id
            updated += 1

        save_json(SLOTS_FILE, slots)

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                f"## {CONFIG['EMOJIS']['refresh']} Slot Info Refreshed"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"Re-sent welcome/info embeds for **{updated}** active slots."
            )
        )
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def restoreserver(self, ctx):
        guild = ctx.guild
        restored_active = 0
        restored_revoked = 0
        failed = 0

        try:
            slots_data = load_json(SLOTS_FILE)
            revoked_data = load_json(REVOKED_FILE)
        except Exception as e:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"❌ Failed to load backup files.\n```{e}```"))
            view.add_item(container)
            await ctx.send(view=view)
            return

        # Combine all slots for processing, prioritizing active slots if there's overlap
        all_slots = {**revoked_data, **slots_data}

        admin_log_channel = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if not admin_log_channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay("❌ Admin log channel not found."))
            view.add_item(container)
            await ctx.send(view=view)
            return



        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay(
                "## 🛠️ Starting Server Restore\n"
                "Processing active and revoked slots... This may take a while."
            )
        )
        view.add_item(container)
        await ctx.send(view=view)


        for uid, slot in all_slots.items():
            try:
                user = await self.bot.fetch_user(int(uid))
                is_revoked = uid in revoked_data

                # Determine target category
                if is_revoked:
                    target_category_id = CONFIG["REVOKED_SLOT_CATEGORY_ID"]
                else:
                    target_category_id = CATEGORIES.get(slot["plan"])

                category = guild.get_channel(target_category_id)
                if not category:
                    print(f"[Restore Error] Category {target_category_id} not found for {uid}.")
                    failed += 1
                    continue

                # Channel name based on user's current name, or a placeholder if user not found
                emoji = "ৎ୭・・" if slot["plan"] == "elite" else "ৎ୭・・"
                channel_name = f"{emoji}{(user.name if user else uid)}".lower().replace(" ", "-")

                # Overwrites for the channel
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(read_messages=False),  # Hide for everyone by default
                    guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),
                }

                # Apply specific permissions based on slot status (active/revoked)
                if is_revoked:
                    # Revoked slot: hide from user, visible only to staff/admins
                    if user:
                        overwrites[user] = discord.PermissionOverwrite(read_messages=False, send_messages=False)
                
                    staff_role = guild.get_role(CONFIG["STAFF_ROLE_ID"])
                    admin_role = discord.utils.get(guild.roles, permissions=discord.Permissions(administrator=True))
                    if staff_role: overwrites[staff_role] = discord.PermissionOverwrite(read_messages=True)
                    if admin_role: overwrites[admin_role] = discord.PermissionOverwrite(read_messages=True)

                else: # Active slot
                    # User-specific permissions
                    if user:
                        overwrites[user] = discord.PermissionOverwrite(
                            read_messages=True, send_messages=True, mention_everyone=True,
                            embed_links=True, attach_files=True, use_external_emojis=True
                        )

                    # Default roles permissions
                    hidden_role = guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
                    visible_role = guild.get_role(CONFIG["MEMBER_ROLE_ID"])
                    if hidden_role: overwrites[hidden_role] = discord.PermissionOverwrite(read_messages=False)
                    if visible_role: overwrites[visible_role] = discord.PermissionOverwrite(read_messages=True, send_messages=False)

                # Check if channel already exists and update, or create new
                channel = guild.get_channel(slot.get("channel_id"))
                if channel:
                    await channel.edit(name=channel_name, category=category, overwrites=overwrites)
                else:
                    channel = await guild.create_text_channel(channel_name, overwrites=overwrites, category=category)
                    slot["channel_id"] = channel.id # Update slot data with new channel ID

                # Handle active slot specific behaviors
                if not is_revoked:
                    # Re-send welcome embed
                    if user:
                        try:
                            # Delete old welcome message if it exists
                            if slot.get("welcome_msg_id"):
                                old_welcome_msg = await channel.fetch_message(slot["welcome_msg_id"])
                                await old_welcome_msg.delete()
                        except discord.NotFound:
                            pass # Message already deleted
                        except Exception as e:
                            print(f"[Restore Error] Failed to delete old welcome message for {uid}: {e}")

                        welcome_msg = await channel.send(view=slot_info_embed(slot, user, channel))
                        slot["welcome_msg_id"] = welcome_msg.id

                    # Assign role if member is in guild
                    member = guild.get_member(user.id) if user else None
                    if member:
                        role_to_assign = None
                        if slot["plan"] == "elite":
                            role_to_assign = guild.get_role(CONFIG["ELITE_ROLE_ID"])
                        elif slot["plan"] == "standard":
                            role_to_assign = guild.get_role(CONFIG["STANDARD_ROLE_ID"])

                        if role_to_assign and role_to_assign not in member.roles:
                            await member.add_roles(role_to_assign)
                        access_role = guild.get_role(CONFIG["ACCESS_ROLE_ID"])
                        if access_role and access_role not in member.roles:
                            await member.add_roles(access_role)
                    # If user not in server, send DM about auto-recovery when they join
                    elif user and not member:
                        # This part is for future detection when user joins
                        # For now, just ensure channel is hidden and permissions are set correctly
                        pass # The on_member_join event listener would handle this

                    restored_active += 1
                else:
                    restored_revoked += 1

                # Update the slot data in the correct JSON file
                if is_revoked:
                    revoked_data[uid] = slot
                else:
                    slots_data[uid] = slot

            except Exception as e:
                print(f"[Restore Error] Processing {uid}: {e}")
                failed += 1

        # Save updated slot files
        save_json(SLOTS_FILE, slots_data)
        save_json(REVOKED_FILE, revoked_data)

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay("## 🛠️ Server Restore Completed")
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"{CONFIG['EMOJIS']['tick']} **Active Slots Restored**\n`{restored_active}`\n\n"
                f"{CONFIG['EMOJIS']['tick']} **Revoked Slots Processed**\n`{restored_revoked}`\n\n"
                f"❌ **Failed Entries**\n`{failed}`"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                "All channels and roles have been restored based on backup data."
            )
        )
        view.add_item(container)
        await ctx.send(view=view)
        await admin_log_channel.send(view=view)

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def slotstats(self, ctx):
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)

        total_active = len(slots)
        total_revoked = len(revoked)

        plan_counts = {"elite": 0, "standard": 0, "trial": 0}
        for slot in slots.values():
            plan = slot.get("plan")
            if plan in plan_counts:
                plan_counts[plan] += 1

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay("## 📊 Slot Statistics")
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**Active Slots**\n**{total_active}**\n\n"
                f"**Revoked Slots**\n**{total_revoked}**"
            )
        )
        container.add_item(discord.ui.Separator())
        for plan, count in plan_counts.items():
            container.add_item(
                discord.ui.TextDisplay(
                    f"**{plan.title()} Slots**\n**{count}**"
                )
            )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Slot Overview")
        )
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command(name="revoke", aliases=["r", "rev"])
    @has_admin_or_role("REVOKE_PERMS_ROLE_ID")
    async def revoke(self, ctx, user: discord.Member, *, reason: str = "No reason provided"):
        slots = load_json(SLOTS_FILE)
        revoked = load_json(REVOKED_FILE)

        uid = str(user.id)
        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = slots[uid]
        # Remove roles based on plan
        try:
            if slot["plan"] == "standard":
                role1 = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                role2 = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role1: await user.remove_roles(role1)
                if role2: await user.remove_roles(role2)
            elif slot["plan"] == "elite":
                role = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role: await user.remove_roles(role)

            # ✅ Remove ACCESS_ROLE_ID as well
            access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
            if access_role:
                await user.remove_roles(access_role)
        except Exception as e:
            print(f"[Role Removal Error] Could not remove roles from {user}: {e}")

        channel = self.bot.get_channel(slot['channel_id'])
        if not channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
            view.add_item(container)
            return await ctx.send(view=view)

        # Set permissions: hide from everyone, read-only for user
        # Reset permissions
        await channel.set_permissions(ctx.guild.default_role, overwrite=None)
        await channel.set_permissions(user,
            read_messages=True,
            send_messages=False,
            mention_everyone=False,
            view_channel=True,
            read_message_history=True,
            add_reactions=False
        )

        await channel.set_permissions(ctx.guild.me, read_messages=True, send_messages=True)

        # Deny access to specific roles
        role_hidden = ctx.guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
        role_visible = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
        if role_hidden:
            await channel.set_permissions(role_hidden, read_messages=False)
        if role_visible:
            await channel.set_permissions(role_visible, read_messages=False)

        # Allow only staff role and admins
        admin_role = discord.utils.get(ctx.guild.roles, permissions=discord.Permissions(administrator=True))
        staff_role = ctx.guild.get_role(CONFIG["STAFF_ROLE_ID"])
        if admin_role:
            await channel.set_permissions(admin_role, read_messages=True)
        if staff_role:
            await channel.set_permissions(staff_role, read_messages=True)

        # Move channel to revoked category
        revoked_category = ctx.guild.get_channel(CONFIG["REVOKED_SLOT_CATEGORY_ID"])
        if revoked_category:
            await channel.edit(category=revoked_category) #here



        # Send revoke message in slot channel
        await channel.send(view=timestamp_embed(
            f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked",
            f"Your slot has been revoked by staff.\n\nReason: {reason}"
        ))

        # DM user about revocation
        await dm_user(user, f"{CONFIG['EMOJIS']['cancel/cross']} Slot Revoked", f"Your slot has been revoked.\nReason: {reason}", discord.Color.red())

        # Move slot data to revoked file
        revoked[uid] = slot
        save_json(REVOKED_FILE, revoked)

        # Remove from active slots
        slots.pop(uid)
        save_json(SLOTS_FILE, slots)

        # Log in admin channel with who revoked
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['error']} Slot Revoked (Manual)",
                f"Slot for {user.mention} revoked by {ctx.author.mention}\nReason: {reason}"
            ))

    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot revoked for {user.mention}."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command(name="restore", aliases=["unrevoke", "unr"])
    @has_admin_or_role("UNREVOKE_PERMS_ROLE_ID")
    async def restore(self, ctx, user: discord.Member):
        revoked = load_json(REVOKED_FILE)
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in revoked:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No revoked slot found for {user.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot = revoked[uid]
        channel = self.bot.get_channel(slot["channel_id"])
        if not channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
            view.add_item(container)
            return await ctx.send(view=view)

        slot['everyone_used'] = 0
        slot['here_used'] = 0

        # Restore permissions: allow user to send & mention, default_role can read but not send
        # Reset permissions to default per-plan structure
        # Reset permissions to default per-plan structure
        await channel.set_permissions(ctx.guild.default_role, read_messages=False)

        await channel.set_permissions(user, read_messages=True, send_messages=True, mention_everyone=True,
            embed_links=True, attach_files=True, use_external_emojis=True)

        await channel.set_permissions(ctx.guild.me, read_messages=True, send_messages=True)

        # Update special roles' visibility
        role_hidden = ctx.guild.get_role(CONFIG["EVERYONE_ROLE_ID"])
        role_visible = ctx.guild.get_role(CONFIG["MEMBER_ROLE_ID"])
        if role_hidden:
            await channel.set_permissions(role_hidden, read_messages=False)
        if role_visible:
            await channel.set_permissions(role_visible, read_messages=True, send_messages=False)


        # Restore correct category
        target_category_id = CATEGORIES.get(slot["plan"])
        category = ctx.guild.get_channel(target_category_id)
        if category:
            await channel.edit(category=category)

        # Reassign correct user role
        try:
            if slot["plan"] == "standard":
                role_standard = ctx.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
                if role_standard and role_standard not in user.roles:
                    await user.add_roles(role_standard)
            elif slot["plan"] == "elite":
                role_elite = ctx.guild.get_role(CONFIG["ELITE_ROLE_ID"])
                if role_elite and role_elite not in user.roles:
                    await user.add_roles(role_elite)
        
            # ✅ Also assign ACCESS_ROLE_ID
            access_role = ctx.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
            if access_role and access_role not in user.roles:
                await user.add_roles(access_role)
            
        except Exception as e:
            print(f"[Restore Role Error] Couldn't reassign role to {user}: {e}")


        # Move back to active slots
        slots[uid] = slot
        save_json(SLOTS_FILE, slots)

        revoked.pop(uid)
        save_json(REVOKED_FILE, revoked)

        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['tick']} Slot Restored", f"Slot for {user.mention} has been restored and is now active."))
        await dm_user(user, f"{CONFIG['EMOJIS']['tick']} Slot Restored", "Your slot has been restored and reactivated.", discord.Color.green())

        # Log restore in admin channel
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['refresh']} Slot Restored",
                f"Slot for {user.mention} restored by {ctx.author.mention}"
            ))


        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot restored for {user.mention}."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command(name="hold", aliases=["h"])
    @commands.has_permissions(administrator=True)
    async def hold(self, ctx, user: discord.Member, *, reason: str):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)
        slot = slots[uid]

        if slot.get("held"):
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Slot for {user.mention} is already held."))
            view.add_item(container)
            return await ctx.send(view=view)

        channel = self.bot.get_channel(slot["channel_id"])
        if not channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
            view.add_item(container)
            return await ctx.send(view=view)



        # Remove send perms for user
        await channel.set_permissions(user, send_messages=False)

        slot["held"] = True
        save_json(SLOTS_FILE, slots)

        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['error']} Slot Held", f"Slot is held.\nReason: {reason}"))
        await dm_user(user, f"{CONFIG['EMOJIS']['error']} Slot Held", f"Your slot has been put on hold.\nReason: {reason}", discord.Color.red())

        # Log hold in admin channel
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['error']} Slot Held",
                f"Slot for {user.mention} held by {ctx.author.mention}\nReason: {reason}"
            ))

    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot held for {user.mention}."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command(name="unhold", aliases=["unh"])
    @commands.has_permissions(administrator=True)
    async def unhold(self, ctx, user: discord.Member):
        slots = load_json(SLOTS_FILE)
        uid = str(user.id)

        if uid not in slots:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} No active slot found for {user.mention}."))
            view.add_item(container)
            return await ctx.send(view=view)
        slot = slots[uid]

        if not slot.get("held"):
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['warning']} Slot for {user.mention} is not held."))
            view.add_item(container)
            return await ctx.send(view=view)

        channel = self.bot.get_channel(slot["channel_id"])
        if not channel:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Slot channel not found."))
            view.add_item(container)
            return await ctx.send(view=view)

        # Restore send perms for user
        await channel.set_permissions(user, send_messages=True)

        slot["held"] = False
        save_json(SLOTS_FILE, slots)

        await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['tick']} Slot Unheld", "Slot hold removed. You may continue using your slot."))
        await dm_user(user, f"{CONFIG['EMOJIS']['tick']} Slot Unheld", "Your slot hold has been lifted. You may now continue using it.", discord.Color.green())

        # Log unhold in admin channel
        log_chan = self.bot.get_channel(ADMIN_LOG_CHANNEL)
        if log_chan:
            await log_chan.send(view=timestamp_embed(
                f"{CONFIG['EMOJIS']['arrow']} Slot Unheld",
                f"Slot for {user.mention} unheld by {ctx.author.mention}"
            ))

    
        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['tick']} Slot unheld for {user.mention}."))
        view.add_item(container)
        await ctx.send(view=view)

    @commands.command()
    @has_admin_or_role("PAUSE_PERMS_ROLE_ID")
    async def pause(self, ctx, member: discord.Member, *, reason: str = None):
        slots = load_json(SLOTS_FILE)

        if str(member.id) not in slots:
            return await ctx.send(f"{CONFIG['EMOJIS']['cross']} User does not have a slot.")

        if not reason:
            return await ctx.send(f"{CONFIG['EMOJIS']['warning']} Please provide a reason.\nUsage: `=pause @user <reason>`")

        slot = slots[str(member.id)]
        channel = self.bot.get_channel(slot["channel_id"])

        if not channel:
            return await ctx.send(f"{CONFIG['EMOJIS']['cross']} Slot channel not found.")

        try:
            await channel.set_permissions(member, overwrite=None)
            await ctx.send(f"{CONFIG['EMOJIS']['tick']} Slot access paused and removed for {member.mention}.")
            # Use default if no reason is provided
            reason_text = reason if reason else "No reason given."

            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['error']} Slot Paused"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    "**This slot has been temporarily paused.**\n"
                    "Please refrain from dealing until resumed."
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**📌 Reason**\n{reason_text}"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    "-# Please contact staff for further questions."
                )
            )
            view.add_item(container)
            await channel.send(view=view)
        


            # Logging
            log_channel = self.bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
            if log_channel:
                await log_channel.send(view=timestamp_embed(
                    title="Slot Paused",
                    description=(
                        f"**User:** {member.mention} (`{member.id}`)\n"
                        f"**Paused by:** {ctx.author.mention} (`{ctx.author.id}`)\n"
                        f"**Reason:** {reason}"
                    )
                ))

        except Exception as e:
            await ctx.send(f"{CONFIG['EMOJIS']['cross']} Failed to pause slot: `{e}`")

    @commands.command()
    @has_admin_or_role("RESUME_PERMS_ROLE_ID")
    async def resume(self, ctx, member: discord.Member):
        slots = load_json(SLOTS_FILE)

        if str(member.id) not in slots:
            return await ctx.send(f"{CONFIG['EMOJIS']['cross']} User does not have a slot.")

        slot = slots[str(member.id)]
        channel = self.bot.get_channel(slot["channel_id"])

        if not channel:
            return await ctx.send(f"{CONFIG['EMOJIS']['cross']} Slot channel not found.")

        try:
            # Restore permissions
            overwrite = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                mention_everyone=True,
                embed_links=True,
                attach_files=True,
                use_external_emojis=True
            )
            await channel.set_permissions(member, overwrite=overwrite)

            await ctx.send(f"{CONFIG['EMOJIS']['tick']} Slot resumed and access restored for {member.mention}.")
            await channel.send(view=timestamp_embed(f"{CONFIG['EMOJIS']['refresh']} Slot Resumed", "Slot has been resumed by admin. Enjoy your access again!"))


            # Logging
            log_channel = self.bot.get_channel(CONFIG["ADMIN_LOG_CHANNEL"])
            if log_channel:
                await log_channel.send(view=timestamp_embed(
                    title="Slot Resumed",
                    description=(
                        f"**User:** {member.mention} (`{member.id}`)\n"
                        f"**Resumed by:** {ctx.author.mention} (`{ctx.author.id}`)"
                    )
                ))

        except Exception as e:
            await ctx.send(f"{CONFIG['EMOJIS']['cross']} Failed to resume slot: `{e}`")

    @create.error
    @revoke.error
    @restore.error
    @hold.error
    @unhold.error
    async def admin_command_error(self, ctx, error):
        if isinstance(error, commands.MissingPermissions):
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} You don't have permission to use this command."))
            view.add_item(container)
            await ctx.send(view=view)
        elif isinstance(error, commands.BadArgument):
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} Invalid argument. Please check your input."))
            view.add_item(container)
            await ctx.send(view=view)
        else:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(discord.ui.TextDisplay(f"{CONFIG['EMOJIS']['cancel/cross']} An error occurred: {error}"))
            view.add_item(container)
            await ctx.send(view=view)


async def setup(bot):
    await bot.add_cog(SlotsAdmin(bot))
