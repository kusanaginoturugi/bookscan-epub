# 使用の手引き

1冊を「検索可能PDF」と「ePub」にするまでの操作を、作業の順にまとめる。各段の考え方と検証の経緯は [README](../README.md) と [作業記録](progress.md) にある。ここでは、何を実行し、どこに何を保存し、いつ作り直すかだけを書く。

## 全体の流れ

```text
原本PDF ─ build-searchable-book.sh ─┬─ 検索可能PDF（output/searchable/）
                                    │   ↑ パ／バ・判断モデル・抜き取り検査のレビュー
                                    │     （保存して再実行）
                                    └─ lines.tsv ─ build-epub.sh ─ ePub（output/epub/）
                                                      ↑ ルビ検算レビュー・括弧の確認
                                                        （保存して再実行）
```

1. `bin/build-searchable-book.sh` で検索可能PDFを作る。出てきたレビュー画面で人が判定し、保存して同じコマンドを再実行する。要確認が0になるまで繰り返す。
2. `bin/build-epub.sh` で ePub を作る。ルビ検算レビューと括弧不一致の一覧を見て、直すものを保存して再実行する。
3. 本文の誤字を見つけたら `overrides.tsv` に足して、1 から作り直す（ePub の本文は検索可能PDFの文字層から作るため）。

作業名（SLUG）は `hoshi-wo-tsugu-mono` のようなローマ字の名前で、`work/searchable/SLUG/`、`work/epub/SLUG/`、`review/SLUG-*/` に使う。原本は `data/bookscan-catalog.tsv` の `source` 列のファイル名（例 `0101-20150604111029956_check.pdf`）で指定する。

## 準備

| もの | 置き場所・確認 |
|---|---|
| 原本PDF | `input/bookscan-downloads/`（`BOOKSCAN_PDF_DIR` で変更可） |
| 書誌 | `data/bookscan-catalog.tsv` に `source`・`title`・`author`・`translator` がある |
| Python | `.venv-ndl/`（GPUなら `onnxruntime-gpu[cuda,cudnn]` に入れ替える） |
| NDLOCR-Lite | `vendor/ndlocr-lite/src` |
| YomiToku | `vendor/.venv-yomitoku/bin/yomitoku` |
| Stockmark-OCR | パ／バの段の第3の読み。Docker と `vllm/vllm-openai:v0.26.0` イメージが要る。サーバーが動いていなければ `bin/stockmark-server.sh` で自動で立て、読み終えたら止める（約6GBのVRAMを使い、ローカルLLMと同時には載らないため） |
| ローカルLLM | llama-server（OpenAI互換）を `http://127.0.0.1:8080/v1` で起動しておく。既定モデルは gemma-4-12B（`LLM_URL`・`LLM_MODEL` で変更可） |
| AozoraEpub3 | `vendor/AozoraEpub3/AozoraEpub3.jar`。Java 21 以上が要る（`/usr/lib/jvm/java-21-openjdk` があれば自動で使う。`JAVA` で変更可） |
| 文書のHTML化 | `pandoc`、図を描くなら `mmdc`（mermaid-cli） |

作業ディレクトリ（`work/`）、完成品（`output/`）、レビュー画面（`review/`）は Git に入らない。人の判定 TSV など一部だけは `.gitignore` で名前を挙げて入れている。作業を始める前に `git pull` と `bin/sync-drive.sh pull`、終わったら `bin/sync-drive.sh push` を実行する（README の「3. 複数マシン間の同期（Google Drive）」）。

## 1. 検索可能PDFを作る

```sh
SOURCE=0101-20150604111029956_check.pdf
NDLOCR_DEVICE=cuda bin/build-searchable-book.sh "$SOURCE" hoshi-wo-tsugu-mono
```

