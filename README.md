# fab-spares-opt

> **Status: active build / project specification.** This repository currently contains the project design only. No implementation or results have been published yet; nothing below reports measured outcomes.

Spare-parts inventory and reorder optimization under equipment downtime, lead-time uncertainty, and line-down cost.

## Problem Statement

In capital-intensive operations such as semiconductor fabs, aircraft maintenance, and defense logistics, a missing spare part can keep critical equipment down. Holding too few spares raises downtime risk; holding too many ties up capital. Reorder decisions are harder when failure rates and supplier lead times are uncertain, and when the cost of a line-down event is much larger than the price of the part itself.

## Motivation

Spare-parts planning sits at the intersection of reliability, inventory theory, and operations cost. The goal of this project is a transparent tool that takes failure/downtime behavior, lead-time behavior, and cost assumptions, and recommends reorder policies (when and how much to order) while showing the tradeoff between holding cost, ordering cost, and expected downtime cost.

## System Design / Architecture

```mermaid
flowchart LR
    A[Equipment failure /<br/>downtime data] --> D[Demand model<br/>failure-driven parts demand]
    B[Spare-parts lead-time data] --> E[Lead-time model]
    C[Cost inputs<br/>part, holding, ordering,<br/>line-down] --> F[Cost model]
    D --> G[Inventory policy engine<br/>reorder point / order quantity<br/>or (s, S)]
    E --> G
    F --> G
    G --> H[Discrete-event / Monte Carlo<br/>simulation of policies]
    H --> I[Policy comparison &<br/>sensitivity analysis]
    I --> J[Report / dashboard]
```

## Methodology

1. **Characterize failures**: fit or summarize time-between-failure and downtime distributions for equipment; derive the implied demand process for each spare part.
2. **Characterize lead times**: estimate lead-time distributions from order/receipt history or stated assumptions.
3. **Define costs**: part cost, holding cost, ordering cost, and cost per unit of downtime (line-down cost), kept as explicit, configurable inputs.
4. **Policy candidates**: evaluate classical policies such as continuous-review reorder point / order quantity and (s, S) policies, including service-level-based settings.
5. **Simulate**: run Monte Carlo / discrete-event simulation of each candidate policy under sampled failures and lead times, recording stockouts, downtime, and costs.
6. **Recommend and stress-test**: compare policies on total expected cost and availability, and run sensitivity analysis over lead-time and downtime-cost assumptions.

Results will be generated from the chosen dataset and stated assumptions once implemented; none are reported here.

## Data Sources

- Public equipment maintenance / failure datasets where suitable and properly licensed (candidate to be selected and documented).
- Where real spare-parts data is unavailable, clearly labeled synthetic scenarios generated from stated distributions will be used, and kept distinct from any real data.
- Cost parameters will be configurable inputs, with sources cited where public benchmarks are used.

## Planned Repository Structure

```
fab-spares-opt/
├── README.md
├── data/
│   ├── raw/
│   └── processed/
├── src/
│   ├── reliability.py   # failure & downtime distributions
│   ├── leadtime.py      # lead-time modeling
│   ├── costs.py         # cost model
│   ├── policies.py      # reorder policies
│   ├── simulation.py    # Monte Carlo / discrete-event simulation
│   └── analysis.py      # comparison & sensitivity analysis
├── notebooks/
├── tests/
└── requirements.txt
```

## Repository Roadmap

- [ ] Select data source (real and/or documented synthetic scenarios)
- [ ] Failure, downtime, and lead-time modeling
- [ ] Cost model with line-down cost
- [ ] Reorder policy implementations
- [ ] Simulation engine
- [ ] Policy comparison and sensitivity analysis
- [ ] Tests and reproducible run instructions

## Tech Stack

Python · NumPy · Pandas · SciPy · Operations Research / Inventory Optimization · Simulation · Matplotlib · Git
