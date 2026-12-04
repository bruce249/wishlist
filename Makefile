# Wishlist judge targets. On Windows, GNU make should run these recipes with cmd.exe.
ifeq ($(OS),Windows_NT)
SHELL := cmd.exe
# MSYS make rewrites a single leading slash, so //C reaches cmd as /C.
.SHELLFLAGS := //C
PY := .venv\Scripts\python.exe
SYS_PY := py -3.12
else
PY := .venv/bin/python
SYS_PY := python3.12
endif

.PHONY: setup baseline generate replay validate report demo all

setup:
	$(SYS_PY) -m venv .venv
	$(PY) -m pip install --disable-pip-version-check -r requirements.lock
	$(PY) -m factory setup-check

baseline:
	$(PY) -m factory baseline

generate:
	$(PY) -m factory generate

replay:
	$(PY) -m factory replay

validate:
	$(PY) -m factory validate

report:
	$(PY) -m factory report

demo:
	$(PY) -m factory demo

all: replay validate report