- 初回は OCR（NDLOCR-Lite）→ 余白つき再認識 → YomiToku → Stockmark-OCR → 抜けた句の復元 → パ／バ → 判断モデル → 文字層 → 書誌設定 → 機械処理のみの版 → 抜き取り検査、の順に全部走る。
- 最後にレビュー画面の場所と、まだ人が見ていない箇所の数が出る。
- 済んだ段は飛ばす。パ／バ・判断モデル・文字層は、入力の中身が変わったときだけ作り直す。
- 判断モデルの段は、本の中の人名を回数で決める（`rule:book-name`）。`さん`・`先生` などが3回以上付き、全部で8回以上出る漢字2〜3字の名前が対象。1字だけ違う3回以下の語（`與田さん` 20回に対する `奥田さん`）を、1回目の NDL か YomiToku がその場所で名前どおりに読んでいるときだけ直し、正しく読めている名前を LLM が崩すのも止める。どの OCR も名前と読んでいない所は直らない。漢字の語すべてには広げない（完成済みの本で試すと、`墓地`→`基地` のような間違いの方が多かった）。
- パ／バの段は、`ぱちばち` のように片方だけ直った繰り返しの語を、もう片方にそろえる。
- GPU を使う段の前に、llama-server（`LLM_URL` がこのマシンのとき）に載っているモデルを全部降ろし、終わったら載せ直す（`bin/gpu-models.py`。`build-epub.sh` のルビ抽出、`audit-ruby.py`、`audit-text-llm.py`、`format-triage-classify.py`、`judge-bench-run.py` の LLM 呼び出しも同じ）。音声入力の ASR が GPU で動いていれば、その間は `voice-inputctl asr device cpu` で CPU に移し、終わったら元の設定に戻す（音声入力は使える）。12GB の GPU では、常駐のモデルがあると Stockmark-OCR や判断用の LLM が載らないため。その間、音声入力などほかのプログラムがモデルを呼ぶと載り直し、段が失敗することがある。そのときは同じコマンドで続きから再開する。ほかのモデルが GPU をふさいでいて載せ直せなかったときは、`could not load again` の警告にモデル名が出る。途中で強制終了して載せ直せなかった分は、次に同じ本を実行したときに戻る。
- 1冊は最初と同じデバイス（`cpu`/`cuda`）で通す。違うと止まる。
- 試運転は `MAX_PAGES=8` を付ける（作業ディレクトリは `SLUG-first8` になる）。

よく使う環境変数:

| 変数 | 意味 |
|---|---|
| `NDLOCR_DEVICE=cuda` | OCR・再認識・YomiToku・語の切り出しを GPU で動かす（既定 `cpu`） |
| `VOCAB_FROM=前作のSLUG` | 同じシリーズの前作のカタカナ語を「本の中の語」の規則に足す（コンマ区切りで複数） |
| `SKIP_YOMITOKU=1` / `SKIP_JUDGE=1` | その段を使わない（最初の実行で決まり、あとから変えられない） |
| `SKIP_STOCKMARK=1` | パ／バの段に Stockmark-OCR を使わない（いつでも変えられる。変えるとパ／バの段から作り直す） |
| `KEEP_MODELS=1` | llama-server に載っているモデルを降ろさない（下記） |
| `UPGRADE=1` | 古い作業ディレクトリに新しい段を通す |

### レビューして再実行する

レビュー画面は Firefox などで直接開ける。選んだら次へ自動で進む。`n` で次の未確認、`p` で戻る。

1. **パ／バ**（`review/SLUG-voicing/index.html`）を先に済ませる。辞書が変わると、判断モデルの差分の前後の文字も変わるため。
2. **判断モデル**（`review/SLUG-judge/index.html`）。LLM の答えが割れた差分だけが本体に並ぶ。
3. どちらも、画面の「保存コマンドをコピー」を押して端末に貼って実行する（`echo '…' | base64 -d > 保存先` の1行）。「TSVだけコピー」なら `wl-paste > 保存先`。
4. 同じ `build-searchable-book.sh` のコマンドをもう一度実行する。人の判定は自動判定より常に優先される。
5. 要確認が0になったら終わり。

### 作業ディレクトリに置く補正ファイル

