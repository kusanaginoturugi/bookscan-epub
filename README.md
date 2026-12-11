# bookscan-epub

`~/src/bookscan/pdf/` の画像PDFをもとに、サニタイズ済みPDFへ透明テキスト層を重ねる実験用リポジトリ。原本の保管とダウンロードは別プロジェクト `~/src/bookscan/` が担当する。リポジトリ名は旧EPUB方針の名残。

1冊を検索可能PDFとePubにする操作の手順は [使用の手引き](docs/usage.md) にまとめてある。

## 現在の段階

『虎よ、虎よ！』『インフィニティ・リミテッド（上）』『夏への扉』の検索可能PDFを作成した。続けて傾き補正込みの手順で『時間泥棒』『暗黒星雲突破！』『天の光はすべて星』『インフィニティ・リミテッド（下）』を作り、ローカルLLMで作った濁点・半濁点の辞書で補正した版も作った。YomiToku、パ／バの読み直し、判断モデル、人のレビューまでを通す `bin/build-searchable-book.sh` で、ホーガンの『星を継ぐもの』『ガニメデの優しい巨人』『巨人たちの星』『内なる宇宙（上・下）』を作り、レビューを済ませた。『造物主の掟』『造物主の選択』も作った（人のレビュー前）。[成果物の目次](artifacts.html)から完成PDF、辞書、レビューを開ける。目次の原稿は `artifacts.md` で、`bin/build-docs-html.sh` がこのREADMEや作業記録と一緒にHTMLにする（mdへのリンクはhtmlへのリンクになり、mermaidの図は mermaid-cli の `mmdc` でSVGにして埋め込む。`mmdc` がなければ図はコードのまま）。原本・抽出画像・OCR結果は `.gitignore` で管理対象から外す。

次の段階のePub化は、検索可能PDFの文字層（`lines.tsv`）とNDLOCR-Liteのルビ領域から青空文庫形式（縦中横・見出し・ルビ注記つきテキスト）を書き出し、AozoraEpub3 でePub 3にするパイプライン（`bin/build-epub.sh`）を実装した。まず『星を継ぐもの』でルビ抽出・検算レビューを含めたePub 3を作成済み。設計メモは [docs/epub-plan.md](docs/epub-plan.md)。

### 現時点の成果（『星を継ぐもの』の抜き取り検査、2026-11-25更新）

本全体の正解テキストはないので、本文から無作為に選んだ200行（7501字）を人が原本と照らして正解を決め、その行で数えた（手順は「抜き取り検査」の節）。空白と、英数・記号の全角／半角の違いは数えない。

| 処理 | 字の正解率 | 行の正解率 | 1万字あたりの誤り（95%区間） |
|---|---|---|---|
| OCRのみ（NDLOCR-Liteの生の読み） | 98.89% | 91.5%（183/200） | 110.7（40.2〜211.0） |
| 機械処理のみ（スクリプトとローカルLLMによる補正。人の判定なし） | 100.00% | 100.0%（200/200） | 0（上限4.0） |
| 人の補助のあと（レビュー画面で判定した完成版） | 100.00% | 100.0%（200/200） | 0（上限4.0） |

『プロテウス・オペレーション（上）』（200行・7161字）でも、生の読み 98.91%（108.9/1万字）に対し、機械処理のみで 99.99%（199/200行、1.4/1万字。残り1字は1倍/2倍ダッシュの差）になった。誤りが0の段の上限は3の法則（3÷字数、行では3÷行数）による。候補から正解を選ぶ方式なので、どの段も同じ字を間違えた箇所は見落としうる（抜き取り検査画面では、PARSeqが迷った字に橙の点線を付けて見落としを減らしている）。

段階ごとの内訳（同じ200行）:

| 段階 | 誤り（字） | 字の正解率 | 1万字あたり（95%区間） |
|---|---|---|---|
| NDLの生の読み | 83 | 98.89% | 110.7（40.2〜211.0） |
| NDL（余白つき再認識） | 18 | 99.76% | 24.0（9.6〜42.1） |
| YomiToku | 30 | 99.60% | 40.0（21.9〜59.9） |
| 規則で補正（括弧、ダッシュ、パ／バ） | 8 | 99.89% | 10.7（2.6〜21.6） |
| 判断モデル・人の判定 | 6 | 99.92% | 8.0（0〜18.6） |
| 完成（引用符を〝〟に組み直す） | 0 | 100% | 0（上限4.0） |

NDLの生の読みの誤り83字のうち43字は、長い行の後半を丸ごと落とした2行で、余白つき再認識で直る。人の判定なしで作り直した版でも、規則の段までは同じ8字で、判断モデルの段で7字、完成で1字になる。

### OCRエンジンの選定方針

主軸のOCRは現行の **NDLOCR-Lite 1.3**（`vendor/ndlocr-lite`）をそのまま使い、通常版の **NDLOCR（`ndlocr_cli` v2.1）** へは切り替えない。

- 本文はすでに「余白つき再認識 ＋ YomiToku ＋ パ／バ切り出し ＋ ローカルLLM」の合議で 99.99〜100% に達しており、一次OCRの入れ替えで伸びる余地が小さい。加えて、余白つき再認識・パ／バの確率差・ルビ切り出しが Lite 1.3 の PARSeq ONNX モデルと直結している。
- 通常版 NDLOCR は近代資料向けの旧世代構成であり、`ruby_prediction` も印刷ルビの画像認識ではなく読み上げ用の読み推定のため、小説の当て字ルビ抽出には使えない。重くても高精度な別系統モデルの役割は、旧字体にも強い YomiToku がすでに担っている。
- **NDLOCR-Lite v2.0**（2026-11-24公開）は、既定で有効化された縦中横の副作用（長音や感嘆符の数字・記号化）やモデル変更の影響を、別 `venv` と既存の比較標本で確かめてから判断する。比較の詳細と検証手順は [docs/ocr-engines.md](docs/ocr-engines.md)。

### スクリプトの置き場所

- `bin/`：今の本作りで使うもの。検索可能PDFの入口は `build-searchable-book.sh` で、そこから `prepare-trial-pdf.py`、`margin-recognize.py`、`stockmark-read.py`（サーバーは `stockmark-server.sh`）、`build-voicing-review.py`、`judge-ocr-disagreements.py`、`rebuild-text-layer.py`、`finalize-trial-pdf.py`、`build-proofread-sample.py` を呼ぶ。ePub化の入口は `build-epub.sh` で、`extract-ruby.py`、`build-aozora-text.py` を呼び、ルビの検算レビューには `audit-ruby.py` を使う。`text_layer_utils.py`、`ocr-sensitivity.py`、`deskew-study.py`、`auto-variant-glossary.py` は、これらが読み込む部品（`deskew-study.py` は試験用でもある）。ほかに、閲覧用コピーを作る `prepare-books.py` と、文書をHTMLにする `build-docs-html.sh`（`md-links-to-html.lua`、`mermaid-svg.lua`）。
- `bin/study/`：OCRエンジンや設定を比べた試験と評価のスクリプト（`ocr-sample-pages.py`、`score-ocr-engines.py`、`check-voicing-judges.py` など）。作業記録の数字を出し直すときに使う。
- `bin/annotate/`：『夏への扉』の読書注釈の試作（`generate-summer-door-glossary.py`、`build-summer-door-annotated-pdf.py` など）。

