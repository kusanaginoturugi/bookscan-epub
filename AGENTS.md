# 作業メモ（生成AI向けガイド）

このリポジトリは、生成AIを経由して操作・開発する前提の書籍スキャン処理パイプライン（検索可能PDF・ePub 3）および青空文庫校合ツール（`kyogo`）を含む。まずここを読んで全体像と制約を把握してから動くこと。

## 全体の入口と主要コマンド

用途ごとに入口が3つある。詳細手順は対応するドキュメントを参照する。

| 用途 | 主なコマンド | 主な出力先 | 詳細ドキュメント |
|---|---|---|---|
| 1. 検索可能PDF | `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh <SOURCE_PDF> <SLUG>` | `output/searchable/`、`work/searchable/<SLUG>/lines.tsv`、`review/` | `README.md`、`docs/usage.md` |
| 2. ePub 3 | `bin/build-epub.sh <SOURCE_PDF> <SLUG> [引数]` | `output/epub/`、`work/epub/<SLUG>/` | `docs/usage.md`、`docs/epub-plan.md` |
| 3. 青空文庫の校合（`kyogo`） | `bin/kyogo.py check ...` / `bin/kyogo.py apply ...` | `review/<SLUG>-kyogo/`、校正済みテキスト・作業履歴 | `docs/kyogo.md` |

- 書籍一覧とメタデータ: `data/bookscan-catalog.tsv`（`source`・`title`・`author`・`translator`）、ePub 引数の既定値: `data/epub-books.tsv`。
- 作成済み成果物の把握: `artifacts.md`。保守・キャッシュ・環境再現の詳細: `docs/maintenance.md`。

## クローン直後の前提と環境確認

Git に入っているのはコード・設定・本文を含まない一部の判定 TSV のみ。`vendor/`・`.venv-ndl/`・`input/`・`work/`・`output/`・`review/` は Git 管理外なので、クローンしただけではそのまま動かない。

- **最初に環境を診断する**:
  - `.venv-ndl/bin/python bin/check-env.py --cuda`（CPU 環境なら `--cuda` を外す）
  - `make check`（単体テスト・`sh -n`・`shellcheck`・Python 構文チェック。テスト専用環境なら `requirements/test.txt` を使う）
- **Python 実行環境**: 本番スクリプトはシステムの `python3` ではなく `.venv-ndl/bin/python` を使う。YomiToku は `vendor/.venv-yomitoku/bin/yomitoku`。CUDA 再現用の固定スナップショットは `requirements/cuda.lock`（既存 venv に上書きせず新規 venv で使う）。
- **外部ツール・サーバーの前提**:
  - **ローカル LLM**: OpenAI 互換サーバー（既定 `http://127.0.0.1:8080/v1`、`LLM_URL`・`LLM_MODEL` で変更可）が必要。未起動のまま走らせると判断モデル段などで止まる（飛ばすときは `SKIP_JUDGE=1`）。
  - **Stockmark-OCR**: Docker + `vllm/vllm-openai:v0.26.0` を `bin/stockmark-server.sh` が自動起動・停止する（飛ばすときは `SKIP_STOCKMARK=1`）。
  - **GPU**: 使う場合は `NDLOCR_DEVICE=cuda`（1冊の途中で CPU / CUDA は切り替え不可）。
  - **ePub のルビ検算**: `bin/build-epub.sh` は新しい本で `bin/check-ruby.sh`（`agy` と `claude` のログインが必要）を自動実行する（飛ばすときは `SKIP_RUBY_CHECK=1`、ルビ段ごと飛ばすなら `SKIP_RUBY=1`）。
  - **AozoraEpub3**: `vendor/AozoraEpub3/AozoraEpub3.jar` と Java 21 以上（`JAVA` で指定可）。

## 絶対に守ること