すべて `work/searchable/SLUG/` に置く。置いたり書き換えたりしたら、`build-searchable-book.sh` を再実行すると反映される。

| ファイル | 中身 | 作り方 |
|---|---|---|
| `voicing-human.tsv` | パ／バの人の判定 | パ／バのレビュー画面から保存。前作のものを写せば判定を引き継げる |
| `judge-human.tsv` | 判断モデルの人の判定 | 判断モデルのレビュー画面から保存 |
| `overrides.tsv` | 行ごとの個別補正（`page`・`line_id`・`ocr_text`・`corrected_text`） | 手で追記するか、本文のLLM監査（後述）の画面から追記 |
| `char-map.tsv` | 本全体で置き換える字（`from`・`to`。例 `掴`→`摑`） | 手で書く |
| `punctuation.txt` | 本が使う読点と句点の2字（例 横書きの技術書の `，．`）。日本語に接する `,` `.` `、` `。` `，` `．` をこの2字にそろえ、判断モデルは読点・句点の形の違いを聞かない。`1.5`・`www.example.jp`・`Linux, FreeBSD` のように半角英数に挟まれたものと `...` は残す | 原本を拡大して手で書く |
| `skip-pages.txt` | レビューと ePub の本文から外すページ（例 `312-322`。検索可能PDFの文字層には残る） | 手で書く。巻末の目録は自動で外れる |
| `proofread-human.tsv` | 抜き取り検査の正解 | 抜き取り検査の画面から保存 |

```sh
printf 'from\tto\n掴\t摑\n' > work/searchable/SLUG/char-map.tsv
printf '，．\n' > work/searchable/SLUG/punctuation.txt
```

### 抜き取り検査（精度の見積もり）

`review/SLUG-proofread/index.html` で、無作為に選んだ200行を原本と照らす。原本と同じ候補をクリックし、どれも違えば書き、行の切り出しがおかしければ除外する。保存して再実行すると、段階ごとの正解率が `work/searchable/SLUG/proofread-score.txt` に出る。選ぶ行は `sample.tsv` に固定され、作り直しても変わらない。

## 2. ePub を作る

```sh
bin/build-epub.sh "$SOURCE" hoshi-wo-tsugu-mono
# 巻末の奥付や広告を外すとき
bin/build-epub.sh 0101-20150604091458299_check.pdf kyojin-tachi-no-hoshi --end-page 471
```

