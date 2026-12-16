import io
import os
import tempfile
import unittest
from unittest.mock import patch, Mock

import app
import publishers


class PostTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app.app.config.update(TESTING=True, HISTORY=folder.name + "/history.db")
        self.client = app.app.test_client()
        self.client.environ_base["HTTP_AUTHORIZATION"] = "Basic YWRtaW46cHc="
        for p in (patch.object(app, "live", True), patch.object(app, "password", "pw"),
                  patch.dict(os.environ, {key: "test" for keys in app.KEYS.values() for key in keys}),
                  patch("publishers.requests.request")):
            self.http = p.start()
            self.addCleanup(p.stop)
        self.assertEqual(self.client.get("/").status_code, 200)
        with self.client.session_transaction() as session:
            self.nonce = session["nonce"]

    def post(self, **kwargs):
        data = dict(title="テスト", nonce=self.nonce, action="publish",
                    network=list(app.KEYS), video=(io.BytesIO(b"0000ftypmp42"), "test.mp4"))
        data.update(kwargs)
        return self.client.post("/", data=data)

    def test_guards(self):
        self.assertEqual(app.app.test_client().get("/").status_code, 401)
        self.assertEqual(self.post(nonce="bad").status_code, 403)
        self.assertEqual(self.post(caption="字"*141).status_code, 400)
        self.assertEqual(self.post(video=(io.BytesIO(b"bad"), "x.mp4")).status_code, 400)
        with patch.object(app, "live", False):
            self.assertEqual(self.post().status_code, 403)
            self.assertEqual(self.post(action="check").status_code, 200)
        self.http.assert_not_called()

    def test_fanout(self):
        def mock_api(method, url, **kwargs):
            response = Mock(status_code=200, headers={"Location": "https://www.googleapis.com/up"})
            response.json.return_value = {
                "data": {"id": "12", "upload_url": "https://example.org/file"},
                "error": {"code": "ok"}, "uri": "https://rupload.facebook.com/test",
                "id": "34", "success": True, "status_code": "FINISHED"}
            if url.endswith("/tweets"):
                response.status_code = 403
            if url.endswith("/videos"):
                self.assertEqual(kwargs["json"]["status"]["privacyStatus"], "private")
            if method == "PUT" or "rupload" in url:
                data = kwargs["data"]
                self.assertEqual(data if isinstance(data, bytes) else data.read(), b"0000ftypmp42")
            return response
        self.http.side_effect = mock_api
        self.assertEqual(self.post().status_code, 303)
        page = self.client.get("/").get_data(as_text=True)
        for value in ["HTTP 403", "投稿済み · 34", "アップロード済み · 34", "転送済み"]:
            self.assertIn(value, page)
        with self.client.session_transaction() as session:
            session["nonce"] = self.nonce
        self.assertEqual(self.post().status_code, 409)

    def test_chunking(self):
        self.http.return_value.status_code = 200
        self.http.return_value.json.return_value = {
            "error": {"code": "ok"}, "data": {"upload_url": "https://example.org/file"}}
        size = 21 * 1024**2
        publishers.tiktok(io.BytesIO(bytes(size)), size, "", "", "")
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(self.http.call_args.kwargs["headers"]["Content-Range"],
                         f"bytes 10485760-{size-1}/{size}")
