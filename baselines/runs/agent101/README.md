# Agent101 run (qwen3.5:9b on Ollama, code-led pipeline)

An agent team's run on all four splits, made on 2026-12-16 on the team's server (one A100 40 GB, Ollama 0.40.16) and received on 2026-12-18. The archive held the agent's code, 20 console runs (each test split 4 times, each dev split 6 times), and the four prediction files the team submitted, one per split. We checked the archive, rescored every run, and read the agent's code. Every reported score held.

## What is here

| Files | Run | SHA-256 of the predictions |
|---|---|---|
| `../agent101_test.preds.jsonl`, `../agent101_test.results.json` | main test, `20261216-171802-591d` | `95b72a5eeea84bfd7f0d4a44e16696ae14842c56c4a74fd69907447c996b5021` |
| `../hard_agent101_test.preds.jsonl`, `../hard_agent101_test.results.json` | hard test, `20261216-172623-52cc` | `0a8c266af607b3dd088c7fff3ab90a753c4e686daafcefe9d00099f2b8f13834` |

The predictions are the team's files, unchanged. Each `results.json` is their console's scoring, kept as it is for every row on the leaderboard. `verify/` has the scripts behind the checks below.

## Scores

| Split | Items | Find papers | Table | Citations | Claims | Follow-up | Traps | Macro |
|---|---|---|---|---|---|---|---|---|
| Main test | 30 | 0.80 | 0.71 | 1.00 | 0.88 | 0.82 | 1.00 | 0.87 |
| Hard test | 15 | 0.92 | 0.61 | 1.00 | 0.99 | 0.89 | 1.00 | 0.90 |
| Main dev, self-reported | 10 | 0.90 | 0.75 | 1.00 | 1.00 | 0.82 | 1.00 | 0.91 |
| Hard dev, self-reported | 5 | 0.91 | 0.78 | n/a | 1.00 | n/a | 1.00 | 0.92 |

No run cited an ID outside the corpus. For each test split the team submitted the run closest to its four-run mean, not its best: main 0.868 in a range of 0.863 to 0.881, hard 0.902 in a range of 0.891 to 0.905.

## What we checked (2026-12-18)

1. **Archive against its manifest.** All 97 files under `code/` and the four submitted prediction files match the manifest's SHA-256 values, and each submitted file is identical to the copy inside its run folder. Two gaps: the archive's own hash differs from the one in the manifest, and `report/Report.pdf`, which the archive's file list names, isn't in it. Neither touches the runs.
2. **Rescore of all 20 runs.** `verify/rescore.py --mode replay` recomputes every deterministic metric from the prediction files with this repository's scorer and our corpus build (checksums `2f1b5a2f8a4cc589` and `27a806089e549c3a`, the same as theirs). Where the scorer needs a judge decision, it looks up the one recorded in the team's `results.json` by its exact input. All 551 lookups hit, so their scorer judged the same passages ours builds. All 270 item scores and all 20 macro averages matched theirs.
3. **Judge decisions again, on our machine.** `verify/rescore.py --mode judge` asked `qwen3.5:9b` (the same digest, prompt versions, and Ollama 0.40.16) for every judge decision in the four submitted runs. 117 of 120 decisions came out the same. Main dev and hard dev matched in all 27. Hard test matched in 37 of 38: one follow-up question in hfu-01 scored lower here, which gives 0.891 against their 0.902. Main test matched in 53 of 55: one table cell in ct-05 was judged wrong here, and one follow-up question in fu-01 scored higher, which gives 0.868 against their 0.868 (0.8677 and 0.8683). Our 6 GB card runs the model partly on the CPU, and the Astra rows showed the same small drift between machines. As for every row, the leaderboard keeps the team's own decisions.
4. **Citation solver rerun.** The agent solves citation links in code, with no model, so it has to be repeatable. `verify/rerun_citations.py` ran the submitted `citations.py` on the 7 citation items. Its edges and tool-call counts were identical to the predictions in all 30 item-runs.
5. **Code read.** The agent reaches the corpus only through the four tools over HTTP. It opens no gold or task file and holds no item IDs, paper IDs, or answers. It imports `scoring/normalize.py` and two names from `scoring/score.py` to check its own quotes and numbers before answering. The rules allow that: the scorer is public and those functions need no gold.
6. **Reported figures.** The per-type scores, means, and ranges in the team's run index and write-up match the rescore (`verify/check_report_numbers.py`). The 20 runs ran back to back between 16:23 and 18:27 with no overlap, every item was answered, and each run's `state.json` and leaderboard entry agree with its `results.json`.

We didn't rerun the parts of the agent that use the model. A test run took the team 8 minutes on an A100, and our 6 GB card runs the 9B model partly on the CPU.

## What the row's note means

- **No tool budget.** The Claude rows had 15 tool calls per item. The team left the console's budget unset. The model's own loop stops at 15 calls, but the searches and metadata calls the code makes around it don't count against that. 21 of 30 main items and 11 of 15 hard items used more than 15 calls, with a maximum of 27 on main and 25 on hard. The rules set no budget, so this breaks none, but the rows aren't like for like.
- **Test splits were run during development.** Rule 5 says to tune on dev and report on test. An earlier version of the agent ran on both test splits on 2026-12-07, and the team's notes describe how it did on single test items and how the final version changed that: it answered the trap gc-10, and it abstained on gc-08 and hgc-03, which have answers. The final version then ran each test split four times. The code shows the same history: one comment names the keyword of test trap gc-10, and another quotes a table caption from a paper in test item ct-05. No test answer is in the agent, and the checks it added are general ones. The test scores still don't come from a split the developers hadn't seen.
- **The agent and the judge are the same model.** `qwen3.5:9b` wrote the claims and follow-up questions, and `qwen3.5:9b` judged them. The deterministic metrics (find papers, citations, traps, numeric and enum cells, quote matching) don't involve the judge.

The team disclosed all three: the budget setting and the shared model are in their environment notes, and the earlier test runs are in the sources of their write-up.

## Run the checks again

Extract the team's archive, then from the repository root, with both corpora built:

```
py baselines/runs/agent101/verify/verify_integrity.py <folder with manifest.md and the zip> <extracted zip>
py baselines/runs/agent101/verify/rescore.py --bench . --corpus-main corpus/papers.jsonl --corpus-hard corpus/hard/papers.jsonl --runs <extracted zip>/code/experiments/runs --mode replay --out replay.json
py baselines/runs/agent101/verify/check_report_numbers.py replay.json <extracted zip>/code/experiments/runs
py baselines/runs/agent101/verify/rerun_citations.py --bench . --agent <extracted zip>/code/my_agent --corpus-main corpus/papers.jsonl --corpus-hard corpus/hard/papers.jsonl --runs <extracted zip>/code/experiments/runs
```

`rescore.py --mode judge` runs the judge fresh in place of the replay and needs Ollama with `qwen3.5:9b`. The scripts only read the archive's files, except `rerun_citations.py`, which imports three of the agent's modules: read them first.
