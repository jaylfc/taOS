### Added

- Agents: taOS now serves an MCP endpoint at `/mcp/agent` so a deployed Hermes agent gets its assigned skills (image generation and the rest) as real tools. The agent's own gateway key decides which tools it sees. Image jobs post back into the conversation the agent was answering, with no chat id needed from the model. See `docs/agents/taos-skills-mcp.md`.
