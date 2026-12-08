# 日本の開発用のサーバー起動（`japan/run_server.bat` / `japan/run_server.ps1`）

上流のファイルは変えずに、キャッシュと地面の設定をこのスクリプトにまとめています。

いつもはこれだけ（エクスプローラーでダブルクリックしてもよい）。既定値（下の表）で起動する:

```bat
japan\run_server.bat
```

起動すると最初に、地面の種類・キャッシュの場所と上限・追加のオプションを 1 行で表示する。止めるときは Ctrl+C（2 回でただちに終了）。
異常終了したときは終了コードを表示して止まる。

引数はそのまま `run_server.ps1` に渡る。上流の既定の生成地面で比べるとき、キャッシュを別の場所にするとき、earthd のほかのオプション
（`--offline` など）を付けるとき:

```bat
japan\run_server.bat -Ground generated
japan\run_server.bat -CacheDir D:\bne-cache -CacheCapGb 200
japan\run_server.bat --offline
```

PowerShell から直接なら `powershell -ExecutionPolicy Bypass -File japan\run_server.ps1`（引数は同じ）。

| 引数 | 既定値 | 意味 |
|---|---|---|
| `-Ground` | `photos` | 地面の色。`photos` は航空写真（日本は GSI シームレス写真 z18 と草地の色補正）、`generated` は上流 1.11.0 からの既定の生成地面（10 m の Sentinel-2 と地図。GSI の写真は使わない）。earthd.py を直接起動するとゲームの設定ページの「Ground」は読まれない（読むのは上流のランチャーと start.py だけ）ので、ここで選ぶ。環境変数 `BNE_GEN_GROUND` を自分で設定してあればそちらが優先。キャッシュのキーが別なので同じフォルダで混ざらない |
| `-CacheDir` | 環境変数 `BNE_JP_CACHE_DIR`、なければ `E:\Cache\beamng-earth` | ダウンロードのキャッシュの場所（earthd の `--cache-dir`） |
| `-CacheCapGb` | 100 | ダウンロードのキャッシュの上限（earthd の `--cache-cap`、0 で無制限） |
| `-RevisitMb` | 20000 | 作ったタイルのキャッシュ（revisit）の上限。上流には起動オプションも設定ページの項目もなく、環境変数 `BNE_REVISIT_MB` だけで変わる（既定 2000 = 2 GB）。このスクリプトはサーバーのプロセスにだけ設定する |
| `-UserDir` | `%LOCALAPPDATA%\BeamNG\BeamNG.drive\current` | BeamNG のユーザーフォルダ（earthd の `--user-dir`） |

いつも付けるオプション: `--deshadow full --near-visual detail --airports on --sea on --trees on --buildings on --gas-stations on`。

## キャッシュについてわかっていること（2026-11-27）

- 上流の既定のキャッシュは `C:\Users\<you>\.cache\beamng-earth`（この PC では使っておらず、`E:\Cache\beamng-earth` に約 27 GB、2026-12-08）。日本の写真（GSI z18）、標高、地図データ、作ったタイルは全部ここに入る。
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
