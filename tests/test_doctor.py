"""Tests for HQ doctor command."""

import importlib.metadata
from unittest.mock import MagicMock, patch, AsyncMock

import pytest
from typer.testing import CliRunner

from hq.doctor import (
    CheckResult,
    check_iterm2_running,
    check_iterm2_api,
    check_tmux,
    check_dependencies,
    run_doctor,
)
from hq.cli import app


runner = CliRunner()


class TestCheckIterm2Running:
    def test_found(self):
        mock_proc = MagicMock()
        mock_proc.info = {"name": "iTerm2"}
        with patch("hq.doctor.psutil.process_iter", return_value=[mock_proc]):
            result = check_iterm2_running()
        assert result.ok is True
        assert result.hint is None

    def test_not_found(self):
        mock_proc = MagicMock()
        mock_proc.info = {"name": "Terminal"}
        with patch("hq.doctor.psutil.process_iter", return_value=[mock_proc]):
            result = check_iterm2_running()
        assert result.ok is False
        assert "Open iTerm2" in result.hint


class TestCheckIterm2Api:
    def test_no_socket(self):
        with patch("hq.doctor.ITERM2_SOCKET", new=MagicMock(exists=MagicMock(return_value=False))):
            result = check_iterm2_api()
        assert result.ok is False
        assert "Enable" in result.hint

    def test_socket_oserror(self):
        """When socket exists but connection raises OSError, check returns ok=False."""
        with patch("hq.doctor.ITERM2_SOCKET", new=MagicMock(exists=MagicMock(return_value=True))):
            with patch("hq.doctor.asyncio.open_unix_connection", side_effect=OSError):
                result = check_iterm2_api()
        assert result.ok is False
        assert "Enable" in result.hint


class TestCheckTmux:
    def test_installed(self):
        mock_result = MagicMock(returncode=0, stdout="tmux 3.6a")
        with patch("hq.doctor.subprocess.run", return_value=mock_result):
            result = check_tmux()
        assert result.ok is True
        assert result.hint is None

    def test_not_found(self):
        with patch("hq.doctor.subprocess.run", side_effect=FileNotFoundError):
            result = check_tmux()
        assert result.ok is False
        assert "brew install tmux" in result.hint


class TestCheckDependencies:
    def test_all_present(self):
        with patch("hq.doctor.importlib.metadata.version", return_value="1.0.0"):
            result = check_dependencies()
        assert result.ok is True
        assert result.hint is None

    def test_missing_package(self):
        def mock_version(pkg):
            if pkg == "iterm2":
                raise importlib.metadata.PackageNotFoundError(pkg)
            return "1.0.0"

        with patch("hq.doctor.importlib.metadata.version", side_effect=mock_version):
            result = check_dependencies()
        assert result.ok is False
        assert "iterm2" in result.hint
        assert "uv sync" in result.hint


class TestRunDoctor:
    def test_returns_four_checks(self):
        with patch("hq.doctor.check_iterm2_running", return_value=CheckResult("a", True)):
            with patch("hq.doctor.check_iterm2_api", return_value=CheckResult("b", True)):
                with patch("hq.doctor.check_tmux", return_value=CheckResult("c", True)):
                    with patch("hq.doctor.check_dependencies", return_value=CheckResult("d", True)):
                        results = run_doctor()
        assert len(results) == 4
        assert all(r.ok for r in results)

    def test_returns_failures(self):
        with patch("hq.doctor.check_iterm2_running", return_value=CheckResult("a", False, hint="fix a")):
            with patch("hq.doctor.check_iterm2_api", return_value=CheckResult("b", True)):
                with patch("hq.doctor.check_tmux", return_value=CheckResult("c", True)):
                    with patch("hq.doctor.check_dependencies", return_value=CheckResult("d", True)):
                        results = run_doctor()
        assert len(results) == 4
        assert results[0].ok is False
        assert results[0].hint == "fix a"


class TestDoctorCli:
    def test_exit_0_all_pass(self):
        with patch("hq.doctor.run_doctor", return_value=[
            CheckResult("a", True),
            CheckResult("b", True),
            CheckResult("c", True),
            CheckResult("d", True),
        ]):
            result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 0

    def test_exit_1_any_fail(self):
        with patch("hq.doctor.run_doctor", return_value=[
            CheckResult("a", True),
            CheckResult("b", False, hint="fix it"),
            CheckResult("c", True),
            CheckResult("d", True),
        ]):
            result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 1
