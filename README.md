# bookscan-epub

画像PDF（BOOKSCAN などの書籍スキャン）から、透明テキスト層つきの **検索可能PDF** と、縦書き・ルビ・見出し・字下げ・挿絵に対応した **ePub 3** を生成するパイプライン。

| 1. スキャン画像<br>（原本） | 2. 背景・傾き補正済<br>（検索可能PDF） | 3. ePub 3<br>（縦書き・ルビ・挿絵） |
|:---:|:---:|:---:|
| ![スキャン画像](docs/images/demo-scan.png) | ![背景・傾き補正済画像](docs/images/demo-deskewed.png) | ![ePub 3 表示例](docs/images/demo-epub.png) |

<sub>出典：柳家小さん（3代目）口演『二人癖』（『小さん落語会』明治41年、国立国会図書館デジタルコレクション pid 891273、保護期間満了）37ページ。背景・傾き補正は `bin/prepare-trial-pdf.py`（1.25°回転）、ePub 3 は AozoraEpub3 出力のレンダリング例。通常の書籍スキャンでは紙の黄ばみ・影・裏写りを真っ白に飛ばすが、本見本はマイクロフィルム由来の2値画像のため黒い点々ノイズが残る。</sub>

詳しい運用手順や補正ファイルの書式は [使用の手引き](docs/usage.md)、作成済みの成果物一覧は [成果物の目次](artifacts.md) を参照。

## 特徴と精度

- **検索可能PDF**：背景・傾き補正した閲覧用PDFに、NDLOCR-Lite（＋余白つき再認識）・YomiToku・Stockmark-OCR・ローカルLLMの合議で補正した透明テキスト層を重ねる。
- **ePub 3**：検索可能PDFの文字層（`lines.tsv`）と OCR のルビ・図版領域から青空文庫形式（見出し・字下げ・縦中横・ルビ・挿絵）を書き出し、AozoraEpub3 で ePub 3 に変換する。
- **抜き取り検査の精度**（本文から無作為に選んだ200行を原本と照合。空白と英数記号の全角／半角差は除く）：

| 書籍・段階 | 字の正解率 | 行の正解率 | 1万字あたりの誤り（95%区間） |
|---|---|---|---|
| 『星を継ぐもの』生の OCR（NDLOCR-Lite） | 98.89% | 91.5%（183/200） | 110.7（40.2〜211.0） |
| 『星を継ぐもの』機械処理のみ（人手なし） | 100.00% | 100.0%（200/200） | 0（上限 4.0） |
| 『星を継ぐもの』人手レビュー後の完成版 | 100.00% | 100.0%（200/200） | 0（上限 4.0） |
| 『プロテウス・オペレーション（上）』機械処理のみ | 99.99% | 99.5%（199/200） | 1.4 |

## 全体の流れ

```mermaid
flowchart LR
  SRC[/"原本PDF<br>input/bookscan-downloads/"/] --> S1["1. 検索可能PDF<br>bin/build-searchable-book.sh"]
  S1 --> PDF[/"output/searchable/<br>書名 - 著者.pdf"/]
  S1 --> LINES["work/searchable/SLUG/<br>lines.tsv / ocr / yomitoku"]
  S1 -.-> REV["レビュー画面<br>パ／バ・判断モデル・抜き取り検査"]
  REV -.->|"TSV保存して再実行"| S1
  LINES --> S2["2. ePub 3<br>bin/build-epub.sh"]
  S2 --> EPUB[/"output/epub/<br>書名 - 著者.epub"/]
  S2 -.-> RREV["ルビ検算・括弧確認"]
  RREV -.->|"TSV保存して再実行"| S2
```

検索可能PDFの内部パイプライン（`bin/build-searchable-book.sh`）：
閲覧用PDF（背景・傾き補正） → NDLOCR-Lite → 余白つき再認識 → YomiToku → Stockmark-OCR → パ／バ判定（確率差＋LLM） → 判断モデル（NDL vs YomiToku） → 文字層再構築 → 書誌設定 → 抜き取り検査。

ePub 3 の内部パイプライン（`bin/build-epub.sh`）：
ルビ抽出（`extract-ruby.py`） → 辞書によるルビ並べ直し（`align-ruby.py`） → 新しい本はモデル検算（`check-ruby.sh`） → 決定レイヤー統合（`import-ruby-decisions.py`） → 青空文庫形式テキスト生成（`build-aozora-text.py`） → AozoraEpub3 変換。

## 環境準備

