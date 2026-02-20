# src/swim_mcp/db/fixtures/__init__.py
"""
Database fixtures loader
Handles loading seed data from CSV files
"""
import csv
from pathlib import Path
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
import logging

logger = logging.getLogger(__name__)


def get_fixtures_dir() -> Path:
    """Get path to fixtures directory"""
    return Path(__file__).parent


def get_fixture_path(fixture_name: str) -> Path:
    """
    Get path to a fixture CSV file
    
    Args:
        fixture_name: Name of fixture (without .csv extension)
    
    Returns:
        Path to CSV file
    """
    fixtures_dir = get_fixtures_dir()
    csv_path = fixtures_dir / f"{fixture_name}.csv"
    
    if not csv_path.exists():
        raise FileNotFoundError(f"Fixture not found: {csv_path}")
    
    return csv_path


def read_fixture_csv(fixture_name: str) -> List[Dict[str, Any]]:
    """
    Read fixture data from CSV file
    
    Args:
        fixture_name: Name of fixture
    
    Returns:
        List of dictionaries with column: value pairs
    """
    csv_path = get_fixture_path(fixture_name)
    
    data = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Convert empty strings to None
            cleaned_row = {k: (v if v != '' else None) for k, v in row.items()}
            data.append(cleaned_row)
    
    return data


def load_fixture(
    session: Session,
    model_class,
    fixture_name: str,
    clear_existing: bool = False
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
    data = read_fixture_csv(fixture_name)
    
    # Insert records
    inserted = 0
    for row in data:
        try:
            record = model_class(**row)
            session.add(record)
            inserted += 1
        except Exception as e:
            logger.error(f"Error inserting row {row}: {e}")
            raise
    
    session.commit()
    logger.info(f"Inserted {inserted} records into {model_class.__tablename__}")
    
    return inserted


def load_all_fixtures(session: Session, clear_existing: bool = False) -> Dict[str, int]:
    """
    Load all fixtures into database
    
    Args:
        session: SQLAlchemy session
        clear_existing: If True, clear tables before loading
    
    Returns:
        Dictionary of fixture_name: records_inserted
    """
    from swim_mcp.db.models.processed_data import (
        DimHeartRateZones,
        DimSwimStyles,
        DimTrainingTypes,
    )
    
    fixtures = [
        ('dim_heart_rate_zones', DimHeartRateZones),
        ('dim_swim_styles', DimSwimStyles),
        ('dim_training_types', DimTrainingTypes),
    ]
    
    results = {}
    for fixture_name, model_class in fixtures:
        try:
            count = load_fixture(session, model_class, fixture_name, clear_existing)
            results[fixture_name] = count
        except FileNotFoundError:
            logger.warning(f"Fixture not found: {fixture_name}.csv (skipping)")
            results[fixture_name] = 0
        except Exception as e:
            logger.error(f"Error loading {fixture_name}: {e}")
            raise
    
    return results


__all__ = [
    'get_fixtures_dir',
    'get_fixture_path',
    'read_fixture_csv',
    'load_fixture',
    'load_all_fixtures',
]