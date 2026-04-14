# scripts/load_fixture.py
#!/usr/bin/env python
"""Load fixture data into database"""
import sys, os
import click
from swim_mcp.db import get_db_manager
from swim_mcp.db.fixtures import load_all_fixtures, load_fixture, FIXTURES
from dotenv import load_dotenv
from enums import Environment

load_dotenv()
fixture_names = [f[0] for f in FIXTURES]

@click.command()
@click.argument('fixture_name', required=False, type=click.Choice(fixture_names))
@click.option('--clear', is_flag=True, help='Clear existing data before loading')
@click.option('--all', 'load_all', is_flag=True, help='Load all fixtures')
@click.option(
    '--env',
    type=click.Choice(Environment, case_sensitive=False),
    help='Which environment for database'
)
@click.option('--path', 'data_path', help='Path to data directory')
def main(fixture_name, clear, load_all, env, data_path):
    """Load fixture data into database"""
    environment = env.value if env else os.getenv("DB_ENVIRONMENT")
    config_path = os.getenv("DB_CONFIG_FILE")
    db_manager = get_db_manager(
        config_path=config_path,
        environment=environment
    )
    
    with db_manager.get_session() as session:
        if load_all:
            click.echo("Loading all fixtures...")
            results = load_all_fixtures(session, clear_existing=clear, data_path=data_path)
            
            click.echo("\n✓ Fixtures loaded:")
            for name, count in results.items():
                click.echo(f"  {name}: {count} records")
        
        elif fixture_name:
            fixtures = dict(FIXTURES)
            if fixture_name not in fixtures:
                click.echo(f"Error: Unknown fixture '{fixture_name}'", err=True)
                click.echo(f"Available: {', '.join(fixtures.keys())}")
                sys.exit(1)
            
            model_class = fixtures[fixture_name]
            count = load_fixture(session, model_class, fixture_name,
                                  clear_existing=clear, data_path=data_path)
            
            click.echo(f"✓ Loaded {count} records into {fixture_name}")
        
        else:
            click.echo("Please specify a fixture name or use --all")
            click.echo(f"Available fixtures: {', '.join(dict(FIXTURES).keys())}")
            sys.exit(1)


if __name__ == '__main__':
    main()