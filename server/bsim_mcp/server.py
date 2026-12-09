"""MCP server entry point. Tools stay thin: all BSim knowledge lives in bsim_mcp.adapter."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from bsim_mcp.adapter import cli

mcp = MCPServer("bsim")


@mcp.tool()
def bsim_info() -> dict:
    """Check the connection to BSim: returns the BSimCLI.exe path (from BSIM_CLI_PATH) and the BSim version."""
    try:
        info = cli.cli_info()
    except cli.BSimCliNotConfigured as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, **info.as_dict()}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
