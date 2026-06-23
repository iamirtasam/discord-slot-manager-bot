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


class HelpLayout(discord.ui.LayoutView):
    def __init__(self, ctx):
        super().__init__(timeout=300.0)
        self.ctx = ctx
        self.container = discord.ui.Container(accent_color=None)
        self.setup_main()
        self.add_item(self.container)

    def setup_main(self):
        self.container.clear_items()
        self.container.add_item(discord.ui.TextDisplay(
            f"## {CONFIG['EMOJIS']['message']} NovaSlots Help Menu\n"
            "Please select your help category from the dropdown below."
        ))
        self.container.add_item(discord.ui.Separator())

        # The dropdown goes inside an ActionRow, inside the container
        select_row = discord.ui.ActionRow(
            discord.ui.Select(
                placeholder="Select a help category...",
                options=[
                    discord.SelectOption(label="User Commands", value="user"),
                    discord.SelectOption(label="Moderator Commands", value="mod"),
                    discord.SelectOption(label="Admin Commands", value="admin"),
                ]
            )
        )
        # Attach the callback to the select
        select_row.children[0].callback = self.dropdown_callback
        self.container.add_item(select_row)

    async def dropdown_callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("This isn't for you.", ephemeral=True)

        value = interaction.data['values'][0]
        self.container.clear_items()

        if value == "user":
            self.container.add_item(discord.ui.TextDisplay(
                "## User Commands\n"
                "> - **`=slotinfo [user]`** — View slot info.\n"
                "> - **`=pings`** — View remaining pings.\n"
                "> - **`=timeleft`** — See when your slot expires.\n"
                "> - **`=slotowners`** — View current slot owners.\n"
                "> - **`=nuke`** — Nukes your slot channel.\n"
                "> - **`=tx <txID>`** — Litecoin transaction lookup.\n"
                "> - **`=bal <address>`** — Litecoin address balance.\n"
                "> - **`=whois [user]`** — View user info.\n"
                "> - **`=find <keyword>`** — Search messages in slots.\n"
                "> - **`=calc <expression>`** — Solve math.\n"
                "> - **`=convert <amount> <from> <to>`** — Currency converter."
            ))
        elif value == "mod":
            self.container.add_item(discord.ui.TextDisplay(
                "## Moderator Commands\n"
                "> - **`=warn <user> <reason>`** — Warn user.\n"
                "> - **`=removewarns <user>`** — Clear warnings.\n"
                "> - **`=listwarns <user>`** — Show warnings.\n"
                "> - **`=mute <user>`** / **`=unmute <user>`** — Mute control.\n"
                "> - **`=tempmute <user> <mins> <reason>`** — Temp mute.\n"
                "> - **`=modlog <user>`** — View mod log.\n"
                "> - **`=purge <amount>`** — Delete messages.\n"
                "> - **`=transcript [@user]`** — Save transcript."
            ))
        elif value == "admin":
            self.container.add_item(discord.ui.TextDisplay(
                "## Admin Commands\n"
                "> - **`=create <user> <time> <unit> <plan> <name>`** — Create slot.\n"
                "> - **`=deleteslot @user`** — Deletes a slot of a user.\n"
                "> - **`=revoke <user> <reason>`** — Revoke slot.\n"
                "> - **`=restore <user>`** — Restore slot.\n"
                "> - **`=hold <user>`** / **`=unhold <user>`** — Hold control.\n"
                "> - **`=pause <user>`** / **`=resume <user>`** — Pause control.\n"
                "> - **`=rename <user> <name>`** / **`=move <user> <plan>`**\n"
                "> - **`=transfer <old> <new>`** / **`=extend <user> <time> <unit>`**\n"
                "> - **`=slotstats`** / **`=pingsreset`** / **`=resendinfo`**\n"
                "> - **`=dm @user <message>`** — Send a message to a user.\n"
                "> - **`=dmall <message>`** — Send a message to all the users in the server.\n"
                "> - **`=kick <user>`** / **`=lock`** / **`=unlock`**"
            ))

        self.container.add_item(discord.ui.Separator())
        self.container.add_item(discord.ui.TextDisplay(f"-# {CONFIG['SERVER_VANITY']} | Help Panel"))

        # Add the dropdown back
        back_row = discord.ui.ActionRow(
            discord.ui.Select(
                placeholder="Select a help category...",
                options=[
                    discord.SelectOption(label="User Commands", value="user"),
                    discord.SelectOption(label="Moderator Commands", value="mod"),
                    discord.SelectOption(label="Admin Commands", value="admin"),
                ]
            )
        )
        back_row.children[0].callback = self.dropdown_callback
        self.container.add_item(back_row)

        await interaction.response.edit_message(view=self)


