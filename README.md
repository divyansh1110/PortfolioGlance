## Setup

### Prerequisites
- Python 3.10 or higher
- `uv` package installer ([install uv](https://docs.astral.sh/uv/getting-started/installation/))

### Installation with uv

1. Clone the repository:
```bash
git clone <repository-url>
cd selfTrader
```

2. Create a virtual environment and install dependencies:
```bash
uv sync
```

3. Activate the virtual environment:
```bash
# On Windows
.venv\Scripts\activate

# On macOS/Linux
source .venv/bin/activate
```

4. Run the application:
```bash
uv run python main.py
```

Or run without activating the virtual environment:
```bash
uv run <script-name>
```

### Adding Dependencies

To add a new package:
```bash
uv add package-name
```

To add a development dependency:
```bash
uv add --dev package-name
```