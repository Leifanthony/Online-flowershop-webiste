

# Copilot Instructions for app.py

-   The package `app.py` is a Python Project located in the folder `app.py-folder`.
-   You need to call the `Get Python Environment Information` tool on the `app.py` path to get the Python executable details.
-   Substitute the Python executable you get from the `Get Python Environment Information` tool anywhere you see `<python>` in these instructions.
    -   Run command for `app.py`: `<python> -m app.py`
    -   Command to run tests for `app.py`: `<python> -m pytest app.py/tests`
-   To run an editable install for the package `app.py`, use the `Install Python Package` tool with the `app.py-folder` path and arguments `['-e', '.']`.
-   In the workspace `launch.json` file, configurations related to this package have the prefix `app.py`.
-   The package `app.py` has a defined `pyproject.toml` file that you should use and keep up to date.
