# roles-bot

A small Discord bot that lets anyone in the server make and join **game roles**: plain,
mentionable roles with no permissions that people can `@ping` to get a party together.

| Command | Who | What it does |
|---|---|---|
| `/newrole role` | everyone | Creates a mentionable game role in a random colour and gives it to you (1 per minute per person) |
| `/subscribe role` | everyone | Gives you a game role so you get pinged for it (autocompletes) |
| `/unsubscribe role` | everyone | Removes a game role from you |
| `/roles` | everyone | Lists the game roles and which ones you have |
| `/deleterole role` | Manage Roles | Deletes a game role |
| `/adoptrole role` | Manage Roles | Turns an existing role with no permissions into a game role |

**Safety:** the bot keeps a list of the roles it treats as game roles (`data/game_roles.json`)
and never touches any other role. Game roles are created with zero permissions, and if someone
later adds permissions to one, the bot stops handing it out. Its replies never ping anyone.
The admin commands are hidden from people without Manage Roles; you can change who sees them in
**Server Settings > Integrations > roles-bot**.

## 1. Create the bot in Discord

1. Go to <https://discord.com/developers/applications> > **New Application**, name it.
2. **Bot** tab: click **Reset Token** and copy the token (you'll put it in `.env`).
   No privileged intents are needed, so leave those toggles off.
3. Invite it: replace `APP_ID` (from the **General Information** tab) and open:
   `https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot+applications.commands&permissions=268435456`
   (that permission number is **Manage Roles** only).
4. In **Server Settings > Roles**, keep the bot's role **above** any role you want it to manage.
   New game roles are created at the bottom, so they're fine automatically.

## 2. Run it on your PC first (optional, PowerShell)

```powershell
cd C:\Users\sachin\Documents\code\roles-bot
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env    # then open .env and paste your token (and GUILD_ID)
python bot.py
```

Set `GUILD_ID` in `.env` so the commands show up instantly. Stop it with Ctrl+C before starting
it on the server, or both copies will answer commands.

## 3. Deploy to the Oracle Cloud VM (Ubuntu)

The bot only makes outgoing connections, so you don't need to open any ports in Oracle's
security list. Below, `C:\path\to\ssh-key.key` is the private key you downloaded when you
created the VM, and `VM_IP` is its public IP.

**From PowerShell on your PC**, package the committed code and copy it plus your `.env` up:

```powershell
cd C:\Users\sachin\Documents\code\roles-bot
git archive --format=tar.gz -o roles-bot.tar.gz HEAD
scp -i C:\path\to\ssh-key.key roles-bot.tar.gz .env ubuntu@VM_IP:~
ssh -i C:\path\to\ssh-key.key ubuntu@VM_IP
```

**Now on the VM** (first time only):

```bash
sudo apt update && sudo apt install -y python3-venv
mkdir -p ~/roles-bot/data && tar -xzf ~/roles-bot.tar.gz -C ~/roles-bot
mv ~/.env ~/roles-bot/.env && chmod 600 ~/roles-bot/.env
cd ~/roles-bot
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo cp roles-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now roles-bot
systemctl status roles-bot        # should say "active (running)"
```

Useful commands on the VM:

```bash
journalctl -u roles-bot -f        # live logs (Ctrl+C to stop watching)
sudo systemctl restart roles-bot
```

### Updating later

Commit your changes, then from PowerShell:

```powershell
git archive --format=tar.gz -o roles-bot.tar.gz HEAD
scp -i C:\path\to\ssh-key.key roles-bot.tar.gz ubuntu@VM_IP:~
ssh -i C:\path\to\ssh-key.key ubuntu@VM_IP "tar -xzf ~/roles-bot.tar.gz -C ~/roles-bot && ~/roles-bot/.venv/bin/pip install -q -r ~/roles-bot/requirements.txt && sudo systemctl restart roles-bot"
```

This leaves `.env` and `data/` on the VM alone. If you ever change `roles-bot.service`, copy it
to `/etc/systemd/system/` again and run `sudo systemctl daemon-reload` before restarting.

If your VM's user isn't `ubuntu` (for example an Oracle Linux image uses `opc`), change `User=`
and the paths in `roles-bot.service` to match.

For day-to-day commands (deploying changes, logs, token rotation, backups), see [CHEATSHEET.md](CHEATSHEET.md).
