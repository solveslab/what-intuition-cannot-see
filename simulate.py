#!/usr/bin/env python3
"""
simulate.py — validation harness for the six numbers.

Companion code for "What Intuition Cannot See: A Plan For Every Purchased
Part, and the physics of the factory you do not own."

WHAT THIS IS

Chapter 0 closes with a section reporting how the six numbers behave on a
simulated catalog. This script is that simulation. It is published so the
claims in that section can be checked rather than believed.

THE ONE DESIGN RULE

Lead time is never drawn from a distribution.

That rule is the whole point. If lead times are sampled, then sigma_L is a
number the author chose, and Number 6 — which measures the share of buffer
variance owed to lead-time variability — is being tested against its own
input. Instead a shared, finite-capacity supplier with real changeovers
serves 6 to 16 part numbers. Orders queue at it. A part's lead time, its
mean AND its variance, is whatever falls out of that queue.

Nothing in the buyer reads a generator parameter. Every quantity the buyer
acts on is estimated from observed history over rolling windows, the way a
planner with a record would estimate it. Two of the scored numbers are the
exception, and they are scored, not acted on: Number 1 is the resource's
utilization against its true available hours, and Number 3's recharge rate
uses the part's true production rate. Both stand in for a ground truth a
planner would have to estimate; neither feeds an order.

USAGE

    python simulate.py                    # default: 300 plants, all policies
    python simulate.py --plants 1000      # a larger run; the book reports 300
    python simulate.py --help

Outputs CSV to out/ and prints the summary tables.

Requires: numpy, pandas.
"""
from __future__ import annotations

import argparse
import math
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# ----------------------------------------------------------------------------
# Parameters. Every one of these is a generator setting. The buyer never sees
# them; it only sees the demand and the receipts that result.
# ----------------------------------------------------------------------------

WARMUP_DAYS = 1200        # discarded before any measurement
MEASURED_DAYS = 3600      # measurement window
TOTAL_DAYS = WARMUP_DAYS + MEASURED_DAYS

Z_SERVICE = 1.645         # anchor service level, 95th percentile
LT_WINDOW = 30            # receipts retained for the lead-time estimate
SATURATED_RHO = 0.995     # plants at or above this are excluded from scoring

POLICIES = {
    "A": "quoted L, sigma_d*sqrt(L)",      # what most planners do
    "B": "quoted L, correct sigma_LT",     # right formula, wrong lead time
    "C": "measured L_eff, correct sigma_LT",  # the book
}


@dataclass
class Part:
    """One purchased part at one plant."""
    mu: float             # mean daily demand
    cv: float             # demand coefficient of variation
    rate: float           # units the supplier produces per hour
    changeover: float     # hours lost switching to this part
    qmin: float           # minimum lot
    review: int           # days between order releases
    transit: int          # fixed transit days
    quoted: float         # the lead time the supplier publishes

    # buyer state
    on_hand: float = 0.0
    backorder: float = 0.0
    on_order: float = 0.0

    # rolling estimators, fed from day 0 — the buyer's own record
    dem_window: int = 20
    dem: list = field(default_factory=list)
    lts: list = field(default_factory=list)

    # measurement accumulators, post-warmup only
    m_dem: list = field(default_factory=list)
    m_lt: list = field(default_factory=list)
    m_ord: list = field(default_factory=list)
    m_since: list = field(default_factory=list)   # demand preceding each order
    demand_total: float = 0.0
    filled_total: float = 0.0
    short_days: int = 0
    oh_sum: float = 0.0
    oh_n: int = 0
    busy_hours: float = 0.0
    since_review: float = 0.0


def make_plant(rng: np.random.Generator, capacity_mult: float, cv_mult: float):
    """Build one plant: a shared resource and the parts that run on it."""
    n = int(rng.integers(6, 17))
    target_rho = 0.55 + rng.random() * 0.43

    parts = []
    load = 0.0
    for _ in range(n):
        mu = 20.0 * math.exp(rng.random() * 4.0)         # 20 .. 1100 per day
        cv = (0.20 + rng.random() * 0.80) * cv_mult
        rate = 30.0 * math.exp(rng.random() * 3.2)       # units per hour
        changeover = 0.3 + rng.random() * 5.0            # hours
        review = int(rng.integers(1, 21))
        transit = int(rng.integers(2, 32))
        # lot minimum drawn so coverage spans 0.3 .. 10, straddling the
        # book's threshold of 3.0 in both directions
        coverage = math.exp(math.log(0.3) + rng.random() * (math.log(10.0) - math.log(0.3)))
        qmin = mu * review / coverage

        p = Part(mu=mu, cv=cv, rate=rate, changeover=changeover, qmin=qmin,
                 review=review, transit=transit, quoted=transit + 1.0)
        p.dem_window = min(120, max(20, 4 * review))
        p.on_hand = mu * (transit + review) * 1.5
        parts.append(p)
        load += mu / rate + changeover / review

    hours = max(1.0, load / target_rho) * capacity_mult
    return parts, hours


