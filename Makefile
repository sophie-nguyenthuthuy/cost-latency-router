.PHONY: install gen sim frontier report demo serve test clean

PORT ?= 8133

install:
	pip install -e ".[dev]"

gen:
	python -m slorouter gen -n 6000

sim:
	python -m slorouter sim

frontier:
	python -m slorouter frontier

report:
	python -m slorouter report --price 0.02

demo: gen sim report
	@echo "open data/dashboard.html  (or 'make serve' for the live app)"

serve:
	uvicorn slorouter.app:app --port $(PORT) --reload

test:
	pytest -q

clean:
	rm -f data/dashboard.html data/frontier.json
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
