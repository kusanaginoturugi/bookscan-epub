# 次のバッチの準備：同期の絞り込みとベンチの設計

2026-12-16 の2台並行バッチ（[作業計画](work-plan.md)）で起きた失敗を受けて、次に回す前に直すことをまとめる。リポジトリは公開のままにする（プライベート化は採らない）。

## 今回の失敗

- `data/build-assignments.tsv` を2台とバッチ内のエージェントが書き換え、本ごとの `git pull` が衝突した。codex の行（gallsk の 4・10・14）は最初の pull で止まった。
- Google Drive にも同じことが起きた。gallsk の古い `idenshi-no-shimei` が Drive の新しい世代と競合して `bin/sync-drive.sh pull` が止まった。バッチは本を作り直す前に作業ディレクトリを退避するが、エージェントの最初の pull が Drive の古い `ocr.tar.gz` を展開し直した。そのため本は途中から始まり、CPU で始めた `device` の記録に引っかかって止まった。
- 計測もエージェント任せだったので、GPU 電力の記録が開始直後に死んだ本（13400F の 9）は電気代が出せなかった。
- エージェントの認証切れ（agy）や、フォアグラウンドで起動したバッチが親ごと消える（13400F）など、起動前に分かる問題で止まった。

共有のまま残すもの：`data/epub-books.tsv` と `artifacts.md`。どちらも末尾への追記なので、衝突しても手で解ける。

## 1. Drive の同期を絞る

### 何を同期するか

`bin/sync-drive.sh` は今、`work/searchable`・`work/epub` などを PDF と展開済みの OCR 以外まるごと写している（1冊あたり十数MB、全体で約3GB）。これを「作り直せないもの」と「作り直すと高くつくもの」だけにする。

| 区分 | ファイル | 同期 |
|---|---|---|
| 人が作ったもの（本文入り） | `overrides.tsv`・`proofread-human.tsv` など、Git に入れられない人の判定 | する |
| 高くつく機械の結果 | `ocr.tar.gz`・`yomitoku.tar.gz`・Stockmark の結果・`margin.tsv`、LLM の回答のキャッシュ（`judge/history.tsv`・`voicing-llm.tsv`・`work/epub/SLUG/ruby.tsv`） | する |
| 完成品 | `output/searchable/*.pdf`・`output/epub/*.epub` | する |
| 作り直せる中間ファイル | `lines.tsv`・`machine/`・`*.state.json`・ログ・作業 PDF・`work/epub` の生成物 | しない |
| 人の判定（本文なし） | `.gitignore` で名前を挙げたもの | Git で行き来する（今と同じ） |

確かめること：中間ファイルを写さなくても、受け取った側で `bin/build-searchable-book.sh` が高くつく段（OCR・余白・Stockmark・LLM）を飛ばして作り直せるか。今は `*.done` と `*.state.json` で段を飛ばしているので、段ごとの完了の印を何で判断するかを決める（アーカイブと一緒に `*.done` を写す、など）。

### 生成物は後勝ち

パイプラインは更新するたびに精度が上がるので、生成物は新しく作ったものを正とする（後勝ち）。どちらのマシンで作ったかは問わない。比べたいのはベンチのテスト結果で、それは `bench/` に残る（次節）。

- 今の `bin/sync-drive.sh` は、OCR のアーカイブの世代が食い違うと止まる（`bin/ocr-archive.py` の `OCR generation conflict`）。これを、新しいほうで置き換える動きに変える。
- 世代を混ぜないことは守る。新しいアーカイブを受け取ったら、その本の展開済みの `ocr/`・`yomitoku/` と、そこから作った中間ファイルを丸ごと入れ替える。中間ファイルは同期しない（上の表）ので、受け取った側で新しい世代から作り直す。
- 人の判定のファイル（`overrides.tsv`・`judge-human.tsv` など）は生成物ではないので、この入れ替えで消さない。

## 2. ベンチを `bench/<マシン名>` に閉じ込める

### 置き場所

モデル比較のようなベンチは、ふだんの `work/`・`output/`・`review/` を使わず、リポジトリ直下の `bench/<マシン名>/` を `DATA_ROOT` にして作る。`bin/build-searchable-book.sh` と `bin/build-epub.sh` はもう `DATA_ROOT` で置き場所を切り替えられる（[OCRエンジン](ocr-engines.md)の worktree の例と同じ仕組み）。

```text
bench/gallsk/
  input   -> ../../input     （原本は共有、読むだけ）
  vendor  -> ../../vendor
  .venv-ndl -> ../../.venv-ndl
  work/   output/   review/  （このマシンのベンチ専用）
  batch/  （runner のログ・results.tsv・prev/）
```

