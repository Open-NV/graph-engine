"""Qt Widgets only: no web view, QML, HTTP listener, or live connections."""

import copy
import json
import math
from pathlib import Path

import yaml
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..validation import parse_document
from .sample_data import (
    EDGES,
    NODES,
    PROFILES,
    RECORDS,
    VIEWS,
    neighborhood,
    query_preview,
    run_fixture_checks,
)

COLORS = {
    "Applications": "#7c6cad",
    "Physical": "#287c75",
    "Addressing": "#487cad",
    "Load balancing": "#b7823c",
}
STYLE = """
QWidget { color: #22313d; font-size: 13px; }
QMainWindow, QWidget#shell { background: #f5f7f8; }
QFrame#sidebar { background: #eef2f4; border-right: 1px solid #dce3e7; }
QFrame#header { background: white; border-bottom: 1px solid #dce3e7; }
QFrame#panel { background: white; border: 1px solid #dce3e7; border-radius: 8px; }
QLabel#muted { color: #687784; font-size: 12px; }
QLabel#title { font-size: 23px; font-weight: 600; color: #172d3a; }
QLabel#eyebrow { color: #667883; font-size: 11px; font-weight: 600; }
QLabel#badge { background: #e8f4ef; color: #21674e; padding: 5px 9px; border-radius: 4px; font-size: 11px; }
QLabel#sample { color: #536a7b; background: #eaf0f5; padding: 8px 12px; border-radius: 5px; }
QPushButton { background: white; border: 1px solid #ced8dd; border-radius: 5px; padding: 7px 12px; }
QPushButton:hover { background: #edf4f4; border-color: #9eb5b9; }
QPushButton:pressed { background: #dcebea; }
QPushButton:disabled { color: #92a0a8; background: #f4f6f7; }
QPushButton#primary { background: #256c64; color: white; border-color: #256c64; font-weight: 600; }
QPushButton#primary:hover { background: #1d5d56; }
QPushButton#nav { text-align: left; background: transparent; border: none; padding: 12px 14px; font-size: 14px; }
QPushButton#nav:checked { background: #dcece8; color: #185d52; font-weight: 600; border-left: 3px solid #2d7b6c; border-radius: 4px; }
QLineEdit, QComboBox, QSpinBox { background: white; border: 1px solid #ced8dd; border-radius: 5px; padding: 6px 8px; min-height: 20px; selection-background-color: #bdddd5; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #428d82; }
QComboBox { padding-right: 22px; }
QComboBox::drop-down { border: none; width: 20px; }
QPlainTextEdit { background: #fafcfd; border: 1px solid #dce3e7; border-radius: 5px; padding: 8px; selection-background-color: #bdddd5; }
QTabWidget::pane { border: 1px solid #dce3e7; background: white; border-radius: 5px; }
QTabBar::tab { background: transparent; padding: 9px 15px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #216c60; border-bottom: 2px solid #2d7b6c; }
QSplitter::handle { background: transparent; width: 10px; }
QStatusBar { background: #edf2f4; color: #627783; border-top: 1px solid #dce3e7; }
QToolTip { color: #203640; background: #f8fafb; border: 1px solid #cbd5db; padding: 5px; }
"""


def label(text, name=None):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        w.setObjectName(name)
    return w


