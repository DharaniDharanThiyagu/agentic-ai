import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langsmith import Client

# Make the script work regardless of the directory it is launched from.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

load_dotenv(REPOSITORY_ROOT / ".env")

from app.db.session import AsyncSessionLocal
from app.services.rag_service import answer_with_rag

DATASET_NAME = "enterprise-rag-smoke-eval"

SAMPLE_EXAMPLES = [
    {
        "inputs": {"question": "Summarize the key points from the uploaded document."},
        "outputs": {"must_cite": True},
    },
    {
        "inputs": {"question": "Who won the 1998 FIFA World Cup?"},
        "outputs": {"must_cite": False},
    },
]


def ensure_dataset(client: Client) -> str:
    if client.has_dataset(dataset_name=DATASET_NAME):
        return DATASET_NAME
    dataset = client.create_dataset(
        dataset_name=DATASET_NAME,
        description="Smoke evaluation dataset for grounded RAG citations & abstention.",
    )
    client.create_examples(dataset_id=dataset.id, examples=SAMPLE_EXAMPLES)
    print(f"Created LangSmith dataset: {DATASET_NAME}")
    return dataset.name


def citation_check(run, example) -> dict:
    """Simple deterministic evaluator verifying citations match expectation."""
    reply = (run.outputs or {}).get("reply", "")
    must_cite = (example.outputs or {}).get("must_cite", False)
    has_citation = "[1]" in reply or "[2]" in reply
    score = 1.0 if (has_citation == must_cite) else 0.0
    return {"key": "citation_compliance", "score": score}


async def target_fn(inputs: dict) -> dict:
    async with AsyncSessionLocal() as db:
        reply, citations = await answer_with_rag(db, inputs["question"])
        return {"reply": reply, "citation_count": len(citations)}


async def main() -> None:
    if not os.getenv("LANGSMITH_API_KEY"):
        raise RuntimeError("Set LANGSMITH_API_KEY in .env before running evals.")

    client = Client()
    dataset_name = ensure_dataset(client)

    results = await client.aevaluate(
        target_fn,
        data=dataset_name,
        evaluators=[citation_check],
        experiment_prefix="rag-baseline",
    )
    print("Evaluation complete! View results in LangSmith:", results)


if __name__ == "__main__":
    asyncio.run(main())