"""Take the screenshots of Help > Tutorials from the real LUCI window.

    QT_QPA_PLATFORM=offscreen python tools/tutorial_frames.py

Builds the window in a throw-away LUCI home (AQME, Morfeus and ROBERT marked as
installed, a fake API key so the robot is on), walks through every step of
``luci.gui.tutorials.TUTORIALS`` and writes, for the dark and the light theme,

    src/luci/gui/assets/tutorials/<dark|light>/<tutorial>-<step>.png
    src/luci/gui/assets/tutorials/frames.json      (the outlined part of every step)

Nothing is run and no real key or setting of yours is read. Run it again after
changing a screen or a step.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# A clean, neutral home: the paths in the screenshots read /home/researcher/... when that folder
# can be made (Linux, CI); otherwise a temporary folder.
SANDBOX = Path(tempfile.mkdtemp(prefix="luci-tutorial-"))
HOME = Path("/home/researcher")
try:
    HOME.mkdir(parents=True, exist_ok=True)
    _MADE_HOME = not any(HOME.iterdir())
except OSError:
    HOME, _MADE_HOME = SANDBOX / "researcher", False
    HOME.mkdir(parents=True)
os.environ.update(HOME=str(HOME), USERPROFILE=str(HOME), XDG_CONFIG_HOME=str(SANDBOX / "config"),
                  LUCI_HOME=str(HOME / ".luci"))
for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(name, None)

from PySide6.QtCore import QBuffer, QPoint, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea, QSplitter, QWidget  # noqa: E402

from luci.gui import theme  # noqa: E402
from luci.gui.tutorials import FRAME_HEIGHT, FRAME_WIDTH, TUTORIALS  # noqa: E402

ASSETS = ROOT / "src" / "luci" / "gui" / "assets" / "tutorials"
PROJECT = HOME / "project"
MOLECULES = PROJECT / "boiling_points.csv"


def fake_install(env_key: str):
    from luci.envs.manager import MARKER, EnvManager
    manager = EnvManager(Path(os.environ["LUCI_HOME"]))
    manager.prefix(env_key).mkdir(parents=True, exist_ok=True)
    manager.workspace(env_key).mkdir(parents=True, exist_ok=True)
    manager.manifest(env_key).write_text(manager.packaged_manifest(env_key).read_text())
    (manager.workspace(env_key) / MARKER).write_text(json.dumps({"manifest": manager._manifest_hash(env_key)}))


def settle(app, rounds: int = 6):
    for _ in range(rounds):
        app.processEvents()


def rect_of(window, *widgets, pad: int = 6) -> list[int]:
    """The part of the window covered by ``widgets`` (union), with a margin."""
    area = QRect()
    for widget in widgets:
        top_left = widget.mapTo(window, QPoint(0, 0))
        area = area.united(QRect(top_left, widget.size()))
    area = area.adjusted(-pad, -pad, pad, pad).intersected(window.rect())
    return [area.x(), area.y(), area.width(), area.height()]


def reveal(widget: QWidget, margin: int = 40):
    """Scroll every scroll area that holds ``widget`` until it is in view."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            parent.ensureWidgetVisible(widget, margin, margin)
        parent = parent.parentWidget()


def overlay(base: QPixmap, top: QPixmap) -> tuple[QPixmap, QPoint]:
    """A dialog drawn over the dimmed window, as it looks when it is open."""
    result = QPixmap(base)
    p = QPainter(result)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(result.rect(), QColor(0, 0, 0, 110))
    origin = QPoint((base.width() - top.width()) // 2, (base.height() - top.height()) // 2)
    path = QPainterPath()
    path.addRoundedRect(QRectF(origin, top.size()), 10, 10)
    p.setClipPath(path)
    p.drawPixmap(origin, top)
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.LINE_2), 1))
    p.drawPath(path)
    p.end()
    return result, origin


class Shooter:
    def __init__(self, app, mode: str):
        self.app, self.mode = app, mode
        self.frames: dict[str, QPixmap] = {}
        self.rects: dict[str, list[int]] = {}

    def window(self):
        from luci.gui.app import MainWindow
        theme.set_mode(self.mode)
        window = MainWindow()
        window.apply_theme(self.mode)
        window.resize(FRAME_WIDTH, FRAME_HEIGHT)
        window.show()
        window.show_home()
        settle(self.app)
        return window

    def shoot(self, key: str, window, rect: list[int] | None, pixmap: QPixmap | None = None):
        settle(self.app)
        self.frames[key] = pixmap if pixmap is not None else window.grab()
        if rect:
            self.rects[key] = rect


