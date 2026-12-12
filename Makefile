PY ?= python

.PHONY: install test benchmark carparts experiments figures app all

install:
	$(PY) -m pip install -r requirements.txt

test:
	$(PY) -m pytest -q

benchmark:            ## six policies, 200 simulated 5-year runs (~2 min)
	$(PY) scripts/run_benchmark.py

carparts:             ## real-data backtest on 2,674 car spare parts (~10 s, downloads 0.3 MB once)
	$(PY) scripts/run_carparts.py

experiments: benchmark carparts   ## everything in the README (~40 min on a laptop)
	$(PY) scripts/run_frontier.py
	$(PY) scripts/run_expedite.py
	$(PY) scripts/run_stress.py
	$(PY) scripts/run_sensitivity.py
	$(PY) scripts/run_history.py

figures:
	$(PY) scripts/make_figures.py

app:
	streamlit run app/streamlit_app.py

all: test experiments figures
