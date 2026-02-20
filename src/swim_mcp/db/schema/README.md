# Database SQL Schemas

This directory contains exported PostgreSQL schemas for reference and documentation.

⚠️ **Important**: These are for **reference only**. The actual database schema is 
defined in the SQLAlchemy models in `../models/`.

## Files

- `raw_data.sql` - Raw data schema export
- `processed_data.sql` - Processed data schema export  
- `analysis_data.sql` - Analysis data schema export

## Updating Schemas

When the database schema changes:

1. Update SQLAlchemy models in `../models/`
2. Export updated schema from PostgreSQL:
```bash
	pg_dump -h localhost -U user -d swimming_db --schema=raw_data --schema-only > src/swim_mcp/db/sql/raw_data.sql
	pg_dump -h localhost -U user -d swimming_db --schema=processed_data --schema-only > src/swim_mcp/db/sql/processed_data.sql
	pg_dump -h localhost -U user -d swimming_db --schema=analysis_data --schema-only > src/swim_mcp/db/sql/analysis_data.sql
```

## Usage

These SQL files can be used to:
- Understand the production PostgreSQL schema
- Reference constraints and indexes
- Compare with SQLAlchemy models
- Manual database setup (not recommended)