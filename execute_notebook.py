"""Run and save the notebook in a fresh, socket-free IPython process."""
import os
from pathlib import Path

import matplotlib
import nbformat
from IPython.core.interactiveshell import InteractiveShell
from IPython.utils.capture import capture_output
from matplotlib_inline.backend_inline import configure_inline_support

path = Path(__file__).resolve().with_name("Lightspeed_Feedback_Intelligence.ipynb")
os.chdir(path.parent)
notebook = nbformat.read(path, as_version=4)
shell = InteractiveShell.instance()
matplotlib.use("module://matplotlib_inline.backend_inline")
configure_inline_support(shell, matplotlib.get_backend())

count = 0
for cell in notebook.cells:
    if cell.cell_type != "code":
        continue
    count += 1
    with capture_output() as captured:
        result = shell.run_cell(cell.source, store_history=False)
    result.raise_error()
    cell.execution_count = count
    cell.outputs = []
    for stream in ("stdout", "stderr"):
        if value := getattr(captured, stream):
            cell.outputs.append(nbformat.v4.new_output("stream", name=stream, text=value))
    for result in captured.outputs:
        cell.outputs.append(nbformat.v4.new_output("display_data", data=result.data, metadata=result.metadata))

nbformat.validate(notebook)
nbformat.write(notebook, path)
print(f"Executed and validated {count} code cells.")
