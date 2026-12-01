"""The Workflows page: from what the researcher has to what they want.

Top: "What do you have?" and "What do you want?" chips. Middle: a flow diagram
of every chain of programs that gets there (``luci.workflows.routes``), all in
grey and the chosen one in orange, next to the list of routes. Bottom: one
section per step with that program's own form (the first step also takes the
input and the output folder), the single ``luci workflow`` command that runs the
whole chain, Run / Stop and the console. LUCI hands each step's results to the
next one in the same project folder (see ``luci.workflows``).
"""

from __future__ import annotations

import codecs
import re

from PySide6.QtCore import QPointF, QProcess, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSplitter, QToolButton, QVBoxLayout,
    QWidget,
)

from ..commands import native_args
from ..envs.manager import EnvManager
from ..registry import LAYER_BY_KEY, PROGRAM_BY_KEY
from ..workflows import FLOW, HAVE_LABELS, WANT_LABELS, Step, command_line, routes
from . import theme
from .dialogs import ProcessDialog, child_environment, env_state, luci_cli, start_process, stop_process
from .form import PackageForm
from .widgets import CollapsibleGroupBox, FlowLayout, repolish, status_pill

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
STATE_ORDER = {"ok": 0, "update": 1, "missing": 2, "blocked": 3, "pending": 4}
# What each "have" chip starts a standard input of the first step with.
HAVE_TO_MODE = {"smiles": "molecules", "structures": "structures"}
HAVE_HELP = {
    "smiles": "Molecules as SMILES: a CSV with smiles and code_name (add your measured values as "
              "more columns to train a model), or one SMILES.",
    "structures": "A folder of 3D structures (SDF, XYZ, MOL, PDB, Gaussian or ORCA files).",
    "qm_output": "Finished Gaussian / ORCA calculations (.log / .out).",
    "reaction": "Atom-mapped reaction SMILES (a .txt list or a CSV).",
    "table": "A CSV table: descriptors with a measured property, conditions or substrates.",
    "none": "No input file: build metal complexes from names, or start an experiment campaign.",
}


def program_state(key: str, manager: EnvManager) -> tuple[str, str]:
    spec = PROGRAM_BY_KEY[key]
    return min((env_state(manager, v.env) for v in spec.variants), key=lambda item: STATE_ORDER[item[1]])


