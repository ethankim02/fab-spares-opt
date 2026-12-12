PY ?= python

.PHONY: install test benchmark carparts experiments figures app all

install:
	$(PY) -m pip install -r requirements.txt

test:
	$(PY) -m pytest -q

benchmark:            ## seven policies, 200 simulated 5-year runs (~2 min)
	$(PY) scripts/run_benchmark.py

carparts:             ## real-data backtest on car spare parts (2,246 of 2,674 series usable) (~10 s, downloads 48 KB once)
	$(PY) scripts/run_carparts.py

experiments: benchmark carparts   ## everything in the README (~40 min on a laptop)
	$(PY) scripts/run_frontier.py
	$(PY) scripts/run_expedite.py
	$(PY) scripts/run_stress.py
	$(PY) scripts/run_stress_consumables.py
	$(PY) scripts/run_sensitivity.py
	$(PY) scripts/run_history.py
	$(PY) scripts/run_availability.py

figures:
	$(PY) scripts/make_figures.py

app:
	streamlit run app/streamlit_app.py

all: test experiments figures
