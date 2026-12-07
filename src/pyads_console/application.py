import json
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pyads
from pyads import ADSError
from pyqtconsole.console import PythonConsole
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .ads_extension import NestedConnection, NestedSymbol
from .ads_settings import AdsSettings

_ = NestedSymbol  # Ensure the injection is performed


class ConsoleWindow(QMainWindow):
    """Qt Window class for the main application."""

    RESTORE_FILE = Path(tempfile.gettempdir()) / "pyads_console_restore.json"

    def __init__(self) -> None:
        super().__init__()

        self.plc: NestedConnection | None = None

        self.setWindowTitle("pyads Console")

        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        self.setCentralWidget(main_widget)

        inputs_layout = QHBoxLayout()
        main_layout.addLayout(inputs_layout)

        self.settings = AdsSettings()

        self.input_host = QLineEdit(placeholderText=AdsSettings.DEFAULT_HOST)
        self.input_ams_id = QLineEdit(placeholderText=AdsSettings.DEFAULT_NET_ID)
        self.input_ams_port = QLineEdit(placeholderText=str(AdsSettings.DEFAULT_PORT))
        self.check_connect = QCheckBox("Connect")

        self.input_host.setToolTip("Host")
        self.input_ams_id.setToolTip("AMS Net ID")
        self.input_ams_port.setToolTip("AMS Port")
        self.check_connect.setToolTip("Check to make the connection")

        self.input_ams_port.setValidator(QIntValidator())

        self.input_host.textChanged.connect(self.on_settings_changed)
        self.input_ams_id.textChanged.connect(self.on_settings_changed)
        self.input_ams_port.textChanged.connect(self.on_settings_changed)

        for edit in self.inputs:
            layout_col = QVBoxLayout()
            layout_col.addWidget(
                QLabel(edit.toolTip().title() + ":"),
            )
            layout_col.addWidget(edit)
            inputs_layout.addLayout(layout_col)

        inputs_layout.addWidget(self.check_connect)

        self.check_connect.stateChanged.connect(self.on_connect_changed)
        for inp in self.inputs:
            inp.returnPressed.connect(self.on_return_pressed)

        main_layout.addWidget(QLabel("Use the 'plc' variable for the local connection"))

        self.console = PythonConsole()
        main_layout.addWidget(self.console)
        self.console.eval_in_thread()

        self.console.interpreter.locals["pyads"] = pyads
        self.console.interpreter.locals["ls"] = self.func_ls
        self.console.interpreter.locals["clear"] = self.console.clear

        self.on_connect_changed(False)  # Initialize states by triggering the event

        self.restore_state()

        self.setMinimumWidth(450)  # Inputs work nicer when it's slightly bigger
        self.show()

    def closeEvent(self, event) -> None:
        """Catch the 'exit' event to first shut down the console."""
        self.console.exit()
        if self.plc:
            self.plc.close()

    def func_ls(self) -> list[str]:
        """Callback for the `ls()` shorthand in the console."""
        if self.plc is None:
            return []
        return [str(s.name) for s in self.plc.get_all_symbols()]

    @property
    def inputs(self) -> Generator[QLineEdit, None, None]:
        yield self.input_host
        yield self.input_ams_id
        yield self.input_ams_port

    def restore_state(self):
        """Bring back the app from the last saved state."""
        if not self.RESTORE_FILE.exists():
            return

        with self.RESTORE_FILE.open("r") as fh:
            data = json.load(fh)
            if host := data.get("host"):
                self.input_host.setText(host)
            if ams_id := data.get("ams_ams_id"):
                self.input_ams_id.setText(ams_id)
            if port := data.get("port"):
                self.input_ams_port.setText(str(port))

    def save_state(self):
        """Export the connection state to a temp file."""
        data = {
            "host": self.input_host.text(),
            "ams_ams_id": self.input_ams_id.text(),
            "ams_net_port": self.input_ams_port.text(),
        }
        with self.RESTORE_FILE.open("w") as fh:
            json.dump(data, fh)

    @Slot()
    def on_settings_changed(self, *_: Any) -> None:
        """Callback for any field changes to the settings."""
        self.settings.host = self.input_host.text() or None
        self.settings.ams_id = self.input_ams_id.text() or None
        self.settings.port = (
            int(port_str) if (port_str := self.input_ams_port.text()) else None
        )

        self.input_host.setPlaceholderText(self.settings.host_default)
        self.input_ams_id.setPlaceholderText(self.settings.ams_id_default)
        # Leave 'port' field untouched

    @Slot()
    def on_connect_changed(self, state) -> None:
        """Callback when the checkbox gets (un)checked."""
        self.update_connect(Qt.CheckState(state) == Qt.CheckState.Checked)

    @Slot()
    def on_return_pressed(self) -> None:
        """Callback when [Enter] was hit inside one of the boxes."""
        self.check_connect.setChecked(True)

    def update_connect(self, is_checked: bool) -> None:
        """Change the connected state."""
        for inp in self.inputs:
            inp.setDisabled(is_checked)

        self.console.setDisabled(not is_checked)

        if is_checked:  # Make connection
            try:
                self.plc = NestedConnection.from_settings(self.settings)
                assert self.plc is not None
                self.plc.open()
                _ = self.plc.read_device_info()  # Actually read something
                # When we don't do anything the connection could be invalid and nobody would
                # know
            except (ValueError, ADSError) as err:
                QMessageBox.critical(self, "Error", str(err), QMessageBox.Cancel)

            if self.plc and self.plc.is_open:
                self.save_state()  # Save only when successful
                self.console.interpreter.locals["plc"] = self.plc
                self.console.edit.setFocus()

        else:  # Do disconnect
            if self.plc and self.plc.is_open:
                self.plc.close()
            self.plc = None
            self.console.interpreter.locals["plc"] = None
