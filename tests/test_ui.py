"""Optional native-widget smoke tests; the base install deliberately skips these."""

import os

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from graph_engine.ui.gui import Window

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    widget = Window("dev")
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()


def test_native_pages_render_and_valid_sketch_changes_preview(window):
    document = yaml.safe_load(window.yaml_edit.toPlainText())
    document["nodes"]["server"]["label"] = "ComputeHost"
    window.yaml_edit.setPlainText(yaml.safe_dump(document))
    window.check_sketch()
    assert window.nodes["server"]["label"] == "ComputeHost"
    for page in range(window.pages.count()):
        window.pages.setCurrentIndex(page)
        assert not window.grab().isNull()


@pytest.mark.parametrize(
    "document",
    [
        "kind: ModelSketch\nnodes: &repeat [1]\nrelationships: *repeat\n",
        "kind: ModelSketch\nnodes: {}\nrelationships: []\n",
        "kind: ModelSketch\nkind: GraphModel\n",
    ],
)
def test_invalid_sketch_preserves_displayed_model(window, document):
    before = (window.nodes, window.edges)
    window.yaml_edit.setPlainText(document)
    window.check_sketch()
    assert (window.nodes, window.edges) == before
    assert "Check failed" in window.sketch_status.text()


@pytest.mark.parametrize("error", [OSError, ValueError, KeyError, TypeError])
def test_failed_rerun_clears_previous_success_and_can_recover(window, monkeypatch, error):
    window.run_checks()
    assert len(window.results) == 3
    assert "3 of 3" in window.validation_summary.text()
    previous_actual = window.actual_text.toPlainText()

    def unavailable():
        raise error("resource unavailable")

    with monkeypatch.context() as context:
        context.setattr("graph_engine.ui.gui.run_fixture_checks", unavailable)
        window.run_checks()
    assert window.results == []
    assert "failed" in window.validation_summary.text()
    assert all(window.test_table.item(i, 2).text() == "Unavailable" for i in range(3))
    assert window.actual_text.toPlainText() != previous_actual
    assert window.input_text.toPlainText() == "No current input available."
    window.run_checks()
    assert len(window.results) == 3
    assert all(window.test_table.item(i, 2).text() == "Passed" for i in range(3))
