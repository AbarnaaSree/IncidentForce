"""Local stdio MCP server for the IncidentForce HTTP API."""

from .mcp_tools import mcp


def main() -> None:
    """Start IncidentForce MCP over stdio for a local MCP host."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
