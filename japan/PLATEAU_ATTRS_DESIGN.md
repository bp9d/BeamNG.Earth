# PLATEAU の建物属性を使う — 設計書（実装引き継ぎ用）

作成 2026-12-22。対象ブランチ `japan/plateau`（作業フォルダ `C:\Users\ezaki\Work\BeamNG.Earth-plateau`）、上流 v1.11.5-beta の上。
行番号はこのブランチのこの時点のもの。実装前に必ず読み直すこと。

この文書だけで実装を始められるように書いてある。前提知識は `japan/EJ_PLAN.md` §0 と `japan/PLATEAU_DATA.md` §0。

---

## 1. 目的

PLATEAU の CityGML には、建物 1 棟ごとに「用途」「構造」「建築年」が入っている。今はどれも捨てている。
これをゲームの建物生成に渡し、街の見た目を実物に近づける。

今の変換（`japan/plateau_converter.py`）が取り出しているのは次だけ:

- 足元の形、高さ、地上階数
- LOD2 がある建物の屋根の形・屋根の高さ・段のある建物の部分（parts）
- テクスチャがある市（北九州）の屋根と壁の色

## 2. 調査でわかったこと（設計の根拠）

### 2.1 元データに何があるか（5 市の全建物を数えた）

`japan/probes/plateau_attr_stats.py <zip> <out.json>` の結果。割合は全建物に対するもの。

| 市 | 棟数 | 用途がわかる | 構造がわかる | 建築年がわかる | 階数がわかる |
|---|---|---|---|---|---|
| 福岡 2024 | 355,491 | 85 % | 85 % | **14 %** | 86 % |
| 北九州 2020 | 311,151 | 90 % | 85 %（うち 18 % は「非木造」とだけ） | 76 % | 90 % |
| 宗像 2020 | 68,199 | 86 % | 79 %（うち 18 % は「非木造」） | 77 % | 86 % |
| 熊本 2022 | 236,942 | 81 % | 81 % | 59 % | 81 % |
| 金沢 2024 | 213,878 | 81 % | 81 % | 67 % | 81 % |

用途の内訳はどの市も似ている。福岡の例: 住宅 54.6 %、不明 14.6 %、共同住宅 12.3 %、業務 4.2 %、文教厚生 3.9 %、商業 3.0 %、
店舗併用共同住宅 2.0 %、運輸倉庫 1.4 %、店舗併用住宅 1.2 %、工場 1.0 %。

コード（zip の `codelists/Building_usage.xml`、`BuildingDetailAttribute_buildingStructureType.xml`。UTF-8 で読める）:

- `bldg:usage`: 401 業務施設、402 商業施設、403 宿泊施設、404 商業系複合施設、411 住宅、412 共同住宅、413 店舗等併用住宅、
  414 店舗等併用共同住宅、415 作業所併用住宅、421 官公庁施設、422 文教厚生施設、431 運輸倉庫施設、441 工場、
  451 農林漁業用施設、452 供給処理施設、453 防衛施設、454 その他、461 不明
- `uro:buildingStructureType`: 601 木造・土蔵造、602 鉄骨鉄筋コンクリート造、603 鉄筋コンクリート造、604 鉄骨造、605 軽量鉄骨造、
  606 レンガ造・コンクリートブロック造・石造、610 非木造、611 不明
- `bldg:yearOfConstruction`: 西暦。`0001` は不明
- 熊本だけ `uro:detailedUsage` がある（422 文教厚生を学校・病院などに分けられる）。今回は使わない

### 2.2 ゲームは今、建物の種別をどう使っているか

`server/buildings.py` の `plan()`（1141 行〜）が、建物 1 棟の見た目を決める。入力は Overture の列で、
`tile_buildings()`（5514 行）が次の列だけを渡す:
`class, subtype, height, num_floors, min_height, roof_shape, roof_height, name, facade_material, facade_color,
roof_material, roof_color, roof_orientation, roof_direction, height_src, roof_rise`。

`plan()` の中で種別が効く所:

| 判定 | 条件（要点） | 効果 |
|---|---|---|
| `shop`（1203 行） | `class` が retail / commercial / supermarket / kiosk / office / hotel / civic / restaurant | 1 階が店構え。**屋根は必ず平ら** |
| `industrial`（1204 行） | `class` が industrial / warehouse / manufacture / factory / hangar、または 2500 m² 超で class なし | 階高 4.5 m、金属の壁、窓なし |
| 戸建て（1378 行 `detached_house`） | `class` が HOUSE_CLASSES（house, residential ほか）、**または 260 m² 未満で店でない** | 勾配屋根の候補 |
| `row`（1200 行） | 密集タイル（建ぺい 35 % 超）で 260 m² 未満、店以外 | 長屋扱い。屋根はほぼ平ら |
| 集合住宅 | `class == "apartments"` | 石壁・倉庫風の壁にしない |
| `modern`（1493 行） | `class` が office / commercial / hotel で 7 階以上 | ガラス張りの割合が上がる |
| `barn` / `shed` | `class` が farm_auxiliary, barn, shed, garage, roof ほか | 納屋・物置の形 |
| 教会 | `class` が church / chapel / cathedral | 身廊と尖塔 |

