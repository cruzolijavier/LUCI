"""Help > Tutorials: short guided "videos" of LUCI, made of real screenshots.

Three tutorials: running one program, building a workflow and talking to the
assistant. Each step is a screenshot of the real window with the part that
matters outlined, a title and two or three sentences. The player moves on by
itself (Play) or step by step, and "Read as manual" shows every step on one
page, to read at your own pace.

The screenshots ship in ``gui/assets/tutorials/<dark|light>/<tutorial>-<step>.png``
with the outlines in ``gui/assets/tutorials/frames.json``. They are taken from
the real window, so after changing a screen (or a text below) redraw them with

    QT_QPA_PLATFORM=offscreen python tools/tutorial_frames.py

If a screenshot is missing the player shows the text alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QVBoxLayout, QWidget,
)

from . import theme

FRAME_WIDTH, FRAME_HEIGHT = 1280, 800     # size of the window in the screenshots (logical pixels)


@dataclass(frozen=True)
class TutorialStep:
    key: str
    title: str
    text: str


@dataclass(frozen=True)
class Tutorial:
    key: str
    title: str
    summary: str
    steps: tuple[TutorialStep, ...]

    def frame_key(self, step: TutorialStep) -> str:
        return f"{self.key}-{step.key}"


TUTORIALS = (
    Tutorial("programs", "Run a program", "Pick a layer, open a program, give it your input and run it.", (
        TutorialStep("home", "Choose a layer",
                     "LUCI groups its programs in six layers, named after what you get back: 3D structures, "
                     "energies, transition states, descriptors, models and the next experiments. Click a layer "
                     "card to open it, or a program name inside a card to go straight to that program."),
        TutorialStep("search", "Or search a program by name",
                     "Type part of a name (for example CSEARCH) in the search box of the home page. Enter opens "
                     "the first match."),
        TutorialStep("filter", "Tell LUCI what you have",
                     "The chips at the top say what data you have: SMILES, 3D structures, QM outputs, reactions "
                     "or tables. Programs that need something else are hidden; Clear shows them all again."),
        TutorialStep("card", "Install once, then open",
                     "Each card shows what the program does, the inputs it takes and its state. Install creates "
                     "the program's own environment the first time (a few minutes, only once); then Open shows "
                     "its page."),
        TutorialStep("input", "Give it your input",
                     "Choose the input type and drop your file on the box (or Browse). The output folder is "
                     "automatic: results go next to your input, in LUCI_<LAYER>/<Program>. Write another folder "
                     "to change it."),
        TutorialStep("options", "Set the options",
                     "Options are grouped in sections that fold. The round ? next to a field explains it. "
                     "Everything has a sensible default, so you only change what you need; the Advanced "
                     "section at the bottom has every other flag of the program."),
        TutorialStep("run", "Run",
                     "Run is enabled when the required inputs are there; if something is missing LUCI tells you "
                     "what. Stop ends the run at any time."),
        TutorialStep("console", "Follow it and find the results",
                     "The console shows the program's output while it runs. When it finishes, the results are in "
                     "the output folder, with LUCI_data.dat: the command, the inputs, the options, the versions "
                     "and the citations of the programs used."),
    )),
    Tutorial("workflows", "Build a workflow", "Chain programs from the data you have to the result you want.", (
        TutorialStep("start", "Open Workflows",
                     "A workflow chains several programs: the output of one is the input of the next. Open it "
                     "with Build a workflow on the home page, or with Workflows at the bottom of the sidebar."),
        TutorialStep("goals", "What you have, what you want",
                     "Pick what you have (one or more) and what you want: 3D structures, energies, descriptors, "
                     "a model... LUCI finds every chain of programs that gets there."),
        TutorialStep("diagram", "Every possible route",
                     "The diagram shows all the programs that fit, one column per step, with a dot for their "
                     "state (green installed, grey not installed). Click a program to choose a route through it."),
        TutorialStep("routes", "Pick a route",
                     "The routes are listed below the diagram, the shortest first. The one you pick is drawn in "
                     "orange."),
        TutorialStep("first", "Give the first step its input",
                     "Each step has the same form as the program's own page. Only the first step takes your "
                     "file: the next steps take the previous step's results by themselves."),
        TutorialStep("last", "Set each step",
                     "Change the options you need in each step. For a model, ROBERT reads the columns of your "
                     "first CSV, so you choose the property to predict from a list."),
        TutorialStep("command", "One command line, then Run",
                     "The whole workflow is one command line: luci workflow ... --step ... --step .... Copy it to "
                     "run the same workflow in a terminal or on a cluster, or press Run here."),
        TutorialStep("results", "Results and LUCI_workflows.dat",
                     "Each step writes into its layer folder, as when you run it alone. LUCI_workflows.dat keeps "
                     "the route, the full command line, every step with its folder and result, and the citations "
                     "of all the programs used."),
    )),
    Tutorial("assistant", "Use the assistant", "Ask questions, check your inputs and let it fill LUCI for you.", (
        TutorialStep("robot", "The robot",
                     "The assistant lives at the bottom right of the window. Grey means it has no API key yet; "
                     "the ? next to it shows what every button does."),
        TutorialStep("keys", "Add your API key",
                     "In Tools > Settings, paste your own API key for OpenAI, Claude, Gemini or Groq (Groq has a "
                     "free tier). One is enough. The key stays on your computer, and the robot turns on by itself."),
        TutorialStep("chat", "Open the chat and choose the model",
                     "Click the robot to open the chat. Choose the model you want to talk to in Model: every "
                     "model of the providers whose key you added is there."),
        TutorialStep("ask", "Ask anything about LUCI",
                     "Ask which program to use, what an option means or why a run failed. The assistant knows "
                     "every program in LUCI and sees the screen you are on."),
        TutorialStep("control", "CONTROL: let it drive LUCI",
                     "With CONTROL on, the assistant can open programs, fill the input and the options, and save "
                     "or load workflows for you. It presses Run only when you ask. Off, it only explains."),
        TutorialStep("buttons", "Web search, dictation, new chat",
                     "At the top of the chat, the globe searches the web when a question needs it (OpenAI "
                     "models) and cites the sources, and the round arrow starts a new conversation. The "
                     "microphone next to the text box dictates your question."),
    )),
)

TUTORIAL_BY_KEY = {tutorial.key: tutorial for tutorial in TUTORIALS}


# ---------------------------------------------------------------------------- frames
def frame_path(mode: str, frame_key: str):
    return theme._gui_file(f"assets/tutorials/{'light' if mode == 'light' else 'dark'}/{frame_key}.png")


@lru_cache(maxsize=1)
def highlights() -> dict:
    """{frame key: [x, y, w, h]} of the outlined part, in FRAME_WIDTH x FRAME_HEIGHT pixels."""
    try:
        return json.loads(theme._gui_file("assets/tutorials/frames.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def frame_pixmap(frame_key: str, mode: str | None = None) -> QPixmap:
    path = frame_path(mode or theme.mode(), frame_key)
    return QPixmap(str(path)) if path.is_file() else QPixmap()


def step_duration(step: TutorialStep) -> int:
    """Milliseconds a step stays on screen while playing: time to read its text."""
    return 3500 + 55 * len(step.text)


# ---------------------------------------------------------------------------- player
class FrameView(QWidget):
    """A screenshot fitted to the widget, the outside of the outlined part dimmed.

    Changing step cross-fades the pictures and slides the outline from the old part
    to the new one (no glow: an outline, as in the rest of LUCI)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pixmap = QPixmap()
        self._previous = QPixmap()
        self._rect: QRectF | None = None
        self._from: QRectF | None = None
        self._to: QRectF | None = None
        self._t = 1.0
        self._message = ""
        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setDuration(650)
        self._animation.setEasingCurve(QEasingCurve.InOutCubic)
        self._animation.valueChanged.connect(self._tick)

    def show_frame(self, pixmap: QPixmap, rect: list | None, message: str = "", animate: bool = True):
        self._previous = self._pixmap
        self._pixmap = pixmap
        self._message = message
        self._from = self._current_rect()
        self._to = QRectF(*rect) if rect else None
        self._animation.stop()
        if animate and not self._previous.isNull() and not pixmap.isNull():
            self._t = 0.0
            self._animation.start()
        else:
            self._t = 1.0
            self._previous = QPixmap()
        self.update()

    def _current_rect(self) -> QRectF | None:
        if self._to is None or self._from is None or self._t >= 1.0:
            return self._to
        return _mix(self._from, self._to, self._t)

    def _tick(self, value):
        self._t = float(value)
        if self._t >= 1.0:
            self._previous = QPixmap()
        self.update()

    def _target(self) -> QRectF:
        """Where the picture is drawn: the widget, keeping the screenshot's proportions."""
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        scale = min(area.width() / FRAME_WIDTH, area.height() / FRAME_HEIGHT)
        w, h = FRAME_WIDTH * scale, FRAME_HEIGHT * scale
        return QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        target = self._target()
        frame = QPainterPath()
        frame.addRoundedRect(target, 10, 10)
        p.setClipPath(frame)
        p.fillRect(target, QColor(theme.PANEL))
        if self._pixmap.isNull():
            p.setPen(QColor(theme.CREAM_3))
            p.drawText(target, Qt.AlignCenter | Qt.TextWordWrap,
                       self._message or "Screenshot not available")
        else:
            if not self._previous.isNull():
                p.setOpacity(1.0 - self._t)
                p.drawPixmap(target, self._previous, QRectF(self._previous.rect()))
                p.setOpacity(self._t)
            p.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))
            p.setOpacity(1.0)
            rect = self._current_rect()
            if rect is not None:
                scale = target.width() / FRAME_WIDTH
                spot = QRectF(target.x() + rect.x() * scale, target.y() + rect.y() * scale,
                              rect.width() * scale, rect.height() * scale)
                outside = QPainterPath()
                outside.addRect(target)
                hole = QPainterPath()
                hole.addRoundedRect(spot, 8, 8)
                dim = QColor(0, 0, 0, 120 if theme.mode() == "dark" else 90)
                p.fillPath(outside.subtracted(hole), dim)
                pen = QPen(QColor(theme.ORANGE), 2.5)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(spot, 8, 8)
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.LINE_2), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(target, 10, 10)
        p.end()


