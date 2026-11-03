# BASIM'S AI 🚀

A modern, production-minded AI conversational web application inspired by the simplicity and aesthetics of ChatGPT. Built with a clean Flask backend, vanilla HTML5/CSS3/JavaScript frontend, and SQLite persistence. Integrates seamlessly with FreeLLMAPI or any OpenAI-compatible Chat Completions API gateway.

---

## ✨ Features

- **ChatGPT-Inspired Minimalist Interface**: Premium clean layout with comfortable typography (Inter), soft borders, lavender/indigo accents, and responsive design for mobile & desktop.
- **Real-Time Streaming AI Responses**: Uses Server-Sent Events (SSE) to deliver responses token-by-token with smooth cursor animation.
- **Stop Generation Support**: Immediately abort running streaming completions with an in-flight cancellation controller.
- **Conversational Context Retention**: Automatically tracks chat history and feeds previous messages into each AI completion to preserve context.
- **Full Markdown & Code Highlighting**: Formats headings, bullet points, quotes, tables, and code snippets with language badges and one-click "Copy code" buttons.
- **One-Click Message Copying**: Easily copy complete AI responses to your clipboard.
- **SQLite Database Persistence**: Stores conversations, titles, timestamps, and message history locally in `basims_ai.db`.
- **Conversation Management**: Create new chats, rename titles, search previous conversations, and delete chats with confirmation protection.
- **In-App Gateway Settings & Live Tester**: Configure your FreeLLMAPI Gateway endpoint, API Key, and Model directly through the in-app modal or via `.env`. Includes a live connectivity test button.
- **Zero Heavy JS Frameworks**: 100% Vanilla JavaScript, HTML5, and CSS3 for ultra-fast load times and zero build steps.

---

## 🏗️ Project Architecture

```
basims-ai/
├── app.py              # Main Flask application & API routes (REST + SSE streaming)
├── database.py         # SQLite connection manager & CRUD queries
├── ai_service.py       # OpenAI-compatible Chat Completions client & streaming generator
├── requirements.txt    # Python package dependencies
├── .env.example        # Template for environment configuration
├── .gitignore          # Git exclusion rules for secrets and virtualenvs
├── README.md           # Documentation and setup guide
├── templates/
│   └── index.html      # Single-page interface structure & dialogs
└── static/
    ├── css/
    │   └── style.css   # Modern design system, transitions & responsive rules
    └── js/
        └── app.js      # Client state management, SSE reader, Markdown & DOM manipulation
```

---

## 🛠️ Setup Instructions

### 1. Prerequisites
- Python 3.9+ (Python 3.10+ recommended)
- `pip` package manager

### 2. Clone or Navigate to the Project Directory
```bash
cd /Users/prom5/.gemini/antigravity/scratch/basims-ai
```

### 3. Create and Activate a Virtual Environment
```bash
# Create virtual environment
python3 -m venv .venv

# Activate on macOS/Linux:
source .venv/bin/activate

# Or on Windows:
# .venv\Scripts\activate
```

### 4. Install Dependencies
```bash
pip install -r requirements.txt
```

### 5. Configure Your FreeLLMAPI Gateway

Copy the example environment file to `.env`:
```bash
cp .env.example .env
```

Open `.env` in your editor and configure your gateway credentials:
```ini
# BASIM'S AI Gateway Configuration
FREE_LLM_API_BASE_URL=https://api.freellmapi.com/v1
FREE_LLM_API_KEY=your_actual_freellmapi_key_here
FREE_LLM_MODEL=gpt-4o-mini

# Server Settings
FLASK_HOST=127.0.0.1
FLASK_PORT=5001
FLASK_DEBUG=True
```

> **Note**: You can also configure or update these credentials at any time without restarting the server by clicking the **Settings** gear icon in the web UI!

#### Supported Gateway Formats:
The backend automatically standardizes your Base URL. You can supply:
- `https://api.freellmapi.com/v1`
- `https://api.freellmapi.com`
- `https://api.openai.com/v1`
- Or any OpenAI-compatible reverse proxy or local Ollama/vLLM server (e.g. `http://localhost:11434/v1`).

---

## 🚀 Running the Application

Run the Flask server:
```bash
python3 app.py
```

Once running, open your browser and navigate to:
```
http://127.0.0.1:5001
```

---

## 📱 Mobile & Responsive Experience

BASIM'S AI includes a slide-out navigation drawer on smaller viewports (screens `< 768px`) with an overlay backdrop, touch-friendly tap targets, and an auto-resizing input box.

---

## ☁️ Production Deployment on Render

You can deploy BASIM'S AI to [Render](https://render.com) in minutes as a Web Service.

### Step 1: Push Code to GitHub
Ensure your repository is pushed to GitHub:
```bash
git push origin main
```

### Step 2: Create a Web Service on Render
1. Log in to your [Render Dashboard](https://dashboard.render.com).
2. Click **New +** → **Web Service**.
3. Select your GitHub repository (`Basimlone07/Ai`).
4. Configure the service settings:
   - **Name**: `basims-ai`
   - **Runtime**: `Python 3`
   - **Branch**: `main`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn "app:app" --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120`
   - **Plan**: `Free` (or Starter for persistent storage)

### Step 3: Configure Environment Variables on Render
Under the **Environment** tab on Render, add the following variables:

| Variable Name | Example / Suggested Value | Description |
| :--- | :--- | :--- |
| `FREE_LLM_API_BASE_URL` | `https://api.freellmapi.com/v1` *(or public tunnel)* | OpenAI-compatible gateway URL accessible from the internet |
| `FREE_LLM_API_KEY` | `your_actual_api_key_here` | Your gateway API key |
| `FREE_LLM_MODEL` | `auto` | Model identifier |
| `FLASK_DEBUG` | `False` | Disables debug mode in production |
| `SECRET_KEY` | *(Click "Generate" in Render)* | Random key for session cookie encryption |
| `DATABASE_PATH` | *(Optional)* `/var/data/basims_ai.db` | Path to persistent storage disk if attached |

> ⚠️ **IMPORTANT: Gateway Cloud Accessibility**:
> If you are running FreeLLMAPI locally on your Mac (`http://127.0.0.1:31415/v1`), Render's cloud servers **cannot connect to `127.0.0.1`** because that loopback address refers to the cloud container, not your Mac.
> To connect Render to your gateway:
> - **Option A**: Use a public gateway endpoint (e.g. `https://api.freellmapi.com/v1`).
> - **Option B**: Expose your local port 31415 via a secure tunnel (e.g. `ngrok http 31415` or Cloudflare Tunnel) and set `FREE_LLM_API_BASE_URL` to the public tunnel URL.

### Step 4: Health Check
Render will automatically monitor the service using the `/health` endpoint configured in `render.yaml`.

---

## 🔒 Security Best Practices

1. **No Frontend API Keys**: Credentials never pass into the client-side JavaScript bundle. All requests are routed through the secure Flask backend.
2. **Environment Variable Protection**: Keys and SQLite databases are excluded via `.gitignore`.
3. **HTML Sanitization**: All AI-rendered Markdown passes through DOMPurify before injection into the DOM to prevent Cross-Site Scripting (XSS).
4. **Parameterized SQL Queries**: All SQLite queries use parameter binding (`?`) to prevent SQL injection.
