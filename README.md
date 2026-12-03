# Verified Treasury Tables

米財務省の *Monthly Treasury Statement* の Table 1 と Table 4 を、数値の出典座標と見出しをたどれる JSON と HTML に変換します。同梱の 2024 年 11 月号で動作を確認しました。

## 処理の流れ

1. `extract/` は PDF のテキストレイヤーから単語と境界矩形を取得します。表題を起点に見出し・明細・注記を分け、数値の右揃えから候補グリッドを組み立てます。
2. `structure/` はインデントと列の位置から階層を復元します。Table 1 は会計年度と月、Table 4 は分類階層と期間・金額種別を各セルに結び付けます。`[$ millions]` の位置と表記を単位の根拠として保持します。任意の `HeaderProposer` には見出しとインデントを渡し、返された JSON は既存の見出しを指すインデックスとして検証します。提案が無効なら座標による推定に戻ります。標準の HTTP・MCP は決定論的に動作します。
3. `verify/` は数値構文、単位、脚注、合計と差額を検査します。丸めの注記がある場合は、関係する各金額の表示桁から誤差の上限を求めます。空欄などで式を確かめられない場合は処理ログに残します。不一致は式の左辺のセルを `held` にし、元の値と座標を保存します。
4. `render/` は列見出しのグループを持つ HTML を作り、各データセルから `headers` で該当する行・列の見出し、`aria-describedby` で単位を参照します。JSON は値、元の文字列、見出しパス、単位、ページ、境界矩形、検査状態を返します。空欄の矩形は推定した列位置です。整数は JSON の数値、小数は精度を保持する文字列です。空欄・ダッシュ・取引なし・脚注による閾値未満は `kind` で区別します。
5. `eval/run.py` は PDF の処理完了後に同梱 API スナップショットを読みます。API 値と見出しの正解に照らし、PyMuPDF の標準抽出と同じ対象で比較します。API 照合に伴う保留は評価プロセス内で適用します。日常のアップロード処理は PDF 内の根拠を使います。

## ローカル実行

Python 3.11 以上の環境で、この差分を元の置き場に重ねて `data/` の入力を使います。

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest
python eval/run.py > eval/RESULTS.md
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

別の端末からアップロードし、返された `html_path` をブラウザで開きます。`trace_path` には抽出・構造推定・検査・出力のログがあります。`/docs` からも操作できます。

```sh
curl --fail-with-body -F 'file=@data/mts_202411.pdf' http://127.0.0.1:8000/tables
```

- `POST /tables` は multipart の `file` を受け取り、結果 ID と両表を返します。
- `GET /tables/{id}.html` は読み上げ用の見出しを関連付けた HTML を返します。
- `GET /trace/{id}` は採用した見出し推定方法、単位の根拠、検査の通過・失敗・スキップ、保留数を返します。
- MCP クライアントでは起動コマンドに仮想環境の Python、引数に `mcp_server.py` の絶対パスを指定します。stdio の `verified_table` に `pdf_base64` として PDF を渡すと表とログが構造化 JSON で返ります。

このコアはテキストレイヤーのある対応レイアウトを対象とします。OCR、別の表形式、見出しをまたぐ複数ページの表、永続化は未実装です。PDF の上限は 10 MiB・100 ページです。HTTP の結果は直近 16 件をメモリに保持します。コンテナ構成は [deploy/README.md](deploy/README.md) にあります。

## データと使用部品の出典

- PDF は U.S. Department of the Treasury の *Monthly Treasury Statement*, November 2024 です。同梱ファイルを使っています。 [data/mts_202411.pdf](data/mts_202411.pdf)
- 評価用 JSON は U.S. Treasury Fiscal Data の Monthly Treasury Statement Table 1・Table 4 スナップショットです。 [Table 1 JSON](data/api_mts_table_1_202411.json) · [Table 4 JSON](data/api_mts_table_4_202411.json) · [Fiscal Data API](https://api.fiscaldata.treasury.gov)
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
