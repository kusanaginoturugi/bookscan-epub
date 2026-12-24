# 作業メモ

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

## roborev

- このリポジトリは `roborev`（コミットごとの自動コードレビュー）を有効化済み。設定は `.roborev.toml`、git フック（`post-commit` / `pre-push`）も導入済み。
- 主なコマンド: `roborev doctor`（状態確認）、`roborev job list`（レビュー一覧）、`roborev job show --job <id>`（指摘確認）、`roborev review HEAD`（手動レビュー投入）、`roborev ui`（Web UI）。
- `work/**`・`eval/**`・`data/*.tsv`・`*.html` は `.roborev.toml` の `exclude_patterns` でレビュー差分から外している。
- クロスレビュー: `.git/hooks/post-commit` は、Claude のコミット（`Co-Authored-By: Claude` 付き）を `roborev review HEAD --agent gemini` でレビューさせ、それ以外（agy のコミット）は通常の `roborev post-commit`（`review_agent = 'claude-code'`）に回す。フックは git の管理外なので、元は `~/src/agy-pair/hooks/roborev-post-commit` に置き、`install -m 755 ~/src/agy-pair/hooks/roborev-post-commit .git/hooks/post-commit` で入れる。`roborev init` で入れ直すと標準のフックに戻るので、そのあとは入れ直す。
- 一時的な変更（2026-12-04、ユーザーの判断）: Gemini（agy）の利用枠が 2026-12-08 ごろまで尽きているので、このリポジトリの `.git/hooks/post-commit` は Claude のコミットを `--agent claude-code` でレビューさせている（自分のコミットを自分でレビューする形）。枠が戻ったら `--agent gemini` に戻すか、`~/src/agy-pair/hooks/roborev-post-commit` から入れ直す。
- 修正の担当: claude と agy を agy-pair で並べているときは、コミットした側が自分のコミットのレビューを直す（Claude は roborev のエージェントフック、agy は `AGY_PAIR=1` のときの `~/.gemini/config/hooks/roborev-auto-fix.sh` が、それぞれ自分のコミット分だけを知らせる）。相手の分に手を出すときは `agy-send` / `claude-send` で先に知らせる。
