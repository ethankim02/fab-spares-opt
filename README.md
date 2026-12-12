# fab-spares-opt

**How many spares of each part should a fab keep on the shelf?** Put the money where a missing
part actually stops output, then check the plan in a simulator it was not tuned on.

![Seven stocking policies on the same simulated fab](docs/figures/benchmark.png)

A tool group usually has some **slack**: etch can lose one of its ten tools and still meet the
production plan, lithography cannot lose any. **Line-down cost** is what the fab loses when a
group falls below the tools it needs. Pricing spares by that, instead of giving every part the
same service target, gives three results (synthetic fab, 200 simulated 5-year runs per plan):

- **$780k a year cheaper, and the bad years shrink.** The recommended plan holds $3.79M of spares
  and costs $3.05M a year (holding + line-down) against $3.83M for "95% fill rate on every
  part" (−$780k ± $167k, 95% CI). The worst 5% of runs cost $3.37M a year instead of $6.23M.
- **At the same budget, 75% less line-down cost from missing parts.** Re-allocating the fill-rate
  rule's own $2.98M cuts it from $0.98M to $0.24M a year, even though tools wait for parts about
  5× more hours (539 → 2,954), because the waits fall in groups that have a spare tool.
- **The more accurate model made the more fragile plan.** A model calibrated on simulated failures
  forecasts the cost of the benchmark plans within 2.5% (within 1% for six of seven) and saves another $35k a year in normal
  supply. But it trims the wear-out stock that a supplier delay eats: a 5-year run with one year
  of 2.5× longer lead times costs $5.7M a year more on average (about $28M over the run) than with
  the plain Poisson plan, mostly through one $3k consumable (section 6). So the plan to buy uses
  Poisson, and the calibrated model forecasts cost and spends a tight budget.

On **real demand data** (2,246 car spare parts, Hyndman et al. 2008), a Poisson plan that promised
95% fill delivered 75%; a fitted negative binomial delivered 88% (section 4).

> The fab (tool counts, costs, part lives, lead times) is a plausible synthetic one; no company data
> is used. Every assumption is a CSV in `data/` and can be swept.

## The problem

A fab keeps spare pumps, RF generators, robots, chucks and boards so a failed tool is fixed in
hours instead of waiting weeks for a repair or a new buy. Spares are expensive (a reticle-stage
motor here is $180k) and tie up capital. The common rule gives each part a service target, such as
"95% of requests filled from stock". That treats a $3k edge ring for an etch group with a spare
tool the same as a $25k board that stops a lithography scanner with no backup.

What the fab pays for is lost output, and that depends on the **tool group**, not the part:

```
line-down cost of group g = cost per hour × E[ tools down beyond the group's slack ]
```

Lithography and implant have no slack; etch, CVD, PVD and CMP can lose one tool; wet benches and
metrology two.

## Approach

1. **Analytic planner (`metric.py`, `optimize.py`).** The standard METRIC model (Sherbrooke): for
   each part, units in repair or on order follow from Palm's theorem; backorders are split among
   the groups that use the part; a group's distribution of down tools combines tools in repair and
   tools waiting for each of its parts. Marginal analysis adds one spare at a time, always the
   best downtime saving per dollar, and stops when the next spare saves less than it costs to hold
   (20% of its price a year). A local search finds no better plan nearby.
2. **Simulator (`sim.py`).** Weibull part lives that age only while the tool runs, lognormal
   repair and lead times, beyond-repair units, swap time, expediting, supplier disruptions. Plans
   are compared on the same random failures (common random numbers, paired confidence intervals),
   and calibration and evaluation use different seeds.
3. **Calibration (`calibrate.py`).** Palm's theorem assumes failures arrive at random. Wear-out
   parts fail on a rough schedule, so fewer units pile up in resupply than Poisson predicts. The
   calibrated model uses resupply distributions measured over 2,000 simulated fab-years.
4. **Estimation from records (`fit.py`).** Weibull lives by maximum likelihood from work orders
   (with censoring, left truncation and units of unknown age), lead times from purchase orders.
   The CLI plans straight from those two exports.
5. **Real-data backtest (`realdata.py`).** Fit on 33 months of real demand, replay the next 18,
   and compare the service delivered with the service promised.

Details and every simplification: [docs/model.md](docs/model.md).

## Results

### 1. Seven policies on the same fab

