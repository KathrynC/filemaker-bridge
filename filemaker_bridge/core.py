"""FileMaker Pro bridge — persist data via AppleScript (osascript).

Provides generic CRUD operations for any FileMaker Pro database.
All functions degrade gracefully if FileMaker is not running (return None/False).
"""
from __future__ import annotations

import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional, Tuple, Dict


class FileMakerBridge:
    """Orchestrates AppleScript calls to interact with FileMaker Pro."""

    def __init__(self, database_name: str, timeout: int = 10):
        self.database_name = database_name
        self.timeout = timeout

    def _escape(self, value: Any) -> str:
        """Escape a value for embedding in AppleScript string literals."""
        s = str(value)
        s = s.replace("\x00", "").replace("\f", "").replace("\v", "")
        s = s.replace("\\", "\\\\")
        s = s.replace('"', '\\"')
        s = s.replace("\n", "\\n")
        s = s.replace("\r", "\\r")
        s = s.replace("\t", "\\t")
        return s

    def _run_applescript(self, script: str, timeout: int | None = None) -> tuple[bool, str]:
        """Execute AppleScript via osascript stdin. Returns (success, stdout)."""
        try:
            result = subprocess.run(
                ["osascript", "-"],
                input=script,
                capture_output=True, text=True, timeout=timeout or self.timeout,
            )
            return result.returncode == 0, result.stdout.strip()
        except subprocess.TimeoutExpired:
            return False, "timeout"
        except Exception as e:
            return False, str(e)

    def send_notification(self, title: str, message: str, subtitle: str = "FYI", sound: str | None = None) -> bool:
        """Send a macOS notification."""
        cmd = ["terminal-notifier", "-title", title, "-subtitle", subtitle,
               "-message", message]
        if sound:
            cmd.extend(["-sound", sound])
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            return result.returncode == 0
        except FileNotFoundError:
            pass  # terminal-notifier not installed, fall back to osascript
        except Exception:
            return False
        
        # Fallback: osascript
        sound_clause = f' sound name "{sound}"' if sound else ""
        script = (f'display notification "{self._escape(message)}" with title '
                  f'"{self._escape(title)}" subtitle "{self._escape(subtitle)}"{sound_clause}')
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def ensure_database(self) -> bool:
        """Check if the database is open in FileMaker Pro. Return True if ready."""
        script = f'''tell application "FileMaker Pro"
      if (count of databases) > 0 then
        repeat with db in databases
          set dbName to name of db
          if dbName is "{self.database_name}" or dbName is "{self.database_name}.fmp12" then return "ok"
        end repeat
      end if
      return "not_found"
    end tell'''
        ok, out = self._run_applescript(script)
        return ok and out == "ok"

    def check_table_health(self, table: str) -> dict:
        """Check a single table's health: existence, layout reachability, metadata."""
        issues = []

        # Query 1: get field names from the table layer
        field_script = f'''tell application "FileMaker Pro"
      tell database "{self.database_name}"
        tell table "{self._escape(table)}"
          return name of every field
        end tell
      end tell
    end tell'''
        field_ok, field_out = self._run_applescript(field_script)
        exists = field_ok and field_out not in ("", "timeout")
        field_names = []
        if exists and field_out:
            field_names = [f.strip() for f in field_out.split(",") if f.strip()]

        if not exists:
            issues.append("table does not exist or is inaccessible")

        # Query 2: verify the layout is reachable
        layout_script = f'''tell application "FileMaker Pro"
      tell document "{self.database_name}.fmp12"
        go to layout "{self._escape(table)}"
        return name of current layout
      end tell
    end tell'''
        layout_ok, layout_out = self._run_applescript(layout_script)
        layout_exists = layout_ok and layout_out == table
        
        if not layout_exists:
            fallback_layout_script = f'''tell application "FileMaker Pro"
      tell document "{self.database_name}"
        go to layout "{self._escape(table)}"
        return name of current layout
      end tell
    end tell'''
            fallback_ok, fallback_out = self._run_applescript(fallback_layout_script)
            layout_exists = fallback_ok and fallback_out == table

        if not layout_exists:
            issues.append("layout does not exist or is inaccessible")

        healthy = exists and layout_exists
        return {
            "table": table,
            "exists": exists,
            "layout_exists": layout_exists,
            "field_names": field_names,
            "healthy": healthy,
            "issues": issues,
        }

    def create_record(self, table: str, fields: dict[str, Any], *, verify: bool = False):
        """Create a single record in the given table."""
        set_lines = []
        for fname, fval in fields.items():
            set_lines.append(
                f'        set cellValue of cell "{self._escape(fname)}" to "{self._escape(fval)}"'
            )
        sets = "\n".join(set_lines)
        
        return_expr = "recCount as text" if verify else '"OK"'
        script = f'''tell application "FileMaker Pro"
      activate
      tell document "{self.database_name}"
        go to layout "{self._escape(table)}"
        create new record
      end tell
      tell database "{self.database_name}"
        tell table "{self._escape(table)}"
          set recCount to count of records
          tell record recCount
{sets}
          end tell
        end tell
        return {return_expr}
      end tell
    end tell'''
        ok, out = self._run_applescript(script, timeout=20)

        if not verify:
            return ok

        # --- Verification mode ---
        if not ok:
            return {"success": False, "record_index": None, "verified": {}, "all_matched": False}

        try:
            rec_idx = int(out)
        except (ValueError, TypeError):
            return {"success": False, "record_index": None, "verified": {}, "all_matched": False}

        # Simplified verification: check all fields match
        verified: dict[str, dict] = {}
        for fname, fval in fields.items():
            get_script = f'''tell application "FileMaker Pro"
      tell database "{self.database_name}"
        tell table "{self._escape(table)}"
          tell record {rec_idx}
            return (get cellValue of cell "{self._escape(fname)}") as text
          end tell
        end tell
      end tell
    end tell'''
            get_ok, get_out = self._run_applescript(get_script)
            written = str(fval)
            verified[fname] = {
                "written": written,
                "read_back": get_out if get_ok else "",
                "match": get_out == written if get_ok else False,
            }

        all_matched = all(v["match"] for v in verified.values())
        return {
            "success": True,
            "record_index": rec_idx,
            "verified": verified,
            "all_matched": all_matched,
        }

    def create_records_batch(self, table: str, records: list[dict[str, Any]]) -> dict[str, int | list]:
        """Create multiple records in a single AppleScript invocation."""
        if not records:
            return {"created": 0, "failed": 0, "errors": []}

        blocks = []
        for i, fields in enumerate(records):
            set_lines = []
            for fname, fval in fields.items():
                set_lines.append(
                    f'          set cellValue of cell "{self._escape(fname)}" to "{self._escape(fval)}"'
                )
            sets = "\n".join(set_lines)
            blocks.append(f'''    -- record {i + 1}
        go to layout "{self._escape(table)}"
        create new record
        tell database "{self.database_name}"
          tell table "{self._escape(table)}"
            set recCount to count of records
            tell record recCount
{sets}
            end tell
          end tell
        end tell''')

        all_blocks = "\n".join(blocks)
        script = f'''tell application "FileMaker Pro"
      activate
      tell document "{self.database_name}"
{all_blocks}
      end tell
      return "{len(records)}"
    end tell'''

        timeout = 20 + 5 * len(records)
        ok, out = self._run_applescript(script, timeout=timeout)

        if ok:
            return {"created": len(records), "failed": 0, "errors": []}
        return {"created": 0, "failed": len(records), "errors": [out]}

    def find_records(self, table: str, field: str, value: str) -> str | None:
        """Find records where field equals value. Returns matched value(s) or None."""
        script = f'''tell application "FileMaker Pro"
      tell database "{self.database_name}"
        tell table "{self._escape(table)}"
          set recCount to count of every record
          set resultText to ""
          repeat with i from 1 to recCount
            tell record i
              if (get cell "{self._escape(field)}") as text is "{self._escape(value)}" then
                set resultText to resultText & (get cell "{self._escape(field)}") as text & linefeed
              end if
            end tell
          end repeat
          return resultText
        end tell
      end tell
    end tell'''
        ok, out = self._run_applescript(script)
        if ok and out.strip():
            return out.strip()
        return None

    def get_field_value(self, table: str, field: str, match_field: str, match_value: str) -> str | None:
        """Get a specific field value from the first record matching match_field=match_value."""
        script = f'''tell application "FileMaker Pro"
      tell database "{self.database_name}"
        tell table "{self._escape(table)}"
          set recCount to count of every record
          repeat with i from 1 to recCount
            tell record i
              if (get cell "{self._escape(match_field)}") as text is "{self._escape(match_value)}" then
                return (get cell "{self._escape(field)}") as text
              end if
            end tell
          end repeat
          return "NOT_FOUND"
        end tell
      end tell
    end tell'''
        ok, out = self._run_applescript(script)
        if ok and out != "NOT_FOUND":
            return out
        return None