屋根の形は、`roof_shape` が入っていればそれを使う（1364〜1374 行）。入っていなければ予測する（1376〜1411 行）。
戸建ての予測は「地域の Style の `flat` の割合で平ら、残りを `hipped` の割合で寄棟、あとは切妻」。
日本は `STYLES["east_asia"]`（1016 行）で **`flat` = 0.35、`hipped` = 0.5**。

### 2.3 今の PLATEAU の建物はどう描かれているか

`japan/plateau_layer.py` の `_features_from_geojson()`（146 行〜）は、PLATEAU の建物を次の値で作る:
`class` = 空、`subtype` = `"building"`（Overture にない値）、`name` = 空、`facade_material` = 空。

`japan/probes/plateau_plan_probe.py` で、40〜260 m² で屋根の形がない PLATEAU の建物を `plan()` に通した結果:

| セル | 棟数 | 平らな屋根 | 切妻 | 寄棟 |
|---|---|---|---|---|
| 福岡市西部の住宅地（14/14124/6568、33.575 N 130.36 E） | 8,153 | **44 %** | 27 % | 29 % |
| 宗像・赤間（14/14134/6555、33.8087 N 130.5683 E） | 4,327 | **39 %** | 31 % | 30 %|

同じ建物に `class="house"` を付けても結果は 1 棟も変わらなかった（260 m² 未満は、もともと戸建て扱いだから）。
`class="retail"` を付けると 100 % 平らな屋根・店構えになった。

→ **種別を渡すだけでは、住宅の見た目は変わらない。住宅の屋根を実物に近づけるには、屋根の形そのものを渡す必要がある。**

### 2.4 実物の屋根の形（金沢の LOD2、約 2.4 万棟で集計）

金沢は LOD2 の範囲が広く住宅地を含む。`japan/probes/plateau_roof_by_attr.py` で、測量された屋根の形を用途・構造と突き合わせた。
大きさ: S = 40 m² 未満、M = 40〜260 m²、L = 260 m² 超。数字は %。

| 構造 | 大きさ | 棟数 | 平ら | 切妻 | 寄棟 | 片流れ | その他 |
|---|---|---|---|---|---|---|---|
| 601 木造 | M | 12,485 | **12** | 57 | 18 | 5 | 7 |
| 605 軽量鉄骨 | M | 354 | 23 | 40 | 20 | 10 | 7 |
| 611 不明 | M | 1,777 | 24 | 47 | 14 | 10 | 5 |
| 604 鉄骨 | M | 2,169 | **52** | 19 | 9 | 17 | 2 |
| 603 鉄筋コンクリート | M | 993 | **57** | 19 | 9 | 14 | 1 |
| 601 木造 | L | 305 | 44 | 40 | 10 | 1 | 5 |
| 603 鉄筋コンクリート | L | 406 | **79** | 12 | 7 | 1 | 1 |
| 604 鉄骨 | L | 213 | **80** | 9 | 5 | 5 | 0 |

用途別（M）: 住宅で木造 12、住宅で鉄骨 41、住宅で RC 53、共同住宅で木造 13、共同住宅で RC 71、共同住宅で鉄骨 72、
店舗併用住宅で木造 13、商業で木造 13、商業で鉄骨 53（どれも平らな屋根の %）。

**屋根の形を決めるのは用途ではなく構造。** 木造なら用途が店でも共同住宅でも 12〜13 % しか平らでない。
建築年による差は小さい（木造住宅の平らな屋根: 1920 年代 9 % → 2000 年代 19 %）。

注意: これは金沢（雪国、瓦屋根の町）の数字。九州の広い LOD2 の標本は手元にない（福岡の LOD2 は都心だけ）。
九州は寄棟がもっと多い可能性がある。値は 1 か所の表にまとめ、ゲームで見て調整できるようにする。

### 2.5 PLATEAU で置き換えるときに捨てている Overture の情報

`load_and_merge_plateau_buildings()`（238 行〜）は、中心が PLATEAU の建物の**外接箱**に入る Overture の建物を捨てる。
捨てられる建物の種別・名前を `japan/probes/plateau_overture_class.py` で数えた:

