# Changelog

## [1.0.0] - 2025

### Initial release

- Floating hotbox-style panel triggered by keyboard shortcut
- Reads all nodes with the native Nuke `bookmark` knob enabled
- Real-time search and filter bar
- Starred favorites pinned to the top of the list, stored per-project inside the `.nk` file
- Right-click context menu: navigate, select node, toggle star
- Configurable toggle shortcut to enable/disable bookmark knob on selected nodes
- Settings dialog: panel width, sort order, zoom level, filter bar toggle, toggle shortcut
- Per-user preferences saved to `~/.nuke/bookmark_navigator_prefs.json`
- Click outside or ESC to close the panel
- Compatible with Nuke 12+ (Python 3 / PySide2)
