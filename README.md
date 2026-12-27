# What Intuition Cannot See — validation repository

The simulator behind the validation section ("What these six have been tested against") of *What Intuition Cannot See: A Plan For Every
Purchased Part, and the physics of the factory you do not own* (Dr. Ruben Favela).

Everything the chapter claims is produced by the code here. If a figure in the
book disagrees with what this repository prints, the repository is right and the
book is wrong — that is the point of publishing it.

## Companion workbook

`companion-workbook.xlsx` carries the six numbers for CF-7710 as live formulas.
The amber cells are the measured inputs; everything else recalculates from them.
It returns 0.94, 4.6, 3.3, 1.5, 11.4 and 0.88 — none of the six holding, as
Chapter 0 reports. Number 5 reads "upper bound (batching)" rather than "fails",
because lot coverage below 3.0 caps what the amplification figure can mean. Change an input and watch which numbers move.

## What it does

`simulate.py` builds a population of plants, each with purchased parts drawn from
a fixed distribution, and runs every part for ten years of operating days under
three buying policies:

| Policy | Lead time used | Buffer formula |
|---|---|---|
| A | quoted | `sigma_d * sqrt(L)` — what most planners do |
| B | quoted | correct `sigma_LT` — right formula, wrong lead time |
| C | measured `L_eff` | correct `sigma_LT` — the method in this book |

Demand is lognormal from a fixed standard-normal stream, so a given seed
reproduces exactly. Lead time is not sampled: it emerges from a finite-capacity
queue at the supplier, which is why the simulation can say anything about
utilization at all. Warm-up is 1,200 days and is discarded; 3,600 days are
measured. Plants that saturate (rho >= 0.995) are excluded from the analysis.

## Start here

`WALKTHROUGH.md` explains what the simulator does and why, in plain language,
for readers who want to judge the evidence without reading Python.

## Running it

Python 3.9+, `numpy` and `pandas`. Nothing else.

```bash
pip install -r requirements.txt
python simulate.py --plants 300 --out out300     # about 15 minutes
python analyze.py  --out out300                  # seconds
python sweep.py    --plants 300 --out out_sweep  # about 70 minutes
```

## What it reproduces

`analyze.py` prints the book's validation table. On the default
300-plant run (3,315 parts simulated, 3,278 stable):

| Number | Tested against | Separation | Best ordinary attribute |
|---|---|---|---|
| 1 · Utilization | lead time past twice the published figure | 0.77 | 0.80 (quoted lead time) |
| 2 · Interval honesty | service cost of trusting the published date | 0.91 | 0.70 (annual volume) |
| 3 · Recovery time | the part running short | 0.74 | 0.74 (demand variability) |
| 4 · Lot coverage | the order ceasing to carry demand | 0.94 | 0.65 (demand variability) |
| 6 · Lead-time share | capacity beating demand smoothing | 0.97 | 0.72 (demand variability) |

Separation is the probability that a troubled part scores worse than a healthy
one. A part whose orders never vary is counted as decoupled, not as healthy: the
correlation is undefined there, and undefined means zero information, not good
news. 440 of the 3,278 stable parts are in that state because the supplier
minimum lot locks every order to the same quantity. Read the last column honestly: Number 3 ties the naive coefficient of
variation, and Number 1 does not beat the quoted lead time — though that
comparison is unfair, since the quoted lead time is the denominator of the
outcome being predicted. Number 5 is not in the table because it could not be
validated on one supplier tier. Measured as plant-level medians of amplification
as it comes out of the run against lead-time deviation, the correlation is 0.06;
hold utilization constant and it falls to -0.13, while utilization itself tracks
that same deviation at 0.80. Plant means give 0.85 and answer a different
question, so the aggregation matters.

`simulate.py` also prints the three-buyer comparison:

| Buyer | Below 95% service | Days of cover |
|---|---|---|
| A | 34.0% | 11.8 |
| B | 23.5% | 13.1 |
| C | 15.6% | 14.5 |

`sweep.py` runs buyers A and C across seven service settings, which is the
comparison behind "What these six have been tested against". Buyer A cannot be driven past 13.9 days of cover at any
setting and bottoms out at 20% of parts below 95% service; buyer C reaches 1.3%.
In the narrow band where both can operate the two are within half a point of
each other.

## What it does not model

Machine breakdowns, rework and scrap, expediting, multi-tier networks,
engineering changes, and correlated failures across parts that share a supplier.
The results are mechanism checks, not forecasts of what any particular plant
will save.

## Output

Three CSVs per run — `baseline.csv`, `capacity.csv`, `smoothing.csv` — one row
per part per policy, with every input and every computed number, so the analysis
can be redone without re-simulating.

## Where this code and the book differ

Two definitions here are not the ones the book prescribes, and both are stated
in Chapter 0 rather than left for a reader to discover.

- **Number 2** is computed as `mean measured lead time / quoted lead time`, not
  as the realized interval between receipts over the published interval. Same
  question, neighboring quantity.
- **The buffer** uses the lead time alone in its variance term where the book
  uses the effective lead time, `L + review`. In aggregate the buffers here are
  about 9% smaller (11.9% at the median).

Neither changes which number separates what. Number 6 reaches 0.95 against the
buffers this code actually builds; score the number and the counterfactual
buffers both on the effective lead time and it reaches about 0.98.
