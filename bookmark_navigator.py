"""
bookmark_navigator.py
---------------------

Author : Eduardo Brandao
Contact: eduardo@bosonpost.com.br
Floating Bookmark Navigator for Nuke.

Detects nodes with the native Nuke 'bookmark' knob enabled (the same
nodes the J shortcut cycles through) and displays them in a floating
hotbox-style panel at the cursor position.

Starred favorites appear pinned at the top of the list, separated by
a divider. Stars are stored per-project inside the .nk file itself
using a root-level knob, so they travel with the script.

Installation:
    1. Copy this file to your .nuke folder (or any folder on your nuke path).
    2. Add to your existing menu.py:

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

Usage:
    Alt+B                       — open the panel at cursor
    Click a bookmark            — navigate to it
    Click the star icon         — toggle starred / unstarred
    Right-click a bookmark      — context menu (star / navigate / select node)
    ESC or click outside        — close panel
    Edit > Bookmark Navigator > Settings  — configure
"""

import os
import json
import re

import nuke
from PySide2 import QtWidgets, QtCore, QtGui


# ---------------------------------------------------------------------------
# Prefs (global, saved to disk)
# ---------------------------------------------------------------------------

_DEFAULTS = {
    'sort_by'     : 'name',   # 'name' | 'type' | 'position'
    'show_filter' : True,
    'max_visible' : 14,
    'panel_width' : 400,
    'zoom_level'       : 1.0,
    'toggle_shortcut'  : 'ctrl+alt+b',
    'recurse_groups'   : False,      # if True, also finds bookmarks inside Groups/Gizmos
}

_PREFS_PATH = os.path.join(
    os.path.expanduser('~'), '.nuke',
    'bookmark_navigator_prefs.json'
)

_cfg = dict(_DEFAULTS)


def _load_prefs():
    global _cfg
    try:
        with open(_PREFS_PATH, 'r') as f:
            _cfg = {**_DEFAULTS, **json.load(f)}
    except Exception:
        _cfg = dict(_DEFAULTS)


def _save_prefs():
    try:
        with open(_PREFS_PATH, 'w') as f:
            json.dump(_cfg, f, indent=2)
    except Exception as e:
        nuke.message('Bookmark Navigator: could not save prefs.\n' + str(e))


_load_prefs()

# Register toggle shortcut on import (uses saved prefs)
def _deferred_register():
    _register_toggle_shortcut(_cfg.get('toggle_shortcut', ''))


# ---------------------------------------------------------------------------
# Per-project starred favorites  (stored in root knob inside the .nk)
# ---------------------------------------------------------------------------

_STARRED_KNOB = 'bookmark_navigator_starred'


def _get_starred():
    """Return set of starred node names for the current script."""
    root = nuke.root()
    if root is None:
        return set()
    knob = root.knob(_STARRED_KNOB)
    if knob is None:
        return set()
    try:
        data = json.loads(knob.value())
        return set(data) if isinstance(data, list) else set()
    except Exception:
        return set()


def _set_starred(starred_set):
    """Persist the starred set into the root knob of the current script."""
    root = nuke.root()
    if root is None:
        return
    knob = root.knob(_STARRED_KNOB)
    if knob is None:
        knob = nuke.String_Knob(_STARRED_KNOB, 'BN Starred')
        knob.setFlag(nuke.INVISIBLE)
        root.addKnob(knob)
    knob.setValue(json.dumps(sorted(starred_set)))


def _toggle_star(node_name):
    """Toggle starred state for a node name. Returns new starred state."""
    starred = _get_starred()
    if node_name in starred:
        starred.discard(node_name)
        is_starred = False
    else:
        starred.add(node_name)
        is_starred = True
    _set_starred(starred)
    return is_starred


# ---------------------------------------------------------------------------
# Node helpers
# ---------------------------------------------------------------------------

