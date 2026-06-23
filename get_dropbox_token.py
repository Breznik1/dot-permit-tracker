"""
One-time helper: get a long-lived Dropbox REFRESH TOKEN for the worker.

Run locally:  python get_dropbox_token.py
You'll need your Dropbox app's key + secret (from https://www.dropbox.com/developers/apps).
It prints a refresh token to paste into Fly secrets (DROPBOX_REFRESH_TOKEN).
"""
import dropbox

app_key = input("Dropbox App key: ").strip()
app_secret = input("Dropbox App secret: ").strip()

flow = dropbox.DropboxOAuth2FlowNoRedirect(
    app_key, consumer_secret=app_secret, token_access_type="offline"
)
print("\n1) Open this URL, click Allow, copy the code:\n")
print("   " + flow.start() + "\n")
code = input("2) Paste the authorization code here: ").strip()

result = flow.finish(code)
print("\n=== SUCCESS ===")
print("DROPBOX_REFRESH_TOKEN =", result.refresh_token)
print("\nSet it (and the app key/secret) as Fly secrets — see SETUP_FLY.md.")
