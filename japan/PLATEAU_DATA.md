# PLATEAU データ活用ガイド（BeamNG.Earth 日本プロバイダ）

このドキュメントは、PLATEAU（国土交通省 Project PLATEAU）の 3D 都市モデルを BeamNG.Earth の
日本向けデータソースとして活用するための**調査結果・利用可能情報・実装計画**をまとめたものです。
実装エージェントは、コードを書く前にここを参照してください。

- 対象: 日本国内のタイル（GSI 標高を使う地域）
- 現状: PLATEAU は**建物（`udx/bldg`）のみ**取り込み済み。道路ネットワーク（`udx/tran`）は未対応。
- 目的:
  1. GSI 裸地 DTM では取れない**構造物の高さ**（橋のデッキ、トンネル床面）を PLATEAU から補い、
     既存の trusted height の経路（`roadz`）を良くする。立体交差そのものは上流の
     [`crossings.py`](server/crossings.py:36) が解決済みで、PLATEAU はその入力を供給する。
  2. PLATEAU の**車線情報**を使い、車線数・幅・方向・歩道をより正確に描画する。
  3. 交差点・幅・地物など、その他の利用可能データを洗い出す。

---

## 0. 実データ確認結果と方針の更新（2026-11-21）— §1 以降より優先

§1〜§10 は実データを見る前の計画。手元の 2 都市（`japan/plateau/` の zip）を全件調べた結果、前提の多くが成り立たない。
**以下が現在の方針で、§5 Phase 1・2（`roadz` 高さ・車線）はこの 2 都市では実施不可**。

### 0.1 tran（道路）の実データ

| 項目 | 福岡市 2024（標準製品仕様書 4.1 版） | 宗像市 2020 |
|---|---|---|
| 要素 | `tran:Road` 139,966 件のみ（`lod1MultiSurface`） | `tran:Road` 31,089 件のみ |
| `TrafficArea` / 車線 / 交差点要素 / `tran:width` | なし | なし |
| 座標の高さ | **全 209 万点が 0** | **全 62 万点が 0** |
| `uro:sectionType` | 通常 87,508 / 交差部 49,544 / 橋梁 2,383 / 高架 417 / トンネル 114 | 通常 18,794 / **不明 12,108** / 踏切 114 / トンネル 73（橋梁 0） |
| `brid` / `tun` パッケージ | なし | なし |

コード（同梱コードリストは文字化けしているため件数と標準仕様から判断）: 1 土工部・通常部、2 高架部、3 橋梁、4 交差部、
5 アンダーパス、6 トンネル、7 踏切、9 不明。`tran:function` は道路管理者区分（1 高速、2 一般国道、3 都道府県道、4 市町村道、
9020 不明 ほか）。岡垣（33.82544, 130.60710、3 次メッシュ 50305498）は**どちらの zip の範囲外**（宗像は 50305496 まで）。

→ 使い道は「橋・トンネル・高架の区間判定（OSM の `bridge` / `tunnel` 抜けの補完）」と「道路面ポリゴンからの実測幅
（面積 ÷ 中心線長）」に限られる。高さが要る場合は DSM 系（香港の `earthfast.deck_lidar` と同型）など別ソースを検討する。

### 0.2 bldg（建物）の実データ

| 項目 | 福岡市 2024 | 宗像市 2020 | **北九州市 2020**（`40100_kitakyushu-shi_city_2020_citygml_7_op.zip`、1.57 GB） |
|---|---|---|---|
| LOD1 | 355,491 棟（市内全域） | 68,199 棟 | 311,150 棟（44.89 km²） |
| LOD2 | **3,361 棟、2.7 km²（博多・天神・箱崎地区、README に明記）**、15 メッシュ | 96 棟 | **1,763 棟、0.49 km²**、12 メッシュ: 八幡西区黒崎付近（33.86〜33.88 N, 130.80〜130.82 E）と小倉駅周辺（33.88〜33.90 N, 130.87〜130.89 E） |
| LOD0（足元の形） | **23,880 棟は `lod0FootPrint` が無く `lod0RoofEdge` だけ**（LOD2 の 3,361 棟は全部これ） | 全棟 `lod0FootPrint` | 全棟 `lod0FootPrint` |
| LOD2 の面 | `bldg:RoofSurface` / `WallSurface` / `GroundSurface`（`lod2MultiSurface`、`lod2Solid`） | 同左 | 同左。**頂点に実標高**（例: 16〜46 m、地面を含む標高。足元の LOD0 は高さ 0） |
| `bldg:roofType` | **値なし**（LOD2 の建物も） | — | 値なし |
| テクスチャ（`*_appearance` フォルダ、`app:ParameterizedTexture`） | **なし**（仕様のオブジェクトリストには項目があるが未整備） | なし | **あり**: JPEG 1,887 枚・624 MB（多くは 256〜1024 px、**16384 px 四方のアトラスも混じる**。建物ごとに 1〜数枚のアトラス `40100-bldg-<番号>-<n>[_<m>].jpg`）。屋根 24,337 面・壁 35,479 面に UV（メッシュによっては屋根のみ）。**解像度は約 0.12 m/px**（UV 面積と 3D 面積から実測、中央値） |
| 道路 tran | 高さ 0 | 高さ 0 | 高さ 0（28 万点を確認）、503 ファイル |
| ライセンス | 政府標準利用規約 2.0 / CC BY 4.0 / ODC-BY / ODbL から選択、商用可（README） | 同左 | 同左 |

テクスチャ付きの都市（例: 東京 23 区）は、同じ CityGML zip の `udx/bldg/<メッシュ>_bldg_6697_appearance/` に画像（JPEG / PNG）が入り、
`app:ParameterizedTexture` の `app:imageURI` と面ごとの UV（`app:texCoordList`）で貼られる（学習コンテンツ TOPIC 3）。
G空間情報センター（geospatial.jp）の各データセットページで、都市ごとのテクスチャ有無と FBX / OBJ / 3D Tiles 版の有無を確認すること
（自動取得は 403 で拒否されるので、ブラウザで見るか zip の中身で確認する）。

**都市ごとのテクスチャ有無の一覧**: PLATEAU の属性公開リスト
<https://gic-plateau.s3.ap-northeast-1.amazonaws.com/doc/attributedata_2025.zip>（オープンデータのページから案内、取得可）の
「V3/V4/V5建築物」シートの「テクスチャ」行（〇 = あり）。2025 年度整備分では九州・山口だけでも次がテクスチャあり:
北九州市、大牟田市、久留米市、飯塚市、筑前町、鳥栖市、武雄市、小城市、大町町、江北町、白石町、佐世保市、波佐見町、熊本市、荒尾市、
玉名市、益城町、日田市、臼杵市、那覇市（周南市も）。**福岡市・宗像市は 2025 年度版でもテクスチャなし**（どちらも 2025 年度版が別に
ある: 手元の 2024 / 2020 より新しい）。**岡垣町は一覧に無い**（PLATEAU 未整備）。

取得済み・導入済み: **北九州市 2020**（テクスチャ付き、2026-11-21、`japan/plateau/`、`install_city.py` で 311,150 棟 → 129 セル）。
試験はまずこれで行う（黒崎は岡垣から東へ約 20 km）。
次の候補: 北九州市 2025（LOD2 範囲が広がっているか）、小さめのテクスチャ付き都市を 1 つ（飯塚市・大牟田市など: 変換と表示の反復を
速く回すため）、福岡市・宗像市の 2025 年度版（LOD2 と道路の範囲の確認）。

テクスチャの質: 1 ピクセル約 0.12 m は GSI シームレス写真の z18（約 0.5 m）より細かく、**屋根**には十分使える。**壁**は航空写真の斜め写りを
引き伸ばしたもので、ゆがみと影がある（j018-3 の指摘どおり）。ドライブ視点（地上・近距離）では壁の粗が目立つので、壁は §0.3 B（色だけ）、
屋根は B に加えて D（ランドマーク）で画像そのものを使う、が当面の線。

