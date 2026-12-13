# Car Deal Watcher

Watches pre-filtered search URLs on **mobile.de**, **autoscout24.ch** and **kleinanzeigen.de**, rates every candidate from 0 to 100, and sends Telegram messages and/or a Gmail digest for good new deals and price drops.

- Browser: attaches to **your already-running Google Chrome** over the DevTools protocol (via [patchright](https://github.com/Kaliiiiiiiiii-Vinyzu/patchright-python), a drop-in Playwright replacement), so the sites see your real cookies, history and fingerprint. The watcher opens its own background tabs and closes only those. Your Chrome window stays open.
- Storage: SQLite (`seen_listings.db`).
- Config: `config.json` (search URLs, CHF→EUR rate, limits, scoring) plus `.env` (secrets).

## 1. Setup

### macOS

```bash
cd ~/Desktop/car-deal-watcher
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

### Windows (PowerShell)

```powershell
cd $HOME\Desktop\car-deal-watcher
py -3 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
```

Google Chrome must be installed. No separate browser download is needed.

## 2. Secrets (`.env`)

| Variable | Required | Purpose |
|---|---|---|
| `SMTP_USER` | for email | Gmail address that sends the digest |
| `SMTP_APP_PASSWORD` | for email | 16-character Gmail App Password (see below) |
| `NOTIFY_EMAIL` | no | Recipient, defaults to `jovantancevski60@gmail.com` |
| `TELEGRAM_BOT_TOKEN` | for Telegram | Token from @BotFather |
| `TELEGRAM_CHAT_ID` | for Telegram | Your chat id |

Each channel is optional. A channel without credentials is skipped.

### Gmail App Password

1. Turn on 2-Step Verification for the sending Google account: <https://myaccount.google.com/security>.
2. Open <https://myaccount.google.com/apppasswords>.
3. Enter a name such as `car-deal-watcher` and click **Create**.
4. Copy the 16-character password into `SMTP_APP_PASSWORD`. Spaces are fine, they are removed automatically.

### Telegram

1. Message @BotFather, run `/newbot`, and copy the token.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `message.chat.id`.

## 3. Connect to your Chrome (2 steps)

### Step 1: Enable remote debugging in your normal Chrome

**macOS and Windows (recommended):**

1. Open your regular Google Chrome.
2. Go to `chrome://inspect/#remote-debugging` and turn remote debugging **on**.

Chrome then writes its debugging port to a `DevToolsActivePort` file, and the watcher finds it automatically:

| OS | File |
|---|---|
| macOS | `~/Library/Application Support/Google/Chrome/DevToolsActivePort` |
| Windows | `%LOCALAPPDATA%\Google\Chrome\User Data\DevToolsActivePort` |

**Alternative: start Chrome with a fixed port.** Quit Chrome completely first.

```bash
open -a "Google Chrome" --args --remote-debugging-port=9222
```

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
```

Recent Chrome versions ignore `--remote-debugging-port` on the default profile. If `http://127.0.0.1:9222/json/version` doesn't respond, use the `chrome://inspect` toggle instead.

### Step 2: Run the watcher

```bash
.venv/bin/python main.py --dry-run
```

```powershell
.\.venv\Scripts\python main.py --dry-run
```

New tabs open in your Chrome, load the search and detail pages, and close again. If Chrome isn't running or remote debugging is off, the run stops with exit code 2 and prints these steps.

If mobile.de or autoscout24.ch shows a human check ("Press & hold", "Nur einen Moment…"), the watcher waits up to `challenge_wait_seconds` (default 25), so you can complete it in that tab. You can also open the site once yourself in Chrome beforehand. Your real session cookies are then reused.

**Security note:** while remote debugging is on, any program running on your computer can control your Chrome, including logged-in sessions. Turn it off when you don't need the watcher.

## 4. Running

```bash
.venv/bin/python main.py --dry-run
.venv/bin/python main.py
.venv/bin/python main.py --profile vw_passat_b8 --source autoscout24_ch --dry-run
.venv/bin/python main.py -v
.venv/bin/python main.py --daemon
```

`--dry-run` prints every listing that would alert, with score and reasons. It doesn't write to SQLite or send anything.

## 5. How listings are rated

1. Each search URL is opened in Chrome with a random 4–8 s gap between requests.
2. Hard filters run first: `max_price` (native currency, or converted with `chf_to_eur`), `max_mileage_km`, `min_year`.
3. **Every unseen listing that passes the hard filters gets a detail-page check.** Sellers often write 4Motion, Alltrack, Virtual Cockpit or Active Info Display only in the description or equipment list, so the title alone isn't enough.
4. The scoring groups in `config.json` are applied to title, specs, description and equipment:

| Profile | Group | Points |
|---|---|---|
| Audi A4 | Digital cockpit | +30 |
| Audi A4 | S line / sport | +25 |
| Audi A4 | Extras | +10 each, max +45 |
| VW Passat | AWD / Alltrack | +35 |
| VW Passat | Digital cockpit (bonus, not required) | +30 |
| VW Passat | Extras | +10 each, max +30 |
| Both | Heavy red flag (Motorschaden, Getriebeschaden, nur für Export, Bastlerfahrzeug) | −50 |
| Both | Accident disclosed (Unfall, Unfallwagen, beschädigt) — adds a ⚠️ "Unfall / Damage noted" tag | −15 |

   The score is clamped to 0–100. Both penalties ignore negated mentions, so "kein Unfall", "Unfall: nein", "unfallfrei" and "Unbeschädigtes Fahrzeug" don’t count. A minor accident disclosure only costs 15 points, so well-specced cars can still alert, with the warning shown in Telegram and email.
5. A listing alerts when its score is at least `min_score` (default **55**) and it meets every `required` rule. The Passat profile requires AWD/Alltrack (checked on the full detail text). A digital cluster adds +30 but is not required.
6. Score, reasons and tags are stored in SQLite. A previously alerted listing alerts again only when its price drops by at least `price_drop_min_eur` (€500).

To tune results, edit the keywords, points, `max_points`, `min_score` or `rules[].required` in `config.json`.

## 6. Scheduling

### Recommended: daemon mode (Chrome asks only once)

Chrome asks **"Allow remote debugging?"** every time a program connects. Daemon mode connects **once** at startup, keeps that connection open, and crawls every `interval_minutes` (`120` in `config.json`). It pauses during `quiet_hours` (23:00–07:00 by default):

```bash
.venv/bin/python main.py --daemon
```

```powershell
.\.venv\Scripts\python main.py --daemon
```

- Click **Allow** once when Chrome asks. Later crawls reuse the same connection, so Chrome doesn't ask again.
- Crawls run in one minimized background window, which is kept between crawls.
- Press Ctrl+C to stop. The current step finishes first.
- If Chrome is closed or remote debugging is turned off, the daemon retries every 60 s and reconnects. That reconnect counts as a new connection, so Chrome asks again.
- `--daemon --dry-run` prints matches each interval without saving or alerting.

To keep the daemon running in a terminal you can close: `nohup .venv/bin/python main.py --daemon >> watcher.log 2>&1 &` (macOS), or `Start-Process -WindowStyle Hidden` (Windows). ### Start automatically at login (macOS)

```bash
./scripts/install_launch_agent.sh
./scripts/install_launch_agent.sh --now
./scripts/uninstall_launch_agent.sh
```

The first command installs the agent so it starts at your next login. `--now` also starts it immediately. The agent restarts the daemon if it crashes. Logs go to `~/Library/Logs/car-deal-watcher.log`. Stop any daemon running in a terminal before using `--now`, so you don't run two at once. If the log shows "Operation not permitted", either move the project out of `~/Desktop` or give `.venv/bin/python` Full Disk Access.

On Windows, register `main.py --daemon` with Task Scheduler (see below) using `New-ScheduledTaskTrigger -AtLogOn`.

### One-shot runs

Use the setups below only if you don't use `--daemon`. Each scheduled run connects again, so Chrome asks again every time. Chrome must be open with remote debugging on; otherwise the run exits with code 2 and does nothing.

### macOS: launchd (recommended)

Create `~/Library/LaunchAgents/com.cardealwatcher.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.cardealwatcher</string>
  <key>WorkingDirectory</key><string>/Users/YOU/Desktop/car-deal-watcher</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/Desktop/car-deal-watcher/.venv/bin/python</string>
    <string>main.py</string>
  </array>
  <key>StartInterval</key><integer>1800</integer>
  <key>StandardOutPath</key><string>/Users/YOU/Desktop/car-deal-watcher/watcher.log</string>
  <key>StandardErrorPath</key><string>/Users/YOU/Desktop/car-deal-watcher/watcher.log</string>
</dict>
</plist>
```

```bash
launchctl load ~/Library/LaunchAgents/com.cardealwatcher.plist
launchctl start com.cardealwatcher
launchctl unload ~/Library/LaunchAgents/com.cardealwatcher.plist
```

macOS privacy protection (TCC) blocks background jobs from reading `~/Desktop`. Either move the project to a folder such as `~/car-deal-watcher`, or give the venv's Python **Full Disk Access** in System Settings → Privacy & Security.

### macOS: cron (alternative)

```cron
*/30 * * * * cd /Users/YOU/car-deal-watcher && .venv/bin/python main.py >> watcher.log 2>&1
```

### Windows: Task Scheduler (PowerShell)

Run this in PowerShell from the project folder:

```powershell
$dir = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute "$dir\.venv\Scripts\python.exe" -Argument "main.py" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 30)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "CarDealWatcher" -Action $action -Trigger $trigger -Settings $settings
```

```powershell
Start-ScheduledTask -TaskName "CarDealWatcher"
Unregister-ScheduledTask -TaskName "CarDealWatcher" -Confirm:$false
```

A task registered this way runs only while you are logged in, so it can reach your open Chrome. To keep a log file, use `-Execute "powershell.exe"` with `-Argument "-NoProfile -Command `"& '$dir\.venv\Scripts\python.exe' main.py *>> '$dir\watcher.log'`""`.

## 7. Config reference

| Key | Meaning |
|---|---|
| `chf_to_eur` | Conversion rate for CHF listings |
| `min_score` | Global alert threshold. Can be overridden per profile |
| `interval_minutes` | Minutes between crawls in `--daemon` mode (currently 120) |
| `quiet_hours` | `{"start": "23:00", "end": "07:00"}`: no crawling in this window. Remove the key to crawl around the clock |
| `price_drop_min_eur` | A matched listing re-alerts only after it drops at least this much (EUR, 500). Smaller drops add up |
| `notifications.telegram.enabled` / `notifications.email.enabled` | Telegram is off, email digest is on |
| `browser.minimize_worker_window` | Minimize the watcher's background window (default `true`) |
| `browser.cdp_url` | DevTools endpoint to try (default `http://127.0.0.1:9222`) |
| `browser.use_devtools_active_port` | Read Chrome's `DevToolsActivePort` file first (default `true`) |
| `browser.devtools_active_port_file` | Custom path to that file (default: the OS-specific path) |
| `browser.max_detail_fetches_per_run` | Detail-page limit per run. Listings over the limit are checked on the next run |
| `profiles[].searches` | Any search URL from the site: set filters in the browser, then copy the address bar |
| `profiles[].rules` | Hard keyword requirements (`required: true`) |
| `profiles[].scoring` | Score groups: `points`, `mode` (`once`/`each`), `max_points`, optional `negations` |

## 8. Database

`seen_listings.db` → table `seen_listings(listing_id, profile, source, price, currency, first_seen_at, last_seen_at, status, title, url, tags, score, reasons)`. Older databases are migrated automatically. Delete the file to start fresh, which re-alerts on everything currently online.
