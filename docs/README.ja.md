# SumOrHold

米財務省の *Monthly Treasury Statement* の Table 1 と Table 4 を、数値の出典座標と見出しをたどれる JSON と HTML に変換します。同梱の 2024 年 11 月号、2025 年 3 月号、2026 年 6 月号で動作を確認しました。

## 処理の流れ

1. `extract/` は PDF のテキストレイヤーから単語と境界矩形を取得します。表題を起点に見出し・明細・注記を分け、数値の右揃えから候補グリッドを組み立てます。数値に付いた数字の脚注は、隣接する PDF スパンの文字サイズ・ベースライン・座標を照合して判別します。元の字句と矩形を保持し、分離を裏付けるスパンを `footnote_evidence` に含めます。
2. `structure/` はインデントと列の位置から階層を復元します。Table 1 は会計年度と月、Table 4 は分類階層と期間・金額種別を各セルに結び付けます。`[$ millions]` の位置と表記を単位の根拠として保持します。任意の `HeaderProposer` には見出しとインデントを渡し、返された JSON は既存の見出しを指すインデックスとして検証します。提案が無効なら座標による推定に戻ります。標準の HTTP・MCP は決定論的に動作します。
3. `verify/` は数値構文、単位、脚注、合計と差額を検査します。丸めの注記がある場合は、関係する各金額の表示桁から誤差の上限を求めます。各セルの `arithmetic_checks` に、通過した式の左辺の行・列の見出しパスと配列内の位置、式での役割を記録します。空欄などで式を確かめられない場合は処理ログに残します。不一致は式の左辺のセルを `held` にし、理由と座標を保存します。
4. `render/` は列見出しのグループを持つ HTML を作り、各データセルから `headers` で該当する行・列の見出し、`aria-describedby` で単位を参照します。セルに状態の文言と配色を付けます。JSON は値、元の文字列、見出しパス、単位、ページ、境界矩形、検査状態を返します。空欄の矩形は推定した列位置です。絶対値が 2⁵³ − 1 以下の整数は JSON の数値です。その範囲を超える整数と小数は精度を保持する文字列です。空欄・ダッシュ・取引なし・脚注による閾値未満は `kind` で区別します。
5. `eval/run.py` は PDF の処理完了後に同梱 API スナップショットを読みます。API 値と見出しの正解に照らし、PyMuPDF の標準抽出と同じ対象で比較します。API 照合に伴う保留は評価プロセス内で適用します。日常のアップロード処理は PDF 内の根拠を使います。

表ごとの `status_counts` は次の3状態を集計します。

| `status` | 条件 |
| --- | --- |
| `arithmetic_checked` | 通過した式の左辺または内訳に入り、保留理由がない |
| `read_unchecked` | 保留理由がなく、通過した式への参加がない |
| `held` | 保留理由がある |

## 読み取りの決まりを直す手順（Warden）

見出しの語や脚注の字の大きさなどの決まりが紙面に合わなくなると、数値が保留になるか、表の読み取りが拒否されます。Warden はコマンドラインの手順で、言語モデルが新しい決まりの案を出し、コードが対象の月とほかの月を読み直して試験し、人が承認するまで元の決まりを使い続けます。モデルは、足し算の検査・丸めの許容・保留の条件を変えられません。