- 中では、ルビの抽出（`extract-ruby.py`）→ ルビの並べ直し（`align-ruby.py`）→ 新しい本はルビのモデル検算（`check-ruby.sh`）→ 青空文庫形式のテキスト（`build-aozora-text.py`）→ AozoraEpub3 の順に動く。
- ルビの並べ直し（`align-ruby.py`）は、`ruby.tsv` のルビの塊を辞書（SudachiPy。`.venv-ndl` に `uv pip install sudachipy sudachidict-core`）で親文字に合わせ直し、`ruby-aligned.tsv` に書く。隣り合う塊（次の行の頭の塊も）をつないだ読みが、近くの漢字の並びの読み（文の中での読み、辞書にある別の読み、字ごとの読みの組み合わせ）と合えば、その並びを親文字にする。1語のルビが割れた塊（状況：じよう＋きよう）はつなぎ、行をまたぐ語（今｜日）は `｜今` と `日《きよう》` に書き分ける（段落で行をつなぐと ｜今日《きよう》 になる）。1つの塊に2語分あれば分ける（天井《てんじよう》を仰《あお》）。英字の語に1字ずつ付いたルビ（OEDIPA：エ・ディ・イ・パ）は、語の高さのルビの列を3つの認識モデルで読み直して1つのルビにし、本の中で読みをそろえ、親文字を全角にする（｜ＯＥＤＩＰＡ《エデイパ》）。辞書で決まらない塊は `ruby.tsv` のLLMの答えを使う。数秒で終わり、`build-epub.sh` が毎回通す（`SKIP_RUBY=1` でも）。
- ルビの抜き取り検査：`bin/build-ruby-sample.py work/searchable/SLUG work/epub/SLUG/ruby-aligned.tsv work/epub/SLUG/ruby-sample.tsv review/SLUG-ruby-sample/index.html --source $SOURCE --start-page N --end-page M` で、本文の範囲から無作為に200の塊を選び、原本の切り出しと今の ePub のルビを並べた画面を作る。正しい「親文字《ルビ》」を選ぶか書いて保存する（`ruby-sample-human.tsv`）。`--score 名前=ルビのTSV`（繰り返せる）で、その答えに対する正解率と外れを出す。
- 正解テキストとの照合：同じ本の照合用テキストがあれば `bin/score-against-reference.py --from 本文の最初の文 --to 本文の最後の文 照合用.txt 名前=work/epub/SLUG/書名\ -\ 著者.txt ...` で採点する。両方を本文の範囲に切り、注記・ルビ・空白を除いた本文の文字誤り率（`cer%`、置換・脱落・挿入の数つき）、段落の一致（`para_f1`）、ルビの一致（`ruby_f1`）を出す。ダッシュの書き方、新旧の字形（摑/掴 など）、ヵ/カ は同じとみなす。照合用テキストにも誤記があるので、0% にはならない。照合用テキストは `input/` に置き、コミットしない。
- AozoraEpub3 の XHTML テンプレートは `xml:lang="ja"` しか出さないので、`build-epub.sh` が実行のたびに `vendor/AozoraEpub3/template/item/xhtml/*.vm` へ `lang="ja"` を足す。`lang` しか見ないリーダーでも中国語の字形にならないようにするため。
- 画像だけのページは、リーダーが本文を縦書きに固定しても画面の幅に収まるように、`build-epub.sh` が `vendor/AozoraEpub3/template/item/style/book-style.css` に画像ページ用の指定を足す（1回だけ）。ないと、yomikake の縦書き表示で画像の左端が切れる。画面より縦長の画像は、高さに合わせて縮む。
- 完成品は `output/epub/書名 - 著者.epub`、途中のテキストは `work/epub/SLUG/書名 - 著者.txt`、表紙は原本1ページ目から `cover.jpg` を作る。
- 3番目以降の引数は `build-aozora-text.py` に渡る。`--start-page`・`--end-page` で本文に入れるページを絞る。奥付や出版社の広告目録が入ると、括弧不一致が大量に出る（『巨人たちの星』は 226件 → 471ページまでに絞って6件）。
- 本ごとの引数は `data/epub-books.tsv` に記録してある。3番目以降の引数を付けずに実行すると、そこに書いた引数が使われる。新しい本を ePub にしたら、使った引数をここに足す。全冊の作り直しは `tail -n +3 data/epub-books.tsv | while IFS="$(printf '\t')" read src slug args; do SKIP_RUBY=1 bin/build-epub.sh "$src" "$slug"; done`。
- できた ePub の一覧（原本PDF・作業名・書名・著者・ePub の作成日）は `data/epub-list.tsv`。`bin/sync-drive.sh pull` で `output/epub/` をそろえてから `bin/list-epubs.sh` で作り直す。日付は ePub ファイルの更新日時（最後に作った日）。
- ルビの抽出には、その本の NDLOCR-Lite の結果（`work/searchable/SLUG/ocr/*.xml`）が**全ページ分**要る。消えていたり一部しかなかったりすると、抽出が止まるか、そのページのルビが抜ける。ルビを作り直さずに本文だけ作り直すなら `SKIP_RUBY=1` を付ける（抽出を飛ばし、既存の `ruby.tsv`・`ruby-human.tsv` があればそれを使う）。
- `ruby.tsv` は箇所ごとにキャッシュされ、再実行では聞き直さない。
- 見出し：章番号・`第一章〇〇`・`1 高等政策`・プロローグ・エピローグ・解説などは `［＃大見出し］`。ページ先頭の「第一部〇〇」（25字以内、目次の点線なし）は部の見出しになり、部のある本では部とプロローグなどを大見出し、章番号や章タイトルを中見出しにする（部がなく「第一章〇〇」の下に数字の節がある本も同様に入れ子にする）。部の扉と1章が同じページなら、そのあいだで改ページしない。
- あとがき・解説：見出しの語（プロローグ、まえがき、訳者あとがき、読者あとがき、テクニカル・ノートなど）はページの最初の列なら見出しにする。ページの最初の列の短い行のすぐ後に、下に寄せた短い署名（「永瀬唯」など）が続けば、その行（解説の題）を見出しにし、署名は `［＃地付き］` で出す。
- 図：NDLOCR-Lite の `図版` と YomiToku の `figures`（どちらも縦横200px＝約17mm以上、重なりや近接する枠は1つに統合）を、元の PDF の300dpiの画像から切り抜いて `work/epub/SLUG/images/pNNN-K.jpg` に置き、`［＃挿絵（…）入る］` で入れる。図の中の文字は本文から外し、全面イラストのページ（大きな図版があり長い本文列がない）に残った短い誤OCR断片（3行以下・各6字以下で、見出しやキャプションでないもの）も落とす。図から250px以内の「図1…」「写真2…」「表3…」「地図4…」で始まる行と、それに続けて組まれた行（縦組みは4行、横組みは8行まで。600px以上の縦書きの列は本文なので含めない）をキャプションにする。図が左右の列のあいだに挟まって列の間隔が開いたときは、場面転換とみなさない（横長の図の下の短い列どうしの空きは場面転換のまま）。どちらも図版として取らなかった図（文字で組んだスライドなど）は、`work/searchable/SLUG/figures.tsv`（列は `page`・`box`＝`x0,y0,x1,y1`、300dpi の座標で `lines.tsv` と同じ）に枠を書けば図として扱う。`box` には座標の代わりに、`page`（ページ全体を1枚の図にして文字を落とす。カラー口絵など）、`text`（文字中心のページを画像にする。手書きの書類など）、`none`（そのページの `図版` とその中の文字を落とす。章扉のロゴなど）も書ける。段落の途中のページにある図は、その段落の終わりまで送る。図の下（上）で短くなった列は、図の端から字下げを測る。本文の列にかかった図版は誤検出とみなして文字を残し、警告を出す。図を入れないなら `--no-figures`。
- 章の題：番号でなく題で章が始まる本（エッセイ集など）は、`--toc 9-11` のように目次のページを渡す（省略時も先頭20ページ以内の `目次` ページを自動検出する。無効化は `--toc none`）。目次の行から題（リーダーとページ番号の前）を拾い、ページの先頭付近や章扉ページでそれに近い（一致率85%以上）行を章の見出しにする。目次のページは本文から外す。部の扉がローマ数字だけのページ（Ⅰ・Ⅱ…）は部の見出しにする（「11」などの誤読は `overrides.tsv` で直す）。
- ノンブル（ページ番号）を章番号と誤認するとき：ページ上端の数字が章番号に似ていると、`1`〜`N` の章見出しとして拾われる（『インフィニティ・リミテッド（下）』は 30 以降の本文ページのノンブルが全部見出しになった）。`--no-numeric-headings` を付けると、裸の数字の行はノンブルとして外し、見出しにしない。章見出しは `work/searchable/SLUG/headings.tsv` などで補う。
- 下げて組んだ手紙・引用：本文より2〜10字下げて組んだブロック（手紙・電文・詩・引用など）は `［＃ここからＮ字下げ］`〜`［＃ここで字下げ終わり］` で囲んで出力し、ブロック内でさらに1字下がった行だけ段落頭の全角空白を付ける。下端揃えの短い独立行（署名や出典など）は `［＃地付き］` または `［＃地からＮ字上げ］` にする。1字下げのブロックは、1行いっぱいの段落が続くのと見分けられないので、行ごとの段落のまま。
- 図の説明（キャプション）：「図1シャトル…」は「図１　シャトル…」とし、横組みの説明の `,` `.` は `，` `．` にする。
- 目次：AozoraEpub3 には `data/aozoraepub3.ini` を渡し（`-i`）、目次を改ページ後の先頭行ではなく見出し注記から作って、部の下に章を入れ子にする。最初の見出しの前にも改ページを入れる（タイトルと同じファイルにある見出しは目次に載らないため）。
- 章番号の数字を OCR が誤読して見出しが抜けたりずれたりしたら、章頭の数字を画像で確かめて `overrides.tsv` で直す（『造物主の選択』は 1 を `11`、9 を `OP` と読んでいた）。

