# OCRエンジンの比較と選定方針

2026-12-01 時点の調査・判断の記録。検索可能PDFおよび ePub 3 化において、主軸の OCR を現行の **NDLOCR-Lite 1.3** のまま維持するか、通常版の **NDLOCR（`ndlocr_cli` v2.1）** や **NDLOCR-Lite v2.0** へ切り替えるかを検討した結果をまとめる。

## 結論

- **本線のパイプラインは現行の NDLOCR-Lite 1.3（`vendor/ndlocr-lite`）を継続する。**
- **通常版の NDLOCR（`ndlocr_cli` v2.1）は採用しない。**
- **NDLOCR-Lite v2.0（2026-11-24 公開）も 2026-12-01 に隔離環境（`.venv-ndl2`）で 2 冊 311 ページ・400 行の標本評価を行い、現時点での本線採用は見送りとした。**
  - 素の OCR 精度は v1.3 より大幅に改善（CER 1.0〜1.2% → 0.44〜0.46%）したが、期待していた `--enable-tcy`（縦中横）の誤爆副作用は未解消（CER 4.5〜5.4% へ悪化）で、パ／バ誤認もむしろ微増（0.96% → 1.44%）していた。現行の合議パイプライン（CER 0.08〜0.14%）を置き換える決め手に欠ける。

---

## NDLOCR（本体）と NDLOCR-Lite の違い

NDLOCR（`ndlocr_cli`）はサーバー・Docker・GPU 前提の PyTorch フルパイプラインであり、NDLOCR-Lite はそれを ONNX Runtime 単体構成に置き換えて軽量・高速化した別実装である。

| 項目 | NDLOCR（`ndlocr_cli` v2.1 系） | NDLOCR-Lite 1.3（現行採用） | NDLOCR-Lite 2.0（2026-11-24） |
|---|---|---|---|
| **ランタイム・導入** | PyTorch + MMDetection + 複数サブモジュール（実質 Docker + GPU 必須） | `onnxruntime`（または `-gpu`）のみ。単一 `venv` で動作 | 同左。`pip install ndlocr-lite` 対応、モデル約 157MB を初回自動キャッシュ |
| **速度目安** | 重い（大量バッチ向け） | CPU 約 1.3〜1.4 秒/頁、CUDA 約 0.45 秒/頁（RTX 3060） | 同水準（ONNX ベース） |
| **前処理の内蔵** | ノド元分割（`separate_pages_mmdet`）・傾き補正（`deskew_HT`）を内蔵 | **なし**（単ページ画像・PDF をそのまま読む） | **なし** |
| **レイアウト検出** | MMDetection 系（大型モデル） | DINOv3 蒸留 ViT-Tiny ベース `deim-s-1024x1024.onnx` | DEIM 系 ONNX + 表構造認識（HTML 化） |
| **文字認識モデル** | PyTorch Lightning ベース（1960年代以前の近代資料強化が主眼） | **PARSeq tiny 3 段カスケード**（30字 `24×256` / 50字 `24×384` / 100字 `24×768`） | PARSeq 系 ONNX（手書き・欧文を正式対応・強化） |
| **縦中横（tcy）** | なし | `--enable-tcy`（任意。副作用のため当環境では無効化） | GUI 既定 ON、**CLI（`ndlocr-lite`）は既定 OFF**。ON にすると v1.3 と同じ副作用が発生 |
| **旧字体・異体字** | 資料寄り | 新字体に寄る（摑→掴など、一部旧字は文字一覧になし） | 異体字包摂機能を追加（CLI の `ocr.py` からは呼ばれず既定 OFF） |
| **ルビの扱い** | `ruby_prediction`（認識後の本文漢字に対する読み上げ用の読み推定） | XML に `<BLOCK TYPE="ルビ">` の座標のみ出力（文字認識はしない） | **v1.3 互換**（XML に `<BLOCK TYPE="ルビ">` の座標を出力） |

