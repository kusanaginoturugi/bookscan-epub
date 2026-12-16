# 作業計画

## 書籍の量産とモデル比較（2026-12-16〜）

次に回す前の見直し（同期の絞り込み、`bench/<マシン名>/<モデル名>/<effort>/<実験名>` でのベンチ、起動前のチェック）は [次のバッチの準備](batch-redesign.md)。

Opus 5.5・codex Sol・Gemini 4 Neon で1冊を ePub 3 まで作れることは分かっている。そこで、それより安いモデルと effort でどこまで作れるか、どこまで報告できるかを比べる。割り当ては [`data/build-assignments.tsv`](../data/build-assignments.tsv)、エージェントに渡す指示は、[`docs/build-prompt.md`](build-prompt.md) のテンプレートを `bin/make-build-prompts.py` で埋めた `prompts/NN-マシン-モデル[-effort].md`。起動は全行同じ形で、`bin/run-build-prompt.sh NN`（`NN` は `order`。`0a`・`1` など）。TSV の行からエージェント・モデル・effort を決め、プロンプトのファイルを読み込ませて新規セッションで起動する。割り当てと違うマシンでは止まる（`FORCE=1` で実行）。エージェントの CLI に渡す追加の引数は、番号のあとに書く。人がいないときは `bin/run-build-batch.sh` で、そのマシンの `todo` の行を phase 順に1冊ずつ非対話で回す（全権限を許可、1冊4時間まで、`work/batch/STOP` で次の本の前に止まる）。エージェントは失敗したら報告を書いて終わり、`work/epub/SLUG/build-result.txt` に success／failure を残す。結果は `work/batch/results.tsv` とTSVの `status`。起動は `bin/start-batch.sh マシン名 [phase…]`（例：`bin/start-batch.sh gallsk`、phase 2 を外すなら `bin/start-batch.sh gallsk 0 1`）。マシン名はTSVの `machine` 列の名前で、ホスト名と違ってもよい。前の `work/searchable/SLUG`・`work/epub/SLUG` は `work/batch/prev/` へ退避してから作る。

- **マシン**：13400F と gallsk。2台で並行して、各マシン1冊ずつ進める。`order` の小さい順に、自分のマシンの行を取る。
- **パターン**：
  - モデルは5つ。Claude Code の Sonnet 5.5・Haiku 5.5、agy の Gemini 4 Hydrogen、codex の gpt-6.1-terra・gpt-6-luna。GPT-6.2 に Terra・Luna はない。Gemini の序列は Carbon ＞ Neon ＞ Hydrogen。
  - **phase 1**：low・medium の10冊。
  - **phase 2**：high・xhigh の10冊。phase 1 のコストを見て、まだ安ければやる。max・ultra は使わない。
- **作り直し（phase 0）**：2026-12-15 に 13400F で作った2冊を、gallsk で作り直す。モデルは前回と同じ（Opus 5.5、Neon Medium）で、マシンの差を見る基準にする。13400F には使用量の記録（`*-usage.jsonl`）と EPUBCheck がなかったので、計測をそろえる意味もある。
- **本の選び方**：図版がない「優先」の小説と、挿絵が少ない「要確認」の本から選んだ。続き物（『千一夜物語（四）』『西遊記』）は外した。割り当ては `random.Random(20261216).shuffle` で決め、同じモデルの段階ごとにマシンを入れ替えた。1パターン1冊なので、本ごとの難しさの差はノイズとして残る。
- **条件をそろえる**：新規セッションで、人は判定に入らない。`infinity-lower`・`jikan-dorobou`・`ten-no-hikari`・`ankoku-seiun-toppa` は 13400F の `work/searchable/` に途中の結果がある（担当はいずれも gallsk）。作業マシンに途中の結果があれば、退避してから最初から作る。
- **記録**：1冊ごとに `work/epub/SLUG/usage-report.md`・`usage-summary.json`・`gpu-power.csv`。終わったら TSV の `status`（`todo` / `running` / `done` / `stopped`）と `report_score` を更新する。止まったら、止まった工程と理由を `note` に書く。
- **報告の採点（`report_score`）**：完全にできないモデルがあってもよい。どこまで進んだかを記録する。
  - 0：ePub ができない
  - 1：ePub ができた
  - 2：EPUBCheck を通った
  - 3：`usage-report.md` の全項目を書けた
  - 4：レポートの数字がログ（セッションのログ、llama-server のジャーナル、GPU の記録）と合っている

