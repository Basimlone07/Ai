# BASIM'S AI 🚀

A modern AI conversational web application built with Flask, vanilla HTML/CSS/JavaScript, SQLite, and NVIDIA NIM.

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
- **Environment-Managed NVIDIA NIM Settings & Live Tester**: Configure credentials securely in the server environment. The in-app modal reports configuration status and tests connectivity without accepting or exposing credentials.
- **Zero Heavy JS Frameworks**: 100% Vanilla JavaScript, HTML5, and CSS3 for ultra-fast load times and zero build steps.

---

## 🏗️ Project Architecture

```
basims-ai/
├── app.py              # Main Flask application & API routes (REST + SSE streaming)
├── database.py         # SQLite connection manager & CRUD queries
├── ai_service.py       # Shared AI configuration and conversation helpers
├── provider_service.py # NVIDIA NIM adapter using the OpenAI SDK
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
- NVIDIA NIM API key from the NVIDIA API catalog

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

### 5. Configure NVIDIA NIM

Copy the example environment file to `.env`:
```bash
cp .env.example .env
```

Open `.env` in your editor and configure your NVIDIA credentials:
```ini
# BASIM'S AI Gateway Configuration
NVIDIA_API_KEY=your_nvidia_api_key_here
NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
BASIMS_AI_ACCESS_PASSWORD=

# Local server settings
FLASK_HOST=127.0.0.1
PORT=5001
FLASK_DEBUG=True
```

Keep `.env` local and untracked. Set `BASIMS_AI_ACCESS_PASSWORD` to a unique random value of at least 32 characters; it protects the shared workspace and conversation history. The Settings modal never accepts keys; it can test the server's configured key. Restart the local server after changing `.env`.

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

## ☁️ Render Free deployment

Use the existing Render service; do not create a replacement service or upgrade its plan.
The blueprint uses `plan: free`, no persistent disk, and the existing Gunicorn startup command.
Its build command installs frontend dependencies, builds Vite assets, and installs Python requirements.
Changes to this file do not update an existing service's Dashboard environment automatically.
Review any stale Dashboard overrides before a separately approved deployment.

Required server configuration (never put credential values in Git):

| Variable | Purpose |
| :--- | :--- |
| `NVIDIA_API_KEY` | Server-only NVIDIA credential |
| `NVIDIA_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `SECRET_KEY` | Stable random session-signing secret, at least 32 characters |
| `BASIMS_AI_ACCESS_PASSWORD` | Strong shared-workspace password, at least 32 characters |
| `FLASK_DEBUG` | `False` |
| `DATABASE_PATH` | `/tmp/basims-ai/basims_ai.db` (absolute ephemeral path) |
| `ALLOW_DATABASE_CREATE` | `true`: explicitly allow startup to initialize a missing database |
| `MIGRATE_LEGACY_DATABASE` | `false`: do not copy local recovery data automatically |

**Hosted history is not persistent.** Render Free loses filesystem changes on restart,
redeployment, and idle shutdown. A fresh instance starts with empty history; it does not
recover conversations from the previous instance. See https://render.com/docs/free.
Keep the original local database and verified recovery backup offline and out of Git.
Do not treat this deployment as the only copy of important conversations.

Production startup rejects missing/relative `DATABASE_PATH`. Creation requires explicit
opt-in and logs the resolved path and empty initialization. Existing files are never
truncated or replaced; invalid databases cause initialization to fail. Ordinary requests
open only an existing database and cannot silently recreate one after it disappears.
Local startup retains its project-local default. No backup is restored automatically.

Before deploying, agree on a separate authenticated export/restore workflow and keep
independent backups. That workflow is not implemented here; periodic exports cannot
prevent loss of changes made since the last export. Do not upload recovery files to Git.
The `/health` endpoint checks database access, not durability or a live NVIDIA response.

---

## 🔒 Security Best Practices

1. **No Frontend API Keys**: Credentials never pass into the client-side JavaScript bundle. All requests are routed through the secure Flask backend.
2. **Environment Variable Protection**: Keys and SQLite databases are excluded via `.gitignore`.
3. **HTML Sanitization**: All AI-rendered Markdown passes through DOMPurify before injection into the DOM to prevent Cross-Site Scripting (XSS).
4. **Parameterized SQL Queries**: All SQLite queries use parameter binding (`?`) to prevent SQL injection.

---

## 🧪 Testing