# ---------------------------------------------------------------------------
# The diagram
# ---------------------------------------------------------------------------
class FlowDiagram(QWidget):
    """Every route as a left-to-right flow: what you have -> programs -> what you get."""

    node_clicked = Signal(str)

    NODE_W, NODE_H, COL_GAP, ROW_GAP, MARGIN = 140, 46, 40, 14, 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("flowDiagram")
        self.setMouseTracking(True)
        self.have: list[str] = []
        self.want = ""
        self.routes: list[list[str]] = []
        self.selected = -1
        self.states: dict[str, str] = {}
        self.boxes: dict[str, QRectF] = {}
        self.columns: list[list[str]] = []
        self._hover = ""

    # ---- data ----------------------------------------------------------------
    def set_routes(self, have: list[str], want: str, found: list[list[str]], states: dict[str, str]):
        self.have, self.want, self.routes, self.states = list(have), want, found, states
        self.selected = 0 if found else -1
        self._layout()
        self.update()

    def set_selected(self, index: int):
        self.selected = index
        self.update()

    def _layout(self):
        """Columns by longest path, so every arrow goes right; one box per program."""
        rank: dict[str, int] = {}
        for route in self.routes:
            for key in route:
                rank.setdefault(key, 0)
        changed = True
        while changed:
            changed = False
            for route in self.routes:
                for a, b in zip(route, route[1:]):
                    if rank[b] < rank[a] + 1:
                        rank[b] = rank[a] + 1
                        changed = True
        depth = max(rank.values(), default=-1) + 1
        programs = [[k for k in PROGRAM_BY_KEY if rank.get(k) == column] for column in range(depth)]
        self.columns = [[f"have:{h}" for h in self.have], *programs]
        if self.routes:
            self.columns.append([f"want:{self.want}"])
        tallest = max((len(c) for c in self.columns), default=1)
        height = 2 * self.MARGIN + tallest * self.NODE_H + (tallest - 1) * self.ROW_GAP
        width = 2 * self.MARGIN + len(self.columns) * self.NODE_W + (len(self.columns) - 1) * self.COL_GAP
        self.boxes = {}
        self.column_of = {key: index for index, column in enumerate(self.columns) for key in column}
        for index, column in enumerate(self.columns):
            x = self.MARGIN + index * (self.NODE_W + self.COL_GAP)
            used = len(column) * self.NODE_H + (len(column) - 1) * self.ROW_GAP
            top = (height - used) / 2
            for row, key in enumerate(column):
                self.boxes[key] = QRectF(x, top + row * (self.NODE_H + self.ROW_GAP), self.NODE_W, self.NODE_H)
        # Arrows that jump over a column run in a lane under the boxes they pass.
        self.lane = max((box.bottom() for box in self.boxes.values()), default=0) + 14
        jumps = any(abs(self.column_of.get(a, 0) - self.column_of.get(b, 0)) > 1 for a, b in self.edges())
        if jumps:
            height = self.lane + 18
        self.setMinimumSize(QSize(int(width), int(max(height, 120))))
        self.updateGeometry()

    def _edge_path(self, a: str, b: str) -> QPainterPath:
        start, end = self.boxes[a], self.boxes[b]
        p1 = QPointF(start.right(), start.center().y())
        p2 = QPointF(end.left(), end.center().y())
        path = QPainterPath(p1)
        if self.column_of[b] - self.column_of[a] > 1:
            # Down to the lane, along it, and up into the target box.
            lane = self.lane + 4 * (self.column_of[b] - self.column_of[a])
            out = QPointF(p1.x() + 18, lane)
            back = QPointF(p2.x() - 18, lane)
            path.cubicTo(QPointF(p1.x() + 14, p1.y()), QPointF(p1.x() + 6, lane), out)
            path.lineTo(back)
            path.cubicTo(QPointF(p2.x() - 6, lane), QPointF(p2.x() - 14, p2.y()), p2)
            return path
        bend = max(24.0, (p2.x() - p1.x()) / 2)
        path.cubicTo(QPointF(p1.x() + bend, p1.y()), QPointF(p2.x() - bend, p2.y()), p2)
        return path

    def edges(self) -> set[tuple[str, str]]:
        found = set()
        for route in self.routes:
            found |= self._route_edges(route)
        return found

    def _route_edges(self, route: list[str]) -> set[tuple[str, str]]:
        first = PROGRAM_BY_KEY[route[0]]
        starts = [h for h in self.have if h in first.tags.inputs or h == "none"] or self.have[:1]
        pairs = {(f"have:{h}", route[0]) for h in starts}
        pairs |= set(zip(route, route[1:]))
        pairs.add((route[-1], f"want:{self.want}"))
        return pairs

    # ---- painting --------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BLACK))
        if not self.routes:
            p.setPen(QColor(theme.CREAM_3))
            p.setFont(QFont(theme.BODY_FONT, 11))
            p.drawText(self.rect(), Qt.AlignCenter, "Choose what you have and what you want: the programs "
                                                    "that get you there appear here.")
            return
        chosen = self.routes[self.selected] if 0 <= self.selected < len(self.routes) else []
        chosen_edges = self._route_edges(chosen) if chosen else set()
        chosen_nodes = {key for edge in chosen_edges for key in edge}
        for a, b in sorted(self.edges(), key=lambda e: (e in chosen_edges)):
            if a not in self.boxes or b not in self.boxes:
                continue
            on = (a, b) in chosen_edges
            path = self._edge_path(a, b)
            p2 = QPointF(self.boxes[b].left(), self.boxes[b].center().y())
            p.setPen(QPen(QColor(theme.ORANGE if on else theme.LINE_2), 2.2 if on else 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            if on:  # arrow head
                p.setBrush(QColor(theme.ORANGE))
                head = QPainterPath(p2)
                head.lineTo(p2 + QPointF(-7, -4))
                head.lineTo(p2 + QPointF(-7, 4))
                head.closeSubpath()
                p.drawPath(head)
        for key, box in self.boxes.items():
            self._node(p, key, box, key in chosen_nodes)

    def _node(self, p: QPainter, key: str, box: QRectF, on: bool):
        kind, name = key.split(":", 1) if ":" in key else ("program", key)
        end = kind in ("have", "want")
        # The theme's "leaf" corners: two big opposite radii, two small ones.
        big, small = 14.0, 3.0
        path = QPainterPath()
        path.moveTo(box.left() + big, box.top())
        path.lineTo(box.right() - small, box.top())
        path.quadTo(box.right(), box.top(), box.right(), box.top() + small)
        path.lineTo(box.right(), box.bottom() - big)
        path.quadTo(box.right(), box.bottom(), box.right() - big, box.bottom())
        path.lineTo(box.left() + small, box.bottom())
        path.quadTo(box.left(), box.bottom(), box.left(), box.bottom() - small)
        path.lineTo(box.left(), box.top() + big)
        path.quadTo(box.left(), box.top(), box.left() + big, box.top())
        if end:
            fill = QColor(theme.ORANGE if on else theme.FILTER_BG)
            line = QColor(theme.ORANGE if on else theme.FILTER_BORDER)
        else:
            fill = QColor(theme.ORANGE_TINT if on else theme.BLACK)
            line = QColor(theme.ORANGE if on else (theme.CREAM_3 if key == self._hover else theme.LINE_2))
        p.setPen(QPen(line, 1.6 if on else 1.0))
        p.setBrush(fill)
        p.drawPath(path)
        if end:
            title = HAVE_LABELS.get(name, name) if kind == "have" else WANT_LABELS.get(name, name)
            caption = "you have" if kind == "have" else "you get"
            text_colour = QColor(theme.ON_ACCENT if on else theme.AMBER)
        else:
            spec = PROGRAM_BY_KEY[name]
            title, caption = spec.name, LAYER_BY_KEY[spec.layer].title
            text_colour = QColor(theme.CREAM if on or self.states.get(name) == "ok" else theme.CREAM_2)
            dot = {"ok": theme.GREEN, "update": theme.BLUE, "missing": theme.CREAM_3,
                   "blocked": theme.RED, "pending": theme.PURPLE}.get(self.states.get(name, ""), theme.CREAM_3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(dot))
            p.drawEllipse(QPointF(box.right() - 11, box.top() + 11), 3.5, 3.5)
        title_font = QFont(theme.BODY_FONT, 10)
        title_font.setBold(True)
        p.setFont(title_font)
        p.setPen(text_colour)
        metrics = QFontMetricsF(title_font)
        shown = metrics.elidedText(title, Qt.ElideRight, box.width() - 30)
        p.drawText(QRectF(box.left() + 12, box.top() + 6, box.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   shown)
        small_font = QFont(theme.BODY_FONT, 8)
        p.setFont(small_font)
        p.setPen(QColor(theme.ON_ACCENT if (on and end) else theme.CREAM_3))
        p.drawText(QRectF(box.left() + 12, box.top() + 24, box.width() - 24, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   caption)

    # ---- mouse -------------------------------------------------------------------
    def _key_at(self, point) -> str:
        return next((k for k, box in self.boxes.items() if box.contains(point) and ":" not in k), "")

    def mouseMoveEvent(self, event):
        key = self._key_at(event.position())
        if key != self._hover:
            self._hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.setToolTip(PROGRAM_BY_KEY[key].description if key else "")
            self.update()

    def mousePressEvent(self, event):
        key = self._key_at(event.position())
        if key:
            self.node_clicked.emit(key)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
class WorkflowPage(QWidget):
    """Build a chain of programs from what you have to what you want, and run it."""

    environments_changed = Signal()

    def __init__(self, settings: QSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.forms: dict[str, PackageForm] = {}
        self.found: list[list[str]] = []
        self.route: list[str] = []
        self.process: QProcess | None = None
        self._stopping = False
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QWidget()
        header.setObjectName("formPanel")
        actions = QHBoxLayout(header)
        actions.setContentsMargins(22, 10, 22, 4)
        title = QLabel("Workflows")
        title.setObjectName("pageTitle")
        actions.addWidget(title)
        actions.addStretch(1)
        self.run_button = QPushButton("Run")
        self.run_button.setObjectName("runButton")
        self.run_button.clicked.connect(self.run)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop)
        actions.addWidget(self.run_button)
        actions.addWidget(self.stop_button)
        root.addWidget(header)

        body = QWidget()
        body.setObjectName("formPanel")
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(26, 4, 26, 18)
        self.body.setSpacing(12)
        caption = QLabel("Say what you have and what you want: LUCI shows every chain of programs that "
                         "gets there. Pick one, set each step, and run it as one workflow; each step "
                         "reads the previous step's results, all in one project folder, and "
                         "LUCI_workflows.dat explains it.")
        caption.setObjectName("pageCaption")
        caption.setWordWrap(True)
        self.body.addWidget(caption)

        goals = CollapsibleGroupBox("What you have and what you want")
        goals_layout = QVBoxLayout(goals)
        goals_layout.setSpacing(8)
        self.have_buttons = self._chips(goals_layout, "What do you have?", HAVE_LABELS, HAVE_HELP,
                                        exclusive=False)
        self.want_buttons = self._chips(goals_layout, "What do you want?", WANT_LABELS,
                                        {k: LAYER_BY_KEY[k].description for k in WANT_LABELS}, exclusive=True)
        self.body.addWidget(goals)

        routes_box = CollapsibleGroupBox("Routes")
        routes_layout = QVBoxLayout(routes_box)
        self.routes_note = QLabel("")
        self.routes_note.setObjectName("pageSubtitle")
        self.routes_note.setWordWrap(True)
        routes_layout.addWidget(self.routes_note)
        split = QVBoxLayout()
        split.setSpacing(10)
        self.diagram = FlowDiagram()
        self.diagram.node_clicked.connect(self._node_clicked)
        diagram_scroll = QScrollArea()
        diagram_scroll.setObjectName("flowScroll")
        diagram_scroll.setWidget(self.diagram)
        diagram_scroll.setWidgetResizable(True)
        diagram_scroll.setFrameShape(QFrame.NoFrame)
        diagram_scroll.setMinimumHeight(220)
        self.diagram_scroll = diagram_scroll
        split.addWidget(diagram_scroll)
        self.route_list = QListWidget()
        self.route_list.setObjectName("routeList")
        self.route_list.setTextElideMode(Qt.ElideNone)
        self.route_list.setWordWrap(True)
        self.route_list.setMinimumHeight(120)
        self.route_list.setMaximumHeight(200)
        self.route_list.currentRowChanged.connect(self._route_selected)
        split.addWidget(self.route_list)
        routes_layout.addLayout(split)
        self.body.addWidget(routes_box)

        self.steps_box = CollapsibleGroupBox("Steps")
        self.steps_layout = QVBoxLayout(self.steps_box)
        self.steps_layout.setSpacing(10)
        self.steps_hint = QLabel("Choose a route above.")
        self.steps_hint.setObjectName("pageSubtitle")
        self.steps_layout.addWidget(self.steps_hint)
        self.body.addWidget(self.steps_box)
        self.step_widgets: list[QWidget] = []

        command_box = CollapsibleGroupBox("Workflow command")
        command_layout = QVBoxLayout(command_box)
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("preview")
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(110)
        command_layout.addWidget(self.preview)
        copy_row = QHBoxLayout()
        note = QLabel("One command runs the whole workflow, from a terminal too (luci workflow ...).")
        note.setObjectName("hint")
        copy_row.addWidget(note, 1)
        copy = QPushButton("Copy command")
        copy.setObjectName("secondaryButton")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.command_text()))
        copy_row.addWidget(copy)
        command_layout.addLayout(copy_row)
        self.body.addWidget(command_box)
        self.body.addStretch(1)

        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        splitter.addWidget(scroll)
        console_panel = QWidget()
        console_layout = QVBoxLayout(console_panel)
        console_layout.setContentsMargins(22, 8, 22, 16)
        console_label = QLabel("Execution console")
        console_label.setObjectName("consoleLabel")
        console_layout.addWidget(console_label)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMinimumHeight(60)
        self.console.setPlaceholderText("Output of the workflow appears here, step after step.")
        console_layout.addWidget(self.console)
        splitter.addWidget(console_panel)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([640, 120])
        root.addWidget(splitter, 1)
        self.refresh()

    # ---- chips -----------------------------------------------------------------
    def _chips(self, layout: QVBoxLayout, label: str, items: dict, helps: dict, exclusive: bool):
        row = QHBoxLayout()
        row.setSpacing(16)
        title = QLabel(label)
        title.setObjectName("filterLabel")
        title.setMinimumWidth(150)
        row.addWidget(title, 0, Qt.AlignVCenter)
        holder = QWidget()
        holder.setObjectName("formPanel")
        flow = FlowLayout(holder, spacing=8)
        buttons = {}
        for key, text in items.items():
            button = QToolButton()
            button.setObjectName("filterChip")
            button.setText(text)
            button.setToolTip(helps.get(key, ""))
            button.setCheckable(True)
            button.setAutoExclusive(False)
            button.setCursor(Qt.PointingHandCursor)
            button.toggled.connect(lambda on, k=key, ex=exclusive: self._chip_toggled(k, on, ex))
            flow.addWidget(button)
            buttons[key] = button
        holder.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addWidget(holder, 1)
        layout.addLayout(row)
        return buttons

    def _chip_toggled(self, key: str, on: bool, exclusive: bool):
        if exclusive and on:
            for other, button in self.want_buttons.items():
                if other != key and button.isChecked():
                    button.blockSignals(True)
                    button.setChecked(False)
                    button.blockSignals(False)
        self.update_routes()

    def have(self) -> list[str]:
        return [k for k, b in self.have_buttons.items() if b.isChecked()]

    def want(self) -> str:
        return next((k for k, b in self.want_buttons.items() if b.isChecked()), "")

    def choose(self, have: list[str], want: str):
        """Select chips from code (the assistant, tests)."""
        for key, button in self.have_buttons.items():
            button.blockSignals(True)
            button.setChecked(key in have)
            button.blockSignals(False)
        for key, button in self.want_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == want)
            button.blockSignals(False)
        self.update_routes()

    # ---- routes ------------------------------------------------------------------
    def refresh(self):
        """Environment states changed (installed, removed)."""
        manager = EnvManager()
        self.states = {key: program_state(key, manager)[1] for key in PROGRAM_BY_KEY}
        self.update_routes(keep=True)

    def update_routes(self, keep: bool = False):
        have, want = self.have(), self.want()
        previous = list(self.route)
        self.found = routes(set(have), want) if have and want else []
        self.diagram.set_routes(have, want, self.found, getattr(self, "states", {}))
        # The whole diagram in view (it scrolls sideways when it is wider than the page).
        self.diagram_scroll.setMinimumHeight(min(max(self.diagram.minimumHeight() + 16, 160), 620))
        self.route_list.blockSignals(True)
        self.route_list.clear()
        for number, route in enumerate(self.found, 1):
            names = " → ".join(PROGRAM_BY_KEY[k].name for k in route)
            missing = [PROGRAM_BY_KEY[k].name for k in route if self.states.get(k) not in ("ok", "update")]
            item = QListWidgetItem(f"{number}. {names}")
            item.setToolTip(f"Not installed yet: {', '.join(missing)}" if missing else "Every program is installed.")
            if missing:
                item.setForeground(QColor(theme.CREAM_3))
            self.route_list.addItem(item)
        self.route_list.blockSignals(False)
        if not have or not want:
            self.routes_note.setText("Choose what you have and what you want.")
        elif not self.found:
            self.routes_note.setText("No chain of programs in LUCI goes from there to there. Try another "
                                     "input or another result.")
        else:
            self.routes_note.setText(f"{len(self.found)} route(s). Click a route, or a program in the "
                                     "diagram; grey dots are programs not installed yet.")
        index = self.found.index(previous) if keep and previous in self.found else (0 if self.found else -1)
        self.route_list.setCurrentRow(index)
        self._route_selected(index)

    def _route_selected(self, index: int):
        self.route = self.found[index] if 0 <= index < len(self.found) else []
        self.diagram.set_selected(index)
        self._build_steps()
        self.update_preview()

    def _node_clicked(self, key: str):
        """The route through this program that keeps most of the current one."""
        candidates = [i for i, r in enumerate(self.found) if key in r]
        if not candidates:
            return
        best = max(candidates, key=lambda i: (len(set(self.found[i]) & set(self.route)), -len(self.found[i])))
        self.route_list.setCurrentRow(best)

    # ---- steps -------------------------------------------------------------------
    def form_for(self, key: str) -> PackageForm:
        if key not in self.forms:
            spec = PROGRAM_BY_KEY[key]
            form = PackageForm(LAYER_BY_KEY[spec.layer], spec, self.settings)
            for box in form.findChildren(CollapsibleGroupBox):
                if "Command preview" in box.title():
                    box.hide()
            form.preview.textChanged.connect(self.update_preview)
            self.forms[key] = form
        return self.forms[key]

    def _build_steps(self):
        # Keep the forms (their settings survive a change of route) before dropping the boxes.
        for form in self.forms.values():
            if form.parent() is not None:
                form.setParent(None)
        for widget in self.step_widgets:
            widget.setParent(None)
            widget.deleteLater()
        self.step_widgets = []
        self.steps_hint.setVisible(not self.route)
        manager = EnvManager()
        for number, key in enumerate(self.route, 1):
            spec = PROGRAM_BY_KEY[key]
            box = CollapsibleGroupBox(f"Step {number}: {spec.name}", expanded=number == 1)
            layout = QVBoxLayout(box)
            layout.setContentsMargins(0, 4, 0, 0)
            top = QHBoxLayout()
            text, state = program_state(key, manager)
            top.addWidget(status_pill(text, state))
            if number > 1:
                how = FLOW[self.route[number - 2]][key]
                came = ("reads the 3D structures of step " if how == "structures" else
                        "reads the descriptors of step ") + str(number - 1)
                if how == "table":
                    came += ", joined with the measured values of your molecule CSV by code_name"
                note = QLabel(f"{LAYER_BY_KEY[spec.layer].title} · {came}.")
            else:
                note = QLabel(f"{LAYER_BY_KEY[spec.layer].title} · {spec.description}")
            note.setObjectName("pageCaption")
            note.setWordWrap(True)
            top.addWidget(note, 1)
            if state in ("missing", "update"):
                install = QPushButton("Install" if state == "missing" else "Update")
                install.setObjectName("primaryButton")
                install.clicked.connect(lambda _=False, k=key: self.install(k))
                top.addWidget(install)
            layout.addLayout(top)
            form = self.form_for(key)
            self._set_input_rows(form, number == 1)
            if key == "robert" and number > 1:
                first = self.form_for(self.route[0])
                form.columns_source = lambda f=first: f.input_value() if f.mode_key() == "molecules" else ""
                form.refresh_columns()
            layout.addWidget(form)
            box.content_shown.connect(form._apply_visibility)
            self.steps_layout.addWidget(box)
            self.step_widgets.append(box)
        if self.route:
            first = self.form_for(self.route[0])
            wanted = next((HAVE_TO_MODE[h] for h in self.have() if h in HAVE_TO_MODE), "")
            if first.input_combo is not None and wanted:
                index = first.input_combo.findData(wanted)
                if index >= 0:
                    first.input_combo.setCurrentIndex(index)

    def _set_input_rows(self, form: PackageForm, first: bool):
        """The first step takes the input and the output folder; later steps read the previous one."""
        layout = getattr(form, "_input_form", None)
        if layout is None:
            return
        form._workflow_first = first
        group = layout.parentWidget()
        if isinstance(group, CollapsibleGroupBox) and not getattr(form, "_input_rows_hooked", False):
            # Folding and unfolding the section shows all its rows again: hide them once more.
            form._input_rows_hooked = True
            group.content_shown.connect(lambda f=form: self._set_input_rows(f, f._workflow_first))
        hidden = [w for w in (form.input_combo, form.input_stack, form.destination) if w is not None]
        for row in range(layout.rowCount()):
            field = layout.itemAt(row, layout.ItemRole.FieldRole)
            widgets = []
            if field is not None:
                if field.widget() is not None:
                    widgets.append(field.widget())
                elif field.layout() is not None:
                    item_layout = field.layout()
                    widgets += [item_layout.itemAt(i).widget() for i in range(item_layout.count())
                                if item_layout.itemAt(i).widget() is not None]
            if any(w in hidden for w in widgets):
                layout.setRowVisible(row, first)

    # ---- command -------------------------------------------------------------------
    def steps(self) -> tuple[list[Step], list[str], str]:
        """(steps, LUCI input flags, output folder) of the chosen route, from the forms."""
        steps, inputs, output = [], [], ""
        for number, key in enumerate(self.route, 1):
            form = self.form_for(key)
            spec = form.package
            variant = form.current_variant()
            if number == 1:
                command = form.command()
                native = command[command.index("--") + 1:] if "--" in command else []
                inputs = form.input_args()
                # Left automatic: the project folder is the input's folder (LUCI's default).
                output = form.destination.text().strip() if form.destination is not None \
                    and not form._auto_destination else ""
            else:
                native = native_args(spec, variant, values=form.values(), advanced=form.advanced.toPlainText())
            token_variant = variant.key if len(spec.variants) > 1 else ""
            steps.append(Step(key, token_variant, native))
        return steps, inputs, output

    def command_text(self) -> str:
        if not self.route:
            return ""
        steps, inputs, output = self.steps()
        return command_line(steps, inputs, output, multiline=True)

    def update_preview(self):
        text = self.command_text() or "Choose a route to see the command that runs it."
        if self.preview.toPlainText() != text:
            self.preview.setPlainText(text)

    def missing(self) -> list[str]:
        problems = []
        for number, key in enumerate(self.route, 1):
            form = self.form_for(key)
            labels = form.missing_required()
            if number > 1:
                mode = form.current_mode()
                labels = [l for l in labels if not (mode is not None and l == mode.label)]
                if key == "robert":
                    labels = [l for l in labels if l != "Name column"]  # code_name, set by the workflow
            problems += [f"Step {number} ({form.package.name}): {label}" for label in labels]
        return problems

    # ---- running ---------------------------------------------------------------------
    def install(self, key: str):
        spec = PROGRAM_BY_KEY[key]
        env = spec.variants[0].env
        ProcessDialog(f"Installing {spec.name}", luci_cli("env", "install", env), self).exec()
        self.refresh()
        self.environments_changed.emit()

    def run(self):
        if self.is_running() or not self.route:
            return
        not_ready = [PROGRAM_BY_KEY[k].name for k in self.route if self.states.get(k) not in ("ok", "update")]
        if not_ready:
            QMessageBox.warning(self, "Programs not installed",
                                "Install them first (button in each step):\n\n• " + "\n• ".join(not_ready))
            return
        missing = self.missing()
        if missing:
            QMessageBox.warning(self, "Missing information", "Fill in before running:\n\n• " + "\n• ".join(missing))
            return
        steps, inputs, output = self.steps()
        argv = ["workflow", *inputs] + (["--output-dir", output] if output else [])
        for step in steps:
            argv += ["--step", step.token(), *step.flags]
        command = luci_cli(*argv)
        self._decoder.reset()
        self.console.clear()
        self.console.appendPlainText("$ " + command_line(steps, inputs, output) + "\n")
        self.process = QProcess(self)
        self.process.setProcessEnvironment(child_environment())
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self._stopping = False
        start_process(self.process, command)

    def _read_output(self):
        if self.process is None:
            return
        data = self._decoder.decode(bytes(self.process.readAllStandardOutput()))
        if data:
            self.console.moveCursor(QTextCursor.End)
            self.console.insertPlainText(ANSI.sub("", data).replace("\r\n", "\n"))
            self.console.ensureCursorVisible()

    def _finished(self, exit_code: int, _status=None):
        self._read_output()
        if self._stopping:
            self.console.appendPlainText("\n[LUCI] Workflow stopped by the user.\n")
        else:
            self.console.appendPlainText(f"\n[LUCI] Workflow finished with exit code {exit_code}.\n")
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.environments_changed.emit()

    def _error(self, error):
        if error == QProcess.FailedToStart and self.process is not None:
            self.console.appendPlainText(f"\n[LUCI] Could not start: {self.process.errorString()}\n")
            self.run_button.setEnabled(True)
            self.stop_button.setEnabled(False)

    def stop(self, wait: bool = False):
        if not self.is_running():
            return
        self._stopping = True
        self.console.appendPlainText("\n[LUCI] Stopping...\n")
        stop_process(self.process, wait=wait)

    def is_running(self) -> bool:
        return self.process is not None and self.process.state() != QProcess.NotRunning

    def apply_theme(self):
        self.diagram.update()
        for form in self.forms.values():
            form.update()
        repolish(self)


__all__ = ["FlowDiagram", "WorkflowPage"]
