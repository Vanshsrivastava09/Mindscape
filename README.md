# 🌌 MindScape — Night Sanctuary

> 7 stress-relief games for peaceful nights · Free forever · No paywall

[![Python](https://img.shields.io/badge/Python-3.11-blue)](https://python.org)
[![Flask](https://img.shields.io/badge/Flask-3.x-lightgrey)](https://flask.palletsprojects.com)

---

## 🎮 Games

| Game | Benefit |
|------|---------|
| 🌬️ Cosmic Breath | 4-7-8 breathing — kills anxiety |
| ⭐ Star Catcher | Focus game — stops overthinking |
| 🌸 Sacred Mandala | Art therapy — 12-axis symmetry drawing |
| 🫧 Zen Bubbles | Pop stress bubbles |
| 🎨 Night Sky Paint | Galaxy painting canvas |
| 💫 Affirmation Cards | Reprogram your inner voice |
| 🧘 Guided Meditation | Body scan journey |

## ✨ Features

- 🔊 Ambient sound engine (rain / ocean / forest / cosmos)
- 🔥 Daily streak tracker with milestone celebrations
- 📊 30-day mood analytics chart
- 📱 PWA — installable on phone homescreen
- 😴 Sleep timer (10 / 20 / 30 / 60 min auto-dim)
- 🎨 Share your artwork via public link
- 🤖 Lumina AI companion chatbot (optional)
- ✍️ Private feelings journal (admin-readable with reply)
- 📧 Auto-email on admin journal reply (optional)
- 🔑 Forgot password flow
- 🌐 Admin panel at `/admin`

---

## 🚀 Run Locally (5 minutes)

### 1. Clone the repo
```bash
git clone https://github.com/YOUR_USERNAME/mindscape.git
cd mindscape
```

### 2. Create a virtual environment
```bash
python -m venv venv

# Mac/Linux:
source venv/bin/activate

# Windows:
venv\Scripts\activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Set environment variables
```bash
cp .env.example .env
# Open .env and fill in your values (SECRET_KEY is required)
```

### 5. Run
```bash
python app.py
```

Open http://localhost:5000 — the browser opens automatically. ✅

---

## ☁️ Deploy to Render (Free, with HTTPS)

### Step 1 — Push to GitHub
```bash
# (Already done if you cloned — skip to Step 2)
# If starting fresh:
git init
git add .
git commit -m "🌌 Initial MindScape deployment"
git remote add origin https://github.com/YOUR_USERNAME/mindscape.git
git push -u origin main
```

### Step 2 — Create Render account
Go to https://render.com and sign up (free).

### Step 3 — New Web Service
1. Click **New → Web Service**
2. Connect your **GitHub account**
3. Select the **mindscape** repository
4. Render auto-detects Python — verify:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Instance Type:** Free

### Step 4 — Set Environment Variables
In Render dashboard → **Environment** tab, add:

| Key | Value |
|-----|-------|
| `SECRET_KEY` | Click "Generate" or paste a random string |
| `ADMIN_EMAIL` | Your email (to access `/admin`) |
| `ANTHROPIC_API_KEY` | From https://console.anthropic.com (optional) |
| `MAIL_USERNAME` | Your Gmail (optional, for journal replies) |
| `MAIL_PASSWORD` | Gmail App Password (optional) |

### Step 5 — Deploy
Click **Create Web Service**. Render builds and deploys automatically.

✅ Your app goes live at: `https://mindscape-XXXX.onrender.com`

> **Note:** Free Render instances spin down after 15 min of inactivity.
> First visit after idle takes ~30 seconds to wake up. Upgrade to Starter ($7/mo) to keep it always-on.

---

## 🔧 Environment Variables Reference

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | ✅ Yes | Flask session security. Generate: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_EMAIL` | Recommended | Your email — lets you access `/admin` to read journal entries |
| `ANTHROPIC_API_KEY` | Optional | Enables Lumina AI chatbot. Get from https://console.anthropic.com |
| `MAIL_USERNAME` | Optional | Gmail address for sending journal reply emails |
| `MAIL_PASSWORD` | Optional | Gmail App Password (not your Gmail password) |

---

## 📁 Project Structure

```
mindscape/
├── app.py              ← Everything (Flask app, routes, HTML templates)
├── requirements.txt    ← Python dependencies
├── Procfile            ← For Render/Railway/Heroku
├── runtime.txt         ← Python version
├── render.yaml         ← One-click Render config
├── .gitignore          ← Git ignore rules
├── .env.example        ← Environment variable template
└── README.md           ← This file
```

---

## 🛠️ Routes

| Route | Description |
|-------|-------------|
| `/` | Main game page |
| `/signup` | Create account |
| `/login` | Login |
| `/logout` | Logout |
| `/forgot-password` | Password reset request |
| `/reset-password/<token>` | Set new password |
| `/journal` | Write feelings (private) |
| `/my-journal` | View your entries + admin replies |
| `/contact` | Contact page |
| `/dashboard` | Stats, streaks, mood chart, artwork |
| `/admin` | Admin panel (ADMIN_EMAIL only) |
| `/art/<share_id>` | View shared artwork |
| `/api/score` | Save game score (POST) |
| `/api/leaderboard/<game>` | Top 10 scores (GET) |
| `/api/streak` | Streak data (GET) |
| `/api/mood-data` | 30-day mood data (GET) |
| `/api/chat` | Lumina AI chatbot (POST) |
| `/api/share-art` | Save + share artwork (POST) |
| `/manifest.json` | PWA manifest |

---

## 🔒 Notes

- **No payment system** — MindScape is completely free, forever.
- **Database** — SQLite (auto-created as `mindscape.db`). On Render free tier, use the disk mount configured in `render.yaml` so data persists across deploys.
- **Passwords** — Hashed with Werkzeug's `generate_password_hash` (PBKDF2-SHA256).
- **Admin access** — Set `ADMIN_EMAIL` to your email. Visit `/admin` when logged in with that email.

---

## 📞 Contact

- Email: mindscapeforyou@gmail.com
- Phone: +91 8354097765

---

*Built with 💙 for peaceful nights · You are worthy of rest*