### 現在の1冊分の手順

原本は `input/bookscan-downloads/`、Pythonは `.venv-ndl`、NDLOCR-Liteは `vendor/ndlocr-lite/src`、YomiTokuは `vendor/.venv-yomitoku/bin/yomitoku`。作業は `work/searchable/作業名/`、レビュー画面は `review/作業名-voicing/` と `review/作業名-judge/`、完成品は `output/searchable/書名 - 著者.pdf`。`MAX_PAGES=8` を付けると、先頭8ページだけの試運転（作業ディレクトリは別名）になる。

段の順は、閲覧用PDF（背景補正と傾き補正）→ NDLOCR-Lite → 余白つき再認識 → YomiToku → Stockmark-OCR → パ／バ → 判断モデル → 文字層 → 書誌設定。
- **パ／バ：** 語を切り出して、濁点と半濁点のどちらに見えるかを認識モデルの確率で比べ、差がはっきりした組を確定する。Stockmark-OCR が別の綴りに読んだ語と、ひらがなの字（ぽつん、ぴたり）も候補にする（Stockmark-OCR の文字列そのものは使わない。[OCRエンジンの比較](docs/ocr-engines.md)）。画像で決まらない組は、ローカルLLMが前後の文から箇所ごとに決める。残りは人がレビュー画面で確定する。
- **判断モデル：** NDLとYomiTokuの残りの食い違いを、ローカルLLMが判断する。
- **文字層：** パ／バの辞書、LLMと人の差分、`char-map.tsv` を当てる。

```mermaid
flowchart TD
  SRC[/"原本PDF<br>input/bookscan-downloads/"/]
  SRC --> PREP["閲覧用PDF<br>背景補正・傾き補正（角度を記録）<br>prepare-trial-pdf.py"]
  SRC --> OCR["NDLOCR-Lite<br>傾き補正前の原本を読む"]
  OCR --> MARGIN["余白つき再認識<br>高さ400px以上の行を余白30pxで<br>margin-recognize.py"]
  SRC --> YOMI["YomiToku"]
  SRC --> STOCK["Stockmark-OCR（vLLM）<br>stockmark-read.py<br>文字列は文字層に使わない"]

  MARGIN --> CAND
  YOMI --> CAND
  STOCK --> CAND
  STOCK --> HIRA
  subgraph VOICING["パ／バ build-voicing-review.py"]
    CAND["候補の組（カタカナ語）<br>本に両方の綴りがある／<br>YomiTokuかStockmarkが別の綴り"] --> CROP["語を切り出し、3つの認識モデルで<br>2つの綴りの確率差を出す"]
    MARGIN --> HIRA["ひらがな：Stockmarkが別の濁点・半濁点に<br>読んだ字を、前後2字ごと切り出して確率差を出す"]
    HIRA -->|"強くStockmark側"| HFIX["直す（繰り返しの片割れも合わせる）"]
    HIRA -->|"弱い"| LLMV
    HFIX --> GLOSS
    MARGIN --> JOIN["行をまたぐ語：前後の行の切り出しを<br>つないで確率差を出し、片割れを直す"]
    JOIN --> GLOSS
    CROP -->|"強い箇所が片側だけ"| ONE["その綴りに決める"]
    CROP -->|"強い箇所が両側"| BOTH["両方正しい（人の選択も）<br>箇所ごとに直す：強い箇所は画像、<br>弱い箇所はLLMの答え"]
    CROP -->|"強い箇所なし"| LLMV["ローカルLLMに箇所ごとに聞く<br>（2つの順序、voicing-llm.tsv）"]
    LLMV -->|"全箇所が同じ答え"| ONE
    LLMV -->|"箇所で答えが分かれる"| BOTH
    LLMV -->|"決まらない"| HV["人：パ／バのレビュー画面<br>voicing-human.tsv"]
    ONE --> GLOSS[/"voicing-glossary.tsv<br>voicing-corrections.tsv"/]
    BOTH --> GLOSS
    HV -->|"両方正しいを選ぶ"| BOTH
    HV --> GLOSS
  end

  GLOSS --> DIFF
  MARGIN --> DIFF
  YOMI --> DIFF
  subgraph JUDGE["判断モデル judge-ocr-disagreements.py"]
    DIFF["NDLとYomiTokuの食い違いを差分に分ける"] -->|"パ／バ・括弧・ダッシュ・引用符・<br>濁点の付け外し・小書き・片方のみ"| SKIPD["聞かない（NDLのまま）"]
    DIFF -->|"旧字体（掴／摑など）"| OLD["YomiTokuを採る"]
    DIFF -->|"残り"| ASK["ローカルLLMに聞く<br>v1（1行）とv2（前後の行つき）、<br>それぞれ2つの順序（history.tsv）"]
    ASK -->|"YomiTokuを選ぶ"| CORR[/"judge/corrections.tsv"/]
    ASK -->|"答えが割れる"| HJ["人：判断モデルのレビュー画面<br>judge-human.tsv"]
    HJ --> CORR
  end

  PREP --> TEXT
  GLOSS --> TEXT
  CORR --> TEXT
  MAP[/"char-map.tsv（任意）"/] --> TEXT
  TEXT["文字層 rebuild-text-layer.py<br>ダッシュ・括弧 → パ／バの箇所修正 → 辞書 →<br>判断の差分 → 引用符の組み直し → 字の置き換え<br>傾き補正したページに合わせて回転"] --> FINAL["書誌設定 finalize-trial-pdf.py"]
  FINAL --> OUT[/"output/searchable/書名 - 著者.pdf"/]

  TEXT -->|"lines.tsv（段階ごとの読み）"| PROOF["抜き取り検査 build-proofread-sample.py<br>本文から200行"]
  GLOSS -.->|"人の入力を除いて同じ段を通す"| MACHINE["機械処理のみの版<br>machine/lines.tsv"]
  MACHINE --> PROOF
  PROOF --> HP["人：抜き取り検査の画面<br>proofread-human.tsv"]
  HP --> SCORE[/"proofread-score.txt<br>段階ごとの正解率"/]

  HV -.->|"保存して再実行"| CAND
  HJ -.->|"保存して再実行"| DIFF
```

NDLOCR-Lite、余白つき再認識、YomiToku、パ／バの語の切り出しは、どれも `NDLOCR_DEVICE`（`cpu` が既定、GPUなら `cuda`）で選んだ同じデバイスで動く。ローカルLLM（llama-server）は別に動かす。人が保存したTSVは、次の実行で自動判定より優先される。パ／バを先にレビューする（辞書が変わると、判断モデルの差分の前後4文字も変わるため）。

OCR、余白つき再認識、YomiTokuは、済んでいれば飛ばす。パ／バ、判断モデル、文字層は、入力の中身が変わったときだけ作り直す（ファイルの日付は見ない）。変わる完成品は上書きする（古い版は残さない。作業ディレクトリと作業履歴で足りる）。