| セル | 捨てる Overture | 種別がわかっている | 名前がある |
|---|---|---|---|
| 博多駅（14/14127/6567） | 6,516 | 2,565（39 %） | 209 |
| 小倉駅（14/14148/6551） | 3,771 | 228（6 %） | 255 |
| 宗像・赤間（14/14134/6555） | 1,995 | 49（2.5 %） | 42 |
| 福岡市西部（14/14124/6568） | 10,714 | 9,056（85 %、うち house 6,307） | 65 |

Overture にしかない細かい種別がある: `train_station`, `school`, `college`, `hospital`, `parking`, `roof`, `garage`, `warehouse`,
`sports_hall`, `kindergarten`, `church`, `hotel`, `post_office` など。`plan()` が特別に扱うもの（parking → 立体駐車場、
roof / garage → 物置や屋根だけ、hangar、church）も含まれる。
屋根の形・色・材質が入っている建物はごく少ない（1 セルに数棟）が、OSM で丁寧に描かれたランドマークである可能性が高い。

---

## 3. 決めたこと

1. **変換は「取り出すだけ」、解釈は読み込み側。** `plateau_converter.py` は PLATEAU のコードをそのまま GeoJSON に書く。
   `plateau_layer.py` が Overture の語彙に直す。対応表を変えても再変換は要らない（キーを上げるだけ）。
2. **上流の `plan()` は変えない**（段階 A〜C）。`plateau_layer.py` が、`plan()` が読む列（`class`, `subtype`, `name`,
   `roof_shape`）に値を入れる。日本の外は何も変わらない。
3. **構造を `facade_material` に入れない。** 理由は §6.1。構造は屋根の形の予測にだけ使う。
4. **屋根の形は、構造と大きさごとの実測の割合で、建物の id から決定的に選んで `roof_shape` に入れる。**
   LOD2 で測った屋根がある建物は今までどおり測った値を使う。
5. 機能ごとにスイッチを付け、キャッシュのキーに入れる（§5.5）。

## 4. 段階

| 段階 | 内容 | 上流ファイルの変更 | 再変換 |
|---|---|---|---|
| **A** | 変換で用途・構造・建築年を取り出す | なし | **5 市とも必要** |
| **B** | 用途 → `class` / `subtype`、Overture の種別・名前・屋根の情報の引き継ぎ | `mapdata.py` の自前フック 1 行 | 不要 |
| **C** | 構造と大きさから `roof_shape` を入れる | なし | 不要 |
| D | 建築年を `plan()` の年代ルールに渡す | `buildings.py` に 2 行 | 不要 |
| E | 日本の Style（屋根と壁の色・材質） | `buildings.py` | 不要 |

A → B → C の順に実装し、それぞれコミットする。D と E は §7 に方針だけ書く。E はゲームで見ながら決める値が多いので、
A〜C をユーザーがゲームで確認してから始める。

---

## 5. 実装

### 5.1 段階 A: 変換（`japan/plateau_converter.py`）

`_building_feature()`（210 行）の `props` に 3 つ足す。値がわからないときはキーを書かない。

| キー | 元 | 型 | 書かない条件 |
|---|---|---|---|
| `usage` | `bldg:usage` | int | 要素がない、数字でない、461 |
| `structure` | `bldg:Building` の下の `uro:buildingDetailAttribute/uro:BuildingDetailAttribute/uro:buildingStructureType` | int | 要素がない、数字でない、611 |
| `year` | `bldg:yearOfConstruction` | int | 1800〜2100 の外（`0001` を含む） |

実装の注意:

- `uro:` の名前空間は市によって違う（i-UR 1.4 / 1.5 / 2.0 / 3.x）。名前空間 URI を決め打ちしない。
  建物の子孫を回し、タグのローカル名（`}` の後ろ）が `buildingStructureType` の最初の要素を使う。
  その探索は `bldg:Building` 1 棟の中だけで行う（`bldg:BuildingPart` を持つ建物でも、建物自身の値が先に出る）。
- 453（防衛）と 454（その他）はそのまま書く。解釈は読み込み側。
- `install_city.py` は変えない。市ごとに版が 1 上がる今の動きのまま。
- 既存のキー（`id`, `height`, `num_floors`, `roof_shape`, `roof_height`, `roof_color`, `facade_color`, `parts`）は変えない。

再変換（メインの作業フォルダ `C:\Users\ezaki\Work\BeamNG.Earth` で。zip と `plateau_data/` はそこにしかない。
`plateau_data/` は git 管理外。1 市あたり数分〜十数分かかるので、バックグラウンドで実行する）:

