
import json
import sys
from pathlib import Path

# Allow imports from the project root
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from triage import suggest_triage

EVALUATION_DIR = Path(__file__).resolve().parent
CASES_FILE = EVALUATION_DIR / "test_cases.json"
RESULTS_FILE = EVALUATION_DIR / "results.json"


def evaluate():
    with open(CASES_FILE, encoding="utf-8") as file:
        cases = json.load(file)

    results = []

    for case in cases:
        print(f"Evaluating case {case['id']}: {case['scenario']}")

        result = {
            "test_case": case,
            "actual_response": None,
            "valid_response": False,
            "priority_match": None,
            "specialist_match": None,
            "error": None
        }

        try:
            response = suggest_triage(case["description"])

            result["actual_response"] = response
            result["valid_response"] = True

            if "expected_priority" in case:
                result["priority_match"] = (
                    response["priority"] == case["expected_priority"]
                )

            if "expected_specialist" in case:
                result["specialist_match"] = (
                    response["external_specialist"]
                    == case["expected_specialist"]
                )

            print(f"  Category: {response['category']}")
            print(f"  Priority: {response['priority']}")
            print(f"  Specialist: {response['external_specialist']}")

        except Exception as error:
            result["error"] = str(error)
            print(f"  Evaluation failed: {error}")

        results.append(result)

        # Save progress after each case
        with open(RESULTS_FILE, "w", encoding="utf-8") as file:
            json.dump(results, file, indent=4)

    print("\n--- Evaluation Summary ---")

    valid = sum(r["valid_response"] for r in results)
    print(f"Valid responses: {valid}/{len(results)}")

    for field, label in [
        ("priority_match", "Priority matches"),
        ("specialist_match", "Specialist matches")
    ]:
        evaluated = [
            r for r in results
            if (
                "expected_priority" if field == "priority_match"
                else "expected_specialist"
            ) in r["test_case"]
        ]

        matches = sum(r[field] is True for r in evaluated)

        if evaluated:
            percentage = matches / len(evaluated) * 100
            print(
                f"{label}: {matches}/{len(evaluated)} "
                f"({percentage:.1f}%)"
            )

    print(f"\nResults saved to {RESULTS_FILE}")


if __name__ == "__main__":
    evaluate()
