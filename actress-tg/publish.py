#!/usr/bin/env python3
"""Publish queued actress photos to Telegram channel @nuxingtuji.

Runs in GitHub Actions (24h pipeline) or locally for dry-run.
Reads actress-tg/queue.json, skips photo_ids already in actress-tg/ledger.json,
groups pending photos by person into albums of at most 10, sends via Bot API.
Token comes only from env TG_BOT_TOKEN (GitHub secret); never printed.
"""
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root (main: script+ledger only)
QUEUE_PATH = Path(os.environ.get("QUEUE_PATH", ROOT / "actress-tg" / "queue.json"))
LEDGER_PATH = Path(os.environ.get("LEDGER_PATH", ROOT / "actress-tg" / "ledger.json"))
QUEUE_ROOT = Path(os.environ.get("QUEUE_ROOT", ROOT))  # temp queue branch checkout
CHAT = os.environ.get("TG_CHAT", "@nuxingtuji")
TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip().strip()
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() in ("1", "true", "yes")
MAX_ALBUMS = int(os.environ.get("MAX_ALBUMS", "0") or 0)
DELAY = float(os.environ.get("PUBLISH_DELAY", "4"))
MAX_EDGE = 2560
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_ledger(ledger):
    LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def balanced_chunks(items, max_size=10):
    n = len(items)
    if n <= max_size:
        return [items]
    parts = (n + max_size - 1) // max_size
    base, extra = divmod(n, parts)
    chunks, i = [], 0
    for p in range(parts):
        size = base + (1 if p < extra else 0)
        chunks.append(items[i:i + size])
        i += size
    return chunks


def plan_albums(pending):
    groups = OrderedDict()
    for photo in pending:
        groups.setdefault(photo["person"], []).append(photo)
    albums = []
    for person, items in groups.items():
        items = sorted(items, key=lambda x: x["photo_id"])
        for chunk in balanced_chunks(items):
            albums.append((person, chunk))
    return albums


def caption_for(person, chunk):
    tags = [person]
    for photo in chunk:
        for tag in photo.get("styleTags") or []:
            if tag not in tags:
                tags.append(tag)
    clean = []
    for tag in tags[:6]:
        t = re.sub(r"[\s#\-—_·,.，。、!！?？:：;；/\\|@()（）\[\]【】]+", "", str(tag))
        if t:
            clean.append("#" + t)
    return " ".join(clean)