PLATEAU のテクスチャは**航空写真から作られている**（PLATEAU Journal j018-3、2022）: 解像度が低く、近くで見るとぼやけ、
ゆがみと撮影時の影が焼き込まれている。LOD2 は LOD1 よりデータ量がずっと大きく、遠景は LOD1・近景だけ LOD2 が定石。

### 0.3 建物を 3D / テクスチャで活かす方針（推奨順）

BeamNG.Earth の建物は「フットプリント + 属性（高さ・階数・屋根形状・色）→ `buildings.plan()` / `build()` が手続き的にメッシュ化」で、
壁はゲーム標準の窓テクスチャ（`buildings.materials.json`、`/assets/...` の stock テクスチャ）を階ごとに貼る。この流れを壊さない順に:

| 案 | 内容 | 入口 | 難度 |
|---|---|---|---|
| **A. 属性の精度を上げる**（実施済みの延長） | PLATEAU の `measuredHeight`・`storeysAboveGround` は取り込み済み（`plateau_layer.py`）。LOD2 の屋根面から**屋根形状と屋根高さ**を判定して `roof_shape` / `roof_height` に入れる | 上流の [`server/lod2roofs.py`](../server/lod2roofs.py) が独・瑞・エストニア・ウィーンの LoD2 CityGML で同じことをしている（`tools/build_lod2_roofs.py` で変換、`tools/lod2_classify.py` で屋根面から AdV roofType を判定、z10 シャードを `Country(...)` で登録）。日本を 1 国として足すか、`plateau_converter.py` で同じ判定をして `plateau_layer` の属性に入れる | 中 |
| **B. 色を取る**（テクスチャ付き都市） | 建物ごとに壁・屋根テクスチャの平均色（影の部分を除く）を `facade_color` / `roof_color` に入れる。航空写真ベースの低解像度テクスチャでも色は十分使える | `buildings.plan()` は既に `facade_color` / `roof_color`（Overture の列）を読む。変換時に計算して per-cell GeoJSON に入れるだけ | 低〜中 |
| **C. 部分（parts）として形を出す** | LOD2 の屋根面を高さごとに分けて「建物パーツ」（段差のあるビル）にする | 上流の [`server/nycmassing.py`](../server/nycmassing.py)（NYC の 3D モデルのセットバックを building parts として渡す）と同型。`tile_buildings(part_layers=...)` | 中〜高 |
| **D. メッシュをそのまま焼く**（ランドマーク限定） | LOD2/LOD3 のメッシュとテクスチャを `.cdae` + DDS に焼き、TSStatic として置く | 上流の [`server/threedmr.py`](../server/threedmr.py)（3dmr.eu の glTF を `.cdae` + テクスチャに焼き、`three_dmr.materials.json` にマテリアル登録、mod の `roads.lua` が `b3dmr` で表示）と [`server/landmarks.py`](../server/landmarks.py)。福岡タワーなど少数に限る | 高 |

**A・B は実装済み**（2026-11-21、ブランチ `japan/plateau`、`plateau_converter.py`）:

- A: LOD2 の RoofSurface を建物ごとの局所メートル平面に直し、上流の `lod2_classify.classify_rise` → `lod2roofs.SHAPES` で
  `roof_shape` / `roof_height`（`_roof`）。複合形状（5000）は形を空にして高さだけ使う（`lod2roofs` と同じ扱い）。
  PLATEAU の `roofType`（独自コードの数字）は形の名前ではないので渡さない。
- B: `app:ParameterizedTexture` の target（Polygon id）を屋根 / 壁に振り分け、UV リングで画像をマスクして平均色
  （`_texture_colors`）。影（輝度が中央値の 0.7 倍未満）と明るい上位 2 % を除く（`_color`）。画像は JPEG の `draft()` で
  256 px 以下に縮めて読む。
- 結果（3 市、データ版 6）: 734,840 棟、`roof_shape` 4,652 棟（flat 3,155 / gabled 968 / hipped 252 / skillion 160 /
  half-hipped 49 / round 29 / pyramidal 26 / mansard 12 / dome 1）。LOD2 約 5,220 棟の残りは複合形状。色は北九州だけ:
  屋根 1,763 棟・壁 1,411 棟。小倉ではビルは灰色系、瓦屋根の住宅は濃い灰〜紺で、見た目と合う。
- 一緒に直したもの: 福岡 2024 の `lod0RoofEdge` だけの 23,880 棟（博多・天神・箱崎の LOD2 全部）が変換で落ちていた
  （2026-11-10 の「博多駅に何もない」の原因）→ 足元の形が無ければ屋根の外形を使う。`split_by_cell` が他の市の書いたセルを
  上書きしていた → 建物 id でマージ。
- 変換には `.venv` の numpy と Pillow が要る（無い Python では足元と高さだけ）。テスト: `japan/tests/test_plateau_converter.py`。
- ゲーム内での見た目は未確認（小倉駅 33.886, 130.882、博多駅）。次は C（段差のあるビルを parts に）か D（ランドマーク）。

**C は実装済み**（2026-11-27、ブランチ `japan/plateau`、データ版 13）: LOD2 の屋根面がすべて平ら（面内の高低差 1 m 以下）で、
2.5 m 以上違う高さが 2 つ以上ある建物（基壇の上の塔、塔屋）を、屋根面ごとの部分（地面 = 壁の最低点から、その屋根面の高さまで）
にする（`plateau_converter._parts`、GeoJSON の `parts`）。`plateau_layer.merge_plateau_parts` が `mapdata` で `building_parts`
層に足し、`buildings.tile_buildings` が上流の building parts と同じ経路で描く。博多の LOD2 3,361 棟のうち 920 棟、金沢 25,379 棟の
うち 275 棟。博多駅西の 512 m 四方で 185 棟 → 458 個。勾配屋根を含む段差のある建物（博多 617 棟）と、屋根面に穴のある建物は
今までどおり外形 1 つ。PLATEAU の id はいつも `~` 付きになった（部分が建物を指すため。建物の見た目の乱数は一度変わる）。

D を全建物に使わない理由: 建物はロードタイルごとに 1 メッシュへまとめて描いており（`buildings.Mesh`、TSStatic 1 つ）、
衝突判定・LOD・遠景（`bldfar` / スカイライン / `bldhz`）・夜景（窓の発光）・決定的生成と全部つながっている。
個別メッシュに置き換えると、それらを全部作り直すことになる。

### 0.4 BeamNG 側の制約（3D オブジェクト・テクスチャを足すとき）

- **ゲームに読ませるテクスチャは DDS だけ**: セッションフォルダの PNG はエンジンの TextureCooker が実行時に変換し、ゲームを
  固めたことがある（`imagery.write_picture_dds` / `write_dds` / `encode_dds`: BC1 + mip、2 の累乗に拡大）。mod に同梱する
  テクスチャは `mod/texture_sources/`（WebP）+ `textures.json` に置き、`install.py`（`modtextures.py`）がインストール時に DDS 化する。
  （注: 上流の `threedmr.py` はまだ `threedmr_<id>.png` を書いている。真似しない。）
- **形状**: `cdae.encode(positions, tris, normals, uvs, material=[...], tri_materials=...)` で `.cdae` を直接書く（DAE より読み込みが
  約 5 倍速い）。三角形は外から見て反時計回り。衝突専用の詳細は `collision_only=True`（オブジェクト名は `Colmesh`。"Col" で始まらないと
  衝突しない）。1 つの `ProceduralMesh` は 8,192 三角形まで、`be:reloadCollision()` は全衝突三角形に比例（AGENT.md §6）。
