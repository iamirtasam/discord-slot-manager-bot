"""Persistent views and modals (recovery, emoji, LTC copy)."""

import uuid

import discord
from discord.ui import View, Button, Modal, TextInput

from core.config import CONFIG, ADMIN_LOG_CHANNEL
from core.storage import SLOTS_FILE, load_json, save_json
from core.embeds import slot_info_embed, timestamp_embed


class RecoveryModal(discord.ui.Modal, title="🔐 Tier Recovery • Slot Key"):
    recovery_key = discord.ui.TextInput(
        label="Private Slot Key",
        placeholder="Enter your unique slot recovery key here",
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        entered_key = self.recovery_key.value.strip()
        slots = load_json(SLOTS_FILE)

        matched_uid = None
        for uid, slot in slots.items():
            if slot.get("recovery_key") == entered_key:
                matched_uid = uid
                break

        if not matched_uid:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['cross']} Invalid or expired recovery key.", ephemeral=True)

        old_user = interaction.guild.get_member(int(matched_uid))
        new_user = interaction.user

        if str(new_user.id) in slots:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['warning']} You already own a slot.", ephemeral=True)

        channel = interaction.client.get_channel(slots[matched_uid]["channel_id"])
        if not channel:
            return await interaction.response.send_message(f"{CONFIG['EMOJIS']['warning']} Slot channel not found.", ephemeral=True)

        await channel.set_permissions(old_user, overwrite=None)
        await channel.set_permissions(new_user, read_messages=True, send_messages=True, mention_everyone=True,
                                      embed_links=True, attach_files=True, use_external_emojis=True)

        try:
            old_msg = await channel.fetch_message(slots[matched_uid].get("welcome_msg_id"))
            await old_msg.delete()
        except:
            pass

        new_welcome = await channel.send(view=slot_info_embed(slots[matched_uid], new_user, channel))

        # Transfer all roles (excluding @everyone and managed roles)
        guild = interaction.guild
        old_member = guild.get_member(int(matched_uid))
        new_member = interaction.user

        if old_member:
            transferable_roles = [
                role for role in old_member.roles
                if role != guild.default_role and not role.managed
            ]

            if transferable_roles:
                try:
                    await new_member.add_roles(*transferable_roles, reason="Slot recovery - role transfer")
                    await old_member.remove_roles(*transferable_roles, reason="Slot recovery - role cleanup")
                except Exception as e:
                    print(f"[Recovery Role Transfer Error]: {e}")

        

        # Assign role
        plan = slots[matched_uid]["plan"]
        if plan == "standard":
            role = interaction.guild.get_role(CONFIG["STANDARD_ROLE_ID"])
        elif plan == "elite":
            role = interaction.guild.get_role(CONFIG["ELITE_ROLE_ID"])
        else:
            role = None
        if role:
            try:
                await new_user.add_roles(role)
            except:
                pass
        access_role = interaction.guild.get_role(CONFIG["ACCESS_ROLE_ID"])
        if access_role:
            try:
                await new_user.add_roles(access_role)
            except:
                pass

        # Rotate new key
        new_key = str(uuid.uuid4()).split("-")[0].upper()

        slots[str(new_user.id)] = slots.pop(matched_uid)
        slots[str(new_user.id)]["welcome_msg_id"] = new_welcome.id
        slots[str(new_user.id)]["recovery_key"] = new_key
        save_json(SLOTS_FILE, slots)

        await interaction.response.send_message(f"{CONFIG['EMOJIS']['tick_animated']} Slot successfully recovered!", ephemeral=True)
        await new_user.send(f"{CONFIG['EMOJIS']['tick_animated']} Your new recovery key: **||`{new_key}`||\nPlease save this securely.")

        log = interaction.client.get_channel(ADMIN_LOG_CHANNEL)
        if log:
            await log.send(view=timestamp_embed(
                "🔐 Slot Recovered",
                f"{new_user.mention} recovered slot from `{entered_key}`."
            ))


class RecoveryView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Recover Slot", style=discord.ButtonStyle.success, custom_id="recover_slot_btn")
    async def recover_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RecoveryModal())


class EmojiModal(Modal, title="Set Slot Emoji"):
    def __init__(self, user, slot_channel):
        super().__init__()
        self.user = user
        self.slot_channel = slot_channel
        self.emoji_input = TextInput(
            label="Enter Emoji",
            placeholder="e.g. 🔥, 💎",
            max_length=3,
            required=True
        )
        self.add_item(self.emoji_input)

    async def on_submit(self, interaction):
        if interaction.user.id != self.user.id:
            return await interaction.response.send_message("You're not allowed to do this.", ephemeral=True)

        emoji = self.emoji_input.value.strip()
        old_name = self.slot_channel.name

        if "┃" in old_name:
            base_name = old_name.split("┃", 1)[-1]
        else:
            base_name = old_name

        new_name = f"{emoji}┃{base_name}"
        try:
            await self.slot_channel.edit(name=new_name)
            await interaction.response.send_message(f"Slot name updated", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Failed to rename channel: {e}", ephemeral=True)


class CustomEmojiView(View):
    def __init__(self, user, slot_channel):
        super().__init__(timeout=120)
        self.user = user
        self.slot_channel = slot_channel

    @discord.ui.button(label="Set Emoji", style=discord.ButtonStyle.success)
    async def set_emoji_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user.id:
            return await interaction.response.send_message("This button wasn't meant for you.", ephemeral=True)
        await interaction.response.send_modal(EmojiModal(self.user, self.slot_channel))


class CopyLTCAddressButton(discord.ui.View):
    def __init__(self, emoji):
        super().__init__(timeout=None)
        self.emoji = emoji

    @discord.ui.button(label="Copy Address", style=discord.ButtonStyle.secondary, custom_id="copy_ltc_address")
    async def copy_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            content="LTKR7LbKcLG7vkSWf9g7cf9LdfTMfYRXkL",
            ephemeral=True
        )
