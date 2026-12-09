# tests/test_final_evaluation_recovery.py
"""最終回答の評価（`LLMSelfEvaluator.evaluate_final`）が、末尾の壊れた JSON から
2 つのスコアを拾うことを固定するテスト。

## 背景（grace_v2 の実測 2026-11-03〜11-06）

`logs/grace_run.log` に `Final answer evaluation failed: 1 validation error for
FinalEvaluationResult` が 7 回出ていた（成功は 153 回・約 4%）。応答はどれも
reason の後ろが `","}` で終わり、文字列が閉じないまま JSON が切れていた:

    Invalid JSON: EOF while parsing a string at line 1 column 220
    [input_value='{"self_eval_score":0.6,"...根拠がない。","}']

スコアは JSON の先頭に出ているのに、失敗すると「自己評価」と「網羅度」の 2 つが
その回の信頼度から丸ごと抜けていた。

ここで固定すること:
  1. 末尾が壊れていても、2 つのスコアが読めればそれを返す（reason は空）
  2. 範囲外のスコアは 0.0〜1.0 に丸める
  3. スコアが 1 つでも読めなければ、これまでどおり例外を出す
  4. 正しい JSON はこれまでどおり読む

⚠️ LLM には接続しない。
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from grace.confidence import LLMSelfEvaluator

# 実際のログに出た形（中略部分は補った）
BROKEN = (
    '{"self_eval_score":0.6,"coverage_score":0.5,'
    '"reason":"人事の記述は情報源に根拠がない。","}'
)


def _evaluate(text: str):
    ev = LLMSelfEvaluator.__new__(LLMSelfEvaluator)
    ev.model_name = "gemma4:26b-a4b-it-qat"
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=text)
    ev.client = client
    return ev.evaluate_final("質問", "回答", ["[社内] a.csv"])


def test_broken_tail_keeps_both_scores():
    result = _evaluate(BROKEN)
    assert result.self_eval_score == 0.6
    assert result.coverage_score == 0.5
    assert result.reason == ""


@pytest.mark.parametrize(
    ("self_eval", "coverage"),
    [("0.85", "0.4"), ("0.93", "1.0"), ("1", "0")],
)
def test_other_broken_answers_from_the_log(self_eval, coverage):
    text = (
        f'{{"self_eval_score":{self_eval},"coverage_score":{coverage},'
        '"reason":"肝心は未回答。","}'
    )
    result = _evaluate(text)
    assert result.self_eval_score == float(self_eval)
    assert result.coverage_score == float(coverage)


def test_out_of_range_scores_are_clamped():
    text = '{"self_eval_score":1.4,"coverage_score":-0.2,"reason":"x","}'
    result = _evaluate(text)
    assert result.self_eval_score == 1.0
    assert result.coverage_score == 0.0


@pytest.mark.parametrize(
    "text",
    [
        '{"self_eval_score":0.6,"reason":"網羅度が無い","}',
        '{"coverage_score":0.6,"reason":"確信度が無い","}',
        "評価できません",
    ],
)
def test_missing_score_still_fails(text):
    with pytest.raises(ValidationError):
        _evaluate(text)


def test_valid_json_is_read_as_before():
    text = '{"self_eval_score":0.7,"coverage_score":0.8,"reason":"十分"}'
    result = _evaluate(text)
    assert (result.self_eval_score, result.coverage_score, result.reason) == (0.7, 0.8, "十分")
