# Model notes

This page is the long version of the README: what the planner assumes, what the
simulator does differently, and where each number comes from.

## 1. The decision

For each of 26 spare-part SKUs, choose a base-stock level S (spares on the
shelf when nothing is in resupply). Policy is one-for-one: every failure
triggers a repair order (repairable parts) or a new buy, so stock on hand plus
units in resupply minus backorders always equals S.

Cost per year = holding (20% of the spares' value) + line-down cost.

Line-down cost is **not** "hours a tool waits × hourly cost". A tool group with
k tools and slack m (tools that can be down while the group still meets its
wafer plan) only loses output when more than m tools are down at once:

```
line-down cost rate of group g = c_g · E[ max(0, D_g − m_g) ]
D_g = tools in hands-on repair + tools waiting for a part   (capped at k_g)
```

Lithography and implant have no slack in this fab (every scanner is a
bottleneck), etch/CVD/PVD/CMP have one spare tool, wet benches and metrology
two. Group sizes, slack and hourly costs are in `data/tool_groups.csv`; they are
illustrative and swept in the sensitivity runs.

## 2. Analytic planner

**Pipeline.** With one-for-one replenishment the number of units of a part in
resupply is, by Palm's theorem, Poisson with mean = failure rate × mean
resupply time, whatever the resupply-time distribution. Resupply time is the
repair turnaround, or the new-buy lead time when the unit is beyond economic
repair (BER probability per part).

**Backorders.** Backorders of part i are max(0, X_i − S_i). For a part used by
several groups (vacuum pumps, RF generators, robots, controllers) each
backorder belongs to group g with probability equal to g's share of that part's
failures, so the group's backorders are a binomial thinning of the part's.

**Group distribution.** D_g is the convolution of the tools in hands-on repair
(an M/G/∞ count, Poisson) and the thinned backorders of every part the group
uses, capped at k_g. This treats parts as independent and lets a tool be short
of two parts at once; both are the standard METRIC simplifications and the
simulator checks how much they matter.

**Optimization.** Marginal analysis (Sherbrooke): start from zero, repeatedly
add the one unit with the largest downtime-cost saving per dollar, and stop
when the best saving per dollar falls below the holding rate. With a budget, stop
at the budget instead. The slack term makes the objective non-convex in a single part (the first
spare of a part used only by a slack group can save almost nothing), so greedy
is not guaranteed optimal. Two checks: on a small catalog the tests compare it
with brute force, and on the full catalog a local search over ±1, ±2 and swap moves finds no
improving move from the Poisson, the calibrated or the hedged plan
(`fabspares.optimize.local_search`). The ±2 moves are there because of the
non-convexity: a first spare that saves almost nothing can hide a second that
saves a lot.

**METRIC baseline.** The same greedy with "every waiting tool-hour costs c_g",
i.e. no slack. This is the textbook system approach.

**Item baselines.** Fill rate 95% on every part (the usual practice: each SKU
gets its own service target), and a criticality rule (99% for parts that can
stop a zero-slack group, 90% otherwise).

## 3. Why Poisson is not good enough: calibration

Palm's theorem assumes failures arrive as a Poisson process. Wear-out parts
(Weibull shape > 1: edge rings, ion sources, showerheads, chucks) fail on a
rough schedule, so the number in resupply is more regular than Poisson
(variance/mean 0.52–0.85 for the four worst, `results/pipeline_vmr.csv`).
Poisson then overstates the chance of a deep backorder and the planner buys
stock it does not need.

The **calibrated planner** replaces each part's Poisson pipeline with the
distribution measured in a long simulation with ample stock (100 runs × 20
years = 2,000 fab-years). Under one-for-one replenishment the pipeline depends on
S only through downtime (a tool waiting for a part does not age its other parts,
so demand slows slightly when stock is short), so one run serves every stock
level to a good approximation; the model check below bounds the error. The measured histogram is
smoothed by matching its mean and variance (binomial when the variance is below
the mean, negative binomial above), because a raw histogram is noisiest in the
tail, which is exactly where stocking decisions are made.

For the fill-rate 95% plan, the Poisson model predicts $4.66M/yr of line-down
cost; the simulator measures $3.24M; the calibrated model predicts $3.26M.

## 3b. Supply shocks and which plan to buy

The calibrated plan is tuned to normal supply. Stress-testing it with a year of
2.5× new-buy lead times exposed a weakness: consumables that are bought new every
time (the etch edge ring) are stocked to cover a short, regular pipeline and run
out when lead times stretch. The binomial fit to the ring's pipeline has hard
support (it gives zero probability to more than 11 rings in resupply), which is
right in steady state and wrong in a shock. The Poisson planner, by overstating
the spread, keeps 16 rings instead of 10, and that accidental buffer is worth
$5.7M a year averaged over a 5-year run with one shock year (about $28M over the
run).

Most of that gap is the ring, and a fab would plan rings from the PM schedule
through MRP rather than as run-to-failure spares. With the ring held at 16 in
every plan (`scripts/run_stress_consumables.py`), the calibrated plan still loses
to the Poisson plan in a shock, by about $0.2M a year (× 2.5 for a year) and
$0.4M (× 4 for six months): smaller, but the same direction.

I tried to recover the buffer inside the calibrated model with a second planning
scenario: normal supply with weight 0.9, new-buy lead times × 2 with weight 0.1,
each with its own simulated pipelines (`fabspares.metric.ScenarioAnalytic`,
`fabspares.experiments.hedged_analytic`). Because a shock hits every part at
once, the expectation is taken over each group's whole down-tool distribution,
not part by part. Since the group cost is linear in that distribution, mixing the
scenario distributions gives the exact weighted cost of the two **steady
states**. A real shock is short and transient: the fab enters it with stock and
orders already in flight, and leaves it with a backlog. So the mixture is an
approximation of a shock, judged by simulation like everything else.

This scenario was added after the stress test exposed the edge-ring weakness, so
the × 2.5 test is not a fair test of it. On shocks never used in any plan's
design (× 4 lead times for six months, repairs twice as slow, parts wearing out
30% faster), the hedged plan beat the plain calibrated plan but still lost to
the Poisson plan with × 4 lead times and with slow repairs, and tied with faster
wear-out and with no slack (README section 6). The recommended
plan is therefore the slack-aware plan with Poisson pipelines; the calibrated
model is used to forecast its cost and to allocate a capped budget, where it is
clearly better (README section 2). Choosing the scenario weight and size from
data (for example from supplier lead-time history) would be the way to make the
hedge competitive; here they are assumptions.

## 4. Simulator

A discrete-event simulation of 48 tools, each with the part positions listed
in `data/usage.csv`. It is used to check the planner, never to tune it on the
evaluation runs (calibration and evaluation use disjoint seeds).

| Element | How it is modeled |
| --- | --- |
| Part life | Weibull(shape, scale) per part, in run hours; a part ages only while its tool is up |
| Start state | Each position starts with a length-biased residual life, so year 1 is already in steady state; a further 2-year warm-up is discarded |
| Failure | One failed position takes the whole tool down |
| Swap | Lognormal hands-on time (median per part, CV 0.5) once a spare is available |
| Resupply | Repair turnaround or new-buy lead time, lognormal (median, CV per part); BER units become new buys |
| Backorders | First come, first served per part |
| Expedite (optional) | Pull in one open order to the OEM's expedite time, if the OEM has a unit (probability per part); "cost" mode only does it when the planner's estimate of the wait × hourly cost exceeds the premium, using promised dates, not actual ones |
| Supply disruption (optional) | New-buy lead times multiplied for a window of years |
| Randomness | Separate random stream per (seed, kind, part or tool), so policies compared on the same seed see the same failures and lead times (common random numbers) |
| Records | Optional CMMS-style work orders (with left truncation and right censoring) and purchase orders, for the estimation experiment |

Reported cost per run is the annual average over 5 measured years; tables show
the mean over 200 runs, and differences between policies are paired by seed.

## 5. Estimating the inputs from records

`fabspares.fit` takes a work-order export (part, run hours, censored flag, and
optionally run hours already used when the log started) and a purchase-order
export (part, repair or new buy, ordered and received dates), and returns a
catalog:

- Weibull life by maximum likelihood with right censoring and left truncation
  (parts installed before the log began only count the life they survived into
  the log). Parts with fewer than 3 failures fall back to an exponential fit.
- Lognormal repair turnaround and lead time per part from the purchase orders,
  with a pooled spread when a part has fewer than 5 orders.
- BER probability from the share of new buys among replacements.

`scripts/run_history.py` generates ten 3-year histories, fits them, plans with
the fitted catalog and scores the plan on the true one.

## 6. Real-data check

The fab is synthetic. The demand-side assumption (how lumpy spare-part demand
is, and whether a Poisson or a fitted-spread model keeps its service promise)
is tested on real data: Hyndman's `carparts` set, monthly demand for 2,674
car spare parts over 51 months (Hyndman, Koehler, Ord & Snyder, *Forecasting
with Exponential Smoothing*, Springer 2008; data from the `expsmooth` R package,
GPL-3, downloaded from the author's GitHub repository at run time and not
redistributed here).

Method: estimate each part's demand on months 1–33, set a base stock for a
target fill rate under three models (Poisson; negative binomial with the
part's variance/mean shrunk toward the pooled value; empirical quantile of
lead-time demand), replay months 34–51 with a 1- or 2-month lead time, and
compare the fill rate delivered with the one promised.

## 7. Limitations

- Fab size, group slack, hourly costs, part lives, lead times and prices are
  plausible assumptions, not any company's data.
- One echelon (one fab stockroom, OEM depot behind it); no lateral transfers
  between fabs.
- Slack is fixed; in practice it depends on the product mix and WIP.
- Cannibalization (taking a part from a down tool) is not modeled; it would
  favor the slack-aware plan further.
- Preventive replacements are not modeled; parts run to failure. This matters
  most for consumables (edge rings, showerheads, ion sources, CMP pads and
  conditioners): fabs replace them on RF-hours or wafer counts and plan them
  with MRP in lots, so their demand is close to deterministic and should come
  from the PM schedule, not a failure model. The one-for-one, run-to-failure
  treatment here is right for the repairable, failure-driven parts (stages,
  robots, generators, pumps, boards) and only a stand-in for consumables.
- No lot sizing or minimum order quantities; no OEM consignment stock or
  service contracts; no repair yield or no-fault-found returns; no
  obsolescence or last-time buys.
- The car-parts data are monthly and from another industry; they test the
  demand-model question, not fab lifetimes.
