.PHONY: install debug build test format lint clean

install:
	npm ci

debug:
	npm start

build:
	npm run build

test:
	npm test

format:
	npm run lint -- --fix
	npx prettier --write .

lint:
	npm run lint -- --max-warnings=0

clean:
	rm -rf node_modules build coverage
paper: figures values
	cd paper && PATH=/Library/TeX/texbin:$$PATH latexmk -pdf -interaction=nonstopmode main.tex

values:
	.venv/bin/python analysis/emit_paper_values.py

figures:
	.venv/bin/python analysis/paper_figures.py

.PHONY: shift-paper
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
shift-paper:
	$(PYTHON) analysis/shift_paper_values.py
	$(PYTHON) analysis/shift_paper_figures.py
	quarto render income-shift-paper
	mkdir -p public/paper/web
	cp income-shift-paper/_output/index.html income-shift-paper/_output/index.pdf public/paper/web/
