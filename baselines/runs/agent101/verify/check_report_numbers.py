"""Recompute the figures the agent team reports from our own replay rescore (out/replay.json).

python -I check_report_numbers.py <replay.json> <runs dir>
"""
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

SUBMITTED = {"dev": "20261216-173133-f9e7", "test": "20261216-171802-591d",
             "hard_dev": "20261216-173414-a4c6", "hard_test": "20261216-172623-52cc"}
# What numbers_source.md / experiments README say, to compare against.
CLAIMED_SUBMITTED = {
    "dev": {"macro": 0.912, "find_papers": 0.90, "comparison_table": 0.75, "citation_links": 1.00, "grounded_claims": 1.00, "followup_questions": 0.82, "traps": 1.00},
    "test": {"macro": 0.868, "find_papers": 0.80, "comparison_table": 0.71, "citation_links": 1.00, "grounded_claims": 0.88, "followup_questions": 0.82, "traps": 1.00},
    "hard_dev": {"macro": 0.922, "find_papers": 0.91, "comparison_table": 0.78, "grounded_claims": 1.00, "traps": 1.00},
    "hard_test": {"macro": 0.902, "find_papers": 0.92, "comparison_table": 0.61, "citation_links": 1.00, "grounded_claims": 0.99, "followup_questions": 0.89, "traps": 1.00}}
CLAIMED_REPEATS = {  # runs, macro mean, min, max
    "test": (4, 0.873, 0.863, 0.881), "hard_test": (4, 0.901, 0.891, 0.905),
    "dev": (6, 0.907, 0.897, 0.917), "hard_dev": (6, 0.918, 0.915, 0.922)}
TYPES = ["find_papers", "comparison_table", "citation_links", "grounded_claims", "followup_questions", "traps"]


def main():
    runs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    runs_dir = Path(sys.argv[2])
    by_split = defaultdict(list)
    for r in runs:
        by_split[r["split"]].append(r)
    bad = []

    print("== Submitted runs: our rescore vs the figures the team reports ==")
    for split, rid in SUBMITTED.items():
        r = next(x for x in by_split[split] if x["run"] == rid)
        ours = {"macro": r["our_macro"], **{t: v["ours"] for t, v in r["per_type"].items()}}
        cells = []
        for k, claimed in CLAIMED_SUBMITTED[split].items():
            digits = 3 if k == "macro" else 2
            ok = round(ours[k], digits) == claimed
            cells.append(f"{k}={ours[k]:.4f}{'' if ok else ' (!= reported ' + str(claimed) + ')'}")
            if not ok:
                bad.append(f"{split} {k}: ours {ours[k]:.4f}, reported {claimed}")
        ns = {t: v["n"] for t, v in r["per_type"].items()}
        print(f"{split:<9} {rid}\n   " + "  ".join(cells) + f"\n   n per type: {ns}  hallucination: {r['our_halluc']}")

    print("\n== Repeated runs ==")
    for split, (n, mean_c, lo_c, hi_c) in CLAIMED_REPEATS.items():
        ms = [x["our_macro"] for x in by_split[split]]
        mean = sum(ms) / len(ms)
        ok = len(ms) == n and round(mean, 3) == mean_c and round(min(ms), 3) == lo_c and round(max(ms), 3) == hi_c
        if not ok:
            bad.append(f"{split} repeats: ours n={len(ms)} mean={mean:.4f} range={min(ms):.4f}-{max(ms):.4f}")
        pt = {t: sum(x["per_type"][t]["ours"] for x in by_split[split]) / len(ms) for t in TYPES if t in by_split[split][0]["per_type"]}
        print(f"{split:<9} runs={len(ms)} mean={mean:.4f} range={min(ms):.4f}-{max(ms):.4f}  {'matches report' if ok else 'DIFFERS from report'}")
        print("   per-type means: " + "  ".join(f"{t}={v:.3f}" for t, v in pt.items()))
        closest = min(by_split[split], key=lambda x: abs(x["our_macro"] - mean))
        print(f"   run closest to the mean: {closest['run']} ({closest['our_macro']:.4f}); submitted: {SUBMITTED[split]}")

    print("\n== Run health, tool use and timing ==")
    timeline = []
    for split in ("test", "hard_test", "dev", "hard_dev"):
        for r in by_split[split]:
            calls = [c for c in r["tool_calls"].values() if c is not None]
            over = sorted(k for k, c in r["tool_calls"].items() if c is not None and c > 15)
            st = r["state"]
            start = datetime.strptime(r["run"][:15], "%Y%m%d-%H%M%S")
            timeline.append((start, start + timedelta(seconds=st["elapsed"] or 0), split, r["run"]))
            print(f"{split:<9} {r['run']} status={st['status']} items={r['state_item_status']} preds={r['n_preds']}/{r['n_tasks']} "
                  f"budget={st['budget']} elapsed={st['elapsed']}s max_calls={r['max_tool_calls']} mean_calls={sum(calls)/len(calls):.1f} "
                  f">15 calls: {len(over)} items  abstained={r['abstained']}")
            j = r["their_judge"]
            if (j["model"], j["ollama_version"], j["errors"]) != ("qwen3.5:9b", "0.40.16", 0) or j["prompt_version"] != {"claim_support": 1, "text_equiv": 1, "followup_score": 2} or not str(j["digest"]).startswith("56671c2ab938"):
                bad.append(f"{r['run']}: judge metadata differs: {j}")
            if st["status"] != "done" or r["state_item_status"] != ["answered"] or not r["pred_ids_ok"]:
                bad.append(f"{r['run']}: run not clean ({st['status']}, {r['state_item_status']})")
            if abs((r["state_macro"] or 0) - r["our_macro"]) > 5e-5 or abs((r["summary"] or {}).get("macro_avg", 0) - round(r["our_macro"], 4)) > 5e-5:
                bad.append(f"{r['run']}: state.json macro or leaderboard entry differs from rescore")
    timeline.sort()
    overlaps = [(a[3], b[3]) for a, b in zip(timeline, timeline[1:]) if b[0] < a[1] - timedelta(seconds=2)]
    print(f"\n20 runs between {timeline[0][0]} and {timeline[-1][1]}; overlapping runs: {overlaps or 'none'}")

    # leaderboard entry CSVs equal state.json summaries
    import csv
    n = 0
    for name in ("leaderboard_entries_dev.csv", "leaderboard_entries_test.csv"):
        for row in csv.DictReader(open(runs_dir.parent / name, encoding="utf-8")):
            r = next(x for x in runs if x["run"] == row["run_id"])
            n += 1
            if json.loads(row["leaderboard_entry"]) != r["summary"]:
                bad.append(f"leaderboard entry in {name} for {row['run_id']} differs from state.json summary")
    print(f"leaderboard entry CSV rows checked against state.json: {n}")

    print("\n" + ("DISCREPANCIES:" if bad else "Every reported figure checked here matches our rescore."))
    for b in bad:
        print(" -", b)


if __name__ == "__main__":
    main()
