import json
import tempfile
from collections.abc import Generator
from pathlib import Path

import pyads
from pyads import Connection, ADSError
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

from .ads_extension import NestedSymbol, NestedConnection

_ = NestedSymbol  # Ensure the injection is performed


class ConsoleWindow(QMainWindow):
    """Qt Window class for the main application."""

    DEFAULT_HOST = "127.0.0.1"
    DEFAULT_NET_ID = "127.0.0.1.1.1"
    DEFAULT_PORT = pyads.PORT_TC3PLC1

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

        self.input_host = QLineEdit(placeholderText=self.DEFAULT_HOST)
        self.input_ams_id = QLineEdit(placeholderText=self.DEFAULT_NET_ID)
        self.input_ams_port = QLineEdit(placeholderText=str(self.DEFAULT_PORT))
        self.check_connect = QCheckBox("Connect")

        self.input_host.setToolTip("Host")
        self.input_ams_id.setToolTip("AMS Net ID")
        self.input_ams_port.setToolTip("AMS Port")
        self.check_connect.setToolTip("Check to make the connection")

        self.input_ams_port.setValidator(QIntValidator())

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
            if net_id := data.get("ams_net_id"):
                self.input_ams_id.setText(net_id)
            if port := data.get("port"):
                self.input_ams_port.setText(str(port))

    def save_state(self):
        """Export the connection state to a temp file."""
        data = {
            "host": self.input_host.text(),
            "ams_net_id": self.input_ams_id.text(),
            "ams_net_port": self.input_ams_port.text(),
        }
        with self.RESTORE_FILE.open("w") as fh:
            json.dump(data, fh)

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
                host = self.input_host.text()
                net_id = self.input_ams_id.text()
                if not host and not net_id:
                    host = self.DEFAULT_HOST
                    net_id = self.DEFAULT_NET_ID
                if host and not net_id:
                    net_id = f"{host}.1.1"
                elif not host and net_id:
                    host = ".".join(net_id.split(".")[:4])

                port = int(self.input_ams_port.text() or self.DEFAULT_PORT)

                self.plc = NestedConnection(net_id, port, host)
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
