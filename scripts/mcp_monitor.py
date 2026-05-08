"""
scripts/mcp_monitor.py

MCP Monitor server for application monitoring and log inspection.
"""
from dotenv import load_dotenv
import click

load_dotenv()

from swim_mcp.servers.monitor import monitor


@click.command()
@click.option('--transport', '-t', 
              type=click.Choice(['stdio', 'http']),
              default="stdio", help='Transport protocol')
@click.option('--host', default="127.0.0.1", help='Host address')
@click.option('--port', default=6100, help='Port number')
def main(transport, host, port):
    if transport == "http":
        monitor.run(transport=transport, host=host, port=port)
    else:
        monitor.run()


if __name__ == "__main__":
    main()