```powershell
foreach ($c in @(
  @("40130_fukuoka-shi_city_2024_citygml_2_op.zip", "fukuoka"),
  @("40220_munakata-shi_city_2020_citygml_7_op.zip", "munakata"),
  @("40100_kitakyushu-shi_city_2020_citygml_7_op.zip", "kitakyushu"),
  @("43100_kumamoto-shi_city_2022_citygml_4_op.zip", "kumamoto"),
  @("17201_kanazawa-shi_city_2024_citygml_1_op.zip", "kanazawa"))) {
  .\.venv\Scripts\python.exe japan\install_city.py "japan\plateau\$($c[0])" --name $c[1]
}
```

市の名前は `install_city.py --list` で今の登録名を確かめ、同じ名前を使う（違う名前だと二重に登録される）。
変換するコードは `japan/plateau` ブランチのものを使う。メインの作業フォルダは `japan/test` なので、
段階 A をコミット → `japan/test` に取り込み → 再変換、の順にする（手順はメモリの japan-branch-workflow）。
再変換の前に `japan/plateau_data/` を別名でコピーしておく（やり直せるように）。

確認: 変換後、`plateau_data` の全建物で `usage` / `structure` / `year` を持つ割合を数え、§2.1 の表と 1 ポイント以内で合うこと。

### 5.2 段階 B-1: 用途 → `class` / `subtype`（`japan/plateau_layer.py`）

新しい関数 `_usage_class(usage, structure)` → `(class, subtype)`。対応表は定数 `USAGE_CLASS` にまとめる。

| 用途 | `class` | `subtype` | `plan()` での結果 |
|---|---|---|---|
| 411 住宅 | `house` | `residential` | 戸建て |
| 412 共同住宅、構造が 601 / 605 | `residential` | `residential` | 木造アパート。大きくても住宅の扱い |
| 412 共同住宅、それ以外 | `apartments` | `residential` | 集合住宅 |
| 413 店舗等併用住宅 | `retail` | `commercial` | 1 階が店 |
| 414 店舗等併用共同住宅 | `apartments` | `residential` | 集合住宅（密集地の 6 階以上は `plan()` が 1 階を店にする） |
| 415 作業所併用住宅 | `house` | `residential` | 戸建て |
| 401 業務施設 | `office` | `commercial` | 1 階が店構え、7 階以上はガラス張りが増える |
| 402 商業施設 | `retail` | `commercial` | 1 階が店 |
| 403 宿泊施設 | `hotel` | `commercial` | 同上 |
| 404 商業系複合施設 | `commercial` | `commercial` | 同上 |
| 421 官公庁施設 | `government` | `civic` | 特別な扱いなし（一般の建物） |
| 422 文教厚生施設 | 空 | `civic` | 同上（学校・病院・寺社が混ざるので種別は付けない） |
| 431 運輸倉庫施設 | `warehouse` | `industrial` | 倉庫 |
| 441 工場 | `industrial` | `industrial` | 工場 |
| 451 農林漁業用施設 | `farm_auxiliary` | `agricultural` | 納屋 |
| 452 供給処理施設 | `industrial` | `industrial` | 工場 |
| 453, 454, なし | 空 | 空 | 今までどおり |

木造の店舗併用住宅も `retail`（2026-12-22 ユーザー了承）。屋根の形は §5.4 で渡すので、店構えのまま勾配屋根になる。

`_features_from_geojson()` の変更:

- `class`: 今の `p.get("class")` が空のとき `_usage_class()` の値。
- `subtype`: 今の一律 `"building"` をやめ、`_usage_class()` の値（なければ空）。
  `"building"` は Overture にない値で、`plan()` の 1193 行（`subtype in ("", "residential")`）で住宅と見なされない原因になる。
- 新しい列 `_usage`, `_structure`, `_year`（float32、不明は NaN）を足す。段階 C・D と検証用。
  `mapgeom.concat` は片方にない列を NaN で埋める（`server/mapgeom.py` の `concat`）ので、Overture 側に列がなくてよい。

### 5.3 段階 B-2: Overture の情報の引き継ぎ（`japan/plateau_layer.py`）

`load_and_merge_plateau_buildings()` で、Overture の建物を捨てる前に、対応する PLATEAU の建物へ値を移す。

**対応の決め方**（新しい関数 `_match(existing, feats, frame)` → PLATEAU の行ごとの Overture の行番号、なければ -1）:

1. Overture の建物の中心（`outer_centres`）が PLATEAU の建物の**外周の多角形の中**にあること（外接箱ではない。
   L 字の建物の箱に隣の物置が入るのを防ぐ）。候補の絞り込みは今の `_covered` と同じ 50 m 格子でよい。
