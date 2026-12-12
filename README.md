# fab-spares-opt

Spare-parts reorder policy optimization for a semiconductor line. Part demand
comes from **real yield-excursion events** in the public UCI SECOM dataset. Lead
times and costs are stated assumptions. Policies are compared in a
discrete-event Monte Carlo simulation.

The question is the one a fab's spares planner faces: *how many spare units
of each critical part should sit on the shelf, given that a tool waiting for a
part costs thousands of dollars an hour and the supplier needs two weeks?*

> **What is real and what is assumed.** SECOM records 1,567 production lots
> from a real semiconductor line (Jul–Oct 2008): 590 anonymized sensor
> readings and a pass/fail line test per lot. It does **not** record part
> replacements. Turning yield fails into spare-part demand takes four explicit
> assumptions (A1–A4 below). Each one is a parameter, and the sensitivity
> analysis measures how much the recommendation depends on it. Lead times and
> costs are synthetic inputs in [`configs/base.yaml`](configs/base.yaml).

## What I found

1. **The textbook service-level rule is far too lean for line-down costs.**
   A 95% Poisson service rule stocks 5/5/7 units. Over the three part
   families that costs **$2.31M a year**, almost all of it tools waiting for
   parts (18 tool-days a year). The cost-optimal base-stock levels, 8/9/13,
   cost **$147k a year** at a 99.98% fill rate. When an hour of downtime costs
   more than a year of holding the part, the target has to be cost, not a
   fill-rate percentage.
2. **The answer depends more on how fails are mapped to parts than on any
   cost input.** Moving the line-down cost from $1k to $20k an hour changes the
   best stock levels by at most 2 units, and keeping the base levels costs
   under $16k a year. Changing the data mapping moves them a lot: counting
   every fail lot as its own event (no merging) instead of merging fails less
   than 4 h apart would need 14/10/23 units. Keeping the base levels in that
   case costs **$2.4M a year**.
3. **The error is asymmetric, so a robust choice is cheap.** Overestimating
   demand wastes holding cost (at most $44k a year in these runs).
   Underestimating it means stockouts ($0.16M–$2.4M a year in these runs).
   The min-max policy **(11,12) / (11,13) / (20,25)** minimizes the
   *worst-case* regret over the mapping assumptions. In the base case it costs
   **$147k a year, the same as the base-case optimal base stock**. If a
   mapping assumption is wrong, its loss is capped at $82k a year. The
   base-case base-stock levels risk up to $2.49M, and the base-case (s,S)
   policy up to $1.18M. This is the policy I would recommend.
4. **Batching orders is worth about $22k a year; modeling clustering is
   not.** One-for-one replenishment places 142 purchase orders a year. A
   min-max (s,S) policy places 34, saving $21.7k ± 21.4k a year (95% CI, the
   upper end close to zero). SECOM fails cluster within hours, but once fails
   less than 4 h apart are merged, daily excursion counts are close to Poisson
   (dispersion index 1.13). Tuning on a Poisson model instead of
   resampling the real calendar costs only $4.3k ± 4.6k a year.

![policy comparison](docs/figures/policy_comparison.png)

## Results

Three part families (F1–F3), 2-year horizon after a 180-day warm-up, 500
replications. Parameters are chosen on one set of 500 replications and
scored on an independent set of 500, so the costs carry no optimization
bias. All policies see the same demand and lead-time draws (common random
numbers). Costs are expected $ per year summed over the three families. The
purchase price of consumed parts is excluded: every policy buys the same
parts in the long run.

| Policy | Stock levels F1 / F2 / F3 | Holding | Ordering | Line-down | **Total** | Fill rate | vs cost-optimal base stock |
|---|---|---|---|---|---|---|---|
| Cost-optimal (s,S) | (8,10) / (9,14) / (14,23) | $91k | $17k | $17k | **$126k** | 99.98% | −$21.7k ± 21.4k |
| Cost-optimal base stock | 8 / 9 / 13 | $68k | $71k | $8k | **$147k** | 99.98% | — |
| Base stock tuned on Poisson demand | 8 / 8 / 12 | $65k | $71k | $15k | **$152k** | 99.96% | +$4.3k ± 4.6k |
| Poisson 95% service rule | 5 / 5 / 7 | $34k | $71k | $2,203k | **$2,308k** | 96.0% | +$2,161k ± 158k |
| One spare on the shelf | 1 / 1 / 1 | $2k | $71k | $159,528k | **$159,602k** | 13.5% | — |

With one-unit demands, (s,S) and (s,Q) with Q = S − s are the same policy (a
test checks this), so one search covers both.

The cost curves are steep on the left and flat on the right. One unit too few
of F1 costs $16k a year; one too many costs $3k. That is the asymmetry
behind finding 3.

