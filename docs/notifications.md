# Alerts

OrangeNAS can send a message by Telegram or email when something goes wrong. This is off until you
turn it on.

The messages contain the name of your NAS, folder paths and the names of your backups. They pass
through Telegram or your mail provider.

## 1. Store the password or token

Passwords go in their own file, which only root can open. OrangeNAS refuses the file if other users
can read it.

```bash
sudo install -m 600 /dev/null /etc/orangenas/secrets.toml
sudo nano /etc/orangenas/secrets.toml
```

### Telegram

1. In Telegram, open a chat with [@BotFather](https://t.me/BotFather), send `/newbot`, and copy the
   token it gives you.
2. Open a chat with your new bot and send it any message. A bot cannot write to you first.
3. Find the number of your chat. Enter your token when asked; it is not shown or saved:

   ```bash
   read -rsp "Token: " token; echo
   curl --silent "https://api.telegram.org/bot$token/getUpdates" | grep -o '"chat":{"id":-\?[0-9]*'
   ```

4. Add both to `secrets.toml`:

   ```toml
   [telegram]
   bot_token = "YOUR-TOKEN"
   chat_id = "YOUR-CHAT-NUMBER"
   ```

### Email

```toml
[email]
host = "smtp.example.org"
port = 587
security = "starttls"
username = "nas@example.org"
password = "YOUR-PASSWORD"
sender = "nas@example.org"
recipient = "you@example.org"
```

Your mail provider lists the right values for `host`, `port` and `security`. Use `"starttls"` with
port 587 or `"tls"` with port 465. Connections without encryption are not supported. Many providers
need a separate app password for this.

## 2. Turn it on

In `/etc/orangenas/config.toml`:

```toml
[notifications]
telegram = true
email = false
```

Send yourself a test message, and then start the regular check:

```bash
sudo orangenas notify
sudo systemctl enable --now orangenas-monitor.timer
```

## What you receive

The check runs every 15 minutes. You get a message when:

- a problem appears that `orangenas health` would show, or a warning becomes critical
- a problem is still there after `cooldown_hours`
- a problem is solved
- a backup fails
- the NAS has restarted

A problem that keeps coming and going is announced once per `cooldown_hours`, not every time.

If a message cannot be delivered, the next check tries again. If the NAS has no power or no
internet connection, it cannot send anything, so silence does not always mean that all is well.

| Setting in `[notifications]` | Default | Meaning |
|---|---|---|
| `minimum_level` | `"warning"` | Use `"critical"` to hear only about urgent problems |
| `cooldown_hours` | `12` | How long to wait before repeating an unsolved problem |
| `backup_success` | `false` | Also send a message when a backup succeeds |
| `restart` | `true` | Send a message when the NAS has restarted |

The limits themselves, such as the highest temperature, are in the `[thresholds]` section.

## If nothing arrives

Run `sudo orangenas notify` and read its answer.

| Message | What to do |
|---|---|
| `alerts are turned off` | Set `telegram` or `email` to `true`. |
| `other users can open ...` | Run the `chmod` command that it shows. |
| `Telegram refused the message (400)` | Check `chat_id`, and send your bot a message first. |
| `Telegram refused the message (401)` or `(404)` | Check `bot_token`. |
| `Telegram could not be reached` | Check the internet connection of the NAS. Some networks and countries block Telegram; use email there. |
| `the mail server refused the user name or password` | Check both. You may need an app password. |

If the test works, see what the regular check does:

```bash
sudo journalctl --unit orangenas-monitor --lines 20
```

If a token was ever published, ask @BotFather to replace it with `/revoke`. If it was a mail
password, change it.
