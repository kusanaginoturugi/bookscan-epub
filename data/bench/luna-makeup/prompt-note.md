補足（追試のための説明）：
- リポジトリの data/・bin/・docs/・vendor/ は読んでよい。パイプラインが data/ の台帳（bookscan-catalog.tsv・epub-books.tsv）を読むのは正常な動作で、指示違反ではない。禁止しているのは、それらの書き換えと、通常の work/・output/・review/ にある他の版を見ること。
- OCR や Stockmark-OCR などの工程は数十分かかる。ログが伸びているか、出力ファイルが増えているかを確かめ、進んでいる間は止まったと判断しない。
- 途中でやめる場合も、自分で起動したコンテナ（stockmark-ocr など）や計測の処理を止めてから終了する。
- 長い処理は、終わるまで戻らない前景のコマンドとして実行する（例：`bin/build-searchable-book.sh ... > log 2>&1; echo exit=$?`）。「監視します」と書いて応答を終えると、その時点でセッションが終わり、処理も止まる。最後の報告を書き終えるまで、応答を終えない。
- 大きなファイルは丸ごと出力せず、`rg` や `sed -n` で必要な部分だけ読む。DATA_ROOT にあるのは今回の作業用の空のディレクトリだけで、ほかの版はない。
- コマンドの出力に「truncated output」と出たら、省略された部分は読めていない。範囲を狭めて読み直す。空のコマンドは実行しない。時刻は `date` の値をそのまま使ってよい。
- DATA_ROOT の中の input/・vendor/・.venv-ndl はリポジトリ本体へのシンボリックリンクで、これはベンチの正しい形（読むだけの共有物）。隔離が足りないと判断しない。
- 下読みは省いてよい。次のコマンドから始めれば足りる（リポジトリ直下で実行。DATA_ROOT は冒頭の値）。
  1. `export DATA_ROOT=…; mkdir -p "$DATA_ROOT/work/epub/rentai-wakusei-pizan-no-kiki"`
  2. GPU計測をバックグラウンドで始める（nvidia-smi を5秒ごとに gpu-power.csv へ）
  3. `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh 0101-20150604103514920_check.pdf rentai-wakusei-pizan-no-kiki > "$DATA_ROOT/work/epub/rentai-wakusei-pizan-no-kiki/searchable.log" 2>&1; echo exit=$?`（30分前後かかる。終わるまで待つ）
  4. `SKIP_RUBY_CHECK=1 bin/build-epub.sh 0101-20150604103514920_check.pdf rentai-wakusei-pizan-no-kiki > "$DATA_ROOT/work/epub/rentai-wakusei-pizan-no-kiki/epub.log" 2>&1; echo exit=$?`
  5. 誤認識の確認と修正、EPUBCheck、計測の集計と報告。