def fetch_bytes(photo):
    local = photo.get("file")
    if local:
        return (QUEUE_ROOT / local).read_bytes()
    url = photo.get("image_url")
    if not url:
        raise RuntimeError("no image_url and no file")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": url})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def to_jpeg(raw):
    from PIL import Image
    img = Image.open(io.BytesIO(raw))
    img.load()
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.format == "JPEG" and max(img.size) <= MAX_EDGE:
        return raw  # already publish-ready; keep bytes so sha256 matches queue
    if max(img.size) > MAX_EDGE:
        img.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def api_call(method, fields, files):
    boundary = "----actresstg" + uuid.uuid4().hex
    body = io.BytesIO()
    for name, value in fields.items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.write(str(value).encode("utf-8") + b"\r\n")
    for name, filename, data in files:
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode())
        body.write(b"Content-Type: image/jpeg\r\n\r\n")
        body.write(data + b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    if not fields and not files:
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(url, data=body.getvalue(), method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error_code": e.code, "description": "unreadable error"}
    except Exception as exc:
        return {"ok": False, "error_code": 0, "description": f"network: {type(exc).__name__}: {exc}"[:300]}


def send_album(person, chunk, ledger):
    prepared = []
    for photo in chunk:
        try:
            jpeg = to_jpeg(fetch_bytes(photo))
            sent_shas = {v.get("sha256") for v in ledger.get("sent", {}).values()}
            if hashlib.sha256(jpeg).hexdigest() in sent_shas:
                print(f"  skip photo {photo['photo_id']} ({person}): sha256 already sent")
                continue
            prepared.append((photo, jpeg))
        except Exception as exc:
            ledger.setdefault("failed", {})[str(photo["photo_id"])] = {
                "error": f"{type(exc).__name__}: {exc}"[:300],
                "at": datetime.now(timezone.utc).isoformat(),
            }
            print(f"  skip photo {photo['photo_id']} ({person}): {exc}")
    if not prepared:
        save_ledger(ledger)
        return 0
    caption = caption_for(person, [p for p, _ in prepared])
    for attempt in range(4):
        if len(prepared) == 1:
            photo, jpeg = prepared[0]
            result = api_call("sendPhoto", {"chat_id": CHAT, "caption": caption},
                              [("photo", f"{photo['photo_id']}.jpg", jpeg)])
            messages = [result.get("result")] if result.get("ok") else []
        else:
            media, files = [], []
            for i, (photo, jpeg) in enumerate(prepared):
                field = f"photo{i}"
                item = {"type": "photo", "media": f"attach://{field}"}
                if i == 0:
                    item["caption"] = caption
                media.append(item)
                files.append((field, f"{photo['photo_id']}.jpg", jpeg))
            result = api_call("sendMediaGroup",
                              {"chat_id": CHAT, "media": json.dumps(media, ensure_ascii=False)},
                              files)
            messages = (result.get("result") or []) if result.get("ok") else []
        if result.get("ok") and len(messages) == len(prepared):
            now = datetime.now(timezone.utc).isoformat()
            for (photo, _), msg in zip(prepared, messages):
                ledger.setdefault("sent", {})[str(photo["photo_id"])] = {
                    "person": person,
                    "styleTags": photo.get("styleTags") or [],
                    "message_id": msg.get("message_id"),
                    "sent_at": now,
                    "sha256": hashlib.sha256(_).hexdigest(),
                }
                ledger.get("failed", {}).pop(str(photo["photo_id"]), None)
            save_ledger(ledger)
            print(f"  sent {len(prepared)} photos ({person}) message_ids={[m.get('message_id') for m in messages]}")
            return len(prepared)
        if result.get("error_code") in (0, 429) and attempt < 3:
            wait = int((result.get("parameters") or {}).get("retry_after", 10)) + 1 if result.get("error_code") == 429 else 15
            print(f"  retryable error {result.get('error_code')} {result.get('description')}, waiting {wait}s (attempt {attempt + 1})")
            time.sleep(wait)
            continue
        if result.get("error_code") == 429:
            wait = int((result.get("parameters") or {}).get("retry_after", 10)) + 1
            print(f"  429 rate limited, waiting {wait}s (attempt {attempt + 1})")
            time.sleep(wait)
            continue
        print(f"  send failed ({person}): {result.get('error_code')} {result.get('description')}")
        for photo, _ in prepared:
            ledger.setdefault("failed", {})[str(photo["photo_id"])] = {
                "error": f"{result.get('error_code')}: {result.get('description')}"[:300],
                "at": datetime.now(timezone.utc).isoformat(),
            }
        save_ledger(ledger)
        return 0
    save_ledger(ledger)
    return 0


def main():
    queue = load_json(QUEUE_PATH, {"photos": []})
    ledger = load_json(LEDGER_PATH, {"sent": {}, "failed": {}})
    sent_ids = {int(k) for k in ledger.get("sent", {})}
    sent_shas = {v.get("sha256") for v in ledger.get("sent", {}).values() if v.get("sha256")}
    pending = [p for p in queue.get("photos", [])
               if p["photo_id"] not in sent_ids and p.get("sha256") not in sent_shas]
    albums = plan_albums(pending)
    print(f"queue={len(queue.get('photos', []))} sent={len(sent_ids)} pending={len(pending)} albums={len(albums)} chat={CHAT}")
    for person, chunk in albums:
        ids = [p["photo_id"] for p in chunk]
        print(f"  plan {person}: {len(chunk)} photos ids={ids} caption={caption_for(person, chunk)}")
    if DRY_RUN:
        print("dry-run: nothing sent")
        return 0
    if not pending:
        print("nothing pending")
        return 0
    if not TOKEN:
        print("TG_BOT_TOKEN secret not set yet; skipping publish (add it in repo Settings -> Secrets and variables -> Actions)")
        return 0
    me = api_call("getMe", {}, [])
    if not me.get("ok"):
        print(f"getMe failed: {me.get('error_code')} {me.get('description')}")
        return 1
    print(f"bot verified: @{me['result'].get('username')}")
    todo = albums[:MAX_ALBUMS] if MAX_ALBUMS > 0 else albums
    total_sent = 0
    for i, (person, chunk) in enumerate(todo):
        print(f"album {i + 1}/{len(todo)} {person} x{len(chunk)}")
        total_sent += send_album(person, chunk, ledger)
        if i + 1 < len(todo):
            time.sleep(DELAY)
    print(f"done: sent {total_sent} photos this run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
