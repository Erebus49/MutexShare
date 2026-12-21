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

build/mutex_share.so: src/mutex_share.cc src/closure.h src/scheduling.inc tools/build-plugin.sh local/bin/yosys-config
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
	  'make pilot      - map and time the fixed 100-design pilot' \
      'make v2-test    - run SAT and solver regression tests' \
      'make v2-demo CASE=0226 V2_PREFER=tns - run all candidates and MIP' \
      'make v2-study   - regenerate the two fixed cohorts and verify outputs' \
      'make v2-report  - recompute summary CSVs from the saved measurements'

.PHONY: v2-test v2-demo v2-study v2-report
V2_PREFER ?= tns
v2-test: test
	source ./env.sh && python3 tests/binding.py && python3 tests/v2_native.py && python3 tests/cec.py

v2-demo: plugin
	@set -e; source ./env.sh; d=$$(mktemp -d "$$MS_ROOT/build/v2-demo.XXXXXXXX"); \
	python3 tools/v2_choose.py "$(CASE)" "$$d/result" --priority "$(V2_PREFER)" -j $(JOBS)

v2-study: plugin
	@set -e; source ./env.sh; mkdir -p reports/v2; \
	python3 tools/v2_flow.py --split both --modes base native guard private late partial timed -j $(JOBS) --force; \
	python3 tools/bind.py --split both --force; \
	python3 tests/v2_outputs.py --split both --direct --force; python3 tests/v2_outputs.py --split both --force; \
	python3 tests/v2_outputs.py --split both --selected --force -j $(JOBS); \
	python3 tools/v2_report.py

v2-report:
	source ./env.sh && python3 tools/v2_report.py --from-csv