### 括弧不一致を確認する

`build-aozora-text.py` は、書き出したテキストで括弧（「」『』（）〈〉【】など）の対応が取れない行を最後に表示する。表示は先頭10件まで。残りは `... (N more)` と件数だけ出るので、全件を見るには出力を保存したうえで、その行番号（`L…`）から本文を確かめる。

```text
L1228: unclosed 〈 | ...が引き揚げられて〈シャピアロンＶ号はもう飛び...
L1421: mismatch close 」 (top=None) | ...　知るものかね」...
```

`L` の数字はテキストファイルの行番号。原本を見て、OCR の誤りなら `overrides.tsv` に補正を足して検索可能PDFから作り直す。原本どおり（会話が段落をまたぐなど）なら、そのままでよい。

### ルビのモデル検算

新しい本（`work/epub/SLUG/` に `ruby-human.tsv` も `ruby-claude.tsv` もない本）では、`build-epub.sh` が `bin/check-ruby.sh` を自動で通す。

1. ルビの一覧（`review/SLUG-ruby-index/index.html`）を作り、怪しい組（同じ親文字に別のルビ、同じルビが別の親文字、辞書で未確認）を選ぶ。
2. Gemini Hydrogen（`agy`）が原本の切り抜きを見て答える。Sonnet は、Gemini が機械と違う答えを出した所と辞書で未確認の所を見る。2つが割れた所だけ Opus が見る。
3. 2つ以上が同じ答えならそれを `work/epub/SLUG/ruby-claude.tsv` に書く。決まらなかった箇所の id は最後に出るので、一覧の画面で人が決める。

