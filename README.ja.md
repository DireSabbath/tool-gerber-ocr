> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Gerber シルク部品番号 OCR エクスポート

独立したプログラムウィンドウ（ブラウザではありません）：RS-274X Gerber を読み込んだら、まず基板の向きを確認してレイヤーにチェックを入れ、次に同じパッドを矩形選択して座標を抽出し、余分なパネルを削除して 1 枚だけ残し、「部品番号OCRリアルタイム補正」を開いてシルクの部品番号を認識し、最後にエクスポートします。左側がレイヤー列、右側が座標列で、両列の幅は読み込み時に内容に合わせて広がり、プレビューキャンバスは羽華 GerView と同じようにズーム/ドラッグできます。

1. **ファイル → ファイルを開く**（RS-274X / `.gbx`、拡張子なしの `to`/`ts` も可）。表裏を確認し、必要なレイヤーにチェックを入れる
2. パッド/ステンシルレイヤー上で**同じパッドを矩形選択**して座標を抽出する。領域を選択したあと右クリックメニューの **選択パネルのみ残す** で他のパネルを削除する
3. **ファイル → 部品番号OCR** で「部品番号OCRリアルタイム補正」を開く：**自動ラベル付け** にチェックするとシルク（C63、U11…）を走査して部品に貼り付ける。チェックを外すと図形のみ表示され、クリックしてから部品番号を手入力する。F1/F2 で前/次
4. **ファイル → エクスポート** CSV、Excel、部品番号図 PDF

サンプル基板（`111/`、`DS2L02196A/`、`灯板.gbx`）は Git ツリーに含まれません。下の「参考資料 / 大きなファイル」にある `business-gerber-data.zip` を参照してください。リポジトリのルートに展開すると、起動時に `DS2L02196A` が自動で読み込まれます。

## 範囲

4 ステップのみ：RS-274X Gerber を読み込んで向き/レイヤーを確認 → パッドを矩形選択して座標を抽出し 1 枚だけ残す → 部品番号OCRリアルタイム補正（自動ラベル付けは切り替え可能）→ CSV / Excel / 部品番号図 PDF をエクスポート。

SMT プログラミング、MES、部品ライブラリ、フィーダー、機台ティーチング、Yamaha/ODB/DXF/ドリル/ネットリスト/CAM レイヤー演算、Web フロントエンドは含みません。

## インストール

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## 独立したプログラムウィンドウ

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

ウィンドウタイトルは `Gerber 位号识别`：黒い Gerber キャンバス、マゼンタのパッド、白いシルク、全画面の白い十字（交点は赤点）、左上の HUD（座標/ズーム/**ポジ ネガ**/**座標レイヤー**）。上部メニューは **ファイル / 表示 / レイヤー / 編集 / 部品番号OCR**。ファイルメニューには ファイルを開く / レイヤーをクリア / 部品番号OCR / エクスポート / クリップボードへ があります。**ファイルを開く** で「ファイル読み込み」（RS-274X Gerber、複数レイヤー選択可）が開き、読み込み後はレイヤーを載せるだけで、座標抽出も OCR も自動では実行しません。まず表示で表裏を確認し、左側でパッドまたはステンシルレイヤーにチェックを入れてください。レイヤーの右クリックで **単一レイヤーのポジ/ネガ、回転、ミラー、微移動** ができます。同じパッドを矩形選択したあと右クリック **選択パッドから座標抽出**、または編集メニューの **同じパッドを選択** / **円形LED基板** / **斜め角度の同じパッド座標を抽出1/2** / **レイヤーを90°回転** / **同じ部品にパッド中心座標を適用**。**同じパッドを選択** はサイズ（W/H）でハイライトを広げ、矩形全体を 1 つのフットプリントとして扱ってパッドの大半を落とすことはありません。**円形LED基板** は羽華と同じく全角度の LED をワンクリックで抽出します（斜め角度2）。レイヤーメニューと右クリックで **90°回転** ができます。座標ができたら右クリックで **選択部品を削除**、**選択パネルのみ残す**、**レイヤーをトリム**、**パネルを1枚の基板に合成**。原点は選択パッドの AABB 左下です。**ファイル → 部品番号OCR** で「部品番号OCRリアルタイム補正」を開きます：既定では自動ラベル付けにチェックが入っており、RapidOCR がシルクを走査して部品に貼り付けます。チェックを外すと図形のみ表示され、部品をクリックして「部品番号」欄に入力します。F1/F2 で前/次に切り替え。結果はウィンドウ右側の座標列（部品番号 / X(mm) / Y(mm) / 回転 / レイヤー）に書かれ、左側がレイヤー列です。両列の幅は初期化時にヘッダーとセル内容から測って決め、左右のサイドバーは文字が完全に見えるまで広げます（その後も列幅は手動でドラッグできます）。下部バーの相対座標 / ズーム / レイヤー名 / 状態はウィンドウ幅に応じて配分し、長すぎる場合は短縮してツールチップで全文を表示するため、互いに重なりません。**レイヤーをクリア** は Gerber、座標、プレビューを外し、キャンバスは空白に戻ります（読み込み時の下地画像は残りません）。キャンバスのズーム/ドラッグは羽華 GerView pcbImagePanel に従います：ホイールで直前の 1:1 ベクターを即座に変換し、右ドラッグでそのフレームを平行移動し、十字の交点は赤点です。部品枠は常にワールド座標で重ねて表示し、アイドル時にアンチエイリアスのベクター再描画を行います。エクスポートはまず面別（表 T / 裏 B）を選び、CSV / Excel / 部品番号図 PDF を書き出します。

