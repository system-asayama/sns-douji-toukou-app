"""Each publisher receives one seekable MP4 stream at offset zero."""
import os
import time
from urllib.parse import urlsplit

import requests

KEYS = {
    "X": ("X_TOKEN",),
    "Instagram": ("IG_TOKEN", "IG_USER_ID"),
    "YouTube": ("YT_TOKEN",),
    "TikTok": ("TIKTOK_TOKEN",),
}


def call(method, url, token=None, **kwargs):
    headers = kwargs.setdefault("headers", {})
    if token:
        headers["Authorization"] = "Bearer " + token
    response = requests.request(method, url, timeout=(10, 120),
                                allow_redirects=False, **kwargs)
    if not 200 <= response.status_code < 300:
        raise ValueError(f"APIエラー HTTP {response.status_code}")
    return response


def wait_ready(status, success, pending):
    for _ in range(48):
        state = status()
        if state in success:
            return
        if state not in pending:
            raise ValueError("動画処理に失敗しました")
        time.sleep(5)
    raise ValueError("動画処理が時間内に完了しませんでした")


def x_post(stream, size, title, caption, privacy):
    token = os.environ["X_TOKEN"]
    base = "https://api.x.com/2/media/upload"
    media = call("POST", base + "/initialize", token, json={
        "total_bytes": size, "media_type": "video/mp4",
        "media_category": "tweet_video"}).json()["data"]["id"]
    index = 0
    while block := stream.read(4 * 1024**2):
        call("POST", f"{base}/{media}/append", token,
             data={"segment_index": str(index)}, files={"media": ("clip.mp4", block, "video/mp4")})
        index += 1
    data = call("POST", f"{base}/{media}/finalize", token).json()["data"]
    if data.get("processing_info"):
        def status():
            return call("GET", base, token, params={"command": "STATUS", "media_id": media}
                        ).json()["data"]["processing_info"]["state"]
        wait_ready(status, {"succeeded"}, {"pending", "in_progress"})
    post = call("POST", "https://api.x.com/2/tweets", token,
                json={"text": caption, "media": {"media_ids": [media]}})
    return "投稿済み · " + str(post.json()["data"]["id"])


def instagram(stream, size, title, caption, privacy):
    token = os.environ["IG_TOKEN"]
    base = "https://graph.facebook.com/v23.0/"
    account = base + os.environ["IG_USER_ID"]
    container = call("POST", account + "/media", token, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption}).json()
    uri = container["uri"]
    if not uri.startswith("https://rupload.facebook.com/"):
        raise ValueError("アップロード先を確認できません")
    upload = call("POST", uri, headers={"Authorization": "OAuth " + token,
                  "offset": "0", "file_size": str(size)}, data=stream)
    if not upload.json().get("success"):
        raise ValueError("転送に失敗しました")
    def status():
        return call("GET", base + container["id"], token,
                    params={"fields": "status_code"}).json()["status_code"]
    wait_ready(status, {"FINISHED"}, {"IN_PROGRESS"})
    result = call("POST", account + "/media_publish", token,
                  data={"creation_id": container["id"]})
    return "投稿済み · " + result.json()["id"]


def youtube(stream, size, title, caption, privacy):
    token = os.environ["YT_TOKEN"]
    upload = call("POST", "https://www.googleapis.com/upload/youtube/v3/videos",
                  token, params={"uploadType": "resumable", "part": "snippet,status"},
                  headers={"X-Upload-Content-Type": "video/mp4",
                           "X-Upload-Content-Length": str(size)},
                  json={"snippet": {"title": title, "description": caption},
                        "status": {"privacyStatus": privacy}})
    url = upload.headers["Location"]
    if not url.startswith("https://www.googleapis.com/"):
        raise ValueError("アップロード先を確認できません")
    result = call("PUT", url, token, data=stream, headers={"Content-Type": "video/mp4"})
    return "アップロード済み · " + result.json()["id"]


def tiktok(stream, size, title, caption, privacy):
    chunk = min(size, 10 * 1024**2)
    count = size // chunk  # TikTok combines the remainder with the final chunk.
    result = call("POST", "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
                  os.environ["TIKTOK_TOKEN"], json={"source_info": {
                      "source": "FILE_UPLOAD", "video_size": size,
                      "chunk_size": chunk, "total_chunk_count": count}}).json()
    if result["error"]["code"] != "ok":
        raise ValueError("TikTokのアップロード権限・上限を確認してください")
    url = result["data"]["upload_url"]
    if urlsplit(url).scheme != "https":
        raise ValueError("アップロード先を確認できません")
    for i in range(count):
        start = chunk * i
        end = size if i == count - 1 else start + chunk
        call("PUT", url, data=stream.read(end - start), headers={
            "Content-Type": "video/mp4", "Content-Range": f"bytes {start}-{end-1}/{size}"})
    return "転送済み · TikTokの通知から投稿を完了してください"


PUBLISH = {"X": x_post, "Instagram": instagram, "YouTube": youtube, "TikTok": tiktok}
