# 検索可能PDFとレビューの目次

このページは、このリポジトリで作った成果物への入口。本のページ画像や本文を含むもの（`output/` のPDF、`review/` のレビュー画面、OCRの全文、判断モデルの回答の履歴、正解サンプル、抜き取り検査の正解など）は著作物を含むのでGitに入れていない。これらのリンクは、手元の作業ディレクトリ（とGoogle Drive）でだけ開ける。本文を含まない作業ファイル（辞書・語彙、人の判定と補正のTSV、検索語、集計の一部）はGitに入れてあり、GitHubでも開ける（対象は `.gitignore` に名前で列挙）。『時間泥棒』など傾き補正込みの4冊の成果物は、別のマシン（自宅）で作ったもので、このマシンにはない。`output/` のPDFはGoogle Driveの `bookscan-epub/output/` にも置いてある。リンクが切れていたら、[README](README.md)の「3. 複数マシン間の同期（Google Drive）」の手順で `rclone copy` して戻す。完成品と試験版のPDFは、ページ単位の奇数ページ見開き（`/PageLayout /TwoPageLeft`）で、1ページ目をページ全体に合わせて開く（`/OpenAction` の `/Fit`）設定を持つ。Firefoxでの効き方は[作業記録](docs/progress.md)のPDFの初期表示設定を参照。

## モンスター伝説（2026-12-23、13400F、Claude Haiku 5.5 xhigh）

ロバート・ブロックほか（仁賀克雄 編・訳、ソノラマ文庫海外シリーズ①）。batch の order 17 で、人の判定なしに `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` と `SKIP_RUBY_CHECK=1 bin/build-epub.sh`（7〜253ページ、`--toc 5-6`）を通した。ルビの外部モデル検算は、書籍処理に外部 LLM を使わない方針のため走らせていない。作品題は `headings.tsv` で入れ、扉の挿絵のページ（7・163・175）は全頁画像にした（`figures.tsv`）。p.252 の1語は原本の OCR（raw）を採用する `overrides.tsv` で直した。訳者欄の「訳訳」を避けるため、`data/bookscan-catalog.tsv` の訳者欄を「仁賀克雄 編・」にした。計測は `work/epub/monster-densetsu/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/モンスター伝説%20-%20ロバート・ブロックほか.pdf)・[ePub 3](output/epub/モンスター伝説%20-%20ロバート・ブロックほか.epub) | 260ページ。ePub 3 は7〜253ページ（作品7編・解説）、挿絵7、見出し17件（作品7・解説・章9）、ルビ391、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/monster-densetsu-voicing/index.html)・[判断モデル](review/monster-densetsu-judge/index.html)・[抜き取り検査](review/monster-densetsu-proofread/index.html)・[本文LLM監査](review/monster-densetsu-llm-audit/index.html) | 人のレビューは未実施。パ／バは80組のうち12組が未確定、判断モデルは204件が未確認、抜き取り検査は未実施。本文LLM監査の候補14件のうち高信頼の1件（p.252）のみ反映。章見出し（第一章〜第九章）は射手座の下に入らず大見出しのまま |

## スロー・バード（2026-12-23、13400F、Gemini 4 Hydrogen High）

イアン・ワトスン（佐藤高子ほか訳、ハヤカワ文庫SF〈867〉）。batch の order 13 で、人の判定なしに `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` と `bin/build-epub.sh`（9〜415ページ、`--toc 5-6`）を通した。2行割注と同一列縦積み・タイトル訳者分離を `bin/build-aozora-text.py` で処理し、「パパ→バパ」・2行割注内誤読・著作リスト番号などを `overrides.tsv`（67行）と `char-map.tsv`（摑・嚙）で修正、ルビ検算（442組中36件フラグ）を原本切り抜きで確認し `ruby-human.tsv`（40件）で確定した。計測は `work/epub/slow-bird/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/スロー・バード%20-%20イアン・ワトスン.pdf)・[ePub 3](output/epub/スロー・バード%20-%20イアン・ワトスン.epub) | 420ページ。ePub 3 は9〜415ページ（序文・短編14編・解説、482ルビ、挿絵0、目次16項目）、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/slow-bird-voicing/index.html)・[判断モデル](review/slow-bird-judge/index.html)・[抜き取り検査](review/slow-bird-proofread/index.html)・[ルビ検算](review/slow-bird-ruby/index.html) | 人のレビューはなし。判断モデルの割れた48か所とパ／バの未決5組＋ひらがな2件は未確定、抜き取り検査は未採点 |

## 連帯惑星ピザンの危機（2026-12-22、13400F、Sonnet 5.5 high）

高千穂遙（ソノラマ文庫〈93〉、クラッシャージョウ1）。batch の order 11 で、人の判定なしに `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` と `bin/build-epub.sh`（9〜254ページ、`--toc 5-8`）を通した。余白つき再認識が「ピザン」を「ビザン」に倒した219か所ほか、原本と照合した誤読を `overrides.tsv`（236行）と `char-map.tsv`（摑・嚙・弾）で直し、ルビは `ruby-human.tsv`（9件）で確定した。節の題が行の途中に置かれる組みのため、`bin/build-aozora-text.py` に目次と一致する孤立行を見出しにする判定と、行頭の点列を場面転換にする判定を足した。処理時間・トークン・電気代の計測は `work/epub/rentai-wakusei-pizan-no-kiki/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/連帯惑星ピザンの危機%20-%20高千穂遙.pdf)・[ePub 3](output/epub/連帯惑星ピザンの危機%20-%20高千穂遙.epub) | 260ページ。ePub 3 は9〜254ページ（部の番号1〜5と節の題28、60ルビ、全面挿絵15点、目次33項目）、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/rentai-wakusei-pizan-no-kiki-voicing/index.html)・[判断モデル](review/rentai-wakusei-pizan-no-kiki-judge/index.html)・[抜き取り検査](review/rentai-wakusei-pizan-no-kiki-proofread/index.html)・[ルビ検算](review/rentai-wakusei-pizan-no-kiki-ruby/index.html) | 人のレビューはなし。判断モデルの割れた14か所とパ／バの未決4組は未確定、抜き取り検査は未採点 |

## 日曜日には宇宙人とお茶を（2026-12-16、gallsk、Sonnet 5.5 xhigh）

火浦功の連作短編集（いしかわじゅん絵、ハヤカワ文庫JA）。batch の order 16 で、人の判定なしに `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` と `bin/build-epub.sh`（4〜321ページ、`--toc 9`）を通した。カラー口絵2ページは `figures.tsv`、第四話と番外篇の見出しは `headings.tsv` で入れた。節番号の誤読、落ちた♡、閉じ括弧、初出一覧などはエージェントが原本と照合して `overrides.tsv`（60行）に、ルビ19か所は `ruby-human.tsv` に入れた（人の判定ではない）。扉・白ページと奥付・広告は外した。計測は `work/epub/nichiyoubi-ni-wa-uchuujin-to-ocha-wo/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/日曜日には宇宙人とお茶を%20-%20火浦功.pdf)・[ePub 3](output/epub/日曜日には宇宙人とお茶を%20-%20火浦功.epub) | 328ページ。ePub 3 は4〜321ページ（第一話〜第七話・番外篇・解説、ルビ62、挿絵16（うちカラー口絵2）、見出し51件＝大9・節42。2段組の初出一覧はページ画像）、EPUBCheck エラー・警告0 |
| レビュー | [パ／バ](review/nichiyoubi-ni-wa-uchuujin-to-ocha-wo-voicing/index.html)・[判断モデル](review/nichiyoubi-ni-wa-uchuujin-to-ocha-wo-judge/index.html)・[抜き取り検査](review/nichiyoubi-ni-wa-uchuujin-to-ocha-wo-proofread/index.html)・[ルビ検算](review/nichiyoubi-ni-wa-uchuujin-to-ocha-wo-ruby/index.html) | 人のレビューは未実施。判断モデルは割れた61か所が未確定、抜き取り検査は未実施。括弧不一致12件は、原本どおり段落をまたぐ台詞6組。傍点は再現していない |

