# 引き継ぎ

## 『夏への扉』読書用PDF（2026-11-05）

- 最新版: `output/trial/夏への扉 - ロバート・A・ハインライン 注釈試作 Firefox版 薄色右開き.pdf`（Git管理外）。PDFページ21・23・24だけに既存の注釈と出典リンクがある。
- 追加候補14語は `data/summer-door-note-candidates.md`。まだPDFには入れていない。ユーザーが全編を読んでから語句選びを再開する。
- 生成手順は `README.md` の「『夏への扉』の読書用注釈試作」。素材は `data/summer-door-reading-notes.json`、スクリプトは `bin/annotate/embed-reading-notes.py`、`bin/annotate/mask-scan-edge.py`、`bin/annotate/set-pdf-direction.py`。
- 現行PDFはFirefox向けの淡い注釈アイコンと別の出典リンク、偶数ページの端線隠し、Readest向けの右開き指定を含む。Firefoxでのリンク動作とReadestの自動見開き方向は、実画面で最終確認が済んでいない。
- パーシング・スクエアは会話で挙がったが、候補には未登録。スタンダードは原文でも法人名が特定できない。

## 検索可能PDFの精度向上と全8冊反映（2026-11-25）

- 精度向上の検討項目1〜6（[docs/work-plan.md](file:///home/onoue/src/bookscan-epub/docs/work-plan.md)）をすべて検証・実装し、全8冊へ反映済み。
  - 既レビュー6冊（『星を継ぐもの』『ガニメデの優しい巨人』『巨人たちの星』『内なる宇宙（上・下）』『プロテウス・オペレーション（上）』）は追加レビュー含め全件確定（要確認 0か所）。
  - 機械処理のみの抜き取り検査スコアは、『星を継ぐもの』100.00%（200/200行）、『プロテウス・オペレーション（上）』99.99%（199/200行）。
  - 未レビューの2冊（『造物主の掟』『造物主の選択』）も要確認がそれぞれ 43か所・22か所まで減少。
- 次のフェーズは [docs/epub-plan.md](file:///home/onoue/src/bookscan-epub/docs/epub-plan.md) に沿った青空文庫形式→AozoraEpub3 による ePub 化。

## ePub化とルビ修正・roborev設定（2026-11-26）

- `bin/build-epub.sh`（`extract-ruby.py` → `build-aozora-text.py` → `AozoraEpub3`）およびルビ検算レビュー（`bin/audit-ruby.py`）を実装し、『星を継ぐもの』の ePub 3（`output/epub/星を継ぐもの - ジェイムズ・P・ホーガン.epub`、Git管理外、835ルビ）を生成した。
- 複合語や前後の助詞・漢字まで親文字が広がる誤り（例: `潜り抜《くぐ》`、`粘り強《ねば》`、`異星文明局《エイリアン》`）への対策を `extract-ruby.py`・`audit-ruby.py`・`build-aozora-text.py` へ反映し、『星を継ぐもの』の該当14箇所も元画像確認のうえ `work/epub/hoshi-wo-tsugu-mono/ruby-human.tsv` で修正・再生成済み。
- `prepare-trial-pdf.py`（全本文ページの背景クリーニング、傾き閾値 1.15、外周端線マスク）と `overrides.tsv` 対応（`build-searchable-book.sh` / `judge-ocr-disagreements.py`）も反映済み。
- `roborev` は `.roborev.toml`（書籍由来 TSV・`work/**`・`eval/**` を差分から除外）、`.gitignore`（`/.roborev/`）、git フック（`post-commit` / `pre-push`）、エージェントスキル・フック（Claude / Codex / Gemini）まで設定済み。グローバル設定（`~/.roborev/config.toml`）は `review_agent = 'claude-code'` / `review_backup_agent = 'gemini'`（予備は主担当が失敗・使用量の上限のときだけ使われる。コミットした側でレビュー担当を変える設定ではない）。2026-11-27 から `.git/hooks/post-commit` で、Claude のコミット（`Co-Authored-By: Claude` 付き）だけ `roborev review HEAD --agent gemini` に回し、それ以外は `claude-code` がレビューするクロスレビューにした（フックの元は `~/src/agy-pair/hooks/roborev-post-commit`）。`~/.gemini/config/hooks.json` に `Stop` フック（`roborev-dirty-review`・`roborev-auto-fix`）を導入済み。
- 通読フィードバックを受けて、行またぎ略語空白（`Ｎ ＡＳＡ`）、行頭縦中横箇条書き記号の VLM 再認識（`judge-ocr-disagreements.py` の `tcy-marker`）と縦中横出力、型番コードの全角正立化（`ＭＢ—３０７６／Ｋ２／Ｅ`）、`margin-outlier` の `margin14 == margin20 != margin30` 緩和＋`unpaired`/`misaligned` 対応（`clement`→`element` 自動修正）、ルビ抽出の位置 `⟦⟧` マーカー、括弧不一致チェッカー（`build-aozora-text.py`）を実装済み。
- 『ガニメデの優しい巨人』も ePub 3（`output/epub/ガニメデの優しい巨人 - ジェイムズ・P・ホーガン.epub`、454 ルビ、1〜23 章）とルビ検算レビュー（`review/ganymede-no-yasashii-kyojin-ruby/index.html`、87 件）を生成済み。
- 2026-11-27：『ガニメデ』のルビ検算と本文補正を反映して ePub 3 を再生成した（453 ルビ、括弧不一致は原本どおりの1件のみ）。『巨人たちの星』は 2026-11-26 に別のマシンで ePub 化したが、そこでは NDLOCR-Lite の結果が 1〜34 ページ分しかなくルビが 54 か所だけ。gallsk には全ページの OCR 結果があるので作り直す。次は『巨人たちの星』の作り直しと、残り 3 冊（『内なる宇宙（上・下）』『プロテウス・オペレーション（上）』）の ePub 化（`docs/work-plan.md` の ePub化 9）。
- 2026-11-27 夕方：上の 4 冊の ePub 3 とルビ検算レビュー（`review/kyojin-tachi-no-hoshi-ruby/`・`uchinaru-uchu-jo-ruby/`・`uchinaru-uchu-ge-ruby/`・`proteus-operation-jo-ruby/`）を作った。作り直すときの範囲は、巨人たちの星 `--end-page 471`、内なる宇宙（上）`--end-page 386`、内なる宇宙（下）`--start-page 13 --end-page 374`、プロテウス（上）`--end-page 338`。次は人のルビ検算と括弧不一致の確認（`docs/progress.md` の 2026-11-27 の 4）。括弧の OCR の癖（`言` の前の `（`、`〈`→`ヘ`）を規則で直す作業は [issue #2](https://github.com/kusanaginoturugi/bookscan-epub/issues/2) に、どの段で入るかの調べと規則の案をまとめた。次はここから始める。

## OCR エンジン評価・issue #2 完了・全 8 冊 ePub 3 化（2026-12-01）

- **NDLOCR-Lite v2.0 の標本評価と見送り確定**：隔離環境 `.venv-ndl2` で 2 冊 311 頁・400 行を実測し、素の CER は 0.44〜0.46% へ改善したものの、`--enable-tcy` の誤爆副作用は未解消（CER 4.5〜5.4%）、パ／バ誤認率も 0.96%→1.44% へ微増していたため、**本線は現行 NDLOCR-Lite 1.3 維持で確定**（詳細 [docs/ocr-engines.md](ocr-engines.md)）。パ／バ誤認の実測データと比較画像を添えて [ndl-lab/ndlocr-lite#72](https://github.com/ndl-lab/ndlocr-lite/issues/72) を起票済み。
- **issue #2 完了**：`fix_bracket_ocr_quirks`（`bin/text_layer_utils.py`）と `paired_bracket` の隣接ページ対応（`bin/judge-ocr-disagreements.py`）を実装し、5 冊の ePub 3 を再生成して括弧不一致の減少と副作用ゼロを確認済み。
- **全 8 冊の ePub 3 生成完了**：`.venv-ndl` を `onnxruntime-gpu[cuda,cudnn]`（CUDA）へ切り替え、『造物主の掟』（`--start-page 8 --end-page 558`、685 ルビ）と『造物主の選択』（`--start-page 15 --end-page 491`、1,169 ルビ）の ePub 3 を生成し、検索可能 PDF 済みの全 8 冊が `output/epub/` に揃った。
- **残作業**：『造物主の掟』『造物主の選択』のルビ検算レビュー（`bin/audit-ruby.py`）と、『造物主の選択』の 9 章見出し欠落による 1〜8 章の番号 1 ズレ確認、および既生成 6 冊側の未完了ルビ検算。

## 『プロテウス・オペレーション（下）』『華氏451度』の進捗と引き継ぎ（2026-12-02）

- レビュー画面生成スクリプト4種（`build-voicing-review.py`・`judge-ocr-disagreements.py`・`build-proofread-sample.py`・`audit-ruby.py`）の上部・下部バーに目次（`artifacts.html`）へのリンクを追加した。
- **『プロテウス・オペレーション（下）』**（`proteus-operation-ge`、`0101-20150604105508074_check.pdf`）：
  - 検索可能PDFのパ／バ・判断モデル・抜き取り検査（正解率 99.93%、197/200行）はすべてレビュー完了し、括弧不一致と抜き取り検査で確認した本文補正10行（`overrides.tsv`）まで反映済み。
  - ePub 3（`--start-page 11 --end-page 344`、109ルビ、誤った括弧不一致0件・残り22件はすべて段落またぎ台詞）とルビ検算レビュー（`review/proteus-operation-ge-ruby/index.html`、**12件**）を作成済み。次はルビ検算12件をレビューして `work/epub/proteus-operation-ge/ruby-human.tsv` に保存し、`SKIP_RUBY=1` なしで `bin/build-epub.sh 0101-20150604105508074_check.pdf proteus-operation-ge --start-page 11 --end-page 344` を再実行すれば完了。
- **『華氏451度』**（`kashi-451-do`、`0101-20150604112645980_check.pdf`）：
  - 初回検索可能PDFとレビュー画面を作成済み。次はパ／バ（`review/kashi-451-do-voicing/index.html`、未確定0組・自動修正3語）と判断モデル（`review/kashi-451-do-judge/index.html`、割れた**34か所**）をレビューして保存し、再ビルド後に ePub 化（p.9〜290 付近。巻末目録は p.292〜306、p.307〜308 は白紙・裏表紙）へ進む。
- **Google Drive への保管**：`output/`・`work/searchable/*.tsv`・`work/epub/proteus-operation-ge/`・今回の `review/`（`proteus-operation-ge-*` と `kashi-451-do-*`）を `gdrive:bookscan-epub/` に `rclone copy` 済み。別マシンでレビュー画面だけ先に開いて判定 TSV を作る場合は `rclone copy gdrive:bookscan-epub/review review` で画面一式を戻せる（OCR 生データ `ocr/` と `yomitoku/` は gallsk にあるので、再ビルドとルビ抽出は gallsk で行うか必要に応じて `ocr/` を同期する）。

## 超解像・振り分け・判断モデルのベンチマーク（2026-12-03）

- 詳細は [docs/progress.md](progress.md) の 2026-12-03。超解像（SR）は閲覧用の画像だけに使い、OCR は元の 300dpi から作る。agy が `~/.gemini/antigravity-cli/brain/dbeab958-…/scratch/process_book_600dpi.sh` で『虎よ』『チャンピオンたちの朝食』『E.G.コンバット 2nd』の 600dpi 版 PDF を作成済み。『3rd』は SR の途中。
- **EPUB/PDF の振り分け**：ユーザーの基準は「挿絵や写真は EPUB に画像で入れる。文字が踊る・変わったレイアウト・図表が説明の中心なら PDF」。この基準のプロンプト（`bin/format-triage-classify.py`）で Gemini 94%・Sonnet 93%。残りは、『困ります、ファインマンさん』を PDF にした決め手の確認と、旧基準のまま正解にしている4冊（『西遊記（一）』『パズルレディの名推理』『小飼弾のアルファギークに逢ってきた』『チャンピオンたちの朝食』）の確定（`work/format-triage/human.tsv` に追記）。
- **挿絵入り EPUB**：今の `build-epub.sh` は表紙しか入れない。挿絵のページは SR 済みの画像（`work/600dpi/SLUG/sr_x2_c0/`）を使い、`build-aozora-text.py` でそのページの OCR の文字を捨てて `［＃挿絵（…）入る］` を差し込む。『E.G.コンバット 2nd』で試す。その前に 2nd のパ／バと判断モデルのレビューが残っている（Sonnet か Gemini に任せられる見込み）。
- **判断モデルの画像ベンチマーク**：『プロテウス（下）』60問で Sonnet 98.3%・Gemini 96.7%（常に NDL で 86.7%）。問題を増やすには、古い6冊のレビュー画面（`review/SLUG-judge/`）を gallsk で作り直して Google Drive 経由で持ってくる。GPU が空いたら `bin/judge-bench-run.py` でローカル gemma（画像つき）も測る。
- このマシン（13400F）の Claude CLI のログインが 2026-12-05〜08 に切れる。`claude auth login` をやり直す。

## EG2 ルビ検算のバグ修正・効率化と Opus 向け引き継ぎ（2026-12-13）

Opus が 5時間制限（18:50 リセット）で止まったあとに、Gemini 側で原因調査・修正・効率化を実施済み。再開時は以下を前提に進めてください。

### 何が変わったか
1. **汚染バグ修正（`bin/claude-ruby-index.py`）**：バッチ開始前に古い `answers{n}.tsv` を消すように修正（`out.unlink(missing_ok=True)`）。Hydrogen の 1回目の `answers0..7.tsv` が再開時に誤読されて 248件が別問題の答えで汚染されていたのが、284件不一致の正体だった。
2. **Hydrogen 248件のやり直し完了**：汚染した 248件を `work/judge/eg-combat-2nd-index-gemini-4-hydrogen-medium/answers.tsv` から除去（バックアップは `answers.tsv.bak-corrupted`）し、コンタクトシート方式で再実行済み（1267/1267 完答）。
   - Sonnet vs Hydrogen の不一致は 284件 → **50件（3.9%）** に減少。
   - Opus はそのうち 16件回答済みのため、**残り 34件のみ**。
   - 現時点の `--vote` 出力（115件変更・46件未決）は `work/epub/eg-combat-2nd/ruby-claude.tsv` に更新済み。
3. **効率化4点を反映済み**：
   - `bin/claude-ruby-index.py`：
     - 既定で辞書確定の高頻度グループ（4回以上、1文字親文字＋次が漢字を除く）を除外（`--all-sus` で従来の全 `sus`）。EG2 で 1267 → 633件。
     - 2段構え `--confirm-of MODEL` を追加（Stage 1 が機械と一致した辞書確定箇所を Stage 2 でスキップ、`--vote` も対応）。EG2 で Sonnet 対象 1267 → 367件。
     - コンタクトシート `--sheet 10` を既定ON（最大10問を1枚に横並び＋`qid` ラベル、`--sheet 0` で従来の1枚ずつ）。
   - `bin/align-ruby.py`：辞書一致した1文字ルビが `カ/ヘ/ベ/ペ/ニ/ロ` のときひらがなに寄せる（`ruby_text`）。

### 18:50 リセット後の EG2 残り手順
1. Opus で残り 34件だけ実行（1〜2バッチで完了）：
   ```sh
   .venv-ndl/bin/python bin/claude-ruby-index.py eg-combat-2nd --runner claude --model opus --split-of sonnet,gemini-4-hydrogen-medium --batch 31 --parts 4
   ```
2. 多数決を取り直して `work/epub/eg-combat-2nd/ruby-claude.tsv` を更新：
   ```sh
   .venv-ndl/bin/python bin/claude-ruby-index.py eg-combat-2nd --model sonnet --vote sonnet,gemini-4-hydrogen-medium,opus --write
   ```
3. `SKIP_RUBY=1 bin/build-epub.sh ...` で EG2 の ePub を作り直し、標本の点・壊れたルビ数・3モデルとも割れた残り箇所（人向け一覧）を確認。

2026-12-13 夜（Opus、トークン節約のためモデルは呼ばず）：`--vote` がモデルに問い合わせないよう直し、`align-ruby.py` の実行ごとの揺れを直して、全15冊の ePub を作り直した（詳細は `docs/progress.md`）。EG2 は今の答え（Opus 184件）で多数決 112件変更・46件未決。上の手順1（Opus 34件）はまだ。p.52・350・352 の `格納《ドツ》庫` は人の修正とモデルが割れている。

### 2冊目以降の新しい標準フロー（省枠版）
```sh
# Stage 1: Hydrogen（既定フィルタ＋コンタクトシート）
.venv-ndl/bin/python bin/claude-ruby-index.py SLUG --runner agy --model "Gemini 4 Hydrogen (Medium)" --batch 31 --parts 6
# Stage 2: Sonnet（Hydrogen と機械の差分＋辞書未確認のみ）
.venv-ndl/bin/python bin/claude-ruby-index.py SLUG --runner claude --model sonnet --confirm-of gemini-4-hydrogen-medium --batch 31 --parts 4
# Stage 3: Opus（Stage 1・2 の不一致のみ）
.venv-ndl/bin/python bin/claude-ruby-index.py SLUG --runner claude --model opus --split-of sonnet,gemini-4-hydrogen-medium --batch 31 --parts 4
# 多数決を ruby-claude.tsv へ出力
.venv-ndl/bin/python bin/claude-ruby-index.py SLUG --model sonnet --vote sonnet,gemini-4-hydrogen-medium,opus --write
```

## ルビの重ね方の見直し（2026-12-13 夜）

- 人とモデルのルビの決定を本文の場所に結び付けて重ねる形にした（`bin/import-ruby-decisions.py`、`build-aozora-text.py --ruby-decisions`）。仕組みと確かめた結果は [docs/epub-plan.md](epub-plan.md) の「ルビの重ね方の見直し」。全15冊の ePub をこの形で作り直した。
- 人が見る一覧は各本の `work/epub/SLUG/ruby-disputes.tsv`。EG2 は11件（p.52・350・352 の `格納《ドツ》` 対 `格納庫《ドツク》`、p.256 の `激《げき》` 対 `超過激《ちようかげき》`、p.278 の `熱《カ》` 対 `熱破砕弾《カツター》` など）。
- 残り：`bin/build-ruby-sample.py` の採点を `ruby-final.tsv` に合わせる。レビュー画面から直接 `ruby-decisions.tsv` を書く形にするかは未定。
