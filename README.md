# Relay | SNS動画一括投稿

単一管理者用のFlaskアプリです。MP4（100 MiB以下）を1回アップロードし、選択したSNSへ並行送信します。公開時刻は各サービスの処理状況により異なります。

## 起動

Python 3.12 で次を実行し、http://127.0.0.1:5000 を開きます。

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python -m flask --app app run
```

Dockerでは `docker compose up --build` で起動します。既定ポートは8080です。設定前は入力チェック専用で、動画はサーバーまで転送されます。形式チェックは拡張子とヘッダーの簡易判定です。長さやコーデックなど各社の規定は送信前に確認してください。

## 送信の有効化

Composeの場合はサーバーの .env に設定し、Webコンテナを再作成します。直接起動の場合は環境変数を設定します。秘密情報はGitに登録しないでください。HTTPSで運用し、プロキシのアップロード上限を101 MiB以上、応答待ち時間を動画処理に合わせて設定してください。

- SECRET_KEY と POST_PASSWORD に別々の長いランダムな値を設定します。両方があるとBasic認証（ユーザー名 admin）が有効になります。
- X_TOKEN はユーザーのOAuth 2.0トークン。tweet.write、media.write、tweet.read、users.read など必要な権限を付与します。
- IG_TOKEN と IG_USER_ID はFacebook Login経由のMetaアクセストークンとFacebookページに連携したInstagramプロアカウントIDです。instagram_content_publish などが必要です。
- YT_TOKEN は youtube.upload 権限のGoogle OAuthアクセストークンです。初期設定は非公開です。
- TIKTOK_TOKEN は video.upload 権限のトークンです。動画転送後、TikTokアプリの通知から本文と公開設定を入力して投稿します。

各社の開発者登録・審査・利用枠が必要な場合があります。「設定済み」は環境変数の有無を示します。アクセストークンは期限切れ時に手動更新してください。SNSログイン画面や自動更新は未実装です。

投稿履歴は instance/posts.db（SQLite、Composeではhistoryボリューム）に保存し、直近24件を表示します。既存のPostgreSQLサービスは未使用です。動画は処理終了時に一時ファイルから削除します。送信中の切断やエラー時は再送前に各SNSで投稿状況を確認してください。テストは外部APIをモックしており、実アカウントでの投稿検証は別途必要です。
