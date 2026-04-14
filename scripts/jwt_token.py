"""
scripts/jwt_token.py

Generate and verify JWT bearer tokens
"""
from swim_mcp.utils.jwt_token import generate_token, verify_token, AuthConfigError
from dotenv import load_dotenv
import click


@click.group()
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
    load_dotenv()
    token()