def lognormal_demand(rng, mu, cv):
    """Demand draw. Lognormal with a fixed standard-normal stream, so that
    changing cv does not change the random sequence and every counterfactual
    is paired part-for-part."""
    s2 = math.log(1.0 + cv * cv)
    return mu * math.exp(math.sqrt(s2) * rng.standard_normal() - 0.5 * s2)


def run_plant(seed, policy, capacity_mult=1.0, cv_mult=1.0):
    """Simulate one plant for TOTAL_DAYS and return one row per part."""
    rng = np.random.default_rng(seed)
    parts, hours = make_plant(rng, capacity_mult, cv_mult)
    n = len(parts)

    # open orders at the supplier: (remaining_work, original_qty, day_placed)
    queue = [[] for _ in range(n)]
    # in-transit arrivals, keyed by arrival day
    arrivals = [dict() for _ in range(n)]
    busy_total = 0.0
    rotation = 0

    for day in range(TOTAL_DAYS):
        measuring = day >= WARMUP_DAYS

        # ---- receipts -------------------------------------------------
        for i, p in enumerate(parts):
            qty = arrivals[i].pop(day, 0.0)
            if qty:
                p.on_hand += qty
                p.on_order = max(0.0, p.on_order - qty)

        # ---- demand ---------------------------------------------------
        for p in parts:
            d = lognormal_demand(rng, p.mu, p.cv)
            p.dem.append(d)
            if len(p.dem) > p.dem_window:
                p.dem.pop(0)
            p.since_review += d

            want = d + p.backorder
            give = min(want, p.on_hand)
            p.on_hand -= give
            p.backorder = want - give

            if measuring:
                p.m_dem.append(d)
                p.demand_total += d
                p.filled_total += min(d, give)
                if give < d - 1e-9:
                    p.short_days += 1
                p.oh_sum += p.on_hand
                p.oh_n += 1

        # ---- review and order -----------------------------------------
        for i, p in enumerate(parts):
            if day % p.review or len(p.dem) < 2:
                continue

            # everything below is estimated from the buyer's own history
            dbar = float(np.mean(p.dem))
            dvar = float(np.var(p.dem))          # population variance

            if len(p.lts) >= 5:
                lm = float(np.mean(p.lts))
                lsd = float(np.std(p.lts))
            else:
                lm, lsd = p.quoted, 0.0

            if policy == "A":
                l_use = p.quoted
                sig_lt = math.sqrt(dvar) * math.sqrt(l_use)
            elif policy == "B":
                l_use = p.quoted
                sig_lt = math.sqrt(l_use * dvar + dbar * dbar * lsd * lsd)
            else:  # C — the book
                l_use = lm
                sig_lt = math.sqrt(l_use * dvar + dbar * dbar * lsd * lsd)

            up_to = dbar * (l_use + p.review) + Z_SERVICE * sig_lt
            position = p.on_hand - p.backorder + p.on_order
            qty = up_to - position

            if qty <= 1e-9:
                p.since_review = 0.0
                continue

            qty = math.ceil(qty / p.qmin) * p.qmin
            queue[i].append([qty, qty, day])
            p.on_order += qty
            if measuring:
                p.m_ord.append(qty)
                p.m_since.append(p.since_review)
            p.since_review = 0.0

        # ---- the supplier ----------------------------------------------
        left = hours
        for k in range(n):
            if left <= 1e-9:
                break
            i = (rotation + k) % n
            p = parts[i]
            if not queue[i]:
                continue
            if left < p.changeover:
                break
            left -= p.changeover
            if measuring:
                busy_total += p.changeover
                p.busy_hours += p.changeover

            while queue[i] and left > 1e-9:
                order = queue[i][0]
                can_make = left * p.rate
                made = min(order[0], can_make)
                order[0] -= made
                left -= made / p.rate
                if measuring:
                    busy_total += made / p.rate
                    p.busy_hours += made / p.rate
                if order[0] <= 1e-9:
                    arr = day + p.transit
                    arrivals[i][arr] = arrivals[i].get(arr, 0.0) + order[1]
                    lt = float(arr - order[2])
                    p.lts.append(lt)
                    if len(p.lts) > LT_WINDOW:
                        p.lts.pop(0)
                    if measuring:
                        p.m_lt.append(lt)
                    queue[i].pop(0)
                else:
                    break
        rotation = (rotation + 1) % n

    # ---- measure -------------------------------------------------------
    rho = busy_total / (hours * MEASURED_DAYS)
    rows = []
    for i, p in enumerate(parts):
        if len(p.m_dem) < 200 or len(p.m_lt) < 20 or len(p.m_ord) < 15:
            continue

        dbar = float(np.mean(p.m_dem))
        dvar = float(np.var(p.m_dem))
        lm = float(np.mean(p.m_lt))
        lsd = float(np.std(p.m_lt))
        ovar = float(np.var(p.m_ord))

        # The six. Two differ from the book's definitions, by design and
        # on the record: no2 uses the measured lead time over the quoted
        # one rather than the realized receipt interval over the published
        # one, and the buffer's variance term carries the lead time alone
        # where the book carries the lead time plus the review interval.
        # README.md, 'Where this code and the book differ', has the sizes.
        no2 = lm / p.quoted
        var_lt = lm * dvar + dbar * dbar * lsd * lsd
        no6 = (dbar * dbar * lsd * lsd) / var_lt if var_lt > 0 else 0.0
        buffer_units = Z_SERVICE * math.sqrt(var_lt)

        # recharge rate: this part's fair share of the resource's idle capacity,
        # on top of what it currently consumes
        k_rate = dbar + p.rate * hours * (1.0 - rho) / len(parts)
        r_days = buffer_units / (k_rate - dbar) if (k_rate - dbar) > 1e-9 else float("inf")
        no3 = r_days / p.review
        no4 = (dbar * p.review) / p.qmin

        # Chen et al. order-up-to floor. W is the number of demand
        # observations the forecast averages — NOT the review interval.
        w = float(p.dem_window)
        floor = 1.0 + 2.0 * (lm / w) + 2.0 * (lm / w) ** 2
        amp = ovar / (dvar * p.review) if dvar > 0 else 0.0
        no5 = amp / floor if floor > 0 else 0.0

        # does the order still carry demand information?
        # A constant order stream carries NO demand information: the
        # correlation is undefined, but the answer is zero, not unknown.
        # Keep the reason, so the analysis can tell "decoupled" from
        # "not enough data to say".
        if len(p.m_ord) <= 20:
            ordcorr, ordstate = float("nan"), "too_few"
        elif np.std(p.m_ord) <= 1e-9:
            ordcorr, ordstate = float("nan"), "constant_order"
        elif np.std(p.m_since) <= 1e-9:
            ordcorr, ordstate = float("nan"), "constant_demand"
        else:
            ordcorr = float(np.corrcoef(p.m_ord, p.m_since)[0, 1])
            ordstate = "ok"

        rows.append(dict(
            plant=seed, part=i, policy=policy, rho=rho,
            no1=rho, no2=no2, no3=no3, no4=no4, no5=no5, no6=no6,
            ord_state=ordstate,
            fill=p.filled_total / p.demand_total if p.demand_total else 1.0,
            short_frac=p.short_days / p.oh_n,
            avg_on_hand=p.oh_sum / p.oh_n,
            L_mean=lm, L_sd=lsd, d_mean=dbar, d_sd=math.sqrt(dvar),
            qmin=p.qmin, review=p.review, quoted=p.quoted,
            amp_raw=amp, amp_floor=floor, buffer=buffer_units,
            R_days=r_days, forecast_window=w, ord_corr=ordcorr,
        ))
    return rows


