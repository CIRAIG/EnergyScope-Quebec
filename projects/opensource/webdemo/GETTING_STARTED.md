# Getting started with the ES-QC interface

Everything runs on your machine; nothing is sent online.

## Requirements

- Python 3.10 or newer
- Git
- Julia 1.10 or newer
- A web browser

### Installing what is missing

Check what you already have (open a terminal: PowerShell on Windows, Terminal on macOS):

```bash
git --version
python --version       # macOS: python3 --version
julia --version
```

If a command is not found, install the tool below, then **open a new terminal** and check again.

| Tool | Windows | macOS |
|---|---|---|
| Python 3.10 or newer | Installer from https://www.python.org/downloads/ (tick "Add python.exe to PATH" on the first screen) | Installer from https://www.python.org/downloads/ |
| Git | Installer from https://git-scm.com/download/win | `xcode-select --install` |
| Julia 1.10 or newer | `winget install --name Julia --id 9NJNWW8PVKMN -e -s msstore` | `curl -fsSL https://install.julialang.org \| sh` |

## Installation and launch

```bash
# 1. Get the repository
git clone https://github.com/CIRAIG/EnergyScope-Quebec.git
cd EnergyScope-Quebec

# 2. Create a Python environment and activate it
python -m venv .venv              # macOS: python3 -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS / Linux

#    If the activation fails on Windows, first run this in the terminal:
#       Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# 3. Install the project, the Julia bridge and Plotly
pip install -e ".[julia]"
pip install plotly

#    If the pip install -e ".[julia]" line fails, do the same in two steps:
#      pip install -e .
#      pip install juliacall plotly

# 4. Start the interface (The first launch can take several minutes: Julia packages are installed and compiled)
cd projects/opensource/webdemo
python launch.py

# 5. (optional) ES-QC shortcut on the desktop, with the icon
python launch.py --shortcut
```
