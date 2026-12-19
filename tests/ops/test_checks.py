from coliziune.ops.checks import Check, check_tools, run_checks


def test_check_lines():
    assert Check("db", True, "fine").line() == "ok   db         fine"
    assert Check("tools", False, "down").line().startswith("FAIL tools")


def test_tools_down_is_a_failed_check_not_an_error():
    result = check_tools("http://127.0.0.1:9/mcp", timeout=5)
    assert not result.ok and "127.0.0.1:9" in result.detail


def test_run_checks_runs_only_the_named_ones(monkeypatch):
    import coliziune.ops.checks as checks

    monkeypatch.setattr(checks, "check_tools", lambda: Check("tools", True, "up"))
    monkeypatch.setattr(checks, "check_db", lambda: Check("db", False, "down"))
    results = run_checks(["tools", "db"], registry=lambda: None)  # type: ignore[arg-type,return-value]
    assert [(r.name, r.ok) for r in results] == [("db", False), ("tools", True)]