# ---------------------------------------------------------------------------- tutorials
def programs(s: Shooter):
    w = s.window()
    s.shoot("programs-home", w, rect_of(w, w.home.grid_holder))
    w.home.search.setText("CSEARCH")
    settle(s.app)
    found = [c for c in w.home.results.findChildren(QWidget) if c.isVisible() and c.width() < 600]
    s.shoot("programs-search", w, rect_of(w, w.home.search, w.home.workflow_button, *found, pad=8))
    w.home.clear_search()
    w.open_layer("struct")
    settle(s.app)
    w.filter_bar.buttons["smiles"].setChecked(True)
    settle(s.app)
    s.shoot("programs-filter", w, rect_of(w, w.filter_bar, pad=0))
    card = next(c for c in w.findChildren(QWidget, "programCard")
                if getattr(c, "spec", None) is not None and c.spec.key == "aqme_csearch" and c.isVisible())
    s.shoot("programs-card", w, rect_of(w, card))
    w.open_program("aqme_csearch")
    settle(s.app)
    workspace = w.current_workspace()
    form, page = workspace.current_form(), workspace.current_package()
    form.input_widgets["molecules"].edit.setText(str(MOLECULES))
    settle(s.app)
    group = _group_of(form.input_stack, form)
    s.shoot("programs-input", w, rect_of(w, group))
    method = _group_of(form.widgets["program"], form)
    core = _group_of(form.widgets["sample"], form)
    reveal(core)
    settle(s.app)
    s.shoot("programs-options", w, rect_of(w, method, core))
    s.shoot("programs-run", w, rect_of(w, page.run_button, page.stop_button, pad=8))
    page.console.setPlainText(CSEARCH_LOG)
    console_room(page.console, 330)
    settle(s.app)
    page.console.verticalScrollBar().setValue(page.console.verticalScrollBar().maximum())
    s.shoot("programs-console", w, rect_of(w, page.console))
    w.close()


def console_room(console: QWidget, height: int):
    """Give the console of a page ``height`` pixels (the splitter above it gives them up)."""
    parent = console.parentWidget()
    while parent is not None and not isinstance(parent, QSplitter):
        parent = parent.parentWidget()
    if parent is not None:
        total = sum(parent.sizes())
        parent.setSizes([total - height, height])


def fold(form: QWidget, *keep: QWidget):
    """Fold every section of ``form`` except the ones that hold ``keep``."""
    from luci.gui.widgets import CollapsibleGroupBox
    wanted = {_group_of(widget, form) for widget in keep}
    for box in form.findChildren(CollapsibleGroupBox):
        if box in wanted or any(box.isAncestorOf(w) for w in wanted):
            box.expand()
        else:
            box.collapse()


def _group_of(widget: QWidget, form: QWidget) -> QWidget:
    """The folding section (CollapsibleGroupBox) that holds ``widget``."""
    from luci.gui.widgets import CollapsibleGroupBox
    parent = widget
    while parent is not None and parent is not form:
        if isinstance(parent, CollapsibleGroupBox):
            return parent
        parent = parent.parentWidget()
    return widget


