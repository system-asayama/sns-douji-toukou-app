import os
import secrets
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, session

from publishers import KEYS, PUBLISH

app = Flask(__name__)
password = os.getenv("POST_PASSWORD", "")
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
                  MAX_CONTENT_LENGTH=101 * 1024**2, SESSION_COOKIE_SAMESITE="Strict",
                  HISTORY=os.path.join(app.instance_path, "posts.db"))
live = bool(password and os.getenv("SECRET_KEY"))


@app.before_request
def protect():
    if live and request.endpoint != "static":
        auth = request.authorization
        if not (auth and auth.type == "basic" and auth.username == "admin"
                and secrets.compare_digest((auth.password or "").encode(), password.encode())):
            return "認証が必要です", 401, {"WWW-Authenticate": 'Basic realm="Relay"'}
    if request.method == "POST" and (not session.get("nonce") or request.form.get("nonce") != session["nonce"]):
        abort(403)


def connected(name):
    return live and all(os.getenv(key) for key in KEYS[name])


def database():
    path = Path(app.config["HISTORY"])
    path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS posts (
        nonce TEXT, network TEXT, title TEXT, result TEXT,
        created TEXT DEFAULT (datetime('now','+9 hours')), PRIMARY KEY(nonce,network))""")
    return db


@app.get("/")
def home():
    session.setdefault("nonce", secrets.token_hex(24))
    history = []
    if live:
        with closing(database()) as db:
            history = db.execute("SELECT network,title,result,created FROM posts ORDER BY rowid DESC LIMIT 24").fetchall()
    return render_template("index.html", networks={n: connected(n) for n in KEYS},
                           live=live, history=history)


def send(name, path, size, title, caption, privacy, nonce, history):
    try:
        with open(path, "rb") as stream:
            result = PUBLISH[name](stream, size, title, caption, privacy)
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError else "通信またはAPI応答エラー"
        result = reason + " · 再送前に投稿先を確認してください"
    with closing(sqlite3.connect(history)) as db, db:
        db.execute("UPDATE posts SET result=? WHERE nonce=? AND network=?", (result, nonce, name))


@app.post("/")
def submit():
    form = request.form
    names = list(dict.fromkeys(form.getlist("network")))
    caption = form.get("caption", "").strip()
    title = form.get("title", "").strip()
    privacy = form.get("privacy", "private")
    video = request.files.get("video")
    if not names or not set(names) <= KEYS.keys() or privacy not in {"private", "unlisted", "public"}:
        return "投稿先と公開範囲を確認してください", 400
    if not title or len(title) > 100 or len(caption) > 2200:
        return "タイトルは1〜100文字、本文は2200文字以内で入力してください", 400
    if "X" in names and sum(1 if ord(c) < 128 else 2 for c in caption) > 280:
        return "Xの本文を短くしてください（全角140文字目安）", 400
    if not video or video.stream.read(8)[4:] != b"ftyp" or not video.filename.lower().endswith(".mp4"):
        return "MP4ファイルを選択してください", 400
    size = video.stream.seek(0, 2)
    video.stream.seek(0)
    if size > 100 * 1024**2:
        return "動画は100MB以内にしてください", 413
    if form.get("action") == "check":
        return "入力チェック完了 · " + "、".join(names) + "（SNSへの送信なし）"
    if form.get("action") != "publish" or not all(map(connected, names)):
        return "未接続の投稿先があります", 403
    nonce = session.pop("nonce")
    with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
        video.save(tmp)
        tmp.flush()
        with closing(database()) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM posts WHERE nonce=?", (nonce,)).fetchone():
                return "送信済みです。履歴を確認してください", 409
            db.executemany("INSERT INTO posts(nonce,network,title,result) VALUES(?,?,?,?)",
                           [(nonce, n, title, "送信中・結果未確認") for n in names])
            db.commit()
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(send, n, tmp.name, size, title, caption, privacy,
                                nonce, app.config["HISTORY"]) for n in names]
            for job in jobs:
                job.result()
    return redirect("/#history", 303)
