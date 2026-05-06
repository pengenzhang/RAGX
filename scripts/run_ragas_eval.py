from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.models.schemas import QALogRecord  # noqa: E402
from app.services.dependencies import qa_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAGAS evaluation against a labeled dataset.")
    parser.add_argument("--dataset", default="eval/dataset.v1.jsonl", help="JSONL evaluation dataset path.")
    parser.add_argument("--save-details", default="", help="Optional path to save per-case RAGAS results.")
    parser.add_argument("--skip-refused", action="store_true", help="Skip refused cases (no meaningful contexts).")
    args = parser.parse_args()

    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import faithfulness, answer_relevancy, context_recall, context_precision
        from ragas.llms import LangchainLLMWrapper
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
    except ImportError:
        print("Required packages not installed. Run: pip install ragas datasets langchain-openai")
        sys.exit(1)

    # 为 RAGAS 配置与项目一致的 LLM（阿里云百炼兼容接口）
    if settings.dashscope_api_key:
        ragas_llm = LangchainLLMWrapper(
            ChatOpenAI(
                model=settings.llm_model,
                api_key=settings.dashscope_api_key,
                base_url=settings.llm_base_url,
                temperature=0,
                timeout=settings.llm_timeout,
                # qwen3.6-flash 不支持 n>1
                n=1,
            )
        )
        ragas_embeddings = LangchainEmbeddingsWrapper(
            OpenAIEmbeddings(
                model=settings.embedding_model,
                api_key=settings.dashscope_api_key,
                base_url=settings.llm_base_url,
            )
        )
        # 为每个 metric 绑定 LLM 和 embedding
        for m in [faithfulness, context_recall, context_precision]:
            m.llm = ragas_llm
        answer_relevancy.llm = ragas_llm
        answer_relevancy.embeddings = ragas_embeddings
    else:
        print("Warning: DASHSCOPE_API_KEY not configured. RAGAS metrics that require an LLM will fail.")

    metrics = [faithfulness, answer_relevancy, context_recall, context_precision]

    dataset_path = Path(args.dataset).resolve()
    cases = _load_cases(dataset_path)
    if not cases:
        print("No evaluation cases found.")
        return

    results: list[dict[str, Any]] = []
    for case in cases:
        doc_ids = [case["doc_id"]] if case.get("doc_id") else []
        response, log = qa_service.answer_question_debug("single", doc_ids, case["question"])

        if args.skip_refused and response.refused:
            results.append({
                "doc_id": case["doc_id"],
                "question": case["question"],
                "skipped": True,
                "reason": "refused",
            })
            continue

        contexts = [c.text for c in response.citations]
        if not contexts:
            results.append({
                "doc_id": case["doc_id"],
                "question": case["question"],
                "skipped": True,
                "reason": "no_contexts",
            })
            continue

        results.append({
            "doc_id": case["doc_id"],
            "question": case["question"],
            "answer": response.answer,
            "contexts": contexts,
            "ground_truth": case.get("ground_truth", ""),
            "skipped": False,
        })

    # Filter out skipped cases for RAGAS evaluation
    eval_rows = [r for r in results if not r["skipped"]]
    if not eval_rows:
        print("No evaluable cases (all skipped).")
        return

    ragas_dataset = Dataset.from_list([
        {
            "question": r["question"],
            "answer": r["answer"],
            "contexts": r["contexts"],
            "ground_truth": r["ground_truth"],
        }
        for r in eval_rows
    ])

    try:
        result = evaluate(ragas_dataset, metrics=metrics)
    except Exception as e:
        print(f"RAGAS evaluation failed: {e}")
        sys.exit(1)

    # 从 EvaluationResult 中提取各指标的均值
    ragas_scores = {}
    if hasattr(result, "to_pandas"):
        pdf = result.to_pandas()
        for col in pdf.columns:
            if pdf[col].dtype in (float, int):
                ragas_scores[col] = round(float(pdf[col].mean()), 4)
    elif hasattr(result, "scores"):
        ragas_scores = result.scores

    summary = {
        "total_cases": len(results),
        "evaluated_cases": len(eval_rows),
        "skipped_cases": len(results) - len(eval_rows),
        "ragas_scores": ragas_scores,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.save_details:
        details_path = Path(args.save_details).resolve()
        details_path.parent.mkdir(parents=True, exist_ok=True)
        details_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved details to: {details_path}")


def _load_cases(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")

    cases: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        cases.append({
            "doc_id": item["doc_id"],
            "question": item["question"],
            "ground_truth": "，".join(item.get("expected_keywords", [])),
        })
    return cases


if __name__ == "__main__":
    main()