![cost curves](docs/figures/cost_curves.png)

## Sensitivity

One assumption at a time, everything else at the base case. For each setting
the base-stock levels are re-optimized (TUNE), and the regret of keeping the
base-case levels 8/9/13 is measured on the same TEST replications (paired,
95% t-interval).

![sensitivity](docs/figures/sensitivity.png)

| Assumption | Setting | Best levels F1/F2/F3 | Regret of keeping 8/9/13 ($/yr) |
|---|---|---|---|
| Base case | — | 8 / 9 / 13 | 0 |
| A2 share of excursions that use a part | 0.25 | 6 / 6 / 9 | 22k ± 2k |
| | 0.75 | 10 / 11 / 16 | 161k ± 33k |
| | 1.0 | 11 / 13 / 20 | 1,459k ± 122k |
| A1 merge window | 0 h | 14 / 10 / 23 | 2,433k ± 208k |
| | 1 h | 13 / 9 / 17 | 849k ± 106k |
| | 12 h | 7 / 6 / 9 | 16k ± 2k |
| | 24 h | 3 / 5 / 7 | 44k ± 2k |
| A3 family attribution | uniform | 10 / 9 / 12 | 40k ± 17k |
| Demand process | Poisson | 8 / 8 / 12 | 2k ± 2k |
| Lead time median | 7 d | 6 / 6 / 9 | 18k ± 3k |
| | 28 d | 12 / 13 / 19 | 1,145k ± 159k |
| Lead time CV | 0.25 | 8 / 9 / 13 | 0 |
| | 1.0 | 10 / 10 / 14 | 21k ± 18k |
| Line-down cost | $1k/h | 7 / 8 / 12 | 3k ± 2k |
| | $20k/h | 9 / 11 / 14 | 15k ± 18k |
| Holding rate | 15%/yr | 8 / 10 / 14 | 0 ± 2k |
| | 35%/yr | 8 / 9 / 13 | 0 |

### A robust choice over the mapping assumptions

The four policies below are scored under each data-mapping assumption
(A1–A3). Regret is measured against the best (s,S) policy for that assumption,
which includes every base-stock level. Robust policies are chosen on the
TUNE replications to minimize the worst-case regret, and scored on TEST
(paired, 95% t-interval, $k per year summed over F1–F3).

| Assumption | Setting | Base-case base stock 8 / 9 / 13 | Base-case (s,S) (8,10) / (9,14) / (14,23) | Robust base stock 12 / 12 / 20 | **Robust (s,S) (11,12) / (11,13) / (20,25)** |
|---|---|---|---|---|---|
| Base case | — | 22 ± 21 | 0 | 54 ± 21 | **22 ± 21** |
| A2 share using a part | 0.25 | 29 ± 6 | 25 ± 6 | 69 ± 6 | **55 ± 6** |
| | 0.75 | 210 ± 37 | 112 ± 37 | 63 ± 13 | **13 ± 14** |
| | 1.0 | 1,545 ± 126 | 921 ± 129 | 81 ± 10 | **20 ± 11** |
| A1 merge window | 0 h | 2,492 ± 210 | 1,178 ± 150 | 121 ± 26 | **74 ± 26** |
| | 1 h | 888 ± 107 | 316 ± 63 | 54 ± 13 | **14 ± 13** |
| | 12 h | 31 ± 5 | 22 ± 6 | 70 ± 6 | **53 ± 6** |
| | 24 h | 52 ± 3 | 56 ± 3 | 91 ± 3 | **82 ± 3** |
| A3 attribution | uniform | 68 ± 20 | 2 ± 10 | 54 ± 7 | **24 ± 7** |
| **Worst case** | | 2,492 | 1,178 | 121 | **82** |
| Mean over settings | | 593 | 293 | 73 | **40** |

The robust (s,S) policy places one order of 1–2 units for F1 and F2 and
batches F3 into orders of 5. Its reorder points are 4, 3 and 8 units above
the base-case base stock's (7, 8, 12). In the base case it costs about the
same ($147.2k vs $147.3k a year), because fewer purchase orders offset the
extra holding. Robustness here costs only
the ~$22k a year that the base-case (s,S) policy would save if the base-case
mapping were exactly right.

* **Lead time is the other big lever.** If the true median lead time is 28
  days rather than 14, the base-case levels cost $1.1M a year more than
  necessary. A supplier lead-time history is the first real data I would add.
* **Cost inputs barely matter.** Line-down cost over a 20x range and holding
  rate over 15–35% move the best levels by at most 2 units, and none of the
  regrets is above $21k a year. Because each missing unit is so expensive,
  the optimum sits where stockouts have almost stopped, whatever the exact
  price of downtime.

## Data and the mapping assumptions

![demand events](docs/figures/demand_events.png)

