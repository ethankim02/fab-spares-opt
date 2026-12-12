# fab-spares-opt

**How many spares of each part should a fab keep on the shelf?** This repo answers
that for a 48-tool fab by pricing what actually hurts, lost wafer output when a
tool group falls below the capacity it needs, and checks every answer in a
discrete-event simulator it was not tuned on. The demand-model question is also
tested on real spare-part demand data (2,674 parts).

![Seven stocking policies on the same simulated fab](docs/figures/benchmark.png)

**Headline results** (synthetic fab, 200 simulated 5-year runs per policy; real data in section 4)

- **Same spares budget, 75% less parts-driven downtime.** At the $2.98M that a "95% fill rate on
  every part" rule spends, re-allocating the same dollars cuts line-down cost caused by missing
  parts from $0.98M to $0.24M a year.
- **$796k a year cheaper in total** (± $167k, 95% CI) with the recommended $3.69M plan, and the bad
  years shrink: the worst 5% of runs cost $3.43M a year instead of $6.23M.
- **It survives a supplier disruption.** When new-buy lead times stretch 2.5× for a year, the
  fill-rate plan costs $11.7M a year and the recommended plan $3.5M. An earlier version of the
  planner failed this test because of a $3k consumable (section 6).
- **The textbook model is off by 44% for wear-out parts.** For the fill-rate plan the Poisson
  (Palm/METRIC) model predicts $4.66M a year of line-down cost; simulation measures $3.24M.
  Replacing Poisson with simulated resupply distributions brings the forecast to $3.26M.
- **On real demand, Poisson fails the other way.** Car spare parts (Hyndman et al. 2008) are
  lumpier than Poisson: plans promising 95% fill delivered 75%. A fitted negative binomial
  delivered 88%.

> The fab (tool counts, costs, part lives, lead times) is a plausible synthetic one; no company data
> is used. Every assumption is a CSV in `data/` and is swept in the sensitivity runs.

## The problem

A fab keeps spare pumps, RF generators, robots, chucks and boards so a failed tool
can be fixed in hours instead of waiting weeks for a repair or a new buy. Spares are
expensive (a reticle-stage motor here is $180k) and every one ties up capital. The
common practice is to give each part a service target, such as "95% of requests filled
from stock". That treats a $3k edge ring for an etch group that has a spare tool the same
as a $25k board that stops a lithography scanner with no backup.

What a fab pays for is lost output, and that depends on the **tool group**, not the part:

```
line-down cost of group g = cost per hour × E[ tools down beyond the group's slack ]
```

Lithography and implant have no slack (every tool is a bottleneck); etch, CVD, PVD and
CMP can lose one tool without missing the plan; wet benches and metrology two.

## Approach

1. **Analytic planner (`metric.py`, `optimize.py`).** For each part, units in resupply
   (repair or new buy) follow from Palm's theorem; backorders are split among the groups
   that use the part; a group's down-tool distribution is the convolution of tools in
   repair and tools waiting for each of its parts, capped at the group size. Marginal
   analysis adds one spare at a time, always the best downtime saving per dollar, and
   stops when the next spare saves less than it costs to hold (20% of its price a year).
2. **Calibration (`calibrate.py`).** Palm's theorem assumes Poisson failures. Wear-out parts
   (edge rings, ion sources, showerheads, chucks) fail on a rough schedule, so the number in
   resupply is more regular than Poisson (variance/mean 0.52 to 0.85). The calibrated planner
   uses resupply distributions measured over 2,000 simulated fab-years, smoothed to their
   mean and variance.
3. **Simulator (`sim.py`).** Weibull lives that age only while the tool runs, lognormal repair
   and lead times, beyond-economic-repair units, swap time, first-come-first-served
   backorders, optional expediting and supplier disruption. Policies are compared on the same
   random failures (common random numbers), and calibration and evaluation use different seeds.
4. **Estimation from records (`fit.py`).** Weibull lives by maximum likelihood from censored
   and left-truncated work orders; lead times and repair turnaround from purchase orders. The
   CLI plans straight from those two exports.
5. **Supply-shock scenario (`ScenarioAnalytic`).** The recommended planner minimizes expected
   cost over normal supply (90%) and a disruption in which new-buy lead times double (10%). A
   shock hits every part at once, and a group's cost is linear in its down-tool distribution, so
   mixing the two scenarios' distributions gives the exact expected cost.
