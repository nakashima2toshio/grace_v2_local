# tests/ — テストスイート索引

**Version 2.11** | 最終更新: 2026-12-29

---

## 目次

- [概要](#概要)
- [1. 実行方法](#1-実行方法)
- [2. 構成と件数（実測 2026-09-10）](#2-構成と件数実測-2026-09-10)
- [3. conftest](#3-conftest)
- [4. 既定でスキップされる 48 件](#4-既定でスキップされる-48-件)
  - [4.1 結合テスト（`integration/`・実 Qdrant / Redis）](#41-結合テストintegration実-qdrant--redis)
  - [4.2 E2E（`e2e/`・実 LLM・実データ・Mac 専用）](#42-e2ee2e実-llm実データmac-専用)
- [5. テストを追加するときの約束](#5-テストを追加するときの約束)
- [6. GRACE-Review 系テストの地図（18 ファイル・実測 2026-09-16）](#6-grace-review-系テストの地図18-ファイル実測-2026-09-16)
- [7. 変更履歴](#7-変更履歴)

---

## 概要

CI の `pytest (backend)` ゲートが実行する唯一のテストツリー。
`pyproject.toml` の `testpaths = ["tests"]` がこのディレクトリを指す。

> 本ファイルは、削除した `tests/README.md`（Gemini 時代の索引。プロバイダ・パス・
> 件数すべてが現状と食い違っていた）の置き換えである。**下表の件数は実行して数えた
> 実測値**（2026-09-10）で、記憶で書いていない。

### 結論

- 実行は `PYTHONPATH=. uv run pytest tests -q -rs`（§1）。実 Ollama・Qdrant は不要
- 既定でスキップされる 48 件の内訳（旧 Gemini 版のレガシーテスト 14 件、`integration/` の結合テスト 19 件、`e2e/` の E2E 7 件と、実キー・稼働中 Qdrant・稼働中 Ollama などを要する統合テスト）は §4
- **`integration/`（§4.1）は Qdrant / Redis が起動していれば走る。** クラウド VM では SessionStart hook が両方を起動する
- **`e2e/`（§4.2）は Mac で `GRACE_E2E=1` を付けたときだけ走る**（実 Ollama・実 Gemini Embedding・実データ）
- テストを足すときの約束は §5、GRACE-Review 系の地図は §6

### 対象モジュール

| # | モジュール | 関係 |
|---|---|---|
| 1 | `tests/` | テスト本体（§2 の構成と件数） |
| 2 | `tests/conftest.py` | 共通フィクスチャ（§3） |
| 3 | `pyproject.toml`（`testpaths`・`markers`） | CI の `pytest (backend)` ゲートが読むテストツリーの指定と `integration` マーカー |
| 4 | `tests/integration/` | 実 Qdrant / Redis の結合テスト（§4.1） |
| 5 | `.claude/hooks/session-start.sh` | クラウド VM でテスト依存を入れ、Qdrant / Redis を起動する |
| 6 | `tests/e2e/` / `requirements-e2e.txt` | E2E（§4.2）とその追加依存 |

---

## 1. 実行方法

```bash
# 全件（CI と同じコマンド）
PYTHONPATH=. uv run pytest tests -q -rs

# ディレクトリ単位
uv run pytest tests/grace -v
uv run pytest tests/services -v

# 単一ファイル / 単一テスト
uv run pytest tests/test_data_jobs.py -v
uv run pytest tests/test_model_info_api.py::TestModelEndpoint -v
```

> `pyproject.toml` に `pythonpath` 指定は無い。CI は `PYTHONPATH=.` を env で与えている。
> `python tests/x.py` を直接叩くと `ModuleNotFoundError: No module named 'backend'`
> になる → `uv run python -m tests.x` を使う。

### ⚠️ ローカルで通っても CI が通るとは限らない

開発用 venv は `uv sync --extra dev` で `pyproject.toml` の全依存が入るが、
CI の pytest ジョブは `.github/workflows/ci.yml` に**明示列挙したリストだけ**を入れる。
テストが新しい import を持ち込んだときは、そのリストだけの venv を作って実際に走らせる。

```bash
python3 -m venv /tmp/civenv
# ci.yml の pip install 行をそのままコピーして実行
PYTHONPATH=. /tmp/civenv/bin/pytest tests -q -rs
```

実例 2026-09-10: `spacy` は `pyproject.toml` にはあったが ci.yml のリストに無く、
移設した `qa_generation/test_keyword_extraction.py` が collection error になった。

### カバレッジレポート（`pytest-cov`）

旧 `docs/pytest_coverage.md` を統合した（2026-10-13）。`pytest-cov` は `pyproject.toml` の dev 依存にある（CI のリストには無いので開発用 venv で使う）。

```bash
uv run pytest --cov=. --cov-report=html tests   # → htmlcov/index.html をブラウザで開く（リポジトリには含めない）
```

| 画面 | 見るもの | 使い方 |
|---|---|---|
| Files（既定） | ファイルごとの Statements / Missing / Excluded（`# pragma: no cover`）/ Coverage | 率の低いファイルを探す。ファイル名を開くと未実行の行が赤くなる |
| Functions | 関数・メソッドごとの率 | ファイル全体は高くても、エラーハンドリング用の関数が丸ごと動いていない、を見つける |
| Classes | クラスごとの合算 | 複雑なのにテストが少ないサービス（`services/` 等）を見つける |

詳細ページの色: 緑 = 実行された / 赤 = 一度も実行されていない / 黄・橙 = 条件分岐の片側だけ通った / 灰 = 計測対象外。
赤い行を通すテストを `tests/` に足す。

---

## 2. 構成と件数（実測 2026-09-10）

| ディレクトリ | ファイル | テスト | 内容 |
|---|---:|---:|---|
| `tests/`（直下） | 87 | 1389 | イベント駆動コア・HITL ブリッジ・FastAPI・判定ゲート・データ準備ジョブ・回帰テスト |
| `grace/` | 18 | 263 | GRACE 自律エージェント（planner / executor / confidence / replan / intervention / memory / tools / schemas / config） |
| `services/` | 10 | 59 | サービス層（cache / config / dataset / file / json / log / qa / token / agent / qdrant） |
| `legacy/` | 4 | 56 | 旧構成向けレガシーテスト（`conftest.py` が `temp_dir` 等を提供） |
| `qa_generation/` | 7 | 31 | Q/A 生成パイプライン（semantic / evaluation / structure / keyword / 逐次永続化） |
| `helpers/` | 2 | 23 | プロバイダ抽象化（`helper/helper_llm.py` / `helper/helper_embedding.py`） |
| `chunking/` | 1 | 5 | チャンキング（最大トークン強制分割） |
| `agents/` | 1 | 1 | エージェントの実 API 結合テスト（既定でスキップ・後述） |
| **合計** | **130** | **1807 passed, 22 skipped** | |

`tests` は `__init__.py` を持つパッケージで、各サブディレクトリも同様。

---

## 3. conftest

| ファイル | 提供するもの |
|---|---|
| `tests/conftest.py` | `pipeline_stub` / `review_stub` / `review_hitl_stub`。`run_support_agent_core` と `review_agent` の外部依存（planner / executor / verifier / tools / LLM 判定器）をスタブへ差し替え、実 API キー・Qdrant・実 LLM なしで配線を検証できるようにする |
| `tests/grace/conftest.py` | `sample_plan` / `mock_qdrant_client` ほか。**`LLM_PROVIDER` は設定しない**（`os.environ` はプロセス全体で共有され、`config.py` も `helper/helper_llm.py` も import 時に読むため、他のテストの既定プロバイダまで変えてしまう）。`EMBEDDING_PROVIDER=gemini` / `GOOGLE_API_KEY` は Embedding 用途で正しい |
| `tests/legacy/conftest.py` | `temp_dir` / `qa_output_dir` / `sample_qa_df` / `sample_text_df` |

---

## 4. 既定でスキップされる 33 件

CI（Qdrant / Redis も Ollama も無い）での実測（2026-10-10・Qdrant / Redis の無い VM）: `2151 passed, 33 skipped`。
2026-10-10 に Legacy ReAct のテスト（`legacy/test_agent_service_legacy.py` 14 件・`agents/test_agent_service_paris_income.py` 1 件。いずれも skip）を削除して 48 → 33 件になった。

| 件数 | 対象 | ゲート |
|---:|---|---|
| 2 | `grace/test_executor_integration.py` | `RUN_AGENT_INTEGRATION=1` ＋ 稼働中 Ollama ＋ 稼働中 Qdrant ＋ 実 `GOOGLE_API_KEY`（Embedding） |
| 2 | `grace/test_planner_integration.py` | `RUN_AGENT_INTEGRATION=1` ＋ 稼働中 Ollama（LLM が代替値へ倒れたら fail する） |
| 7 | `e2e/test_support_e2e.py`（4。範囲外の質問 1 件を含む）/ `e2e/test_review_e2e.py`（3） | `GRACE_E2E=1` ＋ `GOOGLE_API_KEY` ＋ 稼働中 Ollama（モデル pull 済み）＋ Qdrant に実データ（§4.2） |
| 19 | `integration/test_*_live.py`（4 ファイル。`test_measure_rag_threshold_live.py` を 2026-10-05 に追加） | 稼働中 Qdrant / Redis（§4.1）。`GRACE_SKIP_INTEGRATION=1` で強制 skip |
| 1 | `test_collection.py` | 稼働中 Qdrant（localhost:6333）**かつ登録済みコレクションがある**こと（2026-10-03 に追加。空の Qdrant では 0 件の assert で fail していた） |
| 1 | `test_helper_llm_step1.py` | `RUN_GEMINI_LLM_LIVE=1` ＋ 実 Gemini API キー（後方互換の `GeminiClient` を実 LLM API で呼ぶ。キーだけで走らせると、Embedding 用のキーを持つ全員が pytest のたびに課金されるため） |
| 1 | `test_config_file_and_memory.py` | `logs/` が存在する環境のみ（gitignore 対象） |

> 📝 **解消済みの負債**: `tests/grace/test_executor_integration.py` と
> `tests/grace/test_planner_integration.py` のスキップ理由は、かつて
> `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY` を名指ししていた（移植前の名残）。現在は
> `RUN_AGENT_INTEGRATION=1` と Ollama の接続（executor は加えて Qdrant と Embedding 用の
> `GOOGLE_API_KEY`）を条件にしている。

### 4.1 結合テスト（`integration/`・実 Qdrant / Redis）

`tests/integration/` は**スタブを使わず**、`docker-compose/docker-compose.yml` の
Qdrant（:6333）と Redis（:6379）に実際に接続する。API キーも Ollama も使わない
（Embedding は固定ベクトル、LLM は固定応答の生成器へ差し替える）。grace_v2 と同じテストである。

```bash
# Mac: Docker Desktop で起動してから
docker compose -f docker-compose/docker-compose.yml up -d
PYTHONPATH=. uv run pytest tests/integration -q -rs

# クラウド VM（Claude Code on the web）: .claude/hooks/session-start.sh が
# テスト依存（.venv）と Qdrant / Redis を用意済み
PYTHONPATH=. .venv/bin/python -m pytest tests/integration -q -rs
```

| 状況 | 挙動 |
|---|---|
| Qdrant / Redis が起動している | 走る（19 件・約 5 秒） |
| 起動していない（CI・Docker を止めた Mac） | **skip**（理由に起動コマンドを出す） |
| `GRACE_SKIP_INTEGRATION=1` | 起動していても skip |
| `-m "not integration"` | 収集から外す（`deselected`） |

> ⚠️ **共用 Qdrant（grace_v2 と同じもの）を壊さない。** 作るコレクションは
> `grace_it_<乱数>` だけで、テストごとに削除する。Redis は **db 15** を使い
> （Celery の既定は db 0）、Celery アプリのキャッシュ済み接続を捨てて
> **db 15 を向いたことを assert してから**投入する。

| テスト | 見ていること |
|---|---|
| `test_qdrant_live.py`（12 件） | コレクション作成（sparse・`domain` 索引・recreate）、`stable_point_id` による再登録の冪等性、`search_collection` の経路選択（dense / sparse 未設定なら hybrid を投げない / hybrid で sparse が順位を変える / 無いコレクションは `[]`）、一覧と閲覧 |
| `test_register_to_qdrant_live.py`（4 件） | `register_to_qdrant` の CSV → Qdrant 登録（重複行は Embedding 前に落とす・Embedding メタデータ・再登録の冪等性・先読みパイプライン） |
| `test_celery_redis_live.py`（2 件） | テスト内で本物の Celery ワーカー（solo）を立て、投入 → Redis → タスク → Redis → `collect_results` を往復させる（本番の `rate_limit` はテスト中だけ外す。効いたままだと 3 タスクで約 10 秒） |

**実効性の確認（2026-10-03）**: `stable_point_id` を乱数にすると 2 件、`register_to_qdrant` の
重複除去を外すと 1 件が fail することを確かめた。

**実測（2026-10-03・クラウド VM・サービス起動中）**: `2086 passed, 28 skipped`
（結合 18 件が走り、空の Qdrant なので `test_collection.py` は skip。E2E 6 件も skip）。

### 4.2 E2E（`e2e/`・実 LLM・実データ・Mac 専用）

`tests/e2e/` は、**本物の Ollama・Gemini Embedding と Mac の Qdrant の実データ**で
`run_support_agent_core` / `run_review_agent_core` を丸ごと流す。grace_v2 と同じケース・同じ期待値で、
前提（LLM が Ollama）だけが違う。`GRACE_E2E=1` を付けたときだけ走る（CI は skip）。

```bash
ollama serve                                  # 別ターミナル
uv pip install -r requirements-e2e.txt        # 初回（fastembed / ddgs）
GRACE_E2E=1 PYTHONPATH=. uv run --no-sync pytest tests/e2e -m e2e -rs   # 結果は logs/e2e/*.json
GRACE_E2E=1 GRACE_E2E_REPEAT=3 PYTHONPATH=. uv run --no-sync pytest tests/e2e -m e2e -rs   # 揺れを測る（約 3 倍の時間）
```

| ケース | 入力（画面の例文ボタンから読む） | 期待 |
|---|---|---|
| Support / gov | 住民票の写しの取り方は？ | `answer`・社内ナレッジの出典あり・根拠検証で判定できた主張 > 0・回答に「300円」 |
| Support / saas | サービスが落ちています | エスカレーション語で強制エスカレ → `escalate_to_human`。Web の出典が混ざらない・回答に「status.example.jp」 |
| Support / ec | 返品したい | アクションあり・社内ナレッジの出典あり・判定とアクションが一致・本人確認を通る・回答に「14日」 |
| Support / gov（範囲外） | 明日の東京の天気を教えてください（**画面に無い**） | `escalate`（社内ナレッジに無い答えをでっち上げない） |
| Review / 化粧品LP案 | NG 例 | 指摘 ≥ 1・high ≥ 1（記録のみ: `keihyo-03` / `keihyo-04` / `yakki-02` / `yakki-04`） |
| Review / 表記漏れLP案 | NG 例 | `tokusho-01`（送料の欠落）が出る（記録のみ: `policy-01`） |
| Review / 適正LP案 | OK 例 | **指摘 0 件** |

- Web 検索は既定で使わない（`GRACE_E2E_USE_WEB=1` で使う）。Support の各テストは、このとき **Web を検索していない（`used_web=False`）・Web の出典が無い**ことも確かめる（2026-10-04 までは `use_web=False` が ⑤ しか止めず、grace_v2 の E2E で saas に無関係な URL が 9 件並んだ。executor の全経路で止めるよう直した。`test_web_search_toggle.py` / `test_uncited_web_citations.py`）。
- 文面は `QueryForm.tsx` / `ReviewForm.tsx` から読む（`cases.py`）。期待値とのずれは `test_e2e_cases.py`（CI で走る）が検出する。
- **回答の事実チェック**（`cases.SUPPORT_FACTS`）: 判定と出典だけだと、出典を付けたまま中身の薄い回答を見逃す。社内ナレッジにある具体値が回答に入っているかを見る（全角/半角・空白・桁区切りは無視）。値は grace_v2（Mac）の実測 2 回で 2 回とも入っていたもの。本リポジトリ（Ollama）でも 2026-10-05 以降の実測で通っている（下の実測の行）。
- **範囲外の質問**（`cases.OUT_OF_SCOPE`）: 答えが無い質問でエスカレするか（でっち上げない）を 1 件見る。
- **記録だけの期待値**（`cases.REVIEW_WATCH`）: LLM の判定に依る指摘は fail にせず、レポートの `missing_expected` に残す。
- **揺れの計測**（`GRACE_E2E_REPEAT=N`）: 各ケースを N 回流し、レポートの `summary` にケースごとの合格率・指摘の出現率・欠落率・平均所要時間・失敗理由を出す。レポートの形は `{"repeat": N, "summary": {...}, "records": [...]}`。ローカル LLM は 1 周 16 分かかるので、N=3 で約 50 分。
- 事前確認（`conftest._preflight`：モデルが pull 済みか・Embedding の次元）は `test_e2e_preflight.py`（CI で走る・5 件）が Ollama と Embedding をスタブにして確かめる。2026-10-04 に Mac で初めて流したとき、grace_v2 から持ち込んだ `ModelConfig.EMBEDDING_DIMS`（本リポジトリでは `GeminiConfig.EMBEDDING_DIMS`）で AttributeError になり、「キーが無効か、ネットワークで拒否」と表示されて 6 件すべてが ERROR になった。事前確認は Mac でしか動かないので、CI で見張る。
- **初回の実測（2026-10-04・Mac・`gemma4:26b-a4b-it-qat`・実データ各 10 点前後）**: `6 passed`（969 秒＝16 分）。
  grace_v2（Anthropic・80 秒）の約 12 倍。レポートの `model` / `light_model` には実際に使ったモデル名を残す
  （以前は `(config llm.model)` としか残らなかった。`GRACE_E2E_MODEL` で替えたときに比べられるように）。
- **2026-10-05 の実測（Mac）**: 7 件（範囲外の質問を追加）すべて passed（718 秒）。事実チェック（`SUPPORT_FACTS`）も Ollama で通った。
- **2026-10-07 の揺れの計測（Mac・`GRACE_E2E_REPEAT=3`）**: 7 ケース × 3 回 = 21 件すべて passed（2841 秒＝47 分）。Review は 3 例文とも指摘されたルールの組が 3 回とも同じ（`rule_id_rate` がすべて 1.0）で、records を突き合わせると指摘文まで完全に同じだった。Support は判定・出典・アクションが 3 回同じで、回答の文面と含まれる項目は毎回変わった。詳細は `docs/examples/GRACE-Review_例文3件.txt` / `GRACE-Support_例文4件.txt` の「揺れの計測」。
- **クラウド VM では走らない**（Ollama が無い）。実データの持ち運び（スナップショット）は grace_v2 の
  `scripts/qdrant_snapshot.py` が担う（Qdrant は共用なので、本リポジトリには置かない）。

> ⚠️ **LLM が失敗してもパイプラインは例外を出さず、安全側の結果を返す**（Support はエスカレ、
> Review は全ルールを「自動判定に失敗したため要確認」で残す）。素朴な期待値だと Ollama が落ちていても
> 合格してしまう（grace_v2 でダミーキーにより実測: 6 件中 4 件）。対策は 2 段:
>
> 1. `e2e_ready` が最初に Ollama の `/v1/models` に**使うモデルが pull 済みか**と、Gemini Embedding を確かめる。
>    駄目なら全件 ERROR（実測: 偽 Ollama でモデル無し → 「`ollama pull gemma4:26b-a4b-it-qat`」と出る）
> 2. `api_errors` が実行中の LLM / Embedding エラーのログを拾い、各テストは 1 件でもあれば fail
>    （実測: 1 を外し、チャットが 500 を返す偽 Ollama で 6 failed）

---

## 5. テストを追加するときの約束

- **判定ロジックは純関数へ出す。** フロントは `frontend/src/state/`（CLAUDE.md §6）、
  バックエンドは `backend/app/core/gates.py` / `review_gates.py` に判定を置き、
  テストはそこを直接叩く。
- **回帰修正には、修正前のコードで fail するテストを付ける。** fail しないテストは
  回帰を捕まえていない（CLAUDE.md 冒頭「作業原則」）。
- **モデル名を literal で書かない。** 既定モデルは
  `config.py::get_default_ollama_model()` の 1 箇所で管理する。テストに固定値を書くと
  真実の源が 2 つになり、既定を変えるたびに的外れに落ちる。
- **環境の有無で結果が変わるテストを書かない。** 「CI には Ollama も API キーも無いから
  緑」というテストは、開発者の手元でだけ落ちる。外部に触れるものは必ずスタブするか、
  §4 のように明示的なゲートを付ける。

---

## 6. GRACE-Review 系テストの地図（18 ファイル・実測 2026-09-16）

**`tests` 直下の約 1/5 が Review 系**である。共用部品
（`GroundednessVerifier` / `InterventionBridge` / `support_actions.py` / `core/jobs.py` /
`gates.py::_match_keyword` / `judge_model`）を触ったら必ず流すこと。

| テスト | 件数 | 対象 |
|---|---:|---|
| `test_review_agent_core.py` | 57 | パイプライン S1・①〜⑦ の配線と KPI カウンタ（① Segment の `split_segments` もここ） |
| `test_review_gates.py` | 36 | しきい値による status 判定・救済・severity 調整・強制 high |
| `test_rulesets.py` | 24 | `RuleSet` / `RuleItem` の整合（`always_check` と `keywords` の排他ほか） |
| `test_review_api.py` | 21 | submit / stream / confirm / result の応答、422 ガード |
| `test_review_policy_evidence.py` | 16 | `policy-01`（社内規程）の根拠検索の上書き・判定基準の文言 |
| `test_review_safety_claim.py` | 14 | `yakki-04`（安全性の保証表現） |
| `test_review_document_scope.py` | 13 | 文書全体スコープ（`always_check`）の扱い |
| `test_review_yakki_product_scope.py` | 12 | 薬機法ルールの主題限定 |
| `test_review_detect_criteria_in_prompt.py` / `test_review_evidence_threshold.py` / `test_review_evidence_top_ratio.py` / `test_review_rule_subject_scope.py` | 各 11 | ③ Detect のプロンプト、② Retrieve の根拠しきい値、ルール主題の限定 |
| `test_review_document_excerpt.py` | 10 | 文書全体スコープの指摘の抜粋 |
| `test_review_multi_item_rules.py` / `test_review_undecided_groundedness.py` | 各 9 | 複数項目ルール、判定できていない groundedness の扱い |
| `test_review_absence_excerpt.py` / `test_review_ground_sources.py` | 各 7 | 表記漏れ指摘の抜粋、④ Ground の出典 |
| `test_review_no_duplicate_findings.py` | 5 | 重複指摘の抑止 |
| `test_review_facts.py` | 15 | 文字列で決まる事実（`review_facts.py`）: 購入時の送料の有無、返品条件が規程より不利でないか |
| `test_review_detect_failure_status.py` | 3 | ③ Detect 判定失敗時の安全側（`review_required`） |

**過検知の回帰テスト**を重視している（`tests/data/` の 3 サンプル）。

| サンプル | 期待 |
|---|---|
| `ec_ad_ng_sample.txt` | 意図的に違反を仕込んだ LP |
| `ec_ad_ok_sample.txt` | 適正表記の LP → **指摘 0 件**（過検知テスト） |
| `ec_ad_edge_sample.txt` | 否定文脈の「No.1」等 → **強制 high にしない**（誤検知抑止テスト） |

あわせて `test_jobs_generic.py`（18 件）が、**ジョブ基盤の汎用化で Support の既存挙動が
変わらないこと**を回帰として固定している。
`test_dry_run_skips_confirmation.py`（6 件）は Support / Review 共用の `_perform_action` について、dry-run（副作用なし）では
承認を求めないこと・副作用のあるバックエンドと属性の無いバックエンドは承認を経由することを固定している（⑥ / ⑦ Action に効く）。

> 📝 **設計時の想定と実装は一致していない。** 統合前の `review_agent_spec.md` §9 は
> `test_review_segment.py` を挙げていたが、**そのファイルは存在しない**（実測 2026-09-16）。
> ① Segment の検証は `test_review_agent_core.py`（`split_segments` を直接呼ぶ）にある。

> フロントは `vitest` で `reviewReducer` とハイライト分割ロジックを対象にする
> （`frontend/src/**/*.test.ts`。**`.test.tsx` は収集されない**）。

---

## 7. 変更履歴

| バージョン | 日付 | 変更内容 |
|---|---|---|
| 1.0 | 2026-09-10 | 初版（削除した `tests/README.md` の置き換え） |
| 1.1 | 2026-09-16 | 文書再編 Phase 2 に伴い、`review_flow.md` §9（テスト方針）を §8 として取り込み、**実測したファイル別件数**へ置き換えた（設計時に挙がっていた `test_review_segment.py` が存在しないことも明記） |
| 1.2 | 2026-09-24 | `a_cross_doc_md_format.md` v1.1（種別 B）に準拠（2026-09-24）。概要（結論・対象モジュール）を追加し、冒頭の説明文を概要へ移した。H2 が 7 個あるため目次も追加した。本文の章番号は変えていない |
| 1.3 | 2026-09-26 | §4 のゲートを実装に合わせた。`grace/test_planner_integration.py` / `test_executor_integration.py` は `RUN_AGENT_INTEGRATION=1` ＋ 稼働中 Ollama へ（2026-09-26 の是正）、`test_helper_llm_step1.py` は `RUN_GEMINI_LLM_LIVE=1` を追加（Embedding 用のキーだけで Gemini LLM API を呼んでいた） |
| 1.4 | 2026-10-03 | §3 に `test_review_facts.py`（15 件）を追加 |
| 1.5 | 2026-10-03 | §4.1 結合テスト（`integration/`・実 Qdrant / Redis・未起動なら skip）を追加し、§4 を 40 件に更新。`test_collection.py` は登録済みコレクションが無ければ skip する（クラウド VM の空の Qdrant で fail しないように） |
| 1.6 | 2026-10-03 | §4.2 E2E（`e2e/`・Mac 専用・画面の例文を実 Ollama・実データで流す）を追加し、§4 を 46 件に更新 |
| 1.7 | 2026-10-04 | `use_web=False` で executor が Web を検索していた不具合の修正（grace_v2 から移植）に合わせ、§4.2 の Support の E2E に「Web を検索していない・Web の出典が無い」確認を追記 |
| 1.8 | 2026-10-04 | §4.2 に `test_e2e_preflight.py`（CI で走る）を追記。E2E の事前確認が存在しない `ModelConfig.EMBEDDING_DIMS` を読み、Mac で 6 件すべてが ERROR になった不具合を修正（次元は `GeminiConfig.EMBEDDING_DIMS`。次元違いを「キーが無効」と表示しないよう判定も分けた） |
| 1.9 | 2026-10-04 | §4.2 に Mac での初回実測（6 passed・16 分）を記録。E2E レポートに実際のモデル名を残すようにした（`test_e2e_preflight.py` に 2 件追加） |
| 2.0 | 2026-10-04 | §4.2 E2E の網羅性（grace_v2 から移植）: 回答の事実チェック（`SUPPORT_FACTS`）・範囲外の質問（`OUT_OF_SCOPE`）・Review の記録だけの期待値（`REVIEW_WATCH`）・`GRACE_E2E_REPEAT` による揺れの計測。`test_e2e_cases.py` に CI で走るテストを追加 |
| 2.1 | 2026-10-05 | §4.2 に 7 件での実測（718 秒・全件 passed）を記録 |
| 2.2 | 2026-10-05 | 計測スクリプトの一本化（grace_v2 の `measure_rag_scores.py` を `scripts/measure_rag_threshold.py` に統合）にあわせ、結合テスト `test_measure_rag_threshold_live.py` を足して §4 を 48 件に更新 |
| 2.3 | 2026-10-07 | §4.2 に `GRACE_E2E_REPEAT=3` の実測（21 件 passed・47 分）を追記。事実チェックの「本リポジトリではまだ実測していない」を、2026-10-05 以降の実測で通っている事実に合わせて訂正 |
| 2.4 | 2026-10-07 | §4.2 の揺れの計測に、3 回分の records の突き合わせ結果（Review は指摘文まで同じ・Support は回答の文面と項目が変わる）を追記 |
| 2.5 | 2026-10-08 | §4 の「既知の負債」（統合テストのスキップ理由が `ANTHROPIC_API_KEY` を名指し）が実装と食い違っていたので、解消済みとして現在の条件（`RUN_AGENT_INTEGRATION=1`・Ollama・Qdrant・`GOOGLE_API_KEY`）を書き、パスも `backend/tests/grace/` へ直した |
| 2.6 | 2026-10-10 | Legacy ReAct 経路（`services/agent_service.py`・`agent_parallel_search.py`・`agent_cache.py`・`executor._execute_legacy_agent_step`・`run_legacy_agent` アクション）を 2026-10-10 に削除したのに追随 |
| 2.7 | 2026-10-10 | テストの所在を `backend/tests/` からリポジトリ直下の `tests/` へ移したのに追随（パス・コマンド・import の表記） |
| 2.8 | 2026-10-12 | backend/docs/tests.md から直下 docs/testing.md へ移した（backend/docs/ の廃止）。参照先の付け替え |
| 2.9 | 2026-10-13 | 旧 docs/pytest_coverage.md を §1「カバレッジレポート」へ統合 |
| 2.10 | 2026-10-14 | dry-run（副作用なし）では承認を求めない挙動（ActionBackend.has_side_effects）の説明を grace_v2 とそろえた |
| 2.11 | 2026-12-29 | `test_review_policy_evidence.py` を 16 件へ（購入時の送料と返品の返送料を比べない） |
