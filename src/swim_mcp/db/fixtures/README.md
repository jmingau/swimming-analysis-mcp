# Database Fixtures

Initialization and seed data for dimension tables.

## Files

| File | Table | Description |
|------|-------|-------------|
| `dim_heart_rate_zones.csv` | dim_heart_rate_zones | Heart rate zone definitions |
| `dim_swim_styles.csv` | dim_swim_styles | Swimming style master data |
| `dim_swim_combinations.csv` | dim_swim_combinations | Customed Swimming combinations data base on master styles |
| `dim_training_types.csv` | dim_training_types | Training type definitions |

## File Naming Convention

- **Current/Active**: `{table_name}.csv`
- **Archived/Versioned**: `archived/{table_name}_{YYYYMMDD}.csv`

## Usage

### Load fixtures into database:
```bash
# Load all fixtures
make seed-fixtures

# Load specific fixture
uv run python scripts/load_fixture.py dim_heart_rate_zones
```

### From Python code:
```python
from swim_mcp.db.fixtures import load_fixture, load_all_fixtures

# Load specific fixture
load_fixture('dim_heart_rate_zones')

# Load all fixtures
load_all_fixtures()
```

## Data Format

CSV format with headers matching table column names:
```csv
zone_id,zone_name,heart_rate_min,heart_rate_max,description
1,主动恢复区,40,120,低强度恢复训练
2,有氧耐力区,120,140,提升有氧能力
...
```

## Updating Fixtures

When dimension data changes:

1. Update the CSV file
2. Optionally archive old version:
```bash
   cp dim_heart_rate_zones.csv archived/dim_heart_rate_zones_$(date +%Y%m%d).csv
```
3. Commit changes to git