### Test NVIDIA NIM Connectivity
1. Set `NVIDIA_API_KEY` and `NVIDIA_MODEL` in the local `.env` or Render's Environment settings.
2. Restart the application after changing the environment.
3. Click the **Settings** gear icon and choose **Test NVIDIA Connection**. The request uses the server's configured credential; the browser never receives it.

Production configuration is read from environment variables and is not written to `.env` or process memory by web requests. On Render, edit values in the service's **Environment** settings and redeploy/restart. Never put API keys into source control or browser fields.


## AI providers

BASIM'S AI uses NVIDIA NIM as its sole AI provider. Chat, conversation history, and SSE streaming are handled by the existing Flask application; credentials remain server-side.

For NVIDIA NIM, set `NVIDIA_API_KEY` and `NVIDIA_MODEL` in the ignored local `.env` file or the hosting environment, then restart the app. The default catalog model is `nvidia/nemotron-3.5-lightning-30b-a3b`; set another NVIDIA catalog model through `NVIDIA_MODEL` if desired. NVIDIA NIM uses the OpenAI-compatible hosted API at `https://integrate.api.nvidia.com/v1`.

## Frontend assets

The PromptBar, ThoughtLine, and LineSidebar React islands are built into Flask's static directory with Vite. Install the pinned frontend dependencies with `npm install`, then run `npm run build` before starting Flask. Render runs these same steps in its build command. Flask reads Vite's manifest to include the hashed JavaScript and CSS assets.

## Lightweight SQLite retention and backups

SQLite stores text messages and conversation metadata, not uploaded media. Existing
history/message indexes, WAL, foreign keys and bounded lock waits remain enabled.
The retention policy is **preview-only**, based on conversation `updated_at`, default
30 days. No startup task or request deletes old conversations. Automatic deletion
requires separate approval; this preview does not enforce a storage cap.

Run `.venv/bin/python storage_report.py --database /absolute/path/to/a/copy.db`.
Use `--retention-days 30` or the optional `CONVERSATION_RETENTION_DAYS` environment
variable to configure the window. The tool never loads `.env`, returns only counts
and file sizes, and fails instead of creating a missing database. Invalid dates are
reported separately and are not considered expired. Use a disposable copy for reports
if even SQLite's possible read-only WAL/shared-memory coordination is undesirable.

Render Free uses `/tmp/basims-ai/basims_ai.db`; there is no persistent disk. A 30-day
retention preference cannot guarantee even 30 days of hosted history. Restarts,
redeployments and idle shutdowns can lose it. WAL is not a backup. Deleting rows
normally frees reusable SQLite pages rather than shrinking the file; no VACUUM or
destructive cleanup is scheduled.

The genuinely free backup destination is your own computer, with an optional second
copy on storage you already have. Keep the verified recovery backup unchanged.
For locally accessible databases, use SQLite's backup API into a **new** filename,
then independently check integrity, foreign keys and record counts. Never copy only
the main database while WAL writes are active. Hosted automatic export/download and
restore are not implemented: an authenticated export feature is needed before this
can be a practical backup routine on Render Free (which has no service shell).
Download after important chats; any changes since the last download remain at risk.
Restore only after approval, with the service stopped, into a new database path after
verification and a backup of the destination. Do not merge or replace recovery files.

## Request protection and release limitations

Login POST attempts are limited to 10 per rolling 60 seconds per worker. Authenticated
chat, regeneration, and connection-test requests share a separate allowance of 10 per
rolling 60 seconds per worker. Rejections return HTTP 429 and `Retry-After`, before
provider initialization or conversation writes. Automatic title generation is part of
the admitted chat request and may make an additional provider call.

The limiter is thread-safe and stores only bounded timestamps, never client identifiers,
credentials, or request content. It does not trust spoofable forwarded IP headers.
With the configured two Gunicorn workers, the service can admit up to 20 login attempts
and 20 AI requests per minute; an individual worker may reject requests sooner.
Worker restarts reset these limits. This is basic abuse protection, not a durable global
quota, concurrency limit, or DDoS defense. Anonymous attempts can exhaust the shared
login allowance temporarily. Strong access credentials remain essential. Multiple
instances or a stronger global quota would require shared rate-limit storage; none is
introduced here. The workspace remains shared by everyone with its access password.

Regeneration commits the replacement and removal of the old answer in one SQLite
transaction. Save failures roll back the operation. Cancellation and incomplete streams
restore the displayed old response; frontend success requires an explicit SSE done event.
Upstream failures are logged using exception types/categories, without exception bodies
or chained tracebacks. No new environment variables are needed for these protections.
