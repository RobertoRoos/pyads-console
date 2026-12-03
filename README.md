# Pyads Console

Super basic Qt application with an embedded console to interact with TwinCAT ADS.

This is made with [`pyads`](https://github.com/stlehmann/pyads), [`PySide6`](https://wiki.qt.io/Qt_for_Python) and [`qtconsole`](https://github.com/pyqtconsole/pyqtconsole).

![Application screenshot](screenshot.jpg)

## Features

- Use the `plc` variable for the local ADS connection.
- Magic-getters are injected in the connection and symbol objects to directly navigate down into (nested) symbols.  
  E.g.:  
  ```python
  block = plc.GVL_MAIN.fbBlock
  var = block.fOutput
  sub_var.read()  # Ends up reading "GVL_Main.fbBlock.fOutput"
  ```
- Tab-completion is enabled, focused on these child symbols.
  Try `plc.[TAB]`, `plc.fbBlock.[TAB]`, etc. for the results.

## How to use

### How to install

Perform a user-wide install with [pipx](https://pipx.pypa.io/stable/) through:
```
pipx install git+https://github.com/RobertoRoos/pyads-console@main 
```

Or clone and then install with `uv` (preferred over Pip):
```
uv sync
```

Or with Pip directly:
```
pip install .
```

### How to run

Start the application through `uv` (which will automatically handle dependencies):
```
uv run pyads-console
```

Or start the application from Python with:
```
python -m pyads_console
```

Or use the executable directly:
```
pyads-console.exe
```
