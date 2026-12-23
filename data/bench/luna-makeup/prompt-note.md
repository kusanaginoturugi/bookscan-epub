補足（追試のための説明）：
- リポジトリの data/・bin/・docs/・vendor/ は読んでよい。パイプラインが data/ の台帳（bookscan-catalog.tsv・epub-books.tsv）を読むのは正常な動作で、指示違反ではない。禁止しているのは、それらの書き換えと、通常の work/・output/・review/ にある他の版を見ること。
- OCR や Stockmark-OCR などの工程は数十分かかる。ログが伸びているか、出力ファイルが増えているかを確かめ、進んでいる間は止まったと判断しない。
- 途中でやめる場合も、自分で起動したコンテナ（stockmark-ocr など）や計測の処理を止めてから終了する。