---

## 選定理由

### 1. 現行の NDLOCR-Lite 1.3 を維持する理由

- **本文精度がすでに天井に近い**
  このプロジェクトは Lite 単体の生の読み（正解率約 98.9%）をそのまま使わず、**「余白つき再認識 ＋ YomiToku ＋ パ／バ局所切り出し ＋ ローカル LLM 判断」の合議制**をとっている。抜き取り検査（[README](../README.md) の「現時点の成果」）では、人の判定なしの機械処理のみでも『星を継ぐもの』で **100.00%（7,501字中誤り0）**、『プロテウス・オペレーション（上）』で **99.99%（7,161字中誤り1＝ダッシュ長のみ）** に達しており、一次 OCR の入れ替えによる本文の伸びしろがほとんどない。
- **内部モデルと既存資産への結合**
  `bin/ocr-sensitivity.py`（`margin-recognize.py` や `build-voicing-review.py` が使用）および `bin/extract-ruby.py` は、`vendor/ndlocr-lite/src` の `ocr.get_recognizer` と 3 つの ONNX モデル（`parseq-ndl-24x*-202604.onnx`）が返す文字位置ごとの確率分布を直接利用している。また既に複数冊の `work/searchable/*/ocr/*.xml` が揃っており、進行中の ePub 化（[ePub化の方針](epub-plan.md)）ではこれをそのまま活かす方が速くて堅い。
- **ePub 化の残課題は OCR エンジンの外にある**
  ルビの親文字対応・複数ルビ分割・傍点、縦書き中の英数字の組み方（縦中横・正立・横倒し）、柱・ノンブル除去、見出し構造はいずれも後段の組版処理の領域であり、OCR エンジンを替えても自動では解決しない。

### 2. 通常版 NDLOCR（`ndlocr_cli`）を見送る理由

ePub 化では処理の軽さは必須ではないが、それでも通常版を選ぶ利点がない。

1. **モデル世代と守備範囲**：`ndlocr_cli` v2.1 は 2023〜2024 年頃の構成で 1960 年代以前の近代資料が主眼。現代の文庫本活字に対しては 2026 年学習モデルを積む Lite と既存の **YomiToku** の組み合わせの方が新しく、旧字体（摑・頰・鷗など）の補完もすでに YomiToku が担っている。
2. **ルビ機能の性質が違う**：通常版の `ruby_prediction` は視覚障害者向け読み上げのための「本文漢字の読み推定」であり、小説の当て字ルビ（`掩体指揮所《バンカー》` など）を印刷画像から読み取るものではない。
3. **座標系と内部確率の扱いにくさ**：パイプライン内で傾き補正やノド分割が走る前提のため、「補正前の原本座標で OCR し、自前の回転角で閲覧用 PDF に座標変換する」現行設計や、PARSeq の対数確率差によるパ／バ判定と噛み合わない。

### 3. NDLOCR-Lite v2.0 に対する評価ポイント（要確認事項）

Lite v2.0 は欧文や 1 マスに詰まった 2 桁数字などの改善が期待できる一方、本番ラインへ入れる前に以下の確認が要る。

1. **縦中横の既定 ON による副作用の有無**：v1.3 で `--enable-tcy` を有効にした際は、縦書きの長音 `ー` が `11` / `1.`、`！？` が `1` / `2.`、`こ/込` が `0.0` に化ける誤爆が多発したため無効化した経緯がある。v2.0 でこれが解消されているかの実測が必須。
2. **異体字包摂の無効化**：v2.0 の異体字包摂は旧字体を新字体へ丸める機能であり、原本の旧字体を残す当プロジェクトの方針とは逆向きになるため OFF で使う必要がある。
3. **モジュール・モデル配置の差分**：PyPI パッケージ化とキャッシュ配置（`models/v2`）への変更に伴い、`ocr-sensitivity.py` などが参照する内部 API や ONNX ファイル名の追従が必要になる可能性が高い。

