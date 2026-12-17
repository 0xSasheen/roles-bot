# roles-bot cheat sheet

The bot runs on the Oracle VM as the systemd service **`roles-bot`**, from **`~/roles-bot`**
(`/home/ubuntu/roles-bot`). Your copy of the code is `C:\Users\sachin\Documents\code\roles-bot`,
and it's pushed to <https://github.com/0xSasheen/roles-bot>.

Replace `KEY` with the path to your SSH private key and `VM_IP` with the VM's public IP.
Tip: set them once per PowerShell window, then paste the commands below as they are:

```powershell
$KEY = "C:\path\to\ssh-key.key"
$VM  = "ubuntu@VM_IP"
```

## Connect

```powershell
ssh -i $KEY $VM          # opens a shell on the VM; type `exit` to leave
```

## Check on the bot (on the VM)

```bash
systemctl status roles-bot           # is it running? (q to quit)
journalctl -u roles-bot -f           # live logs (Ctrl+C to stop watching)
journalctl -u roles-bot -n 100       # last 100 log lines
journalctl -u roles-bot --since "1 hour ago"
sudo systemctl restart roles-bot     # restart
sudo systemctl stop roles-bot        # stop  (start: sudo systemctl start roles-bot)
```

You can also run any of these from your PC without logging in first:
`ssh -i $KEY $VM "systemctl status roles-bot --no-pager"`

## Make a change and deploy it

1. Edit the code in `C:\Users\sachin\Documents\code\roles-bot`.
2. Optional: test on your PC. Stop the VM bot first, or both copies will answer commands.
   ```powershell
   ssh -i $KEY $VM "sudo systemctl stop roles-bot"
   .\.venv\Scripts\Activate.ps1; python bot.py      # Ctrl+C when done
   ```
3. Commit and push:
   ```powershell
   git add -A
   git commit -m "Describe the change"
   git push
   ```
4. Deploy. This sends the committed code, installs any new requirements and restarts the bot.
   It leaves `.env` and `data/` on the VM alone.
   ```powershell
   git archive --format=tar.gz -o roles-bot.tar.gz HEAD
   scp -i $KEY roles-bot.tar.gz "${VM}:~"
   ssh -i $KEY $VM "tar -xzf ~/roles-bot.tar.gz -C ~/roles-bot && ~/roles-bot/.venv/bin/pip install -q -r ~/roles-bot/requirements.txt && sudo systemctl restart roles-bot"
   ```
5. Check the logs (`journalctl -u roles-bot -n 30`) to see that it logged in and synced commands.

If you changed `roles-bot.service`, also run on the VM:
`sudo cp ~/roles-bot/roles-bot.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl restart roles-bot`

**Undo a bad deploy:** `git revert HEAD`, push, then run step 4 again.

## Settings (.env) and the bot token

The token only lives in `~/roles-bot/.env` on the VM, and in `.env` on your PC if you test locally.
It's never in git.

```bash
nano ~/roles-bot/.env              # edit (Ctrl+O, Enter to save; Ctrl+X to exit)
sudo systemctl restart roles-bot   # needed after any .env change
```

**Rotate the token** if it leaks, or just to be safe:
1. Go to <https://discord.com/developers/applications>, pick your app, open the **Bot** tab and click **Reset Token**. The old token stops working right away.
2. Put the new token in `DISCORD_TOKEN=` in `~/roles-bot/.env` on the VM, then restart the bot.
3. Update your local `.env` too if you use it.

## Back up the role list

`data/game_roles.json` is the bot's only memory: which roles are game roles.
The roles themselves live in Discord. If this file is lost, the roles stay but the bot forgets them,
and you'd have to `/adoptrole` each one again.

```powershell
mkdir C:\Users\sachin\Documents\roles-bot-backups -Force
scp -i $KEY "${VM}:~/roles-bot/data/game_roles.json" "C:\Users\sachin\Documents\roles-bot-backups\game_roles-$(Get-Date -Format yyyy-MM-dd).json"
```

To restore a backup, stop the bot, copy the file back with
`scp -i $KEY <backup.json> "${VM}:~/roles-bot/data/game_roles.json"`, and start the bot again.
Keep backups outside the repo, since the repo is public.

## Long-term notes

**OS updates.** Ubuntu installs security updates automatically. Every month or so, run this on the VM:
```bash
sudo apt update && sudo apt upgrade -y
[ -f /var/run/reboot-required ] && sudo reboot
```
The bot starts by itself after a reboot because the service is enabled. Wait a minute, then SSH back in and check `systemctl status roles-bot`.
If you ever do a big Ubuntu version upgrade, recreate the venv afterwards:
`cd ~/roles-bot && rm -rf .venv && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`

**Oracle idle reclaim.** Oracle may reclaim Always Free VMs it considers idle. That means that over 7 days,
the 95th-percentile CPU, network and (on Ampere A1 shapes) memory use are all below 20%. A small Discord bot
can look idle by that rule.
- Watch the email address on your Oracle account, since notices about your instances go there.
- If the VM gets stopped, start it again in **Compute > Instances**. The bot comes back on its own.
- The public IP stays the same across a stop and start. It only changes if the VM is terminated.
- Keep the `game_roles.json` backup current. If the VM is ever lost, you can rebuild it in about 10 minutes with the README steps.
- Stay on the free tier: don't upgrade to Pay As You Go, and don't create anything outside the Always Free shapes and limits.

**discord.py updates.** Check for a new version occasionally (`pip index versions discord.py` on your PC)
or when the bot starts acting strangely after Discord changes something.
1. Bump the version in `requirements.txt`.
2. Locally, run `pip install -r requirements.txt` and test.
3. Commit, push and deploy. The deploy step installs the new version on the VM.

Read the [changelog](https://discordpy.readthedocs.io/en/stable/whats_new.html) before a major version jump.

**Discord role order.** The bot can only manage roles below its own role, under **Server Settings > Roles**.
New game roles are created at the bottom, so they're fine. If you drag a game role above the bot's role,
or want to `/adoptrole` a role that's higher, move the bot's role up first.
Never give the bot's role Administrator. **Manage Roles** is all it needs.

**Commands not showing up?** They sync when the bot starts. With `GUILD_ID` set in `.env`, they appear instantly
in your server. Without it, they can take up to an hour. Restarting Discord (Ctrl+R) also helps.
