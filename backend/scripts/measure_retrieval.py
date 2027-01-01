import argparse
import asyncio
import csv
import json
import sys
import time
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db.session import AsyncSessionLocal
from app.services.rag_service import retrieve_relevant_chunks


TEST_CASES = [
    ("What is the standard workweek?", "employee-handbook.txt"),
    ("How many hours are employees expected to work each week?", "employee-handbook.txt"),
    ("What approval is required for remote work?", "employee-handbook.txt"),
    ("When should employees review company policies?", "employee-handbook.txt"),
    ("Who should receive workplace safety concerns?", "employee-handbook.txt"),
    ("Must remote employees remain available during collaboration hours?", "employee-handbook.txt"),
    ("How much advance notice is needed for planned leave?", "leave-and-time-off-policy.txt"),
    ("When should planned vacation requests be submitted?", "leave-and-time-off-policy.txt"),
    ("How quickly should medical leave be reported?", "leave-and-time-off-policy.txt"),
    ("Who coordinates protected leave requirements?", "leave-and-time-off-policy.txt"),
    ("Who coordinates payroll during leave?", "leave-and-time-off-policy.txt"),
    ("What should be arranged for returning to work after leave?", "leave-and-time-off-policy.txt"),
    ("How should an emergency leave request be communicated?", "leave-and-time-off-policy.txt"),
    ("Whom should an employee notify of an emergency absence?", "leave-and-time-off-policy.txt"),
    ("When should emergency leave be reported?", "leave-and-time-off-policy.txt"),
    ("What type of accounts must employees use?", "information-security-policy.txt"),
    ("Is multi-factor authentication required?", "information-security-policy.txt"),
    ("May employees share passwords?", "information-security-policy.txt"),
    ("Where should suspected phishing be reported?", "information-security-policy.txt"),
    ("Whom should employees contact for a credential compromise?", "information-security-policy.txt"),
    ("Where may confidential data be stored?", "information-security-policy.txt"),
    ("What storage systems are approved for confidential data?", "information-security-policy.txt"),
    ("Must devices use disk encryption?", "information-security-policy.txt"),
    ("Are security updates required on devices?", "information-security-policy.txt"),
    ("What is the policy for suspected credential theft?", "information-security-policy.txt"),
    ("Should approved accounts require MFA?", "information-security-policy.txt"),
    ("Can passwords be given to coworkers?", "information-security-policy.txt"),
    ("Who handles workplace safety reports?", "employee-handbook.txt"),
    ("What happens if a device is missing security updates?", "information-security-policy.txt"),
    ("What is the core purpose of the employee handbook?", "employee-handbook.txt"),
]


async def measure(top_k: int, output: Path) -> dict:
    rows = []
    async with AsyncSessionLocal() as db:
        for question, expected_filename in TEST_CASES:
            started = time.perf_counter()
            citations = await retrieve_relevant_chunks(
                db,
                question,
                top_k=top_k,
                is_admin=True,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            hit = any(c.filename == expected_filename for c in citations)
            rows.append({
                "question": question,
                "expected_filename": expected_filename,
                "hit": hit,
                "latency_ms": round(elapsed_ms, 2),
                "retrieved_filenames": [c.filename for c in citations],
            })

    hit_count = sum(row["hit"] for row in rows)
    result = {
        "questions": len(rows),
        "top_k": top_k,
        "hit_count": hit_count,
        "hit_rate": round(hit_count / len(rows) * 100, 2),
        "average_latency_ms": round(
            sum(row["latency_ms"] for row in rows) / len(rows), 2
        ),
        "rows": rows,
    }

    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    csv_path = output.with_suffix(".csv")
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "question", "expected_filename", "hit", "latency_ms", "retrieved_filenames"
        ])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                **row,
                "retrieved_filenames": ";".join(row["retrieved_filenames"]),
            })

    print(
        f"Retrieval: {hit_count}/{len(rows)} "
        f"({result['hit_rate']}%), avg latency {result['average_latency_ms']} ms"
    )
    print(f"Saved {output} and {csv_path}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPOSITORY_ROOT / "retrieval-results.json",
    )
    args = parser.parse_args()
    asyncio.run(measure(args.top_k, args.output))


if __name__ == "__main__":
    main()
