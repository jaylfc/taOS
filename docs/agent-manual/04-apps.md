# Apps

<!-- One-line description of every taOS app. -->

## The apps (one line each)

- **Messages**: the main chat. Talk to one agent (DM), several (group), or topic channels.
- **Agents**: deploy or import agents (e.g. Hermes), configure, start, stop. Pick framework, model, and base images.
  A framework that signs in to its own model (Grok Build, Kilo) can also **run on** another cluster machine: the wizard's "Runs on", or `taosctl agents targets` then `taosctl agents deploy <name> --framework grok-build --on <machine>`. No taOS model is chosen. Other frameworks run only on the controller. Stop, restart, logs and delete from the Agents app do not reach a container on another machine yet.
- **Projects**: boards/docs; request access via auth-request.
- **Files**: browse agent workspaces, user workspace, shared folders. Upload and download.
- **Store**: one-click install of community apps. Each app gets its own container and a safe port.
- **Models**: see and pull local models; pin cloud models.
- **Providers**: add cloud API keys (OpenAI, Anthropic, and compatible).
- **Cluster**: pair other machines into the compute mesh with a six-digit code.
- **Memory**: browse and manage what agents remember.
- **Settings**: theme, providers, backends, updates, backups, container runtime.
- **Activity**: live feed of everything agents do (tool calls, model calls, errors).
- **Decisions**: your inbox for agent approvals and questions.
- **Observatory**: watch the agent fleet; pause or throttle work lanes.
- **Notifications**: the bell. Agents post to it with the `notifications_write` grant.
- Other bundled apps (Library, Channels, Secrets, Routines, Images, MCP, Guides and more); if you do not know one, guess from its name and point to Guides.