2. 面積の比（Overture ÷ PLATEAU）が 0.4〜2.5 であること。
3. 候補が複数なら、面積が PLATEAU に最も近いもの。

捨てる・残すの判定（`_covered`、外接箱）には 2 つ例外を足した（2026-12-22、`BNE_PLATEAU_INHERIT` で一緒に切れる）:

- `_uncovered`: 中心がどの PLATEAU の外周にも入らず、面積の 3 割未満しか重ならない建物は残す。箱だけの判定では、
  都心の 1 セルで 38〜117 棟（最大 1,300 m²）が代わりなしに消えていた。
- `_detailed`: Overture が部分（`has_parts`）で描いていて、PLATEAU では部分のない外形 1 つだけの建物は、Overture を残す。
  PLATEAU 側が部分ごとに別の建物になっている場合（大半）は PLATEAU のまま。ドームは Overture の外形に PLATEAU の高さで描く
  （`buildings.DOME_SURVEYED_HW`。PayPay ドームは 65,000 m²・高さ 85 m の箱になっていた）。

**移す値**（PLATEAU 側が空のときだけ。PLATEAU の値を上書きしない）:

| 列 | 条件 |
|---|---|
| `name` | Overture にあれば必ず |
| `class`, `subtype` | 下の優先順位 |
| `roof_shape`, `roof_height`, `roof_direction`, `roof_orientation` | PLATEAU の `roof_shape` が空で、Overture の `roof_shape` があるとき、4 つまとめて |
| `roof_material`, `roof_color`, `facade_material`, `facade_color` | PLATEAU 側が空で Overture にあるとき、それぞれ |

**種別の優先順位**:

1. Overture の `class` が「細かい種別」のとき → Overture の `class` と `subtype`。
   「細かい種別」= 空でなく、次の「大まかな種別」に入らないもの:
   `yes, residential, house, detached, apartments, commercial, retail, office, industrial, public, civic`
   （定数 `GENERIC_CLASSES`）。
2. PLATEAU の用途がわかるとき → §5.2 の表。
3. Overture の `class` か `subtype` が空でないとき → Overture の値。
4. どちらもなければ空。

物置の類（`roof, shed, garage, garages, carport, parking, hut, cabin, greenhouse` など、`buildings.SHED_CLASSES` と
`GREENHOUSE_CLASSES`）は、対応を間違えると家が物置として描かれる。この類を引き継ぐのは面積比 0.6〜1.6 のときだけにする。

**確認が要ること（実装前に調べる）**: Overture の `building_parts` 層は、`building_id` で Overture の建物を指す。
その建物を PLATEAU で置き換えると、parts がどう描かれるか（宙に浮く、二重になる、消える）を調べる。
調べる場所: 福岡タワー（33.5933, 130.3515）、博多駅、小倉城（33.8845, 130.8741）。
`buildings.tile_buildings()` の parts の扱いは 5560〜5700 行。問題があれば、この文書に追記してユーザーに報告する（勝手に直さない）。

### 5.4 段階 C: 屋根の形（`japan/plateau_layer.py`）

`_features_from_geojson()` の後、引き継ぎ（§5.3）の後に、`roof_shape` がまだ空の建物へ形を入れる。

**対象**: 次を全部満たす建物。

- `roof_shape` が空（LOD2 の測った形がない。Overture からの引き継ぎもない）
- `roof_height` が NaN、`parts` がない（LOD2 があって「複合形状」と判定された建物は対象外。今までどおり予測に任せる）
- 面積が 40 m² 以上 600 m² 以下で、外接箱の長辺が 100 m 未満（40 m² 未満は `plan()` が物置として扱う。上限は §6.3 の理由）
- `class` が物置・工場・倉庫・納屋・教会の類でない（`SHED_CLASSES`, `INDUSTRIAL_CLASSES`, `BARN_CLASSES`, `CHURCH_CLASSES`,
  `GREENHOUSE_CLASSES`, `parking`）
- 店の類（`buildings.SHOP_CLASSES`）も対象に**含める**（2026-12-22 訂正）。`plan()` は屋根の形がない店を必ず平らにするが、
  形を渡せば店構えのまま勾配屋根にする。対象外にすると、木造の店・事務所（実測で平らは 13 %）が全部平らになる
- 構造がわかる（`_structure` が NaN でない）。不明の建物は今までどおり `plan()` の予測

**平らな屋根の割合**（定数 `ROOF_FLAT`、§2.4 の実測を丸めたもの）:

