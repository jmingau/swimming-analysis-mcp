# src/swim_mcp/cli/commands.py
import click
from swim_mcp.db.utils import get_sql_schema, get_sql_dir


@click.group()
def cli():
    """Swimming Analysis MCP CLI"""
    pass


@cli.command()
@click.argument('schema', type=click.Choice(['raw_data', 'processed_data', 'analysis_data']))
def show_schema(schema):
    """Show SQL schema for a given schema name"""
    try:
        sql = get_sql_schema(schema)
        click.echo(sql)
    except FileNotFoundError as e:
        click.echo(f"Error: {e}", err=True)


@cli.command()
def list_schemas():
    """List available SQL schemas"""
    sql_dir = get_sql_dir()
    schemas = [f.stem for f in sql_dir.glob('*.sql')]
    
    click.echo("Available schemas:")
    for schema in schemas:
        click.echo(f"  - {schema}")


if __name__ == '__main__':
    cli()