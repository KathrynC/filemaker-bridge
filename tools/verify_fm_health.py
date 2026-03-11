#!/usr/bin/env python3
"""Real-FileMaker integration test tool for NADJA.fmp12 health verification.

NOT part of the pytest suite — requires FileMaker Pro to be running with
NADJA.fmp12 open.

Usage:
    python tools/verify_fm_health.py                         # all tables health check
    python tools/verify_fm_health.py --table FamilyMembers   # single table
    python tools/verify_fm_health.py --canary                # write + read-back test record
    python tools/verify_fm_health.py --escape-test           # test escape edge cases live
"""
import argparse
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from stock_simulator.filemaker_bridge import (
    ensure_database,
    check_table_health,
    check_all_tables_health,
    create_record,
    find_records,
    _VALID_FM_TABLES,
)


def run_health_check(table=None):
    """Check health of one or all tables."""
    if table:
        if table not in _VALID_FM_TABLES:
            print(f"ERROR: '{table}' not in _VALID_FM_TABLES")
            print(f"Valid tables: {sorted(_VALID_FM_TABLES)}")
            return False
        reports = [check_table_health(table)]
    else:
        print(f"Checking {len(_VALID_FM_TABLES)} tables...")
        reports = check_all_tables_health()

    healthy_count = 0
    sick_count = 0

    for r in reports:
        status = "OK" if r["healthy"] else "SICK"
        if r["healthy"]:
            healthy_count += 1
        else:
            sick_count += 1
        fields_info = f"{len(r['field_names'])} fields" if r["field_names"] else "no fields"
        obj_info = f"{r['field_object_count']} layout objects"
        print(f"  [{status}] {r['table']:30s} {fields_info:15s} {obj_info}")
        if r["issues"]:
            for issue in r["issues"]:
                print(f"         -> {issue}")

    print(f"\nSummary: {healthy_count} healthy, {sick_count} sick")
    return sick_count == 0


def run_canary_test():
    """Write a canary record to CognitiveContinuity and read it back."""
    import uuid
    from datetime import datetime

    canary_id = f"canary-{uuid.uuid4()}"
    fields = {
        "entry_id": canary_id,
        "session_start": datetime.now().isoformat(),
        "model_id": "verify_fm_health.py",
        "branch": "canary-test",
        "project": "canary",
        "work_summary": "Canary test record — safe to delete",
        "test_status": "canary",
    }

    print(f"Writing canary record to CognitiveContinuity (entry_id={canary_id})...")
    result = create_record("CognitiveContinuity", fields, verify=True)

    if isinstance(result, dict):
        print(f"  Create: {'OK' if result['success'] else 'FAILED'}")
        if result["success"]:
            print(f"  Record index: {result['record_index']}")
            all_ok = True
            for fname, info in result["verified"].items():
                match_str = "MATCH" if info["match"] else "MISMATCH"
                if not info["match"]:
                    all_ok = False
                print(f"  {match_str:8s} {fname}: wrote={info['written']!r} read={info['read_back']!r}")
            print(f"\n  All matched: {result['all_matched']}")
            return all_ok
        return False
    else:
        # verify=True returned bool — shouldn't happen, but handle gracefully
        print(f"  Create returned: {result}")
        return bool(result)


def run_escape_test():
    """Test escape edge cases against live FileMaker."""
    import uuid
    from datetime import datetime

    test_cases = [
        ("newline", "line1\nline2"),
        ("tab", "col1\tcol2"),
        ("quotes", 'say "hello"'),
        ("backslash", "path\\to\\file"),
        ("mixed", 'value with "quotes" and\nnewlines'),
    ]

    entry_id = f"escape-test-{uuid.uuid4()}"
    fields = {
        "entry_id": entry_id,
        "session_start": datetime.now().isoformat(),
        "model_id": "verify_fm_health.py",
        "branch": "escape-test",
        "project": "escape-test",
        "test_status": "escape",
    }

    print("Testing escape handling against live FileMaker...")
    all_ok = True

    for name, test_value in test_cases:
        fields["work_summary"] = test_value
        result = create_record("CognitiveContinuity", fields, verify=True)

        if isinstance(result, dict) and result["success"]:
            ws = result["verified"].get("work_summary", {})
            match = ws.get("match", False)
            status = "PASS" if match else "FAIL"
            if not match:
                all_ok = False
            print(f"  [{status}] {name}: wrote={test_value!r} read={ws.get('read_back', '?')!r}")
        else:
            all_ok = False
            print(f"  [FAIL] {name}: create failed")

        # Use a new entry_id for each test
        entry_id = f"escape-test-{uuid.uuid4()}"
        fields["entry_id"] = entry_id

    print(f"\nAll escape tests passed: {all_ok}")
    return all_ok


def main():
    parser = argparse.ArgumentParser(
        description="Verify NADJA.fmp12 health (requires FileMaker Pro running)")
    parser.add_argument("--table", help="Check a single table")
    parser.add_argument("--canary", action="store_true",
                        help="Write + read-back canary test record")
    parser.add_argument("--escape-test", action="store_true",
                        help="Test escape edge cases against live FileMaker")
    args = parser.parse_args()

    # Pre-flight: is FileMaker running with NADJA?
    if not ensure_database():
        print("ERROR: NADJA database not found. Is FileMaker Pro running with NADJA.fmp12 open?")
        sys.exit(1)

    print("FileMaker Pro connected, NADJA database found.\n")

    ok = True
    if args.canary:
        ok = run_canary_test()
    elif args.escape_test:
        ok = run_escape_test()
    else:
        ok = run_health_check(table=args.table)

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