| 構造 | M（40〜260 m²） | L（260〜600 m²） |
|---|---|---|
| 601 木造 | 0.12 | 0.45 |
| 605 軽量鉄骨 | 0.22 | 0.45 |
| 604 鉄骨 | 0.52 | 0.80 |
| 603 鉄筋コンクリート、602 鉄骨鉄筋コンクリート、606 | 0.57 | 0.80 |
| 610 非木造（北九州・宗像の 18 %。軽量鉄骨の家と RC が混ざる） | 0.40 | 0.80 |

**高い建物**（定数 `ROOF_FLAT_TALL`、2026-12-22 追加）: 上の割合は少なくとも次の値にする。4 階以上は構造を問わず 0.95、
3 階は木造・軽量鉄骨以外で 0.88。階数が不明なら高さ ÷ 3.3 m。根拠は福岡・北九州の LOD2（木造以外の約 2,000 棟）:
平らな屋根は 3 階 88 %、4〜5 階 94 %、6 階以上 96 %（RC）。金沢の 3〜5 階は 60 % 前後で、九州には合わない。

平らでない屋根のうち、寄棟の割合は一律 0.25（定数 `ROOF_HIPPED`）、残りは切妻。片流れ・その他は切妻と寄棟に含める
（片流れを入れると `plan()` が外形どおりの屋根を作る別の経路に入る。今回は使わない）。

**決め方**: 乱数は建物の id から作る。`hashlib.blake2b(f"{id}|roof".encode(), digest_size=8)` を 2^64 で割った値 u。
u < flat なら `"flat"`、そうでなければ別のキー `f"{id}|hip"` の値が `ROOF_HIPPED` 未満なら `"hipped"`、それ以外は `"gabled"`。
セルやタイルが変わっても同じ建物は同じ屋根になる。

入れるのは `roof_shape` だけ。`roof_height` は NaN のまま（`plan()` が地域の勾配から決める。1463 行）。

**`plan()` 側で起きること（確認済みの読み）**:

- 1365 行: `roof_given` が gabled / hipped / flat なら、そのまま `roof` になる。
- 1422〜1430 行: 勾配屋根は、屋根がかかる半幅が 2〜14 m の外で平らに戻る。外形が箱から外れる建物（L 字など）は
  外形どおりの屋根（heightfield）になるか平らに戻る。だから**ゲーム内の平らな屋根の割合は表の値より高くなる**。
- 1463 行: 高さから屋根の高さを引いて壁の高さにする。今の予測のときと同じ式。

### 5.5 スイッチとキャッシュのキー

`japan/plateau_layer.py` に足す:

```python
USAGE_ON = os.environ.get("BNE_PLATEAU_USAGE", "1") != "0"      # 用途 -> class / subtype（§5.2）
INHERIT_ON = os.environ.get("BNE_PLATEAU_INHERIT", "1") != "0"  # Overture からの引き継ぎ（§5.3）
ROOFS_ON = os.environ.get("BNE_PLATEAU_ROOFS", "1") != "0"      # 構造 -> roof_shape（§5.4）
RULES = 1       # 対応表・割合・対応の決め方を変えたら上げる


def rules_key():
    """mapdata.versions() に入れる値: 規則の版と、切ってあるスイッチ。"""
    return f"{RULES}" + "".join(c for c, on in (("u", USAGE_ON), ("i", INHERIT_ON), ("r", ROOFS_ON)) if not on)
```

`server/mapdata.py` 1124 行（自前のフック）を変える:

```python
v["plateau"] = [pl.VERSION, pl.rules_key()] if hasattr(pl, "rules_key") else pl.VERSION
```

これで日本のセルの建物タイルが 1 回作り直される。`japan/` がない環境と日本の外のキーは変わらない
（`versions()` に `plateau` が入るのはプロバイダがあるときだけ。今と同じ）。

スイッチを全部切ったとき、§5.2〜5.4 の前とまったく同じ `Features` になること（`subtype` の `"building"` も含めて）。
テストで確かめる。

### 5.6 テスト

`japan/tests/test_plateau_converter.py` に足す（既存の書き方に合わせ、CityGML の断片を文字列で作る）:

- `usage` / `structure` / `year` が出る。461・611・`0001` はキーが出ない。
- `uro:` の名前空間が違う 2 種類の断片で、どちらも `structure` が出る。

`japan/tests/test_plateau_layer.py` に足す:

- `_usage_class()` の表の全行。
- 引き継ぎ: 中心が多角形の中で面積比が合う Overture の建物から `name` と細かい `class` が移る。
  箱の中だが多角形の外（L 字の内側の角）の建物からは移らない。面積比が外れた建物からは移らない。