| Policy | Spares | Line-down /yr | Total /yr | vs fill rate 95% | Worst 5% of runs |
| --- | --- | --- | --- | --- | --- |
| Fill rate 95% on every part | $2.98M | $3.24M | $3.83M | | $6.23M |
| Criticality: 99% if it can stop a no-slack group, else 90% | $3.20M | $2.67M | $3.31M | −$522k ± 154k | $4.09M |
| METRIC (every waiting tool-hour costs, no slack) | $4.44M | $2.28M | $3.17M | −$668k ± 167k | $3.39M |
| **Slack-aware, Poisson (recommended)** | **$3.79M** | **$2.30M** | **$3.05M** | **−$780k ± 167k** | **$3.37M** |
| Slack-aware, calibrated | $3.46M | $2.33M | $3.02M | −$815k ± 166k | $3.41M |
| Slack-aware, calibrated, disruption-hedged | $3.69M | $2.30M | $3.04M | −$796k ± 167k | $3.43M |
| Slack-aware, calibrated, same $ as fill rate 95% | $2.98M | $2.50M | $3.09M | −$740k ± 163k | $3.80M |

Even with unlimited spares the fab loses $2.25M a year to hands-on swap time; that is the floor.

- **The plan lets some tools wait.** Slack-aware plans have more tool-hours waiting for parts than
  fill rate 95% (about 850 vs 539 a year) and still cost less, because the waiting happens in
  groups with a spare tool. Money moves out of metrology and wet-bench spares into lithography,
  etch chucks, ion sources and the vacuum, RF and robot parts several groups share.
- **It is insurance, not a free lunch.** The recommended plan pays about $160k a year more in
  holding cost, so in 30% of runs it costs more (median $117k a year, worst $301k). It wins big when a scanner waits weeks.
- **Readiness view.** By the calibrated model's estimate, lithography runs below the tools it
  needs 148 hours a year under fill rate 95% and 90 under the recommended plan; 89 is the floor
  set by hands-on swap time ([results/summary.md](results/summary.md), "Readiness").

### 2. Downtime bought per dollar

![Frontier](docs/figures/frontier.png)

Lines are the calibrated model's forecast, dots are simulation (60 runs per point). When the budget
is tight, the calibrated model spends it better: at $1.5M of spares its plan loses $14.0M a year
against $17.4M for the Poisson planner's (whose plan leaves $90k of the budget unspent,
so part of that gap is less stock), at $2.5M $3.27M against $3.41M. Above $4M every method
reaches the floor. The forecast is close from about $2.5M up; at $1.5M it is about 16% high.

### 3. The textbook model mis-forecasts wear-out parts

![Pipeline variance](docs/figures/pipeline_vmr.png)

Edge rings, ion sources, showerheads and chucks fail on a rough schedule, so the number of units in
resupply varies less than Poisson assumes (variance/mean 0.52 to 0.85). For the fill-rate plan,
the Poisson model forecasts $2.41M a year of parts-driven line-down cost; the simulator measures
$0.98M, and the calibrated model $1.01M. Use the calibrated model to forecast cost and set
budgets. Section 6 shows why not to use it alone to cut stock.

### 4. Real demand data: car spare parts

The synthetic fab cannot test whether real spare-part demand looks like the model. The `carparts`
data (Hyndman, Koehler, Ord & Snyder 2008: monthly demand for 2,674 parts over 51 months) can. Of
those, 2,246 series are complete and have at least 3 units of demand in the first 33 months; they
are planned on those months and replayed on the last 18. 89% of series have variance above their
mean, and the median part sees no demand in 78% of months.

![Car parts backtest](docs/figures/carparts.png)

| Promised fill rate (2-month lead time) | Poisson delivered | Neg. binomial delivered | Parts meeting the promise: Poisson | Neg. binomial |
| --- | --- | --- | --- | --- |
| 90% | 71% | 83% | 74% | 83% |
| 95% | 75% | 88% | 76% | 86% |
| 99% | 82% | 94% | 82% | 93% |

"Delivered" pools units over all parts, so fast movers weigh most; the last two columns count each
part once.

- A Poisson plan misses its promise by about 20 points. Fitting each part's spread (negative
  binomial, shrunk toward the pooled spread because 33 months is short) closes most of the gap, at
  the price of more stock (15.6k vs 10.4k units at a 95% promise).
- At equal stock the methods deliver almost the same service (right panel). The gain is an honest
  promise, which matters when a planner commits a service level to production.
- No method hits its target: demand in the test months differs from the training months. A
  deployed planner needs regular re-fitting and a margin.

Same lesson as section 3 from the other side: **check the variance of demand before trusting a
Poisson-based forecast.** Fab wear-out parts are more regular than Poisson; real intermittent
demand is lumpier.

