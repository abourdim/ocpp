.PHONY: install test lint start stop docker clean captures help

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install:  ## Install Python dependencies
	pip install aiohttp websockets --break-system-packages 2>/dev/null || pip install aiohttp websockets

test:  ## Run smoke test + integration tests
	python3 tests/smoke_test.py
	python3 tests/multi_cp_test.py

lint:  ## Syntax check all Python files
	@echo "Checking syntax..."
	@python3 -c "import py_compile; [py_compile.compile(f, doraise=True) for f in ['csms-sim/app.py','station-sim/app.py','ev-sim/app.py','web-launcher.py']]" && echo "✓ All Python files OK"
	@for f in csms-sim/static/index.html station-sim/static/index.html ev-sim/static/index.html launcher.html; do \
		s=$$(grep -c '<script>' $$f); c=$$(grep -c '</script>' $$f); \
		[ "$$s" -eq "$$c" ] && echo "✓ $$f" || echo "✗ $$f (script tag mismatch)"; \
	done

start:  ## Start all simulators (background)
	python3 csms-sim/app.py &
	sleep 2
	python3 station-sim/app.py &
	sleep 2
	python3 ev-sim/app.py &
	@echo "All simulators started. UIs: :9001 :8080 :8081"

stop:  ## Stop all simulators
	-pkill -f "csms-sim/app.py" 2>/dev/null
	-pkill -f "station-sim/app.py" 2>/dev/null
	-pkill -f "ev-sim/app.py" 2>/dev/null
	@echo "All simulators stopped."

web:  ## Start web launcher
	python3 web-launcher.py

docker:  ## Build and start with Docker Compose
	docker compose up -d --build

docker-down:  ## Stop Docker Compose
	docker compose down

captures:  ## Generate protocol captures
	python3 -m protocol_common.generate_captures

clean:  ## Remove logs, caches, generated files
	rm -rf .logs/ __pycache__/ */__pycache__/ */*/__pycache__/
	rm -f csms_cdrs.json csms_tags.json
	@echo "Cleaned."

package:  ## Build distribution zip
	@cd .. && zip -r ecosystem.zip ecosystem/ \
		-x "ecosystem/__pycache__/*" "ecosystem/*/__pycache__/*" \
		-x "ecosystem/.logs/*" "ecosystem/ocpp-common/ocpp_common.egg-info/*" \
		-x "ecosystem/ocpp-common/ocpp_common/__pycache__/*" && \
		echo "Built ../ecosystem.zip"

bump:  ## Bump version: make bump V=3.0.0
	@if [ -z "$(V)" ]; then echo "Usage: make bump V=x.y.z"; exit 1; fi
	@echo "$(V)" > VERSION
	@echo "Bumped to $(V)"
	@echo "Remember to update CHANGELOG.md"
