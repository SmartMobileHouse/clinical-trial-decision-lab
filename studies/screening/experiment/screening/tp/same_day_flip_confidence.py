"""Where do the changed answers sit? Added 2 December 2026 after a reader's question; exploratory, decided after the results.

The same-day repeat check (28 November) asked the two general models for a probability twice within the hour and counted an
answer as changed when the probability crossed 0.5. A reader asked whether those changes cluster near 0.5 (two close calls)
or also happen between confident answers. This script answers that from the two saved passes. No new request is sent.

"Confident" means a stated probability of 0.2 or lower, or 0.8 or higher. Ranges resample whole reviews, as elsewhere.
Writes same-day-flip-confidence.json. Usage: python same_day_flip_confidence.py"""
import json, random, statistics as st
from pathlib import Path
SRC = Path(__file__).resolve().parent
T = SRC.parents[2] / "screening-check/trialpanorama"
SEED, DRAWS = 20261122, 10000
rows = {}
for l in open(T / "final-corrected/sample.jsonl"):
    r = json.loads(l); rows[f'{r["review"]}|{r["pmid"]}'] = r
fams = sorted({r["review"] for r in rows.values()}); by = {f: [i for i, r in rows.items() if r["review"] == f] for f in fams}
rng = random.Random(SEED); DRAW = [[rng.choice(fams) for _ in fams] for _ in range(DRAWS)]

def load(path):
    sc = {}
    for l in open(SRC / path):
        p = json.loads(l); pr = (p.get("probabilities") or {}).get("included")
        if p.get("status", "ok") == "ok" and isinstance(pr, (int, float)) and 0 <= pr <= 1: sc[p["case_id"]] = pr
    return sc

conf = lambda p: p <= 0.2 or p >= 0.8
def ratio(num, den):
    """share with a range from resampling reviews; num and den are sets of paper ids"""
    f = lambda fl: (sum(1 for g in fl for i in by[g] if i in num), sum(1 for g in fl for i in by[g] if i in den))
    v = sorted(n / d for n, d in (f(d_) for d_ in DRAW) if d)
    return {"count": len(num), "of": len(den), "share": len(num) / len(den), "low": v[int(.025 * len(v))], "high": v[int(.975 * len(v)) - 1]}

# band edges: [0, 0.2], (0.2, 0.4), [0.4, 0.6], (0.6, 0.8), [0.8, 1]
BANDS = [("0.0-0.2", lambda p: p <= 0.2), ("0.2-0.4", lambda p: 0.2 < p < 0.4), ("0.4-0.6", lambda p: 0.4 <= p <= 0.6), ("0.6-0.8", lambda p: 0.6 < p < 0.8), ("0.8-1.0", lambda p: p >= 0.8)]
res = {"papers": len(rows), "definition": {"flip": "both passes valid and the probability crosses 0.5", "confident": "probability <= 0.2 or >= 0.8"}, "models": {}}
for m, fn in {"gpt": "llm_openai_prob.jsonl", "haiku": "llm_anthropic_prob.jsonl"}.items():
    a, b = load(f"same-day-a-prob/{fn}"), load(f"same-day-b-prob/{fn}")
    both = {i for i in rows if i in a and i in b}; flips = {i for i in both if (a[i] >= .5) != (b[i] >= .5)}
    sw = sorted(abs(a[i] - b[i]) for i in flips)
    near = lambda w: {i for i in flips if abs(a[i] - .5) <= w + 1e-9 and abs(b[i] - .5) <= w + 1e-9}
    one = {i for i in flips if conf(a[i]) or conf(b[i])}; two = {i for i in flips if conf(a[i]) and conf(b[i])}
    first_conf = {i for i in both if conf(a[i])}; first_mid = both - first_conf
    res["models"][m] = {
        "valid_pairs": len(both), "flips": len(flips),
        "flips_both_within_0.10_of_boundary": ratio(near(.10), flips), "flips_both_within_0.20_of_boundary": ratio(near(.20), flips),
        "flips_with_a_confident_pass": ratio(one, flips), "flips_between_two_confident_passes": ratio(two, flips),
        "swing_median": st.median(sw), "swing_max": sw[-1],
        "first_pass_confident": ratio(first_conf, both),
        "flip_rate_when_first_pass_confident": ratio(flips & first_conf, first_conf),
        "flip_rate_when_first_pass_not_confident": ratio(flips & first_mid, first_mid),
        "by_first_pass_probability": {k: {"flips": sum(1 for i in flips if t(a[i])), "papers": sum(1 for i in both if t(a[i]))} for k, t in BANDS},
        # the cut-offs were chosen after the results were seen and most stated probabilities are round numbers: show two other choices
        "first_pass_exactly_0.2_or_0.8": sum(1 for i in both if abs(a[i] - .2) < 1e-9 or abs(a[i] - .8) < 1e-9),
        "other_cutoffs": {name: (lambda c: {"first_pass_confident": ratio({i for i in both if c(a[i])}, both), "flip_rate_when_first_pass_confident": ratio({i for i in flips if c(a[i])}, {i for i in both if c(a[i])}),
                                             "flip_rate_when_first_pass_not_confident": ratio({i for i in flips if not c(a[i])}, {i for i in both if not c(a[i])}),
                                             "flips_between_two_confident_passes": sum(1 for i in flips if c(a[i]) and c(b[i]))})(c)
                          for name, c in (("below_0.2_or_above_0.8", lambda p: p < 0.2 - 1e-9 or p > 0.8 + 1e-9), ("0.1_or_lower_or_0.9_or_higher", lambda p: p <= 0.1 + 1e-9 or p >= 0.9 - 1e-9))},
    }
json.dump(res, open(SRC / "same-day-flip-confidence.json", "w"), indent=1)
for m, v in res["models"].items():
    print(m, "pairs", v["valid_pairs"], "flips", v["flips"], "| median swing", round(v["swing_median"], 3), "max", round(v["swing_max"], 2))
    for k in ("flips_both_within_0.10_of_boundary", "flips_both_within_0.20_of_boundary", "flips_with_a_confident_pass", "flips_between_two_confident_passes", "first_pass_confident", "flip_rate_when_first_pass_confident", "flip_rate_when_first_pass_not_confident"):
        c = v[k]; print(f'   {k:42s} {c["count"]:4d} of {c["of"]:4d} = {c["share"]:.1%} ({c["low"]:.1%} to {c["high"]:.1%})')
    print("   bands", v["by_first_pass_probability"], "| exactly 0.2 or 0.8:", v["first_pass_exactly_0.2_or_0.8"])
    for n, o in v["other_cutoffs"].items(): print("   ", n, {k: (f'{c["count"]}/{c["of"]} = {c["share"]:.1%}' if isinstance(c, dict) else c) for k, c in o.items()})