| 必要なもの | 置き場所・備考 |
|---|---|
| 原本PDF | `input/bookscan-downloads/`（`BOOKSCAN_PDF_DIR` で変更可） |
| 書誌カタログ | `data/bookscan-catalog.tsv`（`source`・`title`・`author`・`translator`） |
| Python 環境 | `.venv-ndl/`（SudachiPy は `uv pip install --python .venv-ndl/bin/python sudachipy sudachidict-core`） |
| NDLOCR-Lite 1.3 | `vendor/ndlocr-lite/src` |
| YomiToku | `vendor/.venv-yomitoku/bin/yomitoku` |
| Stockmark-OCR | Docker + `vllm/vllm-openai:v0.26.0`（`bin/stockmark-server.sh` が自動起動・停止） |
| ローカルLLM | OpenAI 互換サーバー（`llama-server` 等）を `http://127.0.0.1:8080/v1` で起動。既定は gemma-4-12B（`LLM_URL`・`LLM_MODEL` で変更可） |
| AozoraEpub3 | `vendor/AozoraEpub3/AozoraEpub3.jar` と Java 21 以上（`JAVA` で変更可） |
| 文書HTML化（任意） | `pandoc`、Mermaid 図の SVG 埋め込みに `mmdc` |
| 複数マシン同期（任意） | `rclone`（リモート `gdrive:`） |

GPU（CUDA）を使う場合は `.venv-ndl` の `onnxruntime` を入れ替えて `NDLOCR_DEVICE=cuda` を指定する（1冊の途中で CPU/CUDA は切り替え不可）：

```sh
.venv-ndl/bin/pip uninstall -y onnxruntime
.venv-ndl/bin/pip install 'onnxruntime-gpu[cuda,cudnn]==1.31.1'
```

## 使い方

### 1. 検索可能PDFを作る

`data/bookscan-catalog.tsv` の `source` ファイル名と作業名（`SLUG`）を渡す。

```sh
SOURCE=0101-20150604111029956_check.pdf
NDLOCR_DEVICE=cuda bin/build-searchable-book.sh "$SOURCE" hoshi-wo-tsugu-mono
```

- 処理が終わると `output/searchable/書名 - 著者.pdf` と `work/searchable/SLUG/lines.tsv`、およびレビュー画面（`review/SLUG-voicing/index.html`・`review/SLUG-judge/index.html`・`review/SLUG-proofread/index.html`）が生成される。
- ブラウザでレビューし、画面の「保存コマンドをコピー」で TSV を保存して同じコマンドを再実行すると、人の判定が反映される（パ／バを先に確定するのが推奨）。
- 済んだ段（OCR・再認識・YomiToku など）は自動でスキップされ、入力が変わった段だけ再実行される。

主な環境変数：

| 変数 | 説明 |
|---|---|
| `NDLOCR_DEVICE=cuda` | OCR・再認識・YomiToku・語切り出しを GPU で実行（既定 `cpu`） |
| `VOCAB_FROM=前作SLUG` | 同シリーズ前作のカタカナ語彙を引き継ぐ（コンマ区切りで複数可） |
| `MAX_PAGES=8` | 先頭8ページのみの試運転（作業ディレクトリは `SLUG-first8`） |
| `UPGRADE=1` | 旧手順で作った作業ディレクトリに新しい段を通す |
| `SKIP_YOMITOKU=1` / `SKIP_JUDGE=1` / `SKIP_STOCKMARK=1` | 該当段をスキップ |

個別補正ファイルは `work/searchable/SLUG/` に置いて再実行する（`overrides.tsv`・`char-map.tsv`・`punctuation.txt`・`skip-pages.txt`）。詳細は [使用の手引き](docs/usage.md)。

### 2. ePub 3 を作る

検索可能PDFの `lines.tsv`・`ocr/`・`yomitoku/` から ePub 3 を生成する。

```sh
bin/build-epub.sh "$SOURCE" hoshi-wo-tsugu-mono
# 本文ページ範囲や目次ページを明示する場合
bin/build-epub.sh "$SOURCE" kyojin-tachi-no-hoshi --start-page 8 --end-page 471
```

- 出力先は `output/epub/書名 - 著者.epub`（中間テキストは `work/epub/SLUG/`）。
- 各本の引数は `data/epub-books.tsv` に記録してあり、第3引数以降を省略するとそこから自動で読み込まれる。
- 新しい本（`ruby-human.tsv` も `ruby-claude.tsv` もない本）では、怪しいルビを原本の画像と照らすモデル検算（`bin/check-ruby.sh`、Gemini → Sonnet → Opus の多数決）も自動で走る。`agy` と `claude` のログインが要る。飛ばすなら `SKIP_RUBY_CHECK=1`、既存の本にもかけるなら `RUBY_CHECK=1`。
- ルビ抽出を飛ばして本文・見出し・字下げ・図版だけ再生成するには `SKIP_RUBY=1` を付ける（モデル検算も走らない）。

```sh
# data/epub-books.tsv 登録済みの全冊を一括再ビルド（ルビは既存キャッシュを使用）
tail -n +3 data/epub-books.tsv | while IFS="$(printf '\t')" read -r src slug args; do
  SKIP_RUBY=1 bin/build-epub.sh "$src" "$slug"
done
```