巻末の目録（本の最後の20ページで、30行以上あり1行の平均が16字未満のページ）は、パ／バと判断モデルのレビューから外す。文字層には残る。外したいページがほかにもあれば、`work/searchable/作業名/skip-pages.txt` に `312-322` のように書く。レビュー画面の下の「次の未確認」（キーは `n`、戻るは `p`）で、まだ見ていない箇所へ移れる。選んだら次へ自動で進む。同じシリーズの本は、`VOCAB_FROM=前作の作業名`（複数ならコンマ区切り）を付けると、前作の文字層のカタカナ語を「本の中の語」の規則に足せる。前作の `voicing-human.tsv` を新しい作業ディレクトリに写しておけば、パ／バの選択も引き継げる（その本に出ない組は警告を出して無視する）。YomiTokuかLLM（llama-server）が見つからないと止まる。使わないなら `SKIP_YOMITOKU=1` や `SKIP_JUDGE=1` を付ける。1冊の中で、段の有無とデバイスは最初の実行のまま変えられない（`stages`・`device` に記録）。これらの段より前に作った作業ディレクトリは、`UPGRADE=1` を付けない限り何も変えない。

```sh
SOURCE=0101-20150604105123153_check.pdf   # data/bookscan-catalog.tsv の source
NDLOCR_DEVICE=cuda bin/build-searchable-book.sh "$SOURCE" jikan-dorobou
# 最後に、2つのレビュー画面と、まだ人が見ていない判断の数が表示される。
# 画面で選んだら「保存コマンドをコピー」を押し、端末に貼って実行する（選択をbase64で埋め込んだ
# echo '…' | base64 -d > 保存先 の1行）。「TSVだけコピー」なら wl-paste > 保存先 で保存する。
# 保存したら同じコマンドをもう一度実行する（パ／バを先に）。
# 本全体で原本と違う字を使うなら、対応表を置いてから再実行する（例: 掴を摑に）
printf 'from\tto\n掴\t摑\n' > work/searchable/jikan-dorobou/char-map.tsv

# 傾き補正したページの文字層の位置を確認（列の縦ずれの傾きが0付近ならよい）
.venv-ndl/bin/python bin/study/check-deskew-text.py \
  work/searchable/jikan-dorobou/angles.tsv work/searchable/jikan-dorobou/text-unfinalized.pdf
```

パ／バのレビューを先に済ませる。パ／バの辞書が変わると、判断モデルの差分の前後4文字も変わる。どの差分にも当たらない人の判定が出ると、判断モデルの段は止まる。

3番目の引数にLLMで作った辞書（`bin/auto-variant-glossary.py`）を渡すと、パ／バと判断モデルの段を飛ばして、その辞書で「辞書補正」版を作る（以前の手順）。

OCRは1ページ約1.2秒、余白つき再認識は約3秒（CPU）。YomiTokuは約0.7秒（GPU）。語の切り出しの読み直しは1冊1分前後。判断モデルは、初回に1冊で200〜350か所を聞く。既定の `JUDGE_PROMPT=v1+v2` では、1行だけで聞く版（v1）と、前後の行を足した版（v2）の両方で聞く。v1がYomiTokuを選び、v2がNDLと答えなかった差分だけを反映する。12Bモデルが読み込まれていれば、1冊5分ほどで終わる。聞いた結果は `work/searchable/作業名/judge/history.tsv` に残り、同じ差分は聞き直さない。考え方と検証結果は [docs/progress.md](docs/progress.md) の「傾き補正込みで4冊を作成」と「1冊を通す手順への組み込み」。

GPUを使う場合は、`.venv-ndl` の `onnxruntime` を `onnxruntime-gpu[cuda,cudnn]` に入れ替え、`NDLOCR_DEVICE=cuda` を付ける。OCRは約0.45秒、余白つき再認識は約0.75秒になる（RTX 3060）。CPUとGPUは約2%の行で読みが変わるが、精度は同等。そのため1冊は同じデバイスで通す。作業ディレクトリの `device` に最初のデバイスを記録し、違うデバイスでの再開は止まる。GPUが使えずCPUに切り替わった場合も止まる。入れ替え後も `NDLOCR_DEVICE=cpu`（既定）なら、結果は `onnxruntime` と同じ。検証は [docs/progress.md](docs/progress.md) の「GPU（CUDA）でのOCRと余白つき再認識」。

```sh
.venv-ndl/bin/pip uninstall -y onnxruntime
.venv-ndl/bin/pip install 'onnxruntime-gpu[cuda,cudnn]==1.31.1'
NDLOCR_DEVICE=cuda bin/build-searchable-book.sh "$SOURCE" jikan-dorobou

# OCRの比較用標本（3冊141ページ）と、実行結果の比較
.venv-ndl/bin/python bin/study/ocr-sample-pages.py work/ocr-engine-check
.venv-ndl/bin/python bin/study/compare-ocr-runs.py work/ocr-engine-check cpu saved cuda
.venv-ndl/bin/python bin/study/score-margin-runs.py work/ocr-engine-check ocrcpu-reccpu ocrcuda-reccuda
```

`compare-ocr-runs.py` は `work/ocr-engine-check/書籍/実行名/` にある `ocr.py --output` の結果を読む（`saved` は全冊OCRの保存分）。`score-margin-runs.py` は `書籍/margin-実行名.tsv`（`margin-recognize.py` の出力）を読む。

濁点・半濁点（バ／パ）の取り違えは、`bin/build-voicing-review.py` が片付ける。`build-searchable-book.sh` もこれを使う。
- **候補：** 本の中で両方の表記が出る組と、YomiTokuが別の表記に読んだ組。
- **自動判定（`--auto-crop`）：** 濁点・半濁点を含むカタカナ語をすべて原本から切り出し、NDLOCR-Liteの3つの認識モデルに読ませる。違う字の位置で、2つの綴りの対数確率の差（確率差）を3モデル分足す。|確率差|が8以上の箇所を「強い」とし、組をこう決める。
  - 強い箇所が片方の綴りだけを指す → その綴り。逆を指す強い箇所が5%以下なら、読み損ねとみなして多数側（ブローヒリオ183対1）。ただし強い箇所が3未満で、逆を指す箇所が弱くても1つあれば決めない。
  - 強い箇所が両方を指す → 「両方正しい」。
  - 強い箇所がないが、2か所以上の弱い箇所が全部同じ綴りを指し、確率差の合計が8以上 → その綴り（シャピ: 6.8、7.8、7.5）。
  - それ以外で強い箇所がない → `--llm-url` があれば、箇所ごとに前後の行を付けた2通りの文を、順序を入れ替えて2回LLMに聞く。2回とも同じで、弱い確率差（|確率差|が3以上）が逆を指さない答えだけを数える。全箇所が同じ答えならその綴り、箇所で分かれたら「両方正しい」。1か所でも決まらなければ人に回す。答えは `--llm-history` のTSVに残し、聞き直さない。
  - 「両方正しい」の組（自動でも、人がレビュー画面で選んだものでも）は、箇所ごとに直す。強い箇所は画像のとおり、弱い箇所はLLMの答え（上と同じ条件）で、NDLと違えば直す（ビッグ・パン→ビッグ・バン）。どちらでも決まらない箇所はNDLの読みのまま。
  組として決まっていない箇所で、読み直しとYomiTokuがNDLと違う同じ綴りを読んだら、その箇所も直す。
  - 行（またはページ）をまたぐ語（〈シャビ｜アロン〉）は組に入れず、前の行の末尾と次の行の先頭の切り出しをつないで1語として確率差を出す。確率差が逆の綴りを強く指すか、逆を少しでも指していて本の中に逆の綴りの裏付けがあれば、片割れを直す。裏付けは、組がその綴りに決まっている（プロー｜ヒリオ→ブロー｜ヒリオ）か、逆の綴りが本の中に1語として出ていて今の綴りは出ていない（プロンギッ｜ド→ブロンギッ｜ド）こと。今の綴りを強く指せば、本の中の語と違っても直さない（メイプ｜ル）。ページ番号はOCRの行に入らないので、ページの最後の行と次のページの最初の行もつなぐ。
  画面では、LLMで決めた組と修正に【LLM】の印が付く。
