### Fixed
- ListDetail uses `Look.isCompact(root.width)` for compact detection so it follows its own width, keeps detail state across resize, and draws a hairline divider between panes. The divider stays visible over a list with its own background and is gone when only one pane shows.