2 つの場面はどちらもこちらで用意した実験です。2025 年 3 月号では脚注の判別をわざと切り、2025 年 8 月号では写しの見出し `Period` を `Interval` に替えました。Web の `/warden` は保存した実行を再生する頁で、モデルを呼ばず、決まりも変えません。実行の回数と結果は [英語の README](../README.md#repairing-a-reading-rule)、仕組みは [WARDEN.md](WARDEN.md) にあります。

## ローカル実行

Python 3.11 以上の環境で、リポジトリの直下から実行します。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
python eval/run.py --month 202411
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

別の端末からアップロードします。応答の `html` を HTML ファイルに保存してブラウザで開けます。`trace` には抽出・構造推定・検査・出力のログがあります。`/docs` からもアップロードできます。

```sh
curl --fail-with-body -F 'file=@data/mts_202411.pdf' http://127.0.0.1:8000/tables
```

- `POST /tables` は multipart の `file` を受け取り、結果 ID、両表、完成した `html`、手順の配列 `trace` を1回の応答で返します。
- 対象外の PDF には HTTP 422 を返します。`detail` に `code` と `message` があり、表題が不足する場合は `missing_tables` に表番号が入ります。容量超過は HTTP 413 です。
- `GET /tables/{id}.html` は読み上げ用の見出しを関連付けた HTML を返します。
- `GET /trace/{id}` は採用した見出し推定方法、単位の根拠、検査の通過・失敗・スキップ、保留数を返します。
- `GET /statements/{yyyymm}/summary`・`/tables`・`/cell`・`/find`・`/page/{n}.png` は、201501 から今月までの月の公開の PDF をサーバーが財務省から取り込み、アップロード無しで返します（照らしたのは 6 か月だけで、書式の変わった月は断ることがあります）。引数と例は [AGENT_INTERFACE.md](AGENT_INTERFACE.md) にあります。
- `GET /demo/altered` は引数を取らず、2025 年 8 月の明細の印刷された合計を 1 か所だけ記憶の中で変えた写し（表 1 の FY 2025 → Year-to-Date の Receipts を 4,690,953 から 4,691,953 へ）を処理した結果を返します。保留の状態を試すための写しで、本物の明細ではありません。
- MCP クライアントでは起動コマンドに仮想環境の Python、引数に `mcp_server.py` の絶対パスを指定します。stdio の `verified_table` に `pdf_base64` として PDF を渡すと、HTTP と同じ `tables`、`html`、`trace` が構造化 JSON で返ります。

このコアはテキストレイヤーのある対応レイアウトを対象とします。OCR、別の表形式、見出しをまたぐ複数ページの表、永続化は未実装です。PDF の上限は 10 MiB・100 ページです。後から参照する GET のために、直近 16 件をメモリに保持します。コンテナ構成は [deploy/README.md](../deploy/README.md) にあります。

## データと使用部品の出典

- PDF は U.S. Department of the Treasury の *Monthly Treasury Statement* です。同梱ファイルを使っています。 [2024年11月](../data/mts_202411.pdf) · [2025年3月](../heldout/mts_202503.pdf) · [2026年6月](../heldout/mts_202606.pdf)
- 評価用 JSON は U.S. Treasury Fiscal Data の Monthly Treasury Statement Table 1・Table 4 スナップショットです。 [2024年11月](../data/) · [2025年3月と2026年6月](../heldout/) · [Fiscal Data API](https://api.fiscaldata.treasury.gov)
- 座標付きのテキスト取得と標準表抽出ベースラインには Artifex の PyMuPDF を使用しています。 [PyMuPDF](https://github.com/pymupdf/PyMuPDF)
- HTTP API とフォーム処理には FastAPI、Starlette、python-multipart を使用し、ASGI サーバーは Uvicorn です。 [FastAPI](https://github.com/fastapi/fastapi) · [Starlette](https://github.com/encode/starlette) · [python-multipart](https://github.com/Kludex/python-multipart) · [Uvicorn](https://github.com/Kludex/uvicorn)
- MCP は公式 Python SDK、入出力と見出し提案の検証は Pydantic です。 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [Pydantic](https://github.com/pydantic/pydantic)
- テストには pytest と HTTPX、コンテナベースには Python の公式イメージを使用しています。 [pytest](https://docs.pytest.org/) · [HTTPX](https://github.com/encode/httpx) · [Python Docker Official Image](https://github.com/docker-library/python)

<details>
<summary>検証環境に入った間接依存の出典</summary>

- [annotated-doc](https://github.com/fastapi/annotated-doc) · [annotated-types](https://github.com/annotated-types/annotated-types) · [anyio](https://github.com/agronholm/anyio) · [attrs](https://www.attrs.org/) · [certifi](https://github.com/certifi/python-certifi) · [cffi](https://github.com/python-cffi/cffi)
- [click](https://github.com/pallets/click/) · [cryptography](https://github.com/pyca/cryptography/) · [h11](https://github.com/python-hyper/h11) · [httpcore](https://github.com/encode/httpcore) · [httpx-sse](https://github.com/florimondmanca/httpx-sse) · [idna](https://github.com/kjd/idna)
- [iniconfig](https://github.com/pytest-dev/iniconfig) · [jsonschema](https://github.com/python-jsonschema/jsonschema) · [jsonschema-specifications](https://github.com/python-jsonschema/jsonschema-specifications) · [opentelemetry-api](https://github.com/open-telemetry/opentelemetry-python) · [packaging](https://github.com/pypa/packaging) · [pluggy](https://github.com/pytest-dev/pluggy)
- [pycparser](https://github.com/eliben/pycparser) · [pydantic-settings](https://github.com/pydantic/pydantic-settings) · [pydantic_core](https://github.com/pydantic/pydantic/tree/main/pydantic-core) · [Pygments](https://github.com/pygments/pygments) · [PyJWT](https://github.com/jpadilla/pyjwt) · [python-dotenv](https://github.com/theskumar/python-dotenv)
- [referencing](https://github.com/python-jsonschema/referencing) · [rpds-py](https://github.com/crate-py/rpds) · [sse-starlette](https://github.com/sysid/sse-starlette) · [typing-inspection](https://github.com/pydantic/typing-inspection) · [typing_extensions](https://github.com/python/typing_extensions)

</details>
