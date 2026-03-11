# FileMaker Bridge

A robust Python interface to **FileMaker Pro** on macOS, utilizing AppleScript (`osascript`) for direct, authenticated interaction without requiring the Data API (REST) to be enabled.

This tool was originally developed as part of the **NADJA** "Absolute Reality" engine to provide a rich-client GUI and persistence layer for autonomous LLM agents.

## Features

- **Direct AppleScript Integration:** Perform CRUD operations directly on open FileMaker databases.
- **Generic CRUD:** Create, find, and update records in any table/layout.
- **Batch Processing:** Create hundreds of records in a single optimized AppleScript call.
- **PostOffice Relay:** A built-in pattern for reliable asynchronous record creation.
- **Health Checks:** Verify table existence and layout reachability programmatically.
- **Bulletproof Escaping:** Handles complex strings, quotes, and control characters to prevent AppleScript corruption.

## Installation

### Prerequisites

- **macOS** (required for AppleScript/osascript).
- **FileMaker Pro** installed and running.

### Basic Setup

```bash
pip install .
```

## Usage

```python
from filemaker_bridge import FileMakerBridge

# Initialize for a specific database
fm = FileMakerBridge("MyDatabase")

# Ensure database is open
if fm.ensure_database():
    # Create a record
    fm.create_record("Contacts", {
        "First Name": "André",
        "Last Name": "Breton",
        "Note": "Beauty will be convulsive..."
    })

    # Batch create
    fm.create_records_batch("Logs", [
        {"Type": "Alert", "Msg": "System Online"},
        {"Type": "Info", "Msg": "Heartbeat"}
    ])

    # Find a record
    result = fm.get_field_value("Contacts", "Last Name", "First Name", "André")
    print(f"Found: {result}")
```

## Running Tests

The bridge includes a comprehensive suite of mocked tests that verify AppleScript generation without requiring a live FileMaker installation.

```bash
pytest tests/test_bridge.py
```

## Why the Bridge?

FileMaker Pro provides an exceptional "Human-in-the-Loop" interface for AI systems. By using FileMaker as the "Absolute Reality" surface, you can provide LLMs with a structured, persistent memory that is simultaneously editable and auditable by humans. This bridge provides the low-level "nerves" connecting Python logic to that visual surface.

## License

MIT