os.makedirs("transcripts/screenshots", exist_ok=True)

html_template = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Transcript</title>
  <style>
    body { background-color: #2f3136; font-family: 'Segoe UI'; color: #dcddde; margin: 0; padding: 20px; }
    .container { max-width: 1000px; margin-left: 20px; }
    .message { display: flex; align-items: flex-start; margin-bottom: 16px; padding: 8px 0; }
    .avatar { width: 32px; height: 32px; border-radius: 50%; margin-right: 12px; }
    .content { background-color: #36393f; padding: 10px 14px; border-radius: 8px; max-width: 100%; }
    .username { font-weight: bold; color: white; }
    .timestamp { color: #72767d; font-size: 12px; margin-left: 8px; }
    .text { margin-top: 4px; white-space: pre-wrap; }
    .attachment img { margin-top: 8px; max-width: 300px; border-radius: 4px; }
    .footer { margin-top: 32px; color: #aaa; font-size: 12px; text-align: center; }
  </style>
</head>
<body>
  <div class="container">
    {% for msg in messages %}
    <div class="message">
      <img class="avatar" src="{{ msg.avatar }}" />
      <div class="content">
        <div><span class="username">{{ msg.author }}</span><span class="timestamp">{{ msg.time }}</span></div>
        <div class="text">{{ msg.content|safe }}</div>
        {% if msg.attachment %}
        <div class="attachment"><img src="screenshots/{{ msg.attachment }}" /></div>
        {% endif %}
      </div>
    </div>
    {% endfor %}
    <div class="footer">Generated on {{ date }}</div>
  </div>
</body>
</html>
"""


def linkify(text):
    url_pattern = r"(https?://[^\s]+)"
    text = re.sub(url_pattern, r'<a href="\1" target="_blank">\1</a>', text)
    return text


class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def help(self, ctx):
        try:
            await ctx.message.delete()
        except:
            pass
        await ctx.send(view=HelpLayout(ctx))

    @commands.command(name="whois")
    async def whois(self, ctx, member: discord.Member = None):
        member = member or ctx.author

        def format_discord_timestamp(dt):
            return f"<t:{int(dt.timestamp())}:F>"


        roles = [role.mention for role in member.roles if role != ctx.guild.default_role]
        roles_display = "\n".join(roles) if roles else "None"


        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.Section(
                discord.ui.TextDisplay(
                    f"## Whois {member.display_name}\n"
                    f"**Nickname:** `{member.nick if member.nick else 'None'}`\n"
                    f"**Mention:** {member.mention}\n"
                    f"**Username:** `{member.name}`\n"
                    f"**User ID:** `{member.id}`\n\n"
                    f"**Account Created:** {format_discord_timestamp(member.created_at)}\n"
                    f"**Joined Server:** {format_discord_timestamp(member.joined_at)}"
                ),
                accessory=discord.ui.Thumbnail(media=member.display_avatar.url)
            )
        )

        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**Roles:**\n{roles_display}"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(f"-# Requested by {ctx.author}")
        )
        view.add_item(container)
        reply = await ctx.reply(view=view, mention_author=False)
        await asyncio.sleep(60)
        try:
            await ctx.message.delete()
        except: pass
        try:
            await reply.delete()
        except: pass

    @commands.command(name="calc")
    async def calc(self, ctx, *, equation):
        await ctx.message.delete(delay=0)

        expression = equation.replace("x", "*").replace(",", ".")
        api_url = "https://api.mathjs.org/v4/"

        try:
            response = requests.get(api_url, params={"expr": expression})
            if response.status_code == 200:
                result = response.text
            else:
                raise Exception("Math API error")

            embed = discord.Embed(
                title=F"{CONFIG['EMOJIS']['staff']} Calculation Result",
                description=f"### {CONFIG['EMOJIS']['arrow']}**Expression**\n`{equation}`\n### {CONFIG['EMOJIS']['arrow']}**Result**\n`{result}`",
                color=discord.Color.green(),
                timestamp=ctx.message.created_at
            )

        except Exception:
            embed = discord.Embed(
                title=f"{CONFIG['EMOJIS']['error']} Calculation Failed",
                description=f"### **Expression**\n`{equation}`\n\n### **Error**\n`Invalid or unsupported expression.`",
                color=discord.Color.red(),
                timestamp=ctx.message.created_at
            )

        embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1302239644670234655/0c00ee10-e171-49f1-8f13-6ae39fe761d3.png")
        embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
        embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)

        reply = await ctx.send(embed=embed)
        await asyncio.sleep(60)
        try:
            await reply.delete()
        except:
            pass

    @commands.command(name="botinfo")
    async def botinfo(self, ctx):
        current_time = datetime.datetime.utcnow()
        uptime = str(current_time - bot_start_time).split('.')[0]

        python_version = platform.python_version()
        dpy_version = discord.__version__

        guild_count = len(self.bot.guilds)
        user_count = len(set(self.bot.get_all_members()))
        latency = round(self.bot.latency * 1000)

        view = discord.ui.LayoutView()
        container = discord.ui.Container(accent_color=None)
        container.add_item(
            discord.ui.TextDisplay("## Bot Information")
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay(
                f"**⏱ Uptime**\n`{uptime}`\n\n"
                f"**📡 Latency**\n`{latency}ms`\n\n"
                f"**🌐 Servers**\n`{guild_count}`"
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(
            discord.ui.TextDisplay("-# Made by joystoss | 1493505373611753562")
        )
        view.add_item(container)
        bot_message = await ctx.send(view=view, delete_after=120)
        try:
            await ctx.message.delete(delay=120)
        except:
            pass

    @commands.command()
    @commands.has_permissions(administrator=True)
    async def say(self, ctx, *, message: str):
        try:
            await ctx.message.delete()
        except:
            pass
        await ctx.send(message)

    @commands.command()
    async def transcript(self, ctx, user: discord.Member = None, limit: int = 300):
        await ctx.message.delete()
        messages = []

        async for msg in ctx.channel.history(limit=limit, oldest_first=True):
            attachment_filename = None
            if msg.attachments:
                attachment = msg.attachments[0]
                attachment_filename = f"{msg.id}_{attachment.filename}"
                path = f"transcripts/screenshots/{attachment_filename}"
                async with aiohttp.ClientSession() as session:
                    async with session.get(attachment.url) as resp:
                        if resp.status == 200:
                            with open(path, 'wb') as f:
                                f.write(await resp.read())

            content = linkify(discord.utils.escape_mentions(msg.clean_content))
            messages.append({
                "author": str(msg.author),
                "time": msg.created_at.strftime("%d %b %Y • %H:%M"),
                "content": content,
                "attachment": attachment_filename,
                "avatar": msg.author.display_avatar.url
            })

        # Timestamp and filename with channel name
        now = datetime.datetime.now()
        formatted_date = now.strftime("%Y-%m-%d")
        file_name = f"transcript-{ctx.channel.name}-{formatted_date}.html"
        file_path = f"transcripts/{file_name}"

        rendered = Template(html_template).render(
            messages=messages,
            date=now.strftime("%A, %d %B %Y • %H:%M")
        )

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(rendered)

        file = discord.File(file_path, filename=file_name)
        transcript_channel = self.bot.get_channel(CONFIG["TRANSCRIPT_CHANNEL_ID"])

        # Log embed to TRANSCRIPT_CHANNEL_ID
        log_embed = discord.Embed(
            title="📄 Transcript Saved",
            description=f"Transcript from {ctx.channel.mention}",
            color=discord.Color.blurple(),
            timestamp=now
        )
        log_embed.add_field(name="Requested By", value=ctx.author.mention, inline=True)
        log_embed.add_field(name="Channel Name", value=f"`{ctx.channel.name}`", inline=True)
        log_embed.add_field(name="Messages Logged", value=str(len(messages)), inline=True)
        log_embed.set_footer(text=f"{formatted_date} • {ctx.guild.name}", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)

        await transcript_channel.send(embed=log_embed, file=file)

        # DM to target user if provided
        if user:
            try:
                embed = discord.Embed(
                    title="📄 Your Transcript",
                    description=f"Here’s the transcript from **{ctx.guild.name}** · {ctx.channel.mention}.",
                    color=discord.Color.green(),
                    timestamp=now
                )
                embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)
                await user.send(embed=embed, file=discord.File(file_path, filename=file_name))
            except discord.Forbidden:
                await ctx.send(f"{CONFIG['EMOJIS']['error']} Couldn't DM {user.mention}. They might have DMs turned off.", delete_after=10)


async def setup(bot):
    await bot.add_cog(Utility(bot))
