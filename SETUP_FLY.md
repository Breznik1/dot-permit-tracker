# DOT Tracker — 24/7 deployment on Fly.io

The worker watches the Dropbox **"Drop new permits here"** folder and keeps the permit
log updated automatically. Drop a permit PDF in Dropbox → within ~1 minute it's read,
renewals update their existing rows, new permits are inserted under their section, and
the `.xlsx` is saved back to Dropbox (syncs to all your machines). The PDF moves to
**"Already added to log"**.

```
Dropbox: /Your Team Folder/Your Project/DOT Tracker/
   Drop new permits here/   <- drop permit PDFs here
   Already added to log/    <- PDFs land here after processing
   Backups/                 <- timestamped copy of the log before each change
   Permit Log.xlsx          <- the live log
```

## What you need to provide (4 secrets)

1. **`ANTHROPIC_API_KEY`** — your existing API key.
2/3. **`DROPBOX_APP_KEY` / `DROPBOX_APP_SECRET`** — from a Dropbox app (below).
4. **`DROPBOX_REFRESH_TOKEN`** — generated once with the helper script.

### Step 1 — Create a Dropbox app (5 min)
1. Go to https://www.dropbox.com/developers/apps → **Create app**.
2. Choose **Scoped access** → **Full Dropbox** (needed if your files live in a
   Dropbox Team Space).
3. Name it e.g. `dot-tracker`.
4. On the app's **Permissions** tab, enable: `files.metadata.read`,
   `files.content.read`, `files.content.write`. Click **Submit**.
5. On **Settings**, copy the **App key** and **App secret**.

### Step 2 — Get a refresh token (one time)
```powershell
cd path\to\dot-permit-tracker
pip install dropbox
python get_dropbox_token.py
```
Paste the app key/secret, open the URL it prints, click **Allow**, paste the code
back. It prints `DROPBOX_REFRESH_TOKEN`.

### Step 3 — Deploy to Fly
```powershell
cd path\to\dot-permit-tracker
fly launch --no-deploy          # accept the existing fly.toml; pick an app name if prompted
fly secrets set ^
  ANTHROPIC_API_KEY="sk-ant-..." ^
  DROPBOX_APP_KEY="..." ^
  DROPBOX_APP_SECRET="..." ^
  DROPBOX_REFRESH_TOKEN="..."
fly deploy
fly logs                        # watch it start and process drops
```

> **Team-space note:** if the log lives in a Dropbox **Team Space**, the API may
> need a namespace id. If `fly logs` shows "not_found" on the
> Submittals path, run `python -c "import dropbox_store,os; d=dropbox_store.client(); print(d.users_get_current_account())"`
> locally to confirm auth, then set `fly secrets set DROPBOX_NAMESPACE_ID="..."`
> (the team space's namespace id) — the worker already supports it.

## Cost
- Fly: one small always-on machine (~$2–4/mo).
- Claude API: ~$1–2 per ~100-permit packet (Sonnet 4.6).

## Operating it
- **Add permits:** drop the PDF in `…/DOT Tracker/Drop new permits here/`. Done.
- **Watch it:** `fly logs`.
- **Roll back:** every change backs up the log to `…/DOT Tracker/Backups/` first.
- **Pause/resume:** `fly scale count 0` / `fly scale count 1`.
- **Change behavior:** edit `config.py` / `reconcile.py`, then `fly deploy`.
