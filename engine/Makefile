SHELL := /bin/bash
.DEFAULT_GOAL := plugin
JOBS ?= 4
CASE ?= 4115
PREFER ?= area

.PHONY: bootstrap sources core plugin test demo verify pilot stats help
bootstrap:
	tools/setup.sh
	JOBS=$(JOBS) tools/build-yosys.sh
	tools/build-plugin.sh
	$(MAKE) test

sources:
	tools/setup.sh

core:
	JOBS=$(JOBS) tools/build-yosys.sh

plugin: build/mutex_share.so

build/mutex_share.so: src/mutex_share.cc src/closure.h tools/build-plugin.sh local/bin/yosys-config
	tools/build-plugin.sh

local/bin/yosys-config:
	$(MAKE) core

build/test-closure: tests/closure.cc src/closure.h
	mkdir -p build
	$(CXX) -std=c++17 -Wall -Wextra -O2 -Isrc $< -o $@

test: plugin build/test-closure
	mkdir -p reports
	build/test-closure
	source ./env.sh && python3 tests/check.py

demo: plugin
	@set -e; source ./env.sh; d=$$(mktemp -d "$$MS_ROOT/build/run.XXXXXXXX"); \
	python3 tools/choose.py "$(CASE)" "$$d/result" --priority "$(PREFER)" -j $(JOBS); \
	printf 'Selected RTL and mapped netlist in %s/result\n' "$$d"

verify: plugin
	@set -e; source ./env.sh; python3 tests/public.py -j $(JOBS); \
	for mode in private guard late; do python3 tests/public.py --mode "$$mode" --pilot -j $(JOBS); done

pilot: plugin
	@set -e; source ./env.sh; python3 tools/bench.py -j $(JOBS); python3 tools/analyze.py

stats:
	python3 tools/analyze.py

help:
	@printf '%s\n' 'make bootstrap  - prepare Ubuntu dependencies and build locally' \
	  'make plugin     - build the optional RTLIL pass only' \
	  'make test       - run max-closure unit tests and SAT checks' \
	  'make demo CASE=4115 PREFER=area  - compare modes and save RTL, netlists and metrics' \
	  'make verify     - differential simulation on the public cases' \
	  'make pilot      - map and time the fixed 100-design pilot'