6. **Real-data backtest (`realdata.py`).** Fit on 33 months of demand for 2,674 car spare
   parts, replay the next 18 months, and compare the service delivered with the service promised.

Details and every simplification: [docs/model.md](docs/model.md).

## Results

### 1. Seven policies on the same fab

| Policy | Spares | Line-down /yr | Total /yr | vs fill rate 95% | Worst 5% of runs |
| --- | --- | --- | --- | --- | --- |
| Fill rate 95% on every part | $2.98M | $3.24M | $3.83M | | $6.23M |
| Criticality: 99% if it can stop a no-slack group, else 90% | $3.20M | $2.67M | $3.31M | −$522k ± 154k | $4.09M |
| METRIC (every waiting tool-hour costs) | $4.44M | $2.28M | $3.17M | −$668k ± 167k | $3.39M |
| Slack-aware, Poisson | $3.79M | $2.30M | $3.05M | −$780k ± 167k | $3.37M |
| Slack-aware, calibrated | $3.46M | $2.33M | $3.02M | −$815k ± 166k | $3.41M |
| **Slack-aware, calibrated, disruption-hedged (recommended)** | **$3.69M** | **$2.30M** | **$3.04M** | **−$796k ± 167k** | **$3.43M** |
| Slack-aware, calibrated, capped at $2.98M | $2.98M | $2.50M | $3.09M | −$740k ± 163k | $3.80M |

Even with unlimited spares the fab loses $2.25M a year to hands-on swap time; that is the floor.
The hedged plan is the calibrated plan plus a supply-shock scenario (section 6); in a normal year
it costs $19k more.

- **The plan lets some tools wait.** The slack-aware plans have more tool-hours waiting for parts
  than fill rate 95% (about 850 vs 539 a year) and still cost less, because the waiting happens in
  groups that have a spare tool. They move money out of metrology and wet-bench spares (−$135k)
  into lithography (+$355k), etch chucks and the vacuum, RF and robot parts several groups share.
- **It is insurance, not a free lunch.** The recommended plan pays about $142k a year more in
  holding cost, so in 30% of runs it costs slightly more. It wins big in the years when a scanner
  waits weeks for a part.
- **The model's forecast holds.** For the recommended plan the calibrated model predicts $2.31M a
  year of line-down cost; the simulator measures $2.30M.

All numbers: [results/summary.md](results/summary.md).

### 2. Downtime bought per dollar

![Frontier](docs/figures/frontier.png)

Lines are the calibrated model's forecast, dots are simulation (60 runs per point). With $2.5M of
spares the slack-aware plan loses $3.27M a year and METRIC $4.38M; the fill-rate rule needs about
$2.98M to do as well. Above $4M every method converges on the floor.

### 3. Where Poisson goes wrong in the fab

![Pipeline variance](docs/figures/pipeline_vmr.png)

Failures of wear-out parts are more regular than a Poisson process, so deep backorders are rarer
than METRIC expects. The Poisson planner over-buys ion sources (7 vs 4), edge rings (16 vs 10) and
chucks (7 vs 6); the calibrated planner gets about the same downtime for $320k less.

### 4. Real demand data: 2,674 car spare parts

The synthetic fab cannot test whether real spare-part demand looks like the model. The `carparts`
data (Hyndman, Koehler, Ord & Snyder 2008: monthly demand for 2,674 parts over 51 months) can.
89% of the series have variance above their mean (median ratio 1.6), and the median part sees no
demand in 78% of months.

![Car parts backtest](docs/figures/carparts.png)

| Promised fill rate (2-month lead time) | Poisson delivered | Neg. binomial delivered | Empirical quantile delivered |
| --- | --- | --- | --- |
| 90% | 71% | 83% | 83% |
| 95% | 75% | 88% | 84% |
| 99% | 82% | 94% | 86% |

- A Poisson plan misses its promise by about 20 points. Fitting each part's spread (negative
  binomial, shrunk toward the pooled spread because 33 months is short) closes most of the gap,
  at the price of more stock (15.6k vs 10.4k units at a 95% promise).
- At equal stock the methods deliver almost the same service (right panel). The gain is an honest
  promise, which matters when a planner commits a service level to production, not a cheaper plan.
- No method hits its target: each part's demand in the test months differs from its training
  months. A deployed planner needs regular re-fitting and a margin.