def _mix(a: QRectF, b: QRectF, t: float) -> QRectF:
    return QRectF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t,
                  a.width() + (b.width() - a.width()) * t, a.height() + (b.height() - a.height()) * t)


class StepBar(QWidget):
    """One segment per step: done, current (filling while playing) and to come. Click to jump."""

    jump = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.count, self.current, self.progress = 0, 0, 0.0
        self.setFixedHeight(16)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_state(self, count: int, current: int, progress: float = 0.0):
        self.count, self.current, self.progress = count, current, progress
        self.update()

    def _segments(self):
        gap = 6
        width = (self.width() - gap * (self.count - 1)) / max(1, self.count)
        y = (self.height() - 4) / 2
        return [QRectF(i * (width + gap), y, width, 4) for i in range(self.count)]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for index, rect in enumerate(self._segments()):
            p.setBrush(QColor(theme.LINE_2))
            p.drawRoundedRect(rect, 2, 2)
            done = 1.0 if index < self.current else (self.progress if index == self.current else 0.0)
            if index == self.current:
                done = max(done, 0.04)
            if done > 0:
                p.setBrush(QColor(theme.ORANGE))
                p.drawRoundedRect(QRectF(rect.x(), rect.y(), rect.width() * done, rect.height()), 2, 2)
        p.end()

    def mouseReleaseEvent(self, event):
        for index, rect in enumerate(self._segments()):
            if rect.adjusted(-3, -8, 3, 8).contains(event.position()):
                self.jump.emit(index)
                return


