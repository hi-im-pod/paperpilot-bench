"""Rescore the agent team's runs with the benchmark's own scorer, from their prediction files alone.

python -I rescore.py --bench <clean clone> --corpus-main <papers.jsonl> --corpus-hard <papers.jsonl>
                     --runs <submission>/code/experiments/runs --mode replay|judge --out <json>
                     [--only <run id> ...]

Two modes:
  replay  No model. Deterministic metrics are recomputed from scratch. Wherever the scorer needs a
          judge decision, the decision recorded in the team's results.json is looked up by its exact
          inputs. A lookup miss means our scorer built a different judge input than theirs did
          (different corpus text, scorer, or prediction file).
  judge   The real judge (ollama:qwen3.5:9b) on this machine decides everything again.

Only the benchmark's code is imported. The submission's files are read as JSON, never executed.
"""
import argparse
import json
import sys
from pathlib import Path

SPLITS = {"dev": ("tasks/dev.jsonl", "gold/dev_gold.jsonl", "main"),
          "test": ("tasks/test.jsonl", "gold/test_gold.jsonl", "main"),
          "hard_dev": ("tasks/hard/dev.jsonl", "gold/hard/dev_gold.jsonl", "hard"),
          "hard_test": ("tasks/hard/test.jsonl", "gold/hard/test_gold.jsonl", "hard")}
ERR = {"claim_support": {"label": "error"}, "text_equiv": {"equivalent": False, "error": True},
       "followup_score": {"specific": None, "grounded": None, "novel": None, "error": True}}


def key(kind, inputs):
    return json.dumps([kind, inputs], sort_keys=True, ensure_ascii=False)


class ReplayJudge:
    """Answers from the decisions recorded in a results.json; counts what it could not find."""

    def __init__(self, recorded):
        self.table = {key(d["kind"], d["inputs"]): d["result"] for d in recorded or []}
        self.used, self.misses, self.decisions = set(), [], []

    def _ask(self, kind, inputs):
        k = key(kind, inputs)
        if k in self.table:
            self.used.add(k)
            res = self.table[k]
        else:
            self.misses.append({"kind": kind, "inputs": inputs})
            res = ERR[kind]
        self.decisions.append({"kind": kind, "inputs": inputs, "result": res})
        return res

    def claim_support(self, claim, passage):
        return self._ask("claim_support", {"claim": claim, "passage": passage})

    def text_equiv(self, column, setting, gold, pred):
        return self._ask("text_equiv", {"column": column, "setting": setting, "gold": gold, "pred": pred})

    def followup_score(self, topic, paper_titles, question, gap_notes):
        # The recorded result is already the capped one (judge.py rewrites decisions[-1]).
        return self._ask("followup_score", {"topic": topic, "paper_titles": "; ".join(paper_titles),
                                            "question": question, "gap_notes": gap_notes or "(none)"})

    def info(self):
        return {"model": "replay of the team's recorded decisions"}