| | Assumption | Base | Swept |
|---|---|---|---|
| A1 | Fail lots less than *w* hours apart are one excursion (one root cause) | *w* = 4 h → 71 excursions from 104 fail lots | 0, 1, 12, 24 h |
| A2 | Share of excursions fixed by swapping a spare part (the rest by recipe changes, adjustment or cleaning) | 0.5 | 0.25, 0.75, 1.0 |
| A3 | Part family charged: the 446 usable sensors (of 590; mostly-missing and constant ones dropped) are split into 3 contiguous column blocks; the excursion goes to the block whose sensors deviate most from passing lots (95th percentile of robust z-scores) | max-deviation block | uniform random |
| A4 | Each replacement uses one unit | 1 | — |

Under the base case this gives about 38, 36 and 68 replacements a year for
F1, F2 and F3. SECOM's sensors are anonymized, so F1–F3 are *sensor groups*,
not named parts, and their prices ($25k, $10k, $4k) are assumptions. A real
tool-to-part map and a maintenance log would replace A1–A3.

Demand over the 2-year horizon is generated by a **circular 7-day block
bootstrap** of the 91 SECOM days (keeps within-week clustering, gives every
day the same weight), then thinned with probability A2. A homogeneous
Poisson model with the same rate is the alternative.

## The model

* **Lead time** (synthetic): lognormal, median 14 days, CV 0.5 (mean 15.7
  days), drawn independently per order, so orders can cross.
* **Costs** (inputs): holding 25% of part cost per year; $500 per purchase
  order; $5,000 per hour a tool waits for a missing part. The 6-hour swap
  itself is the same for every policy and is not charged.
* **Policies** (continuous review, inventory position = on hand + on order −
  backorders): base stock (S−1, S); min-max (s, S); reorder point (s, Q).
* **Simulation**: event-driven, one family at a time. A demand takes a unit
  if one is on the shelf. Otherwise the tool waits, first come first served,
  for the next arrival. Time-weighted on-hand stock and waiting tools give
  holding and line-down cost.
* **Validation**: with Poisson demand and a fixed lead time the simulator
  reproduces Palm's theorem (on-hand, backorders and fill rate of a base-stock
  policy from the Poisson lead-time-demand distribution) within 3%, 8% and 1.5
  points (`tests/test_simulation.py`). Other tests cover unit conservation,
  FIFO with crossing orders, the warm-up, and the data checksums.

## Assumptions and limitations

* SECOM is a yield dataset, not a maintenance log: demand is **inferred**
  through A1–A4, and the costs and lead times are not from any fab. The
  findings are about how the decision behaves, not what a specific fab should
  stock.
* 91 days of history. Seasonal effects, tool ageing and trends cannot be
  seen. The bootstrap only reuses what happened in those 91 days.
* Families are independent: no shared budget, shelf space or common supplier.
* A waiting tool costs the full line-down rate. Partial capacity loss,
  rerouting to another tool and expediting are not modeled.
* Each missing part stops one tool. Two concurrent backorders count as two
  tools down.
* This project originally targeted the PHM Society 2018 ion-mill etch
  challenge data. Its official Google Drive link now returns 404, the NASA
  DASHlink mirror refused connections, and neither source states a license,
  so UCI SECOM (CC BY 4.0) was used instead.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
make install        # pinned versions (requirements-dev.txt)
make data           # UCI SECOM, 1.9 MB zip, SHA-256 checked, into data/raw/ (not committed)
make test           # 38 tests, ~3 s
make quick          # 20-replication smoke run, ~30 s, results/quick_*
make results        # README numbers: 500 replications, ~14 min on one core
make figures
```

## Repository layout

```
configs/base.yaml     mapping assumptions A1-A4, demand model, lead time, costs, simulation size
src/fabspares/
  data.py             SECOM download, checksums, loaders
  reliability.py      fail lots -> excursions -> part families; bootstrap / Poisson demand
  leadtime.py         lead-time distributions
  costs.py            holding / ordering / line-down cost
  policies.py         base stock, (s,S), (s,Q)
  simulation.py       event-driven inventory simulation
  analysis.py         CRN evaluation, grid search, comparison, sensitivity, minimax regret
scripts/              download_data, run_all (all CSVs), make_figures
results/              every CSV the README numbers come from
tests/                data, mapping, policies, simulator (incl. Palm's theorem), analysis, results
```

## Data license and citation

UCI SECOM is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The raw files are downloaded by `make data` and are not redistributed in this
repository; `results/` holds only derived statistics.

> McCann, M. & Johnston, A. (2008). SECOM [Dataset]. UCI Machine Learning
> Repository. https://doi.org/10.24432/C54305

## Tech stack

Python · NumPy · Pandas · SciPy · Matplotlib · pytest · inventory theory · discrete-event Monte Carlo simulation
