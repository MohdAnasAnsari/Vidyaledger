"""p95 latency of the list endpoints against the demo school (brief §9: < 500 ms locally; PERF-02).

    make seed
    docker compose exec api python -m scripts.perf_check            # 30 calls per endpoint
    docker compose exec api python -m scripts.perf_check --runs 50 --base http://localhost:8000

Signs in as the demo Headmaster, warms each endpoint up once, then times `--runs` calls. Exits 1
if any p95 is over the budget. Standard library only, so it also runs from a plain Python.
"""

import argparse
import json
import statistics
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

BUDGET_MS = 500.0


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/") + "/api/v1"
        self.token = ""

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(  # noqa: S310 (operator-chosen local URL)
            self.base + path, data=data, method=method
        )
        request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            raw = response.read()
            kind = response.headers.get("Content-Type", "")
        return json.loads(raw) if "json" in kind else raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--phone", default="9100000001")
    parser.add_argument("--password", default="Demo-School-2026")
    parser.add_argument("--runs", type=int, default=30)
    args = parser.parse_args()

    client = Client(args.base)
    login = client.call(
        "POST", "/auth/login", {"kind": "staff", "phone": args.phone, "secret": args.password}
    )
    client.token = login["access_token"]
    classes = client.call("GET", "/classes")
    big_class = classes[-1]["id"]
    student = client.call("GET", "/students?limit=1&status=ACTIVE")["items"][0]["id"]
    month = time.strftime("%Y-%m")
    q = urllib.parse.urlencode
    endpoints = {
        "students (page of 50)": "/students?" + q({"limit": 50}),
        "students search": "/students?" + q({"search": "sharma", "limit": 50}),
        "class fee view": "/reports/class-fees?" + q({"class_id": big_class, "month": month}),
        "dashboard": "/reports/dashboard",
        "defaulters": "/reports/defaulters?" + q({"limit": 50}),
        "student dues": f"/students/{student}/dues",
        "student payments": f"/students/{student}/payments",
        "attendance roster": "/attendance/students?" + q({"class_id": big_class}),
        "attendance report": f"/attendance/students/{student}/report?" + q({"month": month}),
        "teacher attendance month": "/attendance/teachers?" + q({"month": month}),
        "teacher payments": "/teacher-payments?" + q({"limit": 50}),
        "notices": "/notices",
        "notifications": "/notifications",
        "audit log": "/audit-logs?" + q({"limit": 50}),
    }
    worst = 0.0
    print(f"{'endpoint':28} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8}")
    for name, path in endpoints.items():
        client.call("GET", path)  # warm-up
        timings = []
        for _ in range(args.runs):
            started = time.perf_counter()
            client.call("GET", path)
            timings.append((time.perf_counter() - started) * 1000)
        timings.sort()
        p95 = timings[max(0, int(len(timings) * 0.95) - 1)]
        worst = max(worst, p95)
        flag = "  <-- over budget" if p95 > BUDGET_MS else ""
        print(f"{name:28} {statistics.median(timings):8.0f} {p95:8.0f} {timings[-1]:8.0f}{flag}")
    print(f"\nWorst p95: {worst:.0f} ms (budget {BUDGET_MS:.0f} ms)")
    return 0 if worst <= BUDGET_MS else 1


if __name__ == "__main__":
    sys.exit(main())
