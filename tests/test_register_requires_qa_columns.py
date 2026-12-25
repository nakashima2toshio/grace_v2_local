# tests/test_register_requires_qa_columns.py
"""`register_to_qdrant` は、`question` と `answer` の列が無い CSV を登録前に止める。

## 背景（2026-12-25・grace_v2 で同じ問題を直したのに合わせる）

以前は `text` / `Combined_Text` 列や `--text-col` だけの CSV も受け付けていた。ところが Qdrant に保存するのは
`question` / `answer` の列だけなので（`services/qdrant_service.py::build_points_for_qdrant`）、本文でベクトルを
作っておきながら、質問も回答も空の資料が登録されていた。検索には当たるのに、回答に使える中身が無い。

止めるのは Qdrant に触る前でなければならない。`--recreate` では既存コレクションの削除が先に走るため、
後で気づいても元のデータは戻らない。

⚠️ Qdrant・Embedding には接続しない（触ったらテストが落ちるようにしてある）。
"""
from __future__ import annotations

import logging

import pandas as pd
import pytest

import qa_qdrant.register_to_qdrant as reg

BODY = ["返品は8日以内です。"]


@pytest.fixture()
def touched(monkeypatch):
    """Qdrant・Embedding を呼んだら名前を記録して止める。"""
    calls = []

    def _forbid(name):
        def _called(*_a, **_k):
            calls.append(name)
            raise RuntimeError(f"{name} を呼んだ")
        return _called

    for name in ("create_qdrant_client", "create_or_recreate_collection_for_qdrant",
                 "embed_texts_for_qdrant", "upsert_points_to_qdrant"):
        monkeypatch.setattr(reg, name, _forbid(name))
    return calls


@pytest.mark.parametrize("columns, text_col", [
    ({"text": BODY}, None),
    ({"Combined_Text": BODY}, None),
    ({"body": BODY}, "body"),
    ({"question": BODY}, "question"),
    ({"answer": BODY, "text": BODY}, None),
])
def test_missing_qa_columns_stop_before_qdrant(tmp_path, touched, caplog, columns, text_col):
    src = tmp_path / "chunks.csv"
    pd.DataFrame(columns).to_csv(src, index=False)

    with caplog.at_level(logging.ERROR):
        ok = reg.register_to_qdrant(
            input_file=str(src), collection_name="c", recreate=True, text_col=text_col,
            ui_output_dir=str(tmp_path / "ui"),
        )

    assert ok is False
    assert touched == [], "Qdrant か Embedding に触ってから止まった"
    assert "'question' と 'answer'" in caplog.text
    assert "Q/A" in caplog.text, "次に何をすればよいかを知らせる"


def test_text_col_still_chooses_what_to_embed():
    """`--text-col question` は、Q/A の CSV なら今までどおり使える。"""
    df = pd.DataFrame({"question": ["Q1"], "answer": ["A1"]})

    assert reg.detect_text_column(df)[0] == ["Q1\nA1"]
    assert reg.detect_text_column(df, "question")[0] == ["Q1"]
    with pytest.raises(ValueError, match="content"):
        reg.detect_text_column(df, "content")