def _get_bookmark_nodes():
    """
    Return all nodes that have the native Nuke 'bookmark' knob set to True.
    By default only scans the root level, ignoring nodes inside Groups/Gizmos.
    Enable 'recurse_groups' in Settings to also include internal bookmarks.
    """
    result = []
    for node in nuke.allNodes(recurseGroups=_cfg.get('recurse_groups', False)):
        knob = node.knob('bookmark')
        if knob is not None and knob.value():
            result.append(node)
    return result


def _node_label(node):
    """Best display label for a node."""
    # Try the label knob first (Backdrops, StickyNotes, etc.)
    label_knob = node.knob('label')
    if label_knob is not None:
        raw = label_knob.value().strip()
        if raw:
            clean = re.sub(r'<[^>]+>', '', raw).strip()
            if clean:
                return clean
    return node.name()


def _node_color(node):
    """Return QColor from tile_color, or None."""
    try:
        tile_int = int(node['tile_color'].value())
        if tile_int == 0:
            return None
        r = (tile_int >> 24) & 0xFF
        g = (tile_int >> 16) & 0xFF
        b = (tile_int >> 8)  & 0xFF
        return QtGui.QColor(r, g, b)
    except Exception:
        return None


def _node_type_label(node):
    """Short readable type string for subtitle."""
    cls = node.Class()
    # Map a few verbose names to shorter ones
    mapping = {
        'BackdropNode' : 'Backdrop',
        'StickyNote'   : 'Note',
        'Read'         : 'Read',
        'Write'        : 'Write',
        'Merge2'       : 'Merge',
    }
    return mapping.get(cls, cls)


def _sort_nodes(nodes):
    mode = _cfg['sort_by']
    if mode == 'name':
        return sorted(nodes, key=lambda n: _node_label(n).lower())
    elif mode == 'type':
        return sorted(nodes, key=lambda n: (n.Class(), _node_label(n).lower()))
    elif mode == 'position':
        return sorted(nodes, key=lambda n: (n.ypos(), n.xpos()))
    return nodes


def _center_on_node(node):
    """Deselect all, select target, zoom to it."""
    for n in nuke.allNodes(recurseGroups=True):
        n['selected'].setValue(False)
    node['selected'].setValue(True)
    cx = node.xpos() + node.screenWidth()  / 2
    cy = node.ypos() + node.screenHeight() / 2
    nuke.zoom(_cfg['zoom_level'], [cx, cy])


def _register_toggle_shortcut(shortcut):
    menu = nuke.menu('Nuke')
    try:
        menu.removeItem('Edit/Bookmark Navigator/Toggle Bookmark on Selected')
    except Exception:
        pass
    if shortcut.strip():
        menu.addCommand(
            'Edit/Bookmark Navigator/Toggle Bookmark on Selected',
            toggle_bookmark,
            shortcut.strip()
        )


# ---------------------------------------------------------------------------
# Bookmark row widget
# ---------------------------------------------------------------------------

