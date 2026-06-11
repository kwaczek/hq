"""Tests for Profile and Project Pydantic models and config CRUD helpers."""

import pytest
from pathlib import Path
from pydantic import ValidationError


class TestProjectModel:
    def test_project_has_name_and_path(self):
        from hq.models import Project

        p = Project(name="my-app", path="my-app")
        assert p.name == "my-app"
        assert p.path == "my-app"

    def test_project_requires_name(self):
        from hq.models import Project

        with pytest.raises(ValidationError):
            Project(path="my-app")  # type: ignore[call-arg]

    def test_project_requires_path(self):
        from hq.models import Project

        with pytest.raises(ValidationError):
            Project(name="my-app")  # type: ignore[call-arg]


class TestPresetColors:
    def test_preset_colors_has_eight_values(self):
        from hq.models import PRESET_COLORS

        assert len(PRESET_COLORS) == 8

    def test_preset_colors_contains_expected(self):
        from hq.models import PRESET_COLORS

        expected = {"blue", "green", "cyan", "magenta", "yellow", "red", "orange", "white"}
        assert PRESET_COLORS == expected


class TestProfileModel:
    def test_profile_name_uppercased(self):
        from hq.models import Profile

        p = Profile(name="personal", root="/tmp", color="blue")
        assert p.name == "PERSONAL"

    def test_profile_name_already_upper(self):
        from hq.models import Profile

        p = Profile(name="WORK", root="/tmp", color="green")
        assert p.name == "WORK"

    def test_profile_name_mixed_case(self):
        from hq.models import Profile

        p = Profile(name="MyProfile", root="/tmp", color="cyan")
        assert p.name == "MYPROFILE"

    def test_profile_name_with_space_raises(self):
        from hq.models import Profile

        with pytest.raises(ValidationError, match="letters, digits"):
            Profile(name="MY WORK", root="/tmp", color="blue")

    def test_profile_name_with_shell_metacharacters_raises(self):
        from hq.models import Profile

        for bad in ["A;B", "A$(x)", 'A"B', "A'B", "A:B", "A.B", "A/B"]:
            with pytest.raises(ValidationError):
                Profile(name=bad, root="/tmp", color="blue")

    def test_profile_name_empty_raises(self):
        from hq.models import Profile

        with pytest.raises(ValidationError):
            Profile(name="", root="/tmp", color="blue")

    def test_profile_name_underscore_and_dash_allowed(self):
        from hq.models import Profile

        p = Profile(name="my_side-projects2", root="/tmp", color="blue")
        assert p.name == "MY_SIDE-PROJECTS2"

    def test_profile_color_valid_all_eight(self):
        from hq.models import Profile, PRESET_COLORS

        for color in PRESET_COLORS:
            p = Profile(name="TEST", root="/tmp", color=color)
            assert p.color == color

    def test_profile_color_invalid_raises(self):
        from hq.models import Profile

        with pytest.raises(ValidationError):
            Profile(name="TEST", root="/tmp", color="purple")

    def test_profile_color_invalid_raises_clear_message(self):
        from hq.models import Profile

        with pytest.raises(ValidationError, match="Color must be one of"):
            Profile(name="TEST", root="/tmp", color="pink")

    def test_profile_default_empty_projects(self):
        from hq.models import Profile

        p = Profile(name="TEST", root="/tmp", color="blue")
        assert p.projects == []

    def test_profile_with_projects(self):
        from hq.models import Profile, Project

        p = Profile(
            name="TEST",
            root="/tmp",
            color="blue",
            projects=[Project(name="my-app", path="my-app")],
        )
        assert len(p.projects) == 1
        assert p.projects[0].name == "my-app"


class TestHQConfigProfiles:
    def test_hq_config_profiles_is_list_of_profile(self):
        from hq.models import HQConfig, Profile

        config = HQConfig(
            profiles=[Profile(name="TEST", root="/tmp", color="blue")]
        )
        assert len(config.profiles) == 1
        assert isinstance(config.profiles[0], Profile)