主な自動処理と手動上書き：
- **見出し**：章番号（OCR誤読の連番修復つき）・`第一章〇〇`・`1 タイトル`・部見出し・`プロローグ`/`訳者あとがき` 等に加え、先頭20ページ以内の `目次` ページを自動検出して章タイトルを照合（`--toc` で手動指定、`--toc none` で無効化）。白抜きロゴなど OCR 不能な章扉は `work/searchable/SLUG/headings.tsv` で補完。
- **字下げ**：2〜10字下げのブロック（手紙・電文・詩・引用等）を `［＃ここからＮ字下げ］`〜`［＃ここで字下げ終わり］` で出力。下端揃えの署名・出典は `［＃地付き］` / `［＃地からＮ字上げ］`。
- **図版**：NDLOCR-Lite の `図版` と YomiToku の `figures` を統合して挿絵（`［＃挿絵（…）入る］`）とキャプションを出力。取りこぼしや全面カラー口絵は `work/searchable/SLUG/figures.tsv` で指定可能。
- **ルビ**：`extract-ruby.py`（PARSeq＋LLM）→ `align-ruby.py`（SudachiPy）→ `check-ruby.sh`（新しい本のモデル検算）→ `import-ruby-decisions.py`（人手・モデル判定レイヤー）で付与。ルビ検算は `bin/audit-ruby.py`、抜き取り検査は `bin/build-ruby-sample.py`。

### 3. 複数マシン間の同期（Google Drive）

著作物を含むファイル（`output/`、`review/`、`work/` 内の OCR 全文・本文入り TSV 等）は `.gitignore` で除外し、Google Drive（`gdrive:bookscan-epub/`）で同期する。作業開始前に `pull`、終了後に `push` を実行する。

```sh
git pull && bin/sync-drive.sh pull
# ... 作業 ...
bin/sync-drive.sh push
```

- `rclone copy --update`（新しい方が勝つ・削除しない）で `work/searchable`・`work/epub`・判定ディレクトリ・`output/` を同期する。[ベンチで採用した完成品](docs/batch-redesign.md) はモデルの優先度で PDF と EPUB をまとめて選ぶ。
- `ocr/`・`yomitoku/` は本ごとに `*.tar.gz` 化して転送し、未展開の本だけ `pull` 時に展開する。
- 既存の OCR と取得予定のアーカイブが異なる場合は、本文 TSV の同期前に停止する。競合時の手順は [保守・検証](docs/maintenance.md) を参照。
- `review/` も同期したい場合だけ `REVIEW=1` を付ける。

### 4. ドキュメントの HTML 化

```sh
bin/build-docs-html.sh
```

`README.md`・`artifacts.md`・`docs/*.md` をローカル閲覧用の `.html` に変換する（`.md` リンクの `.html` 書き換えと Mermaid の SVG 埋め込みを行う）。

## ディレクトリ構成

| パス | 役割 |
|---|---|
| `bin/` | 本番パイプラインのスクリプト（`build-searchable-book.sh`・`build-epub.sh`・`sync-drive.sh` 等） |
| `bin/study/` | OCR エンジン比較・精度評価用の検証スクリプト |
| `bin/annotate/` | PDF 読書注釈の試作スクリプト |
| `data/` | 書誌カタログ（`bookscan-catalog.tsv`）、ePub 設定（`epub-books.tsv`・`aozoraepub3.ini`） |
| `docs/` | 手引き・設計メモ・開発履歴・作業記録 |
| `work/` | 中間生成物（Git 管理外。人の判定 TSV など本文を含まない一部のみ追跡） |
| `review/` | ブラウザで開くレビュー HTML（Git 管理外） |
| `output/` | 完成品：`output/searchable/`（検索可能PDF）と `output/epub/`（ePub 3）（Git 管理外） |

## 関連ドキュメント

- [保守・検証と構成の評価](docs/maintenance.md) — `make check`、環境の固定、キャッシュ・同期の仕様と改善方針
- [使用の手引き](docs/usage.md) — 1冊を検索可能PDF・ePub 3にする詳細な操作と補正ファイル一覧
- [成果物の目次](artifacts.md) — 作成した検索可能PDF・ePub 3・レビュー画面へのリンク
- [ePub化の設計メモ](docs/epub-plan.md) — 青空文庫形式・AozoraEpub3・ルビ設計の調査メモ
- [OCRエンジンの比較](docs/ocr-engines.md) — NDLOCR-Lite / YomiToku / Stockmark-OCR 等の検証結果
- [開発の歴史と初期試験](docs/history.md) — 方針の変遷、旧手順、初期3冊の試験記録
- [作業記録](docs/progress.md) — 日々の実験・改善ログ
