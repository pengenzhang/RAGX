from __future__ import annotations
import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    # 允许直接执行 scripts/run_rag_eval.py，同时仍能 import app 包。
    sys.path.insert(0, str(PROJECT_ROOT))

from app.models.schemas import QALogRecord  # noqa: E402
from app.services.dependencies import qa_service  # noqa: E402


@dataclass
class EvalCase:
    # 一条评测样本：包含问题、期望命中的页码、关键词，以及是否应该拒答。
    doc_id: str
    question: str
    expected_pages: list[int]
    expected_keywords: list[str]
    should_refuse: bool


def main() -> None:
    # 这个脚本不是只看最终答案，而是分层评测 retrieval、rerank、generation、refusal。
    parser = argparse.ArgumentParser(description="Run layered RAG evaluation against a labeled dataset.")
    parser.add_argument(
        "--dataset",
        default="eval/dataset.v1.jsonl",
        help="JSONL evaluation dataset path.",
    )
    parser.add_argument(
        "--save-details",
        default="",
        help="Optional path to save per-case results as JSON.",
    )
    args = parser.parse_args()

    dataset_path = Path(args.dataset).resolve()
    cases = load_cases(dataset_path)
    if not cases:
        print("No evaluation cases found.")
        return

    results: list[dict[str, Any]] = []
    for case in cases:
        # 使用 debug 问答入口拿到完整 trace，不保存为真实用户问答日志。
        doc_ids = [case.doc_id] if case.doc_id else []
        response, log = qa_service.answer_question_debug("single", doc_ids, case.question)
        results.append(evaluate_case(case, response.model_dump(), log))

    summary = summarize(results)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.save_details:
        details_path = Path(args.save_details).resolve()
        details_path.parent.mkdir(parents=True, exist_ok=True)
        details_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved details to: {details_path}")


def load_cases(path: Path) -> list[EvalCase]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")

    cases: list[EvalCase] = []
    # 数据集采用 JSONL，一行一个 case，方便持续追加样本。
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        cases.append(
            EvalCase(
                doc_id=item["doc_id"],
                question=item["question"],
                expected_pages=item.get("expected_pages", []),
                expected_keywords=item.get("expected_keywords", []),
                should_refuse=bool(item.get("should_refuse", False)),
            )
        )
    return cases


def evaluate_case(case: EvalCase, response: dict[str, Any], log: QALogRecord) -> dict[str, Any]:
    # retrieval_pages 看候选召回有没有命中，rerank_pages 看最终 top-k 证据有没有命中。
    retrieval_pages = [item.page for item in log.retrieval_trace]
    rerank_pages = [item.page for item in log.retrieval_trace if item.selected]
    citation_pages = [int(citation.get("page")) for citation in response.get("citations", [])]
    answer_text = str(response.get("answer", ""))
    refused = bool(response.get("refused", False))

    retrieval_hit = False
    rerank_hit = False
    generation_hit = False
    if case.expected_pages:
        retrieval_hit = any(page in case.expected_pages for page in retrieval_pages)
        rerank_hit = any(page in case.expected_pages for page in rerank_pages)

    keyword_recall = 0.0
    if case.expected_keywords:
        # generation_hit 用关键词近似衡量答案是否覆盖关键事实，不等同于完整语义评分。
        matched = sum(1 for keyword in case.expected_keywords if keyword and keyword in answer_text)
        keyword_recall = matched / len(case.expected_keywords)
        generation_hit = matched > 0

    refusal_tp = int(refused and case.should_refuse)
    refusal_fp = int(refused and not case.should_refuse)
    refusal_fn = int((not refused) and case.should_refuse)

    return {
        "doc_id": case.doc_id,
        "question": case.question,
        "original_question": log.question,
        "rewritten_question": log.rewritten_question,
        "should_refuse": case.should_refuse,
        "pred_refused": refused,
        "refusal_reason": response.get("refusal_reason"),
        "answer_mode": response.get("answer_mode"),
        "confidence": response.get("confidence"),
        "retrieval_hit": retrieval_hit,
        "rerank_hit": rerank_hit,
        "generation_hit": generation_hit,
        "keyword_recall": round(keyword_recall, 4),
        "refusal_tp": refusal_tp,
        "refusal_fp": refusal_fp,
        "refusal_fn": refusal_fn,
        "retrieval_pages": retrieval_pages,
        "rerank_pages": rerank_pages,
        "citation_pages": citation_pages,
        "pipeline_timing": log.pipeline_timing.model_dump() if log.pipeline_timing else {},
        "refusal_trace": log.refusal_trace.model_dump() if log.refusal_trace else {},
    }


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    # 汇总指标服务于 sanity check 和 bad case 定位，不代表大规模严谨评测结论。
    total = len(results)
    answered = [item for item in results if not item["pred_refused"]]

    retrieval_hits = sum(1 for item in results if item["retrieval_hit"])
    rerank_hits = sum(1 for item in results if item["rerank_hit"])
    generation_hits = sum(1 for item in answered if item["generation_hit"])
    keyword_scores = [item["keyword_recall"] for item in answered]

    tp = sum(item["refusal_tp"] for item in results)
    fp = sum(item["refusal_fp"] for item in results)
    fn = sum(item["refusal_fn"] for item in results)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    rewrite_applied = sum(
        1
        for item in results
        if item.get("rewritten_question") and item.get("rewritten_question") != item.get("original_question")
    )

    return {
        "total_cases": total,
        "answered_cases": len(answered),
        "retrieval_hit_at_candidate_k": round(retrieval_hits / total, 4) if total else 0.0,
        "rerank_hit_at_top_k": round(rerank_hits / total, 4) if total else 0.0,
        "generation_hit_rate": round(generation_hits / len(answered), 4) if answered else 0.0,
        "avg_generation_keyword_recall": round(sum(keyword_scores) / len(keyword_scores), 4)
        if keyword_scores
        else 0.0,
        "refusal_precision": round(precision, 4),
        "refusal_recall": round(recall, 4),
        "refusal_f1": round(f1, 4),
        "query_rewrite_applied_rate": round(rewrite_applied / total, 4) if total else 0.0,
    }


if __name__ == "__main__":
    main()
