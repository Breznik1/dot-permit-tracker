"""
Dropbox storage layer for the DOT Tracker worker.

Auth uses a long-lived refresh token (so the 24/7 service never needs a human to
re-login). Credentials come from environment variables:
  DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN
  DROPBOX_BASE_PATH      e.g. "/Your Team Folder/Your Project/DOT Tracker"
  DROPBOX_NAMESPACE_ID   (optional) set if your folder is in a Dropbox Team Space
"""
import os

import dropbox
from dropbox.files import WriteMode

import config

BASE = os.environ.get("DROPBOX_BASE_PATH", "/Your Team Folder/Your Project/DOT Tracker")
LOG_NAME = os.environ.get("DROPBOX_LOG_NAME", "Permit Log.xlsx")
SUBMITTALS = config.SUBMITTALS_NAME    # "Drop new permits here"
PROCESSED = config.PROCESSED_NAME      # "Already added to log"


def client():
    dbx = dropbox.Dropbox(
        oauth2_refresh_token=os.environ["DROPBOX_REFRESH_TOKEN"],
        app_key=os.environ["DROPBOX_APP_KEY"],
        app_secret=os.environ["DROPBOX_APP_SECRET"],
    )
    # If your folder lives in a Dropbox Team Space, paths must be resolved against
    # the team root namespace. Auto-detect it (override with DROPBOX_NAMESPACE_ID).
    ns = os.environ.get("DROPBOX_NAMESPACE_ID")
    if not ns:
        ri = dbx.users_get_current_account().root_info
        if ri.home_namespace_id != ri.root_namespace_id:
            ns = ri.root_namespace_id
    if ns:
        dbx = dbx.with_path_root(dropbox.common.PathRoot.root(ns))
    return dbx


def list_pdfs(dbx):
    """All *.pdf entries in the Submittals folder (paginated)."""
    out, res = [], dbx.files_list_folder(f"{BASE}/{SUBMITTALS}")
    while True:
        out += [e for e in res.entries
                if isinstance(e, dropbox.files.FileMetadata) and e.name.lower().endswith(".pdf")]
        if not res.has_more:
            return out
        res = dbx.files_list_folder_continue(res.cursor)


def download(dbx, path):
    _md, resp = dbx.files_download(path)
    return resp.content


def upload(dbx, path, data):
    dbx.files_upload(data, path, mode=WriteMode.overwrite, mute=True)


def move_to_processed(dbx, entry):
    dbx.files_move_v2(entry.path_display, f"{BASE}/{PROCESSED}/{entry.name}", autorename=True)


def log_path():
    return f"{BASE}/{LOG_NAME}"
