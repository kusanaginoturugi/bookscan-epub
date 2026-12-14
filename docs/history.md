# 開発の歴史と初期試験

この文書は、旧 `README.md` に記録していた方針の変遷・OCR比較の旧手順・初期3冊の試験記録をまとめたもの。現在の使い方は [README](../README.md) と [使用の手引き](usage.md)、日々の詳細な進捗は [作業記録](progress.md) を参照。

## 方針の変遷

1. **旧EPUB方針（一次選別）**：当初は `data/epub-candidates.tsv` で対象本を絞り、直接 EPUB を作る方針を検討していた。現在この選別表は検索可能PDFの対象を絞る根拠には使わない。
2. **閲覧用コピーの生成**：`bin/prepare-books.py` で原本 PDF の背景補正・傾き補正・書誌埋め込みを行い、`output/readable-pdf/` を作る試み。
3. **検索可能PDFへの方針変更**：原本の画像とページ枠を保ったまま、NDLOCR-Lite の本文認識結果を透明テキスト層として重ねる方針へ転換。縦書きの列順・行順と座標対応を保持し、余白つき再認識・YomiToku・Stockmark-OCR・パ／バ判定・ローカルLLM判断モデル・抜き取り検査へと段階を広げた。
4. **青空文庫形式経由の ePub 3 化**：検索可能PDFの文字層（`lines.tsv`）が 99.99〜100% の精度に達したため、ここから青空文庫形式（見出し・字下げ・ルビ・図版）を書き出して AozoraEpub3 で ePub 3 にするパイプライン（`bin/build-epub.sh`）を追加した。詳細は [ePub化の設計メモ](epub-plan.md)。

## OCRエンジンの選定方針

主軸の OCR は現行の **NDLOCR-Lite 1.3**（`vendor/ndlocr-lite`）を使い、通常版の **NDLOCR（`ndlocr_cli` v2.1）** へは切り替えない。

- 本文は「余白つき再認識 ＋ YomiToku ＋ パ／バ切り出し ＋ ローカルLLM」の合議で 99.99〜100% に達しており、一次 OCR の入れ替えで伸びる余地が小さい。余白つき再認識・パ／バの確率差・ルビ切り出しが Lite 1.3 の PARSeq ONNX モデルと直結している。
- 通常版 NDLOCR は近代資料向けの旧世代構成であり、`ruby_prediction` も印刷ルビの画像認識ではなく読み上げ用の読み推定のため、小説の当て字ルビ抽出には使えない。旧字体にも強い別系統モデルの役割は YomiToku が担っている。
- **NDLOCR-Lite v2.0**（2026-11-24公開）は、既定で有効化された縦中横の副作用（長音や感嘆符の数字・記号化）などを別 `venv` と比較標本で検証した。詳細は [OCRエンジンの比較](ocr-engines.md)。

## BOOKSCAN PDF の閲覧用コピー（旧手順）

原本は別プロジェクトの `../bookscan/pdf/`、閲覧用コピーは `output/readable-pdf/`。83冊の書誌候補は `data/bookscan-catalog.tsv` に記録した。

```sh
/usr/bin/python bin/prepare-books.py
```

`bin/prepare-books.py` は `pikepdf`・`scipy`・`numpy`・`Pillow` を使う（現在の `.venv-ndl` では代わりに `pypdf` と `cv2` を使う 1冊ずつの版 `bin/prepare-trial-pdf.py` を使用）。紙色が強いページの背景補正、縦組みの列から傾きを確信できたページの回転、原本のページ枠保持、表紙・カラー図版の非再圧縮、書誌・XMP 埋め込みを行う。

## 初期の OCR 比較・検証コマンド

### NDLOCR-Lite（CPU/CUDA）と YomiToku の比較

```sh
# OCRの比較用標本（3冊141ページ）と、実行結果の比較
.venv-ndl/bin/python bin/study/ocr-sample-pages.py work/ocr-engine-check
.venv-ndl/bin/python bin/study/compare-ocr-runs.py work/ocr-engine-check cpu saved cuda
.venv-ndl/bin/python bin/study/score-margin-runs.py work/ocr-engine-check ocrcpu-reccpu ocrcuda-reccuda

# YomiTokuとの比較
../bookscan/vendor/.venv-yomitoku/bin/yomitoku work/ocr-engine-check/tiger/subset.pdf \
  -f json -o work/ocr-engine-check/tiger/yomitoku -d cuda --dpi 300 --ignore_ruby
.venv-ndl/bin/python bin/study/score-ocr-engines.py work/ocr-engine-check \
  ndl:cpu margin:ocrcpu-reccpu yomitoku:yomitoku --diff margin:ocrcpu-reccpu yomitoku:yomitoku
```

