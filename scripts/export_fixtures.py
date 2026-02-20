# scripts/export_fixtures.py
#!/usr/bin/env python
"""Export current database data to fixture CSV files"""
import sys
from pathlib import Path
import csv
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import get_fixtures_dir
from swim_mcp.db.models.processed_data import (
    DimHeartRateZones,
    DimSwimStyles,
    DimTrainingTypes,
)


EXPORTS = [
    ('dim_heart_rate_zones', DimHeartRateZones),
    ('dim_swim_styles', DimSwimStyles),
    ('dim_training_types', DimTrainingTypes),
]


def export_to_csv(session, model_class, filename):
    """Export model data to CSV"""
    records = session.query(model_class).all()
    
    if not records:
        print(f"  No records found for {filename}")
        return 0
    
    fixtures_dir = get_fixtures_dir()
    csv_path = fixtures_dir / f"{filename}.csv"
    
    # Get column names from model
    columns = [col.name for col in model_class.__table__.columns]
    
    # Archive old file if exists
    if csv_path.exists():
        archive_dir = fixtures_dir / 'archived'
        archive_dir.mkdir(exist_ok=True)
        
        timestamp = datetime.now().strftime('%Y%m%d')
        archive_path = archive_dir / f"{filename}_{timestamp}.csv"
        
        csv_path.rename(archive_path)
        print(f"  Archived old file to: {archive_path.name}")
    
    # Write new CSV
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        
        for record in records:
            row = {col: getattr(record, col) for col in columns}
            writer.writerow(row)
    
    print(f"  Exported {len(records)} records to {filename}.csv")
    return len(records)


def main():
    """Export all fixtures"""
    db_manager = get_db_manager(
        config_path="conf/db.yaml",
        environment="development"
    )
    
    print("Exporting fixtures from database...\n")
    
    with db_manager.get_session() as session:
        total = 0
        for filename, model_class in EXPORTS:
            count = export_to_csv(session, model_class, filename)
            total += count
    
    print(f"\n✓ Exported {total} total records")


if __name__ == '__main__':
    main()