- **マテリアル**: 形状が名前で参照するマテリアルは、ゲームが読む前に `*.materials.json` に定義されている必要がある。固定のものは
  `mod/beamng_earth/levels/beamng_earth/art/shapes/beamngEarth/*.materials.json`、実行時に増えるものは 3dmr と同じく
  インストール済み mod の `three_dmr.materials.json` に追記し、`roads.lua` が内容の変化を見て読み直す。古典形式と
  `"version": 1.5`（PBR）でフィールドの置き場所が違い、間違えるとマテリアルごと拒否される（`threedmr.py` の注記）。
- **mod（Lua）側**: 建物・道路タイルは `roads.lua` が `bld` / `bld2..4` / `bldcol` / `b3dmr` などの種類ごとに TSStatic を出し入れし、
  原点の付け替え（rebase）で動かす。新しい種類を足すなら `roads.lua` の種類一覧（`CONTENT_WHATS`, `WHATS`, 削除リスト）と
  サーバー側の書き出し（`roads.write_tile` のファイル名、`earthd.ANCHOR_TILE_FILES`）を揃える。Lua はグローバル汚染禁止・フレーム毎の確保禁止（AGENT.md §6）。
- **キャッシュ**: 日本以外を変えない原則（EJ_PLAN §0）。建物の出力が変わるなら `plateau_layer.VERSION`（manifest の version）を上げる
  （`mapdata.versions()["plateau"]` に入る）。

---

## 1. PLATEAU データの全体像

### 1.1 配布形式

PLATEAU の各都市の「3D都市モデル」は **CityGML 2.0**（i-UR 1.4 拡張）の zip で配布されます。
zip の中は `udx/<パッケージ>/` に分かれています。

| パッケージ | 内容 | BeamNG.Earth での利用 |
|---|---|---|
| `bldg` | 建物（フットプリント・高さ・階数・屋根形状） | **利用中**（[`plateau_layer.py`](japan/plateau_layer.py:1)） |
| `tran` | 交通（道路・車線・歩道・交差点・鉄道） | **本ドキュメントの主対象** |
| `dem` | 数値標高モデル（地形メッシュ） | 地形補正の候補（GSI と比較） |
| `luse` | 土地利用 | 都市判定・地表種別の補助 |
| `frn` | 都市設備（標識・街灯・ベンチ等） | 標識・街灯の候補 |
| `veg` | 植生（樹木） | 樹木配置の候補 |
| `uro` | 都市計画情報 | 補助 |
| `brid` / `tunnel` | 橋梁・トンネル（都市による） | 構造物高さの直接ソース候補 |

> **重要**: PLATEAU は**都市ごとのデータ**で全国カバレッジではありません。`tran` が入っていない都市、
> 古い年度でスキーマが異なる都市もあります。必ず「データがあるセルだけ使う」フォールバック設計にします。

### 1.2 座標系

- 2024 年版の多くは **EPSG:6697（JGD2011 地理座標、lat/lon 度）**、`srsDimension=3`。
  各点は `lat lon height` の順（CityGML の `gml:posList`）。
- 一部の都市・年度は**平面直角座標系**（EPSG:6670 系）の場合があります。変換が必要。
- 既存の [`plateau_converter.py`](japan/plateau_converter.py:48) は EPSG:6697 前提で、
  `_poslist_to_ring()` が `lat lon height` を読み `(lon, lat)` に落としています。
  **高さ（3 次元目）を捨てている**点が、道路高さ補正では問題になります。

### 1.3 既存の取り込み経路

- 変換: [`plateau_converter.py`](japan/plateau_converter.py:120) の `convert_zip()` が
  `udx/bldg/*.gml` のみを読み、`_building_feature()` で GeoJSON 化。
- 分割: [`split_by_cell()`](japan/plateau_converter.py:156) が z14 セル単位で
  `japan/plateau_data/<z>/<x>/<y>.json.gz` に書き出し。
- 実行時: [`plateau_layer.py`](japan/plateau_layer.py:1) の
  `load_and_merge_plateau_buildings()` が [`mapdata.py`](server/mapdata.py:1305) から呼ばれ、
  Overture の建物とマージ。
- バージョン: [`install_city.py`](japan/install_city.py:1) が `manifest.json` の version を上げ、
  [`mapdata.versions()`](server/mapdata.py:667) 経由でキャッシュを再生成。

**道路ネットワークも同じ経路（変換 → per-cell 出力 → 実行時ロード → versions で再生成）に乗せます。**

---

## 2. tran（交通）データの詳細

### 2.1 CityGML 標準の交通クラス

PLATEAU の `tran` は CityGML Transportation モジュールに準拠します。主な要素:

| 要素 | 意味 | 主な属性・子要素 |
|---|---|---|
| `tran:Road` | 道路（交通領域の集合） | `gml:name`, `tran:function`（道路種別）, `tran:width`, `tran:lod1MultiSurface` など |
| `tran:TrafficArea` | 交通領域（車道・歩道などの面） | `tran:function`（車道 / 歩道 / 自転車道 / 路面電車 など）, `tran:width`, `tran:lod1/2/3MultiSurface` |
| `tran:AuxiliaryTrafficArea` | 補助交通領域（中央分離帯・植栽帯など） | `tran:function`, `tran:width`, 面ジオメトリ |
| `tran:Intersection` | 交差点（PLATEAU 拡張） | 交差点の面・接続道路 |
| `tran:Railway` / `tran:Track` | 鉄道・軌道 | 線形ジオメトリ |

- `tran:function` の値（例）: `車道`, `歩道`, `自転車道`, `路面電車`, `その他`。
  日本語文字列なので、変換時に正規化したコード（`road` / `sidewalk` / `cycleway` / `tram`）へ落とす。
- `tran:width` はメートル。車線幅・道路幅の直接ソースになる。
- ジオメトリは `gml:MultiSurface` の `gml:Polygon` → `gml:exterior` → `gml:LinearRing` →
  `gml:posList`。**3 次元（lat lon height）なら面の高さがそのまま入っている**。
  これが GSI 裸地 DTM に無い「橋のデッキ面」「トンネル床面」の高さです。

### 2.2 PLATEAU RoadNetwork 拡張（車線・交差点）