- **レビュー画面：** 組ごとに、ページの縮小画像・行・3倍拡大を並べる。選択肢は2つの綴り、「両方正しい」、「どちらも違う」（正しい綴りを書く）。自動修正は最後に並び、同じ語の修正は1項目にまとまる（1回の選択でその語の全箇所に当たる）。「直さない」を選べる。人が選んだものだけが、画面の下のTSV（a、b、choice。自動修正は `fix:元の綴り→直した綴り`。以前の箇所ごとの `fix:ID` も読む）にまとまる。それを `--human` に渡すと、自動判定より優先される。
- **辞書と修正：** `--glossary-out` が、人の選択、次に自動判定から、`--fix-variants` 用の辞書を書き出す。人の選択が連鎖するとき（バーセブトロン＜パーセブトロン＜パーセプトロン）は、最後に勝つ語だけを辞書に入れる。負けた語が勝った語を負かしていても、その語は辞書に入れない。選択が輪になったときだけ止まる。`--corrections-out` は、自動修正と「どちらも違う」の箇所ごとの修正を書き出す。連鎖の先の語と2文字以上違う読み（辞書の1文字違いの読み替えでは届かない）も、ここで箇所ごとに直す。これは `rebuild-text-layer.py --word-corrections` が、括弧の補正のあと、辞書の前に当てる。行をまたぐカタカナ語の片割れ（パター｜ン）は組に入れない（上のつないだ画像で直す）。

```sh
.venv-ndl/bin/python bin/build-voicing-review.py input/bookscan-downloads/$SOURCE \
  $WORK/ocr review/$SLUG-voicing --ocr-stem "$STEM" --recognized $WORK/margin.tsv \
  --yomitoku-dir $WORK/yomitoku --auto-crop --device cuda \
  --llm-url http://127.0.0.1:8080/v1/chat/completions --llm-history $WORK/voicing-llm.tsv \
  --human $WORK/voicing-human.tsv --glossary-out $WORK/voicing-glossary.tsv
```

`--yomitoku-dir` は省略できる（本の中で両方の表記が出る組だけになる）。`--human` には、以前の辞書形式のファイル（`term`・`variants`・`note`）も渡せる。確定した辞書を正解として自動判定を採点するには、`bin/study/check-voicing-judges.py 原本PDF OCRディレクトリ 辞書TSV 出力TSV --ocr-stem STEM --recognized margin.tsv --yomitoku-dir DIR --device cuda` を使う。NDLの読み、切り出しの読み、確率差の判定と、LLMの判定（`--llm-sample N` か `--llm-undecided`。llama-server）を出現箇所ごとに比べる。`--pairs-out` は組ごとの確率差の合計と自動判定を、`--human` の「両方正しい」の組も含めて書き出す。`build-searchable-book.sh` は、判断モデルの段が有効なとき（`SKIP_JUDGE` なし）にLLMを渡し、答えを `work/searchable/作業名/voicing-llm.tsv` に残す。`build-searchable-book.sh` が受け取る辞書は1つなので、LLMで作った `variant-glossary.tsv` とは別の版になる。

規則と画像で直せなかった、NDLとYomiTokuの読みの食い違い（漢字の取り違えなど）は、`bin/judge-ocr-disagreements.py` でローカルLLMに判断させる。2つのOCRの行を座標で対応させて、差分ごとに分ける。パ／バ、括弧、`"`（あとで〝〟に組み直す）、ダッシュ、濁点の付け外し、小書きの仮名、片方にしかない文字は聞かない。残りを、行の2通りの表記で順序を入れ替えて2回聞き、2回ともYomiTokuを選んだ差分だけを `corrections.tsv` に書き出す。聞いた結果は `history.tsv` に追記され、同じ差分は聞き直さない。レビュー画面では、LLMの答えが割れた差分だけを本体に並べる。2回とも同じ答えだった差分と規則で決めた差分は、折りたたみの別枠に入れる（だいたい当たっている）。画面で選んだ結果をTSVで保存して `--human` に渡すと、人の判定が常に優先される。1か所で選ぶと、前後4文字と2つの読みが同じ箇所にも同じ判定が入る（画面でも作り直しでも）。カタカナ語の中の差分（シンゲン［ー／―］フー）は、前後4文字ではなく語全体で同じ箇所に入る。`--series 作業ディレクトリ`（`build-searchable-book.sh` では `VOCAB_FROM` の本）を渡すと、その本で人が選んだカタカナ語の中の判定も当てる。差分は `rebuild-text-layer.py --corrections` が、ほかの補正のあと、引用符を組み直す前に当てる。前後4文字が一致しないと、適用せずに止まる。NDLの字が新字体で、YomiTokuの字がその旧字体（掴／摑、顛／顚など）の差分は、聞かずにYomiTokuを採る。カタカナ語の中の差分は「本の中の語」の規則で決める。片方の読みの語だけが本の他の場所に出れば、聞かずにその読みを採る（YomiTokuの語は2回以上要る）。両方の語が出ても、NDLの語がYomiTokuの語の20倍以上出ればNDLのままにする（キャシディ162回とキャンディ2回）。行頭で、余白つき再認識が「一」、余白なしのNDLとYomiTokuが「「」と読んだ差分は、聞かずに「「」を採る（余白つき再認識は行頭の細い「を一にすることがある）。規則で聞かなかった差分も、人の判定があればそれを使う。線や記号（一・―・ー・「」など）の差分は、レビュー画面で6倍に拡大して印を付ける。本全体で原本と違う字を使い分けている場合（この本はすべて摑なのに、OCRは掴と読む箇所が残るなど）は、`rebuild-text-layer.py --char-map 対応表TSV`（列は `from`・`to`）で、差分を当てたあとに1文字ずつ置き換える。横書きの技術書のように、読点・句点を `，．` で組む本は、`--punctuation`（`build-searchable-book.sh` では `work/searchable/作業名/punctuation.txt`）にその2字を書く。OCRは同じ字を `,` `.` `、` `。` と読み分けるので、文字層では `--char-map` のあとに、日本語に接するものをこの2字にそろえる（半角英数に挟まれた `1.5` や `www.example.jp`、`...` は残す）。判断モデルにも同じファイルを渡し、読点どうし・句点どうしの形の違いは聞かない。

```sh
.venv-ndl/bin/python bin/judge-ocr-disagreements.py input/bookscan-downloads/$SOURCE $WORK/ocr \
  work/voicing/$SLUG/yomitoku work/judge/$SLUG review/$SLUG-judge --ocr-stem "$STEM" \
  --recognized $WORK/margin.tsv --glossary $WORK/voicing-glossary.tsv \
  --human work/eval/$SLUG-judge-human.tsv --title "$SLUG LLM判断のレビュー"
# rebuild-text-layer.py に --corrections work/judge/$SLUG/corrections.tsv を足して文字層を作る
```