def run(n_plants, policies, capacity_mult=1.0, cv_mult=1.0, base_seed=12345):
    """Run n_plants under each policy. The seed is a pure function of the
    plant index, so every policy and every counterfactual sees a
    byte-identical plant and a byte-identical demand stream."""
    out = []
    for p in range(n_plants):
        seed = base_seed + 7919 * p
        for pol in policies:
            out.extend(run_plant(seed, pol, capacity_mult, cv_mult))
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------
# Reporting
# ----------------------------------------------------------------------------

def auc(score, label):
    """Probability a positive case scores higher than a negative one."""
    score = np.asarray(score, dtype=float)
    label = np.asarray(label, dtype=bool)
    ok = np.isfinite(score)
    score, label = score[ok], label[ok]
    n1, n0 = label.sum(), (~label).sum()
    if n1 < 10 or n0 < 10:
        return float("nan")
    ranks = pd.Series(score).rank().values          # ties get mid-ranks
    return float((ranks[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plants", type=int, default=300,
                    help="number of plants (book reports 1100)")
    ap.add_argument("--out", default="out", help="output directory")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    print(f"running {args.plants} plants x 3 policies ...")
    base = run(args.plants, ["A", "B", "C"])
    base.to_csv(f"{args.out}/baseline.csv", index=False)

    print("running counterfactual: supplier capacity +15% ...")
    cap = run(args.plants, ["C"], capacity_mult=1.15)
    cap.to_csv(f"{args.out}/capacity.csv", index=False)

    print("running counterfactual: demand variability -15% ...")
    smo = run(args.plants, ["C"], cv_mult=0.85)
    smo.to_csv(f"{args.out}/smoothing.csv", index=False)

    c = base[(base.policy == "C") & (base.rho < SATURATED_RHO)].copy()
    print(f"\nparts simulated: {len(base[base.policy=='C'])}, "
          f"stable: {len(c)}")

    # --- policy comparison (Chapter 0, 'the method against common practice')
    print("\n=== THREE BUYERS, IDENTICAL PLANTS AND DEMAND ===")
    print(f"{'buyer':<34}{'below 95% service':>20}{'days of cover':>16}")
    stable = set(zip(c.plant, c.part))
    for pol in "ABC":
        d = base[(base.policy == pol)]
        d = d[[k in stable for k in zip(d.plant, d.part)]]
        cover = (d.avg_on_hand / d.d_mean).median()
        print(f"{pol + ' - ' + POLICIES[pol]:<34}"
              f"{100 * (d.fill < 0.95).mean():>19.1f}%{cover:>16.1f}")

    # --- the six against their own outcomes
    cap_c = cap.set_index(["plant", "part"])
    smo_c = smo.set_index(["plant", "part"])
    ci = c.set_index(["plant", "part"])
    common = ci.index.intersection(cap_c.index).intersection(smo_c.index)
    ci, cap_c, smo_c = ci.loc[common], cap_c.loc[common], smo_c.loc[common]
    d_cap = ci.buffer - cap_c.buffer
    d_smo = ci.buffer - smo_c.buffer
    capacity_wins = (d_cap > d_smo).values

    print("\n=== EACH NUMBER AGAINST THE OUTCOME IT CLAIMS ===")
    print(f"{'number':<26}{'AUC':>7}   outcome")
    tests = [
        ("1 - utilization", ci.no1.values, (ci.no2 > 2.0).values,
         "lead time > 2x published"),
        ("4 - lot coverage", -ci.no4.values,
         ((ci.ord_corr < 0.5) | (ci.ord_state == "constant_order")).values,
         "order signal decoupled from demand"),
        ("6 - lead-time share", ci.no6.values, capacity_wins,
         "capacity beats demand smoothing"),
    ]
    for name, score, label, desc in tests:
        print(f"{name:<26}{auc(score, label):>7.3f}   {desc}")

    print("\n=== NUMBER 6: WHICH INVESTMENT HELPS? ===")
    print(f"{'No.6 band':<14}{'n':>7}{'capacity cuts':>16}"
          f"{'smoothing cuts':>17}{'capacity wins':>16}")
    for lo, hi in [(0, .25), (.25, .5), (.5, .75), (.75, 1.01)]:
        m = (ci.no6 >= lo) & (ci.no6 < hi)
        if m.sum() < 30:
            continue
        print(f"{f'{lo:.2f} - {hi:.2f}':<14}{m.sum():>7}"
              f"{100 * (d_cap[m] / ci.buffer[m]).median():>15.1f}%"
              f"{100 * (d_smo[m] / ci.buffer[m]).median():>16.1f}%"
              f"{100 * capacity_wins[m.values].mean():>15.0f}%")
    print(f"\nAUC, No.6 predicting capacity beats smoothing: "
          f"{auc(ci.no6.values, capacity_wins):.3f}")
    print(f"\nwrote {args.out}/baseline.csv, capacity.csv, smoothing.csv")


if __name__ == "__main__":
    main()