本プログラムにはデスクトップウィンドウのみがあり、ユーザー向けのコマンドライン一括処理はありません。`python -m gerber_ocr` でウィンドウが開きます。

## レイヤー名の規約

| 役割 | 判別の手がかり |
|------|----------|
| シルク | `SY`、`silk`、`gto`、`to`、`.gts` ソルダーマスクの線（overlay がない場合） |
| ステンシル座標 | `SolderPaste`、`钢网`、`paste`、`gtp` |
| パッド/銅箔 | `TP`、`.gtl` / `.gbl` |

## テスト

```bash
python -m pytest tests -q
```

業務 Gerber をダウンロードしていない場合、`111/`、`DS2L02196A/`、`灯板.gbx` に依存するケースは **skip** されます（CI は赤くなりません）。skip 理由にダウンロードコマンドが含まれます。ローカルで完全な基板レベルのテストを実行するには：

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## デモの録画方法

1. 依存関係をインストールしたあと、リポジトリのルートでデスクトップウィンドウを起動します：
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   サンプルを展開済みなら `DS2L02196A` が自動で読み込まれます（そのディレクトリがない場合は「開く」から Gerber を選択）。
2. 画面録画を開始します（Windows：Win+G または OBS、macOS：Cmd+Shift+5、Linux：OBS / `ffmpeg -f x11grab`）。プログラムウィンドウだけを録れば十分です。
3. 次の順で操作します：
   - 黒いキャンバス上でマウスを動かし、全画面の十字と左上のリアルタイム座標、ズームを見せる。ホイールで直前のベクターを即座に拡大（段階的な PNG ではない）。
   - Gerber を読み込んだら基板の向きを確認し、パッドレイヤーにチェックを入れ、パッドを矩形選択して座標を抽出。必要なら選択したパネルだけを残す。
   - **ファイル → 部品番号OCR** を開き、自動ラベル付けにチェックを入れると、右側の座標列に C63、U11 などの部品番号が現れる。
   - **ファイル → エクスポート** をクリックし、面別で `T` を選び、空のフォルダーを選んで CSV / Excel / 部品番号図 PDF を生成。
   - （任意）**表示 → ネガ** / **ポジ** で極性を切り替え、**ファイル → ファイルを開く** で別のサンプルに切り替え。
4. 録画を停止。45〜90 秒程度で流れは十分伝わります。

## 参考資料 / 大きなファイル

