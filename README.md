# Portfolio Review Automation

A comprehensive workflow that automates end-to-end portfolio analysis and reporting using MCP (Model Context Protocol) servers.

## What It Does

This project fetches your complete investment portfolio (stocks, mutual funds, positions), researches each holding with market data and recent news, generates a detailed analysis report, and emails it to you—all automatically.

## Key Features

- **Portfolio Snapshot**: Fetches holdings, positions, margins, and account details from Kite
- **Stock Research**: Retrieves quotes, OHLC data, 90-day price trends, volume analysis, and recent news/analyst sentiment for each stock
- **Mutual Fund Analysis**: Researches NAV performance, fund ratings, and peer comparisons
- **Smart Recommendations**: Provides actionable buy/hold/sell/reduce recommendations for each holding
- **Comprehensive Report**: Generates a detailed markdown report with summary tables, risk assessment, and action items
- **Email Delivery**: Automatically sends the report via email in both HTML and markdown formats

## Architecture

- **Kite MCP Server**: Integration with Kite trading platform for real-time portfolio and market data
- **Email MCP Server**: Sends formatted reports via email
- **Workflow Engine**: Orchestrates the multi-phase data collection and analysis process

## Workflow Phases

1. **Login & Session Check** — Authenticate with Kite
2. **Fetch Portfolio Data** — Retrieve holdings, positions, and margins
3. **Research Each Stock** — Analyze quotes, trends, historical data, and news
4. **Research Each Mutual Fund** — Evaluate performance and peer rankings
5. **Generate Report** — Compile findings into a comprehensive markdown document
6. **Email Report** — Send formatted report to stakeholder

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
