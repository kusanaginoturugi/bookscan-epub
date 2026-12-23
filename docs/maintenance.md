# 保守・検証と構成の評価

2026-12-15。同期、途中再開、ルビ0件、Stockmark の後始末を修正した時点の記録。

## 変更後の運用

- OCR アーカイブ（`ocr.tar.gz`・`yomitoku.tar.gz`）には、中身のファイル名と SHA-256 の一覧（指紋）を `work/searchable/.ocr-manifests/SLUG.STAGE.tsv` に置く（2026-12-23 から）。Drive で同じ名前のファイルが並ばないよう、1つの隠しフォルダにまとめる。指紋の更新日時はアーカイブと同じにする。
- `bin/sync-drive.sh pull` は、Drive の指紋とアーカイブの一覧（更新日時と Drive が持つ MD5）だけを取り、展開済みディレクトリと比べる。不一致なら、本文 TSV や完了マーカーの転送前に停止する。アーカイブを落とすのは、この機械にない本の分と、正しい指紋がない（指紋がない、または更新日時がアーカイブと違う）うえにバイト列が手元と違う分だけ。落としたアーカイブは指紋（ないときは手元のファイル）と照らしてから取り込み、新規の本は従来どおり展開する。既存データを自動的に消して合わせることはしない。以前は照合のために全冊のアーカイブを毎回落としていて、20分以上かかった（今は1分強）。
- `push` は完了マーカーが新しい OCR を再圧縮し、指紋を書いて、展開済みディレクトリとの一致を確認してから送る。圧縮は `tar --sort=name --mtime=@0`・`gzip -n` で、同じ中身からは同じバイト列ができる。OCR を手動で変更したのに完了マーカーを更新していない場合も停止する。
- 指紋のないアーカイブ（以前の `sync-drive.sh` で送ったもの）は、最初の `pull`・`push` で手元のアーカイブから指紋を作る。2台とも新しい `sync-drive.sh` にそろえる。古いほうで送られたアーカイブは指紋と更新日時がずれるので、中身を落として確かめる側に回る。`--dry-run` では実ファイルを取得しないため、内容の一致検証・展開・圧縮は行わない。
- 同時に2台から更新する運用は対象外。`rclone copy --update` はファイル単位で、全書籍を一括更新するトランザクションではない。片方の作業と `push` を終えてから、もう片方で `pull` する。
- 検索可能PDFの後段キャッシュは、処理コード、OCRディレクトリ、原本、補正TSV、設定を反映する。コード依存関係は `bin/bookscan/pipeline.py` の `stages()` に定義し、共通の文字処理とシェル側の引数変更も検知する。新しいモジュールへの依存を追加したときは、この定義も更新する。
- 初回は既存の後段キャッシュとキーが異なるため再生成される。NDLOCR・余白再認識・YomiToku・Stockmark の完了済み OCR は保持する。LLM の段が有効な本では、従来どおりサーバーが必要。
- 原本の SHA-256 を `work/searchable/SLUG/source.sha256` に保存する。同じ作業名で原本が変わった場合は停止する。変更した原本には新しい `SLUG` を使い、OCR と人手判定の対応を保つ。旧作業ディレクトリは最初の実行時に現在の原本を登録するため、過去に使った原本との一致までは遡って検証できない。
- `ocr.done` などは同じ原本・認識環境で確定した OCR として扱う。OCR エンジンやモデルを更新して読み直す場合も、新しい `SLUG` で比較する。後段キーは、完了済みの OCR 自体を読み直す指示ではない。
- 原本のハッシュは後段で共有する。OCRディレクトリは各段の判定時に読み直す。書誌変更は最終PDFのキーにも反映する。完成PDFは一時ファイルで検証してから置換し、失敗時には既存の完成品を残す。
- Stockmark は起動したコンテナIDを一時ファイルに記録し、成功・失敗・INT/TERM時にそのコンテナだけ停止する。既存のサーバーは停止しない。SIGKILLや電源断ではシェルの後始末は実行されない。
- ルビの入力TSVは不存在・不正な列・正常な0件を区別する。0件の本は空の決定TSVで続行できる。過去の判定が残っている場合は、既存の位置保持・孤立判定の警告を継続する。

### OCRの世代が食い違った場合

2台のマシンで同じ本の OCR の世代（`ocr.tar.gz`・`yomitoku.tar.gz` の中身）が違うときは、新しいほうが勝つ（2026-12-24 から。それまでは同期を止めて人が選んでいた）。

