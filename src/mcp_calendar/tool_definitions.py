"""Names, descriptions and input schemas of the calendar tools."""

from mcp.types import Tool

TOOLS: list[Tool] = [
    Tool(
        name="list_calendars",
        description="List all accessible Google Calendars with their IDs, names, and access roles.",
        input_schema={
            "type": "object",
            "properties": {},
        },
    ),
    Tool(
        name="read_calendar_events",
        description="Read calendar events by calendar name, date range, or calendar ID. Returns list of events with full details.",
        input_schema={
            "type": "object",
            "properties": {
                "calendar_id": {"type": "string", "description": "Calendar ID (optional, defaults to WBSO calendar)"},
                "calendar_name": {"type": "string", "description": "Calendar name to filter by (optional)"},
                "start_date": {"type": "string", "description": "Start date in ISO format (YYYY-MM-DD or ISO datetime)"},
                "end_date": {"type": "string", "description": "End date in ISO format (YYYY-MM-DD or ISO datetime)"},
            },
        },
    ),
    Tool(
        name="summarize_calendar_events",
        description="Summarize calendar events with total count, number of unique days, and total hours.",
        input_schema={
            "type": "object",
            "properties": {
                "calendar_id": {"type": "string", "description": "Calendar ID (optional, defaults to WBSO calendar)"},
                "calendar_name": {"type": "string", "description": "Calendar name to filter by (optional)"},
                "start_date": {"type": "string", "description": "Start date in ISO format (YYYY-MM-DD or ISO datetime)"},
                "end_date": {"type": "string", "description": "End date in ISO format (YYYY-MM-DD or ISO datetime)"},
            },
        },
    ),
    Tool(
        name="create_calendar_event",
        description="Create a calendar event (dummy for testing). Returns event object that can be written to calendar.",
        input_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Event title/summary"},
                "start_time": {"type": "string", "description": "Start time in ISO datetime format"},
                "end_time": {"type": "string", "description": "End time in ISO datetime format"},
                "description": {"type": "string", "description": "Event description (optional)"},
                "calendar_id": {"type": "string", "description": "Target calendar ID (optional)"},
                "location": {"type": "string", "description": "Event location (optional)"},
                "extended_properties": {
                    "type": "object",
                    "description": "Extended properties for WBSO metadata (optional)",
                },
            },
            "required": ["summary", "start_time", "end_time"],
        },
    ),
    Tool(
        name="write_calendar_events",
        description="Write created calendar events directly to the calendar. Accepts list of event objects.",
        input_schema={
            "type": "object",
            "properties": {
                "events": {
                    "type": "array",
                    "description": "List of event objects to write (from create_calendar_event or external)",
                    "items": {"type": "object"},
                },
                "calendar_id": {"type": "string", "description": "Target calendar ID (optional)"},
            },
            "required": ["events"],
        },
    ),
    Tool(
        name="detect_duplicates_conflicts",
        description="Detect duplicate events and conflicts (overlapping events) in calendar.",
        input_schema={
            "type": "object",
            "properties": {
                "calendar_id": {"type": "string", "description": "Target calendar ID (optional)"},
                "start_date": {"type": "string", "description": "Date range start in ISO format"},
                "end_date": {"type": "string", "description": "Date range end in ISO format"},
                "events": {
                    "type": "array",
                    "description": "Optional list of events to check against existing calendar events",
                    "items": {"type": "object"},
                },
            },
        },
    ),
    Tool(
        name="edit_calendar_event",
        description="Edit an existing calendar event. Updates specified fields.",
        input_schema={
            "type": "object",
            "properties": {
                "calendar_id": {"type": "string", "description": "Target calendar ID (optional)"},
                "event_id": {"type": "string", "description": "Event ID to update"},
                "updates": {
                    "type": "object",
                    "description": "Dictionary of fields to update (summary, description, start, end, etc.)",
                },
            },
            "required": ["event_id", "updates"],
        },
    ),
    Tool(
        name="delete_calendar_event",
        description="Delete a calendar event by ID.",
        input_schema={
            "type": "object",
            "properties": {
                "calendar_id": {"type": "string", "description": "Target calendar ID (optional)"},
                "event_id": {"type": "string", "description": "Event ID to delete"},
            },
            "required": ["event_id"],
        },
    ),
]
