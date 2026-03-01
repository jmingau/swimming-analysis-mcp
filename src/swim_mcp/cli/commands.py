# src/swim_mcp/cli/commands.py
import click
from swim_mcp.db.utils import get_sql_schema, get_sql_dir
from swim_mcp.utils.jwt import generate_token, verify_token, AuthConfigError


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


@cli.group()
def token():
    """JWT bearer token management."""
    pass


@token.command("generate")
@click.option("--sub", required=True, help="Subject (e.g. agent name or user id)")
@click.option("--exp", type=int, default=None, help="Expiration in days (overrides .env default)")
@click.option("--scope", default="", help="Permission scope (e.g. 'read', 'read write')")
def token_generate(sub: str, exp: int | None, scope: str):
    """Generate a signed JWT bearer token."""
    try:
        token_str, expire_days = generate_token(sub=sub, exp_days=exp, scope=scope)
    except AuthConfigError as e:
        raise click.ClickException(str(e))

    click.echo(f"\nGenerated JWT token (expires in {expire_days} days):")
    click.echo("-" * 60)
    click.echo(token_str)
    click.echo("-" * 60)


@token.command("verify")
@click.argument("token_str")
def token_verify(token_str: str):
    """Verify and decode a JWT token (for debugging)."""
    try:
        decoded = verify_token(token_str)
        click.echo("✓ Token is valid")
        for k, v in decoded.items():
            click.echo(f"  {k}: {v}")
    except AuthConfigError as e:
        raise click.ClickException(str(e))
    except Exception as e:
        raise click.ClickException(str(e))


if __name__ == '__main__':
    cli()