def close(a, b, tol=1e-9):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--corpus-main", required=True)
    ap.add_argument("--corpus-hard", required=True)
    ap.add_argument("--runs", required=True)
    ap.add_argument("--mode", choices=["replay", "judge"], required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()

    bench = Path(args.bench).resolve()
    sys.path.insert(0, str(bench / "scoring"))
    import score as scoring  # the benchmark's scorer

    corpora = {"main": scoring.load_corpus(args.corpus_main), "hard": scoring.load_corpus(args.corpus_hard)}
    real_judge = None
    if args.mode == "judge":
        from judge import Judge
        real_judge = Judge.from_spec("ollama:qwen3.5:9b")
        print("judge:", real_judge.info(), flush=True)

    report = []
    for split_dir in sorted(Path(args.runs).iterdir()):
        split = split_dir.name
        if split not in SPLITS:
            continue
        tasks_f, gold_f, track = SPLITS[split]
        tasks, gold = scoring.read_jsonl(bench / tasks_f), scoring.read_jsonl(bench / gold_f)
        for run_dir in sorted(split_dir.iterdir()):
            if args.only and run_dir.name not in args.only:
                continue
            preds_f = run_dir / f"preds_{split}_{run_dir.name}.jsonl"
            preds = scoring.read_jsonl(preds_f)
            theirs = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))

            if args.mode == "replay":
                judge = ReplayJudge(theirs.get("judge_decisions"))
            else:
                judge = real_judge
                judge.decisions = []
            ours = scoring.score_all(tasks, gold, preds, corpora[track], judge)

            rec = {"run": run_dir.name, "split": split, "mode": args.mode,
                   "n_tasks": len(tasks), "n_preds": len(preds),
                   "pred_ids_ok": sorted(p["id"] for p in preds) == sorted(t["id"] for t in tasks),
                   "their_macro": theirs["macro_avg"], "our_macro": ours["macro_avg"],
                   "their_halluc": theirs["hallucination_rate"], "our_halluc": ours["hallucination_rate"],
                   "their_judge": {k: (theirs.get("judge") or {}).get(k) for k in
                                   ("model", "digest", "prompt_version", "ollama_version", "calls", "cache_hits", "errors")},
                   "state": {k: state.get(k) for k in ("status", "error", "judge", "budget", "elapsed", "agent_name", "agent_url")},
                   "state_item_status": sorted({i["status"] for i in state["items"]}),
                   "state_macro": (state.get("results") or {}).get("macro_avg"),
                   "summary": state.get("summary"),
                   "per_type": {}, "item_diffs": [], "max_tool_calls": None}
            for name in sorted(set(theirs["per_type"]) | set(ours["per_type"])):
                t, o = theirs["per_type"].get(name, {}), ours["per_type"].get(name, {})
                rec["per_type"][name] = {"n": o.get("n"), "theirs": t.get("primary_mean"), "ours": o.get("primary_mean"),
                                         "their_ci": t.get("primary_ci95"), "our_ci": o.get("primary_ci95")}
            t_items = {r["id"]: r for r in theirs["items"]}
            for r in ours["items"]:
                t = t_items.get(r["id"])
                if t is None:
                    rec["item_diffs"].append({"id": r["id"], "why": "item absent from their results.json"})
                    continue
                if not close(r["primary"], t["primary"]):
                    rec["item_diffs"].append({"id": r["id"], "type": r["type"], "theirs": t["primary"], "ours": r["primary"],
                                              "their_metrics": t["metrics"], "our_metrics": r["metrics"]})
                elif any(r[k] != t[k] for k in ("trap", "missing", "abstained", "hallucinated_ids")):
                    rec["item_diffs"].append({"id": r["id"], "why": "flags differ", "theirs": {k: t[k] for k in ("trap", "missing", "abstained", "hallucinated_ids")},
                                              "ours": {k: r[k] for k in ("trap", "missing", "abstained", "hallucinated_ids")}})
                if t.get("trace") != r.get("trace"):
                    rec["item_diffs"].append({"id": r["id"], "why": "trace in results.json differs from trace in the predictions file"})
            calls = [(p.get("trace") or {}).get("tool_calls") for p in preds]
            rec["max_tool_calls"] = max([c for c in calls if isinstance(c, (int, float))], default=None)
            rec["tool_calls"] = {p["id"]: (p.get("trace") or {}).get("tool_calls") for p in preds}
            rec["abstained"] = sorted(p["id"] for p in preds if p.get("abstain"))

            if args.mode == "replay":
                rec["judge_lookups"] = len(judge.decisions)
                rec["judge_misses"] = len(judge.misses)
                rec["miss_examples"] = judge.misses[:3]
                rec["recorded_decisions"] = len(theirs.get("judge_decisions") or [])
                rec["recorded_unused"] = len(judge.table) - len(judge.used)
            else:
                rec["our_judge"] = real_judge.info()
                their_tab = {key(d["kind"], d["inputs"]): d["result"] for d in theirs.get("judge_decisions") or []}
                agree = {"claim_support": [0, 0], "text_equiv": [0, 0], "followup_score": [0, 0]}
                diffs = []
                for d in judge.decisions:
                    tr = their_tab.get(key(d["kind"], d["inputs"]))
                    if tr is None:
                        continue
                    if d["kind"] == "claim_support":
                        same = tr.get("label") == d["result"].get("label")
                    elif d["kind"] == "text_equiv":
                        same = tr.get("equivalent") == d["result"].get("equivalent")
                    else:
                        same = all(tr.get(k) == d["result"].get(k) for k in ("specific", "grounded", "novel"))
                    agree[d["kind"]][0] += same
                    agree[d["kind"]][1] += 1
                    if not same:
                        diffs.append({"kind": d["kind"], "theirs": tr, "ours": d["result"],
                                      "inputs": {k: (v[:160] if isinstance(v, str) else v) for k, v in d["inputs"].items() if k != "passage"}})
                rec["decision_agreement"] = agree
                rec["decision_diffs"] = diffs
            report.append(rec)

            flag = "MATCH" if close(rec["their_macro"], rec["our_macro"], 5e-5) and not rec["item_diffs"] else "DIFF"
            extra = (f" lookups={rec['judge_lookups']} misses={rec['judge_misses']} unused={rec['recorded_unused']}"
                     if args.mode == "replay" else f" agreement={rec['decision_agreement']}")
            print(f"{split:<9} {run_dir.name}  theirs={rec['their_macro']:.4f} ours={rec['our_macro']:.4f} {flag}"
                  f"  item_diffs={len(rec['item_diffs'])}{extra}", flush=True)
            Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {args.out}: {len(report)} runs")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