## 現在（2026-11-05）

- 『夏への扉』の注釈試作と14語の候補選定を、この状態でコミットして公開リポジトリへpushする。
- 読書用の最新版は `output/trial/夏への扉 - ロバート・A・ハインライン 注釈試作 Firefox版 薄色右開き.pdf`。PDFはGit管理外で、ローカルから読む。
- 語句選びはユーザーの読了後に再開する。パーシング・スクエアなどの候補は、そのとき本文と出典を確認して判断する。

## 再開時

1. 読後にユーザーが挙げる語句を受け取り、1956年以前の実在情報に絞って候補を整理する。
2. 候補をPDFに埋め込む前に、注釈の密度とページ内の位置を確認する。
3. 新しいPDFを生成し、ページ数・注釈・リンク・右開き指定を検証する。

## 精度向上の検討リスト（2026-11-24）

- [x] 1. `diacritic`（濁点の付け外し）・`small-kana`・記号の `one-sided`（`……` `「` `」` `・` 等）の一律スキップ見直し：PARSeq 3モデルの確率差（`margin < 5.0`）で `diacritic` をフィルタし、記号 `one-sided` と合わせて判断モデルへ回す実装を完了。『プロテウス・オペレーション（上）』で抜き取り検査の誤りが 5字→1字（1万字あたり 7.0→1.4、機械処理のみでも 99.99%）に改善
- [x] 2. 割れた差分・`bracket-swap` の画像判定：Gemma-4-12B VLM（72.1%）より PARSeq 3モデルの局所切り出し確率差が圧倒的に強く（6冊218件で `margin <= -10.0` は 74/74 = 100.0%、`bracket-swap` は組合計で 16/16 = 100.0%）、PARSeq確率差による自動決定を `judge-ocr-disagreements.py` に組み込み済み
- [x] 3. 両OCR一致の「隠れ誤字」掘り起こし：`margin14 == margin20 != margin30` の孤立1文字差分（追加推論ゼロ、YomiToku の `unpaired`/`misaligned` 行も含む）を `margin-outlier` として判断モデルへ流す実装を完了
- [x] 4. 本全体・ページまたぎの構造チェック：引用符 `〝〟` の `“` `”` 対応と隣接2ページまたぎ対応、`book_word_choice` の逆向き20倍比（8冊18/18正解）を実装。ダッシュ長は8冊すべて `―` 1文字統一方針だったため現行維持
- [x] 5. 抜き取り検査の見落とし低減：PARSeq の `Top-1 - Top-2 < 1.0` の迷い文字に橙の点線（ホバーで次候補表示）を `build-proofread-sample.py` へ追加
- [x] 6. NDLOCR-Lite の縦横比潰れ対策：400行（14,662字）で可変余白・文字幅比例・全行100字モデルを比較した結果、現行の「既定カスケード＋固定 `+30px`（`h >= 400`）」（65誤り・CER 0.443%）が最適点だったため現行維持。実例画像ガイドを `review/parseq-padding-guide/index.html`（`bin/study/build-parseq-guide.py`）に作成

## ePub化（2026-11-25〜26）

