# What the simulator actually does

Written for a reader who wants to judge the evidence without reading Python.

## The question it answers

The book claims six ratios identify parts that are about to cause trouble. That
claim can be argued about forever on real data, because on real data you never
see what would have happened if the buyer had done something else. In a
simulation you can. You run the same part, with the same demand, through
different buying rules, and compare.

That is the whole design. Everything else is bookkeeping.

## What gets built

**Plants.** 300 of them. Each has a supplier with one constrained resource — a
furnace, a machining cell — and a catalog of purchased parts competing for it.
Plant size, part count, demand levels and supplier behavior are drawn from
fixed distributions, so the population spans the quiet and the desperate.

**Parts.** About 3,300 across the 300 plants. Each has its own demand mean and
variability, its own minimum lot, its own quoted lead time.

**Ten years of days.** 1,200 days of warm-up, thrown away, so nothing depends on
how the shelves happened to be stocked on day one. Then 3,600 measured days.

## The one design decision that matters

**Lead time is not drawn from a distribution. It emerges.**

Most supply chain simulations sample a lead time: "this order took 54 days." That
builds the answer into the question, because the lead time cannot then respond to
load. Here the supplier is a queue with finite hours. Orders arrive, wait behind
other orders, get set up, get run. If the catalog asks for more hours than the
constraint has, the queue grows and lead times stretch on their own.

This is why the simulation can say anything about utilization at all. Nobody told
it that 85% is a wall. The wall is what the queue does.

## The three buyers

The same parts, the same demand, the same supplier. Only the buying rule changes.

| Buyer | Lead time it plans on | Buffer it holds |
|---|---|---|
| **A** | the quoted one | `sigma_d x sqrt(L)` — the common formula |
| **B** | the quoted one | the correct formula, including lead-time variance |
| **C** | the one it measured | the correct formula |

A is the typical planner. B isolates the formula error. C is the book's method.
Because all three see identical demand — the same random numbers, deliberately —
any difference in outcome is caused by the rule and nothing else.

## What comes out

Three CSV files, one row per part per buyer: every input, every one of the six
numbers, the service achieved, the stock held, the lead time that emerged.

`analyze.py` then asks one question of each number: **does it separate the parts
that got into trouble from the parts that did not?** The answer is an AUC — the
probability that a troubled part scores worse than a healthy one. 0.50 is a coin
toss. 1.00 is perfect.

Each number is scored against the specific failure it claims to predict, not
against trouble in general. Number 2 claims published dates are fiction, so it is
scored against the service a part loses by trusting the published date. Number 6
claims to say whether capacity or smoothing is the better fix, so it is scored
against which one actually helped more when both were tried.

Each is also scored against the ordinary attributes a planner already has —
annual volume, quoted lead time, demand variability. A number that cannot beat
annual volume is not earning its place.

## What it does not model

Machine breakdowns. Rework and scrap. Expediting. Multi-tier networks.
Engineering changes. Correlated failures across parts that share a supplier —
which the book itself flags as the gap that matters most.

These are mechanism checks. They show that the stated cause produces the stated
effect in a world where nothing else is going on. They are not a forecast of what
any particular plant will save.

## How to check it yourself

```bash
pip install -r requirements.txt
python simulate.py --plants 300 --out out300    # about 15 minutes
python analyze.py  --out out300                 # seconds
```

The CSVs from the run reported in the book are already in `out300/`, so you can
run `analyze.py` first and see the table before committing to the simulation. If
the two disagree, the code is right and the book is wrong.