PLATEAU SDK for Unity の RoadNetwork 機能は、`tran` データから**道路ネットワーク**を構築します。
マニュアル（[RoadNetwork](https://project-plateau.github.io/PLATEAU-SDK-for-Unity/manual/RoadNetwork.html)）が
扱う概念:

- **RoadNetwork**: 道路ネットワーク全体
- **Road**: 道路リンク（始点・終点ノードを持つ区間）
- **Lane**: 車線。幅・進行方向・車線種別を持つ
- **Intersection**: 交差点。接続する道路と車線の関係

> **要確認**: 車線・交差点が CityGML のどの要素名（`tran:` 拡張か `uro:` 拡張か、別 GML か）で
> 格納されているかは、都市・年度で異なる可能性があります。**実装前に §2.3 のプローブで実データを
> 確認してください。** 本ドキュメントでは「あれば使う」設計にします。

### 2.3 実データ確認プローブ

以下を `japan/probes/plateau_tran_probe.py` として保存し、インストール済み zip に対して実行します
（Architect モードでは `.py` を作れないため、ここに収録。Code モードで切り出してください）。

```python
#!/usr/bin/env python3
"""Inspect a PLATEAU CityGML zip's transportation (tran) data.

    python japan/probes/plateau_tran_probe.py japan/plateau/<city>.zip
    python japan/probes/plateau_tran_probe.py japan/plateau/<city>.zip --gml udx/tran/12345_tran.gml

Prints: which udx packages exist; which tran GML files exist; which CityGML /
PLATEAU element names appear (tran:Road, tran:TrafficArea, tran:AuxiliaryTrafficArea,
tran:Intersection, lane / RoadNetwork extensions); the attributes each carries;
the coordinate dimensionality (2D vs 3D: does the data carry heights?); samples.
Standard library only; writes no files.
"""
import argparse
import collections
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

NS = {
    "gml": "http://www.opengis.net/gml",
    "core": "http://www.opengis.net/citygml/2.0",
    "tran": "http://www.opengis.net/citygml/transportation/2.0",
    "uro": "http://www.opengis.net/citygml/urbanobject/2.0",
    "gen": "http://www.opengis.net/citygml/generics/2.0",
    "dem": "http://www.opengis.net/citygml/relief/2.0",
    "bldg": "http://www.opengis.net/citygml/building/2.0",
    "luse": "http://www.opengis.net/citygml/landuse/2.0",
    "frn": "http://www.opengis.net/citygml/cityfurniture/2.0",
    "veg": "http://www.opengis.net/citygml/vegetation/2.0",
}


def _local(tag):
    if tag.startswith("{"):
        uri, _, name = tag[1:].partition("}")
        for prefix, ns in NS.items():
            if uri == ns:
                return f"{prefix}:{name}"
        return name
    return tag


def _packages(names):
    out = collections.defaultdict(list)
    for n in names:
        parts = n.replace("\\", "/").split("/")
        if len(parts) >= 2 and parts[0] == "udx":
            out[parts[1]].append(n)
        elif n.lower().endswith((".gml", ".xml")):
            out["(other)"].append(n)
    return out


def _poslist_dims(text):
    vals = text.split()
    n = len(vals)
    if n == 0:
        return 0, 0
    for dims in (3, 2):
        if n % dims == 0:
            return n // dims, dims
    return n, 1


def _report_gml(z, name, max_samples=3):
    try:
        root = ET.fromstring(z.read(name))
    except ET.ParseError as e:
        print(f"  !! parse error: {e}")
        return
    tags = collections.Counter()
    attrs = collections.defaultdict(collections.Counter)
    dims = collections.Counter()
    samples = collections.defaultdict(list)
    for el in root.iter():
        t = _local(el.tag)
        tags[t] += 1
        for k, v in el.attrib.items():
            attrs[t][_local(k)] += 1
        if t in ("gml:posList", "gml:pos") and el.text:
            if t == "gml:posList":
                n, d = _poslist_dims(el.text)
                dims[d] += 1
            else:
                dims[len(el.text.split())] += 1
        if t in ("tran:function", "tran:width", "gml:name", "core:creationDate",
                 "uro:lane", "tran:Intersection", "tran:Road", "tran:TrafficArea",
                 "tran:AuxiliaryTrafficArea") and len(samples[t]) < max_samples:
            txt = (el.text or "").strip()
            if txt:
                samples[t].append(txt)
    print(f"  elements ({len(tags)} kinds):")
    for t, c in tags.most_common():
        if t.startswith(("tran:", "uro:", "gen:", "core:", "gml:")) or "lane" in t.lower() \
                or "intersection" in t.lower() or "road" in t.lower():
            print(f"    {t:40} {c}")
    print(f"  coordinate dimensions: {dict(dims)}  (3 = lat/lon/height, 2 = lat/lon)")
    for t, vals in samples.items():
        print(f"  sample {t}: {vals}")
    for t in ("tran:Road", "tran:TrafficArea", "tran:AuxiliaryTrafficArea", "tran:Intersection"):
        if attrs.get(t):
            print(f"  attributes of {t}: {dict(attrs[t])}")


def main():
    ap = argparse.ArgumentParser(description="Inspect a PLATEAU zip's tran data")
    ap.add_argument("zip")
    ap.add_argument("--gml")
    ap.add_argument("--max-files", type=int, default=3)
    args = ap.parse_args()
    if not os.path.isfile(args.zip):
        ap.error(f"no such file: {args.zip}")
    with zipfile.ZipFile(args.zip) as z:
        names = z.namelist()
        pkgs = _packages(names)
        print(f"{args.zip}: {len(names)} members")
        print("packages:")
        for p in sorted(pkgs):
            gmls = [n for n in pkgs[p] if n.lower().endswith(".gml")]
            print(f"  {p:10} {len(pkgs[p]):5} members, {len(gmls):4} .gml")
        tran = [n for n in pkgs.get("tran", []) if n.lower().endswith(".gml")]
        if not tran:
            print("\nNO udx/tran/*.gml: this city has no transportation data.")
            return 0
        print(f"\ntran GML files: {len(tran)}")
        for n in tran[:10]:
            print(f"  {n}  ({z.getinfo(n).file_size / 1e6:.1f} MB)")
        if len(tran) > 10:
            print(f"  ... and {len(tran) - 10} more")
        todo = [args.gml] if args.gml else tran[:max(1, args.max_files)]
        for n in todo:
            if n not in names:
                print(f"\n!! not in the zip: {n}")
                continue
            print(f"\n--- {n} ---")
            _report_gml(z, n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

**確認すべき項目**:

1. `udx/tran/*.gml` が存在するか（都市による）。
2. `gml:posList` が 3 次元か（高さを持つか）。→ 高さ補正の可否。
3. `tran:TrafficArea` の `tran:function` に `車道` / `歩道` があるか。→ 車道面・歩道面の分離。
4. `tran:width` があるか。→ 幅の直接ソース。
5. 車線・交差点の要素名（`tran:Intersection`、`uro:*lane*` など）。→ 車線描画の可否。
6. 座標系（EPSG:6697 か平面直角か）。

---

## 3. BeamNG.Earth で利用できる情報

| PLATEAU の情報 | 用途 | 対応する既存モジュール | 優先度 |
|---|---|---|---|
| `TrafficArea` の 3D 面（車道） | **道路面の高さ**（橋・トンネル・通常区間） | [`roadz.py`](server/roadz.py:1)（新ソース `plateau`）, [`grading.py`](server/grading.py:3231), [`roads.py`](server/roads.py:7865) | **高** |
| `TrafficArea` の `tran:width` | 道路幅・車線幅 | [`roads.py`](server/roads.py:2178) `road_specs`, [`roadwidth.py`](server/roadwidth.py:1) | 高 |
| `TrafficArea` の `tran:function` | 車道 / 歩道 / 自転車道の区別 | [`sidewalks.py`](server/sidewalks.py:1), [`roads.py`](server/roads.py:1) | 高 |
| `AuxiliaryTrafficArea` | 歩道・中央分離帯・植栽帯 | [`sidewalks.py`](server/sidewalks.py:1), [`medians.py`](server/medians.py:1) | 中 |
| 車線（Lane）の幅・方向・種別 | **車線描画**（車線数・境界・進行方向） | [`roadlanes.py`](server/roadlanes.py:1), [`markings.py`](server/markings.py:139), [`roadmesh.py`](server/roadmesh.py:1) | 高 |
| `Intersection` | 交差点形状・停止線・横断歩道 | [`junctions.py`](server/junctions.py:1), [`markings.py`](server/markings.py:358) | 中 |
| `Road` の `tran:function` | 道路種別（高速 / 国道 / 県道…） | [`roads.py`](server/roads.py:1) の class 補正 | 中 |
| `dem`（地形メッシュ） | 高解像度地形（GSI との比較・補完） | [`dem.py`](server/dem.py:409) `_japan` | 低〜中 |
| `frn`（都市設備） | 標識・街灯・ベンチ | [`signs.py`](server/signs.py:1), [`furniture.py`](server/furniture.py:1) | 低 |
| `veg`（植生） | 樹木 | [`trees.py`](server/trees.py:1) | 低 |
| `luse`（土地利用） | 都市判定・地表 | [`covermap.py`](server/covermap.py:1) | 低 |

### 3.1 高さ補正の考え方（最重要）

上流 1.10.1-beta の実態:

- GSI 標高は**裸地 DTM**。橋のデッキ面・トンネル上の地面・トンネル床面が含まれない。
- 立体交差は上流の [`crossings.py`](server/crossings.py:36) が既に解いています。
  [`enable_for_dem()`](server/crossings.py:36) が GSI の裸地 DTM で立体交差ソルバを有効化し、
  [`solve()`](server/crossings.py:95) が橋と下の道路を一つの高さ問題として解きます。
  **PLATEAU で置き換える対象ではなく、既存資産です。**
- [`grading.Plan`](server/grading.py:782) は上流で `rank` / `open_tunnel` を持ち、
  「トンネル計画が上の道路を引っ張る」問題には別解（`open_tunnel`）があります。
- 高さの参照経路は既に配線済みです:
  [`grading.Grader._obs()`](server/grading.py:3231)（地上 level 0）、
  [`_observed_lift()`](server/grading.py:3335)（橋 level 1）、
  [`roads.BridgeProfiles._observed()`](server/roads.py:7865)（デッキ）、
  [`roads.TunnelProfiles._observed_floor()`](server/roads.py:8930)（トンネル床 level -1）。
  これらはすべて [`roadz.PROVIDER`](server/roadz.py:84) の
  [`RoadZ.observed()`](server/roadz.py:1805) を読みます。

したがって PLATEAU の役割は、**`roadz` の新ソース `"plateau"` として level 0 / 1 / -1 の高さを供給し、
既存の trusted height の経路を良くすること**です。`grading` / `roads` / `crossings` のロジックは変更しません。

- 通常区間: `TrafficArea` の面高さを level 0 として供給。
- 橋: デッキ面の高さを level 1 として供給（`BridgeProfiles` が読む）。
- トンネル: 床面高さを level -1 として供給（`TunnelProfiles` が読む）。
- 立体交差: [`crossings.solve()`](server/crossings.py:95) は measured deck を既に使う
  （[`test_roadz.py`](server/tests/test_roadz.py:465)）。

**地形（terrain）には適用しない**こと。橋の下の地面をデッキ高さに上げてはいけません。
あくまで「道路計画の高さ」に使います。

### 3.2 車線描画の考え方

現状は OSM の `lanes` / `turn:lanes` / `width` から車線を推定しています
（[`roadlanes.py`](server/roadlanes.py:1), [`markings.lane_plan()`](server/markings.py:139)）。
PLATEAU の車線情報があれば、以下を上書き・補強できます。

- 車線数（`lanes`）
- 車線幅（`tran:width` / Lane の幅）
- 進行方向（一方通行か、上下線の分離）
- 車線境界の位置（正確なオフセット）
- 歩道・自転車道の有無と幅

ただし PLATEAU の道路と Overture の道路は**ジオメトリが一致しない**ため、
「近傍・重なりでマッチング → 一致した道路だけ上書き」という設計にします。

---

## 4. 既存アーキテクチャとの対応

### 4.1 データの流れ（現状）

```
PLATEAU zip
  └─ plateau_converter.py (udx/bldg のみ)
       └─ plateau_data/<z>/<x>/<y>.json.gz
            └─ plateau_layer.py (建物)
                 └─ mapdata.py _decoded_layer (buildings)
                      └─ buildings.py
```

### 4.2 データの流れ（追加後）

```
PLATEAU zip
  ├─ plateau_converter.py (udx/bldg)  ── 既存
  └─ plateau_converter.py (udx/tran)  ── 追加
       └─ plateau_data/<z>/<x>/<y>.roads.json.gz
            └─ plateau_roads.py (新規: tran → roadz.Lines の行)
                 └─ roadz.py のソース "plateau"
                      └─ RoadZ.observed()  ── 既存の trusted height 経路
                           ├─ grading.Grader._obs() / _observed_lift()
                           ├─ roads.BridgeProfiles._observed()
                           └─ roads.TunnelProfiles._observed_floor()
```

車線・幅・歩道（Phase 2）は、同じ `plateau_roads.py` から
`roadlanes.py` / `markings.py` / `roads.py` / `sidewalks.py` / `medians.py` へ供給します。

### 4.3 キャッシュとバージョン

- **`roadz.VERSION` を上げる**（[`roadz.py`](server/roadz.py:71)）。セルのフォルダ名
  `<cache>/roadz/v<VERSION>/<source>/<z>/<x>/<y>.npz` が変わるため、古いセルと混ざりません。
- **`plancache` のキーにタグを足す**。[`hk_tags()`](server/roadz.py:330) と同型のタグ（例 `"plateau1"`）を
  [`plancache._revisit_key()`](server/plancache.py:256) に足します。忘れると PLATEAU 高さで作った計画が
  PLATEAU 無しの環境で再利用されます。
- **`worldbundle.py` のフィールド検証**（[`fields`](server/worldbundle.py:284) /
  [`optional`](server/worldbundle.py:285)）に新属性を足す（plan メタデータを増やす場合）。
- **`mapdata.versions()`**（[`mapdata.py`](server/mapdata.py:667)）は dict 組み立て方式なので、
  キーは 1 行追加する形にします（例 `v["plateau_roads"] = ...`）。
- `tran` の変換を追加したら **`manifest.json` の version を上げる**
  （[`install_city.py`](japan/install_city.py:143)）。
- [`plancache.PLANS_FORMAT`](server/plancache.py:88) は 66。計画の作り方が変わるならここも上げます。

---

## 5. 実装計画

### Phase 0: 調査と変換パイプライン

**目的**: `udx/tran` を per-cell の軽量データに変換する。

1. `japan/probes/plateau_tran_probe.py` を作成し、インストール済み zip で実行。
   §2.3 の確認項目を埋める。
2. [`plateau_converter.py`](japan/plateau_converter.py:120) に `convert_tran_zip(zip_path)` を追加。
   - `udx/tran/*.gml` を読む。
   - `tran:Road` / `tran:TrafficArea` / `tran:AuxiliaryTrafficArea` / `tran:Intersection` を抽出。
   - 3D 座標（lat, lon, height）を保持する。既存の
     [`_poslist_to_ring()`](japan/plateau_converter.py:48) は高さを捨てるので、tran 用に高さ付きの
     パーサを別に持つ。
   - `tran:function` を正規化コードへ（`road` / `sidewalk` / `cycleway` / `tram` / `other`）。
   - 車線・交差点要素があれば抽出。
3. `split_tran_by_cell()` を追加し、`plateau_data/<z>/<x>/<y>.roads.json.gz` に書き出す。
   出力スキーマ（案）:

   ```json
   {
     "roads": [
       {"id": "...", "class": "motorway", "width": 12.0,
        "line": [[lon, lat, z], ...]}
     ],
     "surfaces": [
       {"id": "...", "road_id": "...", "function": "road", "width": 12.0,
        "polygon": [[lon, lat, z], ...]}
     ],
     "lanes": [
       {"id": "...", "road_id": "...", "width": 3.5, "direction": "forward",
        "type": "through", "line": [[lon, lat, z], ...]}
     ],
     "intersections": [
       {"id": "...", "polygon": [[lon, lat, z], ...], "roads": ["..."]}
     ]
   }
   ```

4. [`install_city.py`](japan/install_city.py:1) を拡張し、`tran` も変換・manifest 更新。
5. 変換結果の統計（道路数・面数・車線数・3D か）を manifest に記録。

**完了条件**: 福岡・宗像の zip から `roads.json.gz` が生成され、プローブで 3D 座標と
`tran:function` が確認できる。

### Phase 1: 高さ補正（最優先）— `roadz` ソース `plateau`

**目的**: トンネル坑口の急坂・立体交差の沈下を、PLATEAU 道路面の高さで直す。
立体交差そのものは上流の [`crossings.py`](server/crossings.py:36) が解決済みなので、
PLATEAU は **`roadz` の新ソースとして trusted height を供給する**。

1. `japan/plateau_roads.py` を新規作成。
   - `has_data(key)` / `load(key)`（per-cell、キャッシュ付き）。
   - `lines(key)` → [`roadz.Lines`](server/roadz.py:424) の行
     `[(lonlat (k, 2), z (k,), level, ref, name)]` を返す。level は 橋=1 / 地上=0 / トンネル=-1。
   - 高さの補間・マッチング・データム合わせは `roadz` の既存機構に任せる（自前で持たない）。
2. [`roadz.py`](server/roadz.py:1) にソース `"plateau"` を追加。触るのは 4 か所だけ:
   - [`sources_at()`](server/roadz.py:314): 日本の bounds で `"plateau"` を返す。
   - [`_path()`](server/roadz.py:764): セルのフォルダ名の特別扱い（必要なら）。
   - [`lines()` の dispatch dict](server/roadz.py:829): `"plateau": self._plateau` を追加。
   - [`DEFERRED`](server/roadz.py:157): PLATEAU は LiDAR ではないので**入れない**（待ち合わせ対象外）。
3. `netfetch` のポリシー（[`POLICIES`](server/netfetch.py:189)）と
   [`credits.py`](server/credits.py:121) に PLATEAU のホスト・クレジットを追加。
4. [`plancache`](server/plancache.py:256) のキーに `"plateau1"` タグを追加。
5. **`grading` / `roads` / `crossings` には触らない**。高さの参照経路は既に配線済み:
   [`Grader._obs()`](server/grading.py:3231)、[`_observed_lift()`](server/grading.py:3335)、
   [`BridgeProfiles._observed()`](server/roads.py:7865)、
   [`TunnelProfiles._observed_floor()`](server/roads.py:8930)。

**完了条件**: 岡垣周辺（33.82544 N, 130.60710 E）で、トンネル坑口の前後が滑らかにつながり、
立体交差の道路が沈まない。PLATEAU データが無いセルは従来通り。

### Phase 2: 車線・幅・歩道

**目的**: PLATEAU の車線・幅・歩道情報で描画を補強する。

> **前提**: [`lanesections`](server/lanesections.py:28)（PR #880）と
> [`roads.WIDTH_MODEL_ON`](server/roads.py:3356) の優先順位を決めてから着手する。
> PLATEAU の `tran:width` を OSM / lanesections のどちらより優先するかを先に決める。

1. [`roadlanes.py`](server/roadlanes.py:1) に PLATEAU 車線の証拠を追加。
   - `match()` で一致した道路だけ、車線数・幅・方向を上書き。
   - OSM タグより PLATEAU を優先するかは設定で切替（`BNE_PLATEAU_LANES`）。
2. [`markings.lane_plan()`](server/markings.py:139) に PLATEAU の車線境界オフセットを渡せるようにする。
3. [`roads.road_specs()`](server/roads.py:2178) の幅に `tran:width` を反映。
4. [`sidewalks.py`](server/sidewalks.py:1) に `AuxiliaryTrafficArea`（歩道）の幅・有無を反映。
5. [`medians.py`](server/medians.py:1) に中央分離帯の情報を反映（あれば）。

**完了条件**: PLATEAU 収録都市で、車線数・幅・歩道が OSM 推定より正確になる。
未収録地域は従来通り。

### Phase 3: 交差点・その他

1. `Intersection` から交差点形状・停止線・横断歩道を補強
   （[`junctions.py`](server/junctions.py:1), [`markings.py`](server/markings.py:358)）。
2. `Road` の `tran:function` で道路種別を補正（[`roads.py`](server/roads.py:1) の class）。
3. 余力があれば `frn`（標識・街灯）、`veg`（樹木）、`dem`（地形）を検討。

### Phase 4: テスト・検証

1. 変換テスト: `japan/tests/test_plateau_tran.py`
   - サンプル GML → `roads.json.gz` のスキーマ。
   - 3D 座標の保持。
   - `tran:function` の正規化。
2. 高さ補正テスト: [`server/tests/test_roadz.py`](server/tests/test_roadz.py:465) に追加。
   - PLATEAU ソースの `Lines` が level 0 / 1 / -1 を返す。
   - `RoadZ.observed()` が PLATEAU 高さを返し、データ無しは従来通り。
   - 地形は変わらない。
3. 車線テスト: `server/tests/test_roadlanes.py`（新規 or 既存）。
   - PLATEAU 車線が OSM より優先される。
4. 回帰: 岡垣のトンネル坑口・立体交差。
5. ベンチマーク: 福岡・宗像で道路タイル生成時間を計測。

---

## 6. 具体的な変更ファイル一覧

| ファイル | 変更内容 |
|---|---|
| `japan/probes/plateau_tran_probe.py` | 新規（§2.3 のプローブ） |
| `japan/plateau_converter.py` | `convert_tran_zip()`, `split_tran_by_cell()` 追加 |
| `japan/install_city.py` | `tran` 変換と manifest 記録 |
| `japan/plateau_roads.py` | 新規（tran → `roadz.Lines` の行） |
| `japan/plateau_layer.py` | 変更なし（建物） |
| `server/roadz.py` | ソース `"plateau"` 追加（`sources_at` / `_path` / `lines` dispatch / `DEFERRED`） |
| `server/netfetch.py` | PLATEAU ホストのポリシー |
| `server/credits.py` | PLATEAU のクレジット（`roadz:plateau`） |
| `server/plancache.py` | キーに `"plateau1"` タグ |
| `server/mapdata.py` | `versions()` に 1 行追加（必要なら） |
| `server/worldbundle.py` | plan メタデータを増やす場合のみ `fields` / `optional` |
| `server/grading.py` | **変更不要**（`_obs` / `_observed_lift` が既に `roadz` を読む） |
| `server/roads.py` | **変更不要**（`BridgeProfiles` / `TunnelProfiles` が既に `roadz` を読む） |
| `server/crossings.py` | **変更不要**（上流の既存資産） |
| `server/roadlanes.py` | PLATEAU 車線の証拠（Phase 2） |
| `server/markings.py` | `lane_plan()` に PLATEAU 車線境界（Phase 2） |
| `server/sidewalks.py` | `AuxiliaryTrafficArea` の歩道（Phase 2） |
| `server/medians.py` | 中央分離帯（Phase 2） |
| `CHANGELOG.md` | 変更履歴 |

---

## 6.5 実装配置の方針: server 直修改 vs プラグイン

### 調査結果

- このリポジトリに**汎用の Python プラグイン機構は存在しない**。`plugin` は BeamMP サーバープラグイン
  （Lua、[`beammp/Server/BeamNGEarth/main.lua`](beammp/Server/BeamNGEarth/main.lua:1)）を指し、`add-ons` は
  MOD / コンパニオンプログラム（[`server/addons.py`](server/addons.py:1)）を指す。どちらもデータソース拡張用ではない。
- [`japan/EJ_PLAN.md`](japan/EJ_PLAN.md:5) は「実装方式は**データソース追加方式**（ポルトガル独自オルソの先例に倣う）。
  プラグイン機構は不要」と明記し、§1 でも「データソース拡張に add-ons は使わない」としている。
- 既存の地域データソースは次のパターン:
  - プロバイダ本体は `japan/` に置く（[`gsidem.py`](japan/gsidem.py:1), [`plateau_layer.py`](japan/plateau_layer.py:1)）。
  - `server/` 側は `sys.path` 追加 + `try/except ImportError` で**任意インポート**し、小さなフックだけを持つ
    （[`dem.py`](server/dem.py:409) の `_japan()`、[`mapdata.py`](server/mapdata.py:86) の `_plateau_layer`）。
  - モジュールが無ければ `None` で no-op。サーバーは動き続ける。
  - `BNE_*` 環境変数で opt-in（`BNE_GSI`, `BNE_LIDARBC` など）。
  - キャッシュキーにプロバイダの version を含める（`dem.source_key()`, `mapdata.versions()`）。
- opt-in 機能（フランス道路・家屋、EU ガードレール、方向標識）は**server モジュール + `ON` フラグ**で実装され、
  別プラグインファイルではない（[`franceroads.py`](server/franceroads.py:1), [`francehouses.py`](server/francehouses.py:1),
  [`euguardrails.py`](server/euguardrails.py:1), [`dirsigns.py`](server/dirsigns.py:1)）。

### 推奨: ハイブリッド（既存パターン踏襲）

1. **変換・データアクセスは `japan/`**
   - `japan/plateau_converter.py`（tran 変換）
   - `japan/plateau_roads.py`（tran → `roadz.Lines` の行）
   - 自己完結・任意・単体テスト可能。
2. **統合は `roadz` のソース 1 つに閉じる**
   - [`roadz.py`](server/roadz.py:1) の `sources_at` / `_path` / `lines` dispatch / `DEFERRED` の 4 か所。
   - [`netfetch.py`](server/netfetch.py:189) のポリシー、[`credits.py`](server/credits.py:121) のクレジット、
     [`plancache.py`](server/plancache.py:256) のタグ。
   - `grading` / `roads` / `crossings` は**変更しない**（既に `roadz.PROVIDER` を読む）。
   - モジュールが無ければ no-op、`BNE_ROADZ=off` で無効。
3. **汎用プラグイン機構は作らない**
   - 現時点で第三者が Python プラグインを差し込む要件が無い。
   - 汎用ローダはセキュリティ面・互換性・テスト負担を増やし、既存の「データソース追加方式」から逸脱する。
   - 将来必要になったら、別途設計ドキュメントとレビューで導入する。

### 理由

- PLATEAU tran は GSI DEM のような「タイルを差し替えるだけ」のデータソースではないが、
  **道路高さの供給**は `roadz` のソースという既存の口にそのまま乗る。`roadz` は per-cell npz、
  レベル（橋 / 地上 / トンネル）、マッチング、データム合わせ、`observed()` を既に持つ。
- 別レジストリ（`roadheight` など）を新設すると `roadz` と機能が重複し、回帰リスクが上がる。
- server 直修改を全部 japan に移すと、grading/roads の内部構造に依存した巨大なモンキーパッチになり、
  上流の変更に弱い。
- 逆に全部 server に書くと、日本固有ロジックがコアに混入し、他地域の回帰リスクが上がる。
- 既存の `gsidem` / `plateau_layer` と同じ形にすることで、レビュー・テスト・キャッシュ無効化の作法を共有できる。

### 環境変数

- `BNE_ROADZ`: `roadz` 全体の on/off（既存。`off` で PLATEAU ソースも無効）
- `BNE_PLATEAU_ROADS`: PLATEAU ソースの on/off（既定: モジュールとデータがあれば on）
- `BNE_PLATEAU_LANES`: 車線上書きの on/off（既定 off、段階導入）
- `BNE_PLATEAU_DEBUG`: マッチング・高さのログ

### 判断のまとめ

| 選択肢 | 評価 |
|---|---|
| server/*.py を直接大きく変更 | ✗ 日本固有ロジックがコアに混入、回帰リスク大 |
| 汎用プラグイン機構を新設して japan に全部置く | ✗ 既存方針に反する、過剰設計、セキュリティ・テスト負担 |
| **japan にロジック + `roadz` のソース 1 つ（推奨）** | ✓ 既存の roadz 機構に乗る、保守的、フォールバック容易 |

---

## 7. リスク・制約

| リスク | 影響 | 対策 |
|---|---|---|
| PLATEAU は都市単位で全国未収録 | 多くの地域で使えない | データがあるセルだけ適用。無ければ GSI/Overture にフォールバック |
| `tran` が無い都市・年度がある | 道路ネットワークが使えない | プローブで確認。無ければ Phase 1 をスキップ |
| スキーマが都市・年度で異なる | 変換が壊れる | 要素名・名前空間を柔軟に。プローブで実データ確認 |
| 座標系が EPSG:6697 でない場合 | 位置ずれ | 平面直角座標系の変換を実装（`pyproj` は使わず自前 or 既存 `geodesy`） |
| PLATEAU と Overture の道路が一致しない | 誤った上書き | 近傍・重なり・方向でマッチング。閾値を保守的に |
| データ量が大きい | 変換・ロードが遅い | per-cell 分割、必要な面だけ、キャッシュ |
| 高さを地形に適用してしまう | 橋の下が盛り上がる | **道路計画のみ**に適用。地形は DEM のまま |
| `roadz` と機能が重複する | 二重実装・回帰 | `roadz` のソースとして実装し、`roadheight` のような別レジストリを作らない |
| ライセンス・クレジット | 利用条件違反 | PLATEAU のクレジット表示（既存 [`credits.py`](server/credits.py:109)） |
| パフォーマンス | 道路タイル生成が遅くなる | セル単位ロード、ワーカープロセスで共有、ベンチマーク |

---

## 8. 参考リンク

- PLATEAU 公式: <https://www.mlit.go.jp/plateau/>
- PLATEAU 学習コンテンツ（道路）: <https://www.mlit.go.jp/plateau/learning/tpc03-1/>
- PLATEAU SDK for Unity — RoadNetwork:
  <https://project-plateau.github.io/PLATEAU-SDK-for-Unity/manual/RoadNetwork.html>
- PLATEAU オープンデータ: <https://www.mlit.go.jp/plateau/opendata/>
- 既存の日本プロバイダ計画: [`japan/EJ_PLAN.md`](japan/EJ_PLAN.md:1)
- 既存の建物取り込み: [`japan/plateau_layer.py`](japan/plateau_layer.py:1)

---

## 9. 実装エージェントへの指示

1. **最初に §2.3 のプローブを実行**し、実データのスキーマを確認する。
   - `udx/tran` の有無、3D 座標、`tran:function`、車線・交差点要素。
2. 確認結果をこのドキュメントの §2.1 / §2.2 に追記してから実装に入る。
3. **A（`roadz` ソース `plateau`）を先に実装**。これがユーザー報告（トンネル坑口の急坂・立体交差の沈下）に直結する。
   - 触るのは `roadz.py` の 4 か所＋`japan/plateau_roads.py`＋`credits.py`＋`plancache` のタグ。
   - `grading` / `roads` / `crossings` には触らない。
4. **B（`SOURCES` 宣言へのリファクタ）は後から**。PLATEAU 非依存・挙動不変。
5. 高さは**道路計画のみ**に使い、地形には使わない。
6. データが無いセルは必ず従来動作にフォールバックする。
7. 各 Phase の完了条件を満たしたら、テストと CHANGELOG を更新する。

---

## 10. PR 分割実装プラン（A → B）

将来、PLATEAU 絡みとそうでない部分を別々のプルリクエストとして送る前提の計画です。
**A（`roadz` ソース `plateau`）を先に実装し、B（`SOURCES` 宣言へのリファクタ）を後から**出します。
`roadheight` のような新規レジストリは作りません（`roadz` と機能が重複するため）。

### 10.1 依存関係

```mermaid
graph LR
  A[A: roadz ソース plateau] --> B[B: SOURCES 宣言リファクタ]
  A --> C[車線・幅・歩道]
  A --> D[ドキュメント・調査プローブ]
```

- A は単独でマージ可能。
- B は A の後。PLATEAU 非依存・挙動不変で、上流受け入れ用。
- 車線・幅・歩道（C）は A の後、独立。
- ドキュメント（D）は A に同梱してもよい。

### 10.2 A: `roadz` ソース `plateau`（先に実装）

**目的**: `roadz` に `"plateau"` ソースを直接追加する最小差分。
高さの参照経路（`grading` / `roads` / `crossings`）は既に配線済みなので触らない。

| ファイル | 変更内容 |
|---|---|
| `japan/plateau_roads.py` | 新規。`has_data`, `load`, `lines`（`roadz.Lines` の行） |
| `server/roadz.py` | `sources_at` / `_path` / `lines` dispatch / `DEFERRED` の 4 か所 |
| `server/netfetch.py` | PLATEAU ホストのポリシー |
| `server/credits.py` | `roadz:plateau` のクレジット |
| `server/plancache.py` | キーに `"plateau1"` タグ |
| `japan/plateau_converter.py` | `convert_tran_zip()`, `split_tran_by_cell()` |
| `japan/install_city.py` | tran 変換と manifest 記録 |
| `server/tests/test_roadz.py` | PLATEAU ソースのテスト |
| `CHANGELOG.md` | 変更履歴 |

**受け入れ条件**:
- 岡垣周辺（33.82544 N, 130.60710 E）で、トンネル坑口の前後が滑らかにつながり、立体交差の道路が沈まない。
- PLATEAU データが無いセルは従来通り。
- 高さは道路計画のみに適用され、地形は変わらない。
- `grading` / `roads` / `crossings` に差分が無い。

### 10.3 B: `SOURCES` 宣言へのリファクタ（後から）

**目的**: `roadz` のソース登録を `SOURCES` 宣言にまとめる小さなリファクタ。
PLATEAU 非依存・挙動不変で、上流に受け入れやすい形にする。

| ファイル | 変更内容 |
|---|---|
| `server/roadz.py` | `SOURCES` 宣言（bounds / fetch / path / deferred / tags）に集約。`sources_at` / `_path` / `lines` dispatch / `DEFERRED` は宣言を読む |
| `server/tests/test_roadz.py` | 既存ソースの挙動不変テスト |

**受け入れ条件**:
- 全既存テストが通り、生成物が変わらない。
- ソースの追加が宣言 1 か所で済む。
- PLATEAU に言及しない（汎用のソース登録として説明する）。

### 10.4 車線・幅・歩道（A の後、独立）

**目的**: PLATEAU の車線・幅・歩道情報で描画を補強する。

> **前提**: [`lanesections`](server/lanesections.py:28)（PR #880）と
> [`roads.WIDTH_MODEL_ON`](server/roads.py:3356) の優先順位を決めてから着手する。

| ファイル | 変更内容 |
|---|---|
| `japan/plateau_roads.py` | `lane_evidence()`, `width_at()`, `sidewalk_at()` を追加 |
| `server/roadlanes.py` | PLATEAU evidence を登録 |
| `server/markings.py` | `lane_plan` が evidence を参照 |
| `server/roads.py` | `road_specs` の幅に `tran:width` を反映 |
| `server/sidewalks.py` | `AuxiliaryTrafficArea` の歩道幅・有無 |
| `server/medians.py` | 中央分離帯（あれば） |
| `server/tests/test_roadlanes.py` | PLATEAU 車線が OSM より優先されるテスト |
| `CHANGELOG.md` | 変更履歴 |

**受け入れ条件**:
- PLATEAU 収録都市で、車線数・幅・歩道が OSM 推定より正確になる。
- 未収録地域は従来通り。
- `BNE_PLATEAU_LANES=off` で完全に従来動作。

### 10.5 ドキュメント・調査プローブ（任意）

| ファイル | 変更内容 |
|---|---|
| `japan/PLATEAU_DATA.md` | 本ドキュメント |
| `japan/probes/plateau_tran_probe.py` | §2.3 のプローブ |

A に同梱してもよい。単独 PR にする場合はドキュメントのみで、コード変更を含めない。

### 10.6 ブランチとコミット運用

| PR | ブランチ案 | 依存 |
|---|---|---|
| A | `feature/plateau-roadz-source` | なし |
| B | `refactor/roadz-sources` | A |
| 車線 | `feature/plateau-lanes` | A |
| docs | `docs/plateau-data` | A（任意） |

- A は単独でマージ可能。B は A マージ後に rebase。
- 各 PR は独立してテストが通ること。
- データ本体（`japan/plateau_data/` の大きなファイル）はコミットしない方針を確認する。
  manifest と変換スクリプトのみをコミットする。

### 10.7 上流受け入れのための注意

- A は `roadz` の既存機構（per-cell npz、レベル、マッチング、データム合わせ、`observed()`）に乗る。
  新しい高さレジストリを作らない。
- B の docstring / コメントに **PLATEAU を書かない**。汎用の「ソース登録」として説明する。
- A / B は `japan/` 配下と `roadz.py` が中心。`grading` / `roads` / `crossings` の変更は含めない。
- 既存の `roadz` / lidar / GSI の挙動を変えない。回帰テストを含める。
- 各 PR の説明に、対象地域（日本）とフォールバック（データ無しは従来通り）を明記する。

### 10.8 git ブランチ運用（推奨）

**結論: はい、git レベルでブランチを分けて開発するべきです。** ただし「A を短命に保ち、
B は A にスタックする」のが要点です。

#### ベースブランチ

- このリポジトリは `dev` ブランチへの push が自動でプレリリースビルドになります（[`README.md`](README.md:299)）。
- 機能開発は `main`（または現在のリリースベース）から `feature/*` を切る慣習があります
  （`feature/places`, `feature/airports`, `sweden-roads` など）。
- PLATEAU は実験的・地域限定なので、**`main` から切る feature ブランチ**を推奨。`dev` へは A マージ後に取り込む。

#### ブランチ構成（スタック）

```sh
# A: roadz ソース plateau（main から）
git switch main
git pull
git switch -c feature/plateau-roadz-source

# B: SOURCES 宣言リファクタ（A から）
git switch -c refactor/roadz-sources feature/plateau-roadz-source

# 車線（A から。B とは独立）
git switch -c feature/plateau-lanes feature/plateau-roadz-source
```

#### 並行開発（worktree）

B と車線を同時に触る場合は `git worktree` で作業ディレクトリを分けます。

```sh
git worktree add ../BeamNG.Earth-roadz-sources refactor/roadz-sources
git worktree add ../BeamNG.Earth-plateau-lanes feature/plateau-lanes
```

#### マージ後

```sh
# A が main にマージされたら
git switch refactor/roadz-sources
git rebase main
git switch feature/plateau-lanes
git rebase main
```

#### コミットの粒度

- A: 「tran 変換」「plateau_roads」「roadz ソース登録」「netfetch / credits」「plancache タグ」「テスト」「CHANGELOG」。
- B: 「SOURCES 宣言」「既存ソースの挙動不変テスト」。
- 車線: 「車線 evidence」「幅」「歩道」「テスト」。
- 各コミットは単体でテストが通る状態を保つ。

#### データファイル

- `japan/plateau_data/` の大きな `.json.gz` はコミットしない（[`.gitignore`](.gitignore:1) を確認）。
- manifest と変換スクリプトのみ。データはリリースアセットか別リポジトリで配布。
- 既に `plateau_data/14/` が追跡されている場合は、A で `.gitignore` を整えるか、データを外す。

#### ドラフト PR

- A を早めにドラフトで出し、CI を回す。
- B は A を base にしたドラフト PR にすると差分が読みやすい。

#### 注意

- 長命なスタックブランチはコンフリクトしやすい。A は小さく、早くマージする。
- 上流が B を受け入れない場合でも、フォーク内で A を維持できる。
- `dev` ブランチへの直接 push は避け、PR 経由にする。
