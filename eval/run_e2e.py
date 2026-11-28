"""
run_e2e.py - runs the end-to-end cases in eval/cases/e2e_cases.json through `python run.py ...`
with no code or configuration edits, and records what happened in eval/e2e_results.json.

    python eval/run_e2e.py            # appends to the logs
    python eval/run_e2e.py --fresh    # archives logs/automation_log.csv and trajectories first

eval/run_eval.py reads the results for M6-M9 and M11-M13.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(ROOT)
TRAJECTORIES, AUTOMATION = "logs/trajectories.jsonl", "logs/automation_log.csv"


def last_trajectory(count_before: int):
    if not os.path.exists(TRAJECTORIES):
        return None
    lines = open(TRAJECTORIES, encoding="utf-8").read().splitlines()
    return json.loads(lines[-1]) if len(lines) > count_before else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="archive existing logs before running")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()

    if args.fresh:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        os.makedirs("logs/archive", exist_ok=True)
        for path in (TRAJECTORIES, AUTOMATION, "logs/langsmith_traces.jsonl"):
            if os.path.exists(path):
                shutil.move(path, f"logs/archive/{stamp}_{os.path.basename(path)}")

    spec = json.load(open("eval/cases/e2e_cases.json", encoding="utf-8"))
    results = []
    for case in spec["cases"]:
        before = len(open(TRAJECTORIES, encoding="utf-8").read().splitlines()) if os.path.exists(TRAJECTORIES) else 0
        started = time.perf_counter()
        try:
            proc = subprocess.run([sys.executable, "run.py", *case["args"]], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=args.timeout)
            code, tail = proc.returncode, (proc.stdout + proc.stderr)[-600:]
        except subprocess.TimeoutExpired:
            code, tail = -1, "timed out"
        trajectory = last_trajectory(before)
        results.append({"id": case["id"], "args": case["args"], "exit_code": code,
                        "wall_sec": round(time.perf_counter() - started, 2), "trajectory": trajectory,
                        "output_tail": "" if code == 0 else tail})
        status = trajectory["status"] if trajectory else "NO_TRAJECTORY"
        print(f"{case['id']:<14} exit={code} {status:<10} {results[-1]['wall_sec']:>7.1f}s  {' '.join(case['args'])[:60]}")
    with open("eval/e2e_results.json", "w", encoding="utf-8") as handle:
        json.dump({"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results}, handle, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
