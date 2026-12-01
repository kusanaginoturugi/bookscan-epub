# OCRエンジンの比較と選定方針

2026-12-01 時点の調査・判断の記録。検索可能PDFおよび ePub 3 化において、主軸の OCR を現行の **NDLOCR-Lite 1.3** のまま維持するか、通常版の **NDLOCR（`ndlocr_cli` v2.1）** や **NDLOCR-Lite v2.0** へ切り替えるかを検討した結果をまとめる。

## 結論

- **本線のパイプラインは現行の NDLOCR-Lite 1.3（`vendor/ndlocr-lite`）を継続する。**
- **通常版の NDLOCR（`ndlocr_cli` v2.1）は採用しない。**
- **NDLOCR-Lite v2.0（2026-11-24 公開）は本番へ直投入せず、隔離環境で標本評価を行ってから判断する。**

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
| **縦中横（tcy）** | なし | `--enable-tcy`（任意。副作用のため当環境では無効化） | **既定で有効** |
| **旧字体・異体字** | 資料寄り | 新字体に寄る（摑→掴など、一部旧字は文字一覧になし） | **異体字包摂機能**（旧字体→新字体へ変換する方向）を追加 |
| **ルビの扱い** | `ruby_prediction`（認識後の本文漢字に対する読み上げ用の読み推定） | XML に `<BLOCK TYPE="ルビ">` の座標のみ出力（文字認識はしない） | 要確認（テキストデイジー出力は追加） |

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
