"""tsk-2g3oow: the agent-list tool definitions, moved out of skills.py.

The three ``todo_`` tools (a person's own list, owner-based) and the four
new ``list_`` tools (the agent's OWN list, signed-in identity only) are
seeded into the skills table on every startup. They live here so the tool
schemas stay together and ``skills.py`` does not grow: the store imports
``LIST_TOOL_DEFAULTS`` and seeds ``[*defaults, *LIST_TOOL_DEFAULTS]``.

The three ``todo_`` entries are byte-identical to the ones that were in
``skills.py`` before this move. The order is kept: the ``todo_`` tools were
last in the default set and stay last, so the four new tools follow them.
"""

from __future__ import annotations

LIST_TOOL_DEFAULTS = [
    {
        "id": "todo_list_lists",
        "name": "List Todo Lists",
        "category": "todo",
        "description": "List the non-archived todo lists the agent has access to",
        "tool_schema": {
            "name": "todo_list_lists",
            "description": "List the non-archived todo lists this agent has access to. Returns id, title, and updated_at for each list.",
            "input_schema": {
                "type": "object",
                "properties": {},
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
    {
        "id": "todo_add_item",
        "name": "Add Todo Item",
        "category": "todo",
        "description": "Append a new item to a todo list the agent has access to",
        "tool_schema": {
            "name": "todo_add_item",
            "description": "Append a new item to a todo list this agent has access to. Use todo_list_lists first to get the list_id.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "list_id": {"type": "string", "description": "Id of the todo list (from todo_list_lists)."},
                    "text": {"type": "string", "description": "The item text to append."},
                },
                "required": ["list_id", "text"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
    {
        "id": "todo_set_done",
        "name": "Set Todo Item Done",
        "category": "todo",
        "description": "Mark a todo item done or not done on a list the agent has access to",
        "tool_schema": {
            "name": "todo_set_done",
            "description": "Mark a todo item done or not done. Use todo_list_lists to find the list_id and read the item ids. The agent needs access to the list (owner match).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "list_id": {"type": "string", "description": "Id of the todo list (from todo_list_lists)."},
                    "item_id": {"type": "string", "description": "Id of the todo item to mark."},
                    "done": {"type": "boolean", "description": "True to mark done, false to reopen."},
                },
                "required": ["list_id", "item_id", "done"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.todo_tools",
    },
    {
        "id": "list_show",
        "name": "Show My List",
        "category": "todo",
        "description": "Show the items on this agent's own list",
        "tool_schema": {
            "name": "list_show",
            "description": "Show the items on your own list (the agent who is signed in). You cannot name another agent: this is always your list. Filter with state to see only one state. Returns each item's id, text, state, position, the person's own words (asked) and any proof, reason, question_id, project_id or card_id.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "state": {"type": "string", "description": "Show only items in this state.", "enum": ["open", "working", "asks", "done", "dropped"]}
                },
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.agent_list_tools",
    },
    {
        "id": "list_add",
        "name": "Add To My List",
        "category": "todo",
        "description": "Add an item to this agent's own list",
        "tool_schema": {
            "name": "list_add",
            "description": "Add an item to your own list (the agent who is signed in). You cannot name another agent. Put the person's own words in asked. Record requests, errors and change requests at once.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "A short label for the item."},
                    "asked": {"type": "string", "description": "The person's own words for this request, error or change request. Written once and never changed after."},
                    "question_id": {"type": "string", "description": "Link the item to a question you asked (a decision id). Only a question you yourself asked is accepted; any other id is refused as not found."}
                },
                "required": ["text"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.agent_list_tools",
    },
    {
        "id": "list_change",
        "name": "Change My List Item",
        "category": "todo",
        "description": "Change the state or text of an item on this agent's own list",
        "tool_schema": {
            "name": "list_change",
            "description": "Change an item on your own list (the agent who is signed in). You cannot name another agent. done needs proof and dropped needs a reason. Pass base_version (the version you last read) so a change made meanwhile is refused, not overwritten.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "Id of the item to change (from list_show)."},
                    "state": {"type": "string", "description": "New state.", "enum": ["open", "working", "asks", "done", "dropped"]},
                    "text": {"type": "string", "description": "New text, when correcting the words of the item."},
                    "proof": {"type": "string", "description": "Proof the work is done. Required when the new state is done."},
                    "reason": {"type": "string", "description": "Why the item is dropped. Required when the new state is dropped."},
                    "question_id": {"type": "string", "description": "Link the item to a question you asked (a decision id). Only a question you yourself asked is accepted; any other id is refused as not found."},
                    "base_version": {"type": "integer", "description": "The version you last read. If the item changed since, the change is refused."}
                },
                "required": ["item_id", "base_version"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.agent_list_tools",
    },
    {
        "id": "list_order",
        "name": "Order My List",
        "category": "todo",
        "description": "Reorder the items on this agent's own list",
        "tool_schema": {
            "name": "list_order",
            "description": "Reorder the items on your own list (the agent who is signed in). You cannot name another agent. Pass the item ids in the order they should run, top first; ids left out follow in their present order.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "items": {"type": "array", "description": "The item ids in the order they should run, top first.", "items": {"type": "string"}}
                },
                "required": ["items"],
            },
        },
        "frameworks": {
            "smolagents": "adapter", "openclaw": "adapter", "pocketflow": "adapter",
            "langroid": "adapter", "hermes": "adapter", "agent-zero": "adapter",
            "openai-agents-sdk": "adapter", "generic": "adapter",
        },
        "install_method": "builtin",
        "install_target": "tinyagentos.tools.agent_list_tools",
    },
]
