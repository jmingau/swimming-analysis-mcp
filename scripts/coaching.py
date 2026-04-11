"""
scripts/coaching.py

MCP Coaching Server
"""
from swim_mcp.servers.coaching import coaching
import click


@click.command()
@click.option('--transport', '-t', 
              type=click.Choice(['stdio', 'http']),
              default="stdio", help='Transport protocol')
@click.option('--host', default="127.0.0.1", help='Host address')
@click.option('--port', default=6000, help='Port number')
def main(transport, host, port):
    coaching.disable(tags={"admin", "write"})
    if transport == "http":
        coaching.run(transport=transport, host=host, port=port)
    else:
        coaching.run()


if __name__ == "__main__":
    main()