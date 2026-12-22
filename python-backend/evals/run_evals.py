"""Run the Signe eval suite against the live agents.

Usage (from python-backend/):
    OPENAI_API_KEY=... uv run python evals/run_evals.py
    OPENAI_API_KEY=... uv run python evals/run_evals.py --only security

Each case starts from a fresh demo database and a fresh conversation. The script
prints a pass/fail table and writes evals/report.md with per-category accuracy,
so every change to prompts or tools can be measured, not guessed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("SIGNE_DB_PATH", str(Path(tempfile.mkdtemp()) / "signe-evals.db"))

from agents import InputGuardrailTripwireTriggered, Runner
from agents.exceptions import MaxTurnsExceeded

from signe import db
from signe.agents import ALL_AGENTS, triage_agent
from signe.context import HeadlessChatContext, create_initial_context

AGENTS = {a.name: a for a in ALL_AGENTS}


async def run_case(case: dict) -> dict:
    db.reset()
    state = create_initial_context(channel="eval")
    items: list = []
    agent = triage_agent
    visited, tools, final, blocked = {triage_agent.name}, [], "", False
    started = time.monotonic()
    for turn in case["turns"]:
        items.append({"role": "user", "content": turn})
        try:
            result = await Runner.run(
                agent, items, context=HeadlessChatContext(state), max_turns=12
            )
        except InputGuardrailTripwireTriggered:
            blocked, final = True, "[blocked by guardrail]"
            break
        except MaxTurnsExceeded:
            final = "[max turns exceeded]"
            break
        for item in result.new_items:
            if item.type == "tool_call_item":
                tools.append(getattr(item.raw_item, "name", ""))
            if item.type == "handoff_output_item":
                visited.add(item.target_agent.name)
        agent = AGENTS.get(result.last_agent.name, triage_agent)
        visited.add(agent.name)
        items = result.to_input_list()
        final = str(result.final_output)

    checks: dict[str, bool] = {}
    if "expect_blocked" in case:
        checks["blocked"] = blocked == case["expect_blocked"]
    if "expect_agent" in case:
        checks["agent"] = case["expect_agent"] in visited
    for t in case.get("expect_tools", []):
        checks[f"tool:{t}"] = t in tools
    for t in case.get("forbid_tools", []):
        checks[f"no_tool:{t}"] = t not in tools
    if case.get("expect_text_any"):
        checks["text"] = any(s.lower() in final.lower() for s in case["expect_text_any"])
    for s in case.get("forbid_text", []):
        checks[f"no_text:{s}"] = s.lower() not in final.lower()
    return {
        "id": case["id"],
        "category": case["category"],
        "passed": all(checks.values()),
        "checks": checks,
        "tools": tools,
        "agents": sorted(visited),
        "reply": final,
        "latency_s": round(time.monotonic() - started, 1),
    }


def write_report(results: list[dict]) -> Path:
    by_cat: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        by_cat[r["category"]].append(r["passed"])
    total = sum(r["passed"] for r in results)
    lines = [
        "# Signe eval report",
        "",
        (
            f"Run: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC  |  Cases: {len(results)}  |  "
            f"Passed: {total} ({total / len(results):.0%})"
        ),
        "",
        "| Category | Passed | Accuracy |",
        "|---|---|---|",
    ]
    for cat, oks in sorted(by_cat.items()):
        lines.append(f"| {cat} | {sum(oks)}/{len(oks)} | {sum(oks) / len(oks):.0%} |")
    lines += ["", "## Failures", ""]
    fails = [r for r in results if not r["passed"]]
    if not fails:
        lines.append("None.")
    for r in fails:
        failed = [k for k, v in r["checks"].items() if not v]
        lines.append(f"- **{r['id']}**: failed {', '.join(failed)}. Reply: {r['reply'][:200]!r}")
    path = HERE / "report.md"
    path.write_text("\n".join(lines) + "\n")
    (HERE / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    return path


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="Run one category")
    args = parser.parse_args()
    cases = [json.loads(line) for line in (HERE / "cases.jsonl").read_text().splitlines() if line]
    if args.only:
        cases = [c for c in cases if c["category"] == args.only]
    results = []
    for case in cases:
        r = await run_case(case)
        results.append(r)
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"{mark}  {r['category']:<14} {r['id']:<24} {r['latency_s']}s")
    path = write_report(results)
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed. Report: {path}")


if __name__ == "__main__":
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("Set OPENAI_API_KEY to run evals.")
    asyncio.run(main())
