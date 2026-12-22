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

### 完成品はモデルの優先度で選ぶ

同じ原本から作った検索可能 PDF と EPUB は、通常の `output/` に1組だけ置く。ベンチの各版は比較用に残す。書き込み時刻は完成品の評価に使わない。

- ベンチ用 TSV の末尾、14列目に `priority` を追加する。正の整数で大きいほど優先する。実験やマシンをまたいで同じ基準を使う。未指定なら比較用にだけ保存する。順位は割り当てたモデルと effort に対して人が決める。本文の正しさを自動採点する仕組みはない。
- バッチが成功した本を `bin/book-editions.py` が確認する。PDF と EPUB が両方あり、EPUBCheck で警告・エラーがない場合に限り、新規または現在より上位の版を採用する。同順位・下位・既存版の順位不明は現状維持。検証失敗は `selection-failed` として記録する。
- `output/selected/書名 - 著者.json` に採用した原本・モデル・effort・優先度・両ファイルのチェックサムを記録する。採用済みの本を作り直すときも別の `DATA_ROOT` を使う。本文や原本との一致は別途確認する。
- `bin/sync-drive.sh` の pull と push でも同じ優先度を使う。管理対象の版は2ファイルを照合してから採用情報を送る。両側とも採用情報がない従来のファイルは従来どおり更新日時で同期する。複数マシンの push は同時に行わない。

### OCR キャッシュの世代（今後の計画）

照合のために全アーカイブを落とすのはやめ、指紋で比べるようにした（2026-12-23、[保守](maintenance.md)）。食い違ったときに止まる動きは変えていない。

- 今の `bin/sync-drive.sh` は、OCR のアーカイブの世代が食い違うと止まる（`bin/ocr-archive.py` の `OCR generation conflict`）。これを、新しいほうで置き換える動きに変える。
- 世代を混ぜないことは守る。新しいアーカイブを受け取ったら、その本の展開済みの `ocr/`・`yomitoku/` と、そこから作った中間ファイルを丸ごと入れ替える。中間ファイルは同期しない（上の表）ので、受け取った側で新しい世代から作り直す。
- 人の判定のファイル（`overrides.tsv`・`judge-human.tsv` など）は生成物ではないので、この入れ替えで消さない。

## 2. ベンチを `bench/<マシン名>/<モデル名>/<effort>/<実験名>` に閉じ込める

### 置き場所

モデル比較のようなベンチは、ふだんの `work/`・`output/`・`review/` を使わず、リポジトリ直下の `bench/<マシン名>/<モデル名>/<effort>/<実験名>/` を `DATA_ROOT` にして作る。`bin/build-searchable-book.sh` と `bin/build-epub.sh` はもう `DATA_ROOT` で置き場所を切り替えられる（[OCRエンジン](ocr-engines.md)の worktree の例と同じ仕組み）。

```text
bench/gallsk/
  _batch/trial/  （batch.log、nohup.log、results.tsv、STOP）
  claude-haiku-5-5/low/trial/
    input、vendor、.venv-ndl  （リポジトリ直下へのリンク）
    work/   output/   review/
    batch/  （order ごとのプロンプトとログ、prev/）
  claude-sonnet-5-5/low/trial/
    …同じ構成…
```

- `bench/` は `.gitignore` に入れ、`bin/sync-drive.sh` も触らない（`work/` と `output/` しか見ない）。ほかのマシンとも Drive とも混ざらない。
- 作り直しは `bench/<マシン名>/<モデル名>/<effort>/<実験名>/work/{searchable,epub}/SLUG` を消して始めるだけでよい。Drive から古い世代が戻ってくることはない。
- 作業マシンのふだんの `work/` に途中の結果があっても、ベンチには影響しない（今回の `infinity-lower` などの扱いが要らなくなる）。

### 実行方法

1. `data/bench/trial/gallsk.tsv` などに、`data/build-assignments.tsv` と同じ列と末尾の `priority` を用意する。同じ本を比べる行では `source` と `slug` をそろえ、`order` を分ける。例えば同じ本の Haiku low に10、Sonnet low に20を指定すると、両方成功した場合は順序によらず Sonnet 版が残る。同一実験内の同一モデル・effort・書籍の重複は不可。effort が `-` の保存先は `default`。
2. `BENCH=trial bin/start-batch.sh gallsk 1` で phase 1 を開始。ベンチでは phase が必須。プロンプトは行ごとにその場で生成し、通常の `prompts/` は使わない。単独で `BENCH=trial MACHINE=gallsk bin/run-build-prompt.sh 1` を起動した場合はベンチ内での製本のみで、採用処理はしない。
3. `tail -f bench/gallsk/_batch/trial/batch.log` で進捗を確認し、`touch bench/gallsk/_batch/trial/STOP` で次の本の前に止める。再比較で全版を残すときは実験名を変える。`BENCH` 未指定の実行は従来の通常モード。

### 割り当てをマシンごとに分ける

`data/build-assignments.tsv` を、ベンチの回ごと・マシンごとのファイルにする。

```text
data/bench/2026-12-xx/gallsk.tsv
data/bench/2026-12-xx/13400F.tsv
```

- 書き込むのはそのマシンの runner だけ。2台で同じファイルを触らないので、Git で衝突しない。
- `machine` 列はファイル名と一致させる。
- runner はバッチの間はコミットしない。終わったら人が（またはマシンごとに）コミットする。

### runner の分担案（GPU 計測と事前確認は未実装）

今回はエージェントが git・Drive・計測までやり、エージェントごとにふるまいが分かれた。ベンチの条件をそろえるため、環境まわりは runner（`bin/run-build-batch.sh` を改めたもの）が持つ。

| 仕事 | 担当 |
|---|---|
| 起動前のチェック（次節） | runner |
| `git pull`・`bin/sync-drive.sh` | runner が起動前に1回だけ。バッチの間は誰もしない |
| 作業ディレクトリを空にする | runner（本ごと） |
| 開始・終了時刻、GPU 電力の記録（`nvidia-smi` を5秒ごと） | runner（本ごと。`bench/<マシン名>/<モデル名>/<effort>/<実験名>/work/epub/SLUG/gpu-power.csv`） |
| 本を作る、校正・ルビ・EPUBCheck、報告を書く | エージェント |
| コミット・push・Drive への同期・共有ファイル（`artifacts.md` など）の編集 | させない。プロンプトで禁止する |
| `bin/` のコードの修正 | ベンチ中は変更しない |

ベンチ用の指示は Git・Drive の操作を禁止する。現状の GPU 計測はまだエージェント側で行う。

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

1. GPU 計測を runner に移し、ベンチ用の指示も更新する。
2. `bin/bench-preflight.sh` を作る。
3. 同期対象の絞り込みと OCR キャッシュの世代管理を実装する。
4. 1冊・1マシンで試してから、2台で回す。
