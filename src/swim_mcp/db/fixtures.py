# src/swim_mcp/db/fixtures.py
"""
Database fixtures loader
Handles loading seed data from CSV files
"""
import csv
from pathlib import Path
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import insert
from .models.processed_data import (
    DimHeartRateZones,
    DimSwimStyles,
    DimTrainingTypes,
    DimSwimCombinations,
    DimPools,
    DimTrainingPlans
)
from datetime import datetime
from ..utils.elt import to_datetime
import logging, os

logger = logging.getLogger(__name__)
FIXTURES = [
    ('dim_heart_rate_zones', DimHeartRateZones),
    ('dim_swim_styles', DimSwimStyles),
    ('dim_training_types', DimTrainingTypes),
    ('dim_training_plans', DimTrainingPlans),
    ('dim_swim_combinations', DimSwimCombinations),
    ('dim_pools', DimPools)
]

def get_fixtures_dir(data_path: str, mkdir: bool=False) -> Path:
    """Get path to fixtures directory"""
    fixtures_dir = data_path or os.getenv('DATA_DIR')
    if not fixtures_dir:
        raise FileNotFoundError("No data directory specified")
    data_path = Path(fixtures_dir) / 'fixtures'
    if mkdir and not data_path.exists():
        data_path.mkdir()
    elif not data_path.exists():
        raise FileNotFoundError(f"Data directory not found: {data_path}")
    
    return data_path


def get_fixture_path(fixture_name: str, data_path: str) -> Path:
    """
    Get path to a fixture CSV file
    
    Args:
        fixture_name: Name of fixture (without .csv extension)
    
    Returns:
        Path to CSV file
    """
    fixtures_dir = get_fixtures_dir(data_path)
    csv_path = fixtures_dir / f"{fixture_name}.csv"
    
    if not csv_path.exists():
        raise FileNotFoundError(f"Fixture not found: {csv_path}")
    
    return csv_path


def read_fixture_csv(fixture_name: str, data_path: str) -> List[Dict[str, Any]]:
    """
    Read fixture data from CSV file
    
    Args:
        fixture_name: Name of fixture
    
    Returns:
        List of dictionaries with column: value pairs
    """
    csv_path = get_fixture_path(fixture_name, data_path)
    
    data = []
    EXCLUDED = {'created_at', 'updated_at'}
    DATE_COLUMNS = ['start_date', 'end_date']
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Convert empty strings to None
            cleaned_row = {k: ((to_datetime(v) if k in DATE_COLUMNS else v) if v != '' else None) for k, v in row.items() if k not in EXCLUDED}
            data.append(cleaned_row)
    
    return data


def load_fixture(
    session: Session,
    model_class,
    fixture_name: str,
    clear_existing: bool = False,
    data_path: str = None
) -> int:
    """
    Load fixture data into database table
    
    Args:
        session: SQLAlchemy session
        model_class: SQLAlchemy model class
        fixture_name: Name of CSV fixture file
        clear_existing: If True, delete existing records first
    
    Returns:
        Number of records inserted
    """
    logger.info(f"Loading fixture: {fixture_name}")
    
    # Clear existing data if requested
    if clear_existing:
        deleted = session.query(model_class).delete()
        logger.info(f"Deleted {deleted} existing records")
    
    # Read CSV data
    data = read_fixture_csv(fixture_name, data_path)
    if not data:
        logger.warning(f"No data found for {fixture_name}")
        return 0
    
    # Insert records
    try:
        session.execute(insert(model_class), data)
        session.commit()
        inserted = len(data)
    except Exception as e:
        session.rollback()
        logger.error(f"Error inserting: {e}")
        raise
    
    logger.info(f"Inserted {inserted} records into {model_class.__tablename__}")  
    return inserted


def load_all_fixtures(session: Session, clear_existing: bool = False, data_path: str = None) -> Dict[str, int]:
    """
    Load all fixtures into database
    
    Args:
        session: SQLAlchemy session
        clear_existing: If True, clear tables before loading
    
    Returns:
        Dictionary of fixture_name: records_inserted
    """
    results = {}
    for fixture_name, model_class in FIXTURES:
        try:
            count = load_fixture(session, model_class, fixture_name, clear_existing, data_path)
            results[fixture_name] = count
        except FileNotFoundError:
            logger.warning(f"Fixture not found: {fixture_name}.csv (skipping)")
            results[fixture_name] = 0
        except Exception as e:
            logger.error(f"Error loading {fixture_name}: {e}")
            raise
    
    return results


def export_all_fixtures(session: Session, data_path) -> int:
    """
    Export all fixture data to CSV files
    
    Args:
        session: SQLAlchemy session
    """
    total = 0
    for fixture_name, model_class in FIXTURES:
        try:
            count = export_to_csv(session, model_class, fixture_name, data_path=data_path)
            total += count
        except Exception as e:
            logger.error(f"Error exporting {fixture_name}: {e}")

    return total


def export_to_csv(session, model_class, filename, data_path: str = None):
    """Export model data to CSV"""
    records = session.query(model_class).all()
    
    if not records:
        logger.warning(f"No records found for {filename}")
        return 0
    
    fixtures_dir = get_fixtures_dir(data_path, mkdir=True)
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
        logger.info(f"Archived old file to: {archive_path.name}")
    
    # Write new CSV
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        
        for record in records:
            row = {col: getattr(record, col) for col in columns}
            writer.writerow(row)
    
    logger.info(f"Exported {len(records)} records to {filename}.csv")
    return len(records)


__all__ = [
    'get_fixtures_dir',
    'get_fixture_path',
    'read_fixture_csv',
    'load_fixture',
    'load_all_fixtures',
    'export_all_fixtures',
]