- **著作物を含むファイルを Git に入れない**: `input/`・`output/`・`review/`・`work/` 内の OCR 全文や本文入り TSV は `.gitignore` で除外している。`git add -f` や `.gitignore` の緩和を勝手にしない。本文や画像の受け渡しは `bin/sync-drive.sh`（`gdrive:bookscan-epub/`）のみ。
- **原本が変わったら新しい `SLUG` を使う**: `work/searchable/<SLUG>/source.sha256` で原本の一致を検証している。別原本や別 OCR 世代を同じ `SLUG` に上書きしない。
- **人手判定・個別補正を壊さない**: `*-human.tsv` や `work/searchable/<SLUG>/` の補正ファイル（`overrides.tsv`・`char-map.tsv`・`headings.tsv`・`figures.tsv` 等）は人の判断が最優先。AI が人の判定を勝手に捏造・削除しない（特に `kyogo` は「判定は必ず人が行い、OCR の読みで自動書き換えしない」方針）。
- **複数マシンから同時更新しない**: `bin/sync-drive.sh` はファイル単位の `rclone copy --update` なので、片方で `push` を終えてから別マシンで `pull` する。

## パイプライン運用と変更時の確認

- 検索可能PDFの各段のキャッシュ状態・再実行理由は `.venv-ndl/bin/python bin/pipeline-state.py status --work work/searchable/<SLUG>` / `explain <stage> --work ...` で確認できる。
- `bin/` や `bin/bookscan/` を変更したら必ず `make check` を通す。
- テストを1つだけ走らせるときは `.venv-ndl/bin/python -m unittest discover -s tests -p test_kyogo.py` のようにする（`-m unittest tests.test_modules` では `tests/` の補助モジュールが見つからない）。
- 検索可能PDFの処理に新しいコード依存を追加したら、`bin/bookscan/pipeline.py` の `stages()` も更新する（更新しないとキャッシュが無効化されない）。
- `README.md` や `docs/*.md` の HTML 版を更新するときは `bin/build-docs-html.sh` を使う（`pandoc`・`mmdc` が必要）。

## 作業の始めと終わり

- 作業を始める前に必ず `git pull` と `bin/sync-drive.sh pull` を実行する。終わったら `bin/sync-drive.sh push`（コミットしたなら `git push` も）。自宅（gallsk）とこのマシンの両方で作業していて、本文を含むファイルは Git に入れられず Google Drive（`gdrive:bookscan-epub/`）でしか行き来しない。詳細は README の「3. 複数マシン間の同期（Google Drive）」。
- `docs/handoff.md` は作業のたびには更新しない。状態は実ファイル・`git log`・Drive で確かめる。

## 難しい問題に対応するとき

- 通常の開発・調査作業はメインのモデルが担当する。
- 原因の切り分けが難しい不具合や、修正の影響範囲が広く判断に迷う問題では、上位モデルをサブエージェントとして呼び、原因や修正方針を確認する。難しいと判断した時点で相談してよい。
- 相談には再現条件、関連する差分やログの要点、確認したい点を渡す。回答を踏まえ、メイン側が修正と検証を進める。
- `bin/claude-ruby-index.py` などのバッチ検算（非対話実行）では、モデル比較や利用枠がぶれないよう上位モデルへ自動エスカレーションしない。
- エージェントごとの相談先:
  - Codex: `GPT-6.2 Sol`（メイン）→ `GPT-6.3 Astra`
  - Claude Code: `Sonnet`（メイン）→ `Opus`
  - Antigravity（`agy`）: メインのモデル → `pro`

## roborev（自動レビューは停止中）

- 2026-12-13 にユーザーの判断で、コミットごとの `roborev` の自動レビューと CI の確認をやめた。git フックは roborev を呼ばない。コミットや push のあとにレビューや CI の結果を確かめなくてよい。
- 頼まれたときだけ `roborev review HEAD` で手動で走らせる（結果は `roborev job show --job <id>`）。設定は `.roborev.toml` に残してある。