class TutorialCard(QFrame):
    clicked = Signal(str)

    def __init__(self, tutorial: Tutorial, number: int, parent=None):
        super().__init__(parent)
        self.key = tutorial.key
        self.setObjectName("tutorialCard")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(3)
        seconds = sum(step_duration(step) for step in tutorial.steps) // 1000
        top = QLabel(f"{number}  ·  {len(tutorial.steps)} steps  ·  {max(1, round(seconds / 60))} min")
        top.setObjectName("tutorialStep")
        title = QLabel(tutorial.title)
        title.setObjectName("cardTitle")
        summary = QLabel(tutorial.summary)
        summary.setObjectName("cardBody")
        summary.setWordWrap(True)
        self.summary = summary
        for widget in (top, title, summary):
            layout.addWidget(widget)
        layout.addStretch(1)
        self.setToolTip(tutorial.summary)

    def set_selected(self, selected: bool):
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event):
        self.clicked.emit(self.key)


class TutorialsDialog(QDialog):
    """Help > Tutorials."""

    TICK = 50   # ms between two updates of the progress bar while playing

    def __init__(self, parent=None, tutorial: str = "programs"):
        super().__init__(parent)
        self.setWindowTitle("LUCI tutorials")
        self.setStyleSheet(theme.style())
        # As big as the screen allows (the screenshots are the point), up to their real size.
        screen = (parent.screen() if parent is not None else None) or QApplication.primaryScreen()
        room = screen.availableGeometry() if screen is not None else None
        width = min(1360, int(room.width() * 0.9)) if room else 1200
        height = min(1000, int(room.height() * 0.9)) if room else 880
        self.resize(max(900, width), max(680, height))
        self.tutorial = TUTORIALS[0]
        self.index = 0
        self.elapsed = 0
        self.playing = False
        self.timer = QTimer(self)
        self.timer.setInterval(self.TICK)
        self.timer.timeout.connect(self._tick)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 20, 26, 20)
        root.setSpacing(12)
        title = QLabel("Tutorials")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Guided tours with the real screens: press Play and watch, go step by step, or read "
                          "them as a manual.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.cards: dict[str, TutorialCard] = {}
        for number, item in enumerate(TUTORIALS, 1):
            card = TutorialCard(item, number)
            card.clicked.connect(self.choose)
            cards.addWidget(card, 1)
            self.cards[item.key] = card
        root.addLayout(cards)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        # Player: picture, caption, controls.
        player = QWidget()
        player.setObjectName("formPanel")
        player_layout = QVBoxLayout(player)
        player_layout.setContentsMargins(0, 0, 0, 0)
        player_layout.setSpacing(10)
        self.view = FrameView()
        player_layout.addWidget(self.view, 1)
        self.step_label = QLabel()
        self.step_label.setObjectName("tutorialStep")
        self.step_title = QLabel()
        self.step_title.setObjectName("cardTitle")
        self.step_text = QLabel()
        self.step_text.setObjectName("pageCaption")
        self.step_text.setWordWrap(True)
        self.step_text.setMinimumHeight(54)
        self.step_text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        for widget in (self.step_label, self.step_title, self.step_text):
            player_layout.addWidget(widget)
        self.pages.addWidget(player)

        # Manual: every step on one page.
        self.manual = QScrollArea()
        self.manual.setWidgetResizable(True)
        self.manual.setFrameShape(QFrame.NoFrame)
        self.pages.addWidget(self.manual)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.prev_button = self._button("←  Previous", "secondaryButton", self.previous)
        self.play_button = self._button("Play", "primaryButton", self.toggle_play)
        self.play_button.setMinimumWidth(92)
        self.next_button = self._button("Next  →", "secondaryButton", self.next)
        self.bar = StepBar()
        self.bar.jump.connect(lambda index: self.go(index, keep_playing=True))
        self.manual_button = self._button("Read as manual", "secondaryButton", self.toggle_manual)
        self.manual_button.setCheckable(True)
        close = self._button("Close", "secondaryButton", self.accept)
        self.player_controls = QWidget()
        self.player_controls.setObjectName("formPanel")
        player_row = QHBoxLayout(self.player_controls)
        player_row.setContentsMargins(0, 0, 0, 0)
        player_row.setSpacing(8)
        for widget in (self.prev_button, self.play_button, self.next_button):
            player_row.addWidget(widget)
        player_row.addSpacing(8)
        player_row.addWidget(self.bar, 1)
        player_row.addSpacing(8)
        controls.addWidget(self.player_controls, 100)
        controls.addStretch(1)   # keeps the buttons on the right while the manual is shown
        controls.addWidget(self.manual_button)
        controls.addWidget(close)
        root.addLayout(controls)
        self.choose(tutorial if tutorial in TUTORIAL_BY_KEY else TUTORIALS[0].key)

    def _button(self, text, name, slot):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    # ----------------------------------------------------------- navigation
    def choose(self, key: str):
        self.tutorial = TUTORIAL_BY_KEY[key]
        for card_key, card in self.cards.items():
            card.set_selected(card_key == key)
        self._build_manual()
        self.go(0, animate=False)

    def go(self, index: int, animate: bool = True, keep_playing: bool = False):
        steps = self.tutorial.steps
        index = max(0, min(index, len(steps) - 1))
        self.index, self.elapsed = index, 0
        step = steps[index]
        key = self.tutorial.frame_key(step)
        self.view.show_frame(frame_pixmap(key), highlights().get(key), step.title, animate)
        self.step_label.setText(f"STEP {index + 1} OF {len(steps)}")
        self.step_title.setText(step.title)
        self.step_text.setText(step.text)
        self.prev_button.setEnabled(index > 0)
        self.next_button.setEnabled(index < len(steps) - 1)
        if not keep_playing:
            self.set_playing(False)
        self._paint_bar()

    def next(self):
        self.go(self.index + 1, keep_playing=self.playing)

    def previous(self):
        self.go(self.index - 1, keep_playing=self.playing)

    def toggle_play(self):
        if not self.playing and self.index == len(self.tutorial.steps) - 1 and self.elapsed == 0:
            self.go(0)  # Play at the end starts again
        self.set_playing(not self.playing)

    def set_playing(self, playing: bool):
        self.playing = playing
        self.play_button.setText("Pause" if playing else "Play")
        if playing:
            if self.manual_button.isChecked():
                self.manual_button.setChecked(False)
                self.toggle_manual()
            self.timer.start()
        else:
            self.timer.stop()

    def _tick(self):
        self.elapsed += self.TICK
        if self.elapsed >= step_duration(self.tutorial.steps[self.index]):
            if self.index < len(self.tutorial.steps) - 1:
                self.go(self.index + 1, keep_playing=True)
            else:
                self.set_playing(False)
                self.elapsed = 0
        self._paint_bar()

    def _paint_bar(self):
        duration = step_duration(self.tutorial.steps[self.index])
        self.bar.set_state(len(self.tutorial.steps), self.index, min(1.0, self.elapsed / duration))

    # --------------------------------------------------------------- manual
    def toggle_manual(self):
        manual = self.manual_button.isChecked()
        if manual:
            self.set_playing(False)
        self.pages.setCurrentIndex(1 if manual else 0)
        self.player_controls.setVisible(not manual)

    def _build_manual(self):
        holder = QWidget()
        holder.setObjectName("formPanel")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 12, 0)
        layout.setSpacing(18)
        heading = QLabel(self.tutorial.title)
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        for number, step in enumerate(self.tutorial.steps, 1):
            row = QHBoxLayout()
            row.setSpacing(18)
            view = FrameView()
            view.setMinimumSize(384, 240)
            view.setMaximumSize(384, 240)
            key = self.tutorial.frame_key(step)
            view.show_frame(frame_pixmap(key), highlights().get(key), step.title, animate=False)
            row.addWidget(view, 0, Qt.AlignTop)
            texts = QVBoxLayout()
            texts.setSpacing(4)
            label = QLabel(f"STEP {number}")
            label.setObjectName("tutorialStep")
            title = QLabel(step.title)
            title.setObjectName("cardTitle")
            text = QLabel(step.text)
            text.setObjectName("pageCaption")
            text.setWordWrap(True)
            for widget in (label, title, text):
                texts.addWidget(widget)
            texts.addStretch(1)
            row.addLayout(texts, 1)
            layout.addLayout(row)
        layout.addStretch(1)
        self.manual.setWidget(holder)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # On a short screen the picture needs the room more than the summaries of the cards.
        for card in self.cards.values():
            if card.summary.isVisibleTo(card) != (self.height() >= 860):
                card.summary.setVisible(self.height() >= 860)
                card.setMaximumHeight(16777215 if self.height() >= 860 else card.minimumSizeHint().height())

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Right:
            self.next()
        elif event.key() == Qt.Key_Left:
            self.previous()
        elif event.key() == Qt.Key_Space:
            self.toggle_play()
        else:
            super().keyPressEvent(event)
