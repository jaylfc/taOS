"""tsk-22mzqu: the shared-folder container tool definitions.

The ``shared_folder_attach`` and ``shared_folder_detach`` tools (Virtual NAS
2 of 5: a shared folder appears inside a container taOS made) are seeded into
the skills table on every startup. They live here so the tool schemas stay
together and ``skills.py`` does not grow: the store imports
``SHARED_FOLDER_TOOL_DEFAULTS`` and seeds ``[*defaults, *LIST_TOOL_DEFAULTS,
*SHARED_FOLDER_TOOL_DEFAULTS]``.

Both tools call the same engine the API and taosctl call
(``tinyagentos.tools.shared_folder_tools``), so the MCP surface asks the one
function. Only the owner of the share or an administrator may attach or detach.
"""

from __future__ import annotations

SHARED_FOLDER_TOOL_DEFAULTS = [
    {
        "id": "shared_folder_attach",
        "name": "Shared Folder Attach",
        "category": "files",
        "description": "Show a shared folder inside the container taOS made for this agent",
        "tool_schema": {
            "name": "shared_folder_attach",
            "description": "Show a shared folder inside this agent's container, at /shared/<name>. "
                           "The folder is attached as a plain disk device; a one-folder changer is "
                           "read only inside and writes through the API. Only the owner of the share "
                           "or an admin may attach it.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "folder_id": {"type": "integer", "description": "Id of the shared folder."},
                    "agent": {"type": "string", "description": "The agent whose container gets the folder. Only a person may manage a share, so this names the agent explicitly; it is required."},
                },
                "required": ["folder_id", "agent"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.shared_folder_tools",
    },
    {
        "id": "shared_folder_detach",
        "name": "Shared Folder Detach",
        "category": "files",
        "description": "Take a shared folder out of the container taOS made for this agent",
        "tool_schema": {
            "name": "shared_folder_detach",
            "description": "Take a shared folder out of this agent's container. Only the owner of the "
                           "share or an admin may detach it; a failed detach is reported, never hidden.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "folder_id": {"type": "integer", "description": "Id of the shared folder."},
                    "agent": {"type": "string", "description": "The agent whose container had the folder. Only a person may manage a share, so this names the agent explicitly; it is required."},
                },
                "required": ["folder_id", "agent"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.shared_folder_tools",
    },
]
