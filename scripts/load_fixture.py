# scripts/load_fixture.py
#!/usr/bin/env python
"""Load fixture data into database"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import click
from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import load_all_fixtures, load_fixture
from swim_mcp.db.models.processed_data import (
    DimHeartRateZones,
    DimSwimStyles,
    DimTrainingTypes,
)


FIXTURES = {
    'dim_heart_rate_zones': DimHeartRateZones,
    'dim_swim_styles': DimSwimStyles,
    'dim_training_types': DimTrainingTypes,
}


@click.command()
@click.argument('fixture_name', required=False)
@click.option('--clear', is_flag=True, help='Clear existing data before loading')
@click.option('--all', 'load_all', is_flag=True, help='Load all fixtures')
def main(fixture_name, clear, load_all):
    """Load fixture data into database"""
    
    db_manager = get_db_manager(
        config_path="conf/db.yaml",
        environment="development"
    )
    
    with db_manager.get_session() as session:
        if load_all:
            click.echo("Loading all fixtures...")
            results = load_all_fixtures(session, clear_existing=clear)
            
            click.echo("\n✓ Fixtures loaded:")
            for name, count in results.items():
                click.echo(f"  {name}: {count} records")
        
        elif fixture_name:
            if fixture_name not in FIXTURES:
                click.echo(f"Error: Unknown fixture '{fixture_name}'", err=True)
                click.echo(f"Available: {', '.join(FIXTURES.keys())}")
                sys.exit(1)
            
            model_class = FIXTURES[fixture_name]
            count = load_fixture(session, model_class, fixture_name, clear_existing=clear)
            
            click.echo(f"✓ Loaded {count} records into {fixture_name}")
        
        else:
            click.echo("Please specify a fixture name or use --all")
            click.echo(f"Available fixtures: {', '.join(FIXTURES.keys())}")
            sys.exit(1)


if __name__ == '__main__':
    main()