- [x] 1. 青空文庫形式→AozoraEpub3 パイプライン実装（`bin/build-epub.sh`、`bin/build-aozora-text.py`）
- [x] 2. NDLOCR-Lite ルビ領域の切り出し・PARSeq認識・ローカルLLM対応付け（`bin/extract-ruby.py`）と対話検算レビュー（`bin/audit-ruby.py`）の実装
- [x] 3. 複合語・前後巻き込みルビ（`潜り抜《くぐ》`、`粘り強《ねば》` 等）の対策：抽出プロンプトへ推定親文字数とNG例を追加、ひらがなルビの先頭ひらがなトリム、検算側でのひらがな含有・縦幅不整合の機械的フラグ付けを実装（※推定親文字数のプロンプト出力は 2026-11-27 に `⟦⟧` マーカー＋`[floor(p0+0.25), ceil(p1-0.25)]` 計算へ統合して削除）
- [x] 4. 『星を継ぐもの』ePub 3 生成・ルビ修正反映（`output/epub/星を継ぐもの - ジェイムズ・P・ホーガン.epub`）
- [x] 5. 『星を継ぐもの』通読で見つかった不具合の反映：行またぎ略語空白（`Ｎ ＡＳＡ`）、VLM による行頭縦中横箇条書き記号（`(1)` `(a)` `(b)`）再認識と縦中横出力、型番コード全角化（`ＭＢ—３０７６／Ｋ２／Ｅ`）、`margin-outlier` 緩和による `clement`→`element` 自動修正、ルビ位置 `⟦⟧` マーカー、括弧不一致チェッカー
- [x] 6. 『ガニメデの優しい巨人』ePub 3 生成・ルビ検算 HTML 作成（454 ルビ、1〜23 章補正済み）
- [x] 7. 『巨人たちの星』ePub 3 生成（2026-11-26、`bin/build-epub.sh 0101-20150604091458299_check.pdf kyojin-tachi-no-hoshi --end-page 471`。PDF 8〜471ページ＝プロローグ・1〜40章・エピローグ・訳者あとがき、ルビ 54、ルビ検算 HTML 13 件、括弧不一致 6 件は未確認）
- [x] 8. 『ガニメデの優しい巨人』のルビ検算（`ruby-human.tsv`）・本文補正（`overrides.tsv`）・ePub 3 再生成（453 ルビ、未適用 warning 0 件、括弧不一致 10→1 件。残る p.278 行12 の台詞は原本どおり段落をまたいで `」` で閉じない組み方）およびルビ並字統一・スパン計算＆プロンプト改善
- [ ] 9. 『巨人たちの星』のルビ検算と括弧不一致の確認、およびレビュー済み残り 3 冊（『内なる宇宙（上・下）』『プロテウス・オペレーション（上）』）の ePub 化（2026-11-27：4 冊とも gallsk で ePub 3 とルビ検算レビューを作成済み。残りはルビ検算 15・19・14・14 件（2026-12-04 から Gemini Flash に任せる）と括弧不一致 6・4・4・27 件の確認。『内なる宇宙（下）』の解説の見出しは 2026-12-04 に解説・あとがきの見出し検出を入れて直した）
- [ ] 10. NDLOCR-Lite の結果（`work/searchable/SLUG/ocr/`）の欠け（2026-11-26 確認）：『巨人たちの星』は 1〜34 ページ分しかなく、ルビ（`ruby.tsv` 63 行）もその範囲だけ。『星を継ぐもの』『ガニメデの優しい巨人』『内なる宇宙（上・下）』『プロテウス・オペレーション（上）』は `ocr/` 自体がない。ルビの抽出（`extract-ruby.py`）に全ページの XML が要るので、各冊で記録済みのデバイスのまま OCR だけやり直してから ePub を作り直す。（2026-11-27 追記：これは 2026-11-26 に作業したマシンの話で、gallsk の `work/searchable/` には 8 冊とも全ページの `ocr/*.xml` がある。『巨人たちの星』は gallsk で作り直せば全ページのルビが入る）
- [x] 11. 括弧の OCR の癖を規則で直す（[issue #2](https://github.com/kusanaginoturugi/bookscan-epub/issues/2)、2026-12-01 完了）：`bin/text_layer_utils.py` に `fix_bracket_ocr_quirks` を追加して `rebuild-text-layer.py`・`build-aozora-text.py` へ組み込み、`judge-ocr-disagreements.py` の `paired_bracket` を隣接ページまたぎに対応。5 冊を再生成し、対象 8 箇所を他行への副作用ゼロで修正（括弧不一致：巨人たちの星 6→4、内なる宇宙上 4→3、プロテウス上 27→24）
- [x] 12. OCR エンジンの再検討と文書化（2026-12-01）：本線は現行の NDLOCR-Lite 1.3 を継続し、通常版 NDLOCR（`ndlocr_cli` v2.1）は見送る方針を `docs/ocr-engines.md` と `README.md` に明記
- [x] 13. NDLOCR-Lite v2.0（2026-11-24 公開）の標本テスト（2026-12-01 完了）：`.venv-ndl2` で 2 冊 311 頁・400 行を実測。素の CER は 1.0〜1.2%→0.44〜0.46% へ改善したが、`--enable-tcy` の誤爆副作用は未解消（CER 4.5〜5.4%）、パ／バ誤認も 0.96%→1.44% へ微増していたため本線採用は見送り（`docs/ocr-engines.md`）。パ／バ誤認の実測データを添えて [ndl-lab/ndlocr-lite#72](https://github.com/ndl-lab/ndlocr-lite/issues/72) を起票
- [ ] 14. 『造物主の掟』『造物主の選択』の ePub 3 化とルビ検算（2026-12-01：2 冊とも ePub 3 生成済みで検索可能 PDF 済みの全 8 冊が `output/epub/` に揃った。残りはルビ検算（Gemini Flash に任せる）。2026-12-04 に章番号の誤読（『掟』20・『選択』27か所、『選択』の 9 章見出し欠落を含む）を `overrides.tsv` で直して 2 冊とも作り直した）
- [x] 15. レビュー画面 4 種（`build-voicing-review.py`・`judge-ocr-disagreements.py`・`build-proofread-sample.py`・`audit-ruby.py`）の上部・下部バーへの目次（`artifacts.html`）リンク追加（2026-12-02）
- [x] 16. 『プロテウス・オペレーション（下）』と『華氏451度』の仕上げ（2026-12-02 開始、2026-12-03 完了）：『プロテウス（下）』は検索可能PDFの人手レビュー完了・本文補正10行（`overrides.tsv`）反映・ePub 3（p.11〜344、109ルビ、誤った括弧不一致0件）とルビ検算（12件）を作成し、2026-12-03 にルビ検算12件を確定して ePub 3 を再生成（108ルビ）、完了。『華氏451度』は初回検索可能PDFとレビュー画面を作成済みで、残りはパ／バ（自動修正3語）・判断モデル（34か所）のレビューと ePub 化。2026-12-03 に判断モデル34件とルビ検算1件を Gemini Flash と目視で確定し、ePub 3（p.10〜290、21ルビ）まで生成
- [ ] 17. 横書きの本の検索可能PDF（2026-12-04 開始、『萌え萌えうにっくす！』で30ページ試走）：約物の決まり（`punctuation.txt`）は入れた。残りは、抜き取り検査で横書きの行を選ぶ、表やコマンド出力を縦書きと誤認した行の扱い、余白つき再認識で横書きの行の上下に余白を足して効くか測る

## 見送り

- 通常版 NDLOCR（`ndlocr_cli` v2.1）への切り替え・比較（2026-12-01）：1960 年代以前の近代資料向け旧世代構成であり、`ruby_prediction` も印刷ルビの画像認識ではなく読み上げ用の読み推定のため当て字ルビ抽出に使えない。重くても高精度な別系統モデルの役割は YomiToku が担っているため見送り（詳細 `docs/ocr-engines.md`）。

- LLM に一文単位（ページ・行をまたいで「。」などで区切る）で文章を渡して誤字を探す案（2026-11-26）：『星を継ぐもの』での `bin/audit-text-llm.py`（ページ単位）の結果から、LLM による本文チェックは効果が薄いとユーザーが判断し、見送った。