- 優先順位: Overture `train_station` + PLATEAU 431 → `train_station`。Overture `house` + PLATEAU 402 → `retail`。
  Overture `house` + 用途なし → `house`。
- 物置の類は面積比 0.6〜1.6 の外では移らない。
- 屋根: 同じ id は何度呼んでも同じ形。木造 M の建物 2,000 棟で平らが 12 % ± 3、非平らのうち寄棟が 25 % ± 4。
  LOD2 の形がある建物・店・40 m² 未満・600 m² 超・構造不明は変わらない。
- スイッチを全部切ると、変更前と同じ列の値になる。
- `rules_key()` がスイッチで変わる。

実行（`server\` から。メモリの手順どおり）:

```powershell
cd server; $env:PYTHONPATH = "$PWD\tests"
..\.venv\Scripts\python.exe -m unittest discover -s ..\japan\tests
..\.venv\Scripts\python.exe -m unittest tests.test_mapdata tests.test_buildings
```

v1.11.5 での既知の失敗（今回の変更と無関係）はメモリ japan-branch-workflow の一覧を見る。
`test_decisions` の digest の失敗は、日本の `versions()` が入るための既知のもの。

### 5.7 数値での確認（再変換の後、メインの作業フォルダで）

probe は `japan/probes/` にある。`DIAG_ROOT` = リポジトリ、`DIAG_CACHE` = キャッシュ用のフォルダ
（ゲームのキャッシュと別のフォルダを使う。Overture の建物を取りに行くのでネットワークが要る）。

```bash
export DIAG_ROOT=C:/Users/ezaki/Work/BeamNG.Earth DIAG_CACHE=<キャッシュ用フォルダ>
.venv/Scripts/python.exe -X utf8 japan/probes/plateau_plan_probe.py 33.575,130.36
.venv/Scripts/python.exe -X utf8 japan/probes/plateau_plan_probe.py 33.8087,130.5683
.venv/Scripts/python.exe -X utf8 japan/probes/plateau_overture_class.py 33.590,130.421 33.886,130.882
```

期待する変化（`plateau_plan_probe.py` の「now」の行。40〜260 m² の建物）:

| セル | 平らな屋根、今 | 実装後の目安 |
|---|---|---|
| 福岡市西部 14/14124/6568 | 44 % | 20〜30 % |
| 宗像・赤間 14/14134/6555 | 39 % | 20〜30 % |

目安に幅があるのは、構造が不明の建物（15〜20 %）が今までどおりで、外形のせいで平らに戻る建物もあるため。
目安から大きく外れたら、原因を調べて報告する（表の値を合わせにいかない）。

`plateau_plan_probe.py` は今、class を外から与えて比べる作りになっている。実装後は、建物の `class` の内訳と、
`shop` / `industrial` になった割合も出すように直して使う。

**ゲームでの確認はユーザーが行う。** 見てもらう場所と、何が変わるはずかを報告に書く:

- 福岡市西部の住宅地（33.575, 130.36）: 平らな屋根の家が減る。
- 博多駅（33.590, 130.421）、小倉駅（33.886, 130.882）: 店・事務所・集合住宅の区別が付く。駅舎や学校の種別が戻る。
- 宗像・赤間（33.8087, 130.5683）: 住宅地の屋根。
- 北九州の工場地帯（例: 33.90, 130.83 付近）: 工場・倉庫が工場らしい壁になる。

---

## 6. やらないこと・注意

### 6.1 構造を `facade_material` に入れない

`plan()` は `facade_material` を強く読む（1580〜1630 行）:

- `wood` → 茶色く塗った板壁（`SIDING|w…`、山小屋の色）。日本の木造住宅はサイディングやモルタルの白・ベージュ・灰色で、
  茶色の板壁ではない。全住宅の 6 割がこれになる。
- `concrete` → 打ち放しコンクリートの壁（`CONCRETE|0`）。日本の RC の集合住宅はタイル貼りや塗装で、打ち放しは少ない。

「構造」は骨組みの種類で、外壁の仕上げではない。入れると実物から遠ざかる。壁の見た目は段階 E（Style）で扱う。

### 6.2 `plan()` の乱数の引き直し

`plan()` の見た目の乱数は建物の id で決まる。`class` や `roof_shape` を入れると、同じ建物でも壁の色などが変わることがある
（別の分岐に入るため）。PLATEAU の全建物の見た目が 1 回変わる。これは意図した変更。

### 6.3 600 m² を超える建物に屋根の形を入れない理由

`tile_buildings()` 5690 行は、`roof_shape` が空か flat の長い建物だけを、斜面に合わせて複数の塊に分ける
（`ground_pieces`、4076 行）。勾配屋根の形を入れると分割されなくなり、斜面で建物が埋まったり浮いたりする。
分割の対象は長さ 100 m 以上・幅 30 m 以下の建物（`SPLIT_MIN_L`, `SPLIT_MAX_W`）。600 m² 以下でそれに当たるのは
幅 6 m 以下の建物だけなので、上限 600 m² でほぼ起きない。念のため、外接箱の長辺が 100 m 以上の建物も対象から外す。
大きな建物は実測でも 8 割が平らな屋根（§2.4）なので、外しても失うものは小さい。

### 6.4 日本の外と、PLATEAU のない日本

どちらも変えない。変更は `plateau_layer.py` が作る PLATEAU の建物の列だけ。

### 6.5 git と作業の決まり（このリポジトリ固有）

- 修正は `japan/plateau` に入れる。`japan/test` は直接編集しない（各ブランチから `--no-ff` で作り直す使い捨て）。
- 素の `git stash` / `git stash pop` は使わない（ユーザーの stash がある）。
- プッシュはユーザーが頼んだときだけ。上流の `dev` には決して送らない。
- 各ファイルの改行コードを保つ。
- コミットメッセージの最後に Co-Authored-By の行を付ける。
- ユーザーへの返事はすべて日本語。

---

## 7. 後の段階（方針だけ。実装前に設計を足す）

### D. 建築年（2026-12-25 実装）

実装では、下の案の `_year` を直接渡さず、`plateau_layer.py` が `_era_year` の列を作る（1930 年以降で 4 階以上の建物だけ。戸建ての窓が団地風になるのを避ける。
日本の戦前の建物は木造で、"old" のレンガを増やす規則は合わない）。`buildings.py` はそれを `_year` として渡す。
スイッチは `BNE_PLATEAU_YEARS=0`、`RULES` は 4。

`plan()` は `attrs["_year"]` を `era()`（622 行）で読む。1950〜1989 年・4 階以上の建物の 6 割がプレキャスト板の壁と
横長の窓になる（団地に合う）。2000 年以降の事務所はガラス張りが増える。

`tile_buildings()` が渡す列は固定なので、5528 行の `row_years` の処理の後に 2 行足す必要がある（上流ファイルの変更）:

```python
if a.get("_year") is not None and at.get("_year") is None and np.isfinite(a["_year"][i]):
    at["_year"] = int(a["_year"][i])
