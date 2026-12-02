import subprocess
import sys

from scripts import rebuild


def test_default_command_rebuilds_mock_then_runs_both_suites(monkeypatch):
    calls = []

    def record(command, *, cwd, env, check):
        calls.append((command, cwd, env, check))

    monkeypatch.setattr(rebuild.subprocess, "run", record)

    assert rebuild.main([]) == 0

    assert [call[0] for call in calls] == [
        [
            sys.executable,
            "-m",
            "scripts.build_artifacts",
            "--store",
            "mock",
            "--with-reranker",
        ],
        [sys.executable, "-m", "pytest", "-q"],
        [sys.executable, "-m", "scripts.regression_suite"],
    ]
    assert all(call[1] == rebuild.PROJECT_ROOT for call in calls)
    assert all(call[2]["MOTIVE_STORE"] == "mock" for call in calls)
    assert all(call[3] is True for call in calls)


def test_rebuild_stops_after_a_failed_step(monkeypatch):
    calls = []

    def fail_tests(command, **kwargs):
        calls.append(command)
        if command[2] == "pytest":
            raise subprocess.CalledProcessError(7, command)

    monkeypatch.setattr(rebuild.subprocess, "run", fail_tests)

    assert rebuild.main(["--store", "mock"]) == 7
    assert len(calls) == 2
