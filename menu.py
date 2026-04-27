# ─────────────────────────────────────────────────────────────────────────────
# Bookmark Navigator — add these lines to your existing menu.py
# ─────────────────────────────────────────────────────────────────────────────

import bookmark_navigator

nuke.menu('Nuke').addCommand(
    'Edit/Bookmark Navigator/Show',
    bookmark_navigator.show,
    'alt+b'
)
nuke.menu('Nuke').addCommand(
    'Edit/Bookmark Navigator/Settings',
    bookmark_navigator.show_settings
)
