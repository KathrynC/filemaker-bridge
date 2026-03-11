"""Tests for filemaker_bridge.core — mock osascript to verify
AppleScript generation, field escaping, and graceful degradation."""
import json
import pytest
from unittest.mock import patch, MagicMock
import subprocess

from filemaker_bridge.core import FileMakerBridge


def _mock_run_ok(stdout="ok"):
    """Return a mock subprocess.run that succeeds with given stdout."""
    result = MagicMock()
    result.returncode = 0
    result.stdout = stdout + "\n"
    return result


def _mock_run_fail():
    """Return a mock subprocess.run that fails."""
    result = MagicMock()
    result.returncode = 1
    result.stdout = ""
    result.stderr = "error"
    return result


def _get_script(mock_run, call_index=None):
    """Extract AppleScript from mock call (stdin mode)."""
    call = mock_run.call_args if call_index is None else mock_run.call_args_list[call_index]
    return call.kwargs.get("input", "")


class TestEscape:
    def test_plain_string(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape("hello") == "hello"

    def test_quotes(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape('say "hi"') == 'say \\"hi\\"'

    def test_backslash(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape("a\\b") == "a\\\\b"

    def test_numeric(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape(42.5) == "42.5"

    def test_newline(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape("line1\nline2") == "line1\\nline2"

    def test_tab(self):
        bridge = FileMakerBridge("TEST")
        assert bridge._escape("col1\tcol2") == "col1\\tcol2"


class TestRunApplescript:
    @patch("filemaker_bridge.core.subprocess.run")
    def test_success(self, mock_run):
        mock_run.return_value = _mock_run_ok("ok")
        bridge = FileMakerBridge("TEST")
        ok, out = bridge._run_applescript('tell application "FileMaker Pro" to return "ok"')
        assert ok is True
        assert out == "ok"

    @patch("filemaker_bridge.core.subprocess.run")
    def test_failure(self, mock_run):
        mock_run.return_value = _mock_run_fail()
        bridge = FileMakerBridge("TEST")
        ok, out = bridge._run_applescript('bad script')
        assert ok is False

    @patch("filemaker_bridge.core.subprocess.run")
    def test_timeout(self, mock_run):
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="osascript", timeout=10)
        bridge = FileMakerBridge("TEST")
        ok, out = bridge._run_applescript('long script')
        assert ok is False
        assert out == "timeout"


class TestDatabaseChecks:
    @patch("filemaker_bridge.core.subprocess.run")
    def test_ensure_database_found(self, mock_run):
        mock_run.return_value = _mock_run_ok("ok")
        bridge = FileMakerBridge("NADJA")
        assert bridge.ensure_database() is True
        script = _get_script(mock_run)
        assert 'if dbName is "NADJA" or dbName is "NADJA.fmp12"' in script

    @patch("filemaker_bridge.core.subprocess.run")
    def test_ensure_database_not_found(self, mock_run):
        mock_run.return_value = _mock_run_ok("not_found")
        bridge = FileMakerBridge("NADJA")
        assert bridge.ensure_database() is False

    @patch("filemaker_bridge.core.subprocess.run")
    def test_check_table_health_ok(self, mock_run):
        # We need two results: fields and layout
        mock_run.side_effect = [
            _mock_run_ok("field1, field2"),  # Query 1
            _mock_run_ok("MyTable")          # Query 2
        ]
        bridge = FileMakerBridge("NADJA")
        report = bridge.check_table_health("MyTable")
        assert report["healthy"] is True
        assert report["table"] == "MyTable"
        assert report["field_names"] == ["field1", "field2"]


class TestCRUD:
    @patch("filemaker_bridge.core.subprocess.run")
    def test_create_record_script_generation(self, mock_run):
        mock_run.return_value = _mock_run_ok("OK")
        bridge = FileMakerBridge("NADJA")
        fields = {"name": "Test", "value": 123}
        ok = bridge.create_record("MyTable", fields)
        
        assert ok is True
        script = _get_script(mock_run)
        assert 'tell document "NADJA"' in script
        assert 'go to layout "MyTable"' in script
        assert 'create new record' in script
        assert 'set cellValue of cell "name" to "Test"' in script
        assert 'set cellValue of cell "value" to "123"' in script

    @patch("filemaker_bridge.core.subprocess.run")
    def test_create_records_batch(self, mock_run):
        mock_run.return_value = _mock_run_ok("2")
        bridge = FileMakerBridge("NADJA")
        records = [
            {"id": "1", "data": "A"},
            {"id": "2", "data": "B"}
        ]
        res = bridge.create_records_batch("MyTable", records)
        
        assert res["created"] == 2
        script = _get_script(mock_run)
        # Verify both records are in the same script
        assert script.count('create new record') == 2
        assert 'set cellValue of cell "id" to "1"' in script
        assert 'set cellValue of cell "data" to "B"' in script