### 5. Expediting is cheap but does not replace stock

Expediting pulls one open order in to the supplier's expedite time, if the supplier has a unit,
for a premium of 15–40% of the part's price (the supplier has one 40–90% of the time).

| Stock plan | Never expedite | Expedite whenever a tool waits | Expedites a year |
| --- | --- | --- | --- |
| Fill rate 95% ($2.98M) | $3.83M | $3.17M | 1.7 |
| Recommended ($3.79M) | $3.05M | $3.05M | 1.0 |
| Lean: 60% of the recommended budget ($2.27M, calibrated allocation) | $4.25M | $3.40M | 6.5 |

Total cost a year, 200 runs. Expediting every waiting tool pays for the fill-rate and lean plans;
the recommended plan rarely needs it. Even with it, the lean plan costs $350k a year more than the
recommended plan: an expedite takes days, and the supplier often has nothing to ship. A rule that
only expedites when the current wait already costs more than the premium does worse than "always"
($3.33M for fill rate 95%, $3.73M for the lean plan), because it decides once, when the tool goes
down, and misses that the next failure in the group may use up the slack.

### 6. Stress tests: why the recommended plan uses Poisson

Each plan is made on the normal assumptions, then judged in a world that differs (average cost a
year over a 5-year run, 200 runs; a timed shock falls in the second measured year).

![Stress tests](docs/figures/stress.png)

| World | Fill rate 95% | METRIC | **Slack-aware, Poisson** | Slack-aware, calibrated | Calibrated, disruption-hedged |
| --- | --- | --- | --- | --- | --- |
| Normal (as planned) | $3.83M | $3.17M | **$3.05M** | $3.02M | $3.04M |
| New-buy lead times × 2.5 for a year | $11.65M | $3.20M | **$3.18M** | $8.87M | $3.53M |
| New-buy lead times × 4 for six months | $16.68M | $5.97M | **$6.83M** | $13.23M | $8.66M |
| Repairs take twice as long | $7.04M | $3.29M | **$3.47M** | $3.84M | $3.56M |
| Parts wear out 30% faster | $7.66M | $4.24M | **$4.23M** | $4.63M | $4.21M |
| No group has a spare tool after all | $8.98M | $6.97M | **$7.90M** | $7.97M | $7.89M |

- **The cheapest part was the biggest risk.** In normal supply the calibrated plan is $35k ± 11k
  a year cheaper than the Poisson plan. In a run with a year of 2.5× lead times it costs $5.7M a
  year more on average (about $28M over the run), almost all in etch. The cause is the $3k edge ring: a consumable bought new every time, worn
  out about every two months. Ring failures are regular, so the calibrated model keeps 10 on the
  shelf where Poisson keeps 16; when the lead time goes from 4 to 10 weeks, the etch fleet runs
  out. Poisson's "over-buying" of wear-out parts is cheap insurance against exactly this.
- **Most of that is one consumable, which a real fab would plan differently.** Edge rings are
  replaced on a PM schedule and bought through MRP, not stocked as run-to-failure spares. With
  the ring held at 16 in every plan, the calibrated plan still loses to the Poisson plan in a
  shock, but by $183k ± 52k a year (× 2.5 for a year) and $413k ± 102k (× 4 for six months)
  instead of $5.7M and $6.4M ([results/summary.md](results/summary.md)). So the lesson holds,
  at a smaller size: a model tuned to normal conditions trims exactly the buffer a shock needs.
- **A patch designed after the fact did not beat it.** I then added a planning scenario to the
  calibrated model (lead times × 2, 10% of the time). That fixed most of the damage in the shock
  it was designed after (+$347k ± 55k vs Poisson). In the shocks it was not designed for, it lost
  $1.83M ± 0.10M a year with × 4 lead times for six months and $90k ± 41k with slow repairs, tied
  with faster wear-out and won by $16k ± 8k with no slack. With the edge ring planned from the PM
  schedule it would be competitive ($3.13M vs $3.18M and $6.80M vs $6.83M), but the weight and
  size of its scenario were picked by me, not estimated. So the recommended plan is the simpler,
  sturdier one: Poisson for the buy, the calibrated model for forecasting and for tight budgets.
- **METRIC is the most robust and the most expensive.** It ignores slack, buys $4.44M of stock, and
  wins when lead times jump fourfold or the fab really has no slack. The slack figures are the
  assumption to confirm with production planning before using this plan.

### 7. Planning from three years of maintenance records

The results above use the true part lives and lead times. A real planner only has records. So the
simulator writes ten independent 3-year maintenance histories (work orders with censoring and left
truncation, purchase orders), the planner fits them and plans, and each plan is scored in the true
fab (100 runs each).

