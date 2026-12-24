# register_to_qdrant.py - 既存Q/A CSV → Qdrant 登録 CLIツール ドキュメント

**Version 2.7** | 最終更新: 2026-12-25

---

## 目次

1. [概要](#概要)
2. [アーキテクチャ構成図](#1-アーキテクチャ構成図)
3. [モジュール構成図](#2-モジュール構成図)
4. [クラス・関数一覧表](#3-クラス関数一覧表)
5. [クラス・関数 IPO詳細](#4-クラス関数-ipo詳細)
6. [設定・定数](#5-設定定数)
7. [エクスポート](#6-エクスポート)
8. [変更履歴](#7-変更履歴)
9. [付録: 依存関係図](#付録-依存関係図)

---

## 概要

`register_to_qdrant.py` は、**既存の Q/A CSV（`question` と `answer` の列が必須）を Embedding 生成のうえ Qdrant ベクトルデータベースに登録する**「登録専用」の統合CLIツールです。`register_csv_to_qdrant.py` と `register_qdrant.py` を統合した最終版で、Q/A 自動生成は行わず、入力 CSV からテキストを切り出し→ベクトル化→アップサートまでを単一コマンドで実行します。

> ⚠️ **`--provider openai` は効かない**（§5.4 の 1）。受け付けるが Embedding は常に Gemini（3072 次元）で、payload の `embedding_model` に
> `text-embedding-3-small` と**誤った名前を書く**。`make_qa_register_qdrant.py` では同じ問題を 2026-09-25 に `choices=["gemini"]` で直している。
>
> 📌 **データ管理タブの「③ Qdrant 登録」は本モジュールの `register_to_qdrant()` を呼ぶ**（`backend/app/core/data_jobs.py`）。CLI と Web で登録結果は同じ。
> ディレクトリ全体の位置づけは [`README_qa_qdrant.md`](README_qa_qdrant.md)、データの形は [`qa_qdrant_data_flow.md`](qa_qdrant_data_flow.md)。
>
> 📝 **役割の分担**: Q/A 自体の生成（LLM による質問・回答の自動生成）は本モジュールの責務外です。Q/A 生成は別モジュール（例: `make_qa.py` / `make_qa_register_qdrant.py`）が担当し、本モジュールはその出力 CSV を Qdrant に流し込む後段ステップを担当します。

### 主な責務

- 入力 CSV の読み込みと列の検査（`question` / `answer` が必須）、ベクトル化する文の決定
- 重複テキストの除去（Embedding コスト削減・件数突合ズレ防止）
- Gemini Embedding (`gemini-embedding-001`, 3072次元) によるテキストのベクトル化（先読みパイプライン）
- Qdrant コレクションの新規作成・再作成・追記の制御
- ファイル名正規化（日時サフィックス除去）と UI 用 CSV の自動生成
- 登録後の件数突合検証

### 各責務対応のモジュール

| # | 責務 | 対応モジュール | 説明 |
|---|------|--------------|------|
| 1 | CSV読み込み・カラム検出 | `register_to_qdrant.py` | `detect_text_column()` で必須の列を確かめ、ベクトル化する文を決める |
| 2 | 重複テキストの除去 | `register_to_qdrant.py` | 正規化テキストの集合で `df`/`texts` を同期して絞り込み |
| 3 | テキストの Embedding 生成 | `services.qdrant_service.embed_texts_for_qdrant` | Gemini Embedding を呼び出してベクトル化 |
| 4 | コレクション準備 | `services.qdrant_service.create_or_recreate_collection_for_qdrant` | recreate/新規/追記の3モードに対応 |
| 5 | ファイル名正規化と UI 用 CSV 出力 | `register_to_qdrant.py` | `normalize_source_filename()` と `question`/`answer` 抽出 |
| 6 | 登録後の件数突合 | `register_to_qdrant.py` | `client.get_collection().points_count` と処理件数を比較 |

### 主要機能一覧

| 機能 | 説明 |
|------|------|
| `normalize_source_filename()` | ファイル名から `_YYYYMMDD_HHMMSS` サフィックスを除去 |
| `detect_text_column()` | 必須の列（`question` / `answer`）を確かめ、ベクトル化する文を決める |
| `register_to_qdrant()` | CSV を Qdrant に登録するメイン処理関数 |
| `main()` | CLI エントリーポイント（argparse） |

---

## 1. アーキテクチャ構成図

### 1.1 システム全体構成

```mermaid
flowchart TB
    subgraph CLIENT["クライアント層"]
        USER["ユーザー / CLI"]
        PIPELINE["Q/A 生成パイプライン"]
    end

    subgraph MODULE["register_to_qdrant.py"]
        MAIN["main()"]
        REG["register_to_qdrant()"]
        NORM["normalize_source_filename()"]
        DETECT["detect_text_column()"]
    end

    subgraph EXTERNAL["外部サービス / ストレージ"]
        QACSV["既存 Q/A CSV"]
        GEMINI["Gemini Embedding API"]
        QDRANT[("Qdrant Vector DB :6333")]
        UICSV["UI 用 CSV"]
    end

    USER --> MAIN
    PIPELINE --> QACSV
    QACSV --> REG
    MAIN --> REG
    REG --> DETECT
    REG --> NORM
    REG --> GEMINI
    REG --> QDRANT
    REG --> UICSV

classDef default fill:#000,stroke:#fff,color:#fff
classDef subgraphStyle fill:#1a1a1a,stroke:#fff,color:#fff
class USER,PIPELINE,MAIN,REG,NORM,DETECT,QACSV,GEMINI,QDRANT,UICSV default
style CLIENT fill:#1a1a1a,stroke:#fff,color:#fff
style MODULE fill:#1a1a1a,stroke:#fff,color:#fff
style EXTERNAL fill:#1a1a1a,stroke:#fff,color:#fff
```

### 1.2 データフロー

1. ユーザーが CLI で `--input-file`・`--collection` 等を指定して実行
2. CSV を読み込み、`detect_text_column()` で必須の列を確かめ、ベクトル化する文を決定（列が無ければ Qdrant に触る前に終わる）
3. 重複テキストを除去し、`df` と `texts` を同期して縮約
4. Qdrant クライアントを初期化し、`--recreate` に応じてコレクションを準備
5. バッチを `ThreadPoolExecutor` で先読みしつつ Gemini Embedding を生成
6. `build_points_for_qdrant()` で `PointStruct` を構築し、`upsert_points_to_qdrant()` で投入
7. 登録後に `points_count` と処理件数を突合してログ出力
8. オプションで `question`/`answer` のみの UI 用 CSV を生成

---

## 2. モジュール構成図

### 2.1 内部モジュール構成

```mermaid
flowchart TB
    subgraph ENTRY["エントリ"]
        MAIN["main()"]
    end

    subgraph CORE["コア処理"]
        REG["register_to_qdrant()"]
        DETECT["detect_text_column()"]
        NORM["normalize_source_filename()"]
    end

    subgraph PIPE["並列パイプライン"]
        POOL["ThreadPoolExecutor"]
        EMBED["embed_texts_for_qdrant()"]
        BUILD["build_points_for_qdrant()"]
        UPSERT["upsert_points_to_qdrant()"]
    end

    subgraph SUPPORT["Qdrant サポート"]
        CLIENTF["create_qdrant_client()"]
        CREATEC["create_or_recreate_collection_for_qdrant()"]
    end

    MAIN --> REG
    REG --> DETECT
    REG --> NORM
    REG --> CLIENTF
    REG --> CREATEC
    REG --> POOL
    POOL --> EMBED
    REG --> BUILD
    REG --> UPSERT

classDef default fill:#000,stroke:#fff,color:#fff
classDef subgraphStyle fill:#1a1a1a,stroke:#fff,color:#fff
class MAIN,REG,DETECT,NORM,POOL,EMBED,BUILD,UPSERT,CLIENTF,CREATEC default
style ENTRY fill:#1a1a1a,stroke:#fff,color:#fff
style CORE fill:#1a1a1a,stroke:#fff,color:#fff
style PIPE fill:#1a1a1a,stroke:#fff,color:#fff
style SUPPORT fill:#1a1a1a,stroke:#fff,color:#fff
```

### 2.2 外部依存関係

| ライブラリ | 種別 | 用途 |
|-----------|------|------|
| `pandas` | サードパーティ | CSV 読み込み / DataFrame 操作 |
| `argparse` | 標準 | CLI 引数解析 |
| `logging` | 標準 | 進捗ログ出力 |
| `re` | 標準 | ファイル名の日時サフィックス除去 |
| `concurrent.futures.ThreadPoolExecutor` | 標準 | Embedding 先読み並列化 |
| `os`, `sys` | 標準 | パス解決・終了コード制御 |

### 2.3 内部依存モジュール

| モジュール | インポート要素 | 用途 |
|-----------|----------------|------|
| `services.qdrant_service` | `embed_texts_for_qdrant` | Gemini Embedding 生成 |
| `services.qdrant_service` | `build_points_for_qdrant` | `PointStruct` 構築（内容ベース ID） |
| `services.qdrant_service` | `upsert_points_to_qdrant` | バッチ単位のアップサート |
| `services.qdrant_service` | `create_or_recreate_collection_for_qdrant` | コレクション作成・再作成 |
| `qdrant_client_wrapper` | `create_qdrant_client` | Qdrant クライアントの生成 |

---

## 3. クラス・関数一覧表

本モジュールはクラスを定義しません（関数のみ）。

### 3.1 関数一覧（カテゴリ別）

#### ユーティリティ関数

| 関数名 | 概要 |
|-------|------|
| `normalize_source_filename(filename)` | ファイル名から `_YYYYMMDD_HHMMSS` サフィックスを除去 |
| `detect_text_column(df, text_col)` | 必須の列を確かめ、ベクトル化する文を決める |

#### メイン処理関数

| 関数名 | 概要 |
|-------|------|
| `register_to_qdrant(...)` | CSV を Qdrant に登録するメイン処理（バッチ + 先読み） |
| `main()` | CLI エントリーポイント |

---

## 4. クラス・関数 IPO詳細

### 4.1 使用例

| # | パターン | いつ使うか | 例 |
|---|---------|-----------|----|
| 1 | **基本**: Q/A CSV を作り直したコレクションへ登録（CLI） | `make_qa.py` の出力を登録する | 4.1.1 |
| 2 | 件数・バッチを絞って試す・UI 用 CSV を作らない | 本番の前の動作確認 | 4.1.2 |
| 3 | ベクトル化する列を指定する | `question` だけをベクトル化したい（§4.2 `detect_text_column`） | 4.1.3 |
| 4 | Python から呼ぶ（**データ管理タブと同じ組み立て方**） | アプリから登録する・追記と重複除去の挙動を確かめる | 4.1.4 |
| 5 | 起動時・入力の検査で止まるとき | キーが無い・列名の誤り・Q/A の列が無い | 4.1.5 |

> 📝 **確かめ方（2026-10-11）**: 4.1.1〜4.1.5 はすべて実行した。Embedding（Gemini）はスタブ（文字列から決まる 3072 次元）に差し替え、
> **Qdrant は実物**（`docker-compose` の Qdrant）を使った。入力は 4 件の Q/A CSV（`make_qa.py` の出力）と 4 行のチャンク CSV。4.1.2 と 4.1.5 の 3 つ目は 2026-12-25 に同じやり方で実行し直した。
> 出力例のログは `[2026-10-11 07:30:12,345] INFO [__main__] ` の部分を省いて載せている（本モジュールの書式 `[%(asctime)s] %(levelname)s [%(name)s] %(message)s` は効く・§5.1）。
> スクリプトのパスは `qa_qdrant/register_to_qdrant.py`（v2.1 までの例は `python register_to_qdrant.py` で、リポジトリ直下からは動かなかった）。

#### 4.1.1 基本: Q/A CSV を登録する

```bash
# 前提: .env に GOOGLE_API_KEY（Embedding）、Qdrant 起動済み。Ollama は要らない（LLM を使わない）
python qa_qdrant/register_to_qdrant.py \
  --input-file qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv \
  --collection document_qa \
  --recreate

# 出力例（抜粋）:
# 📝 ベクトル化対象: 'question' + 'answer' の結合
# 📎 ファイル名正規化: qa_pairs_document_chunks_20261011_101500.csv → qa_pairs_document_chunks.csv
#    ✅ 進捗: 4 / 4 件完了 (100.0%)
# 🔍 登録後検証: Qdrant側件数=4 / 今回処理=4
# 🎉 登録完了！
#    登録件数     : 4 件
#    UI用CSV      : qa_output/qa_pairs_document_chunks.csv
```

> ⚠️ **ベクトル化するのは `question` と `answer` を改行でつないだ文**（`question` / `answer` 列があるとき）。
> `make_qa_register_qdrant.py` の `run_registration()` も 2026-10-11 から同じ `detect_text_column()` を使うので、どの入口で登録しても同じ文になる（§5.4 の 2）。

#### 4.1.2 件数・バッチを絞って試す（UI 用 CSV なし）

```bash
# 先頭 3 件だけ、2 件ずつ Embedding する
python qa_qdrant/register_to_qdrant.py \
  --input-file qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv \
  --collection document_qa_test \
  --recreate \
  --max-docs 3 \
  --batch-size 2 \
  --no-create-ui-csv

# 出力例（抜粋）:
#    ⚠️  3 件に制限しました（テストモード）
# 📝 ベクトル化対象: 'question' + 'answer' の結合
#    ✅ 進捗: 2 / 3 件完了 (66.7%)
#    ✅ 進捗: 3 / 3 件完了 (100.0%)
# 🔍 登録後検証: Qdrant側件数=3 / 今回処理=3
```

#### 4.1.3 ベクトル化する列を指定する

```bash
# --text-col で列を指定すると、question+answer の結合より優先される（question / answer の列は必須のまま）
python qa_qdrant/register_to_qdrant.py \
  --input-file qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv \
  --collection document_qa_question_only \
  --recreate \
  --text-col question \
  --no-create-ui-csv

# 出力例（抜粋）:
# 📝 ベクトル化対象: 指定カラム 'question'
# 🔍 登録後検証: Qdrant側件数=4 / 今回処理=4
```

> 📌 `--text-col question` にすると「`question` だけ」のベクトルになる（2026-10-11 より前に `make_qa_register_qdrant.py` で登録したコレクションと同じ作り方。§5.4 の 2）。

#### 4.1.4 Python から呼ぶ（データ管理タブと同じ組み立て方）

```python
import pandas as pd
from qa_qdrant.register_to_qdrant import register_to_qdrant

# 同じ Q/A が 2 行ある CSV（重複は Embedding の前に 1 件へまとめる）
pd.DataFrame(
    [("返品はできますか？", "到着後 8 日以内なら可能です。"),
     ("送料はいくら？", "全国一律 500 円です。"),
     ("返品はできますか？", "到着後 8 日以内なら可能です。")],
    columns=["question", "answer"],
).to_csv("qa_output/qa_pairs_ec_sample_20261011_101500.csv", index=False)

# backend/app/core/data_jobs.py の Qdrant 登録ジョブと同じく、全引数をキーワードで渡す
ok = register_to_qdrant(
    input_file="qa_output/qa_pairs_ec_sample_20261011_101500.csv",
    collection_name="ec_sample",
    recreate=True,
    batch_size=100,
    text_col=None,               # question + answer
    domain=None,                 # payload の domain はコレクション名になる
    max_docs=None,
    provider="gemini",
    normalize_filename=True,     # source は qa_pairs_ec_sample.csv
    create_ui_csv=True,
    ui_output_dir="qa_output",
    embed_workers=2,
)
print(ok)

# もう一度、今度は追記（recreate=False）で登録しても件数は増えない（内容から決まる ID なので上書きになる）
ok2 = register_to_qdrant(input_file="qa_output/qa_pairs_ec_sample_20261011_101500.csv",
                         collection_name="ec_sample", create_ui_csv=False)

from qdrant_client_wrapper import create_qdrant_client
print(ok2, create_qdrant_client().get_collection("ec_sample").points_count)

# 実行結果:
# True
# True 2
# （ログに「🧹 重複テキスト 1 件を除外（3 → 2）」「ℹ️  既存のコレクション 'ec_sample' に追記します」が出る）
```

> ⚠️ 失敗しても例外は投げず `False` を返す（入力が無い・列が無い・Qdrant に繋がらない・登録中の例外・`KeyboardInterrupt`）。
> ベクトル生成に失敗したバッチは警告を出して**飛ばし、それでも `True`** を返す。`recreate=True` のときは
> 「登録後検証」の件数不一致が警告で出るので、ログで確かめる。

#### 4.1.5 起動時・入力の検査で止まるとき

```bash
# GOOGLE_API_KEY が無い（--provider gemini のとき）→ 終了コード 1
env -u GOOGLE_API_KEY python qa_qdrant/register_to_qdrant.py \
  --input-file qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv --collection document_qa
echo "exit=$?"
# ❌ GOOGLE_API_KEY環境変数が設定されていません。
# exit=1

# --text-col に無い列名 → 終了コード 1（Qdrant には何もしない）
python qa_qdrant/register_to_qdrant.py \
  --input-file qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv --collection document_qa --text-col content
echo "exit=$?"
# ❌ 指定されたカラム 'content' がCSVに存在しません。
# exit=1

# question / answer の列が無い（本文だけのチャンク CSV）→ 終了コード 1（--recreate でも既存のコレクションは消えない）
python qa_qdrant/register_to_qdrant.py \
  --input-file output_chunked/document_chunks.csv --collection document_qa --recreate
echo "exit=$?"
# ❌ 登録には 'question' と 'answer' の両方のカラムが必要です（無いカラム: question, answer）。
# Qdrant に保存するのはこの 2 列なので、本文だけの CSV を登録すると中身が空になります。
# 本文だけの CSV は、先に Q/A を作ってから登録してください（データ管理タブの「② Q/A 作成」か qa_qdrant/make_qa_register_qdrant.py）。
# 現在のカラム: ['chunk_id', 'text']
# exit=1
```

> ⚠️ **2026-12-25 まで、本文だけの CSV（`text` / `Combined_Text` 列・`--text-col`）も登録できた。** 保存するのは `question` / `answer` の列だけなので
> （`build_points_for_qdrant()`）、検索には当たるのに中身が空の資料になっていた。回帰は `tests/test_register_requires_qa_columns.py`。

### 4.2 ユーティリティ関数

#### `normalize_source_filename`

**概要**: ファイル名から日時サフィックス（例: `_20251230_232641`）を除去して正規化する。

```python
def normalize_source_filename(filename: str) -> str
```

| パラメータ | 型 | デフォルト | 説明 |
|------------|------|-----------|------|
| `filename` | str | - | 元のファイル名 |

| 項目 | 内容 |
|------|------|
| **Input** | `filename: str` |
| **Process** | 正規表現 `_\d{8}_\d{6}` にマッチする部分を空文字列に置換 |
| **Output** | `str`: 正規化されたファイル名 |

**戻り値例**:
```python
"qa_pairs_fineweb_edu_ja.csv"
```

```python
# 使用例
from qa_qdrant.register_to_qdrant import normalize_source_filename

normalized = normalize_source_filename(
    "qa_pairs_fineweb_edu_ja_20251230_123456.csv"
)
print(normalized)
# 出力: qa_pairs_fineweb_edu_ja.csv
```

---

#### `detect_text_column`

**概要**: `question` と `answer` の列があることを確かめ、ベクトル化する文を決める。`text_col` を指定したときも 2 列は必須。

```python
def detect_text_column(
    df: pd.DataFrame,
    text_col: Optional[str] = None,
) -> tuple[List[str], str]
```

| パラメータ | 型 | デフォルト | 説明 |
|------------|------|-----------|------|
| `df` | pd.DataFrame | - | 入力 DataFrame |
| `text_col` | Optional[str] | `None` | 明示指定するカラム名 |

| 項目 | 内容 |
|------|------|
| **Input** | `df: pd.DataFrame`, `text_col: Optional[str] = None` |
| **Process** | 1. `question` か `answer` の列が無ければ `ValueError`<br>2. `text_col` 指定 → 該当列を採用（無い列なら `ValueError`）<br>3. 指定なし → `question` と `answer` を改行で結合 |
| **Output** | `tuple[List[str], str]`: (テキストリスト, 検出方法の説明文) |

**ベクトル化する文の優先順位**:

| 優先度 | 条件 | 検出方法 |
|--------|------|---------|
| 1 | `--text-col` で指定 | 指定カラム |
| 2 | 指定なし | `question + "\n" + answer` |

**戻り値例**:
```python
(
    ["質問1\n回答1", "質問2\n回答2"],
    "'question' + 'answer' の結合",
)
```

```python
# 使用例
import pandas as pd
from qa_qdrant.register_to_qdrant import detect_text_column

df = pd.DataFrame({"question": ["Q1", "Q2"], "answer": ["A1", "A2"]})
texts, method = detect_text_column(df)
print(method)
# 出力: 'question' + 'answer' の結合
```

---

### 4.3 メイン処理関数

#### `register_to_qdrant`

**概要**: CSV を読み込み、Embedding を並列先読みしつつ Qdrant に登録するメイン処理。

```python
def register_to_qdrant(
    input_file: str,
    collection_name: str,
    recreate: bool = False,
    batch_size: int = 100,
    text_col: Optional[str] = None,
    domain: Optional[str] = None,
    max_docs: Optional[int] = None,
    provider: str = "gemini",
    normalize_filename: bool = True,
    create_ui_csv: bool = True,
    ui_output_dir: str = "qa_output",
    embed_workers: int = 2,
) -> bool
```

| パラメータ | 型 | デフォルト | 説明 |
|------------|------|-----------|------|
| `input_file` | str | - | 入力 CSV ファイルパス |
| `collection_name` | str | - | Qdrant コレクション名 |
| `recreate` | bool | `False` | 既存コレクションを削除して再作成 |
| `batch_size` | int | `100` | 1 バッチあたりの件数 |
| `text_col` | Optional[str] | `None` | ベクトル化対象カラム（None=`question` + `answer`） |
| `domain` | Optional[str] | `None` | ペイロードの `domain`（None=collection名） |
| `max_docs` | Optional[int] | `None` | 登録上限件数（None=全件） |
| `provider` | str | `"gemini"` | payload の `embedding_provider` / `embedding_model` に書く名前。**Embedding 自体は常に Gemini**（`embed_texts_for_qdrant()` は引数を見ない・§5.4 の 1） |
| `normalize_filename` | bool | `True` | ファイル名の日時サフィックス除去 |
| `create_ui_csv` | bool | `True` | `question`/`answer` 抜粋 CSV の出力。出力先（`ui_output_dir`/正規化したファイル名）が入力と同じファイルなら書かない |
| `ui_output_dir` | str | `"qa_output"` | UI 用 CSV の出力先 |
| `embed_workers` | int | `2` | Embedding 先読みの並列スレッド数 |

| 項目 | 内容 |
|------|------|
| **Input** | 上記パラメータ |
| **Process** | 1. 入力ファイル存在確認<br>2. `pd.read_csv()` 読み込み + `max_docs` 適用<br>3. `detect_text_column()` で必須の列を確かめ、テキストを決定（列が無ければ `False`）<br>4. 重複テキスト除去（df と texts を同期）<br>5. `create_qdrant_client()` と `create_or_recreate_collection_for_qdrant()`<br>6. `ThreadPoolExecutor` でバッチ Embedding を先読み（`lookahead = embed_workers + 1`）<br>7. `build_points_for_qdrant()` で `PointStruct` を構築<br>8. `embedding_provider` / `embedding_model` / `source` をペイロードへ追記<br>9. `upsert_points_to_qdrant()` でアップサート<br>10. `points_count` と処理件数を突合検証<br>11. UI 用 CSV 出力（`question`/`answer` がある場合のみ。**出力先が入力と同じファイルなら書かずに警告する**） |
| **Output** | `bool`: 成功 `True` / 失敗・中断 `False` |

**ペイロード構造**:

| フィールド | 説明 |
|-----------|------|
| `source` | 正規化されたファイル名 |
| `domain` | `--domain` 指定値、未指定時はコレクション名 |
| `embedding_provider` | 引数 `provider` の値（`"gemini"`。`"openai"` を渡すとそのまま書く） |
| `embedding_model` | `provider="gemini"` なら `gemini-embedding-001`（**コードに直書き**。grace_v2 は `ModelConfig.EMBEDDING_MODEL` を参照する）。`"openai"` なら `text-embedding-3-small` と書くが**実際のベクトルは Gemini**（§5.4 の 1） |
| `question` / `answer` / `created_at` / `schema` / `chunk_id` / `topic` / `doc_id` | `build_points_for_qdrant()` が付ける（列が無いものは空文字、または省略。[`qa_qdrant_data_flow.md`](qa_qdrant_data_flow.md) §2） |
| (その他) | `build_points_for_qdrant()` が CSV カラムから付与 |

```python
# 使用例
from qa_qdrant.register_to_qdrant import register_to_qdrant

success = register_to_qdrant(
    input_file="qa_output/pipeline/qa_pairs_document_chunks_20261011_101500.csv",
    collection_name="document_qa",
    recreate=True,
    batch_size=100,
    provider="gemini",
    embed_workers=2,
)
print("成功" if success else "失敗")
```

---

#### `main`

**概要**: `argparse` で CLI 引数を解析し、APIキー確認後に `register_to_qdrant()` を呼び出すエントリーポイント。

```python
def main() -> None
```

| 項目 | 内容 |
|------|------|
| **Input** | CLI 引数（`sys.argv` 経由） |
| **Process** | 1. `argparse` で必須/Qdrant/ベクトル化/データ処理/出力 5 グループの引数を解析<br>2. `provider` に応じて `GOOGLE_API_KEY` または `OPENAI_API_KEY` の存在を確認<br>3. `register_to_qdrant()` を呼び出し<br>4. 結果に応じて `sys.exit(0 or 1)` |
| **Output** | `None`（終了コードで結果を返す） |

**CLI 引数（抜粋）**:

| グループ | 引数 | 既定値 | 説明 |
|---------|------|--------|------|
| 必須 | `--input-file` | - | 入力 CSV パス |
| 必須 | `--collection` | - | コレクション名 |
| Qdrant | `--recreate` | False | 再作成 |
| Qdrant | `--batch-size` | 100 | バッチ件数 |
| Qdrant | `--embed-workers` | 2 | 並列スレッド数 |
| ベクトル化 | `--text-col` | None | 対象カラム明示 |
| ベクトル化 | `--provider` | `gemini` | `gemini` / `openai` |
| データ処理 | `--domain` | None | ペイロード `domain` |
| データ処理 | `--max-docs` | None | 最大件数 |
| 出力 | `--normalize-filename` / `--no-normalize-filename` | True | ファイル名正規化 |
| 出力 | `--create-ui-csv` / `--no-create-ui-csv` | True | UI 用 CSV 生成 |
| 出力 | `--ui-output-dir` | `qa_output` | UI 用 CSV 出力先 |

**終了コード**:

| コード | 説明 |
|--------|------|
| `0` | 正常終了 |
| `1` | エラー終了（APIキー未設定 / 登録失敗 / 中断） |

---

## 5. 設定・定数

### 5.1 ログ設定

```python
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s [%(name)s] %(message)s'
)
```

| キー | 値 | 説明 |
|-----|-----|------|
| `level` | `INFO` | 進捗ログを標準出力に流す |
| `format` | `[%(asctime)s] %(levelname)s [%(name)s] %(message)s` | タイムスタンプ・ロガー名付き。**`celery_config.py` と同じ書式**にしてある（`basicConfig()` は先に呼ばれた 1 つだけが効くため、Web の登録ジョブと Q/A 生成ジョブでログの見た目が変わらないように） |

> v2.1 までこの表は grace_v2 と同じ `%(asctime)s - %(levelname)s - %(message)s` と書いていたが、本リポジトリの実装は上の書式（2026-10-11 に実装と出力で確認）。

### 5.2 Embedding プロバイダー対応モデル

| `provider` | モデル名 | 次元数 | 必須環境変数 |
|-----------|---------|--------|--------------|
| `gemini`（既定） | `gemini-embedding-001` | 3072 | `GOOGLE_API_KEY` |
| `openai` | payload には `text-embedding-3-small` と書くが、**実際は Gemini `gemini-embedding-001` の 3072 次元** | 3072 | `OPENAI_API_KEY`（起動時に確かめるだけで使わない） |

> v2.1 までこの表は `openai` を「`text-embedding-3-small`・1536 次元」としていたが、実装は `provider` を Embedding に渡していない。
> 2026-10-11 に `--provider openai` で登録したポイントを読み、ベクトルが 3072 次元で payload だけ `text-embedding-3-small` であることを確かめた（§5.4 の 1）。

### 5.3 並列パイプライン定数

| 名前 | 値 | 説明 |
|------|-----|------|
| `lookahead` | `max(1, embed_workers) + 1` | バッチ先読みの最大段数 |

### 5.4 既知の問題（2026-10-11 実測）

| # | 問題 | 実測・根拠 | 影響 |
|---|------|-----------|------|
| 1 | **`--provider openai` が効かず、payload に誤ったモデル名を書く** | `register_to_qdrant()` は `provider` を `embed_texts_for_qdrant()` へ渡さず、同関数は常に Gemini で Embedding する（`services/qdrant_service.py`）。`--provider openai` で登録したポイントは**ベクトル 3072 次元・payload `embedding_model="text-embedding-3-small"`** だった。データ管理タブ（`RegisterRequest.provider` は自由な文字列）からも同じことが起きる | payload を信じると Embedding モデルを取り違える。CLAUDE.md §3 の方針（Embedding は Gemini だけ）に合わせ、`make_qa_register_qdrant.py` と同じく `choices=["gemini"]` にするのが筋（未対応） |
| 2 | ~~`make_qa_register_qdrant.py` とベクトル化の対象が違う~~ → **解決（2026-10-11）** | 本モジュール（とデータ管理タブ）は `question` + `"\n"` + `answer`、`make_qa_register_qdrant.py::run_registration()` は `question` だけだった。`run_registration()` も `detect_text_column()` を呼ぶようにした（回帰は `tests/test_make_qa_register_qdrant_embedding_text.py`）。旧 `embedding_fix_note.txt`（2026-10-13 に削除。git 履歴に残る） は `question` だけに寄せたときのコード片（計測の記録は無い） | それより前に `make_qa_register_qdrant.py` で登録したコレクションは `question` だけのベクトルのまま。そろえるなら登録し直し、`python scripts/measure_rag_threshold.py --vertical each` で RAG のしきい値（`reasoning_min_rag_score` / `rag_sufficient_score`）を測り直す |
| 3 | ~~`services/config_service` が**カレントディレクトリの** `config.yml` を読む~~ | リポジトリ直下以外から実行すると `設定ファイルが見つかりません: config.yml` と出ていた（登録は進む） | **2026-10-11 に解消**（`services/config_service.py` を削除） |

> 1 はコードを直していない。2 は 2026-10-11 に `make_qa_register_qdrant.py` 側を本モジュールへそろえた。


---

## 6. エクスポート

本モジュールは `__all__` を定義していません。公開されている主な要素は次のとおりです。

```python
# 関数
normalize_source_filename
detect_text_column
register_to_qdrant
main
```

---

## 7. 変更履歴

| バージョン | 日付 | 変更内容 |
|---|---|---|
| 1.0 | 2025-01-29 | 初版作成（`register_csv_to_qdrant.py` と `register_qdrant.py` を統合） |
| 2.0 | 2026-06-17 | 実装に合わせて全面改訂。`embed_workers`（並列 Embedding 先読みパイプライン）、重複テキスト除去、登録後件数突合検証、`--embed-workers` CLI 引数を追記。フォーマット仕様 v1.5 準拠（黒背景 Mermaid・必須セクション順）に再構成。 |
| 2.1 | 2026-09-24 | 使用例を IPO 詳細の冒頭（`### 4.1 使用例`）へ移し、末尾の「## 6. 使用例」章を削除（基本フォーマット `a_class_method_md_format.md` v1.6〜 §6.1 に準拠。2026-09-24）。IPO の小節を 4.2 以降へ繰り下げ、後続の章番号を 1 つ繰り上げた。文書内の `§4.x` 参照も追随 |
| 2.2 | 2026-10-11 | `qa_qdrant/docs/` の構成整理（姉妹リポジトリ grace_v2 と同じ整理）に合わせて改訂。§4.1 の使用例を処理パターン（基本・件数を絞る・列の指定・データ管理タブと同じ組み立て方・検査で止まるとき）ごとの 5 本に書き直し、Embedding のスタブと実 Qdrant で実行して確かめた。`python register_to_qdrant.py`（リポジトリ直下からは動かないパス）を `qa_qdrant/register_to_qdrant.py` に直し、動かない「OpenAI Embedding を使用」の例を外した。`--provider openai` が Embedding に効かず payload だけ `text-embedding-3-small` になること・`make_qa_register_qdrant.py` とベクトル化の対象が違うことを実測して §5.4 に記録し、§4.3 の `provider`・payload の表と §5.2 を是正（v2.1 までは `openai` を 1536 次元と書いていた）。§5.1 のログ書式を実装（`celery_config.py` と同じ書式）に是正。§4.2・§4.3 の使用例に import を足して単独で動くようにした |
| 2.3 | 2026-10-11 | §5.4 の 3（`services/config_service` がカレントの `config.yml` を読む）を、同モジュールの削除で解消したのに合わせて更新 |
| 2.4 | 2026-10-11 | §5.4 の 2（`make_qa_register_qdrant.py` とベクトル化の対象が違う）を解決済みにし、§4.1 の注記を直した |
| 2.5 | 2026-10-13 | docs/archive/ を削除したのに追随（旧文書への参照を「2026-10-13 に削除。git 履歴に残る」へ） |
| 2.6 | 2026-11-07 | `register_to_qdrant()` の UI 用 CSV が、入力の CSV そのものを上書きしないようにした。入力が `ui_output_dir`（既定 `qa_output/`）にあると出力先が入力と同じになり、`question`/`answer` 以外の列（`topic`・`rule_id` 等）を消した CSV で元データを上書きしていた（実測: `qa_output/saas_docs.csv`）。`tests/test_register_ui_csv_keeps_input.py` |
| 2.7 | 2026-12-25 | `question` と `answer` の列が無い CSV を、登録前にエラーで止めるようにした（以前は `text` / `Combined_Text` 列や `--text-col` だけの CSV も受け付け、質問も回答も空の資料を登録していた。grace_v2 と同じ修正）。§4.1.2 を Q/A CSV の例に差し替え、§4.1.5 に止まる例を追加 |

---

## 付録: 依存関係図

```mermaid
flowchart LR
    REGISTER["register_to_qdrant.py"]

    subgraph STDLIB["標準ライブラリ"]
        SYS["sys"]
        OS["os"]
        ARGPARSE["argparse"]
        LOGGING["logging"]
        RE["re"]
        CF["concurrent.futures"]
    end

    subgraph EXTERNAL["外部ライブラリ"]
        PANDAS["pandas"]
    end

    subgraph INTERNAL["内部モジュール"]
        QSVC["services.qdrant_service"]
        WRAPPER["qdrant_client_wrapper"]
    end

    subgraph QSVC_FUNCS["qdrant_service の関数"]
        EMBED["embed_texts_for_qdrant"]
        BUILD["build_points_for_qdrant"]
        UPSERT["upsert_points_to_qdrant"]
        CREATEC["create_or_recreate_collection_for_qdrant"]
    end

    subgraph WRAPPER_FUNCS["qdrant_client_wrapper の関数"]
        CLIENTF["create_qdrant_client"]
    end

    REGISTER --> SYS
    REGISTER --> OS
    REGISTER --> ARGPARSE
    REGISTER --> LOGGING
    REGISTER --> RE
    REGISTER --> CF
    REGISTER --> PANDAS
    REGISTER --> QSVC
    REGISTER --> WRAPPER
    QSVC --> EMBED
    QSVC --> BUILD
    QSVC --> UPSERT
    QSVC --> CREATEC
    WRAPPER --> CLIENTF

classDef default fill:#000,stroke:#fff,color:#fff
classDef subgraphStyle fill:#1a1a1a,stroke:#fff,color:#fff
class REGISTER,SYS,OS,ARGPARSE,LOGGING,RE,CF,PANDAS,QSVC,WRAPPER,EMBED,BUILD,UPSERT,CREATEC,CLIENTF default
style STDLIB fill:#1a1a1a,stroke:#fff,color:#fff
style EXTERNAL fill:#1a1a1a,stroke:#fff,color:#fff
style INTERNAL fill:#1a1a1a,stroke:#fff,color:#fff
style QSVC_FUNCS fill:#1a1a1a,stroke:#fff,color:#fff
style WRAPPER_FUNCS fill:#1a1a1a,stroke:#fff,color:#fff
```
