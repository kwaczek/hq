"""Remote views (`hq --host`): naming, host commands, stale view cleanup, CLI wiring."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from hq import remote
from hq.cli import _view_matches, app
from hq.models import HQConfig, RemoteHost
from hq.panefocus import ENV_FLAG, FOCUS_OTHER, FOCUS_SELF, _focus_pane, focus_sequence


def test_view_key_is_stable_and_safe_for_tmux_and_files():
    assert remote.view_key("WORK", "Miro's-MBP.local") == "WORK--REMOTE--MIRO_S_MBP"
    assert remote.view_key("WORK", "...") == "WORK--REMOTE--CLIENT"
    assert remote.base_session_of("hq-WORK--PROJECT--AB12--REMOTE--MBP") == "hq-WORK"
    assert remote.is_view_session("hq-WORK--REMOTE--MBP")
    assert not remote.is_view_session("hq-WORK--PROJECT--AB12")


def test_view_key_must_belong_to_the_profile():
    assert _view_matches(None, "WORK")
    assert _view_matches("WORK--REMOTE--MBP", "WORK")
    assert not _view_matches("OTHER--REMOTE--MBP", "WORK")
    assert not _view_matches("WORK--REMOTE--x; rm -rf", "WORK")


def test_remote_command_does_not_rely_on_rc_files():
    cmd = remote.remote_command(RemoteHost(hq="~/.local/bin/hq"), ["~/.local/bin/hq", "_remote", "profiles"])
    assert cmd.startswith('export PATH=/opt/homebrew/bin:/usr/local/bin:"$HOME"/.local/bin:"$PATH" ')
    assert cmd.endswith('; exec "$HOME"/.local/bin/hq _remote profiles')


def test_pane_commands_target_the_view_not_the_profile_session():
    view = {"key": "WORK--REMOTE--MBP", "profile": "WORK", "project": "api"}
    left, right = remote.pane_commands("miro@titan.local", RemoteHost(), view, hq_bin="/opt/hq")
    assert left.startswith("/opt/hq _pane -- ssh -t ")
    assert f"{ENV_FLAG}=osc" in left
    assert "hq _sidebar WORK --view WORK--REMOTE--MBP --project api" in left
    # Quoted: zsh on the host would expand a bare =word to a command path.
    target = """'"'"'=hq-WORK--REMOTE--MBP'"'"'"""
    assert f"attach-session -t {target} \\; set-option destroy-unattached keep-last" in right
    assert "_pane" not in right


def _server(rows, kill_ok=True):
    server = MagicMock()

    def cmd(*args):
        if args[0] == "list-sessions":
            return SimpleNamespace(returncode=0, stdout=["\t".join(r) for r in rows])
        return SimpleNamespace(returncode=0 if kill_ok else 1, stdout=[])

    server.cmd.side_effect = cmd
    return server


def test_sweep_kills_only_old_unattached_views_whose_profile_session_lives():
    rows = [
        ("hq-WORK", "0", "100"),
        ("hq-WORK--PROJECT--AB", "0", "100"),      # local project view: not ours
        ("hq-WORK--REMOTE--OLD", "0", "100"),      # stale -> killed
        ("hq-WORK--REMOTE--LIVE", "1", "100"),     # attached
        ("hq-WORK--REMOTE--FRESH", "0", "990"),    # being connected right now
        ("hq-WORK--REMOTE--KEEP", "0", "100"),     # the view being prepared
        ("hq-GONE--REMOTE--X", "0", "100"),        # last owner of its windows
    ]
    server = _server(rows)
    with patch("hq.remote._stop_view_sidebar") as stop:
        killed = remote.sweep_stale_views(server, keep="hq-WORK--REMOTE--KEEP", now=1000)
    assert killed == ["hq-WORK--REMOTE--OLD"]
    stop.assert_called_once_with("WORK--REMOTE--OLD")
    kills = [c.args for c in server.cmd.call_args_list if c.args[0] == "kill-session"]
    assert kills == [("kill-session", "-t", "=hq-WORK--REMOTE--OLD")]


def test_ssh_json_ignores_login_shell_noise_and_surfaces_host_errors():
    out = "Welcome to titan\n" + remote.JSON_MARK + '{"key": "K"}\n'
    with patch("hq.remote.subprocess.run", return_value=SimpleNamespace(stdout=out, stderr="", returncode=0)):
        assert remote._ssh_json("titan", RemoteHost(), ["_remote", "profiles"]) == {"key": "K"}
    err = remote.JSON_MARK + '{"error": "Profile X not found on this host."}\n'
    with patch("hq.remote.subprocess.run", return_value=SimpleNamespace(stdout=err, stderr="", returncode=1)):
        with pytest.raises(remote.RemoteError, match="Profile X not found"):
            remote._ssh_json("titan", RemoteHost(), [])
    with patch("hq.remote.subprocess.run",
               return_value=SimpleNamespace(stdout="", stderr="zsh: command not found: hq", returncode=127)):
        with pytest.raises(remote.RemoteError, match="command not found: hq"):
            remote._ssh_json("titan", RemoteHost(), [])


def test_host_option_before_profile_reaches_remote_launcher():
    with patch("hq.remote.launch_remote") as launch:
        assert CliRunner().invoke(app, ["--host", "titan", "work", "api"]).exit_code == 0
        assert CliRunner().invoke(app, ["work", "--host=titan"]).exit_code == 0
        assert CliRunner().invoke(app, ["-H", "titan"]).exit_code == 0
    assert [c.args for c in launch.call_args_list] == [
        ("titan", "work", "api"), ("titan", "work", None), ("titan", None, None),
    ]


def test_hosts_config_is_optional():
    assert HQConfig().hosts == {}
    cfg = HQConfig.model_validate({"hosts": {"titan": {"ssh": "miro@titan.local"}}})
    assert cfg.hosts["titan"].ssh == "miro@titan.local"
    assert cfg.hosts["titan"].hq == "hq"


def test_remote_sidebar_emits_control_sequence_instead_of_osascript(monkeypatch):
    from hq.sidebar import _focus_left_pane, _focus_right_pane

    monkeypatch.setenv(ENV_FLAG, "osc")
    with patch("hq.sidebar.subprocess.Popen") as popen, patch("hq.sidebar.emit_focus") as emit:
        _focus_right_pane()
        _focus_left_pane()
    popen.assert_not_called()
    # Unlike the local AppleScript toggle, the request names the pane: the
    # sidebar cannot know which pane is focused on the other machine.
    assert [c.args for c in emit.call_args_list] == [(FOCUS_OTHER,), (FOCUS_SELF,)]
    assert focus_sequence(FOCUS_OTHER) == "\033]1337;Custom=id=hq:focus-other\a"


async def test_pane_wrapper_focuses_the_requested_pane_of_its_own_tab():
    from unittest.mock import AsyncMock

    sidebar = SimpleNamespace(session_id="S", async_activate=AsyncMock())
    panel = SimpleNamespace(session_id="T", async_activate=AsyncMock())
    elsewhere = SimpleNamespace(session_id="X", async_activate=AsyncMock())
    app = SimpleNamespace(terminal_windows=[
        SimpleNamespace(tabs=[SimpleNamespace(sessions=[elsewhere])]),
        SimpleNamespace(tabs=[SimpleNamespace(sessions=[sidebar, panel])]),
    ])
    assert await _focus_pane(app, "S", FOCUS_OTHER)
    panel.async_activate.assert_awaited_once()
    assert await _focus_pane(app, "S", FOCUS_SELF)
    sidebar.async_activate.assert_awaited_once()
    elsewhere.async_activate.assert_not_awaited()