```

`_year` の列は段階 B で用意済み。福岡は建築年が 14 % しかないので、効果は北九州・宗像・金沢・熊本が中心。
1930 年より前（`era` = "old"）の規則はレンガの割合を上げる。金沢の古い町家に合うかを確かめてから入れる。

### E. 日本の Style（2026-12-25 試作。`BNE_JP_STYLE=1` のときだけ）

`buildings.STYLES["japan"]`（`JP_*` の定数）。値はゲームで見て直し、良ければ既定で有効にする。直したら
`japanmods.STYLE_VERSION` を上げる。

`STYLES["east_asia"]` は中国・韓国・台湾と共用。日本だけの Style を作り、`region_style()` で
`gsidem.in_japan` の中に限って返す。決める値: 屋根の材質と色、壁の色、構造不明の建物の `flat`、`hipped`、軒の出。

手がかり（北九州のテクスチャから取った色、`plateau_data` の `roof_color` / `facade_color`）:
勾配屋根 499 棟の 94 % が無彩色の灰色（明るさの中央値 0.44）、5 % が青系。壁 1,429 棟の 99 % が無彩色（中央値 0.48）。
航空写真の色なので実物より白っぽく、あくまで目安。

PLATEAU のない日本の全建物の見た目も変わるので、`versions()` に日本だけのキーを足す（`jplamps` と同じ方式）。
値はゲームで見ないと決められない。ユーザーと画面を見ながら進める。

### その他の候補（未設計）

- 段があって屋根に勾配もある建物（博多で 617 棟）: 今は外形 1 つ。
- 土地利用（`udx/luse`、5 市の全域）: 市街地の地面の種類を区画単位に。
- 北九州のテクスチャ付き LOD2 をモデルとして置く（`plateau_glb.py` は作成済み。数を増やすには DDS 化が要る）。
- 寺社（`temple`, `shrine`）の形: `plan()` に規則がない。

---

## 8. ユーザーが了承したこと（2026-12-22）

次の 2 点はこの設計のとおりで確定。

1. 木造の店舗併用住宅は、勾配屋根のまま 1 階を店構えにする（§5.2）。
2. 屋根の割合は金沢の実測を九州にも使う（§2.4）。九州の実測は手元にない。
