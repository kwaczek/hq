"""Agent command building with placeholder expansion."""


def build_agent_command(
    command_template: str,
    project_path: str,
    session_id: str | None = None,
) -> str:
    """Expand placeholders in an agent command template (per D-03).

    Supported placeholders:
      {project_path} -- absolute path to the project directory
      {session_id} -- session ID for resume (only expanded if provided)
    """
    result = command_template.replace("{project_path}", project_path)
    if session_id is not None:
        result = result.replace("{session_id}", session_id)
    return result