Same lesson as section 3, from the other side: **check the variance of demand before trusting a
Poisson-based plan.** Fab wear-out parts are more regular than Poisson (Poisson over-buys); real
intermittent demand is lumpier (Poisson under-buys).

### 5. Expediting is cheap but does not replace stock

Expediting pulls one open order in to the supplier's expedite time, if the supplier has a unit,
for a premium of 15–40% of the part's price (the supplier has one 40–90% of the time).

| Stock plan | Never expedite | Expedite whenever a tool waits | Expedites a year |
| --- | --- | --- | --- |
| Fill rate 95% ($2.98M) | $3.83M | $3.17M | 1.7 |
| Slack-aware, calibrated ($3.46M) | $3.02M | $3.00M | 1.2 |
| Lean: same planner at 60% of the budget ($2.08M) | $5.61M | $4.12M | 6.8 |

Total cost a year, 200 runs. Premiums are small next to an hour of a no-slack tool, so expediting
every waiting tool pays for every plan. But even with it, the lean plan costs $1.1M a year more
than the slack-aware plan: an expedite still takes days, and the supplier often has nothing to ship.
A rule that only expedites when the current wait already costs more than the premium does worse
than "always" ($3.33M for fill rate 95%), because it decides once, when the tool goes down, and
misses that the next failure in the group may use up the slack.

### 6. Stress tests

Each plan is made on the base assumptions, then judged in a world that differs from them
(average cost a year over a 5-year run, 200 runs; in the disruption world one of the five years
is disrupted):

| World | Fill rate 95% | Criticality 99/90 | METRIC | Slack-aware, calibrated | **Hedged (recommended)** |
| --- | --- | --- | --- | --- | --- |
| Base case | $3.83M | $3.31M | $3.17M | $3.02M | **$3.04M** |
| Supplier disruption: new-buy lead times × 2.5 for a year | $11.65M | $13.36M | $3.20M | $8.87M | **$3.53M** |
| No slack in any tool group after all | $8.98M | $9.93M | $6.97M | $7.97M | **$7.89M** |
| Downtime cost is half the planned figure | $2.21M | $1.98M | $2.03M | $1.86M | **$1.89M** |
| Downtime cost is twice the planned figure | $7.07M | $5.98M | $5.44M | $5.34M | **$5.34M** |

- **The cheapest part was the biggest risk.** The first version of the planner (slack-aware,
  calibrated) lost an average of $5.7M a year in etch over a run with one disrupted year. The cause was the
  $3k edge ring: a consumable that wears out every two months, bought new each time, with ten
  on the shelf. In normal times ten is plenty because ring failures are regular; when the lead
  time goes from 4 to 10 weeks, the etch fleet runs out.
- **The fix is a planning scenario, not a bigger budget.** The recommended planner minimizes
  expected cost over normal supply (90%) and a disruption in which new-buy lead times double
  (10%). It adds four edge rings, a chuck, an ion source, a showerhead and seven other units ($221k
  of stock, $19k a year in a normal year) and cuts the cost of a run with a disruption from
  $8.87M to $3.53M a year.
  The test disruption (× 2.5) is harsher than the one planned for (× 2).
- **METRIC is the most robust and the most expensive.** Its $4.44M of stock is nearly
  untouched by the disruption, and if the fab really has no slack it wins by $0.9M a year. The
  slack numbers are the assumption to confirm with production planning before using this plan.

### 7. Planning from three years of maintenance records

The results above use the true part lives and lead times. A real planner only has records. So
the simulator writes ten independent 3-year maintenance histories (work orders with censoring
and left truncation, purchase orders), the planner fits them and plans, and each plan is scored
in the true fab (100 runs each):

| Plan from fitted records | Spares (range over 10 histories) | Extra cost vs planning with the true values, a year |
| --- | --- | --- |
| Weibull fit, calibrated | $3.17M–$3.66M | +$175k on average |
| **Weibull fit, calibrated, disruption-hedged** | $3.41M–$3.90M | **+$89k on average** |
| Weibull fit, Poisson | $3.59M–$4.03M | +$110k on average |
| MTBF only (exponential), Poisson | $3.59M–$4.19M | +$121k on average |

- The tight calibrated plan is the most sensitive to estimation error; the hedged plan's extra
  stock also covers it, and it ends up closest to the true-value plan.
