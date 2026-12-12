PY ?= python

.PHONY: install data test quick results figures all

install:   ## pinned stack the results were produced with
	$(PY) -m pip install -r requirements-dev.txt

data:      ## UCI SECOM, 1.9 MB, CC BY 4.0, checksum-verified into data/raw/
	$(PY) scripts/download_data.py

test:
	$(PY) -m pytest -q

quick:     ## 20-replication smoke run, writes results/quick_*
	$(PY) scripts/run_all.py --reps 20

results:   ## README numbers: 500 replications per policy and setting
	$(PY) scripts/run_all.py

figures:
	$(PY) scripts/make_figures.py

all: data results figures
