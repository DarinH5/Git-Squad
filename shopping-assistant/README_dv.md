# ShopwiseAI

ShopwiseAI is a virtual shopping assistant built with [Streamlit](https://streamlit.io). Describe what you want in a chat, such as "a waterproof hiking backpack under $80", and the assistant searches for matching products and shows a few good options, so you don't have to juggle a dozen shopping tabs.

> Class project. Replace the `<placeholders>` below with your team's real names, links, and file paths.

## Table of Contents

- [Tech Stack](#tech-stack)
- [First-Time Setup](#first-time-setup)
- [Running the App](#running-the-app)
- [Configuration](#configuration)
- [Usage](#usage)
- [Testing](#testing)


## Tech Stack

| Part | Choice |
| --- | --- |
| Frontend | Streamlit |
| Language | Python 3.10+ |
| Product data | `<product API or dataset>` |
| Language model / NLP | `<LLM provider or approach>` |
| Config | Environment variables via `.env` |

## First-Time Setup

### 1. Prerequisites

- **Python 3.10 or newer.** Check with `python --version` (or `python3 --version`).
- **Git.**
- **API keys** for the services the app uses.(eBay and google gemini)

### 2. Clone the repository

```bash
git clone <repo-url>
cd shopwiseai
```

### 3. Create a virtual environment

A virtual environment keeps this project's packages separate from the rest of your computer.

**macOS / Linux**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (PowerShell)**
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
```

**Windows (Command Prompt)**
```cmd
python -m venv venv
venv\Scripts\activate.bat
```

Your terminal prompt should now start with `(venv)`.

### 4. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Add your API keys

Copy the example file and fill in your values:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Then open `.env` and set the keys (see [Configuration](#configuration)).

### 6. Run the app

```bash
streamlit run app.py
```

Streamlit opens the app in your browser, usually at http://localhost:8501.

## Running the App

| Task | Command |
| --- | --- |
| Start the app | `streamlit run app.py` |
| Use a different port | `streamlit run app.py --server.port 8502` |
| Stop the app | `Ctrl + C` in the terminal |
| Leave the virtual environment | `deactivate` |

Every time you come back to the project, activate the virtual environment first (step 3), then run the app. After pulling new changes, run `pip install -r requirements.txt` again in case dependencies changed.

## Configuration

Settings live in a `.env` file at the project root. This file is ignored by Git.

| Variable | Description | Required |
| --- | --- | --- |
| `<PRODUCT_API_KEY>` | Key for the product search service | Yes |
| `<LLM_API_KEY>` | Key for the language model service | Yes |
| `<OTHER_SETTING>` | Anything else the app reads | No |

`.env.example` should list every variable with empty values, so teammates know what to set. Keep it updated when you add a new one.

If you deploy on Streamlit Community Cloud, store these as **secrets** instead (see [Deployment](#deployment)).

## Usage

1. Open the app in your browser.
2. Type what you're looking for in the chat box. Include a budget or features if you have them.
3. Review the product cards the assistant returns.
4. Click a product to open the retailer's page.

**Example prompts**

- "Waterproof hiking backpack under $80"
- "Wireless earbuds with good battery life"
- "Birthday gift for a 10-year-old who likes science"

Specific requests give better results than vague ones.

## Testing

Run the sample queries to check the assistant before a demo or a merge.

```bash
pytest tests/
```

If you don't have automated tests yet, keep a list of at least 10 sample queries and record pass or fail for each: whether it returned relevant items, respected the budget, and handled bad input.

