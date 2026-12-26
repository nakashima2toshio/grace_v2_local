// 原文を「非該当テキスト」と「指摘スパン」へ分割する純関数。
//
// 設計: backend/app/core/docs/core_process_flow.md §2.6。
// `ReviewFinding.start` / `.end` は**原文の文字オフセット**なので、原文をそのまま
// 切り出せばハイライトになる（バックエンドは分割時に正規化を一切していない）。
//
// ⚠️ `dangerouslySetInnerHTML` を使わずに済むよう、ここでは**データだけ**を作る。
// React 要素の組み立ては DocumentView 側で行う（XSS 回避）。
import type { ReviewFinding, Severity } from '../types';

export interface HighlightPiece {
  /** 原文の該当部分。 */
  text: string;
  /** ハイライト対象なら指摘 ID、通常テキストなら null。 */
  findingId: string | null;
  severity: Severity | null;
}

// 重なったときにどちらを優先するか（大きいほど優先）。
const SEVERITY_RANK: Record<Severity, number> = { high: 3, medium: 2, low: 1 };

/**
 * 指摘を start 昇順に整列し、重なりを解消する。
 *
 * 重なりは「同じ文言が複数のルールに触れる」ときに普通に起きる
 * （例: 「業界No.1」は景表法の優良誤認と、打消し表示の両方で拾われうる）。
 * その場合は severity の高い方を残す。同値なら先に来た方（先勝ち）。
 *
 * ただし `selectedId` の指摘は必ず残し、それと重なる方を外す。そうしないと、
 * 隠れた側の指摘カードを選んでも原文のどこが問題か分からない
 * （実測 2026-12-26:「化粧品LP案」24 回中 16 回で、場所の重なる指摘があった）。
 */
export function resolveOverlaps(
  findings: ReviewFinding[],
  selectedId: string | null = null,
): ReviewFinding[] {
  const spans = findings.filter((f) => f.end > f.start);
  const selected = spans.find((f) => f.finding_id === selectedId);
  const sorted = spans
    .filter(
      (f) =>
        !selected || f === selected || f.end <= selected.start || f.start >= selected.end,
    )
    .sort((a, b) => {
      if (a.start !== b.start) return a.start - b.start;
      // 同じ開始位置なら severity 高 → 長い方の順で先に置く
      const rank = SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity];
      if (rank !== 0) return rank;
      return b.end - a.end;
    });

  const kept: ReviewFinding[] = [];
  for (const finding of sorted) {
    const previous = kept[kept.length - 1];
    if (previous && finding.start < previous.end) {
      // 重なっている → severity が高い方だけを残す
      if (SEVERITY_RANK[finding.severity] > SEVERITY_RANK[previous.severity]) {
        kept[kept.length - 1] = finding;
      }
      continue;
    }
    kept.push(finding);
  }
  return kept;
}

/**
 * 原文を描画用の断片列へ分割する。
 *
 * オフセットが原文の範囲外を指していた場合は、その指摘を無視して
 * 本文を欠落させない（バックエンドの不整合で画面が壊れるのを防ぐ）。
 * 重なりの解消より先に外すので、範囲外の指摘が正しい指摘を隠すこともない。
 *
 * `selectedId` を渡すと、重なっていてもその指摘をハイライトする。
 */
export function buildHighlights(
  document: string,
  findings: ReviewFinding[],
  selectedId: string | null = null,
): HighlightPiece[] {
  const pieces: HighlightPiece[] = [];
  let cursor = 0;

  const located = findings.filter((f) => pointsIntoDocument(document, f));
  for (const finding of resolveOverlaps(located, selectedId)) {
    if (finding.start > cursor) {
      pieces.push({
        text: document.slice(cursor, finding.start),
        findingId: null,
        severity: null,
      });
    }
    pieces.push({
      text: document.slice(finding.start, finding.end),
      findingId: finding.finding_id,
      severity: finding.severity,
    });
    cursor = finding.end;
  }

  if (cursor < document.length) {
    pieces.push({ text: document.slice(cursor), findingId: null, severity: null });
  }
  return pieces;
}

/**
 * 原文の範囲を指している指摘か。
 *
 * 表記漏れ（文書全体で判定するルール）は「書いていないこと」への指摘なので、
 * 原文に該当箇所が無く start = end = 0 で届く。範囲外のオフセットも
 * `buildHighlights` がハイライトしないので、ここでも数えない。
 */
export function pointsIntoDocument(document: string, finding: ReviewFinding): boolean {
  return finding.start >= 0 && finding.end > finding.start && finding.end <= document.length;
}

/**
 * 原文ペインの見出し。
 *
 * 以前は指摘件数をそのまま「N 箇所を指摘」と出していたため、表記漏れを含むと
 * 「4 箇所を指摘」なのにハイライトは 1 箇所、という食い違いになっていた
 * （実測 2026-10-02「NG 例（表記漏れ・規程不一致）」）。
 * 原文に場所を持つ指摘の数と、持たない指摘の数を分けて示す。
 */
export function documentViewHeading(document: string, findings: ReviewFinding[]): string {
  const total = findings.length;
  if (total === 0) return '原文（指摘なし）';
  const located = findings.filter((f) => pointsIntoDocument(document, f)).length;
  if (located === total) return `原文（${total} 箇所を指摘）`;
  if (located === 0) return `原文（指摘 ${total} 件・原文に該当箇所なし）`;
  return `原文（指摘 ${total} 件のうち ${located} 件が原文の箇所）`;
}