def button(text, callback=None, primary=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    if callback:
        b.clicked.connect(callback)
    return b


def panel():
    p = QFrame()
    p.setObjectName("panel")
    return p


class NativeRows(QScrollArea):
    """Small accessible grids made from ordinary controls, with stable cell widgets."""

    itemSelectionChanged = Signal()

    def __init__(self, headers, rows):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self.grid = QGridLayout(content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setVerticalSpacing(2)
        self.setWidget(content)
        self.headers, self.cells, self.selected = [], [], -1
        for col, title in enumerate(headers):
            item = label(title, "eyebrow")
            item.setStyleSheet("background:#f3f6f7; padding:8px; color:#617581")
            self.grid.addWidget(item, 0, col)
            self.grid.setColumnStretch(col, 2 if col == 1 and len(headers) == 3 else 1)
            self.headers.append(item)
        self.set_rows(rows)

    def setHorizontalHeaderLabels(self, headers):
        for widget, title in zip(self.headers, headers):
            widget.setText(title)

    def set_rows(self, rows):
        while len(self.cells) < len(rows):
            r = len(self.cells)
            cells = []
            for c in range(len(self.headers)):
                item = button("") if c == 0 else label("")
                if c == 0:
                    item.clicked.connect(lambda checked=False, row=r: self.selectRow(row))
                    item.setStyleSheet(
                        "text-align:left; border:none; padding:8px; background:transparent"
                    )
                else:
                    item.setWordWrap(True)
                    item.setStyleSheet("padding:7px; background:white")
                self.grid.addWidget(item, r + 1, c)
                cells.append(item)
            self.cells.append(cells)
        for r, cells in enumerate(self.cells):
            for c, item in enumerate(cells):
                item.setVisible(r < len(rows))
                if r < len(rows):
                    item.setText(str(rows[r][c]))
        self.grid.setRowStretch(len(self.cells) + 1, 1)
        self.selected = -1

    def item(self, row, column):
        return self.cells[row][column]

    def currentRow(self):
        return self.selected

    def selectRow(self, row):
        self.selected = row
        for r, cells in enumerate(self.cells):
            cells[0].setStyleSheet(
                "text-align:left; border:none; padding:8px; background:"
                + ("#e4f0ed" if row == r else "transparent")
            )
        self.itemSelectionChanged.emit()


def table(headers, rows=()):
    return NativeRows(headers, rows)


def fill_table(t, rows):
    t.set_rows(rows)


def code_editor(text="", readonly=True):
    w = QPlainTextEdit(text)
    w.setReadOnly(readonly)
    w.setFont(QFont("Menlo", 11))
    return w


class NodeItem(QGraphicsObject):
    selected_node = Signal(str)

    def __init__(self, key, title, subtitle, color, selected=False):
        super().__init__()
        self.key, self.title, self.subtitle = key, title, subtitle
        self.color, self.selected = color, selected
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{title}\nSelect to inspect identity, properties, and relationships")

    def boundingRect(self):
        return QRectF(-2, -2, 194, 80)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(
            QPen(QColor(self.color if self.selected else "#d6e1e6"), 2 if self.selected else 1)
        )
        painter.setBrush(QColor("#edf7f3" if self.selected else "#ffffff"))
        painter.drawRoundedRect(QRectF(0, 0, 190, 76), 8, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.color))
        painter.drawRoundedRect(QRectF(12, 13, 6, 6), 3, 3)
        painter.setPen(QColor("#233b48"))
        painter.setFont(QFont("Helvetica Neue", 12, QFont.Weight.DemiBold))
        painter.drawText(QRectF(26, 5, 155, 30), Qt.AlignmentFlag.AlignVCenter, self.title)
        painter.setFont(QFont("Helvetica Neue", 10))
        painter.setPen(QColor("#6b7d89"))
        painter.drawText(QRectF(13, 37, 165, 26), Qt.AlignmentFlag.AlignVCenter, self.subtitle)

    def mousePressEvent(self, event):
        self.selected_node.emit(self.key)
        event.accept()


class GraphView(QGraphicsView):
    selected_node = Signal(str)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#f8fafb"))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setMinimumHeight(310)
        self.setAccessibleName(
            "Graph visualization. Use the type selector for keyboard navigation."
        )
        self.items_by_key = {}

    def draw_graph(self, keys, nodes, edges, selected=None, records=False):
        scene = self.scene()
        scene.clear()
        self.items_by_key = {}
        if not keys:
            text = scene.addText("No matching sample records. Try CSI-1042 or srv-app-01.")
            text.setDefaultTextColor(QColor("#70818b"))
            self.fit_graph()
            return
        if keys == VIEWS["Application path"] or set(keys) <= set(VIEWS["Application path"]):
            pos = {
                "application": (0, 0),
                "deployment": (245, 0),
                "server": (490, 0),
                "interface": (490, 195),
                "mac": (245, 195),
                "ip": (0, 195),
            }
        elif set(keys) <= set(VIEWS["Load balancing"]):
            pos = {
                "virtual_service": (0, 0),
                "pool": (245, 0),
                "pool_member": (490, 0),
                "endpoint": (490, 195),
                "server": (245, 195),
                "ip": (0, 195),
            }
        else:
            pos = {k: ((i % 3) * 245, (i // 3) * 190) for i, k in enumerate(keys)}
        for i, key in enumerate(keys):
            pos.setdefault(key, ((i % 3) * 245, (i // 3) * 190))
        for a, b, kind in edges:
            if a not in keys or b not in keys:
                continue
            x1, y1 = pos[a]
            x2, y2 = pos[b]
            path = QPainterPath()
            if abs(y1 - y2) < 5 and abs(x1 - x2) > 300:
                start, end = QPointF(x1 + 95, y1 + 76), QPointF(x2 + 95, y2 + 76)
                path.moveTo(start)
                path.cubicTo(QPointF(start.x(), y1 + 185), QPointF(end.x(), y2 + 185), end)
            elif abs(x1 - x2) > abs(y1 - y2):
                start = QPointF(x1 + (190 if x2 > x1 else 0), y1 + 38)
                end = QPointF(x2 + (0 if x2 > x1 else 190), y2 + 38)
                path.moveTo(start)
                path.cubicTo(
                    QPointF((start.x() + end.x()) / 2, start.y()),
                    QPointF((start.x() + end.x()) / 2, end.y()),
                    end,
                )
            else:
                start = QPointF(x1 + 95, y1 + (76 if y2 > y1 else 0))
                end = QPointF(x2 + 95, y2 + (0 if y2 > y1 else 76))
                path.moveTo(start)
                path.cubicTo(
                    QPointF(start.x(), (start.y() + end.y()) / 2),
                    QPointF(end.x(), (start.y() + end.y()) / 2),
                    end,
                )
            edge = QGraphicsPathItem(path)
            edge.setPen(QPen(QColor("#a8bac4"), 1.5))
            scene.addItem(edge)
            before = path.pointAtPercent(0.97)
            angle = math.atan2(end.y() - before.y(), end.x() - before.x())
            arrow = QPolygonF(
                [
                    end,
                    end - QPointF(9 * math.cos(angle - 0.4), 9 * math.sin(angle - 0.4)),
                    end - QPointF(9 * math.cos(angle + 0.4), 9 * math.sin(angle + 0.4)),
                ]
            )
            scene.addPolygon(arrow, QPen(QColor("#a8bac4")), QColor("#a8bac4"))
            mid = path.pointAtPercent(0.5)
            caption = scene.addSimpleText(kind, QFont("Helvetica Neue", 8))
            caption.setBrush(QColor("#667e8d"))
            caption.setPos(mid.x() - caption.boundingRect().width() / 2, mid.y() - 20)
        for key in keys:
            node = nodes[key]
            title = (
                str(
                    RECORDS.get(key, {}).get(
                        "name", RECORDS.get(key, {}).get("address", node["label"])
                    )
                )
                if records
                else node["label"]
            )
            subtitle = node["label"] if records else node["domain"]
            item = NodeItem(
                key, title, subtitle, COLORS.get(node["domain"], "#287c75"), key == selected
            )
            item.setPos(*pos[key])
            item.selected_node.connect(self.select_node)
            scene.addItem(item)
            self.items_by_key[key] = item
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-30, -35, 30, 35))
        self.fit_graph()

    def select_node(self, key):
        for k, item in self.items_by_key.items():
            item.selected = key == k
            item.update()
        self.selected_node.emit(key)

    def fit_graph(self):
        self.resetTransform()
        self.fitInView(
            self.scene().itemsBoundingRect().adjusted(-30, -35, 30, 35),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        if self.transform().m11() > 1.1:
            self.resetTransform()
            self.scale(1.1, 1.1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_graph()

    def wheelEvent(self, event):
        if event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        ):
            factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            if 0.25 < self.transform().m11() * factor < 2.5:
                self.scale(factor, factor)
            event.accept()
        else:
            super().wheelEvent(event)


class Inspector(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        self.setMinimumWidth(270)
        self.setMaximumWidth(390)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        self.eyebrow = label("MODEL DEFINITION", "eyebrow")
        self.title = label("Server")
        self.title.setStyleSheet("font-size:19px; font-weight:600")
        self.description = label("")
        self.description.setWordWrap(True)
        self.identity = label("")
        self.identity.setWordWrap(True)
        self.identity.setStyleSheet(
            "color:#356f65; padding:8px; background:#eff7f3; border-radius:5px"
        )
        self.props = table(["Property", "Type"])
        self.props.setMaximumHeight(165)
        self.relations = label("")
        self.relations.setWordWrap(True)
        self.relations.setStyleSheet("font-size:12px; color:#526b7a")
        self.source = label("")
        self.source.setWordWrap(True)
        for item in [self.eyebrow, self.title, self.description]:
            layout.addWidget(item)
        layout.addSpacing(12)
        layout.addWidget(label("IDENTITY", "eyebrow"))
        layout.addWidget(self.identity)
        layout.addSpacing(12)
        layout.addWidget(label("PROPERTIES", "eyebrow"))
        layout.addWidget(self.props)
        layout.addSpacing(12)
        layout.addWidget(label("RELATIONSHIPS", "eyebrow"))
        layout.addWidget(self.relations)
        layout.addStretch()
        layout.addWidget(label("SOURCE MAPPING", "eyebrow"))
        layout.addWidget(self.source)

    def show_node(self, key, nodes, edges, record=False):
        n = nodes[key]
        self.eyebrow.setText("SYNTHETIC RECORD" if record else "MODEL DEFINITION")
        self.title.setText(n["label"])
        self.description.setText(n["description"])
        self.identity.setText(n["identity"])
        self.props.setHorizontalHeaderLabels(["Property", "Value" if record else "Type"])
        fill_table(
            self.props,
            list(RECORDS.get(key, {}).items()) if record else list(n["properties"].items()),
        )
        related = []
        for a, b, kind in edges:
            if a == key:
                related.append(f"→ {kind}\n   {nodes[b]['label']}")
            elif b == key:
                related.append(f"← {kind}\n   {nodes[a]['label']}")
        self.relations.setText("\n\n".join(related) or "No declared relationships")
        self.source.setText(
            n["source"]
            + ("\nSynthetic example; not queried" if record else "\nIllustrative mapping")
        )


class Window(QMainWindow):
    def __init__(self, target="dev"):
        super().__init__()
        self.setWindowTitle("Graph Engine — Native prototype")
        self.resize(1440, 900)
        self.setMinimumSize(1120, 760)
        self.nodes = copy.deepcopy(NODES)
        self.edges = list(EDGES)
        self.profiles = copy.deepcopy(PROFILES)
        self.target = target
        self.results = []
        self.selected_type = "server"
        self.nav_buttons = []
        self.explored = False
        central = QWidget()
        central.setObjectName("shell")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 16, 24, 16)
        brand = QVBoxLayout()
        name = label("Graph Engine")
        name.setStyleSheet("font-size:17px; font-weight:600; color:#163b45")
        brand.addWidget(name)
        brand.addWidget(label("infrastructure  /  local design workspace", "muted"))
        hl.addLayout(brand)
        hl.addStretch()
        hl.addWidget(label("TARGET", "eyebrow"))
        self.target_combo = QComboBox()
        for key, p in self.profiles.items():
            self.target_combo.addItem(p["label"], key)
        self.target_combo.setCurrentIndex(list(self.profiles).index(target))
        self.target_combo.setMinimumWidth(150)
        self.target_combo.setAccessibleName("Target environment")
        hl.addWidget(self.target_combo)
        self.read_only = label("READ ONLY", "badge")
        hl.addWidget(self.read_only)
        hl.addWidget(button("Connection…", self.connection_dialog))
        outer.addWidget(header)
        body = QHBoxLayout()
        body.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(180)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 25, 12, 18)
        sl.addWidget(label("WORKSPACE", "eyebrow"))
        sl.addSpacing(12)
        for index, title in enumerate(["Model", "Explore", "Validate"]):
            b = button(title)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.toggled.connect(
                lambda checked, index=index: self.show_page(index) if checked else None
            )
            b.setMinimumHeight(48)
            self.nav_buttons.append(b)
            sl.addWidget(b)
        sl.addStretch()
        sl.addWidget(label("LOCAL RUNTIME", "eyebrow"))
        sl.addWidget(label("Desktop UI enabled\nNo web listener", "muted"))
        sl.addSpacing(14)
        sl.addWidget(button("Save preview", self.save_preview))
        body.addWidget(sidebar)
        content = QVBoxLayout()
        content.setContentsMargins(25, 20, 25, 15)
        self.sample_banner = label(
            "INTERACTIVE PROTOTYPE   ·   Synthetic data   ·   No database connection", "sample"
        )
        content.addWidget(self.sample_banner)
        content.addSpacing(8)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        body.addLayout(content, 1)
        outer.addLayout(body, 1)
        self.build_model_page()
        self.build_explore_page()
        self.build_validate_page()
        self.target_combo.currentIndexChanged.connect(self.change_target)
        self.show_page(0)
        self.refresh_model()
        self.change_target()
        self.statusBar().showMessage(
            "Local workspace  •  Changes stay in the prototype  •  No background server"
        )
        self.statusBar().addPermanentWidget(label("UI is off by default in production", "muted"))
        QShortcut(QKeySequence("Ctrl+1"), self, lambda: self.show_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, lambda: self.show_page(1))
        QShortcut(QKeySequence("Ctrl+3"), self, lambda: self.show_page(2))

    def page(self, title, subtitle):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label(title, "title"))
        layout.addWidget(label(subtitle, "muted"))
        self.pages.addWidget(page)
        return layout

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)

    def build_model_page(self):
        layout = self.page("Model", "Understand identity and relationships before loading data.")
        controls = QHBoxLayout()
        self.view_combo = QComboBox()
        self.view_combo.addItems(VIEWS)
        self.view_combo.setAccessibleName("Model view")
        controls.addWidget(self.view_combo)
        self.type_combo = QComboBox()
        self.type_combo.setMinimumWidth(175)
        self.type_combo.setAccessibleName("Selected model type")
        controls.addWidget(self.type_combo)
        controls.addStretch()
        controls.addWidget(label("View", "muted"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Diagram", "YAML sketch"])
        controls.addWidget(self.mode_combo)
        layout.addLayout(controls)
        self.model_stack = QStackedWidget()
        diagram = QWidget()
        dl = QVBoxLayout(diagram)
        dl.setContentsMargins(0, 0, 0, 0)
        split = QSplitter()
        self.graph_panel = panel()
        gp = QVBoxLayout(self.graph_panel)
        gp.setContentsMargins(14, 12, 14, 10)
        top = QHBoxLayout()
        self.model_count = label("", "muted")
        top.addWidget(self.model_count)
        top.addStretch()
        self.model_graph = GraphView()
        top.addWidget(button("−", lambda: self.model_graph.scale(0.9, 0.9)))
        top.addWidget(button("+", lambda: self.model_graph.scale(1.1, 1.1)))
        top.addWidget(button("Fit", self.model_graph.fit_graph))
        gp.addLayout(top)
        gp.addWidget(self.model_graph, 1)
        gp.addWidget(
            label("Select a type to inspect it  ·  Drag to pan  ·  Ctrl/⌘ + wheel to zoom", "muted")
        )
        split.addWidget(self.graph_panel)
        self.inspector = Inspector()
        split.addWidget(self.inspector)
        split.setSizes([760, 310])
        dl.addWidget(split)
        self.model_stack.addWidget(diagram)
        editor_page = QWidget()
        el = QVBoxLayout(editor_page)
        el.setContentsMargins(0, 0, 0, 0)
        el.addWidget(
            label(
                "Model sketch only. Check syntax and endpoints; this is not a compiled deployment package.",
                "muted",
            )
        )
        sketch = {
            "kind": "ModelSketch",
            "nodes": self.nodes,
            "relationships": [{"from": a, "to": b, "type": t} for a, b, t in self.edges],
        }
        self.yaml_edit = code_editor(yaml.safe_dump(sketch, sort_keys=False), False)
        self.yaml_edit.setAccessibleName("YAML model sketch")
        el.addWidget(self.yaml_edit, 1)
        row = QHBoxLayout()
        row.addWidget(button("Check and preview", self.check_sketch, True))
        row.addWidget(button("Save draft…", self.save_sketch))
        row.addStretch()
        self.sketch_status = label("Unsaved sketch · not used by deployments", "muted")
        row.addWidget(self.sketch_status)
        el.addLayout(row)
        self.model_stack.addWidget(editor_page)
        layout.addWidget(self.model_stack, 1)
        self.mode_combo.currentIndexChanged.connect(self.model_stack.setCurrentIndex)
        self.view_combo.currentTextChanged.connect(self.refresh_model)
        self.type_combo.currentIndexChanged.connect(self.pick_type)
        self.model_graph.selected_node.connect(self.select_type)

    def refresh_model(self):
        keys = (
            list(self.nodes)
            if self.view_combo.currentText() == "All types"
            else [k for k in VIEWS[self.view_combo.currentText()] if k in self.nodes]
        )
        if not keys:
            keys = list(self.nodes)
        if self.selected_type not in keys:
            self.selected_type = keys[0]
        self.type_combo.blockSignals(True)
        self.type_combo.clear()
        for key in keys:
            self.type_combo.addItem(self.nodes[key]["label"], key)
        self.type_combo.setCurrentIndex(keys.index(self.selected_type))
        self.type_combo.blockSignals(False)
        selected_edges = [e for e in self.edges if e[0] in keys and e[1] in keys]
        self.model_count.setText(
            f"{len(keys)} node types   ·   {len(selected_edges)} relationships   ·   Schema view"
        )
        self.model_graph.draw_graph(keys, self.nodes, self.edges, self.selected_type)
        self.inspector.show_node(self.selected_type, self.nodes, self.edges)

    def pick_type(self):
        key = self.type_combo.currentData()
        if key:
            self.model_graph.select_node(key)

    def select_type(self, key):
        self.selected_type = key
        self.inspector.show_node(key, self.nodes, self.edges)
        self.type_combo.blockSignals(True)
        self.type_combo.setCurrentIndex(self.type_combo.findData(key))
        self.type_combo.blockSignals(False)

    def check_sketch(self):
        try:
            data = parse_document(self.yaml_edit.toPlainText().encode("utf-8"))
            if not isinstance(data, dict) or data.get("kind") != "ModelSketch":
                raise ValueError("Expected kind: ModelSketch")
            nodes = data["nodes"]
            if not isinstance(nodes, dict) or not 1 <= len(nodes) <= 30:
                raise ValueError("The mockup supports 1–30 node types")
            for key, node in nodes.items():
                if not isinstance(key, str) or not isinstance(node, dict):
                    raise ValueError("Each node must have a string ID and a definition")
                for field in ["label", "domain", "description", "identity", "source"]:
                    if not isinstance(node.get(field), str):
                        raise ValueError(f"{key}.{field} must be text")
                if not isinstance(node.get("properties"), dict):
                    raise ValueError(f"{key}.properties must be a mapping")
            relationships = data["relationships"]
            if not isinstance(relationships, list) or len(relationships) > 120:
                raise ValueError("The mockup supports up to 120 relationships")
            edges = []
            for edge in relationships:
                if not isinstance(edge, dict) or not all(
                    isinstance(edge.get(field), str) for field in ("from", "to", "type")
                ):
                    raise ValueError("Each relationship needs text from, to, and type fields")
                if edge["from"] not in nodes or edge["to"] not in nodes:
                    raise ValueError(f"Unknown endpoint in {edge['type']}")
                edges.append((edge["from"], edge["to"], str(edge["type"])))
            self.nodes, self.edges = nodes, edges
            self.refresh_model()
            self.sketch_status.setText("Syntax and endpoints checked · preview updated")
            self.statusBar().showMessage(
                "Sketch updated locally. No model deployment or database writes."
            )
        except (yaml.YAMLError, ValueError, KeyError, TypeError) as exc:
            self.sketch_status.setText("Check failed; current diagram preserved")
            QMessageBox.warning(self, "Sketch validation", str(exc))

    def save_sketch(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save local model sketch", "model-sketch.yaml", "YAML (*.yaml)"
        )
        if path:
            Path(path).write_text(self.yaml_edit.toPlainText())
            self.statusBar().showMessage(f"Saved local sketch: {path}")

    def build_explore_page(self):
        layout = self.page(
            "Explore", "Follow a bounded neighborhood from an application, server, or address."
        )
        search = QHBoxLayout()
        self.explore_kind = QComboBox()
        self.explore_kind.setMinimumWidth(180)
        for key, title in [
            ("application", "Application"),
            ("server", "Server"),
            ("ip", "IP address"),
            ("mac", "MAC address"),
        ]:
            self.explore_kind.addItem(title, key)
        search.addWidget(self.explore_kind)
        self.search = QLineEdit("CSI-1042")
        self.search.setPlaceholderText("CSI ID, server name, IP, or MAC")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Starting record")
        search.addWidget(self.search, 1)
        search.addWidget(button("Explore sample", self.explore, True))
        layout.addLayout(search)
        params = QHBoxLayout()
        self.hops = QSpinBox()
        self.hops.setRange(1, 6)
        self.hops.setValue(3)
        self.limit = QSpinBox()
        self.limit.setRange(1, 250)
        self.limit.setValue(30)
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 30)
        self.timeout.setValue(10)
        for title, control in [
            ("Hops", self.hops),
            ("Max nodes", self.limit),
            ("Timeout (s)", self.timeout),
        ]:
            params.addWidget(label(title, "muted"))
            control.setMaximumWidth(75)
            control.setAccessibleName(title)
            params.addWidget(control)
        params.addStretch()
        self.query_button = button("Query preview", self.toggle_query)
        params.addWidget(self.query_button)
        layout.addLayout(params)
        split = QSplitter()
        center = panel()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(14, 12, 14, 12)
        self.explore_summary = label(
            "Choose a starting record. Exploration uses synthetic sample data only.", "muted"
        )
        cl.addWidget(self.explore_summary)
        self.explore_tabs = QTabWidget()
        self.explore_graph = GraphView()
        self.explore_graph.scene().addText(
            "Explore a sample neighborhood to see connected records."
        )
        self.explore_tabs.addTab(self.explore_graph, "Graph")
        self.record_table = table(["Type", "Record", "Context"])
        self.explore_tabs.addTab(self.record_table, "Records")
        cl.addWidget(self.explore_tabs, 1)
        self.query_text = code_editor()
        self.query_text.setMaximumHeight(175)
        self.query_text.hide()
        cl.addWidget(self.query_text)
        split.addWidget(center)
        self.record_inspector = Inspector()
        self.record_inspector.show_node("application", NODES, EDGES, True)
        split.addWidget(self.record_inspector)
        split.setSizes([760, 310])
        layout.addWidget(split, 1)
        self.explore_graph.selected_node.connect(
            lambda key: self.record_inspector.show_node(key, NODES, EDGES, True)
        )
        self.record_table.itemSelectionChanged.connect(self.record_selected)
        self.search.returnPressed.connect(self.explore)
        self.explore_kind.currentIndexChanged.connect(self.change_explore_kind)

    def change_explore_kind(self):
        defaults = {
            "application": "CSI-1042",
            "server": "srv-app-01",
            "ip": "10.42.8.21",
            "mac": "52:54:00:12:34:56",
        }
        self.search.setText(defaults[self.explore_kind.currentData()])

    def explore(self):
        kind, value = self.explore_kind.currentData(), self.search.text().strip()
        profile = self.profiles[self.target]
        self.query_text.setPlainText(
            query_preview(kind, value, self.hops.value(), self.limit.value(), profile["scope"])
        )
        self.query_text.appendPlainText(f"Configured transaction timeout: {self.timeout.value()} s")
        if value.lower() not in [str(v).lower() for v in RECORDS[kind].values()]:
            self.visible_records = []
            self.explore_graph.draw_graph([], NODES, EDGES)
            fill_table(self.record_table, [])
            self.explore_summary.setText("No matching sample record. No database was queried.")
            return
        keys = neighborhood(kind, self.hops.value(), self.limit.value())
        self.visible_records = keys
        self.explore_graph.draw_graph(keys, NODES, EDGES, kind, True)
        self.record_inspector.show_node(kind, NODES, EDGES, True)
        fill_table(
            self.record_table,
            [
                (
                    NODES[k]["label"],
                    RECORDS[k].get("name", RECORDS[k].get("address", "")),
                    RECORDS[k].get("namespace", "synthetic"),
                )
                for k in keys
            ],
        )
        count = sum(a in keys and b in keys for a, b, _ in EDGES)
        self.explore_summary.setText(
            f"{len(keys)} records · {count} relationships · Target: {profile['label']} · SAMPLE, NOT LIVE"
        )
        self.explored = True
        self.statusBar().showMessage(
            "Sample traversal complete. Query parameters are prepared locally; no request was sent."
        )

    def record_selected(self):
        row = self.record_table.currentRow()
        if row >= 0 and row < len(getattr(self, "visible_records", [])):
            key = self.visible_records[row]
            self.explore_graph.select_node(key)

    def toggle_query(self):
        self.query_text.setVisible(not self.query_text.isVisible())
        if not self.query_text.toPlainText():
            self.query_text.setPlainText(
                query_preview(
                    self.explore_kind.currentData(),
                    self.search.text(),
                    self.hops.value(),
                    self.limit.value(),
                    self.profiles[self.target]["scope"],
                )
            )

    def build_validate_page(self):
        layout = self.page(
            "Validate", "Replay saved inputs and compare outcomes with reviewed expectations."
        )
        toolbar = QHBoxLayout()
        toolbar.addWidget(label("core_inventory", "eyebrow"))
        toolbar.addWidget(label("LOCAL DATASETS", "badge"))
        toolbar.addStretch()
        toolbar.addWidget(button("Run local checks", self.run_checks, True))
        layout.addLayout(toolbar)
        self.validation_summary = label(
            "Three fixture checks are ready. Neo4j integration is not implemented in this mockup.",
            "sample",
        )
        layout.addWidget(self.validation_summary)
        self.test_table = table(
            ["Test case", "Expected outcome", "Status"],
            [
                ("Core inventory", "Exact graph: 3 nodes / 2 relationships", "Not run"),
                ("Repeated interface row", "Same graph; no duplicated entities", "Not run"),
                ("Missing device identity", "IDENTITY_MISSING diagnostic", "Not run"),
                ("Repeated Neo4j apply", "Business graph unchanged", "Not implemented"),
            ],
        )
        self.test_table.setMaximumHeight(205)
        layout.addWidget(self.test_table)
        self.test_detail_title = label(
            "Select a case to inspect the input and expected result", "eyebrow"
        )
        layout.addWidget(self.test_detail_title)
        tabs = QTabWidget()
        comparison = QWidget()
        comp = QHBoxLayout(comparison)
        comp.setContentsMargins(10, 10, 10, 10)
        left, right = QVBoxLayout(), QVBoxLayout()
        self.expected_text = code_editor("Reviewed expectations appear here.")
        self.actual_text = code_editor("Run local checks to produce actual results.")
        left.addWidget(label("EXPECTED", "eyebrow"))
        left.addWidget(self.expected_text)
        right.addWidget(label("ACTUAL", "eyebrow"))
        right.addWidget(self.actual_text)
        comp.addLayout(left, 1)
        comp.addLayout(right, 1)
        tabs.addTab(comparison, "Expected / actual")
        self.input_text = code_editor("Select a fixture case after running checks.")
        tabs.addTab(self.input_text, "Stored input")
        layout.addWidget(tabs, 1)
        layout.addWidget(
            label(
                "These checks evaluate the two-type core fixture only. Full model validation and Neo4j execution remain planned.",
                "muted",
            )
        )
        self.test_table.itemSelectionChanged.connect(self.show_test_result)

    def run_checks(self):
        self.results = []
        self.validation_summary.setText("Running local fixture checks · previous results cleared")
        self.test_detail_title.setText("Current validation results pending")
        self.expected_text.setPlainText("Reviewed comparisons appear after a completed check.")
        self.actual_text.setPlainText("No current validation result.")
        self.input_text.setPlainText("No current input available.")
        for index in range(3):
            self.test_table.item(index, 2).setText("Running")
            self.test_table.item(index, 2).setStyleSheet("padding:7px; color:#687784")
        try:
            self.results = run_fixture_checks()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            for index in range(3):
                self.test_table.item(index, 2).setText("Unavailable")
                self.test_table.item(index, 2).setStyleSheet("padding:7px; color:#b64141")
            self.validation_summary.setText(
                "Local fixture checks failed · results unavailable · Neo4j integration: not run"
            )
            self.test_detail_title.setText("Latest fixture check failed")
            self.statusBar().showMessage("Fixture checks failed. Resolve the error and rerun.")
            QMessageBox.warning(self, "Fixture unavailable", str(exc))
            return
        for index, result in enumerate(self.results):
            item = self.test_table.item(index, 2)
            item.setText(result["status"])
            item.setStyleSheet(
                "padding:7px; color:" + ("#216e54" if result["status"] == "Passed" else "#b64141")
            )
        passed = sum(r["status"] == "Passed" for r in self.results)
        self.validation_summary.setText(
            f"{passed} of 3 local fixture checks passed   ·   Neo4j integration: not run   ·   No expected files changed"
        )
        self.test_table.selectRow(0)
        self.show_test_result()
        self.statusBar().showMessage(
            "Local fixture checks finished. Results compared with saved expectations; no source or target connection."
        )

    def show_test_result(self):
        row = self.test_table.currentRow()
        if row == 3:
            self.test_detail_title.setText("Repeated Neo4j apply · not implemented")
            self.expected_text.setPlainText(
                "Apply the same graph twice in a disposable Neo4j instance.\nCompare business properties, entity keys, and relationship multiplicity."
            )
            self.actual_text.setPlainText(
                "Not run. This mockup does not connect to Neo4j.\nA skipped integration check must not count as passing release evidence."
            )
            self.input_text.setPlainText("Planned input: the versioned core inventory dataset.")
        elif 0 <= row < len(self.results):
            result = self.results[row]
            self.test_detail_title.setText(result["title"] + " · " + result["summary"])
            self.expected_text.setPlainText(json.dumps(result["expected"], indent=2))
            self.actual_text.setPlainText(json.dumps(result["actual"], indent=2))
            self.input_text.setPlainText(
                result["path"] + "\n\n" + json.dumps(result["input"], indent=2)
            )

    def change_target(self):
        self.target = self.target_combo.currentData()
        production = self.target == "prod"
        self.read_only.setText("PRODUCTION · READ ONLY" if production else "READ ONLY")
        self.read_only.setStyleSheet(
            "background:#fff1d8; color:#875b16; padding:5px 9px; border-radius:4px; font-size:11px"
            if production
            else ""
        )
        self.explore_graph.scene().clear()
        self.explore_graph.scene().addText(
            "Target changed. Explore the sample again; no live connection exists."
        )
        fill_table(self.record_table, [])
        self.visible_records = []
        self.query_text.clear()
        self.explore_summary.setText(
            f"Target: {self.profiles[self.target]['label']} · no connection · sample results cleared"
        )
        self.statusBar().showMessage(
            f"Local UI targeting {self.profiles[self.target]['label']}. Production runtime remains headless."
        )

    def connection_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Target connection profile")
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("Local UI · remote target", "title"))
        note = label(
            "Profiles describe the target, not where the UI runs. This prototype stores edits in memory and never connects.",
            "muted",
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        fields = {}
        profile = self.profiles[self.target]
        for key, title in [
            ("uri", "Neo4j URI"),
            ("database", "Database"),
            ("username", "Username"),
            ("secret_env", "Password environment variable"),
            ("scope", "Managed graph scope"),
        ]:
            edit = QLineEdit(profile[key])
            edit.setAccessibleName(title)
            fields[key] = edit
            form.addRow(title, edit)
        form.addRow("Access", label("Read only — all environments"))
        form.addRow("UI runtime", label("Local development only"))
        layout.addLayout(form)
        layout.addWidget(label("Secret values are not entered or read by this prototype.", "muted"))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            for key, edit in fields.items():
                profile[key] = edit.text().strip()
            self.change_target()
            self.statusBar().showMessage(
                "Profile changed in memory. No credentials read, files written, or connection attempted."
            )

    def save_preview(self):
        page = ["model", "explore", "validate"][self.pages.currentIndex()]
        path, _ = QFileDialog.getSaveFileName(
            self, "Save window preview", f"graph-engine-{page}.png", "PNG (*.png)"
        )
        if path:
            if self.grab().save(path):
                self.statusBar().showMessage(f"Saved preview: {path}")
            else:
                QMessageBox.warning(self, "Preview export", "Could not save the preview image.")


def launch(target):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Graph Engine")
    app.setOrganizationName("OpenNV Graph Engine")
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in [
        (QPalette.ColorRole.Window, "#f5f7f8"),
        (QPalette.ColorRole.WindowText, "#22313d"),
        (QPalette.ColorRole.Base, "#ffffff"),
        (QPalette.ColorRole.AlternateBase, "#f3f6f7"),
        (QPalette.ColorRole.Text, "#22313d"),
        (QPalette.ColorRole.Button, "#ffffff"),
        (QPalette.ColorRole.ButtonText, "#22313d"),
        (QPalette.ColorRole.Highlight, "#c5e2d9"),
        (QPalette.ColorRole.HighlightedText, "#193e38"),
    ]:
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setFont(QFont("Helvetica Neue", 13))
    app.setStyleSheet(STYLE)
    window = Window(target)
    window.show()
    return app.exec()