- One history costs every method about $540k a year. In it the scanner's interferometer board
  failed once in three years, so its life was estimated about seven times too long and litho
  ran short. **Three years of local records cannot estimate a rare, critical part.** The next
  step would be a prior from the supplier's reliability data or pooled fleets, updated with
  local failures.

### 8. Sensitivity

Recommended (slack-aware, calibrated) plan vs fill rate 95%, re-planned and re-simulated for each
row (100 runs; saving in total cost a year, 95% CI):

| Change | Recommended spares | Saving a year |
| --- | --- | --- |
| Downtime cost × 0.25 | $2.91M | $221k ± 68k |
| Downtime cost × 0.5 | $3.36M | $430k ± 134k |
| Base case | $3.47M | $966k ± 272k |
| Downtime cost × 2 | $3.65M | $2.03M ± 0.54M |
| Downtime cost × 4 | $3.80M | $4.24M ± 1.11M |
| Lead and repair times × 0.5 | $2.57M | $143k ± 51k |
| Lead and repair times × 1.5 | $4.12M | $1.24M ± 0.43M |
| Lead and repair times × 2 | $4.81M | $1.06M ± 0.36M |
| Holding cost 10% a year | $3.65M | $1.01M ± 0.27M |
| Holding cost 30% a year | $3.47M | $917k ± 272k |

The saving is positive in every row, and it grows with the cost of an hour down and with lead
times, which is when a planner's mistakes are most expensive. The plan barely changes with the
holding rate: the spares it buys each save several times their holding cost.

## Run it

```bash
pip install -r requirements.txt
make test            # unit, brute-force and simulator consistency tests
make benchmark       # section 1, about 2 minutes
make carparts        # section 4, downloads a 48 KB data file once
make experiments     # every section, about 40 minutes on 1 core
make figures && python scripts/report_tables.py
make app             # dashboard: change costs, lead times and budget, then simulate
```

Plan from your own maintenance records (format in [docs/data_schema.md](docs/data_schema.md)):

```bash
python -m fabspares example-history out/                    # example export from the simulator
python -m fabspares plan --work-orders out/work_orders.csv \
                         --purchase-orders out/purchase_orders.csv --out plan.csv
python -m fabspares check plan.csv                          # simulate it vs the rule-of-thumb plans
```

## Repository

```
data/                  tool groups, parts, usage (synthetic, editable); example maintenance export
src/fabspares/
  catalog.py           inputs and unit conversions
  metric.py            pipelines, backorders, group down-tool distribution, costs
  optimize.py          marginal analysis, fill-rate and criticality baselines, local search
  sim.py               discrete-event simulator with CMMS-style logging
  calibrate.py         measured pipelines and two-moment smoothing
  fit.py               Weibull and lognormal estimation from work and purchase orders
  realdata.py          carparts loader and backtest
  experiments.py       shared evaluation and paired confidence intervals
scripts/               one script per result section; report_tables.py writes results/summary.md
app/streamlit_app.py   dashboard
tests/                 unit and consistency tests
docs/                  model notes, data schema, figures
results/               CSV outputs (committed so every number can be checked)
```

## Limitations

- The fab is synthetic. The car-parts data test the demand assumption, not fab part lives.
- One stockroom: no lateral transfers between fabs and no cannibalization between tools.
- Slack is fixed per group; in a real fab it moves with product mix and WIP.
- Parts run to failure; preventive replacement is not modeled.
- Lives are estimated from local records only; rare parts need a prior (section 7).
- The disruption scenario (10% chance, lead times × 2) is an assumption, not a forecast.

## References

- Sherbrooke, C. C. (1968). METRIC: A multi-echelon technique for recoverable item control. *Operations Research* 16(1).
- Sherbrooke, C. C. (2004). *Optimal Inventory Modeling of Systems: Multi-Echelon Techniques*, 2nd ed. Kluwer.
- Palm, C. (1938). Analysis of the Erlang traffic formula for busy-signal arrangements. *Ericsson Technics* 5.
- Hyndman, R. J., Koehler, A. B., Ord, J. K., Snyder, R. D. (2008). *Forecasting with Exponential Smoothing: The State Space Approach*. Springer. Data: `carparts` in the `expsmooth` R package (GPL-3), downloaded at run time from the author's GitHub repository and not redistributed here.
- Syntetos, A. A., Boylan, J. E. (2005). The accuracy of intermittent demand estimates. *International Journal of Forecasting* 21(2).