ほかのOCRとは `bin/study/score-ocr-engines.py` で比べる。エンジンは `ndl:実行名`・`margin:実行名`・`yomitoku:実行名` で指定する。行の区切りや記号の表記に左右されない採点で、`--diff A B` を付けると、無作為ページでAとBが食い違った行を出す。YomiTokuは別の環境で動かす。

```sh
../bookscan/vendor/.venv-yomitoku/bin/yomitoku work/ocr-engine-check/tiger/subset.pdf \
  -f json -o work/ocr-engine-check/tiger/yomitoku -d cuda --dpi 300 --ignore_ruby
.venv-ndl/bin/python bin/study/score-ocr-engines.py work/ocr-engine-check \
  ndl:cpu margin:ocrcpu-reccpu yomitoku:yomitoku --diff margin:ocrcpu-reccpu yomitoku:yomitoku
```

以下は以前のOCR比較で使ったコマンド。このチェックアウトには当時の `.venv-ndl/` と作業データがなく、原本は隣の `bookscan/pdf/` にある。原本と生成物はGitに含めない。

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

ruby bin/study/compare-ocr.rb \
  work/ndl/page-012/page-012-000.json \
  work/paddle/page-012/page-012-000_res.json

# 差がある文字位置も表示
ruby bin/study/compare-ocr.rb --details \
  work/ndl/page-012/page-012-000.json \
  work/paddle/page-012/page-012-000_res.json

# 原本画像と2つのOCRを1画面でレビュー（Firefoxで直接開ける）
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
firefox-developer-edition review/page-012.html
```

PaddleOCR 3.7.0 の PP-OCRv6 では日本語の `--lang` は `ja` ではなく `japan`。各OCRのJSONは別々に保存し、比較時に座標で縦列を対応付ける。比較値は食い違いの量であり、正解率ではない。現状、PaddleOCRは検証用の参考表示にとどめ、本文の自動採用・多数決には使わない。

NDLOCR-LiteのJSONと同じ場所にXMLがあれば、比較スクリプトは本文に対応しないPaddleOCR領域をルビ・ノンブルとして分類する。ページ12ではルビ「きぜん」とノンブル「10」を分類できた。

レビューHTMLは画像を埋め込んだ単独ファイル。列ごとに差を黄色で示し、列を選ぶと原本の位置を赤枠で表示する。ルビはNDLOCR-Liteの検出枠を切り出して付属の3つの文字認識モデルに読ませ、PaddleOCRと並べる。ノンブルは本文照合前に除外する。生成物は `review/` に置き、Gitには含めない。

追加評価の [PDF 4ページ](review/page-004.html)、[PDF 19ページ](review/page-019.html)、[PDF 20ページ](review/page-020.html) もローカルに生成済み。ルビの原本確認にはページを開いてルビの行を選ぶ。未分類のPaddleOCR候補には認識スコアを表示し、低スコアは「未分類・低信頼」と区別する。

原本画像で確認した3か所のルビは `eval/ruby-gold.tsv` に記録した。`ruby bin/study/score-ruby.rb` で保存済みOCR結果との完全一致を再計算できる。判読がまだ曖昧な箇所は採点対象に入れない。

PDF 4ページの登場人物一覧から作った辞書候補は `data/cast-seed.tsv`。`confirmed` は画像で表記を確認済み、`needs_review` はOCR間の不一致などが残っている。未確認候補は本文の自動修正に使わない。

登場人物一覧のように点線リーダーがあるページは、比較時に `--ignore-leaders` を付けると繰り返しの `……` / `...` だけ無視できる。名前中の `・` と `ー` は差分として残す。例えば:

```sh
ruby bin/study/compare-ocr.rb --details --ignore-leaders \
  work/ndl/page-004/page-004-000.json \
  work/paddle/page-004/page-004-000_res.json

ruby bin/study/build-review.rb --ignore-leaders \
  work/sample/page-004-000.jpg \
  work/ndl/page-004/page-004-000.json \
  work/paddle/page-004/page-004-000_res.json \
  review/page-004.html
```

設計と進捗は [docs/progress.md](docs/progress.md) に記録する。ePub化の方針（青空文庫形式で書き出して AozoraEpub3 で変換する案）と調査結果は [docs/epub-plan.md](docs/epub-plan.md)。[data/epub-candidates.tsv](data/epub-candidates.tsv) は旧EPUB方針での一次選別結果であり、検索可能PDFの対象を絞る根拠には使わない。

### 抜き取り検査（成功率の見積もり）

本全体の正解テキストはないので、本文の行を無作為に選んで人が正解を決め、その行で段階ごとの字の誤り率を出す。`build-searchable-book.sh` が1冊を通すたびに、そのためのデータを作る。

- 文字層を作るときに、`rebuild-text-layer.py --dump-lines` で、行ごとの各段階の読み（NDLの生の読み、余白つき再認識、規則での補正、判断モデルと人の判定、完成）を `work/searchable/作業名/lines.tsv` に書き出す。
- 人の入力を一切使わない版（機械処理のみ）も作る。パ／バの段は、同じ実行で人の選択を除いた辞書と修正を `--machine-out` で `work/searchable/作業名/machine/` に書く。判断モデルの段は、その辞書で `--no-review`（修正だけ書く）で回し直す。LLMの回答は本の履歴を `--history` で共有するので、聞き直さない。文字層の段は、`char-map.tsv`、`punctuation.txt`、`skip-pages.txt`、`VOCAB_FROM` の語彙と判定も除いて作り直し、`machine/lines.tsv` だけを残す。
- 抜き取り検査の画面 `review/作業名-proofread/index.html` を作る。保存先は `work/searchable/作業名/proofread-human.tsv`。保存してからもう一度実行すると、段階ごとの採点（機械処理のみの版も含む）が `proofread-score.txt` に書かれ、表が表示される。

`bin/build-proofread-sample.py` を直接使う場合:

```sh
W=work/searchable/hoshi-wo-tsugu-mono
bin/build-proofread-sample.py input/bookscan-downloads/0101-20150604111029956_check.pdf $W/lines.tsv $W/yomitoku \
  review/hoshi-wo-tsugu-mono-proofread --human $W/proofread-human.tsv \
  --ocr-dir $W/ocr --ocr-stem 0101-20150604111029956_check --title "星を継ぐもの 抜き取り検査"
