.PHONY: help setup install sync test format clean run dev postgres mysql test-cov lint init-db reset-db seed-fixtures load-fixture load-all-fixtures export-fixtures init-db-full shell

help:
	@echo "Personal Swimming Analysis MCP - Development Commands"
	@echo ""
	@echo "  make setup       - Initial project setup"
	@echo "  make install     - Install package with UV"
	@echo "  make sync        - Sync dependencies with UV"
	@echo "  make dev         - Install with dev dependencies"
	@echo "  make postgres    - Install with PostgreSQL support"
	@echo "  make test        - Run tests"
	@echo "  make format      - Format code"
	@echo "  make lint        - Lint code"
	@echo "  make clean       - Clean generated files"
	@echo "  make init-db     - Initialize database"
	@echo "  make reset-db    - Reset database (WARNING: deletes all data)"

setup:
	@echo "Setting up project..."
	cp -n .env.example .env || true
	cp -n conf/db.example.yaml conf/db.yaml || true
	mkdir -p logs data/uploads data/temp
	touch data/.gitkeep logs/.gitkeep
	@echo "✓ Project setup complete!"
	@echo ""
	@echo "Next steps:"
	@echo "  1. Review and update .env and conf/db.yaml"
	@echo "  2. Run 'make dev' to install dependencies"
	@echo "  3. Run 'make init-db' to initialize database"

install:
	uv pip install -e .

sync:
	uv pip sync

dev:
	uv pip install -e ".[dev]"

postgres:
	uv pip install -e ".[postgres]"

mysql:
	uv pip install -e ".[mysql]"

test:
	uv run pytest

test-cov:
	uv run pytest --cov --cov-report=html
	@echo "Coverage report generated in htmlcov/index.html"

format:
	uv run black src/ tests/
	uv run ruff check --fix src/ tests/

lint:
	uv run ruff check src/ tests/

clean:
	rm -rf build/ dist/ *.egg-info
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov/
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	@echo "✓ Cleaned build artifacts"

init-db:
	uv run python scripts/init_db.py

reset-db:
	@echo "⚠️  WARNING: This will delete all data!"
	@read -p "Are you sure? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		rm -f data/dev.db; \
		uv run python scripts/init_db.py; \
		echo "✓ Database reset complete"; \
	fi

# Seed all fixtures
seed-fixtures:
	uv run python scripts/seed_data.py

# Load specific fixture
load-fixture:
	@read -p "Fixture name: " fixture; \
	uv run python scripts/load_fixture.py $$fixture

# Load all fixtures
load-all-fixtures:
	uv run python scripts/load_fixture.py --all

# Export current data to fixtures (for backup/update)
export-fixtures:
	@echo "Exporting fixtures from database..."
	uv run python scripts/export_fixtures.py
	@echo "✓ Fixtures exported to src/swim_mcp/db/fixtures/"

# Complete database setup
init-db-full: init-db seed-fixtures
	@echo "✓ Database initialized and seeded!"

shell:
	uv run ipython
