# Bringing your own data

Everything the planner needs is in three small CSV files under `data/`, plus,
optionally, two exports from a maintenance system to estimate them.

## data/tool_groups.csv

| column | meaning |
| --- | --- |
| group, name | tool group id (e.g. ETCH) and description |
| n_tools | tools in the group |
| slack_tools | tools that can be down while the group still meets its plan |
| downtime_cost_per_hour | lost contribution per hour for each tool down beyond the slack ($) |
| note | free text: why the slack and cost were set that way |

## data/parts.csv

| column | meaning |
| --- | --- |
| sku, name | part identifier and description |
| unit_cost | price of a new unit ($); also the basis for holding cost |
| weibull_shape, weibull_scale_h | life distribution in run hours (shape 1 = random failures, > 1 = wear-out) |
| repairable | 1 if failed units go back for repair |
| repair_tat_days | median repair turnaround (days) |
| ber_prob | share of failed units beyond economic repair (bought new instead) |
| lead_days_median, lead_cv | new-buy lead time: median (days) and coefficient of variation |
| swap_hours | median hands-on replacement time once a spare is at the tool |
| expedite_prob | chance the OEM can ship one sooner when asked |
| expedite_days, expedite_premium_frac | expedite lead time and premium as a share of unit cost |

## data/usage.csv

| column | meaning |
| --- | --- |
| sku | part |
| group | tool group that uses it |
| qty_per_tool | positions per tool (e.g. 6 MFCs on an etch chamber) |

## Estimating parts.csv from maintenance records

```
python -m fabspares plan --work-orders wo.csv --purchase-orders po.csv --out plan.csv
```

**Work orders** (one row per part removal, plus one censored row per part still
running at the end of the log):

| column | required | meaning |
| --- | --- | --- |
| sku | yes | part |
| run_hours | yes | run hours on the unit at removal (or at the end of the log if censored) |
| censored | yes | 1 if the unit had not failed when the log ended |
| run_hours_at_log_start | no | run hours already on the unit when the log began (left truncation); 0 if installed during the log; leave blank if the unit predates the log and its hours then are unknown (many CMMS exports lack install dates). Blank rows are dropped from the life fit rather than counted from zero, which would make lives look too short; the fit report counts them |

**Purchase orders** (one row per repair order or new buy):

| column | required | meaning |
| --- | --- | --- |
| sku | yes | part |
| type | yes | `repair` or `new_buy` |
| ordered_at, received_at | yes | hours, or ISO timestamps |

Prices, swap times and expedite terms are taken from `data/parts.csv` (the item
master); lives, turnaround, lead times and the BER share are re-estimated.
`python -m fabspares example-history out/` writes a 3-year example of both
files from the simulator, to show the format.
