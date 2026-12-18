"""Re-run the agent's citation_links solver, which uses no model, and compare with the submitted predictions.

python -I rerun_citations.py --bench <clean clone> --agent <submission>/code/my_agent
       --corpus-main <papers.jsonl> --corpus-hard <papers.jsonl> --runs <submission>/code/experiments/runs

citation_links is the one task type the team's agent solves in code alone, so the same code on the same
corpus must give the same edges and the same number of tool calls. This runs three of the submission's
modules (citations.py, toolbox.py, verify.py), which were read in full first; they touch the corpus only
through the tool function handed to them here.
"""
import argparse
import json
import sys
from pathlib import Path

SPLITS = {"dev": ("tasks/dev.jsonl", "main"), "test": ("tasks/test.jsonl", "main"),
          "hard_dev": ("tasks/hard/dev.jsonl", "hard"), "hard_test": ("tasks/hard/test.jsonl", "hard")}


def main():
    ap = argparse.ArgumentParser()
    for a in ("bench", "agent", "corpus-main", "corpus-hard", "runs"):
        ap.add_argument("--" + a, required=True)
    args = ap.parse_args()
    bench = Path(args.bench).resolve()
    sys.path[:0] = [str(Path(args.agent).resolve()), str(bench / "scoring"), str(bench / "tools")]
    import corpus_tools
    import citations
    from toolbox import Toolbox

    corpus = {"main": args.corpus_main, "hard": args.corpus_hard}
    total = same = 0
    for split, (tasks_f, track) in SPLITS.items():
        tasks = [json.loads(l) for l in open(bench / tasks_f, encoding="utf-8") if l.strip()]
        cl = [t for t in tasks if t["type"] == "citation_links"]
        if not cl:
            continue

        def post(name, a, _path=corpus[track]):
            # Same shape the console's tool endpoint returns.
            with corpus_tools.using_corpus(_path):
                out = corpus_tools.call_tool(name, a if isinstance(a, dict) else {})
            if isinstance(out, str) and out.startswith("error:"):
                return {"error": out[len("error: "):]}
            return {"result": out if name == "read" else json.loads(out)}

        ours = {}
        for t in cl:
            tb = Toolbox("", post=post)
            res = citations.solve(tb, [str(p) for p in t["input"]["paper_ids"]], None)
            ours[t["id"]] = (res["abstain"], sorted(map(tuple, res["output"].get("edges", []))), tb.calls)
        for run_dir in sorted((Path(args.runs) / split).iterdir()):
            preds = {}
            for l in open(run_dir / f"preds_{split}_{run_dir.name}.jsonl", encoding="utf-8"):
                if l.strip():
                    p = json.loads(l)
                    preds[p["id"]] = p
            for tid, (ab, edges, calls) in ours.items():
                p = preds[tid]
                theirs = (bool(p["abstain"]), sorted(map(tuple, p["output"].get("edges", []))), p["trace"].get("tool_calls"))
                total += 1
                ok = theirs == (ab, edges, calls)
                same += ok
                if not ok:
                    print(f"DIFF {split} {run_dir.name} {tid}: ours abstain={ab} edges={len(edges)} calls={calls}; "
                          f"theirs abstain={theirs[0]} edges={len(theirs[1])} calls={theirs[2]}")
        print(f"{split}: {len(cl)} citation item(s) re-run: " + ", ".join(f"{k} {len(v[1])} edges/{v[2]} calls" for k, v in ours.items()))
    print(f"\nidentical (abstain flag, edge set, tool-call count): {same} of {total} item-runs")


if __name__ == "__main__":
    main()