---

## NDLOCR-Lite v2.0 を試す手順（フォーク不要）

`bookscan-epub` も `ndlocr-lite` もリポジトリのフォークは要らない。確認したい深さに合わせて 2 段階で進める。

### 第1段階：素の OCR 精度と縦中横の副作用だけ比べる

`.gitignore` で `/.venv-*/` と `/work/**` は除外されているため、現行の `.venv-ndl` と `vendor/ndlocr-lite` に一切触れず、隣の仮想環境で試せる。v2.0 の CLI（`--sourcepdf`・`--output`）が v1.3 と同じページ別 JSON（`lite2/subset_00001.json`、`contents[0]` に `boundingBox` と `text`）を出すなら、コード変更なしで既存の比較基盤（`bin/study/score-ocr-engines.py`・`compare-ocr-runs.py`）にそのまま載る。

```sh
# 0. 別マシンで work/ocr-engine-check が手元にない場合は Drive から戻す
rclone copy gdrive:bookscan-epub/work/ocr-engine-check work/ocr-engine-check

# 1. 検証用の別 venv に Lite v2.0 を入れる（モデルキャッシュも隔離）
python -m venv .venv-ndl2
.venv-ndl2/bin/pip install 'ndlocr-lite==2.0.0' 'onnxruntime-gpu[cuda,cudnn]'

# 2. 既存の比較標本（3冊141ページ、work/ocr-engine-check）に対して v2.0 を実行
#    ※まず --help でオプション名を確認し、異体字包摂が既定 ON なら OFF にするフラグを付けて比べる
#      （旧字体の丸め込みで CER が悪化するのを防ぐため）。あわせて 1冊目の出力で
#      lite2/subset_00001.json のファイル名と JSON 構造が v1.3 と同じか確かめる
for book in tiger infinity summer; do
  mkdir -p "work/ocr-engine-check/$book/lite2"
  XDG_CACHE_HOME="$PWD/.cache" .venv-ndl2/bin/ndlocr-lite \
    --sourcepdf "work/ocr-engine-check/$book/subset.pdf" \
    --output "work/ocr-engine-check/$book/lite2" --device cuda
done

# 3. 現行 v1.3・余白つき再認識・YomiToku と横並びで採点・差分確認
#    （出力ファイル名や JSON 構造が v2.0 で変わっていた場合のみ、比較スクリプトに読み込み分岐を足す）
.venv-ndl/bin/python bin/study/compare-ocr-runs.py work/ocr-engine-check cuda lite2
.venv-ndl/bin/python bin/study/score-ocr-engines.py work/ocr-engine-check \
  ndl:cuda ndl:lite2 margin:ocrcuda-reccuda yomitoku:yomitoku \
  --diff margin:ocrcuda-reccuda ndl:lite2
```

ここで見るのは「縦書きの長音・感嘆符が数字やドットに化けないか」「正解行の CER が v1.3 より下がるか」「XML の `<BLOCK TYPE="ルビ">` が同様に取れるか」の 3 点。ここで優位がなければその場で `.venv-ndl2` を消して終われる。

### 第2段階：余白つき再認識・パ／バ切り出し・ルビ認識まで通す場合（`git worktree`）

第1段階で v2.0 のモデル自体に明確な改善があり、`ocr-sensitivity.py` や `extract-ruby.py` の ONNX モデル指定を v2.0 向けに書き換えて 1 冊通したくなった場合は、フォークではなく **`git worktree` ＋ 実験ブランチ**で切る。

```sh
git worktree add ../bookscan-epub-lite2 -b exp/ndlocr-lite2
```

