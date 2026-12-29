# QueryN

Ask questions about your database in plain English, and design new schemas the same way.

**Site:** [query-n.vercel.app](https://query-n.vercel.app), a tour of what QueryN does. It is not a hosted app: to use QueryN, run it yourself with the quick start below.

QueryN has two streaming AI agents:

- **SQL Agent** — answers natural-language questions about a connected database. It lists tables, inspects schemas, runs read-only SQL, and renders charts.
- **Schema Agent** — designs a database schema (tables, columns, foreign keys) with the SQL and seed data to create it, from a plain-English description.

## Repository layout

| Folder | What it is | Stack |
|---|---|---|
| [`backend/`](backend/) | API and agents | Django 6, Django REST Framework, LangGraph, PostgreSQL + pgvector |
| [`frontend/`](frontend/) | Web client | React 19, TypeScript, Vite, TanStack Router, Tailwind CSS |
| [`site/`](site/) | Public site at [query-n.vercel.app](https://query-n.vercel.app) | React 19, TypeScript, Vite, Tailwind CSS |

## Quick start

You need Python 3.12, Node.js, PostgreSQL 16+ with the `pgvector` extension, and an API key from one model provider: Groq, OpenAI, Anthropic, Google Gemini, Mistral, DeepSeek or xAI. [Groq](https://console.groq.com) has a free tier. An admin adds the key and picks the models under Settings, Models.

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in the values
python manage.py migrate
python manage.py runserver
```

The API runs at `http://127.0.0.1:8000`. Database setup, environment variables, Docker and deployment are covered in the [backend README](backend/README.md).

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The client runs at `http://localhost:3000` and proxies `/api` to the backend on port 8000. For a production build, set `VITE_API_BASE_URL` to the backend's URL.

## License

[Apache License 2.0](LICENSE)