| Plan from fitted records | Spares (range over 10 histories) | Extra cost a year vs the same method with true values | vs the best true-value plan |
| --- | --- | --- | --- |
| Weibull fit, Poisson | $3.59M–$4.03M | +$82k | +$110k |
| MTBF only (exponential), Poisson | $3.59M–$4.19M | +$92k | +$121k |
| Weibull fit, calibrated | $3.17M–$3.66M | +$175k | +$175k |
| Weibull fit, calibrated, disruption-hedged | $3.41M–$3.90M | +$71k | +$89k |

- The tight calibrated plan is the most sensitive to estimation error; plans with more stock
  absorb it.
- One history costs every method about $516k–$540k a year. In it the scanner's interferometer board
  failed once in three years, so its life was estimated about seven times too long and litho ran
  short. **Three years of local records cannot estimate a rare, critical part.** The next step is a
  prior from the supplier's reliability data or pooled fleets, updated with local failures.

### 8. Sensitivity

Recommended plan (slack-aware, Poisson) vs fill rate 95%, both re-planned for each row and
simulated on the same 200 runs as section 1 (saving in total cost a year, 95% CI):

| Change | Recommended spares | Saving a year |
| --- | --- | --- |
| Downtime cost × 0.25 | $3.25M | $155k ± 42k |
| Downtime cost × 0.5 | $3.56M | $348k ± 83k |
| Base case | $3.79M | $780k ± 167k |
| Downtime cost × 2 | $4.25M | $1.70M ± 0.35M |
| Downtime cost × 4 | $4.46M | $3.63M ± 0.71M |
| Lead and repair times × 0.5 | $2.70M | $105k ± 33k |
| Lead and repair times × 1.5 | $4.80M | $1.14M ± 0.26M |
| Lead and repair times × 2 | $5.69M | $857k ± 201k |
| Holding cost 10% a year | $4.25M | $851k ± 177k |
| Holding cost 30% a year | $3.59M | $743k ± 167k |

The saving is positive in every row and grows with the cost of an hour down, which is when a
planner's mistakes are most expensive. It shrinks when lead times are short, because then a
missing part is back quickly whatever the plan. At lead times × 2 the fill-rate plan also buys
far more ($4.29M), so the gap narrows again.

## Run it

```bash
pip install -r requirements.txt
make test            # unit, brute-force and simulator consistency tests
make benchmark       # section 1, about 2 minutes
make carparts        # section 4, downloads a 48 KB data file once
make experiments     # every section, about 40 minutes on one laptop core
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

`plan` buys with Poisson pipelines by default; `--pipeline calibrated` is the better choice under
a tight `--budget`.

## Repository

```
data/                  tool groups, parts, usage (synthetic, editable); example maintenance export
src/fabspares/
  catalog.py           inputs and unit conversions
  metric.py            pipelines, backorders, group down-tool distribution, costs, scenarios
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
- **Consumables are planned like failures.** Edge rings, showerheads and ion sources are replaced
  on RF-hours or wafer counts and bought in lots through MRP; their demand should come from the
  PM schedule. The run-to-failure, one-for-one model fits the repairable parts (stages, robots,
  generators, pumps, boards) and is a stand-in for consumables.
- One stockroom: no pooling between fabs, no cannibalization between tools, no OEM consignment or
  service contracts, no lot sizes or minimum order quantities, no repair yield or no-fault-found
  returns, no obsolescence or last-time buys.
- Slack is fixed per group; in a real fab it moves with product mix and WIP.
- Lives are estimated from local records only; rare parts need a prior (section 7).

## References

- Sherbrooke, C. C. (1968). METRIC: A multi-echelon technique for recoverable item control. *Operations Research* 16(1).
- Sherbrooke, C. C. (2004). *Optimal Inventory Modeling of Systems: Multi-Echelon Techniques*, 2nd ed. Kluwer.
- Palm, C. (1938). Analysis of the Erlang traffic formula for busy-signal arrangements. *Ericsson Technics* 5.
- Hyndman, R. J., Koehler, A. B., Ord, J. K., Snyder, R. D. (2008). *Forecasting with Exponential Smoothing: The State Space Approach*. Springer. Data: `carparts` in the `expsmooth` R package (GPL-3), downloaded at run time from the author's GitHub repository and not redistributed here.
- Syntetos, A. A., Boylan, J. E. (2005). The accuracy of intermittent demand estimates. *International Journal of Forecasting* 21(2).
