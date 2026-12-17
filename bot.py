"""Game roles bot.

Lets anyone in the server create, join, leave and list "game roles": plain,
mentionable roles with no permissions that people can @ping to arrange games.

Safety rules the bot follows:
  * It only ever touches roles it has recorded as game roles (data/game_roles.json).
    Every other role in the server is ignored, even if someone types its name.
  * Game roles are created with zero permissions, and the bot refuses to hand out
    a tracked role if anyone has since given it permissions.
  * Replies never ping anyone.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")  # optional: makes slash commands show up instantly in one server
MAX_GAME_ROLES = int(os.getenv("MAX_GAME_ROLES", "75"))
NAME_MAX_LEN = 32
GAME_ROLE_COLOR = discord.Color.from_str(os.getenv("GAME_ROLE_COLOR", "#5865F2"))

DATA_FILE = Path(__file__).with_name("data") / "game_roles.json"

log = logging.getLogger("roles-bot")


# --------------------------------------------------------------------------- storage

class GameRoleStore:
    """Remembers which role IDs are game roles, per server. Small JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, list[int]] = {}
        if path.exists():
            self._data = json.loads(path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        tmp.replace(self.path)  # atomic, so a crash can't leave a half-written file

    def ids(self, guild_id: int) -> set[int]:
        return set(self._data.get(str(guild_id), []))

    def add(self, guild_id: int, role_id: int) -> None:
        ids = self.ids(guild_id)
        ids.add(role_id)
        self._data[str(guild_id)] = sorted(ids)
        self._save()

    def remove(self, guild_id: int, role_id: int) -> None:
        ids = self.ids(guild_id)
        if role_id in ids:
            ids.discard(role_id)
            self._data[str(guild_id)] = sorted(ids)
            self._save()


store = GameRoleStore(DATA_FILE)


def game_roles(guild: discord.Guild) -> list[discord.Role]:
    """Tracked game roles that still exist, sorted by name."""
    roles = [r for rid in store.ids(guild.id) if (r := guild.get_role(rid)) is not None]
    return sorted(roles, key=lambda r: r.name.lower())


def find_game_role(guild: discord.Guild, name: str) -> discord.Role | None:
    """Look up a game role by name (case-insensitive) or by the ID autocomplete sends.
    Only ever returns roles in the store."""
    name = name.strip()
    for role in game_roles(guild):
        if str(role.id) == name or role.name.lower() == name.lower():
            return role
    return None


def is_safe(role: discord.Role) -> bool:
    """A game role must have no permissions and must not be special in any way."""
    return (
        role.permissions.value == 0
        and not role.is_default()
        and not role.managed
        and not role.is_premium_subscriber()
    )


def clean_name(raw: str) -> str | None:
    name = re.sub(r"\s+", " ", raw).strip()
    name = name.replace("@", "")  # avoid names like "@everyone"
    if not name or len(name) > NAME_MAX_LEN:
        return None
    if name.lower() in {"everyone", "here"}:
        return None
    return name


# --------------------------------------------------------------------------- bot

class RolesBot(discord.Client):
    def __init__(self) -> None:
        # Default intents are enough; no privileged intents needed.
        super().__init__(
            intents=discord.Intents.default(),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Synced %d commands to guild %s", len(synced), GUILD_ID)
        else:
            synced = await self.tree.sync()
            log.info("Synced %d global commands (can take a while to appear)", len(synced))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (id %s)", self.user, self.user.id if self.user else "?")

    async def on_guild_role_delete(self, role: discord.Role) -> None:
        # Someone deleted a game role by hand: forget it.
        store.remove(role.guild.id, role.id)


bot = RolesBot()


async def game_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    if interaction.guild is None:
        return []
    current = current.lower()
    return [
        app_commands.Choice(name=r.name, value=str(r.id))
        for r in game_roles(interaction.guild)
        if current in r.name.lower()
    ][:25]


async def reply(interaction: discord.Interaction, text: str, *, public: bool = False) -> None:
    await interaction.response.send_message(text, ephemeral=not public)


# --------------------------------------------------------------------------- commands

@bot.tree.command(name="newgame", description="Create a pingable role for a game (you join it automatically)")
@app_commands.describe(name="Name of the game, e.g. Valorant")
@app_commands.guild_only()
@app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
async def newgame(interaction: discord.Interaction, name: str) -> None:
    guild = interaction.guild
    assert guild is not None and isinstance(interaction.user, discord.Member)

    clean = clean_name(name)
    if clean is None:
        return await reply(interaction, f"Pick a name between 1 and {NAME_MAX_LEN} characters (and not everyone/here).")

    # Refuse if ANY role (game or not) already has this name, so pings are never ambiguous.
    if any(r.name.lower() == clean.lower() for r in guild.roles):
        existing = find_game_role(guild, clean)
        if existing:
            return await reply(interaction, f"{existing.mention} already exists. Use `/join` to get it.")
        return await reply(interaction, f"There's already a server role called **{clean}**. Try a different name.")

    if len(game_roles(guild)) >= MAX_GAME_ROLES:
        return await reply(interaction, f"There are already {MAX_GAME_ROLES} game roles. Ask an admin to clean some up.")

    role = await guild.create_role(
        name=clean,
        permissions=discord.Permissions.none(),
        colour=GAME_ROLE_COLOR,
        mentionable=True,
        hoist=False,
        reason=f"Game role created via /newgame by {interaction.user} ({interaction.user.id})",
    )
    store.add(guild.id, role.id)
    await interaction.user.add_roles(role, reason="Created this game role")
    await reply(interaction, f"Created {role.mention} and added you to it. Others can `/join` it now.", public=True)


@bot.tree.command(name="join", description="Join a game role so you get pinged for it")
@app_commands.describe(game="The game to join")
@app_commands.autocomplete(game=game_autocomplete)
@app_commands.guild_only()
async def join(interaction: discord.Interaction, game: str) -> None:
    guild = interaction.guild
    assert guild is not None and isinstance(interaction.user, discord.Member)

    role = find_game_role(guild, game)
    if role is None:
        return await reply(interaction, "That isn't a game role. See `/games` for the list, or make one with `/newgame`.")
    if not is_safe(role):
        return await reply(interaction, f"{role.mention} has permissions now, so I won't hand it out. Ask an admin.")
    if role in interaction.user.roles:
        return await reply(interaction, f"You already have {role.mention}.")

    await interaction.user.add_roles(role, reason="/join")
    await reply(interaction, f"You joined {role.mention}.")


@bot.tree.command(name="leave", description="Leave a game role")
@app_commands.describe(game="The game to leave")
@app_commands.autocomplete(game=game_autocomplete)
@app_commands.guild_only()
async def leave(interaction: discord.Interaction, game: str) -> None:
    guild = interaction.guild
    assert guild is not None and isinstance(interaction.user, discord.Member)

    role = find_game_role(guild, game)
    if role is None:
        return await reply(interaction, "That isn't a game role.")
    if role not in interaction.user.roles:
        return await reply(interaction, f"You don't have {role.mention}.")

    await interaction.user.remove_roles(role, reason="/leave")
    await reply(interaction, f"You left {role.mention}.")


@bot.tree.command(name="games", description="List all game roles")
@app_commands.guild_only()
async def games(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    assert guild is not None and isinstance(interaction.user, discord.Member)

    roles = game_roles(guild)
    if not roles:
        return await reply(interaction, "No game roles yet. Make one with `/newgame`.")
    mine = set(interaction.user.roles)
    lines = [f"{'✅' if r in mine else '▫️'} {r.mention}" for r in roles]
    await reply(interaction, "**Game roles** (✅ = you have it)\n" + "\n".join(lines))


# ---- admin-only (hidden from people without Manage Roles; adjustable in Server Settings > Integrations)

@bot.tree.command(name="deletegame", description="(Admin) Delete a game role")
@app_commands.describe(game="The game role to delete")
@app_commands.autocomplete(game=game_autocomplete)
@app_commands.guild_only()
@app_commands.default_permissions(manage_roles=True)
async def deletegame(interaction: discord.Interaction, game: str) -> None:
    guild = interaction.guild
    assert guild is not None

    role = find_game_role(guild, game)
    if role is None:
        return await reply(interaction, "That isn't a game role, so I won't delete it.")
    name = role.name
    await role.delete(reason=f"/deletegame by {interaction.user} ({interaction.user.id})")
    store.remove(guild.id, role.id)
    await reply(interaction, f"Deleted the **{name}** game role.", public=True)


@bot.tree.command(name="adoptgame", description="(Admin) Turn an existing permission-less role into a game role")
@app_commands.describe(role="An existing role with no permissions")
@app_commands.guild_only()
@app_commands.default_permissions(manage_roles=True)
async def adoptgame(interaction: discord.Interaction, role: discord.Role) -> None:
    guild = interaction.guild
    assert guild is not None

    if not is_safe(role):
        return await reply(interaction, f"{role.mention} has permissions or is a special role, so it can't be a game role.")
    if guild.me.top_role <= role:
        return await reply(interaction, f"{role.mention} is above my role. Drag my role higher in Server Settings > Roles first.")
    if not role.mentionable:
        await role.edit(mentionable=True, reason=f"/adoptgame by {interaction.user}")
    store.add(guild.id, role.id)
    await reply(interaction, f"{role.mention} is now a game role.", public=True)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    if isinstance(error, app_commands.CommandOnCooldown):
        msg = f"Slow down! Try again in {error.retry_after:.0f}s."
    elif isinstance(error, app_commands.CommandInvokeError) and isinstance(error.original, discord.Forbidden):
        msg = "I don't have permission to do that. Make sure I have **Manage Roles** and my role is above the game roles."
    else:
        log.exception("Command failed", exc_info=error)
        msg = "Something went wrong. Try again in a bit."
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


def main() -> None:
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN is missing. Copy .env.example to .env and fill it in.")
    bot.run(TOKEN, root_logger=True)


if __name__ == "__main__":
    main()
