"""Reads the CSVs written by simulate.py and prints the validation table
exactly as it appears in the book's validation section (Chapter 0, The Six Numbers).

    python simulate.py --plants 300 --out out300
    python analyze.py  --out out300
"""
import argparse, os
import numpy as np, pandas as pd

SATURATED_RHO = 0.995

def auc(score, label):
    """P(a troubled part scores worse than a healthy one). Ties get mid-ranks."""
    score = np.asarray(score, float); label = np.asarray(label, bool)
    if label.sum() == 0 or (~label).sum() == 0: return float("nan")
    r = pd.Series(score).rank().values
    n1 = label.sum(); n0 = len(label) - n1
    return (r[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="out300")
    a = ap.parse_args()
    base = pd.read_csv(os.path.join(a.out, "baseline.csv"))
    cap  = pd.read_csv(os.path.join(a.out, "capacity.csv"))
    smo  = pd.read_csv(os.path.join(a.out, "smoothing.csv"))

    piv = base.pivot_table(index=["plant","part"], columns="policy",
        values=["fill","rho","no1","no2","no3","no4","no6","d_mean","d_sd","quoted","ord_corr"],
        aggfunc="first")
    P = piv[piv[("rho","C")] < SATURATED_RHO]; idx = P.index
    # A part whose correlation is undefined for want of data, rather than
    # because its orders are lot-locked, cannot be scored either way. None
    # occur in out300/, but a custom sweep could produce them.
    cC = cap[cap.policy=="C"].set_index(["plant","part"]).reindex(idx)
    sC = smo[smo.policy=="C"].set_index(["plant","part"]).reindex(idx)
    bufC = base.set_index(["plant","part","policy"]).xs("C", level="policy").reindex(idx)["buffer"]
    capacity_wins = (((bufC - cC["buffer"]) / bufC) > ((bufC - sC["buffer"]) / bufC)).values
    cstate = base[base.policy == "C"].set_index(["plant","part"]).reindex(idx)
    decoupled_const = (cstate["ord_state"] == "constant_order") if "ord_state" in cstate else pd.Series(False, index=idx)
    # A correlation that is undefined for want of data cannot be scored either
    # way. None occur in out300/, but a custom sweep could produce them, and the
    # exclusion belongs to Number 4 alone rather than to all five outcomes.
    scoreable4 = (~cstate["ord_state"].isin(["too_few", "constant_demand"])).values \
        if "ord_state" in cstate else np.ones(len(idx), dtype=bool)

    print("\nstable parts analyzed: %d of %d\n" % (len(P), len(base[base.policy=="C"])))

    # the three ordinary attributes the chapter names as comparators
    alts = {"annual volume":      (P[("d_mean","C")] * 52).values,
            "quoted lead time":    P[("quoted","C")].values,
            "demand variability": (P[("d_sd","C")] / P[("d_mean","C")]).values}

    rows = [
      ("1 \u00b7 Utilization",      P[("no1","C")].values,
       (P[("no2","C")] > 2.0).values,              "lead time past twice the published figure"),
      ("2 \u00b7 Interval honesty", P[("no2","C")].values,
       ((P[("fill","C")] - P[("fill","B")]) > 0.02).values,
                                                   "service cost of trusting the published date"),
      ("3 \u00b7 Recovery time",    P[("no3","C")].values,
       (P[("fill","C")] < 0.95).values,            "the part running short"),
      # A constant order stream carries no demand information at all: the
      # correlation is undefined, and undefined here means zero, not healthy.
      ("4 \u00b7 Lot coverage",    -P[("no4","C")].values,
       ((P[("ord_corr","C")] < 0.5) | decoupled_const).values,
                                                   "the order ceasing to carry demand", scoreable4),
      ("6 \u00b7 Lead-time share",  P[("no6","C")].values,
       capacity_wins,                              "capacity beating demand smoothing"),
    ]
    print("%-22s %10s %10s  %-20s %s" % ("number","separation","best alt","best alt is","tested against"))
    print("-"*118)
    for row in rows:
        name, score, label, desc = row[:4]
        m = row[4] if len(row) > 4 else None          # Number 4 drops unscoreable parts
        if m is not None:
            score, label = score[m], label[m]
        s = auc(score, label)
        best = {k: max(auc(v[m] if m is not None else v, label),
                       1 - auc(v[m] if m is not None else v, label)) for k, v in alts.items()}
        bn = max(best, key=best.get)
        print("%-22s %10.3f %10.3f  %-20s %s" % (name, s, best[bn], bn, desc))
    print("\nBest alt is the highest any of annual volume, quoted lead time or demand")
    print("variability reaches on the same question. Note that for Number 1 the quoted")
    print("lead time is the denominator of the outcome, so it is entangled with it.")

if __name__ == "__main__":
    main()