以下は Git ツリーから外され、非公開のプレリリース [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) に移されました（既存タグ `windows-portable` を **上書きしないでください**）。旧 `yuhua-ref` はこの Release の `yuhua-smt-install.zip` に統合済みです。テストと CI はこれらのファイルを **必要としません**。ないことを製品の不具合としないでください。

| 元のパス | Release リソース | 説明 |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | 参照用 MES インストーラー（約 41MB の exe + アンインストーラー）。**現場での照合専用で、製品ではありません。** クラック版/第三者インストーラーをポータブル版や他の製品 Release に含めないでください。 |
| 旧 `yuhua-ref` | `yuhua-smt-install.zip` | 羽華 SMT 快速プログラミングシステム / GerView インストーラー（レイアウトと Gerber パイプラインの照合用）。**製品ではないのでポータブル版に含めないでください。** SQL 設定を含むため、ini を Git にコミットしないでください。 |
| インストーラーから取り出した UI | `yuhua-ui.zip` | GerView のウィンドウ、ルーラー、ツールバーアイコン、座標レイヤーの色。**製品ではないのでポータブル版に含めないでください。** SQL ini は含みません。スタイルの照合にはこれを使えばよく、パッケージ全体を展開する必要はありません。 |
| `demo.mp4` | `demo.mp4` | デモ録画（約 12.5MB） |
| `video/`（28 個の `.mp4`、元は Git LFS） | `video.zip` | 参照デモ動画集（約 550MB） |
| `111/`、`DS2L02196A/`、`灯板.gbx` | `business-gerber-data.zip` | 業務 Gerber データ（1 つの zip。リポジトリのルートに展開するだけ） |

ダウンロード（この非公開リポジトリの読み取り権限が必要）：

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

`smt-mes.zip` を展開すると `SMT生产管理系统/`、`video.zip` を展開すると `video/*.mp4`、`business-gerber-data.zip` を展開すると `111/`、`DS2L02196A/`、`灯板.gbx` が得られます。これらのパスは `.gitignore` に記載済みなので、再度コミットしないでください。マニフェストと SHA256 は同じ Release の `MANIFEST.txt` にあります。

今回 **Git 履歴は書き換えていません**：古いコミットには LFS ポインターとオブジェクトが残っています。現在の `main` をクローンしてもこれらの blob はダウンロードされません。GitHub LFS のクォータを取り戻すには別途履歴の整理が必要です。

## Windows ポータブル版（Python のインストール不要）

プログラム、64 ビット Python、OCR モデル、WinForms 図面ウィンドウを 1 つのフォルダーにまとめ、Windows 10/11 にコピーしてダブルクリックで実行できます。

リポジトリのルートで 1 コマンドを実行するとビルドしてローリングプレリリースを上書きします：

```bash
python pack/publish_rolling.py
```

**`main` にマージされるたびに再パッケージされます**。クラウド環境でのみ実行され、GitHub Actions は使いません。Cursor ホストの Cloud Agent は **`sessionStart` を実行しない** ため、`.cursor/hooks.json` は **`stop` と `afterAgentResponse`** で **`origin/main`** と現在のローリングパッケージの commit を比較します。main に未公開の製品変更がある場合、フック自身がこのマシンで `python pack/publish_rolling.py --ref origin/main` を実行します（タイムアウト 600 秒）。main にマージされていない機能ブランチはパッケージされません。同じ main commit をビルド済みならスキップします。ビルドログは stderr に出力し、フックの stdout は JSON のみです。

`dist/GerberOCR-windows/` と `dist/GerberOCR-windows.zip` ができ、[windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) に同名 zip を上書きアップロードします。ビルドのみで公開しない場合：

```bash
python pack/build_windows_portable.py
```

Windows で展開して `GerberOCR.bat` をダブルクリックします。`runtime` ディレクトリを分解しないでください。Python、pip、Tesseract の事前インストールは不要です。ページから `GerberOCR-windows.zip` をダウンロードするだけで済みます。ビルドが成功するたびに同じファイルを上書きします。