def workflows(s: Shooter):
    w = s.window()
    s.shoot("workflows-start", w, rect_of(w, w.home.workflow_button, pad=8))
    w.show_workflows()
    page = w.workflow_page
    page.choose(["smiles"], "pred")
    settle(s.app)
    chips = [b for b in (*page.have_buttons.values(), *page.want_buttons.values())]
    s.shoot("workflows-goals", w, rect_of(w, *chips, pad=10))
    target = ["aqme_csearch", "morfeus", "robert"]
    page.route_list.setCurrentRow(page.found.index(target))
    settle(s.app)
    reveal(page.diagram_scroll, 10)
    s.shoot("workflows-diagram", w, rect_of(w, page.diagram_scroll))
    reveal(page.route_list, 10)
    settle(s.app)
    s.shoot("workflows-routes", w, rect_of(w, page.route_list))
    first = page.form_for("aqme_csearch")
    first.input_widgets["molecules"].edit.setText(str(MOLECULES))
    robert = page.form_for("robert")
    robert.refresh_columns()
    y = robert.widgets["y"]
    y.setCurrentIndex(max(0, y.findData("bp_C")))
    settle(s.app)
    console_room(page.console, 90)
    first_box, last_box = page.step_widgets[0], page.step_widgets[-1]
    fold(first, first.input_widgets["molecules"])
    settle(s.app)
    reveal(first_box, 20)
    settle(s.app)
    s.shoot("workflows-first", w, rect_of(w, first_box))
    first_box.collapse()
    last_box.expand()
    fold(robert, y)
    settle(s.app)
    reveal(last_box, 10)
    settle(s.app)
    s.shoot("workflows-last", w, rect_of(w, _group_of(y, robert)))
    last_box.collapse()
    settle(s.app)
    reveal(page.preview, 10)
    settle(s.app)
    s.shoot("workflows-command", w, rect_of(w, page.preview))
    page.console.setPlainText(WORKFLOW_LOG)
    console_room(page.console, 260)
    settle(s.app)
    s.shoot("workflows-results", w, rect_of(w, page.console))
    w.close()


def assistant(s: Shooter):
    import luci.assistant.config as config
    import luci.assistant.session as session_module
    real_has_key = config.has_key
    session_module.AssistantSession.warm_up = lambda self: None
    config.has_key = lambda provider: False
    w = s.window()
    view = w._assistant
    w.open_layer("feat")
    settle(s.app)
    view.refresh_availability()
    s.shoot("assistant-robot", w, rect_of(w, view.robot, view.help, pad=8))
    from luci.gui.dialogs import SettingsDialog
    dialog = SettingsDialog(w)
    dialog.setStyleSheet(theme.style())
    edits = list(dialog.api_keys.values())
    edits[0].setText("sk-proj-0000000000000000000000000000")
    dialog.resize(900, dialog.sizeHint().height())
    dialog.show()
    settle(s.app)
    picture = dialog.grab()
    composite, origin = overlay(w.grab(), picture)
    labels = [dialog.layout().itemAt(3).layout().labelForField(e) for e in edits]
    top = min(e.mapTo(dialog, QPoint(0, 0)).y() for e in edits)
    bottom = max(e.mapTo(dialog, QPoint(0, 0)).y() + e.height() for e in edits)
    left = min(label.mapTo(dialog, QPoint(0, 0)).x() for label in labels if label is not None)
    right = max(e.mapTo(dialog, QPoint(0, 0)).x() + e.width() for e in edits)
    s.shoot("assistant-keys", w, [origin.x() + left - 8, origin.y() + top - 8,
                                  right - left + 16, bottom - top + 16], composite)
    dialog.close()
    config.has_key = lambda provider: True
    view.refresh_availability()
    session = view.session
    session.set_panel_visible(True)
    settle(s.app)
    panel = view.panel
    panel.paint()
    s.shoot("assistant-chat", w, rect_of(w, panel.model_box, pad=8))
    session.messages = [
        {"role": "user", "text": "Which program gives me Sterimol parameters for my phosphine ligands?"},
        {"role": "assistant", "text": ASK_ANSWER},
    ]
    panel.paint()
    s.shoot("assistant-ask", w, rect_of(w, panel.view))
    session.set_control(True)
    w.open_program("dbstep")
    settle(s.app)
    form = w.current_workspace().current_form()
    folder = PROJECT / "ligands"
    form.input_widgets["structures"].edit.setText(str(folder))
    form.widgets["sterimol"].setChecked(True)
    session.messages += [
        {"role": "user", "text": "Open DBSTEP with my ligands folder and turn on Sterimol."},
        {"role": "assistant", "text": CONTROL_ANSWER},
    ]
    session.set_panel_visible(True)
    panel.paint()
    s.shoot("assistant-control", w, rect_of(w, view.switch, view.robot, pad=8))
    s.shoot("assistant-buttons", w, rect_of(w, panel.web_button, panel.new_button, panel.close_button, pad=8))
    config.has_key = real_has_key
    w.close()