- 新しさは、アーカイブの日時と、OCR の完了印（`ocr.done`・`yomitoku.done`）の日時の新しいほうで比べる。
- Drive のほうが新しければ、`pull` が手元の `ocr/`・`yomitoku/` と、そこから作った同期しないファイル（`*.pdf`・`*.prev`）を消し、Drive のアーカイブを展開する。`lines.tsv` などはファイルごとに新しいほうが入る。人の判定の TSV は消さない。
- 手元のほうが新しければ、`pull` は手元をそのまま残し、次の `push` で Drive を置き換える。
- 古い世代を残しておきたいときは、`pull` の前にその本の `work/searchable/SLUG/` を同期対象外の場所へコピーしておく。

## 環境を確認・再現する

既存環境を変更せずに確認する:

```sh
.venv-ndl/bin/python bin/check-env.py --cuda
make check
```

`check-env.py` は Python パッケージ、外部コマンド、Java 21以上、vendor のコミットと実行ファイルを確認する。CUDA provider の登録状態も表示するが、GPUでの実推論やLLMへの接続は行わない。CPU環境では `--cuda` を外す。

`requirements/cuda.lock` は、このマシンの `.venv-ndl`（Python 3.12.16）の全インストール済みパッケージを固定したスナップショット。一般的なCPU環境向けの依存定義ではなく、CUDA環境再現用。共有の既存venvへ上書きせず、新規venvで使う。

```sh
uv venv --python 3.12 .venv-repro
uv pip sync --python .venv-repro/bin/python requirements/cuda.lock
```

パッケージ配布物のハッシュ固定や、別マシンでのクリーンインストール検証までは行っていない。GPUドライバーとシステム側のJava・Poppler・Docker・rcloneは別途必要。YomiTokuの独立venvもこのスナップショットには含まない。

確認時の外部ソース:

| 対象 | リビジョン・設定 |
|---|---|
| NDLOCR-Lite | `e57f7c6bd9cfb3de5f12f008e71ad2122bd44bfd` |
| AozoraEpub3 | `0769e2be69b96fccd60028033e1de27923fa9fa2` |
| Stockmark用コンテナ | `vllm/vllm-openai:v0.26.0`（既存スクリプト指定） |

vendor 内のローカル変更やモデルの配布物はコミットIDだけでは再現できない。特に EPUB ビルドは現在 vendor のテンプレートへ `lang="ja"` を追記するため、ソースのコミットが同じでも作業ツリーは変わりうる。

GPUを使わずテストだけ実行する場合:

```sh
uv venv --python 3.12 .venv-test
uv pip install --python .venv-test/bin/python -r requirements/test.txt
make check PYTHON=.venv-test/bin/python
```

`make check` は別途 `shellcheck` を必要とする。同期の結合テストは実際の `rclone` をローカル一時ディレクトリに接続し、未導入時はスキップを表示する。テストは架空の短文・PDFを作り、本の本文・Drive・実際のDocker/GPUを使わない。検証範囲はルビ判定、章番号、括弧、行またぎ、キャッシュ、同期、Stockmark後始末、PDF置換。全冊のOCR品質評価は別途必要。

## 構成と再開の確認

既存の `bin/*.sh` と Python CLI が実行を担当する。共通処理は `bin/bookscan/` にまとめた。

| モジュール | 担当 |
|---|---|
| `text.py`、`japanese.py` | OCR補正、文字種と前後の行の判定 |
| `aozora.py`、`ruby.py` | 縦書き整形、章番号、ルビ配置と判定の優先順位 |
| `tables.py` | 主要TSVの列定義、必須列の検証、一時ファイル経由での保存 |
| `review/` | 判定済みデータから濁点・判断モデル・抜き取り検査のHTMLを生成。テンプレートは `templates/` に置く |
| `pipeline.py` | 検索可能PDFの各段の入力・出力・依存コード・完了条件 |

検索可能PDFのビルド後、次のコマンドで各段の状態と再実行の理由を確認できる。

```sh
.venv-ndl/bin/python bin/pipeline-state.py status --work work/searchable/SLUG
.venv-ndl/bin/python bin/pipeline-state.py explain text --work work/searchable/SLUG
```

`needed` が真なら再実行の対象。`missing_outputs` は不足ファイル、`changed_inputs` は前回から変わった入力やコードを示す。保存した設定とパスを使うので、別マシンや設定変更後は実際のビルド時の判定と異なる場合がある。初回は後段の旧キーを引き継がず、必要な出力を確認してから `SLUG/*.state.json` を書く。完了済みのOCRで必要な出力が見つからない場合は復元を促して停止する。

## 全体構成の評価

`input → work → review → output` と、人手判定をTSVで保持する方式は、複数冊を少しずつ校正する運用に合っている。今回の分離で文字処理とHTMLは標準ライブラリだけで検証できる。重い認識処理と画像の切り出しにはCLI間の動的importが残り、各段のハッシュ計算には同じファイルを繰り返し読む負担がある。今後は実書籍で所要時間を計測してから、認識器の共通化とハッシュ再利用の優先度を決める。