class TestFindProfile:
    def test_find_profile_returns_profile(self):
        from hq.models import HQConfig, Profile
        from hq.config import find_profile

        config = HQConfig(
            profiles=[Profile(name="PERSONAL", root="/tmp", color="blue")]
        )
        result = find_profile(config, "PERSONAL")
        assert result is not None
        assert result.name == "PERSONAL"

    def test_find_profile_case_insensitive(self):
        from hq.models import HQConfig, Profile
        from hq.config import find_profile

        config = HQConfig(
            profiles=[Profile(name="PERSONAL", root="/tmp", color="blue")]
        )
        result = find_profile(config, "personal")
        assert result is not None
        assert result.name == "PERSONAL"

    def test_find_profile_not_found_returns_none(self):
        from hq.models import HQConfig
        from hq.config import find_profile

        config = HQConfig()
        result = find_profile(config, "nonexistent")
        assert result is None


class TestAddProfile:
    def test_add_profile_appends(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile

        config = HQConfig()
        profile = Profile(name="PERSONAL", root="/tmp", color="blue")
        add_profile(config, profile)
        assert len(config.profiles) == 1
        assert config.profiles[0].name == "PERSONAL"

    def test_add_profile_duplicate_raises(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile

        config = HQConfig()
        profile = Profile(name="PERSONAL", root="/tmp", color="blue")
        add_profile(config, profile)
        with pytest.raises(ValueError, match="already exists"):
            add_profile(config, Profile(name="personal", root="/home", color="green"))

    def test_add_profile_multiple(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile

        config = HQConfig()
        add_profile(config, Profile(name="P1", root="/tmp", color="blue"))
        add_profile(config, Profile(name="P2", root="/home", color="green"))
        assert len(config.profiles) == 2


class TestRemoveProfile:
    def test_remove_profile_removes_and_returns(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile, remove_profile

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        removed = remove_profile(config, "PERSONAL")
        assert removed.name == "PERSONAL"
        assert len(config.profiles) == 0

    def test_remove_profile_case_insensitive(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile, remove_profile

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        removed = remove_profile(config, "personal")
        assert removed.name == "PERSONAL"

    def test_remove_profile_not_found_raises(self):
        from hq.models import HQConfig
        from hq.config import remove_profile

        config = HQConfig()
        with pytest.raises(ValueError, match="not found"):
            remove_profile(config, "NONEXISTENT")


class TestUpdateProfile:
    def test_update_profile_color(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile, update_profile

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        updated = update_profile(config, "PERSONAL", color="green")
        assert updated.color == "green"
        assert config.profiles[0].color == "green"

    def test_update_profile_root(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile, update_profile

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        updated = update_profile(config, "PERSONAL", root="/home")
        assert updated.root == "/home"

    def test_update_profile_not_found_raises(self):
        from hq.models import HQConfig
        from hq.config import update_profile

        config = HQConfig()
        with pytest.raises(ValueError, match="not found"):
            update_profile(config, "NONEXISTENT", color="red")


class TestAddProject:
    def test_add_project_to_profile(self):
        from hq.models import HQConfig, Profile, Project
        from hq.config import add_profile, add_project

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        add_project(config, "PERSONAL", Project(name="my-app", path="my-app"))
        assert len(config.profiles[0].projects) == 1
        assert config.profiles[0].projects[0].name == "my-app"

    def test_add_project_nonexistent_profile_raises(self):
        from hq.models import HQConfig, Project
        from hq.config import add_project

        config = HQConfig()
        with pytest.raises(ValueError, match="not found"):
            add_project(config, "NONEXISTENT", Project(name="my-app", path="my-app"))

    def test_add_project_duplicate_raises(self):
        from hq.models import HQConfig, Profile, Project
        from hq.config import add_profile, add_project

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        add_project(config, "PERSONAL", Project(name="my-app", path="my-app"))
        with pytest.raises(ValueError, match="already"):
            add_project(config, "PERSONAL", Project(name="my-app", path="my-app"))


class TestRemoveProject:
    def test_remove_project_removes_and_returns(self):
        from hq.models import HQConfig, Profile, Project
        from hq.config import add_profile, add_project, remove_project

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        add_project(config, "PERSONAL", Project(name="my-app", path="my-app"))
        removed = remove_project(config, "PERSONAL", "my-app")
        assert removed.name == "my-app"
        assert len(config.profiles[0].projects) == 0

    def test_remove_project_not_found_raises(self):
        from hq.models import HQConfig, Profile
        from hq.config import add_profile, remove_project

        config = HQConfig()
        add_profile(config, Profile(name="PERSONAL", root="/tmp", color="blue"))
        with pytest.raises(ValueError):
            remove_project(config, "PERSONAL", "nonexistent")


class TestAgentModel:
    def test_agent_validates_with_name_and_command(self):
        from hq.models import Agent

        a = Agent(name="claude", command="claude")
        assert a.name == "claude"
        assert a.command == "claude"

    def test_agent_with_session_id_placeholder_in_command(self):
        from hq.models import Agent

        a = Agent(name="claude", command="claude --resume {session_id}")
        assert "{session_id}" in a.command

    def test_agent_requires_name(self):
        from hq.models import Agent
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            Agent(command="claude")  # type: ignore[call-arg]

    def test_agent_requires_command(self):
        from hq.models import Agent
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            Agent(name="claude")  # type: ignore[call-arg]

    def test_hq_config_default_agents_contains_claude_and_codex(self):
        from hq.models import HQConfig

        config = HQConfig()
        assert len(config.agents) == 2
        assert config.agents[0].name == "claude"
        assert config.agents[0].command == "claude"
        assert config.agents[1].name == "codex"
        assert config.agents[1].command == "codex"

    def test_hq_config_explicit_agents_preserved(self):
        from hq.models import HQConfig, Agent

        config = HQConfig(
            agents=[
                Agent(name="claude", command="claude"),
                Agent(name="codex", command="codex {project_path}"),
            ]
        )
        assert len(config.agents) == 2
        assert config.agents[1].name == "codex"

    def test_default_yaml_contains_agents_section(self):
        from hq.config import _DEFAULT_YAML

        assert "agents:" in _DEFAULT_YAML
        assert "command: claude" in _DEFAULT_YAML
        assert "command: codex" in _DEFAULT_YAML

    def test_save_config_round_trips_agents(self, tmp_path):
        from hq.models import HQConfig, Agent
        from hq.config import save_config, load_config

        config_path = tmp_path / "config.yaml"
        config = HQConfig(
            agents=[
                Agent(name="claude", command="claude"),
                Agent(name="codex", command="codex {project_path}"),
            ]
        )
        save_config(config, config_path)
        loaded = load_config(config_path)
        assert len(loaded.agents) == 2
        assert loaded.agents[0].name == "claude"
        assert loaded.agents[1].name == "codex"
        assert loaded.agents[1].command == "codex {project_path}"

    def test_load_config_with_agents_yaml(self, tmp_path):
        from hq.config import load_config

        config_path = tmp_path / "config.yaml"
        config_path.write_text(
            "schema_version: 1\nprofiles: []\nagents:\n  - name: claude\n    command: claude\n"
        )
        loaded = load_config(config_path)
        assert len(loaded.agents) == 1
        assert loaded.agents[0].name == "claude"


class TestSaveConfigWithProfiles:
    def test_save_config_round_trips_profiles(self, tmp_path):
        from hq.models import HQConfig, Profile, Project
        from hq.config import save_config, load_config

        config_path = tmp_path / "config.yaml"
        config = HQConfig(
            profiles=[
                Profile(
                    name="PERSONAL",
                    root="/tmp",
                    color="blue",
                    projects=[Project(name="my-app", path="my-app")],
                )
            ]
        )
        save_config(config, config_path)
        loaded = load_config(config_path)
        assert len(loaded.profiles) == 1
        assert loaded.profiles[0].name == "PERSONAL"
        assert loaded.profiles[0].color == "blue"
        assert len(loaded.profiles[0].projects) == 1
        assert loaded.profiles[0].projects[0].name == "my-app"
