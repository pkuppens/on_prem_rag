#!/usr/bin/env python3
"""
MCP Calendar Server Entry Point

This module allows running the MCP calendar server as a module:
    python -m mcp_calendar

Author: AI Assistant
Created: 2025-11-15
"""

from mcp_calendar.calendar_server import main_sync

if __name__ == "__main__":
    main_sync()
