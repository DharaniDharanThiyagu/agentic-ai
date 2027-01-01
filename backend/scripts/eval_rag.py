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
    {"inputs": {"question": "What is the standard workweek?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "How many hours are employees expected to work each week?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "What approval is required for remote work?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "When should employees review company policies?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "Who should receive workplace safety concerns?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "Must remote employees remain available during collaboration hours?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "Which department handles onboarding policy review?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "How much advance notice is needed for planned leave?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "When should planned vacation requests be submitted?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "How quickly should medical leave be reported?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "Who coordinates protected leave requirements?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "Who coordinates payroll during leave?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "What should be arranged for returning to work after leave?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "How should an emergency leave request be communicated?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "Whom should an employee notify of an emergency absence?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "When should emergency leave be reported?"}, "outputs": {"must_cite": True, "filename": "leave-and-time-off-policy.txt"}},
    {"inputs": {"question": "What type of accounts must employees use?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Is multi-factor authentication required?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "May employees share passwords?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Where should suspected phishing be reported?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Whom should employees contact for a credential compromise?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Where may confidential data be stored?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "What storage systems are approved for confidential data?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Must devices use disk encryption?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Are security updates required on devices?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "What is the policy for suspected credential theft?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Should approved accounts require MFA?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Can passwords be given to coworkers?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
    {"inputs": {"question": "Who handles workplace safety reports?"}, "outputs": {"must_cite": True, "filename": "employee-handbook.txt"}},
    {"inputs": {"question": "What happens if a device is missing security updates?"}, "outputs": {"must_cite": True, "filename": "information-security-policy.txt"}},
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
        reply, citations = await answer_with_rag(
            db,
            inputs["question"],
            is_admin=True,
        )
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