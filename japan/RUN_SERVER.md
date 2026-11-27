# 日本の開発用のサーバー起動（`japan/run_server.ps1`）

上流のファイルは変えずに、キャッシュの設定をこのスクリプトにまとめています。

```powershell
powershell -ExecutionPolicy Bypass -File japan\run_server.ps1
powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 -CacheDir D:\bne-cache -CacheCapGb 200
powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 --offline      # earthd のほかのオプションはそのまま渡る
```

| 引数 | 既定値 | 意味 |
|---|---|---|
| `-CacheDir` | 環境変数 `BNE_JP_CACHE_DIR`、なければ `E:\Cache\beamng-earth` | ダウンロードのキャッシュの場所（earthd の `--cache-dir`） |
| `-CacheCapGb` | 100 | ダウンロードのキャッシュの上限（earthd の `--cache-cap`、0 で無制限） |
| `-RevisitMb` | 20000 | 作ったタイルのキャッシュ（revisit）の上限。上流には起動オプションも設定ページの項目もなく、環境変数 `BNE_REVISIT_MB` だけで変わる（既定 2000 = 2 GB）。このスクリプトはサーバーのプロセスにだけ設定する |
| `-UserDir` | `%LOCALAPPDATA%\BeamNG\BeamNG.drive\current` | BeamNG のユーザーフォルダ（earthd の `--user-dir`） |

いつも付けるオプション: `--deshadow full --near-visual detail --airports on --sea on --trees on --buildings on --gas-stations on`。

## キャッシュについてわかっていること（2026-11-27）

- 既定のキャッシュは `C:\Users\<you>\.cache\beamng-earth`。日本の写真（GSI z18）、標高、地図データ、作ったタイルは全部ここに入る。
  既定の上限 20 GB では日本の都市を何か所か走るとすぐいっぱいになり、古いものを消しては取り直す（11-16 の時点で 19.4 GB / 20 GB）。
- 作ったタイルのキャッシュ（revisit）は全体の上限と別に 2 GB 固定で、起動のたびに約 1 万個消していた。一度通った場所も作り直しになる。
  ブロックのキャッシュ（`blockcache`）はダウンロードの上限に連動するので問題ない。
- **ゲームの設定ページの「Download cache size」が `--cache-cap` に勝つ**: ゲームは接続のたびにその値（既定 20）をサーバーへ送り
  （`core.lua` の `cache` メッセージ）、サーバーはそれで上限を変える（`earthd.on_cache`）。設定ページの値も同じにしておく
  （スクリプトは小さいときに警告を出す）。値は `<ユーザーフォルダ>\settings\beamngEarth.json` の `cacheCapGb`。
- キャッシュの場所は、設定ページの「Cache folder」でも選べる（`%LOCALAPPDATA%\beamng-earth\app.json` の `cacheDir`、次の起動から）。
  `--cache-dir` を付けたときはそちらが使われる。場所を変えても、ダウンロード済みのファイルは自動では移らない（robocopy `/E /MOVE` で移せる）。
- どちらの JSON もユーザーごとのファイルで、git の管理外。
- ゲームの一時フォルダ（`<ユーザーフォルダ>\temp\beamngEarth`、起動ごとに作る表示用のファイル）はユーザーフォルダの中なので、C のまま。