- 本番の `~/src/bookscan-epub` の作業状態や進行中の ePub 化を止めずに実験できる。
- `bin/build-searchable-book.sh` と `bin/build-epub.sh` は `PY=$DATA_ROOT/.venv-ndl/bin/python` を見るため、worktree 直下の `.venv-ndl` を v2.0 用の仮想環境（または `.venv-ndl2` へのシンボリックリンク）にし、v2.0 のソースに合わせて `NDLOCR_SRC`（または worktree 内の `vendor/ndlocr-lite`）を向ける。
- **`DATA_ROOT` は本番チェックアウトに向けない**（向けると `work/` と `output/` まで本番側と共有され、完成品 PDF や作業データを上書きする）。worktree 内の `work/` と `output/` は独立させ、`input` や `vendor/.venv-yomitoku`・`vendor/AozoraEpub3` だけ個別にシンボリックリンクで共有する。
- 結果が良ければそのままマージでき、見送るなら `git worktree remove ../bookscan-epub-lite2` とブランチ削除だけで跡形なく片付く。

---

## NDLOCR-Lite v2.0 の標本評価結果（2026-12-01 実測）

隔離環境 `.venv-ndl2`（Python 3.11 + `ndlocr-lite==2.0.0` + `onnxruntime-gpu`、モデル `261124` 版）を用い、手元に元 PDF と人間確認済みの抜き取り正解データ（各 200 行）が揃っている『星を継ぐもの』（153 頁・7,545 字）と『プロテウス・オペレーション（上）』（158 頁・7,172 字）の計 311 頁・400 行を `--pdf-render-dpi 300 --device cuda` で比較した（RTX 4070 で通常モード約 0.16 秒/頁）。

| エンジン | 『星を継ぐもの』(7,545字) | 完全一致 | 『プロテウス（上）』(7,172字) | 完全一致 |
|---|---|---|---|---|
| `v1.3_raw`（現行生読み） | 90字誤り（CER 1.193%） | 183/200 | 71字誤り（CER 0.990%） | 182/200 |
| `v2.0_raw`（通常・tcy OFF） | **33字誤り（CER 0.437%）** | 187/200 | **33字誤り（CER 0.460%）** | 186/200 |
| `v1.3_margin`（余白再認識） | 17字誤り（CER 0.225%） | 190/200 | 27字誤り（CER 0.376%） | 185/200 |
| `v1.3_judged`（現行機械最終） | 6字誤り（CER 0.080%） | 197/200 | 10字誤り（CER 0.139%） | 195/200 |
| `v2.0_tcy`（`--enable-tcy`） | 404字誤り（CER 5.355%） | 75/200 | 320字誤り（CER 4.462%） | 91/200 |

※ `v2.0_raw` の誤り 33 字のうち、『星を継ぐもの』は 11 字、『プロテウス（上）』は 17 字が `〈〉`↔`<>` や `〝〟`↔`""` などの記号差（現行の `fix_brackets` / `fix_quotes` で自動補正可能）。

### 所見と最終判断

