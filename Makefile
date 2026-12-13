# Developer entry points. Run `make install` once, then `source .venv/bin/activate`.
PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin
RUNS ?= 20

.DEFAULT_GOAL := help

.PHONY: help install lint fmt typecheck test cov bench bench-real precommit clean

help:
	@echo "install    建立 .venv 並安裝執行與開發相依套件"
	@echo "lint       ruff 靜態檢查"
	@echo "fmt        ruff 自動修正可安全修正的問題"
	@echo "typecheck  mypy 型別檢查"
	@echo "test       單元測試（不連網）"
	@echo "cov        單元測試加上覆蓋率報告"
	@echo "bench      以 Mock provider 跑 $(RUNS) 次，輸出 bench/baseline.json"
	@echo "bench-real 以 yfinance 跑 $(RUNS) 次（需要網路）"
	@echo "verify     檢查已部署服務：make verify URL=https://<service>.onrender.com"
	@echo "precommit  在全部檔案上執行 pre-commit"

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -U pip
	$(BIN)/pip install -r requirements-dev.txt

lint:
	$(BIN)/ruff check .

fmt:
	$(BIN)/ruff check . --fix

typecheck:
	$(BIN)/mypy

test:
	$(BIN)/pytest -m "not integration"

cov:
	$(BIN)/pytest -m "not integration" --cov=app --cov-report=term-missing

bench:
	$(BIN)/python -m bench.run_benchmark --mode mock --runs $(RUNS) --out bench/baseline.json

bench-real:
	$(BIN)/python -m bench.run_benchmark --mode yfinance --runs $(RUNS) --out bench/baseline-real.json

precommit:
	$(BIN)/pre-commit run --all-files

verify:
	@test -n "$(URL)" || (echo "用法：make verify URL=https://<service>.onrender.com" && exit 1)
	scripts/verify_deploy.sh $(URL)

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov build
	find . -name "__pycache__" -type d -prune -exec rm -rf {} +