# 保存したら、同じコマンドに --score --machine-lines $W/machine/lines.tsv を付けて採点する
```

本文の縦書きの行（4字以上、ルビより幅のある行、巻末目録と `skip-pages.txt` を除く）から、乱数の種（`--seed`、既定1）で `--count` 行（既定200）を選ぶ。選んだ行は `sample.tsv` に残り、作り直しても同じ行を使う（判定が増えて文字が変わっても、検査済みの正解がずれない）。選び直すのは `--resample` のときだけ。各段階の読み（YomiTokuは座標で対応させた行）は作り直すたびに更新する。画面では、原本の行の画像の横に、候補（完成、YomiToku、NDLの再認識、NDLの生の読みのうち違うもの）を同じ字の大きさで縦書きに並べる。原本と同じ候補をクリックすれば次へ進み、どれも違えば書き、行の切り出しがおかしければ除外する。`--score` は、空白を除き、全角の英数・記号（？、Ａ）を半角とみなした編集距離で、段階ごとの字と行の正解率、1万字あたりの誤り数と、行の再標本化による95%区間（誤りが0なら3の法則の上限）を出し、完成版がまだ間違えている行を並べる。候補から選ぶ方式なので、どの候補も同じ字を間違えていると見落としやすい（誤り率は低めに出うる）。

## 成果物の保管（Google Drive）

`output/` と `work/` はGitに入らない（`work/` のうち、本文を含まない辞書・語彙、人の判定と補正のTSV、集計の一部だけは `.gitignore` で名前を挙げて入れている）。そのため、完成品はGoogle Driveの `bookscan-epub/` に、このリポジトリと同じフォルダ構成で置く。Driveには `rclone` のリモート `gdrive:` で接続する。リモートは自分で作ったOAuthクライアントIDを使い、scope は `drive.file`（rcloneが置いたファイルとフォルダにだけ触れる）。ブラウザから入れたファイルは、rcloneからは見えない。OAuthアプリは本番に公開してあるので、許可は期限切れにならない。ホームページとプライバシーポリシーは https://kusanaginoturugi.github.io/rclone/ に置いてある。別のマシンでは `~/.config/rclone/rclone.conf` の `[gdrive]` をコピーするか、同じクライアントIDで `rclone config` する。

**作業を始める前に `git pull` と `bin/sync-drive.sh pull`、終わったら `bin/sync-drive.sh push` を実行する。** 自宅とこのマシンの両方で作業するので、Git に入れられないファイル（本文の行を含む `overrides.tsv`・`proofread-human.tsv`、LLM の答えの履歴など）は Drive でしか行き来しない。

```sh
bin/sync-drive.sh pull             # Driveから（新しい方が勝つ。消さない）
bin/sync-drive.sh push             # Driveへ
bin/sync-drive.sh push --dry-run   # 送るものだけ見る（rclone のオプションはそのまま渡る）
REVIEW=1 bin/sync-drive.sh pull    # review/ も
```

- 対象は `work/searchable`・`work/epub` と判定の置き場（`work/eval`・`work/judge`・`work/judge-bench`・`work/format-triage`）、`output/`。古い検証用のディレクトリは手元だけに置く。
- `ocr/` と `yomitoku/` は1ページに複数ファイルあって数が多いので、`push` が `*.done` のある本ごとに `ocr.tar.gz`・`yomitoku.tar.gz` にまとめ、`pull` がこのマシンにまだないものだけを展開する。すでにある `ocr/` は、Drive の版と違っても置き換えない（このマシンの文字層はそれから作ったため。CPU と CUDA で読みが約2%違う）。Drive の版に替えるなら、`ocr/` を消して `pull` する。
- 作業ディレクトリの PDF（`sanitized.pdf`・`text-unfinalized.pdf` など）は送らない。パイプラインが原本と `ocr/` から作り直す。ただし `VOCAB_FROM` は前作の `text-unfinalized.pdf` を読むので、前作を一度 `build-searchable-book.sh` で作り直してから使う。
- `review/` は画像が数万あり作り直せるので、`REVIEW=1` のときだけ。
- 新しい方が勝つ（`rclone copy --update`）ので、同じファイルを両方のマシンで直すと古い方の変更は消える。始める前の `pull` を忘れない。

`rclone sync` は送り先にしかないファイルを消すので使わない。中身は買った本のスキャンなので、共有リンク（`rclone link` やブラウザの「リンクを知っている全員」）は作らない。

## BOOKSCAN PDF の閲覧用コピー

原本は別プロジェクトの `../bookscan/pdf/`、このプロジェクトで作る閲覧用コピーは `output/readable-pdf/`。83冊の書誌候補は `data/bookscan-catalog.tsv` に記録し、元のランダム名との対応を残す。書名と著者から `書名 - 著者.pdf` を作る。書誌情報は主に表紙OCRから作った候補なので、必要に応じて原画像で校正する。

```sh
/usr/bin/python bin/prepare-books.py
```

`bin/prepare-books.py` は `pikepdf`・`scipy`・`numpy`・`Pillow` を使い、シバンは `/usr/bin/python`。現在の環境では `/usr/bin/python` にも `../bookscan/vendor/.venv-ndlocr` にも `pikepdf` がなく、`/usr/bin/python` には `scipy` もないため、このままでは動かない。`output/readable-pdf/` も現在のチェックアウトにはない。検索可能PDFの試験では、代わりに `bin/prepare-trial-pdf.py`（`pypdf` と `cv2` を使う1冊ずつの版）で `output/trial/*-sanitized.pdf` を作っている。

このスクリプトは画像PDFの本文ページを判別し、紙色が強いページだけ背景を白く補正する。縦組みの列から傾きを確信できたページのみ回転する。ページごとの表示サイズが揺れないよう、余白は切らずに原本のページ枠を保持する。表紙・カラー図版の画像は再圧縮しない。PDFの基本情報には書名と著者を、XMPには翻訳者・文庫名・元ファイル名を記録する。完了冊数と処理数は `output/readable-pdf/conversion.tsv` で確認できる。

処理は途中で再実行できる。既に全ページがある出力PDFは飛ばし、ページ数が不足する試験出力は作り直す。原本はそのまま残す。
書誌を修正した本だけ作り直す場合は `--only 元ファイル名 --force` を使う。

## 検索可能PDFへの方針変更

このプロジェクトで生成する閲覧用コピーの各ページ画像とページ枠を保持し、NDLOCR-Liteの本文認識結果を透明なテキスト層として重ねる。縦書きは原本の列順（右から左）と列内の行順（上から下）で文字抽出できるようにし、座標とテキストの対応も保持する。傾き補正するページでは補正前の画像もOCRし、補正後の画像へ文字座標を変換する。別プロジェクトの原本PDF、閲覧用PDF、OCR結果は別々に保存する。現在の試験では、閲覧用コピーとして `bin/prepare-trial-pdf.py` で作った `output/trial/*-sanitized.pdf` を使う。傾き補正前のOCR座標を補正後の画像へ移す変換は `bin/deskew-study.py` で6ページだけ試し、1冊分の処理には組み込んでいない。『インフィニティ・リミテッド（上）』は `--no-deskew` で傾き補正せずに作った。

### 3冊目：『夏への扉』（余白つき再認識を最初から使う手順）

完成品は `output/trial/夏への扉 - ロバート・A・ハインライン.pdf`（Git管理外）。356ページ。保存済みOCRのない本に、上巻で決めた規則を最初から当てた。原本をOCRして行枠を得たあと、`bin/margin-recognize.py` で認識モデルだけを余白つきで再実行する。高さ400px以上の縦書き行は余白30pxの読み、それより低い行（短い会話行・ノンブル・奥付など）は保存済みOCRの読みを使い、`--fix-dashes` を当てる。さらに、画像で確認した15語の辞書 `work/eval/summer-door-glossary.tsv` と `--fix-variants` で、濁点と半濁点の取り違え（ビート→ピート、ポストン→ボストンなど）を直す。個別補正はまだない。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
STEM=0101-20150604095752068_check
$PY bin/prepare-trial-pdf.py "${STEM}.pdf" output/trial/summer-door-sanitized.pdf --no-deskew
$PY ../bookscan/vendor/ndlocr-lite/src/ocr.py \
  --sourcepdf ../bookscan/pdf/"${STEM}.pdf" \
  --output work/trial/summer-door-ocr \
  --pdf-output output/trial/summer-door-original-ocr.pdf \
  --pdf-render-dpi 300
$PY bin/margin-recognize.py work/margin/summer-door.tsv \
  --pdf ../bookscan/pdf/"${STEM}.pdf" \
  --ocr-dir work/trial/summer-door-ocr --ocr-stem "$STEM"
$PY bin/rebuild-text-layer.py \
  output/trial/summer-door-sanitized.pdf work/trial/summer-door-ocr \
  output/trial/summer-door-text-unfinalized-v2.pdf --ocr-stem "$STEM" \
  --recognized work/margin/summer-door.tsv --column margin30 --min-height 400 --fix-dashes \
  --glossary work/eval/summer-door-glossary.tsv --fix-variants
$PY bin/finalize-trial-pdf.py \
  output/trial/summer-door-sanitized.pdf \
  output/trial/summer-door-text-unfinalized-v2.pdf \
  'output/trial/夏への扉 - ロバート・A・ハインライン.pdf' \
  --catalog-source "${STEM}.pdf"
```

OCRは約7分、余白つき再認識は約17分（CPUのみ）。`--min-height` より低い行は `--recognized` の列を使わず保存済みOCRの読みを残す。`--fix-variants` は辞書の確認済みの語について、バ行とパ行の1文字だけが違う読みを辞書の表記に置き換え、置き換えた件数を表示する。長いカタカナ語の一部（ペルシャのペルなど）や、辞書に載っている別の語は置き換えない。行をまたいで分かれた語は対象外。辞書候補は `bin/study/extract-glossary-candidates.py` で抜き出し、`work/eval/summer-door-glossary-candidates.tsv` に置いた。

### 『夏への扉』の読書用注釈試作

`data/summer-door-reading-notes.json` の2項目を、完成PDFのページ21・23・24にPDF標準のメモ注釈として埋め込んだ。注釈はページ上部の余白に置き、本文画像と文字層は変更しない。完成品は残し、別ファイル `output/trial/夏への扉 - ロバート・A・ハインライン 注釈試作 Firefox版 薄色右開き.pdf`（Git管理外）を作る。Firefoxの黄色い注釈アイコンを隠し、淡い灰色の吹き出しをページに描いた。吹き出しはマウスオーバーで説明を表示し、クリックで固定する。隣の「↗」は出典ページへのリンクで、Firefox内蔵PDFビューアが新しいタブで開く指定を付けた。本文の偶数ページ176枚の左端に残ったスキャン線を、白い細帯で覆った。Readest向けにPDFの `/ViewerPreferences /Direction /R2L` を設定し、見開きを右開きとして自動判定できるようにした。追加候補は [`data/summer-door-note-candidates.md`](data/summer-door-note-candidates.md) に、1956年以前の現実の情報だけを使って選定した。

```sh
../bookscan/vendor/.venv-ndlocr/bin/python bin/annotate/embed-reading-notes.py \
  'output/trial/夏への扉 - ロバート・A・ハインライン.pdf' \
  data/summer-door-reading-notes.json work/trial/summer-door-ocr \
  0101-20150604095752068_check \
  '/tmp/bookscan-summer-door-pale-notes.pdf'
../bookscan/vendor/.venv-ndlocr/bin/python bin/annotate/mask-scan-edge.py \
  '/tmp/bookscan-summer-door-pale-notes.pdf' \
  '/tmp/bookscan-summer-door-pale-edge.pdf' \
  --even-pages 4-354 --side left --pixels 8
../bookscan/vendor/.venv-ndlocr/bin/python bin/annotate/set-pdf-direction.py \
  '/tmp/bookscan-summer-door-pale-edge.pdf' \
  'output/trial/夏への扉 - ロバート・A・ハインライン 注釈試作 Firefox版 薄色右開き.pdf' \
  --direction rtl
```

### 2冊目の試験：『インフィニティ・リミテッド（上）』

完成品は `output/trial/インフィニティ・リミテッド（上） - ジェイムズ・P・ホーガン.pdf`（Git管理外）。388ページの原本を補正前にOCRし、画像を保持したPDFへ透明テキスト層を重ねた。画像で表記を確認した13語は `work/eval/infinity-upper-glossary.tsv`、個別のOCR補正7行は `work/eval/infinity-upper-overrides.tsv` に記録した。全文から抽出した未確認の頻出語候補は `work/eval/infinity-upper-glossary-candidates.tsv` に分け、自動補正には使わない。

画像と文字層のレビューは `review/infinity-upper-eval/index.html`、辞書候補上位30語の画像は `review/infinity-upper-glossary/index.html`、ローカルLLMで選んだ20行は `review/infinity-upper-llm/index.html` にある。これらもGit管理外。方法と結果は [docs/progress.md](docs/progress.md) に記録した。

傾き補正候補6ページの前後OCR比較と、補正前OCRの座標を回転して重ねた試験PDFは [比較レビュー](work/deskew-study/index.html) にまとめた。`bin/deskew-study.py --score` で保存済みの正解行を再採点できる。完成品388ページには補正を反映していない。

`bin/ocr-sensitivity.py` は同じ6ページで保存済みの行枠を使い、NDLOCR-Liteの認識モデルだけを再実行する。行枠の幅、画素の揺らし、余白の追加（`--pad-sweep`）で認識結果がどう変わるかを `work/ocr-sensitivity/` に出す。

`bin/margin-recognize.py` は1冊分の保存済みOCRの行枠を使い、縦書きの行画像に余白を足して認識モデルだけを再実行する。`--score` で正解TSVと照合する。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
$PY bin/margin-recognize.py work/margin/infinity-upper.tsv \
  --pdf ../bookscan/pdf/0101-20150604103726242_check.pdf \
  --ocr-dir work/trial/infinity-upper-ocr --ocr-stem 0101-20150604103726242_check
$PY bin/margin-recognize.py work/margin/infinity-upper.tsv \
  --score work/margin/gold-random.tsv work/margin/gold-existing.tsv
```

余白30pxの結果で文字層を作り直した版は `output/trial/インフィニティ・リミテッド（上） - ジェイムズ・P・ホーガン v2.pdf`（Git管理外）。従来の完成品と並べて置き、置き換えるかは未決定。v2は `--min-height` を付けずに作ったため、短い行の閉じかぎ括弧の脱落などを含む（[docs/progress.md](docs/progress.md)）。`--fix-dashes` は縦書き行で、前後どちらも英数字でない `-` を `―` にする。`--fix-brackets` は縦書き行で `<>` `＜＞` を〈〉にし、`"` をページ内の読み順で〝〟の開き・閉じが交互になるよう戻す。数が合わないページは `"` のまま残し、ページ番号を表示する。`bin/build-searchable-book.sh` は常にこのオプションを付けるが、作成済みの本の文字層には入っていない。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
STEM=0101-20150604103726242_check
$PY bin/rebuild-text-layer.py \
  output/trial/infinity-upper-sanitized.pdf work/trial/infinity-upper-ocr \
  output/trial/infinity-upper-text-unfinalized-v2.pdf --ocr-stem "$STEM" \
  --glossary work/eval/infinity-upper-glossary.tsv \
  --overrides work/eval/infinity-upper-overrides.tsv \
  --recognized work/margin/infinity-upper.tsv --column margin30 --fix-dashes
$PY bin/finalize-trial-pdf.py \
  output/trial/infinity-upper-sanitized.pdf \
  output/trial/infinity-upper-text-unfinalized-v2.pdf \
  'output/trial/インフィニティ・リミテッド（上） - ジェイムズ・P・ホーガン v2.pdf' \
  --catalog-source "${STEM}.pdf"
```

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
STEM=0101-20150604103726242_check
$PY bin/prepare-trial-pdf.py "${STEM}.pdf" output/trial/infinity-upper-sanitized.pdf --no-deskew
$PY ../bookscan/vendor/ndlocr-lite/src/ocr.py \
  --sourcepdf ../bookscan/pdf/"${STEM}.pdf" \
  --output work/trial/infinity-upper-ocr \
  --pdf-output output/trial/infinity-upper-original-ocr.pdf \
  --pdf-render-dpi 300
$PY bin/rebuild-text-layer.py \
  output/trial/infinity-upper-sanitized.pdf work/trial/infinity-upper-ocr \
  output/trial/infinity-upper-text-unfinalized.pdf --ocr-stem "$STEM" \
  --glossary work/eval/infinity-upper-glossary.tsv \
  --overrides work/eval/infinity-upper-overrides.tsv
$PY bin/finalize-trial-pdf.py \
  output/trial/infinity-upper-sanitized.pdf \
  output/trial/infinity-upper-text-unfinalized.pdf \
  'output/trial/インフィニティ・リミテッド（上） - ジェイムズ・P・ホーガン.pdf' \
  --catalog-source "${STEM}.pdf"
```

ルビを本文へ組み込むEPUB特有の処理は不要になる。ルビ画像は残るが、読み上げ時の発音やルビ自体の検索は本文OCRだけでは保証できない。必要になった場合に限り、ルビを別途OCRして扱いを決める。読み上げはPDF閲覧アプリの機能と抽出順に依存するため、実際に使うアプリで確認する。実装と検証手順は [docs/progress.md](docs/progress.md) の最新方針を参照。

### 1冊目の試験：『虎よ、虎よ！』

旧選別で文字配置が重要とした本を364ページ処理した。空白修正版は `output/trial/虎よ、虎よ！ - アルフレッド・ベスター 空白修正.pdf`（Git管理外）。`../bookscan/vendor/.venv-ndlocr/bin/python` とNDLOCR-LiteのPDF文字層機能を使用する。再現手順:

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
$PY bin/finalize-trial-pdf.py \
  output/trial/tiger-sanitized.pdf \
  output/trial/tiger-searchable-unfinalized.pdf \
  'output/trial/虎よ、虎よ！ - アルフレッド・ベスター.pdf'
$PY bin/rebuild-text-layer.py \
  output/trial/tiger-sanitized.pdf work/trial/tiger-full \
  output/trial/tiger-text-normalized.pdf \
  --overrides work/eval/tiger-overrides.tsv \
  --glossary work/eval/tiger-glossary.tsv
$PY bin/finalize-trial-pdf.py \
  output/trial/tiger-sanitized.pdf output/trial/tiger-text-normalized.pdf \
  'output/trial/虎よ、虎よ！ - アルフレッド・ベスター 空白修正.pdf'
```

`prepare-trial-pdf.py`・`rebuild-text-layer.py`・`finalize-trial-pdf.py`・`margin-recognize.py` と、`deskew-study.py` の準備段階は、出力が既にあると止まる。`ocr-sensitivity.py` は `variants.tsv`（`--pad-sweep` では `pad-sweep.tsv`）があると止まる。`evaluate-trial-pdf.py`・`rank-ocr-lines.py`・`build-glossary-review.py`・`extract-glossary-candidates.py` と、`deskew-study.py --score` の `report.json`・`index.html` は既存の出力を上書きする。この本で傾き補正したページは0なので、上の手順では閲覧用PDFを直接OCRした。全364ページのOCR結果は `work/trial/tiger-full/` に残る。検索・画像照合の結果と特殊な組版ページの制約は [docs/progress.md](docs/progress.md) に記録した。読み上げアプリでの実聴は未確認。

### OCR文字層の評価

`bin/study/evaluate-trial-pdf.py` は通常ページ10件を固定シードで選び、例外ページと抽出が空のページも画像でレビューできるHTMLを作る。画像と照合した正解行を `work/eval/tiger-gold.tsv` に、検索したい語を `work/eval/tiger-queries.tsv` に保存する。これらの本文データはGit管理外。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
$PY bin/study/evaluate-trial-pdf.py \
  'output/trial/虎よ、虎よ！ - アルフレッド・ベスター 空白修正.pdf' \
  work/trial/tiger-full review/tiger-eval \
  --gold work/eval/tiger-gold.tsv \
  --queries work/eval/tiger-queries.tsv --normalized-text-layer \
  --overrides work/eval/tiger-overrides.tsv \
  --glossary work/eval/tiger-glossary.tsv
```

結果は `review/tiger-eval/index.html` と `review/tiger-eval/report.json`。通常ページ10行・425文字では編集差0、例外ページ5行・54文字では編集差3。画像で確認した検索語12件のうち5件はPDF文字層に見つからず、いずれも特殊組版ページだった。この小標本を本全体の正解率とみなさない。詳しくは [進捗と設計メモ](docs/progress.md)。

`--ocr-stem` の既定値 `tiger-sanitized` と `--special-pages` の既定値 `155,192,257,311,316,321` は『虎よ、虎よ！』用。上の例はOCRのファイル名が `tiger-sanitized_*.json` なので既定値で動く。『インフィニティ・リミテッド（上）』の `review/infinity-upper-eval/` は次の指定で作った。完成品の文字層は4ページ・行10を直す前の補正で作ったため、直した補正ファイルで再実行すると4ページが不一致として報告される。`--recognized` で作ったv2の文字層は保存済みOCRのJSONと一致しないので、このスクリプトでは評価できない。

```sh
PY=../bookscan/vendor/.venv-ndlocr/bin/python
STEM=0101-20150604103726242_check
$PY bin/study/evaluate-trial-pdf.py \
  'output/trial/インフィニティ・リミテッド（上） - ジェイムズ・P・ホーガン.pdf' \
  work/trial/infinity-upper-ocr review/infinity-upper-eval --ocr-stem "$STEM" \
  --queries work/eval/infinity-upper-queries.tsv --normalized-text-layer \
  --overrides work/eval/infinity-upper-overrides.tsv \
  --glossary work/eval/infinity-upper-glossary.tsv \
  --special-pages 4,12,19,20,49,100,113,285,311,367,376
```

`bin/study/extract-glossary-candidates.py` はPDF全文から繰り返し現れるカタカナ語を集める。今回の候補100件は `work/eval/tiger-glossary-candidates.tsv`（Git管理外）に保存した。原本画像で確認した語だけを `work/eval/tiger-glossary.tsv` の `verified=yes` として使う。語中の空白だけをつなぎ、話者名とセリフの区切りなどは残す。

ルビ近傍の空白などを優先してローカルLLMに文章の違和感を採点させる場合は、OpenAI互換のローカルサーバーを起動してから `bin/study/rank-ocr-lines.py` を使う。`--url` でサーバーを、`--glossary` で確認済み辞書を指定できる。今回の20行の結果は `review/tiger-llm/index.html` と `ranked.tsv`（Git管理外）。レビューには元OCRと修正版PDFの文字層を両方表示する。高スコアにも詩や意図的な反復が混じるため、原本画像で確認してから修正する。画像で確認した個別補正は `work/eval/tiger-overrides.tsv`（Git管理外）に記録する。