class BookmarkRow(QtWidgets.QWidget):
    """
    Single row in the panel:
      [color accent] [label + type]  [star button]
    """

    navigateRequested = QtCore.Signal(object)   # emits the nuke node
    starToggled       = QtCore.Signal(str, bool) # emits (node_name, new_starred)

    _BASE_STYLE = """
        BookmarkRow {{
            background: {bg};
            border-left: 3px solid {accent};
            border-radius: 5px;
        }}
        BookmarkRow:hover {{
            background: #333;
        }}
    """

    def __init__(self, node, is_starred, parent=None):
        super(BookmarkRow, self).__init__(parent)
        self._node      = node
        self._starred   = is_starred
        self._label     = _node_label(node)
        self._type      = _node_type_label(node)
        self._color     = _node_color(node)

        self.setFixedHeight(36)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self._build_ui()
        self._apply_style()

    # ~7px per character at font-size 12px is a safe average
    _CHARS_PER_PX = 7

    def _truncate(self, text):
        # Reserve 70px for star button + margins, rest is for text
        max_chars = max(10, (_cfg['panel_width'] - 70) // self._CHARS_PER_PX)
        if len(text) > max_chars:
            return text[:max_chars - 1] + u'...'
        return text

    def _build_ui(self):
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 6, 0)
        layout.setSpacing(0)

        # Fixed-width text area — star is always anchored to the right
        text_col = QtWidgets.QVBoxLayout()
        text_col.setSpacing(0)
        text_col.setContentsMargins(0, 0, 8, 0)

        self.lbl_name = QtWidgets.QLabel(self._truncate(self._label))
        self.lbl_name.setStyleSheet('color:#e0e0e0; font-size:12px; background:transparent;')
        self.lbl_name.setFixedWidth(_cfg['panel_width'] - 70)
        self.lbl_name.setToolTip(self._label)

        self.lbl_type = QtWidgets.QLabel(self._type)
        self.lbl_type.setStyleSheet('color:#666; font-size:10px; background:transparent;')

        text_col.addWidget(self.lbl_name)
        text_col.addWidget(self.lbl_type)
        layout.addLayout(text_col)

        # Star button — fixed size, always visible on the right
        self.star_btn = QtWidgets.QPushButton()
        self.star_btn.setFixedSize(28, 28)
        self.star_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.star_btn.setFlat(True)
        self.star_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                font-size: 14px;
                padding: 0;
            }
            QPushButton:hover { background: #3a3a3a; border-radius: 4px; }
        """)
        self._update_star_icon()
        self.star_btn.clicked.connect(self._on_star)
        layout.addWidget(self.star_btn)

    def _apply_style(self):
        if self._color:
            accent = 'rgb({},{},{})'.format(
                self._color.red(), self._color.green(), self._color.blue()
            )
        else:
            accent = '#444'
        self.setStyleSheet(self._BASE_STYLE.format(bg='#2a2a2a', accent=accent))

    def _update_star_icon(self):
        self.star_btn.setText('★' if self._starred else '☆')
        self.star_btn.setStyleSheet("""
            QPushButton {{
                background: transparent; border: none;
                font-size: 14px; padding: 0;
                color: {col};
            }}
            QPushButton:hover {{ background: #3a3a3a; border-radius: 4px; }}
        """.format(col='#f0c040' if self._starred else '#555'))

    def _on_star(self):
        self._starred = _toggle_star(self._node.name())
        self._update_star_icon()
        self.starToggled.emit(self._node.name(), self._starred)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            # Only navigate if not clicking the star
            if not self.star_btn.geometry().contains(event.pos()):
                self.navigateRequested.emit(self._node)
        elif event.button() == QtCore.Qt.RightButton:
            self._show_context(event.globalPos())
        super(BookmarkRow, self).mousePressEvent(event)

    def _show_context(self, global_pos):
        menu = QtWidgets.QMenu()
        menu.setStyleSheet("""
            QMenu {
                background: #2a2a2a; border: 1px solid #3a3a3a;
                border-radius: 6px; color: #e0e0e0; font-size: 12px;
                padding: 4px;
            }
            QMenu::item { padding: 5px 16px; border-radius: 4px; }
            QMenu::item:selected { background: #3a3a3a; }
        """)
        act_nav    = menu.addAction('Navigate to')
        act_select = menu.addAction('Select node')
        menu.addSeparator()
        star_label = 'Unstar' if self._starred else 'Star as favorite'
        act_star   = menu.addAction(star_label)

        chosen = menu.exec_(global_pos)
        if chosen == act_nav:
            self.navigateRequested.emit(self._node)
        elif chosen == act_select:
            for n in nuke.allNodes(recurseGroups=True):
                n['selected'].setValue(False)
            self._node['selected'].setValue(True)
        elif chosen == act_star:
            self._on_star()


# ---------------------------------------------------------------------------
# Divider widget
# ---------------------------------------------------------------------------

class _Divider(QtWidgets.QWidget):
    def __init__(self, text='', parent=None):
        super(_Divider, self).__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)
        line_l = QtWidgets.QFrame()
        line_l.setFrameShape(QtWidgets.QFrame.HLine)
        line_l.setStyleSheet('color:#333;')
        layout.addWidget(line_l)
        if text:
            lbl = QtWidgets.QLabel(text)
            lbl.setStyleSheet('color:#555; font-size:10px;')
            layout.addWidget(lbl)
            line_r = QtWidgets.QFrame()
            line_r.setFrameShape(QtWidgets.QFrame.HLine)
            line_r.setStyleSheet('color:#333;')
            layout.addWidget(line_r)


# ---------------------------------------------------------------------------
# Bookmark panel
# ---------------------------------------------------------------------------

class BookmarkPanel(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super(BookmarkPanel, self).__init__(
            parent,
            QtCore.Qt.Tool |
            QtCore.Qt.FramelessWindowHint |
            QtCore.Qt.WindowStaysOnTopHint
        )
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setWindowModality(QtCore.Qt.NonModal)
        self._starred = _get_starred()

        self._build_ui()
        self._populate()
        self._position_at_cursor()
        self.installEventFilter(self)

    # ── UI ──────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.setFixedWidth(_cfg['panel_width'])

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        card = QtWidgets.QFrame()
        card.setObjectName('card')
        card.setStyleSheet("""
            QFrame#card {
                background-color: #1e1e1e;
                border: 1px solid #3a3a3a;
                border-radius: 10px;
            }
        """)
        cl = QtWidgets.QVBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(6)

        # Header
        hdr = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel('Bookmark Navigator')
        title.setStyleSheet('color:#e0e0e0; font-size:13px; font-weight:600;')
        hint = QtWidgets.QLabel('ESC to close')
        hint.setStyleSheet('color:#555; font-size:11px;')
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(hint)
        cl.addLayout(hdr)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        sep.setStyleSheet('color:#2e2e2e;')
        cl.addWidget(sep)

        # Filter
        if _cfg['show_filter']:
            self.filter_input = QtWidgets.QLineEdit()
            self.filter_input.setPlaceholderText('Filter bookmarks...')
            self.filter_input.setStyleSheet("""
                QLineEdit {
                    background:#2a2a2a; border:1px solid #3a3a3a;
                    border-radius:5px; color:#e0e0e0;
                    font-size:12px; padding:5px 8px;
                }
                QLineEdit:focus { border:1px solid #666; }
            """)
            self.filter_input.textChanged.connect(self._on_filter)
            cl.addWidget(self.filter_input)

        # Scroll area
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet("""
            QScrollArea { border:none; background:transparent; }
            QScrollBar:vertical { background:#2a2a2a; width:6px; margin:0; }
            QScrollBar::handle:vertical {
                background:#444; border-radius:3px; min-height:20px;
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical { height:0; }
        """)

        self.list_widget = QtWidgets.QWidget()
        self.list_widget.setStyleSheet('background:transparent;')
        self.list_layout = QtWidgets.QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(2)
        scroll.setWidget(self.list_widget)
        scroll.setMaximumHeight(36 * _cfg['max_visible'] + 4)
        cl.addWidget(scroll)

        self.empty_lbl = QtWidgets.QLabel('No bookmarks found.\nEnable the bookmark knob on any node.')
        self.empty_lbl.setAlignment(QtCore.Qt.AlignCenter)
        self.empty_lbl.setStyleSheet('color:#555; font-size:12px; padding:12px;')
        self.empty_lbl.hide()
        cl.addWidget(self.empty_lbl)

        outer.addWidget(card)

    # ── Populate ────────────────────────────────────────────────────────────

    def _populate(self):
        self._starred   = _get_starred()
        self._all_nodes = _sort_nodes(_get_bookmark_nodes())
        self._render(self._all_nodes)

    def _render(self, nodes):
        # Clear
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not nodes:
            self.empty_lbl.show()
            return
        self.empty_lbl.hide()

        starred_nodes   = [n for n in nodes if n.name() in self._starred]
        unstarred_nodes = [n for n in nodes if n.name() not in self._starred]

        if starred_nodes:
            for node in starred_nodes:
                self._add_row(node, is_starred=True)
            if unstarred_nodes:
                self.list_layout.addWidget(_Divider('other bookmarks'))

        for node in unstarred_nodes:
            self._add_row(node, is_starred=False)

        self.list_layout.addStretch()

    def _add_row(self, node, is_starred):
        row = BookmarkRow(node, is_starred)
        row.navigateRequested.connect(self._navigate)
        row.starToggled.connect(self._on_star_toggled)
        self.list_layout.addWidget(row)

    # ── Filter ──────────────────────────────────────────────────────────────

    def _on_filter(self, text):
        text = text.strip().lower()
        if not text:
            self._render(self._all_nodes)
            return
        self._render([n for n in self._all_nodes
                      if text in _node_label(n).lower()
                      or text in n.Class().lower()])

    # ── Star toggled (re-render to reorder) ─────────────────────────────────

    def _on_star_toggled(self, node_name, is_starred):
        self._starred = _get_starred()
        # Re-render current filtered view
        if _cfg['show_filter'] and hasattr(self, 'filter_input'):
            self._on_filter(self.filter_input.text())
        else:
            self._render(self._all_nodes)

    # ── Navigate ────────────────────────────────────────────────────────────

    def _navigate(self, node):
        self.close()
        _center_on_node(node)

    # ── Position / events ───────────────────────────────────────────────────

    def _position_at_cursor(self):
        pos = QtGui.QCursor.pos()
        screen = (QtWidgets.QApplication.screenAt(pos)
                  or QtWidgets.QApplication.primaryScreen())
        sr = screen.availableGeometry()
        w  = _cfg['panel_width']
        x  = pos.x() - w // 2
        y  = pos.y() - 20
        x  = max(sr.left(), min(x, sr.right()  - w))
        y  = max(sr.top(),  min(y, sr.bottom() - (_cfg['max_visible'] * 36 + 140)))
        self.move(x, y)

    def showEvent(self, event):
        super(BookmarkPanel, self).showEvent(event)
        if _cfg['show_filter'] and hasattr(self, 'filter_input'):
            self.filter_input.setFocus()
        # Install app-level filter to catch any click outside the panel
        QtWidgets.QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QtWidgets.QApplication.instance().removeEventFilter(self)
        super(BookmarkPanel, self).hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key_Escape:
            self.close()
        elif event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            for i in range(self.list_layout.count()):
                item = self.list_layout.itemAt(i)
                if item and isinstance(item.widget(), BookmarkRow):
                    item.widget().navigateRequested.emit(item.widget()._node)
                    break
        else:
            super(BookmarkPanel, self).keyPressEvent(event)

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.MouseButtonPress:
            panel_rect = QtCore.QRect(
                self.mapToGlobal(QtCore.QPoint(0, 0)), self.size()
            )
            if not panel_rect.contains(QtGui.QCursor.pos()):
                self.close()
        return False


# ---------------------------------------------------------------------------
# Settings dialog
# ---------------------------------------------------------------------------

class SettingsDialog(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super(SettingsDialog, self).__init__(parent)
        self.setWindowTitle('Bookmark Navigator — Settings')
        self.setMinimumWidth(400)
        self.setStyleSheet("""
            QDialog { background: #1e1e1e; }
            QLabel  { color: #c8c8c8; font-size: 12px; }
            QComboBox, QSpinBox, QDoubleSpinBox {
                background: #2a2a2a; border: 1px solid #3a3a3a;
                border-radius: 4px; color: #e0e0e0;
                font-size: 12px; padding: 4px 8px; min-height: 24px;
            }
            QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {
                border: 1px solid #555;
            }
            QComboBox QAbstractItemView {
                background: #2a2a2a; color: #e0e0e0;
                selection-background-color: #3a3a3a;
            }
            QCheckBox { color: #c8c8c8; font-size: 12px; spacing: 8px; }
            QCheckBox::indicator {
                width:16px; height:16px;
                border:1px solid #3a3a3a; border-radius:3px; background:#2a2a2a;
            }
            QCheckBox::indicator:checked { background:#555; border:1px solid #777; }
            QPushButton {
                background:#2a2a2a; border:1px solid #3a3a3a;
                border-radius:5px; color:#e0e0e0;
                font-size:12px; padding:6px 18px; min-height:28px;
            }
            QPushButton:hover   { background:#333; border:1px solid #555; }
            QPushButton:pressed { background:#3a3a3a; }
            QPushButton#save_btn {
                background:#2d4a2d; border:1px solid #3d6b3d; color:#a8d8a8;
            }
            QPushButton#save_btn:hover { background:#375937; border:1px solid #4e8a4e; }
        """)
        self._build_ui()
        self._load_current()

    def _section(self, text):
        lbl = QtWidgets.QLabel(text.upper())
        lbl.setStyleSheet(
            'color:#666; font-size:10px; font-weight:600; '
            'letter-spacing:1px; margin-top:8px;'
        )
        return lbl

    def _row(self, label, widget):
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel(label))
        h.addStretch()
        h.addWidget(widget)
        return h

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        layout.addWidget(self._section('Appearance'))

        self.spin_width = QtWidgets.QSpinBox()
        self.spin_width.setRange(200, 600)
        self.spin_width.setSingleStep(10)
        layout.addLayout(self._row('Panel width (px)', self.spin_width))

        self.spin_max = QtWidgets.QSpinBox()
        self.spin_max.setRange(4, 30)
        layout.addLayout(self._row('Max visible rows', self.spin_max))

        layout.addWidget(self._section('Behaviour'))

        self.combo_sort = QtWidgets.QComboBox()
        self.combo_sort.addItems(['Name (A–Z)', 'Node type', 'Position in script'])
        self.combo_sort.setMinimumWidth(170)
        layout.addLayout(self._row('Sort bookmarks by', self.combo_sort))

        self.spin_zoom = QtWidgets.QDoubleSpinBox()
        self.spin_zoom.setRange(0.1, 4.0)
        self.spin_zoom.setSingleStep(0.1)
        self.spin_zoom.setDecimals(1)
        layout.addLayout(self._row('Zoom level on navigate', self.spin_zoom))

        self.chk_filter = QtWidgets.QCheckBox('Show search / filter bar')
        layout.addWidget(self.chk_filter)

        self.chk_recurse = QtWidgets.QCheckBox('Include bookmarks inside Groups and Gizmos')
        layout.addWidget(self.chk_recurse)

        layout.addWidget(self._section('Shortcuts'))

        lbl_sc   = QtWidgets.QLabel('Toggle bookmark on selected node')
        lbl_hint = QtWidgets.QLabel('e.g. ctrl+alt+b  —  leave empty to disable')
        lbl_hint.setStyleSheet('color:#555; font-size:10px;')
        self.edit_shortcut = QtWidgets.QLineEdit()
        self.edit_shortcut.setPlaceholderText('ctrl+alt+b')
        self.edit_shortcut.setMaximumWidth(160)
        self.edit_shortcut.setStyleSheet(
            'QLineEdit { background:#2a2a2a; border:1px solid #3a3a3a; '
            'border-radius:4px; color:#e0e0e0; font-size:12px; padding:4px 8px; }'
            'QLineEdit:focus { border:1px solid #666; }'
        )
        sc_row = QtWidgets.QHBoxLayout()
        sc_col = QtWidgets.QVBoxLayout()
        sc_col.setSpacing(2)
        sc_col.addWidget(lbl_sc)
        sc_col.addWidget(lbl_hint)
        sc_row.addLayout(sc_col)
        sc_row.addStretch()
        sc_row.addWidget(self.edit_shortcut)
        layout.addLayout(sc_row)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        sep.setStyleSheet('color:#2e2e2e; margin-top:6px;')
        layout.addWidget(sep)

        footer = QtWidgets.QLabel('Eduardo Brandao  •  eduardo@bosonpost.com.br')
        footer.setAlignment(QtCore.Qt.AlignCenter)
        footer.setStyleSheet('color:#444; font-size:10px; margin-top:4px;')
        layout.addWidget(footer)

        btn_row = QtWidgets.QHBoxLayout()
        btn_reset = QtWidgets.QPushButton('Reset to defaults')
        btn_reset.clicked.connect(self._reset)
        btn_cancel = QtWidgets.QPushButton('Cancel')
        btn_cancel.clicked.connect(self.reject)
        btn_save = QtWidgets.QPushButton('Save')
        btn_save.setObjectName('save_btn')
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _sort_index(self, key):
        return {'name': 0, 'type': 1, 'position': 2}.get(key, 0)

    def _sort_key(self, index):
        return ['name', 'type', 'position'][index]

    def _load_current(self):
        self.spin_width.setValue(_cfg['panel_width'])
        self.spin_max.setValue(_cfg['max_visible'])
        self.combo_sort.setCurrentIndex(self._sort_index(_cfg['sort_by']))
        self.spin_zoom.setValue(_cfg['zoom_level'])
        self.chk_filter.setChecked(_cfg['show_filter'])
        self.chk_recurse.setChecked(_cfg.get('recurse_groups', False))
        self.edit_shortcut.setText(_cfg.get('toggle_shortcut', ''))

    def _reset(self):
        self.spin_width.setValue(_DEFAULTS['panel_width'])
        self.spin_max.setValue(_DEFAULTS['max_visible'])
        self.combo_sort.setCurrentIndex(self._sort_index(_DEFAULTS['sort_by']))
        self.spin_zoom.setValue(_DEFAULTS['zoom_level'])
        self.chk_filter.setChecked(_DEFAULTS['show_filter'])
        self.chk_recurse.setChecked(_DEFAULTS.get('recurse_groups', False))
        self.edit_shortcut.setText(_DEFAULTS.get('toggle_shortcut', ''))

    def _save(self):
        global _cfg
        _cfg['panel_width'] = self.spin_width.value()
        _cfg['max_visible'] = self.spin_max.value()
        _cfg['sort_by']     = self._sort_key(self.combo_sort.currentIndex())
        _cfg['zoom_level']  = round(self.spin_zoom.value(), 1)
        _cfg['show_filter']     = self.chk_filter.isChecked()
        _cfg['recurse_groups']  = self.chk_recurse.isChecked()
        _cfg['toggle_shortcut'] = self.edit_shortcut.text().strip()
        _save_prefs()
        _register_toggle_shortcut(_cfg['toggle_shortcut'])
        self.accept()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_panel_instance = None


def toggle_bookmark():
    """Toggle the native bookmark knob on all selected nodes."""
    selected = [n for n in nuke.selectedNodes() if n.knob('bookmark') is not None]
    if not selected:
        nuke.message(
            'Bookmark Navigator: select one or more nodes first.'
        )
        return
    for node in selected:
        current = node['bookmark'].value()
        node['bookmark'].setValue(not current)


def show():
    """Open the floating Bookmark Navigator panel at the cursor."""
    global _panel_instance

    if _panel_instance is not None:
        try:
            _panel_instance.close()
        except Exception:
            pass
        _panel_instance = None

    if not _get_bookmark_nodes():
        nuke.message(
            'Bookmark Navigator: no bookmarked nodes found.\n\n'
            'To bookmark a node, open its properties and enable\n'
            'the "bookmark" checkbox (the flag icon at the top).'
        )
        return

    parent = QtWidgets.QApplication.activeWindow()
    _panel_instance = BookmarkPanel(parent=parent)
    _panel_instance.show()
    _panel_instance.raise_()
    _panel_instance.activateWindow()


def show_settings():
    """Open the Settings dialog."""
    parent = QtWidgets.QApplication.activeWindow()
    dlg = SettingsDialog(parent=parent)
    dlg.exec_()


# Register the toggle shortcut with whatever is saved in prefs.
# Called once on import — menu.py loads this module at Nuke startup.
try:
    _register_toggle_shortcut(_cfg.get('toggle_shortcut', ''))
except Exception:
    pass  # menu may not be ready yet; user can re-save Settings to register
