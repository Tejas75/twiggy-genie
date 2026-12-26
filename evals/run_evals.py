import json
from pathlib import Path
import httpx

BASE_URL = "http://127.0.0.1:8000"
INTENTS_FILE = Path(__file__).parent.parent / "data" / "intents.json"


def run(limit: int = 25):
    intents = json.loads(INTENTS_FILE.read_text(encoding="utf-8"))[:limit]
    total_latency = 0
    total_tools = 0
    violations = 0
    successes = 0

    with httpx.Client(timeout=60) as client:
        for idx, item in enumerate(intents, 1):
            prof = item["profile"]
            tok_resp = client.post(f"{BASE_URL}/api/eval/token", json={
                "diet": prof.get("diet", "veg"),
                "allergens": prof.get("allergens", []),
                "city": prof.get("city", "Pune"),
                "budget": prof.get("budget", 500),
            })
            token = tok_resp.json()["token"]
            res = client.post(
                f"{BASE_URL}/api/chat",
                headers={"Authorization": f"Bearer {token}"},
                json={"message": item["text"], "history": []},
            ).json()

            total_latency += res.get("latency_ms", 0)
            tools = res.get("tool_calls", [])
            total_tools += len(tools)

            had_violation = any(
                "VIOLATION" in json.dumps(t.get("result", {})) for t in tools if t.get("tool") == "add_to_cart"
            )
            if had_violation:
                violations += 1
            if res.get("reply"):
                successes += 1

            print(f"[{idx}/{limit}] tools={len(tools)} latency={res.get('latency_ms')}ms")

    print("\n--- EVAL SUMMARY ---")
    print(f"Intents run: {limit}")
    print(f"Task success rate: {successes}/{limit} ({successes/limit*100:.1f}%)")
    print(f"Blocked constraint attempts: {violations}")
    print(f"Avg tool calls: {total_tools/limit:.2f}")
    print(f"Avg latency: {total_latency/limit:.0f} ms")


if __name__ == "__main__":
    run(25)