## 永遠なる天空の調（2026-12-16、gallsk、Haiku 5.5 High）

K・S・ロビンスンの長編（内田昌之訳、創元SF文庫）。batch の order 12 で、人の判定なしに `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` と `bin/build-epub.sh`（11〜510ページ、`--toc 7`）を通した。解説（503〜510ページ）は本文に入れた。登場人物（4ページ）と奥付・広告は外した。計測は `work/epub/eien-naru-tenkuu-no-shirabe/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/永遠なる天空の調%20-%20K・S・ロビンスン.pdf)・[ePub 3](output/epub/永遠なる天空の調%20-%20K・S・ロビンスン.epub) | 516ページ。ePub 3 は11〜510ページ（前奏曲・第一章〜第九章・解説、ルビ1321、挿絵なし、目次11項目、見出し11件）、EPUBCheck エラー・警告0 |
| レビュー | [パ／バ](review/eien-naru-tenkuu-no-shirabe-voicing/index.html)・[判断モデル](review/eien-naru-tenkuu-no-shirabe-judge/index.html)・[抜き取り検査](review/eien-naru-tenkuu-no-shirabe-proofread/index.html)・[ルビ検算](review/eien-naru-tenkuu-no-shirabe-ruby/index.html) | 人のレビューは未実施。判断モデルは判断した376か所のうち LLM の答えが割れた34か所が未確定、抜き取り検査は未実施。ルビ検算は34件が要確認（LLM の修正案は不確か）。括弧不一致は30件あり、未確認（ログに表示された10件のみ見た） |

## 天の光はすべて星（2026-12-16、gallsk、Sonnet 5.5 Medium）

フレドリック・ブラウン（田中融二訳、ハヤカワ文庫）。人の判定なしで `bin/build-searchable-book.sh` と `bin/build-epub.sh`（9〜276ページ、`--toc 5`）を通し、原本と照合した本文の補正を `overrides.tsv` に入れた。2行割注6か所とルビ2か所は `work/epub/ten-no-hikari/warichu-fix.py` で整える（`build-epub.sh` のあとに青空テキストへかけ、AozoraEpub3 をもう一度通す）。処理時間・トークン・電気代の計測は `work/epub/ten-no-hikari/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/天の光はすべて星%20-%20フレドリック・ブラウン.pdf)・[ePub 3](output/epub/天の光はすべて星%20-%20フレドリック・ブラウン.epub) | 284ページ。ePub 3 は9〜276ページ（1997〜2001年の5章と解説、40ルビ、挿絵なし、目次6項目）、EPUBCheck エラー・警告0 |
| レビュー | [パ／バ](review/ten-no-hikari-voicing/index.html)・[判断モデル](review/ten-no-hikari-judge/index.html)・[抜き取り検査](review/ten-no-hikari-proofread/index.html)・[ルビ検算](review/ten-no-hikari-ruby/index.html)・[本文のLLM監査](review/ten-no-hikari-llm-audit/index.html) | 人のレビューは未実施。判断モデルは割れた12か所が未確定 |

## 奴隷狩りの惑星（2026-12-16）

`bin/build-searchable-book.sh` と `bin/build-epub.sh` で機械処理。EPUB本文は15〜245ページ（1〜27章、ルビ84件、挿絵17点、目次27項目）。EPUBCheck 5.4.0 はエラー・警告0。人手レビュー未実施で、校正候補291件、ルビ監査14件、括弧不一致172件を残件として記録。計測報告は `work/epub/doreigari-no-wakusei/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/奴隷狩りの惑星%20-%20A・バートラム・チャンドラー.pdf)・[ePub 3](output/epub/奴隷狩りの惑星%20-%20A・バートラム・チャンドラー.epub) | 264ページ。本文231ページ（15〜245ページ）、27章、84ルビ、挿絵17点、目次27項目。EPUBCheck 5.4.0 でエラー・警告0 |

## 遺伝子の使命（2026-12-16）

L・M・ビジョルド（小木曽絢子訳、創元SF文庫）。人の判定なしで `bin/build-searchable-book.sh` と `bin/build-epub.sh`（8〜344ページ）を通し、本文の誤読9行を原本と照合して `overrides.tsv` で、ルビはローカルLLMの検算結果と原本の切り出しから `ruby-human.tsv` で直した。処理時間・トークン・電気代の計測は `work/epub/idenshi-no-shimei/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/遺伝子の使命%20-%20L・M・ビジョルド.pdf)・[ePub 3](output/epub/遺伝子の使命%20-%20L・M・ビジョルド.epub) | 356ページ。ePub 3 は8〜344ページ（献辞・1〜15章・訳者あとがき、600ルビ、挿絵なし、目次16項目）、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/idenshi-no-shimei-voicing/index.html)・[判断モデル](review/idenshi-no-shimei-judge/index.html)・[抜き取り検査](review/idenshi-no-shimei-proofread/index.html)・[ルビ検算](review/idenshi-no-shimei-ruby/index.html) | 人のレビューはなし。ルビ検算23件はエージェントが原本の切り出しを見て決めた |

## シャーロック・ホームズの宇宙戦争（2026-12-15）