- 答えは `work/judge/SLUG-index-モデル名/answers.tsv` に残り、途中で止まっても続きから聞く。
- 検算が最後まで行かなかったときは、機械のルビのまま ePub を作って警告を出す。`RUBY_CHECK=1 SKIP_RUBY=1 bin/build-epub.sh …` でやり直す。
- 既存の本にかけるのも `RUBY_CHECK=1`。使わないなら `SKIP_RUBY_CHECK=1`。`SKIP_RUBY=1` だけの作り直し（全冊の一括再ビルド）では走らない。
- `agy` のモデル名は変わることがある。`agy --model x -p x` で今の名前を見て、`RUBY_CHECK_GEMINI` で渡す（既定 `Gemini Hydrogen (Medium)`）。

### ルビ検算レビュー

抽出したルビをローカルLLMで検算し、原本の2倍の切り出しつきで確認する画面を作る。

```sh
S=hoshi-wo-tsugu-mono
.venv-ndl/bin/python bin/audit-ruby.py work/searchable/$S work/epub/$S/ruby.tsv \
  work/epub/$S/ruby-audit.tsv review/$S-ruby/index.html \
  --source "$SOURCE" --human work/epub/$S/ruby-human.tsv --title "星を継ぐもの ルビ検算"
```

- LLM が怪しいとした箇所と、親文字にひらがなが混じる・ルビの縦幅が親文字に足りないなど機械的に怪しい箇所が並ぶ。
- 判定は Gemini Flash（agy）か Claude Sonnet（`claude -p --model sonnet`）に任せる（2026-12-04 から。それまでは人、または Flash と目視で確定していた）。Sonnet は人の判定291問で87.3%（`work/judge-bench/ruby/`、問題・プロンプト・採点 `score.py`。外れの半分は親文字の範囲など決め方の違い）。濁点・半濁点と、ひらがなの「へ」をカタカナにする誤りがあるので、そこは画像で見直す。Flash が切り出しを見て選んだ keep／fix／drop を `work/epub/SLUG/ruby-human.tsv` に保存し、`build-epub.sh` を再実行する（`ruby-human.tsv` があれば自動で使う）。画面の「保存コマンドをコピー」でも同じ形式で保存できる。
- 画面だけ作り直すなら `--from-audit`（LLMに聞き直さない）。
- OCR がルビの塊ごと落とした所は、画面にもモデル検算にも出ない。`work/epub/SLUG/ruby-human.tsv` に `choice` を `add`、`id` を `add:ページ:行:字の位置`（行の本文で0から数える）にした行を足すと、そこにルビが入る。行をまたぐ語は `tail` に次の行へ出る字数を書く。