### PaddleOCR（PP-OCRv6）との初期比較

```sh
bin/study/extract-page.sh ../bookscan/pdf/0101-20150604103726242_check.pdf 12

mkdir -p work/ndl/page-012 work/paddle/page-012
.venv-ndl/bin/ndlocr-lite \
  --sourceimg work/sample/page-012-000.jpg \
  --output work/ndl/page-012 --viz True

PADDLE_PDX_CACHE_HOME="$PWD/.paddlex" .venv-paddle/bin/paddleocr ocr \
  -i work/sample/page-012-000.jpg --device cpu \
  --lang japan --ocr_version PP-OCRv6 \
  --use_doc_orientation_classify False \
  --use_doc_unwarping False \
  --use_textline_orientation False \
  --save_path work/paddle/page-012

ruby bin/study/compare-ocr.rb --details \
  work/ndl/page-012/page-012-000.json \
  work/paddle/page-012/page-012-000_res.json

.venv-ndl/bin/python bin/study/recognize-ruby.py \
  work/sample/page-012-000.jpg \
  work/ndl/page-012/page-012-000.xml \
  work/ruby/page-012.json
ruby bin/study/build-review.rb \
  work/sample/page-012-000.jpg \
  work/ndl/page-012/page-012-000.json \
  work/paddle/page-012/page-012-000_res.json \
  review/page-012.html \
  work/ruby/page-012.json
```

PaddleOCR は検証用の参考表示にとどめ、本文の自動採用・多数決には使わなかった。原本画像で確認したルビ標本は `eval/ruby-gold.tsv`（`ruby bin/study/score-ruby.rb` で採点）、登場人物一覧からの辞書候補は `data/cast-seed.tsv`。点線リーダーを含むページ比較では `--ignore-leaders` を使用した。

## 初期3冊の試験記録

### 1冊目：『虎よ、虎よ！』

旧選別で文字配置が重要とした364ページを処理。空白修正版 `output/trial/虎よ、虎よ！ - アルフレッド・ベスター 空白修正.pdf` を作成し、`bin/study/evaluate-trial-pdf.py` で通常10行（425字、編集差0）と例外5行（54字、編集差3）を評価した。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
SOURCE=0101-20150604101257195_check.pdf
mkdir -p output/trial work/trial/tiger-full
$PY bin/prepare-trial-pdf.py "$SOURCE" output/trial/tiger-sanitized.pdf
$PY ../bookscan/vendor/ndlocr-lite/src/ocr.py \
  --sourcepdf output/trial/tiger-sanitized.pdf \
  --output work/trial/tiger-full \
  --pdf-output output/trial/tiger-searchable-unfinalized.pdf \
  --pdf-render-dpi 300
$PY bin/rebuild-text-layer.py \
  output/trial/tiger-sanitized.pdf work/trial/tiger-full \
  output/trial/tiger-text-normalized.pdf \
  --overrides work/eval/tiger-overrides.tsv \
  --glossary work/eval/tiger-glossary.tsv
$PY bin/finalize-trial-pdf.py \
  output/trial/tiger-sanitized.pdf output/trial/tiger-text-normalized.pdf \
  'output/trial/虎よ、虎よ！ - アルフレッド・ベスター 空白修正.pdf'
```

### 2冊目：『インフィニティ・リミテッド（上）』

388ページを `--no-deskew` で処理し、傾き補正6ページの座標回転検証（`bin/deskew-study.py`）、認識モデルの感度検証（`bin/ocr-sensitivity.py`）、余白30px再認識（`bin/margin-recognize.py`）と `--fix-dashes`・`--fix-brackets` の規則をここで確立した。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
$PY bin/margin-recognize.py work/margin/infinity-upper.tsv \
  --pdf ../bookscan/pdf/0101-20150604103726242_check.pdf \
  --ocr-dir work/trial/infinity-upper-ocr --ocr-stem 0101-20150604103726242_check
$PY bin/margin-recognize.py work/margin/infinity-upper.tsv \
  --score work/margin/gold-random.tsv work/margin/gold-existing.tsv
```

### 3冊目：『夏への扉』と読書用注釈試作

356ページに対し、高さ400px以上の縦書き行へ余白30px再認識（`--column margin30 --min-height 400`）と確認済み辞書による濁点・半濁点補正（`--fix-variants`）を最初から適用した。

あわせて `bin/annotate/` 配下のスクリプト（`embed-reading-notes.py`・`mask-scan-edge.py`・`set-pdf-direction.py`）で、`data/summer-door-reading-notes.json` のメモ注釈埋め込み・偶数ページ端線マスク・右開き指定の試作 PDF を作成した（追加候補は [data/summer-door-note-candidates.md](../data/summer-door-note-candidates.md)）。