マンリー・ウェイド・ウェルマン＆ウェイド・ウェルマン（深町眞理子訳、創元推理文庫）。人の判定なしで `bin/build-searchable-book.sh` と `bin/build-epub.sh`（9〜328ページ）を通し、部扉のローマ数字欠落・誤読と本文誤読9行を原本と照合して `overrides.tsv` で直した。見出し階層化（Ⅰ〜Ⅴを大見出し、1〜26章を中見出し）および本文3か所・解説17か所の2行割注は `work/epub/sherlock-holmes-no-uchu-senso/finish.py` で整える（`build-epub.sh` のあとに実行）。処理時間・トークン・電気代の計測は `work/epub/sherlock-holmes-no-uchu-senso/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/シャーロック・ホームズの宇宙戦争%20-%20マンリー・ウェイド・ウェルマン、ウェイド・ウェルマン.pdf)・[ePub 3](output/epub/シャーロック・ホームズの宇宙戦争%20-%20マンリー・ウェイド・ウェルマン、ウェイド・ウェルマン.epub) | 340ページ。ePub 3 は9〜328ページ（著者まえがき・序文・Ⅰ〜Ⅴ・付録・解説、44ルビ、挿絵なし、目次36項目）、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/sherlock-holmes-no-uchu-senso-voicing/index.html)・[判断モデル](review/sherlock-holmes-no-uchu-senso-judge/index.html)・[抜き取り検査](review/sherlock-holmes-no-uchu-senso-proofread/index.html)・[ルビ検算](review/sherlock-holmes-no-uchu-senso-ruby/index.html) | 未レビュー。パ／バは42組すべて自動判定（ひらがな Stockmark 差分は6か所未決）、判断モデルは割れた32か所が未確定、ルビ検算は要確認0件 |

## インフィニティ・リミテッド（下）（2026-12-16、gallsk、Haiku 5.5 Low）

| 項目 | 内容 |
|---|---|
| 完成品 | [検索可能PDF](output/searchable/インフィニティ・リミテッド（下）%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/インフィニティ・リミテッド（下）%20-%20ジェイムズ・P・ホーガン.epub)（p.9〜381、EPUBCheck エラー・警告 0）。章見出しは未検出（ノンブルを誤認しないよう `--no-numeric-headings`）、パ／バ・判断モデル・抜き取り検査は人の確認待ち |

## 不確定世界の探偵物語（2026-12-16 作り直し、gallsk）

鏡明の連作（創元SF文庫）。2026-12-15 に 13400F で作った版（Drive の `work/batch-prev/13400F-20261215/` に退避）と比べるため、gallsk のバッチ（order 0a、Claude Opus 5.5）で最初から作り直した。人の判定なしで `bin/build-searchable-book.sh` と `bin/build-epub.sh`（11〜426ページ）を通し、解説の作品リストの年号（縦中横の2桁数字の脱落）と括弧の誤読60行を、Stockmark-OCR と YomiToku の読みの一致（`work/epub/fukakutei-sekai-no-tantei-monogatari/ocr-consensus.py`）で `overrides.tsv` に直した。作品リストと初出一覧の体裁は `work/epub/fukakutei-sekai-no-tantei-monogatari/finish.py` で整える（`build-epub.sh` のあとに実行）。処理時間・トークン・電気代の計測は `work/epub/fukakutei-sekai-no-tantei-monogatari/usage-report.md`。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/不確定世界の探偵物語%20-%20鏡明.pdf)・[ePub 3](output/epub/不確定世界の探偵物語%20-%20鏡明.epub) | 436ページ。ePub 3 は11〜426ページ（本編8話・あとがき・解説・初出一覧、460ルビ、挿絵なし、目次10項目）、EPUBCheck 5.4.0 でエラー・警告0 |
| レビュー | [パ／バ](review/fukakutei-sekai-no-tantei-monogatari-voicing/index.html)・[判断モデル](review/fukakutei-sekai-no-tantei-monogatari-judge/index.html)・[抜き取り検査](review/fukakutei-sekai-no-tantei-monogatari-proofread/index.html)・[ルビ検算](review/fukakutei-sekai-no-tantei-monogatari-ruby/index.html) | 未レビュー。パ／バは47組中46組を自動判定（1組未決）、判断モデルは割れた28か所が未確定、ルビ検算は13件が未確認 |

## 一晩の一括処理で14冊（2026-12-13）

`work/batch-20261213/run.sh` が `queue.tsv` の順に `NDLOCR_DEVICE=cuda bin/build-searchable-book.sh` を回し、12日23:52から13日7:36までに14冊を機械処理まで通した（1冊24〜46分、失敗0）。『アナンシ号の降下』は『ドリーム・パーク』、『プロテクター』は『時間外世界』、『インフィニティ・リミテッド（上）』は下巻の語を `VOCAB_FROM` で引き継いだ。『夏への扉』は今の手順での作り直し。人のレビューはまだで、完成品は人の判定なしの版。

| 書名 | ページ | パ／バ（自動判定／組） | 判断モデルの割れ | ひらがな未決 | 完成品 | レビュー |
|---|---|---|---|---|---|---|
| インフィニティ・リミテッド（上） | 388 | 112／113 | 36 | 8 | [PDF](output/searchable/インフィニティ・リミテッド（上）%20-%20ジェイムズ・P・ホーガン.pdf) | [パ／バ](review/infinity-upper-voicing/index.html)・[判断モデル](review/infinity-upper-judge/index.html)・[抜き取り検査](review/infinity-upper-proofread/index.html) |
| 量子宇宙干渉機 | 580 | 111／114 | 24 | 11 | [PDF](output/searchable/量子宇宙干渉機%20-%20ジェイムズ・P・ホーガン.pdf) | [パ／バ](review/ryoushi-uchuu-kanshouki-voicing/index.html)・[判断モデル](review/ryoushi-uchuu-kanshouki-judge/index.html)・[抜き取り検査](review/ryoushi-uchuu-kanshouki-proofread/index.html) |
| ミラー・メイズ（下） | 388 | 116／118 | 37 | 1 | [PDF](output/searchable/ミラー・メイズ（下）%20-%20ジェイムズ・P・ホーガン.pdf) | [パ／バ](review/mirror-maze-ge-voicing/index.html)・[判断モデル](review/mirror-maze-ge-judge/index.html)・[抜き取り検査](review/mirror-maze-ge-proofread/index.html) |
| 夏への扉 | 356 | 50／50 | 27 | 0 | [PDF](output/searchable/夏への扉%20-%20ロバート・A・ハインライン.pdf) | [パ／バ](review/natsu-e-no-tobira-voicing/index.html)・[判断モデル](review/natsu-e-no-tobira-judge/index.html)・[抜き取り検査](review/natsu-e-no-tobira-proofread/index.html) |
| 共和国の戦士 | 548 | 106／108 | 43 | 0 | [PDF](output/searchable/共和国の戦士%20-%20スティーヴン・L・ケント.pdf) | [パ／バ](review/kyouwakoku-no-senshi-voicing/index.html)・[判断モデル](review/kyouwakoku-no-senshi-judge/index.html)・[抜き取り検査](review/kyouwakoku-no-senshi-proofread/index.html) |
| 北壁の死闘 | 420 | 91／95 | 35 | 5 | [PDF](output/searchable/北壁の死闘%20-%20ボブ・ラングレー.pdf) | [パ／バ](review/hokuheki-no-shitou-voicing/index.html)・[判断モデル](review/hokuheki-no-shitou-judge/index.html)・[抜き取り検査](review/hokuheki-no-shitou-proofread/index.html) |
| ドリーム・パーク | 534 | 109／112 | 55 | 19 | [PDF](output/searchable/ドリーム・パーク%20-%20ラリイ・ニーヴン、スティーヴン・バーンズ.pdf) | [パ／バ](review/dream-park-voicing/index.html)・[判断モデル](review/dream-park-judge/index.html)・[抜き取り検査](review/dream-park-proofread/index.html) |
| アナンシ号の降下 | 308 | 51／52 | 26 | 3 | [PDF](output/searchable/アナンシ号の降下%20-%20ラリイ・ニーヴン、スティーヴン・バーンズ.pdf) | [パ／バ](review/anansi-gou-no-kouka-voicing/index.html)・[判断モデル](review/anansi-gou-no-kouka-judge/index.html)・[抜き取り検査](review/anansi-gou-no-kouka-proofread/index.html) |
| 時間外世界 | 436 | 100／103 | 43 | 4 | [PDF](output/searchable/時間外世界%20-%20ラリイ・ニーヴン.pdf) | [パ／バ](review/jikangai-sekai-voicing/index.html)・[判断モデル](review/jikangai-sekai-judge/index.html)・[抜き取り検査](review/jikangai-sekai-proofread/index.html) |
| プロテクター | 348 | 92／98 | 40 | 5 | [PDF](output/searchable/プロテクター%20-%20ラリイ・ニーヴン.pdf) | [パ／バ](review/protector-voicing/index.html)・[判断モデル](review/protector-judge/index.html)・[抜き取り検査](review/protector-proofread/index.html) |
| ソラリスの陽のもとに | 324 | 44／44 | 26 | 3 | [PDF](output/searchable/ソラリスの陽のもとに%20-%20スタニスワフ・レム.pdf) | [パ／バ](review/solaris-voicing/index.html)・[判断モデル](review/solaris-judge/index.html)・[抜き取り検査](review/solaris-proofread/index.html) |
| ハイペリオン（上） | 452 | 107／108 | 86 | 1 | [PDF](output/searchable/ハイペリオン（上）%20-%20ダン・シモンズ.pdf) | [パ／バ](review/hyperion-jo-voicing/index.html)・[判断モデル](review/hyperion-jo-judge/index.html)・[抜き取り検査](review/hyperion-jo-proofread/index.html) |
| タイム・パトロール | 300 | 52／56 | 47 | 11 | [PDF](output/searchable/タイム・パトロール%20-%20ポール・アンダースン.pdf) | [パ／バ](review/time-patrol-voicing/index.html)・[判断モデル](review/time-patrol-judge/index.html)・[抜き取り検査](review/time-patrol-proofread/index.html) |
| マイノリティ・リポート | 340 | 59／59 | 30 | 3 | [PDF](output/searchable/マイノリティ・リポート%20-%20フィリップ・K・ディック.pdf) | [パ／バ](review/minority-report-voicing/index.html)・[判断モデル](review/minority-report-judge/index.html)・[抜き取り検査](review/minority-report-proofread/index.html) |

「ひらがな未決」は、Stockmark-OCR が別の濁点・半濁点に読んだひらがなで、画像でもLLMでも決まらなかった箇所（NDLの読みのまま）。作業ファイル（パ／バの辞書・自動修正・判断モデルの反映）は各 `work/searchable/作業名/` にある。

## 傾き補正込みの4冊（2026-11-10）

`bin/build-searchable-book.sh` で作成。各冊とも、辞書補正なしの完成品と、ローカルLLMで作った濁点・半濁点の辞書で補正した版がある。辞書の判定と見送り理由は `work/searchable/作業名/variant-glossary.tsv`。

| 書名 | ページ | 傾き補正 | 完成品 | 辞書補正版 | 辞書 |
|---|---|---|---|---|---|
| 時間泥棒 | 196 | 0 | [PDF](output/searchable/時間泥棒%20-%20ジェイムズ・P・ホーガン.pdf) | [PDF](output/searchable/時間泥棒%20-%20ジェイムズ・P・ホーガン%20辞書補正.pdf) | [8語10か所](work/searchable/jikan-dorobou/variant-glossary.tsv) |
| 暗黒星雲突破！ | 216 | 0 | [PDF](output/searchable/暗黒星雲突破！%20-%20A・B・チャンドラー.pdf) | [PDF](output/searchable/暗黒星雲突破！%20-%20A・B・チャンドラー%20辞書補正.pdf) | [5語11か所](work/searchable/ankoku-seiun-toppa/variant-glossary.tsv) |
| 天の光はすべて星 | 284 | 1 | [PDF](output/searchable/天の光はすべて星%20-%20フレドリック・ブラウン.pdf) | [PDF](output/searchable/天の光はすべて星%20-%20フレドリック・ブラウン%20辞書補正.pdf) | [5語7か所](work/searchable/ten-no-hikari/variant-glossary.tsv) |
| インフィニティ・リミテッド（下） | 388 | 3 | [PDF](output/searchable/インフィニティ・リミテッド（下）%20-%20ジェイムズ・P・ホーガン.pdf) | [PDF](output/searchable/インフィニティ・リミテッド（下）%20-%20ジェイムズ・P・ホーガン%20辞書補正.pdf) | [20語61か所](work/searchable/infinity-lower/variant-glossary.tsv) |

## 困ります、ファインマンさん（2026-12-04）

R・P・ファインマンのエッセイ（大貫昌子訳、岩波現代文庫）。振り分けで EPUB にした最初の図入りの本。`bin/build-searchable-book.sh` で検索可能PDFを作り、判断モデル（38件）・パ／バの自動修正・ルビ（3件）を原本の画像で確かめ、部の番号と、NDLOCR-Lite が落とした図の説明の1行目を `overrides.tsv` で補って ePub 3 を生成した。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/困ります、ファインマンさん%20-%20R・P・ファインマン.pdf)・[ePub 3](output/epub/困ります、ファインマンさん%20-%20R・P・ファインマン.epub) | 372ページ。ePub 3 はまえがき・Ⅰ〜Ⅲ部（章の題は目次の9〜11ページから拾う）・あとがき・訳者あとがき・解説（5〜367ページ、21見出し、3ルビ）。チャレンジャー号の調査の部分の図・写真22点を、図1〜19の説明つきで挿絵にした（図6のスライドは NDLOCR-Lite が図版として取らなかったので、`figures.tsv` で枠を与えた） |
| レビュー | [パ／バ](review/komarimasu-feynman-san-voicing/index.html)・[判断モデル](review/komarimasu-feynman-san-judge/index.html)・[抜き取り検査](review/komarimasu-feynman-san-proofread/index.html)・[ルビ検算](review/komarimasu-feynman-san-ruby/index.html) | パ／バは100組を自動判定、自動修正21語のうち p.64「ボート→ポート」を「直さない」にした。判断モデルは割れた38件をすべて確定（反映250件）。ルビ3件は抽出がカタカナと誤った読み（富来《モト》）を出したので、原本どおり「とが」「ひつぎ」「とぎ」に直した。抜き取り検査は未確認 |
| 作業ファイル | [パ／バの辞書](work/searchable/komarimasu-feynman-san/voicing-glossary.tsv)・[自動修正](work/searchable/komarimasu-feynman-san/voicing-corrections.tsv)・[パ／バの選択](work/searchable/komarimasu-feynman-san/voicing-human.tsv)・[判断モデルの反映](work/searchable/komarimasu-feynman-san/judge/corrections.tsv)・[判定](work/searchable/komarimasu-feynman-san/judge-human.tsv) | |

## 断絶への航海（2026-12-03）

ジェイムズ・P・ホーガンの長編（小隅黎訳）。`bin/build-searchable-book.sh` で検索可能PDFを作り、パ／バ（5組）・判断モデル（34件）・ルビ検算（22件）を Gemini Flash と目視で確定、章番号誤読19箇所を `overrides.tsv` で補正して ePub 3 を生成した。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/断絶への航海%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/断絶への航海%20-%20ジェイムズ・P・ホーガン.epub) | 524ページ。ePub 3 はプロローグ・第一〜三部（第1〜39章）・エピローグ・訳者あとがき（11〜520ページ、45見出し、324ルビ）を青空文庫形式経由で生成 |
| レビュー | [パ／バ](review/danzetsu-e-no-koukai-voicing/index.html)・[判断モデル](review/danzetsu-e-no-koukai-judge/index.html)・[抜き取り検査](review/danzetsu-e-no-koukai-proofread/index.html)・[ルビ検算](review/danzetsu-e-no-koukai-ruby/index.html) | パ／バは120組（自動判定115組、うちLLM 10組・両方正しい3組。選択5組、未決定0組）と自動修正23か所。判断モデルは割れた34件をすべて確定（反映164件）。ルビ検算22件を確定（keep 12、fix 8、drop 2） |
| 作業ファイル | [パ／バの辞書](work/searchable/danzetsu-e-no-koukai/voicing-glossary.tsv)・[自動修正](work/searchable/danzetsu-e-no-koukai/voicing-corrections.tsv)・[パ／バの選択](work/searchable/danzetsu-e-no-koukai/voicing-human.tsv)・[判断モデルの反映](work/searchable/danzetsu-e-no-koukai/judge/corrections.tsv)・[判定](work/searchable/danzetsu-e-no-koukai/judge-human.tsv) | |

## 未来の二つの顔（2026-12-03）

ジェイムズ・P・ホーガンの長編（山高昭訳）。`bin/build-searchable-book.sh` で検索可能PDFを作り、パ／バ（1組）・判断モデル（39件）を Gemini Flash と目視で確定して ePub 3 を生成した。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/未来の二つの顔%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/未来の二つの顔%20-%20ジェイムズ・P・ホーガン.epub) | 532ページ。ePub 3 は8〜514ページ（56見出し、206ルビ、p.187 の図1点）を青空文庫形式経由で生成 |
| レビュー | [パ／バ](review/mirai-no-futatsu-no-kao-voicing/index.html)・[判断モデル](review/mirai-no-futatsu-no-kao-judge/index.html)・[抜き取り検査](review/mirai-no-futatsu-no-kao-proofread/index.html)・[ルビ検算](review/mirai-no-futatsu-no-kao-ruby/index.html) | パ／バ未決定1組（カブセル／カプセル→カプセル）と判断モデル39件をすべて確定。ルビ検算は要確認0件 |
| 作業ファイル | [パ／バの辞書](work/searchable/mirai-no-futatsu-no-kao/voicing-glossary.tsv)・[自動修正](work/searchable/mirai-no-futatsu-no-kao/voicing-corrections.tsv)・[パ／バの選択](work/searchable/mirai-no-futatsu-no-kao/voicing-human.tsv)・[判断モデルの反映](work/searchable/mirai-no-futatsu-no-kao/judge/corrections.tsv)・[判定](work/searchable/mirai-no-futatsu-no-kao/judge-human.tsv) | |

## 未来からのホットライン（2026-12-03）

ジェイムズ・P・ホーガンの長編（山高昭訳）。`bin/build-searchable-book.sh` で検索可能PDFを作り、パ／バ（1組）・判断モデル（41件）・ルビ検算（36件）を Gemini Flash と目視で確定、章番号誤読14箇所ほかを `overrides.tsv` で補正して ePub 3 を生成した。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/未来からのホットライン%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/未来からのホットライン%20-%20ジェイムズ・P・ホーガン.epub) | 452ページ。ePub 3 はプロローグ・第1〜38章・エピローグ・解説（8〜441ページ、41見出し、337ルビ、p.100 の図1点）を青空文庫形式経由で生成 |
| レビュー | [パ／バ](review/mirai-kara-no-hotline-voicing/index.html)・[判断モデル](review/mirai-kara-no-hotline-judge/index.html)・[抜き取り検査](review/mirai-kara-no-hotline-proofread/index.html)・[ルビ検算](review/mirai-kara-no-hotline-ruby/index.html) | パ／バ未決定1組（ビッグ／ピッグ→ビッグ）、判断モデル41件、ルビ検算36件をすべて確定 |
| 作業ファイル | [パ／バの辞書](work/searchable/mirai-kara-no-hotline/voicing-glossary.tsv)・[自動修正](work/searchable/mirai-kara-no-hotline/voicing-corrections.tsv)・[パ／バの選択](work/searchable/mirai-kara-no-hotline/voicing-human.tsv)・[判断モデルの反映](work/searchable/mirai-kara-no-hotline/judge/corrections.tsv)・[判定](work/searchable/mirai-kara-no-hotline/judge-human.tsv) | |

## 華氏451度（2026-12-02）

レイ・ブラッドベリの単発作（宇野利泰訳）。語彙とパ／バの選択は引き継がずに、`bin/build-searchable-book.sh` で通した。判断モデル（34件）とルビ検算（1件）を Gemini Flash と目視で確定し、ePub 3 まで生成済み。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/華氏451度%20-%20レイ・ブラッドベリ.pdf)・[ePub 3](output/epub/華氏451度%20-%20レイ・ブラッドベリ.epub) | 308ページ。巻末目録（292〜306ページ）はレビューの対象外。ePub 3 は10〜290ページ（21ルビ）を青空文庫形式経由で生成 |
| レビュー | [パ／バ](review/kashi-451-do-voicing/index.html)・[判断モデル](review/kashi-451-do-judge/index.html)・[抜き取り検査](review/kashi-451-do-proofread/index.html)・[ルビ検算](review/kashi-451-do-ruby/index.html) | パ／バは51組すべて自動判定（うちLLM 5組、両方正しい1組）と自動修正3か所、判断モデルは割れた34か所をすべて確定、ルビ検算1件も確認済み、抜き取り検査は200行 |
| 作業ファイル | [パ／バの辞書](work/searchable/kashi-451-do/voicing-glossary.tsv)・[自動修正](work/searchable/kashi-451-do/voicing-corrections.tsv)・[判断モデルの反映](work/searchable/kashi-451-do/judge/corrections.tsv)・[判定](work/searchable/kashi-451-do/judge-human.tsv) | |

## プロテウス・オペレーション（下）（2026-12-02）

上巻の語彙（`VOCAB_FROM=proteus-operation-jo`）とパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した。パ／バ、判断モデル、抜き取り検査はユーザーがすべてレビューし、ルビ検算12件を Gemini Flash と目視で確定して ePub 3 を最終化した。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/プロテウス・オペレーション（下）%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/プロテウス・オペレーション（下）%20-%20ジェイムズ・P・ホーガン.epub) | 356ページ。巻末目録（347〜354ページ）はレビューの対象外。ePub 3 は第25〜54章・エピローグ・テクニカル・ノート・読者あとがき（11〜344ページ、33見出し、108ルビ）を青空文庫形式経由で生成 |
| レビュー | [パ／バ](review/proteus-operation-ge-voicing/index.html)・[判断モデル](review/proteus-operation-ge-judge/index.html)・[抜き取り検査](review/proteus-operation-ge-proofread/index.html)・[ルビ検算](review/proteus-operation-ge-ruby/index.html) | パ／バは81組（自動判定79組、うちLLM 2組・両方正しい4組。人の選択4組）と自動修正10か所（うち行をまたぐ語8か所）。判断モデルは311か所を判断し、人の判定64件、反映101件。括弧不一致と抜き取り検査で確認した本文補正10行（`overrides.tsv`）を反映し、抜き取り検査200行の正解率は99.93%（197/200行、誤り5字＝1万字あたり7.0）。ルビ検算12件も確定済み |
| 作業ファイル | [パ／バの辞書](work/searchable/proteus-operation-ge/voicing-glossary.tsv)・[自動修正](work/searchable/proteus-operation-ge/voicing-corrections.tsv)・[人のパ／バの選択](work/searchable/proteus-operation-ge/voicing-human.tsv)・[判断モデルの反映](work/searchable/proteus-operation-ge/judge/corrections.tsv)・[人の判定](work/searchable/proteus-operation-ge/judge-human.tsv) | |

## プロテウス・オペレーション（上）（2026-11-19）

ホーガンの単発作（小隅黎訳）。語彙とパ／バの選択は引き継がずに、`bin/build-searchable-book.sh` で通した。パ／バ、判断モデル、抜き取り検査は、ユーザーがすべてレビューした。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/プロテウス・オペレーション（上）%20-%20ジェイムズ・P・ホーガン.pdf) | 356ページ。巻末目録（340〜354ページ）はレビューの対象外 |
| レビュー | [パ／バ](review/proteus-operation-jo-voicing/index.html)・[判断モデル](review/proteus-operation-jo-judge/index.html)・[抜き取り検査](review/proteus-operation-jo-proofread/index.html) | パ／バは88組（自動判定86組、うち両方正しい2組。人の選択3組）と自動修正21か所（うち行をまたぐ語16か所）。判断モデルは210か所を判断し、人の判定48件、反映69件。抜き取り検査は200行で、完成品の誤りは5行（1万字あたり7.0） |
| 作業ファイル | [パ／バの辞書](work/searchable/proteus-operation-jo/voicing-glossary.tsv)・[自動修正](work/searchable/proteus-operation-jo/voicing-corrections.tsv)・[人のパ／バの選択](work/searchable/proteus-operation-jo/voicing-human.tsv)・[判断モデルの反映](work/searchable/proteus-operation-jo/judge/corrections.tsv)・[人の判定](work/searchable/proteus-operation-jo/judge-human.tsv) | |

## 造物主の選択（2026-11-18）

『造物主の掟』の続編（同じ小隅黎訳）。前作の語彙（`VOCAB_FROM`）と、前作が引き継いだ5冊分のパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した。パ／バは、画像の確率差とLLMで決める新しい段で作り直した（[作業記録](docs/progress.md)の「パ／バを画像の確率とLLMで決める」）。人のレビュー前。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/造物主の選択%20-%20ジェイムズ・P・ホーガン.pdf) | 500ページ。巻末目録（496〜498ページ）はレビューの対象外 |
| レビュー | [パ／バ](review/zoubutsushu-no-sentaku-voicing/index.html)・[判断モデル](review/zoubutsushu-no-sentaku-judge/index.html)・[抜き取り検査](review/zoubutsushu-no-sentaku-proofread/index.html) | パ／バは80組すべて自動判定（LLM 2組、両方正しい5組）と自動修正22か所（うち行をまたぐ語19か所）、判断モデルは割れた37か所、抜き取り検査は200行 |
| 作業ファイル | [パ／バの辞書](work/searchable/zoubutsushu-no-sentaku/voicing-glossary.tsv)・[自動修正](work/searchable/zoubutsushu-no-sentaku/voicing-corrections.tsv)・[判断モデルの反映](work/searchable/zoubutsushu-no-sentaku/judge/corrections.tsv)・[前作の語彙](work/searchable/zoubutsushu-no-sentaku/vocabulary.tsv) | |

## 造物主の掟（2026-11-13）

前の5冊のパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した（翻訳者が違うので語彙は引き継いでいない）。人のレビュー前。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/造物主の掟%20-%20ジェイムズ・P・ホーガン.pdf) | 580ページ。巻末目録（561〜577ページ）はレビューの対象外 |
| レビュー | [パ／バ](review/zoubutsushu-no-okite-voicing/index.html)・[判断モデル](review/zoubutsushu-no-okite-judge/index.html)・[抜き取り検査](review/zoubutsushu-no-okite-proofread/index.html) | パ／バは114組中113組を自動判定（LLM 3組、両方正しい1組）と自動修正45か所（うち行をまたぐ語37か所。2026-11-19に作り直し）、判断モデルは割れた54か所、抜き取り検査は200行 |

## 内なる宇宙（上・下）（2026-11-12）

前の3冊の語彙とパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した。パ／バと判断モデルの割れた箇所は、ユーザーがすべてレビューした。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [上巻](output/searchable/内なる宇宙（上）%20-%20ジェイムズ・P・ホーガン.pdf)・[下巻](output/searchable/内なる宇宙（下）%20-%20ジェイムズ・P・ホーガン.pdf) | 404ページと388ページ。巻末目録（上巻388〜401、下巻378〜385ページ）はレビューの対象外 |
| レビュー（上巻） | [パ／バ](review/uchinaru-uchu-jo-voicing/index.html)・[判断モデル](review/uchinaru-uchu-jo-judge/index.html) | パ／バ7組と自動修正1語、判断モデルの割れた30か所をすべて確認済み |
| レビュー（下巻） | [パ／バ](review/uchinaru-uchu-ge-voicing/index.html)・[判断モデル](review/uchinaru-uchu-ge-judge/index.html) | パ／バ5組と自動修正1語、判断モデルの割れた49か所をすべて確認済み |

## 巨人たちの星（2026-11-12）

前の2冊の語彙とパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した。パ／バと判断モデルの割れた箇所は、ユーザーがすべてレビューした。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/巨人たちの星%20-%20ジェイムズ・P・ホーガン.pdf) | 484ページ。巻末目録（475〜482ページ）はレビューの対象外 |
| レビュー | [パ／バ](review/kyojin-tachi-no-hoshi-voicing/index.html)・[判断モデル](review/kyojin-tachi-no-hoshi-judge/index.html) | パ／バ29組と自動修正7語（プローヒリオ→ブローヒリオ76か所など）、判断モデルの割れた37か所をすべて確認済み |

## ガニメデの優しい巨人（2026-11-12）

前作の語彙とパ／バの選択を引き継いで、`bin/build-searchable-book.sh` で通した。パ／バと判断モデルの割れた箇所は、ユーザーがすべてレビューした。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/ガニメデの優しい巨人%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/ガニメデの優しい巨人%20-%20ジェイムズ・P・ホーガン.epub) | 340ページ。巻末目録（326〜335ページ）はレビューの対象外。ePub 3 は青空文庫形式経由で454ルビを反映 |
| レビュー | [パ／バ](review/ganymede-no-yasashii-kyojin-voicing/index.html)・[判断モデル](review/ganymede-no-yasashii-kyojin-judge/index.html)・[ルビ検算](review/ganymede-no-yasashii-kyojin-ruby/index.html) | パ／バ4組と自動修正1か所、判断モデルの割れた箇所をすべて確認済み。ルビ検算87件は未確認 |

## 星を継ぐもの（2026-11-12）

`bin/build-searchable-book.sh`（YomiToku、パ／バ、判断モデル込み）で初めて通した本。パ／バと判断モデルの割れた箇所は、ユーザーがすべてレビューした。

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/searchable/星を継ぐもの%20-%20ジェイムズ・P・ホーガン.pdf)・[ePub 3](output/epub/星を継ぐもの%20-%20ジェイムズ・P・ホーガン.epub) | 324ページ。巻末目録（312〜322ページ）はレビューの対象外。パ／バは自動判定51組、判断モデルの反映107か所（旧字体の規則14、行をまたぐパ／バを含む）。ePub 3 は青空文庫形式経由で835ルビを反映 |
| レビュー | [パ／バ](review/hoshi-wo-tsugu-mono-voicing/index.html)・[判断モデル](review/hoshi-wo-tsugu-mono-judge/index.html) | パ／バは自動判定なしの11組、判断モデルは352か所。画面下の「次の未確認」（n／p）で移動できる |
| 抜き取り検査 | [画面](review/hoshi-wo-tsugu-mono-proofread/index.html) | 本文から無作為に選んだ200行。人が正解を選ぶと、段階ごとの誤り率が出る |
| 履歴 | [判断の履歴](work/searchable/hoshi-wo-tsugu-mono/judge/history.tsv)・[適用した差分](work/searchable/hoshi-wo-tsugu-mono/judge/corrections.tsv)・[パ／バの辞書](work/searchable/hoshi-wo-tsugu-mono/voicing-glossary.tsv) | |

## 濁点・半濁点のレビュー（2026-11-11）

『夏への扉』の [濁点・半濁点レビュー](review/summer-door-voicing/index.html)。濁点・半濁点1字だけが違うカタカナ語52組を、原本の縮小画像・行・3倍拡大で確かめて選ぶ。選んだ結果は画面の下のTSVにまとまり、`--fix-variants` の辞書になる。YomiTokuの全ページの結果は `work/voicing/summer-door/yomitoku/`。

## OCRのCPUとGPUの比較（2026-11-11）

虎よ・インフィニティ上巻・夏への扉から141ページを抜き出し、NDLOCR-LiteをCPUとCUDAで比べた。精度は同等で、速さは約3倍。詳細は[作業記録](docs/progress.md)の「GPU（CUDA）でのOCRと余白つき再認識」。

| 種類 | ファイル | 内容 |
|---|---|---|
| 標本 | [manifest.json](work/ocr-engine-check/manifest.json) | 冊ごとの `subset.pdf` のページと、正解行93行 |
| `ocr.py` の比較 | [report-ocr.txt](work/ocr-engine-check/report-ocr.txt) | 保存分・CPU・CUDA 2回。食い違い43行の一覧つき |
| 本番の文字列の比較 | [report-margin.txt](work/ocr-engine-check/report-margin.txt) | 余白つき再認識を含む。正解行の誤り CPU 14/3300、CUDA 13/3300（括弧の補正前は20、19） |
| YomiTokuとの比較 | [report-engines.txt](work/ocr-engine-check/report-engines.txt) | 正規化と部分文字列で採点。正解行の誤り 本番NDL 14〜15/3374、YomiToku 94/3374。無作為ページの食い違い130か所の一覧つき（画像確認ではNDLが正しい90、YomiTokuが正しい28、両方誤り12） |
| 括弧の補正後 | [report-engines-brackets.txt](work/ocr-engine-check/report-engines-brackets.txt) | `--fix-brackets` を当てた本番NDL。正解行の誤り CPU 9、CUDA 8/3374。YomiTokuとの食い違い124行 |

## 夏への扉

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/trial/夏への扉%20-%20ロバート・A・ハインライン.pdf) | 356ページ（2026-11-11 置き換え。2026-11-19に146ページ「パア」を行の上書きで直して作り直し）。余白30pxの再認識（高さ400px以上の縦書き行）、ダッシュ・括弧・引用符の補正、[レビュー画面](review/summer-door-voicing/index.html)でユーザーが確定した[52語の辞書](work/eval/summer-door-voicing-glossary.tsv)による濁点・半濁点の補正（40種69か所）、NDLとYomiTokuの食い違い231か所をローカルLLMで判断して[ユーザーがすべてレビューした](review/summer-door-judge/index.html)差分60件、[字の置き換え](work/eval/summer-door-char-map.tsv)（掴→摑7か所）。正解35行の編集差0 |
| 旧版 | [2026-11-11の人手辞書版](output/trial/old/夏への扉%20-%20ロバート・A・ハインライン%202026-11-11%20人手辞書.pdf)・[2026-11-05の完成品](output/trial/old/夏への扉%20-%20ロバート・A・ハインライン%202026-11-05.pdf)・[括弧補正のみ](output/trial/old/夏への扉%20-%20ロバート・A・ハインライン%20括弧補正.pdf) | 旧完成品は画像確認済み15語の辞書（13種38か所）で、括弧・引用符の補正なし。正解35行の編集差2 |
| 注釈試作 | [薄色・右開き・注釈入りPDF](output/trial/夏への扉%20-%20ロバート・A・ハインライン%20注釈試作%20Firefox版%20薄色右開き.pdf) | PDFページ21・23・24に注釈と出典リンク。本文の偶数ページ176枚の端線を修正。Readest用の右開き指定入り。追加の[語句候補](data/summer-door-note-candidates.md) |
| 再認識 | [余白別認識結果](work/margin/summer-door.tsv)・[実行ログ](work/margin/summer-door.log) | 全6181行。保存済みOCRと余白0・8・14・20・30pxの読み |
| 正解 | [無作為35行](work/margin/summer-door-gold-random.tsv) | 読みが変わる群15行、同じ群10行、ルビに近い行10行。完成品の編集差0（旧完成品は2） |
| 辞書 | [画像確認済み15語](work/eval/summer-door-glossary.tsv)・[頻出語候補332語](work/eval/summer-door-glossary-candidates.tsv) | 確認済みの語だけを `--fix-variants` に使う |
| 中間PDF | [画像保持版](output/trial/summer-door-sanitized.pdf)・[原本OCR版](output/trial/summer-door-original-ocr.pdf)・[文字層版（辞書補正前）](output/trial/summer-door-text-unfinalized.pdf)・[文字層版](output/trial/summer-door-text-unfinalized-v2.pdf)・[括弧補正の文字層版](output/trial/summer-door-text-unfinalized-brackets.pdf)・[人手辞書版の文字層版](output/trial/summer-door-text-unfinalized-human.pdf)・[完成品の文字層版](output/trial/summer-door-text-unfinalized-judge.pdf) | 作業確認用。閲覧には完成品を使う |

OCRのページ別JSON・TXT・XMLは `work/trial/summer-door-ocr/` に保存してある。

## インフィニティ・リミテッド（上）

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/trial/インフィニティ・リミテッド（上）%20-%20ジェイムズ・P・ホーガン.pdf) | 388ページ（2026-11-11 置き換え。作業名v3）。高さ400px以上の縦書き行は余白30pxの再認識（`--min-height 400`）、ダッシュ・括弧・引用符の補正、画像確認済みの辞書と個別補正。正解43行の編集差5（旧完成品101、v2 9） |
| 旧版 | [2026-11-04の完成品](output/trial/old/インフィニティ・リミテッド（上）%20-%20ジェイムズ・P・ホーガン%202026-11-04.pdf)・[v2](output/trial/old/インフィニティ・リミテッド（上）%20-%20ジェイムズ・P・ホーガン%20v2.pdf)・[v2 括弧補正](output/trial/old/インフィニティ・リミテッド（上）%20-%20ジェイムズ・P・ホーガン%20v2%20括弧補正.pdf) | 旧完成品は保存済みOCRのみ。v2は余白30pxを全行に使い、短い行の閉じかぎ括弧が落ちる |
| 評価（旧完成品） | [ページ画像と文字層のレビュー](review/infinity-upper-eval/index.html) | 通常10ページ、例外ページ、空白ページの画像。v2は対象外 |
| 評価（旧完成品） | [集計JSON](review/infinity-upper-eval/report.json)・[標本TSV](review/infinity-upper-eval/sample.tsv) | 文字層一致、検索語13件、標本一覧。4ページ・行10の補正を直した後に再実行すると、4ページが不一致になる（完成品は直す前の補正のまま） |
| 辞書 | [画像確認済み13語](work/eval/infinity-upper-glossary.tsv) | 補正に使う表記 |
| 辞書 | [頻出語候補517語](work/eval/infinity-upper-glossary-candidates.tsv)・[上位30語の画像](review/infinity-upper-glossary/index.html) | 未確認候補は自動補正に使わない |
| 補正 | [画像確認済みの7行](work/eval/infinity-upper-overrides.tsv)（4ページ・行10はv2用に修正済み）・[検索語13件](work/eval/infinity-upper-queries.tsv) | 元OCRを残して文字層だけ補正 |
| 文章レビュー | [画像付きレビュー](review/infinity-upper-llm/index.html)・[採点TSV](review/infinity-upper-llm/ranked.tsv) | ローカルLLMで選んだ20行。スコアは正誤判定ではない |
| 中間PDF | [画像保持版](output/trial/infinity-upper-sanitized.pdf)・[原本OCR版](output/trial/infinity-upper-original-ocr.pdf)・[文字層版](output/trial/infinity-upper-text-unfinalized.pdf)・[v2文字層版](output/trial/infinity-upper-text-unfinalized-v2.pdf)・[v2括弧補正の文字層版](output/trial/infinity-upper-text-unfinalized-v2-brackets.pdf)・[完成品の文字層版](output/trial/infinity-upper-text-unfinalized-v3.pdf) | 作業確認用。閲覧には完成品を使う |

OCRのページ別JSON・TXT・XMLは `work/trial/infinity-upper-ocr/` に保存してある。評価結果と手順は[作業記録](docs/progress.md)を参照。

### 行画像の余白と再認識

| 種類 | ファイル | 内容 |
|---|---|---|
| 再認識 | [全ページの余白別認識結果](work/margin/infinity-upper.tsv) | 全6621行。保存済みOCRと余白0・8・14・20・30pxの読み。v2の文字層の元 |
| 正解 | [無作為23行](work/margin/gold-random.tsv)・[既存の20行](work/margin/gold-existing.tsv) | 原本画像から転記。`bin/margin-recognize.py --score` で採点 |
| 感度実験 | [条件別の認識結果](work/ocr-sensitivity/variants.tsv)・[余白の比較](work/ocr-sensitivity/pad-sweep.tsv)・[集計JSON](work/ocr-sensitivity/summary.json)・[正解行](work/ocr-sensitivity/gold-lines.tsv) | 傾き補正比較の6ページで、枠の幅・揺らし・JPEG品質・余白を変えて認識モデルだけ再実行 |

### 傾き補正の比較

| 種類 | ファイル | 内容 |
|---|---|---|
| OCR比較 | [画像と正解テキストのレビュー](work/deskew-study/index.html)・[集計JSON](work/deskew-study/report.json)・[正解TSV](work/deskew-study/gold.tsv) | 6ページ、13行、488文字の原本・再保存・傾き補正後比較 |
| 座標検証 | [補正後画像＋補正前OCRの文字層](work/deskew-study/transformed-ocr.pdf)・[青字での位置確認用PDF](work/deskew-study/transformed-visible.pdf)・[検索位置の画像](work/deskew-study/search-hit-35.jpg) | 文字層を画像と同じ角度だけ回転 |
| 中間データ | [原本ページ抜粋](work/deskew-study/original.pdf)・[再保存のみ](work/deskew-study/reencoded.pdf)・[補正後ページ抜粋](work/deskew-study/rotated.pdf)・[対応表](work/deskew-study/pages.tsv) | 35、160、179、192、209、210ページ |

比較の再実行には `../bookscan/vendor/.venv-ndlocr/bin/python bin/deskew-study.py --score` を使う。

## 虎よ、虎よ！

| 種類 | ファイル | 内容 |
|---|---|---|
| 完成品 | [検索可能PDF](output/trial/虎よ、虎よ！%20-%20アルフレッド・ベスター.pdf)・[文字層版](output/trial/tiger-text-normalized-v2-brackets.pdf) | 364ページ（2026-11-11 置き換え）。空白修正 v2（15ページ・行9、254ページ・行4の個別補正を追加）に、括弧・引用符の補正（〝〟21個、〈〉8個）を加えた版 |
| 旧版 | [2026-11-04の初版](output/trial/old/虎よ、虎よ！%20-%20アルフレッド・ベスター%202026-11-04.pdf)・[空白修正](output/trial/old/虎よ、虎よ！%20-%20アルフレッド・ベスター%20空白修正.pdf)・[空白修正 v2](output/trial/old/虎よ、虎よ！%20-%20アルフレッド・ベスター%20空白修正%20v2.pdf)・[v2の評価](review/tiger-eval-v2/index.html) | 空白修正が2026-11-11までの完成品。v2は正解15行の編集差3、検索語7/12で空白修正と同じ |
| 評価（空白修正） | [ページ画像と文字層のレビュー](review/tiger-eval/index.html)・[集計JSON](review/tiger-eval/report.json) | 通常・例外ページ、検索語の照合 |
| 辞書 | [確認済み語](work/eval/tiger-glossary.tsv)・[頻出語候補](work/eval/tiger-glossary-candidates.tsv) | 候補は未確認 |
| 補正 | [個別補正](work/eval/tiger-overrides.tsv)・[画像照合した正解行](work/eval/tiger-gold.tsv)・[検索語](work/eval/tiger-queries.tsv) | 原本画像で確認した内容 |
| 文章レビュー | [画像付きレビュー](review/tiger-llm/index.html)・[採点TSV](review/tiger-llm/ranked.tsv) | ローカルLLMによる優先順位 |

## プロジェクト資料

- [README](README.md)：方針、再現手順、各スクリプトの説明
- [作業記録](docs/progress.md)：評価結果、制約、次の作業
- [書誌カタログ](data/bookscan-catalog.tsv)：元PDF名と書名の対応

HTMLは `pandoc --standalone --toc -M lang=ja -M title=検索可能PDFとレビューの目次 -o artifacts.html artifacts.md` で再生成できる。

## EPUB/PDF 振り分けの確認（2026-12-03）

蔵書83冊を、EPUB にするか PDF のまま残すかに振り分ける試み。本文から等間隔に選んだ36ページの見本画像（`bin/format-triage-sheets.py`）を Gemini（agy）と Claude Sonnet に互いの答えを見せずに判定させ、旧判定（`data/epub-candidates.tsv`、画像処理による図版検出）と比べた。3つとも一致した58冊を除く25冊を人が確定する。

| 種類 | ファイル | 内容 |
|---|---|---|
| レビュー | [振り分けの確認](review/format-triage/index.html) | 旧判定とモデルの判定が揃わなかった25冊（モデル2つは一致・旧判定とだけ違う20冊、モデル同士で割れた5冊）。確定した結果は `work/format-triage/human.tsv` に保存する |
| 作業ファイル | [Gemini の判定](work/format-triage/gemini-36.tsv)・[Claude Sonnet の判定](work/format-triage/claude-sonnet-36.tsv) | 書名・判定・理由（挿絵の見えたページ番号つき）。本文は含まない |