## 3. 本文の LLM 監査（任意）

人のレビューが済んだあとも残る誤字を、ローカルLLMにページ単位で探させ、疑わしい箇所を VLM（画像）と `margin.tsv` の別の読みで確かめる。結果は `overrides.tsv` に追記する形で出る。

```sh
S=hoshi-wo-tsugu-mono
.venv-ndl/bin/python bin/audit-text-llm.py input/bookscan-downloads/$SOURCE \
  work/searchable/$S/lines.tsv review/$S-llm-audit/index.html \
  --margin-tsv work/searchable/$S/margin.tsv --overrides work/searchable/$S/overrides.tsv
```

- `--pages 205-224` でページを絞れる。巻末の目録は自動で外れる（`--include-catalog` で含める、`--skip-pages` で追加）。
- 結果は `work/searchable/SLUG/llm-audit.tsv` に残る。`--reuse` で LLM に聞かずに画面だけ作り直す。
- 画面で採るものを選び、出てきた追記コマンドを端末で実行すると `overrides.tsv` に足される。そのあと `build-searchable-book.sh` → `build-epub.sh` の順に再実行する。

## 4. 文書を更新する

README や作業記録、この手引きを書き換えたら、HTML を作り直す。

```sh
bin/build-docs-html.sh
```

成果物の一覧は `artifacts.md`（→ `artifacts.html`）。新しい本やレビュー画面を作ったら、ここに足す。

## 困ったとき

| 症状 | 対処 |
|---|---|
| `not in catalog: …` | `data/bookscan-catalog.tsv` の `source` 列と同じファイル名を渡す |
| `no LLM server at …` | llama-server を起動するか、`LLM_URL` を合わせる。使わないなら `SKIP_JUDGE=1`（最初の実行のみ） |
| `no Stockmark-OCR server at …` | Docker と NVIDIA Container Toolkit、`nvidia-smi` の空きVRAMを確認する（コンテナは `--rm` 付きなので、`docker logs stockmark-ocr` が読めるのは動いている間だけ）。VRAMが足りなければ `STOCKMARK_GPU_UTIL` を調整。使わないなら `SKIP_STOCKMARK=1` |
| `OCR fell back to the CPU` | GPU が使えていない。`.venv-ndl` の `onnxruntime-gpu` と CUDA を確認する |
| デバイスが違うと言われて止まる | 作業ディレクトリの `device` に記録したデバイスで実行する |
| 判断モデルの段が止まる（どの差分にも当たらない人の判定） | パ／バの辞書が変わって前後の文字がずれた。判断モデルの画面を作り直して判定し直す |
| `build-epub.sh` が `extract-ruby.py` の `IndexError` で止まる | `work/searchable/SLUG/ocr/` が空。OCR をやり直すか、`SKIP_RUBY=1` で本文だけ作る（既存の `ruby.tsv` があればそのルビが入る） |
| AozoraEpub3 が `UnsupportedClassVersionError` | Java 21 以上を `JAVA=…/bin/java` で指定する |
| 括弧不一致が数百件出る | 奥付や広告ページが本文に入っている。`--end-page` で絞る |
