# Car Deal Watcher

Watches pre-filtered search URLs on **mobile.de**, **autoscout24.ch** and **kleinanzeigen.de**, rates every candidate from 0 to 100, and sends Telegram messages and/or a Gmail digest for good new deals and price drops.

- Browser: [patchright](https://github.com/Kaliiiiiiiiii-Vinyzu/patchright-python) (a drop-in Playwright replacement) driving your installed Google Chrome with a persistent profile.
- Storage: SQLite (`seen_listings.db`).
- Config: `config.json` (search URLs, CHF→EUR rate, limits, scoring) plus `.env` (secrets).

## 1. Setup

### macOS

```bash
cd ~/Desktop/car-deal-watcher
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/patchright install chromium
cp .env.example .env
```

### Windows (PowerShell)

```powershell
cd $HOME\Desktop\car-deal-watcher
py -3 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\patchright install chromium
Copy-Item .env.example .env
```

Google Chrome must be installed. `patchright install chromium` is only a fallback, used when Chrome can't be started.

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

## 3. Warm up the Chrome profile (mobile.de / autoscout24.ch)

mobile.de (Akamai) and autoscout24.ch (Cloudflare) sometimes show a human check: "Press & hold" or "Nur einen Moment…". Pass it once by hand in the watcher's own Chrome profile (`browser-profile/`). The cookies are then reused on later runs.

```bash
.venv/bin/python main.py --warmup
```

```powershell
.\.venv\Scripts\python main.py --warmup
```

Chrome opens a tab for each site. Accept the cookie banners, complete any check, and open one search results page on each site. Then press **Enter** in the terminal.

Repeat this whenever the log shows `blocked the request`. The run doesn't crash on a block: it logs the source as blocked and skips it for the rest of that run. While a check is showing during a normal run, the watcher waits up to `challenge_wait_seconds` (default 25), so you can also clear it in the visible window.

Close any watcher run before warming up, because a Chrome profile can only be used by one process at a time.

## 4. Running

```bash
.venv/bin/python main.py --dry-run
.venv/bin/python main.py
.venv/bin/python main.py --profile vw_passat_b8 --source autoscout24_ch --dry-run
.venv/bin/python main.py --headless -v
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
| VW Passat | Digital cockpit | +35 |
| VW Passat | Extras | +10 each, max +30 |
| Both | Red flag (Unfall, Motorschaden, …) | −50 |

   The score is clamped to 0–100. Red flags are ignored when negated, so "kein Unfall", "Unfall: nein" and "unfallfrei" don't count.
5. A listing alerts when its score is at least `min_score` (default **55**) and it meets every `required` rule. The Passat profile still requires both AWD/Alltrack **and** a digital cluster, checked on the full detail text.
6. Score, reasons and tags are stored in SQLite. A previously alerted listing alerts again only when its price drops.

To tune results, edit the keywords, points, `max_points`, `min_score` or `rules[].required` in `config.json`.

## 6. Scheduling

The browser runs visibly by default (`"headless": false`), which passes bot checks most reliably. Schedule the job inside your logged-in user session.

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
*/30 * * * * cd /Users/YOU/car-deal-watcher && .venv/bin/python main.py --headless >> watcher.log 2>&1
```

cron has no access to your GUI session, so use `--headless`. Note that headless mode is blocked more often.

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

A task registered this way runs only while you are logged in, so the Chrome window can open. To keep a log file, use `-Execute "powershell.exe"` with `-Argument "-NoProfile -Command `"& '$dir\.venv\Scripts\python.exe' main.py *>> '$dir\watcher.log'`""`.

## 7. Config reference

| Key | Meaning |
|---|---|
| `chf_to_eur` | Conversion rate for CHF listings |
| `min_score` | Global alert threshold. Can be overridden per profile |
| `browser.channel` | `"chrome"` (installed Chrome). Use `null` for bundled Chromium |
| `browser.user_data_dir` | Persistent profile folder (`browser-profile`) |
| `browser.headless` | `false` = visible window (most reliable) |
| `browser.max_detail_fetches_per_run` | Detail-page limit per run. Listings over the limit are checked on the next run |
| `profiles[].searches` | Any search URL from the site: set filters in the browser, then copy the address bar |
| `profiles[].rules` | Hard keyword requirements (`required: true`) |
| `profiles[].scoring` | Score groups: `points`, `mode` (`once`/`each`), `max_points`, optional `negations` |

## 8. Database

`seen_listings.db` → table `seen_listings(listing_id, profile, source, price, currency, first_seen_at, last_seen_at, status, title, url, tags, score, reasons)`. Older databases are migrated automatically. Delete the file to start fresh, which re-alerts on everything currently online.