- **素の本文精度は大幅改善**：v1.3 生読みで起きていた 15〜28 字のまとまった行中抜けや三点リーダ（`……`）欠落がほぼ解消した。
- **縦中横（`--enable-tcy`）の副作用は未解消**：CLI では既定 OFF だったが、ON にすると `ビーム`→`ビ11ム`・`ふたたび`→`6.たたび`・`ふたり`→`31たり`・`充分に`→`充分10` などの誤爆が多発し CER が 5% 前後へ悪化、処理時間も 4〜5 倍遅くなる。
- **パ／バ（半濁点・濁点）誤認は未解消（むしろ微増）**：311 頁中の全パ行・バ行文字（2,291 字）に対し、パ↔バの取り違えは v1.3 の 22 件（0.96%）から v2.0 では **33 件（1.44%）** へ増加（改善 8・残存 13・新規悪化 20）。全体 CER（約 0.45%）に対して突出した弱点として残っている。
- **結論**：縦中横の改善が見込めず、パ／バ誤認や行内重複読み対策として現行の合議パイプラインが引き続き必須であるため、**本線は現行 NDLOCR-Lite 1.3 を維持する**。パ／バ誤認の傾向については、全 8 冊（3,331 頁）と v2.0 の実測結果を添えて [ndl-lab/ndlocr-lite#72](https://github.com/ndl-lab/ndlocr-lite/issues/72) を起票した。

## OCRia-1（llamaindex）の試験（2026-12-04）

[llamaindex/OCRia-1](https://huggingface.co/llamaindex/OCRia-1) は、ページ画像を1枚ずつ受けて Markdown を書く 4B の視覚言語モデル（Qwen3.5 系）。表は HTML の `<table>`、ヘッダやノンブルは `<page_header>`・`<page_number>` などで囲む。**行ごとの座標は出さない**ので、検索可能PDFの文字層には使えない（別売りのレイアウト検出が返すのはブロックの枠だけ）。モデルカードは日本語にも縦書きにも触れていない。ライセンスは独自（OpenRAIL-M 系）で、個人利用と評価は売上・資金調達の条件の対象外。

`llamaindex/OCRia-1-GGUF` の Q8_0（5.2GB）と mmproj（0.7GB）を、手元の llama.cpp（`qwen35` 対応）で単独の `llama-server` として動かし（RTX 3060、約 6.5GB）、`bin/study/ocria-pages.py` で読ませた。プロンプトはモデル付属の `prompt.txt` をそのまま使い、300dpi で描画した。読んだ Markdown は `work/ocria/SLUG/`（Git 管理外）。

- **横書き（『萌え萌えうにっくす！』p.9・21・22・25）**：1ページ 18〜24 秒（表のページは 75 秒）。
  - p.21 の `ps` の出力の表を、列までほぼ正しく HTML の表にした。NDLOCR-Lite は同じページを縦書きの行と誤認して、意味のない文字列にしていた。
  - p.25 の用語解説（2段組み）も、文字列としてはほぼ正しく（文字層との類似度 0.98）、本の約物「，」「．」もそのまま出した。
  - ただし、原本の表記を一般的な形に直してしまう：「プレイヤ」→「プレイヤー」、「ユーザ」→「ユーザー」、「電子メイル」→「電子メール」。
  - p.22 は表と最初の段落しか残らなかったが、これは `ocria-pages.py` の抽出の誤りだった（外側の ```` ```markdown ```` を剥がす正規表現が、本文中のコードブロックの開始で切っていた。2026-12-04 に修正）。返答は 792 トークンあり、ほかのページのバイト数とトークン数の比（約 4.9）からは約 3,900 バイトになるはずが、保存されたのは 1,054 バイトだった。モデルはすでに消したので読み直していない。
- **縦書き（『プロテウス・オペレーション（下）』p.18・21・133・178・201・278、抜き取り検査の正解19行・698字）**：1ページ約 10 秒。行はおおむね正しく並ぶ（文字層との類似度 0.99）。正解19行の誤りは OCRia-1 が6字（ぐるり→ぐりり、ウォーレン→ウーレン、ウィ→ウイ、「館」のあとに「ハス」を挿入、わかってた→わかっていた）、NDL の生の読みと完成版はどちらも0字。正解行の外でも、「いる」→「いられる」、「かからない」→「かかるない」などの、もっともらしい作り変えがあった。
- **所見**：本線の OCR の代わりにはならない（座標がない、縦書きの誤りが NDL より多い、表記を直す）。使い道があるとすれば、横書きの本の表やコマンド出力のページで、NDLOCR-Lite が崩れる箇所の読み。ただし文字層に入れるには、表のセルと画像上の位置を対応させる別の仕組みが要る。
- 副産物：完成版の『プロテウス（下）』p.178 行10 の「ヴィンスレイド」は、原本では「ウィンスレイド」（「ウ」の右上の印刷の汚れを濁点と読んだ）。OCRia-1 は正しく読んでいた。