CSEARCH_LOG = """$ luci struct --backend aqme_csearch --molecules /home/researcher/project/boiling_points.csv -- --program rdkit
LUCI 0.3.9 - AQME CSEARCH (environment aqme)
Input: 32 molecules from boiling_points.csv (columns code_name, smiles)
o  Starting CSEARCH with RDKit
   ethane: 1 conformer
   propane: 1 conformer
   butane: 3 conformers
   isobutane: 1 conformer
   pentane: 7 conformers
   ...
   dichloromethane: 1 conformer
o  CSEARCH finished: 32 molecules, 0 errors (41 s)
Results: /home/researcher/project/LUCI_STRUCT/AQME-CSEARCH
LUCI_data.dat written: command, inputs, options, versions and citations.
Finished (exit code 0)
"""

WORKFLOW_LOG = """[1/3] AQME CSEARCH -> /home/researcher/project/LUCI_STRUCT/AQME-CSEARCH  ... done
[2/3] Morfeus -> /home/researcher/project/LUCI_FEAT/Morfeus  ... done
      32 molecules merged with boiling_points.csv (Boltzmann-weighted)
[3/3] ROBERT -> /home/researcher/project/LUCI_PRED/ROBERT  ... done
LUCI_workflows.dat written: route, command line, steps and citations.
Workflow finished (exit code 0)
"""

ASK_ANSWER = (
    "Use **DBSTEP** in LUCI-FEAT: it computes Sterimol parameters (L, B1, B5) and buried volume from "
    "3D structures.\n\n1. Give it the folder with your ligands (XYZ, SDF or QM outputs).\n"
    "2. Turn on **Sterimol** and write the two atoms that define the axis (for a phosphine, the metal "
    "or a dummy atom and P).\n3. Press Run: one row per ligand in dbstep_descriptors.csv.")

CONTROL_ANSWER = ("Done: DBSTEP is open with **ligands** as input and Sterimol on. Write the axis atoms "
                  "(Atom 1 and Atom 2) and tell me when to press Run.")


# ---------------------------------------------------------------------------- files
def save_png(pixmap: QPixmap, path: Path):
    """PNG, made smaller with Pillow (256 colours) when it is installed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = pixmap.toImage()
    if image.width() != FRAME_WIDTH:
        image = image.scaled(FRAME_WIDTH, FRAME_HEIGHT, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    buffer = QBuffer()
    buffer.open(QBuffer.ReadWrite)
    image.save(buffer, "PNG")
    data = bytes(buffer.data())
    try:
        from PIL import Image
        picture = Image.open(io.BytesIO(data)).convert("RGB")
        picture = picture.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        out = io.BytesIO()
        picture.save(out, "PNG", optimize=True)
        data = out.getvalue()
    except ImportError:
        pass
    path.write_bytes(data)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    theme.load_fonts()
    PROJECT.mkdir(parents=True, exist_ok=True)
    (PROJECT / "ligands").mkdir(exist_ok=True)
    shutil.copy(ROOT / "tests" / "programs" / "inputs" / "boiling_points.csv", MOLECULES)
    for env in ("aqme", "morfeus", "robert", "dbstep"):
        try:
            fake_install(env)
        except Exception as error:  # a renamed environment should not stop the pictures
            print(f"warning: {env}: {error}")
    expected = {t.frame_key(step) for t in TUTORIALS for step in t.steps}
    rects: dict[str, list[int]] = {}
    for mode in ("dark", "light"):
        shooter = Shooter(app, mode)
        for scene in (programs, workflows, assistant):
            scene(shooter)
        missing = expected - set(shooter.frames)
        if missing:
            print(f"warning: no screenshot for {sorted(missing)}")
        for key, pixmap in shooter.frames.items():
            save_png(pixmap, ASSETS / mode / f"{key}.png")
        rects.update(shooter.rects)  # same layout in both themes
    (ASSETS / "frames.json").write_text(json.dumps(dict(sorted(rects.items())), indent=1) + "\n")
    theme.set_mode("dark")
    print(f"{len(expected)} steps, written to {ASSETS}")
    shutil.rmtree(SANDBOX, ignore_errors=True)
    if _MADE_HOME:
        shutil.rmtree(HOME, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
