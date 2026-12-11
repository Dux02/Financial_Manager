# Pure-Python Stack with NiceGUI and SQLite

We chose a 100% Python stack using **NiceGUI** for the UI and **SQLite** for local persistence rather than splitting into a JavaScript/HTML frontend with a Python API backend or using a native desktop toolkit like PySide6. The primary motivation is that the author is already comfortable in Python and explicitly wants to use this project to learn Python GUIs and local databases in Python, while still supporting smooth card-based triage interactions and interactive charts (Plotly/ECharts) without maintaining a second language or build toolchain.

## Considered Options

- **FastAPI + JS/TS frontend (React/Vue)**: Best raw control over touch gestures, but adds a second language and frontend build pipeline outside the project's Python learning goal.
- **PySide6 / CustomTkinter**: Pure Python desktop UI, but smooth card-swiping interactions and interactive web-grade charts require significantly more boilerplate.
- **Streamlit**: Fast to prototype charts, but its rerun-on-interaction model makes stateful card-by-card swiping and undo clunky.
