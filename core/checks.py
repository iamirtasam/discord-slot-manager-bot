"""Permission check decorators."""

import discord
from discord.ext import commands

from core.config import CONFIG


def has_role(role_id):
    def predicate(ctx):
        return discord.utils.get(ctx.author.roles, id=role_id) or ctx.author.guild_permissions.administrator
    return commands.check(predicate)


def has_admin_or_role(role_id_key):
    async def predicate(ctx):
        if ctx.author.guild_permissions.administrator:
            return True

        role_id = CONFIG.get(role_id_key)
        if role_id:
            role = ctx.guild.get_role(role_id)
            if role and role in ctx.author.roles:
                return True

        raise commands.MissingPermissions(["administrator or specific role"])
    return commands.check(predicate)
