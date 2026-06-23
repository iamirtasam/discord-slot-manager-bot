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


class Crypto(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(aliases=['exch'])
    async def convert(self, ctx, amount: float, from_currency: str, to_currency: str):
        await ctx.message.delete()

        from_currency = from_currency.lower()
        to_currency = to_currency.lower()

        supported_pairs = {
            "eur": ["usd", "ltc", "inr"],
            "usd": ["eur", "ltc", "inr", "gbp"],
            "inr": ["usd", "ltc"],
            "gbp": ["usd", "ltc"],
            "ltc": ["usd", "eur", "gbp", "inr"]
        }

        if from_currency not in supported_pairs or to_currency not in supported_pairs[from_currency]:
            error_embed = discord.Embed(
                title=f"{CONFIG['EMOJIS']['error']} Conversion Failed",
                description="Unsupported currency pair. Only specific pairs are available.",
                color=discord.Color.red()
            )
            msg = await ctx.send(embed=error_embed)
            await asyncio.sleep(10)
            return await msg.delete()

        # determine coin ID for CoinGecko
        coin_map = {
            "usd": "usd",
            "eur": "eur",
            "gbp": "gbp",
            "inr": "inr",
            "ltc": "litecoin"
        }

        try:
            # get price
            if from_currency == "ltc":
                response = requests.get(f"https://api.coingecko.com/api/v3/simple/price",
                                        params={"ids": "litecoin", "vs_currencies": to_currency})
                rate = response.json()["litecoin"][to_currency]
                converted = amount * rate
            elif to_currency == "ltc":
                response = requests.get(f"https://api.coingecko.com/api/v3/simple/price",
                                        params={"ids": "litecoin", "vs_currencies": from_currency})
                rate = response.json()["litecoin"][from_currency]
                converted = amount / rate
            else:
                # use USD or EUR as a pivot currency
                response = requests.get(f"https://api.coingecko.com/api/v3/exchange_rates")
                rates = response.json()["rates"]

                if from_currency not in rates or to_currency not in rates:
                    raise ValueError("Invalid currency codes.")

                rate = rates[to_currency]["value"] / rates[from_currency]["value"]
                converted = amount * rate

            embed = discord.Embed(
                title=f"{CONFIG['EMOJIS']['refresh']} Currency Conversion",
                description=(
                    f"**{amount:.2f} {from_currency.upper()} ➔ {converted:.2f} {to_currency.upper()}**\n\n"
                    f"__**{CONFIG['EMOJIS']['arrow']} Amount**__\n\n`{amount} {from_currency.upper()}`\n\n"
                    f"__**{CONFIG['EMOJIS']['arrow']} Converted To**__\n\n`{converted:.2f} {to_currency.upper()}`\n\n"
                    f"**Exchange Rate**\n\n`1 {from_currency.upper()} = {rate:.4f} {to_currency.upper()}`"
                ),
                color=discord.Color.green()
            )
            embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1302230820164993115/09a5e360-5f2a-4dd3-b34a-a4a91d74c712.png")
            embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
            embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)

            reply = await ctx.send(embed=embed)
            await asyncio.sleep(60)
            await reply.delete()

        except Exception as e:
            print(f"[Conversion Error] {e}")
            fail = discord.Embed(
                title=f"{CONFIG['EMOJIS']['error']} Conversion Failed",
                description="Failed to fetch conversion rate or invalid values.",
                color=discord.Color.red()
            )
            msg = await ctx.send(embed=fail)
            await asyncio.sleep(10)
            await msg.delete()

    @commands.command()
    async def bal(self, ctx, ltc_address: str = None):
        # Get address from reply if not provided
        if not ltc_address and ctx.message.reference:
            try:
                replied_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
                if replied_msg:
                    ltc_address = replied_msg.content.strip()
            except:
                pass

        if not ltc_address:
            warn = discord.Embed(
                title=f"{CONFIG['EMOJIS']['warning']} Address Missing",
                description="Please provide a valid **Litecoin address** or reply to a message containing it.",
                color=discord.Color.orange()
            )
            msg = await ctx.send(embed=warn)
            await asyncio.sleep(8)
            return await msg.delete()

        try:
            res = requests.get(f"https://api.blockcypher.com/v1/ltc/main/addrs/{ltc_address}/balance")
            res.raise_for_status()
            data = res.json()
            confirmed = data["balance"] / 10**8
            unconfirmed = data["unconfirmed_balance"] / 10**8
            total_received = data["total_received"] / 10**8
            total_sent = data["total_sent"] / 10**8
        except Exception:
            err = discord.Embed(
                title=f"{CONFIG['EMOJIS']['cancel/cross']} Failed to fetch balance",
                description="Could not fetch data from BlockCypher. Please try again.",
                color=discord.Color.red()
            )
            msg = await ctx.send(embed=err)
            await asyncio.sleep(10)
            return await msg.delete()

        try:
            cg = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd")
            usd_price = cg.json()["litecoin"]["usd"]
        except Exception:
            usd_price = 0

        confirmed_usd = confirmed * usd_price
        unconfirmed_usd = unconfirmed * usd_price
        received_usd = total_received * usd_price
        sent_usd = total_sent * usd_price

        embed = discord.Embed(
            title=f"{CONFIG['EMOJIS']['ltc_emoji']} Litecoin Address Balance",
            description=f"Here are the details for address\n`{ltc_address}`:",
            color=discord.Color.green()
        )
        embed.add_field(name="Confirmed Balance (LTC):", value=f"• `{confirmed:.8f} LTC`", inline=False)
        embed.add_field(name="Confirmed Balance (USD):", value=f"• `${confirmed_usd:,.2f} USD`", inline=False)
        embed.add_field(name="Unconfirmed Balance (LTC):", value=f"• `{unconfirmed:.8f} LTC`", inline=False)
        embed.add_field(name="Unconfirmed Balance (USD):", value=f"• `${unconfirmed_usd:,.2f} USD`", inline=False)
        embed.add_field(name="Total Received (USD):", value=f"• `${received_usd:,.2f} USD`", inline=False)
        embed.add_field(name="Total Sent (USD):", value=f"• `${sent_usd:,.2f} USD`", inline=False)
        embed.set_thumbnail(url="https://cdn.discordapp.com/attachments/1261087067849494552/1307709183948488765/3f6e1af5-ec64-4105-8889-c86290a6a1d1.png")
        embed.set_image(url="https://cdn.discordapp.com/attachments/1261087067849494552/1331550683476004925/1.png")
        embed.set_footer(text=f"Requested by {ctx.author} | Data from BlockCypher", icon_url=ctx.author.display_avatar.url)

        # Send the reply BEFORE deleting ctx.message
        reply = await ctx.reply(embed=embed, mention_author=False)

        # Wait before cleanup
        await asyncio.sleep(60)

        try:
            await reply.delete()
        except discord.NotFound:
            pass

        try:
            await ctx.message.delete()
        except discord.NotFound:
            pass

    @commands.command(aliases=["txinfo", "transaction"])
    async def tx(self, ctx, txid: str = None):
        await ctx.message.delete()

        if not txid and ctx.message.reference:
            try:
                replied_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
                if replied_msg:
                    txid = replied_msg.content.strip()
            except:
                pass

        if not txid:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['warning']} Transaction ID Missing"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                    discord.ui.TextDisplay(
                        "Please provide a valid **LTC Transaction ID** or reply to a message containing it."
                    )
                )
        
            view.add_item(container)
            msg = await ctx.send(view=view)
            await asyncio.sleep(8)
            return await msg.delete()

        try:
            # Get transaction data
            async with aiohttp.ClientSession() as session:
                async with session.get(f"https://api.blockcypher.com/v1/ltc/main/txs/{txid}") as response:
                    if response.status != 200:
                        raise Exception("BlockCypher failed")
                    data = await response.json()

            # Get LTC → USD rate
            cg = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=litecoin&vs_currencies=usd")
            usd_price = cg.json()["litecoin"]["usd"]

            total_value = data['total'] / 1e8
            usd_total = total_value * usd_price

            sent_time = data['received']
            dt_obj = datetime.datetime.fromisoformat(sent_time.replace("Z", "+00:00"))
            rel_ts = f"<t:{int(dt_obj.timestamp())}:R>"

            confirmations = data.get("confirmations", 0)
            inputs = data.get("inputs", [])
            outputs = data.get("outputs", [])

            # Format inputs
            input_text = ""
            for i in inputs:
                addr = i['addresses'][0] if i['addresses'] else "`Unknown`"
                value_ltc = i.get('output_value', 0) / 1e8
                value_usd = value_ltc * usd_price
                input_text += f"- **[{addr}](https://live.blockcypher.com/ltc/address/{addr})**\n" \
                              f"> **{value_ltc:.8f} LTC | ${value_usd:,.2f} USD**" 
            if not input_text:
                input_text = "No input data available."

            # Format outputs
            output_text = ""
            for o in outputs:
                addr = o['addresses'][0] if o['addresses'] else "`Unknown`"
                value_ltc = o['value'] / 1e8
                value_usd = value_ltc * usd_price
                output_text += f"- **[{addr}](https://live.blockcypher.com/ltc/address/{addr})**\n" \
                               f"> **{value_ltc:.8f} LTC | ${value_usd:,.2f} USD**"
            if not output_text:
                output_text = "No output data available."

            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['ltc_emoji']} Litecoin Transaction Details\n"
                    "**Here's a detailed overview of the transaction you requested:**"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Total Output Amount**\n"
                    f"`{total_value:.8f} LTC` | `${usd_total:,.2f}`"
                )
            )
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Sent at:** {rel_ts}\n"
                    f"**Confirmations:** **`{confirmations}/6`**"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Inputs ({len(inputs)})**\n{input_text}"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"**Outputs ({len(outputs)})**\n{output_text}"
                )
            )
            container.add_item(discord.ui.Separator())
            container.add_item(
                discord.ui.TextDisplay(
                    f"-# Requested by {ctx.author}"
                )
            )
            view.add_item(container)
            reply = await ctx.send(view=view, delete_after=60)

        except Exception:
            view = discord.ui.LayoutView()
            container = discord.ui.Container(accent_color=None)
            container.add_item(
                discord.ui.TextDisplay(
                    f"## {CONFIG['EMOJIS']['cancel/cross']} Failed to fetch transaction data\n"
                    "Check the TXID or try again later."
                )
            )
            view.add_item(container)
            try:
                reply = await ctx.reply(view=view, mention_author=False)
            except discord.HTTPException:
                reply = await ctx.send(view=view)

            try:
                await ctx.message.delete()
            except discord.NotFound:
                pass


async def setup(bot):
    await bot.add_cog(Crypto(bot))
