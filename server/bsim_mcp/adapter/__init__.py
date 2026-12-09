"""Adapter layer: the only code that knows BSimCLI's flags and the model XML layout.

Everything else (the MCP tools) talks to BSim through this package, so the
tools can later be pointed at a different simulation core.
"""