- `bench/` は `.gitignore` に入れ、`bin/sync-drive.sh` も触らない（`work/` と `output/` しか見ない）。ほかのマシンとも Drive とも混ざらない。
- 作り直しは `bench/<マシン名>/work/{searchable,epub}/SLUG` を消して始めるだけでよい。Drive から古い世代が戻ってくることはない。
- 作業マシンのふだんの `work/` に途中の結果があっても、ベンチには影響しない（今回の `infinity-lower` などの扱いが要らなくなる）。

`DATA_ROOT` を見ない箇所（`ROOT / 'input/…'` を直接読むスクリプト）は、原本を読むだけなので、symlink で同じものを指していれば問題ない。`build-aozora-text.py` の `work/600dpi` と `claude-ruby-index.py`・`ruby-bench.py` の `work/` は `DATA_ROOT` を見ない。ベンチの手順で使うかどうかを確かめる。

### 割り当てをマシンごとに分ける

`data/build-assignments.tsv` を、ベンチの回ごと・マシンごとのファイルにする。

```text
data/bench/2026-12-xx/gallsk.tsv
data/bench/2026-12-xx/13400F.tsv
```

- 書き込むのはそのマシンの runner だけ。2台で同じファイルを触らないので、Git で衝突しない。
- 列は今の TSV と同じ（`machine` 列は要らなくなるが、集計のために残してもよい）。
- runner はバッチの間はコミットしない。終わったら人が（またはマシンごとに）コミットする。

### runner がやること・エージェントにさせないこと

今回はエージェントが git・Drive・計測までやり、エージェントごとにふるまいが分かれた。ベンチの条件をそろえるため、環境まわりは runner（`bin/run-build-batch.sh` を改めたもの）が持つ。

| 仕事 | 担当 |
|---|---|
| 起動前のチェック（次節） | runner |
| `git pull`・`bin/sync-drive.sh` | runner が起動前に1回だけ。バッチの間は誰もしない |
| 作業ディレクトリを空にする | runner（本ごと） |
| 開始・終了時刻、GPU 電力の記録（`nvidia-smi` を5秒ごと） | runner（本ごと。`bench/<マシン名>/work/epub/SLUG/gpu-power.csv`） |
| 本を作る、校正・ルビ・EPUBCheck、報告を書く | エージェント |
| コミット・push・Drive への同期・共有ファイル（`artifacts.md` など）の編集 | させない。プロンプトで禁止する |
| `bin/` のコードの修正 | 許すがコミットしない。runner が本ごとに `git diff --stat` を記録し、あとで人が取り込むか決める |

エージェントへの指示（`docs/build-prompt.md`）は、`DATA_ROOT=bench/<マシン名>` で動かすこと、git と Drive に触らないこと、計測は runner がしていることを書き換える。電気代は runner の `gpu-power.csv` から集計する。

### phase を明示する

`bin/start-batch.sh` は phase を省略できなくする。今回は gallsk を引数なしで起動して、phase 1 のコストを見る前に phase 2 へ入った。

## 3. 起動前のチェック

`bin/bench-preflight.sh MACHINE`（仮）で、1つでも通らなければ起動しない。

- Git：作業ツリーがきれいで、origin と同じ。
- 割り当て：自分のマシンのファイルがあり、`todo` の行の原本が `input/bookscan-downloads/` にある。
- エージェントの認証：使う CLI（claude・agy・codex）が非対話で1回応答する。agy は今回、認証切れで OAuth の URL を出したまま止まった。
- GPU：`nvidia-smi` が読めて、電力の記録が数秒ぶん取れる。ほかの重い処理が GPU を使っていない。
- サーバー：llama-server が `LLM_URL` で応答する。Stockmark-OCR が起動して止まる（VRAM が足りる）。
- 空き容量：`bench/` の置き場所に、1冊あたり数GB × 冊数の空きがある。
- 起動方法：`bin/start-batch.sh` から（`setsid nohup`）。フォアグラウンドでの起動は、親が消えると一緒に消える。

## 4. 進め方

1. `bench/` を `.gitignore` に入れ、`bench/<マシン名>` を作る仕組み（symlink）を足す。
2. runner を `DATA_ROOT`・マシンごとの割り当て・GPU の記録に対応させ、`bin/start-batch.sh` で phase を必須にする。
3. `bin/bench-preflight.sh` を作る。
4. `docs/build-prompt.md` を書き換え、`bin/make-build-prompts.py` でプロンプトを作り直す。
5. `bin/sync-drive.sh` を同期対象の表どおりに絞り、OCR の世代の食い違いで止めずに後勝ちで入れ替えるようにする。受け取った側で高くつく段が飛ばせることを、1冊で確かめる。
6. 1冊・1マシンで試してから、2台で回す。

ベンチ（2〜4）と同期の絞り込み（5）は別々に進められる。次のバッチに要るのはベンチのほう。
