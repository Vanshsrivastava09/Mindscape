"""
MindScape — Night Sanctuary  v3.0
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
8 NEW HIGH-IMPACT FEATURES ADDED:
  1. 🔊 Ambient Sound Engine  — rain/ocean/forest/cosmos loops per game
  2. 🔥 Daily Streak Tracker  — days-in-a-row, best streak, milestones
  3. 📧 Email on Journal Reply — auto-email user when admin replies
  4. 📊 Mood Analytics Chart   — 30-day mood history chart on dashboard
  5. 📱 PWA Support            — installable on phone homescreen
  6. 😴 Sleep Timer Mode       — auto-dim + stop after X minutes
  7. 🧘 Guided Meditation Game — 7th game, body scan visualisation
  8. 🎨 Share Artwork          — public link to share Mandala/Night Sky art

EXISTING FEATURES:
  - SQLite database (users, visits, payments, journal, artworks)
  - Unlimited free access — no paywall, no payment required
  - Sign-up / Login / Forgot password  |  Admin panel with journal replies
  - AI Chatbot (Lumina via Anthropic)  |  Contact page  |  Leaderboards

Run:
    pip install flask flask-sqlalchemy werkzeug anthropic flask-mail
    python app.py

Env vars:
    SECRET_KEY=...
    ANTHROPIC_API_KEY=sk-...
    ADMIN_EMAIL=you@example.com
    MAIL_USERNAME=you@gmail.com
    MAIL_PASSWORD=app-password
"""

from flask import (Flask, render_template_string, request,
                   redirect, url_for, session, jsonify, flash, send_file)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, date
import os, uuid, json, base64, io

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "mindscape-v3-secret-xK9z")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///mindscape.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Mail config (optional — for journal reply emails)
app.config["MAIL_SERVER"]   = "smtp.gmail.com"
app.config["MAIL_PORT"]     = 587
app.config["MAIL_USE_TLS"]  = True
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME", "")
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD", "")

db = SQLAlchemy(app)

FREE_VISITS   = 999999  # unlimited
ADMIN_EMAIL   = os.environ.get("ADMIN_EMAIL", "admin@mindscape.app")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CONTACT_EMAIL = "mindscapeforyou@gmail.com"
CONTACT_PHONE = "+91 8354097765"

# ── Models ───────────────────────────────────────────────────
class User(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    name         = db.Column(db.String(80), nullable=False)
    email        = db.Column(db.String(120), unique=True, nullable=False)
    password     = db.Column(db.String(256), nullable=False)
    created_on   = db.Column(db.DateTime, default=datetime.utcnow)
    # Streak fields
    current_streak = db.Column(db.Integer, default=0)
    best_streak    = db.Column(db.Integer, default=0)
    last_visit_date= db.Column(db.Date, nullable=True)
    total_days     = db.Column(db.Integer, default=0)
    reset_token    = db.Column(db.String(100), nullable=True)
    reset_expiry   = db.Column(db.DateTime, nullable=True)

class GuestVisit(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    guest_id     = db.Column(db.String(64), unique=True, nullable=False)
    visit_count  = db.Column(db.Integer, default=0)
    first_visit  = db.Column(db.DateTime, default=datetime.utcnow)
    last_visit   = db.Column(db.DateTime, default=datetime.utcnow)

class GameScore(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    guest_id     = db.Column(db.String(64), nullable=True)
    game         = db.Column(db.String(40), nullable=False)
    score        = db.Column(db.Integer, default=0)
    played_on    = db.Column(db.DateTime, default=datetime.utcnow)

class JournalEntry(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    guest_id     = db.Column(db.String(64), nullable=True)
    author_name  = db.Column(db.String(80), default="Anonymous")
    content      = db.Column(db.Text, nullable=False)
    mood         = db.Column(db.String(20), default="neutral")
    admin_reply  = db.Column(db.Text, nullable=True)
    created_on   = db.Column(db.DateTime, default=datetime.utcnow)
    replied_on   = db.Column(db.DateTime, nullable=True)

class SharedArtwork(db.Model):
    """Stores base64 canvas exports for public sharing."""
    id           = db.Column(db.Integer, primary_key=True)
    share_id     = db.Column(db.String(16), unique=True, nullable=False)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    author_name  = db.Column(db.String(80), default="Anonymous")
    art_type     = db.Column(db.String(20), default="mandala")  # mandala | nightsky
    image_data   = db.Column(db.Text, nullable=False)            # base64 PNG
    created_on   = db.Column(db.DateTime, default=datetime.utcnow)

# ── Helpers ──────────────────────────────────────────────────
def get_guest_id():
    if "guest_id" not in session:
        session["guest_id"] = str(uuid.uuid4())
    return session["guest_id"]

def get_or_create_guest():
    gid = get_guest_id()
    g = GuestVisit.query.filter_by(guest_id=gid).first()
    if not g:
        g = GuestVisit(guest_id=gid, visit_count=0)
        db.session.add(g); db.session.commit()
    return g

def bump_visit():
    u = current_user()
    if u:
        update_streak(u)
    g = get_or_create_guest()
    g.visit_count += 1
    g.last_visit = datetime.utcnow()
    db.session.commit()
    return g.visit_count, 0, False  # always unlocked

def update_streak(user):
    """Call once per day per user to maintain streak."""
    today = date.today()
    if user.last_visit_date == today:
        return  # already updated today
    if user.last_visit_date == today - timedelta(days=1):
        user.current_streak = (user.current_streak or 0) + 1
    else:
        user.current_streak = 1
    user.best_streak   = max(user.best_streak or 0, user.current_streak)
    user.last_visit_date = today
    user.total_days    = (user.total_days or 0) + 1
    db.session.commit()

def current_user():
    if "user_id" in session:
        return User.query.get(session["user_id"])
    return None

def is_admin():
    u = current_user()
    return u and u.email == ADMIN_EMAIL

def access_info():
    u = current_user()
    g = get_or_create_guest()
    return dict(visits_used=g.visit_count, visits_left=0, locked=False, user=u)

def send_reply_email(to_email, to_name, reply_text):
    """Send admin reply email via Flask-Mail (optional)."""
    if not app.config["MAIL_USERNAME"]:
        return
    try:
        from flask_mail import Mail, Message
        mail = Mail(app)
        msg = Message(
            subject="A message from MindScape 🌙",
            sender=app.config["MAIL_USERNAME"],
            recipients=[to_email]
        )
        msg.body = f"""Hi {to_name},

The MindScape team read your journal entry and wanted to reach out with a gentle reply:

"{reply_text}"

You are never alone in this sanctuary. 🌙

With care,
The MindScape Team
mindscapeforyou@gmail.com"""
        mail.send(msg)
    except Exception as e:
        print(f"Email send failed: {e}")

# ── Routes ───────────────────────────────────────────────────
@app.route("/")
def index():
    bump_visit()
    info = access_info()
    return render_template_string(MAIN_HTML, info=info)



@app.route("/signup", methods=["GET","POST"])
def signup():
    if request.method == "POST":
        name  = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        pw    = request.form.get("password","")
        if not name or not email or not pw:
            return render_template_string(AUTH_HTML, mode="signup",
                error="All fields are required.")
        if User.query.filter_by(email=email).first():
            return render_template_string(AUTH_HTML, mode="signup",
                error="Email already registered.")
        u = User(name=name, email=email, password=generate_password_hash(pw))
        db.session.add(u); db.session.commit()
        session["user_id"] = u.id
        flash("Welcome to MindScape, " + name + "! ✨")
        return redirect(url_for("index"))
    return render_template_string(AUTH_HTML, mode="signup", error=None)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        pw    = request.form.get("password","")
        u = User.query.filter_by(email=email).first()
        if not u or not check_password_hash(u.password, pw):
            return render_template_string(AUTH_HTML, mode="login",
                error="Invalid email or password.")
        session["user_id"] = u.id
        flash("Welcome back, " + u.name + "! 🌙")
        return redirect(url_for("index"))
    return render_template_string(AUTH_HTML, mode="login", error=None)

@app.route("/logout")
def logout():
    session.pop("user_id", None)
    return redirect(url_for("index"))

@app.route("/forgot-password", methods=["GET","POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        u = User.query.filter_by(email=email).first()
        msg = "If that email exists, a reset link has been sent."
        if u:
            token = str(uuid.uuid4())
            u.reset_token  = token
            u.reset_expiry = datetime.utcnow() + timedelta(hours=1)
            db.session.commit()
            reset_url = url_for("reset_password", token=token, _external=True)
            try:
                if app.config["MAIL_USERNAME"]:
                    from flask_mail import Mail, Message
                    mail = Mail(app)
                    m = Message("Reset your MindScape password 🌙",
                                sender=app.config["MAIL_USERNAME"], recipients=[email])
                    m.body = f"Click this link to reset your password (expires in 1 hour):\n\n{reset_url}\n\nIf you didn't request this, ignore this email."
                    mail.send(m)
                else:
                    msg = f"[DEV MODE] Reset link: {reset_url}"
            except Exception as e:
                msg = f"[DEV MODE] Reset link: {reset_url}"
        return render_template_string(AUTH_HTML, mode="forgot", error=None,
                                      success=msg)
    return render_template_string(AUTH_HTML, mode="forgot", error=None,
                                  success=None)

@app.route("/reset-password/<token>", methods=["GET","POST"])
def reset_password(token):
    u = User.query.filter_by(reset_token=token).first()
    if not u or (u.reset_expiry and u.reset_expiry < datetime.utcnow()):
        return render_template_string(AUTH_HTML, mode="reset_invalid",
                                      error="Link expired or invalid.")
    if request.method == "POST":
        pw = request.form.get("password","")
        if len(pw) < 6:
            return render_template_string(AUTH_HTML, mode="reset", token=token,
                error="Password must be at least 6 characters.")
        u.password    = generate_password_hash(pw)
        u.reset_token = None; u.reset_expiry = None
        db.session.commit()
        flash("Password reset! Please log in. 🌙")
        return redirect(url_for("login"))
    return render_template_string(AUTH_HTML, mode="reset", token=token,
                                  error=None)

# /pay removed — no payment needed

# ── Score & Leaderboard ───────────────────────────────────────
@app.route("/api/score", methods=["POST"])
def save_score():
    data  = request.get_json(silent=True) or {}
    game  = data.get("game","")
    score = int(data.get("score", 0))
    u = current_user()
    gs = GameScore(user_id=u.id if u else None,
                   guest_id=None if u else get_guest_id(),
                   game=game, score=score)
    db.session.add(gs); db.session.commit()
    return jsonify(status="ok", score=score)

@app.route("/api/leaderboard/<game>")
def leaderboard(game):
    rows = (GameScore.query.filter_by(game=game)
            .order_by(GameScore.score.desc()).limit(10).all())
    data = []
    for r in rows:
        uname = "Guest"
        if r.user_id:
            uu = User.query.get(r.user_id)
            if uu: uname = uu.name
        data.append({"name": uname, "score": r.score,
                     "date": r.played_on.strftime("%d %b")})
    return jsonify(data)

# ── Streak API ────────────────────────────────────────────────
@app.route("/api/streak")
def get_streak():
    u = current_user()
    if not u:
        return jsonify(streak=0, best=0, total=0, milestone=None)
    milestones = {3:"3 days",7:"1 week",14:"2 weeks",30:"1 month",
                  60:"2 months",100:"100 days",365:"1 year"}
    milestone = milestones.get(u.current_streak)
    return jsonify(streak=u.current_streak or 0,
                   best=u.best_streak or 0,
                   total=u.total_days or 0,
                   milestone=milestone)

# ── Mood analytics ────────────────────────────────────────────
@app.route("/api/mood-data")
def mood_data():
    u = current_user()
    if not u:
        return jsonify([])
    since = datetime.utcnow() - timedelta(days=30)
    entries = (JournalEntry.query
               .filter_by(user_id=u.id)
               .filter(JournalEntry.created_on >= since)
               .order_by(JournalEntry.created_on.asc()).all())
    mood_score = {"hopeful":5,"grateful":5,"neutral":3,"numb":2,
                  "lonely":2,"anxious":1,"sad":1,"overwhelmed":1}
    data = [{"date": e.created_on.strftime("%d %b"),
             "mood": e.mood,
             "score": mood_score.get(e.mood, 3)} for e in entries]
    return jsonify(data)

# ── AI Chatbot ────────────────────────────────────────────────
@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])
    if not messages:
        return jsonify(error="No messages"), 400
    if not ANTHROPIC_KEY:
        return jsonify(reply="The AI chatbot needs ANTHROPIC_API_KEY set. For now: you are worthy of rest, and every difficult night passes. 🌙")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=ANTHROPIC_KEY)
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=500,
            system="""You are Lumina, a compassionate AI companion for MindScape — a mental wellness night sanctuary.
- Listen with deep empathy, no judgment
- Help process feelings gently
- Suggest MindScape activities when relevant (Cosmic Breath, Star Catcher, Sacred Mandala, Zen Bubbles, Night Sky Paint, Affirmation Cards, Guided Meditation)
- Keep responses warm, 2-4 sentences, supportive
- Use occasional gentle emoji (🌙✨🌿) but sparingly
- Never diagnose; suggest professional help gently when needed
- You are a caring companion, not a therapist""",
            messages=messages
        )
        return jsonify(reply=response.content[0].text)
    except Exception as e:
        return jsonify(reply="I'm having trouble connecting right now. Whatever you're feeling is valid. Take a slow breath. 🌙")

# ── Journal ───────────────────────────────────────────────────
@app.route("/journal", methods=["GET","POST"])
def journal():
    u = current_user()
    if request.method == "POST":
        content = request.form.get("content","").strip()
        mood    = request.form.get("mood","neutral")
        name    = request.form.get("author_name", u.name if u else "Anonymous").strip()
        if not content:
            return render_template_string(JOURNAL_HTML, user=u,
                error="Please write something before submitting.", success=False)
        entry = JournalEntry(user_id=u.id if u else None,
                             guest_id=None if u else get_guest_id(),
                             author_name=name or "Anonymous",
                             content=content, mood=mood)
        db.session.add(entry); db.session.commit()
        return render_template_string(JOURNAL_HTML, user=u, error=None, success=True)
    return render_template_string(JOURNAL_HTML, user=u, error=None, success=False)

@app.route("/my-journal")
def my_journal():
    u = current_user()
    if not u:
        return redirect(url_for("login"))
    entries = JournalEntry.query.filter_by(user_id=u.id)\
              .order_by(JournalEntry.created_on.desc()).all()
    return render_template_string(MY_JOURNAL_HTML, user=u, entries=entries)

# ── Artwork sharing ───────────────────────────────────────────
@app.route("/api/share-art", methods=["POST"])
def share_art():
    data     = request.get_json(silent=True) or {}
    art_type = data.get("type","mandala")
    img_data = data.get("image","")  # base64 PNG
    if not img_data:
        return jsonify(error="No image data"), 400
    u = current_user()
    share_id = str(uuid.uuid4())[:8]
    art = SharedArtwork(share_id=share_id,
                        user_id=u.id if u else None,
                        author_name=u.name if u else "Anonymous",
                        art_type=art_type,
                        image_data=img_data)
    db.session.add(art); db.session.commit()
    return jsonify(share_id=share_id,
                   url=url_for("view_art", share_id=share_id, _external=True))

@app.route("/art/<share_id>")
def view_art(share_id):
    art = SharedArtwork.query.filter_by(share_id=share_id).first_or_404()
    return render_template_string(ART_VIEW_HTML, art=art)

# ── Contact ───────────────────────────────────────────────────
@app.route("/contact")
def contact():
    u = current_user()
    return render_template_string(CONTACT_HTML, user=u,
                                  email=CONTACT_EMAIL, phone=CONTACT_PHONE)

# ── Dashboard ─────────────────────────────────────────────────
@app.route("/dashboard")
def dashboard():
    u = current_user()
    if not u:
        return redirect(url_for("login"))
    scores = (GameScore.query.filter_by(user_id=u.id)
              .order_by(GameScore.played_on.desc()).limit(20).all())
    artworks = SharedArtwork.query.filter_by(user_id=u.id)\
               .order_by(SharedArtwork.created_on.desc()).limit(6).all()
    return render_template_string(DASHBOARD_HTML, user=u, scores=scores,
                                  artworks=artworks)

# ── Admin Panel ───────────────────────────────────────────────
@app.route("/admin")
def admin():
    if not is_admin():
        return redirect(url_for("index"))
    entries = JournalEntry.query.order_by(JournalEntry.created_on.desc()).all()
    users   = User.query.order_by(User.created_on.desc()).all()
    return render_template_string(ADMIN_HTML, entries=entries,
                                  users=users, user=current_user())

@app.route("/admin/reply/<int:entry_id>", methods=["POST"])
def admin_reply(entry_id):
    if not is_admin():
        return redirect(url_for("index"))
    entry = JournalEntry.query.get_or_404(entry_id)
    reply = request.form.get("reply","").strip()
    if reply:
        entry.admin_reply = reply
        entry.replied_on  = datetime.utcnow()
        db.session.commit()
        # Send email notification if user is registered
        if entry.user_id:
            uu = User.query.get(entry.user_id)
            if uu:
                send_reply_email(uu.email, uu.name, reply)
    return redirect(url_for("admin"))

# ════════════════════════════════════════════════════════════
#  SHARED BASE CSS + CURSOR JS
# ════════════════════════════════════════════════════════════
BASE_CSS = """
<link href="https://fonts.googleapis.com/css2?family=Cinzel+Decorative:wght@400;700&family=Raleway:wght@200;300;400;500&family=Orbitron:wght@300;400;700&display=swap" rel="stylesheet">
<style>
:root{--deep:#020510;--aurora1:#4af7c4;--aurora2:#7b6bff;--aurora3:#ff6bdb;--gold:#ffd380;--glass:rgba(255,255,255,0.04);--border:rgba(255,255,255,0.07);}
*{margin:0;padding:0;box-sizing:border-box;}
body{background:var(--deep);color:#e8f4ff;font-family:'Raleway',sans-serif;min-height:100vh;overflow-x:hidden;}
#cursor{position:fixed;width:12px;height:12px;border-radius:50%;background:var(--aurora1);pointer-events:none;z-index:9999;transform:translate(-50%,-50%);box-shadow:0 0 12px var(--aurora1),0 0 30px rgba(74,247,196,0.4);mix-blend-mode:screen;transition:transform .1s;}
#cursor-ring{position:fixed;width:32px;height:32px;border-radius:50%;border:1px solid rgba(74,247,196,0.35);pointer-events:none;z-index:9998;transform:translate(-50%,-50%);transition:all 0.14s ease;}
#stars-bg{position:fixed;top:0;left:0;width:100%;height:100%;z-index:0;pointer-events:none;}
.aurora{position:fixed;width:600px;height:300px;border-radius:50%;filter:blur(90px);opacity:0.13;pointer-events:none;z-index:1;animation:aurora-drift 14s ease-in-out infinite;}
.aurora1{background:radial-gradient(ellipse,#4af7c4,transparent);top:-120px;left:-120px;}
.aurora2{background:radial-gradient(ellipse,#7b6bff,transparent);bottom:-100px;right:-100px;animation-delay:-7s;}
.aurora3{background:radial-gradient(ellipse,#ff6bdb,transparent);top:40%;left:25%;animation-delay:-3.5s;}
@keyframes aurora-drift{0%,100%{transform:translate(0,0) scale(1);}33%{transform:translate(50px,-30px) scale(1.08);}66%{transform:translate(-30px,50px) scale(0.95);}}
.wrap{position:relative;z-index:10;min-height:100vh;}
.nav{display:flex;align-items:center;justify-content:space-between;padding:14px 32px;border-bottom:1px solid var(--border);backdrop-filter:blur(14px);position:sticky;top:0;z-index:200;background:rgba(2,5,16,0.75);}
.nav-brand{font-family:'Cinzel Decorative',cursive;font-size:1.2rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;text-decoration:none;}
.nav-links{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}
.nav-btn{padding:6px 16px;border-radius:100px;border:1px solid var(--border);background:var(--glass);color:rgba(255,255,255,0.65);font-size:0.76rem;cursor:pointer;transition:all .22s;text-decoration:none;font-family:'Raleway';}
.nav-btn:hover{background:rgba(255,255,255,0.1);color:#fff;}
.nav-btn.primary{background:linear-gradient(135deg,var(--aurora1),var(--aurora2));color:#000;font-weight:700;border:none;}
.visit-badge{font-family:'Orbitron';font-size:0.66rem;color:var(--aurora1);background:rgba(74,247,196,0.08);border:1px solid rgba(74,247,196,0.18);padding:4px 11px;border-radius:100px;}
.flash{background:linear-gradient(135deg,rgba(74,247,196,0.12),rgba(123,107,255,0.08));border:1px solid rgba(74,247,196,0.18);padding:10px 20px;border-radius:12px;text-align:center;margin:12px 32px;font-size:0.84rem;color:var(--aurora1);}
</style>
"""

CURSOR_JS = """
<script>
(function(){
  const c=document.getElementById('cursor'),r=document.getElementById('cursor-ring');
  if(!c||!r)return;
  let mx=innerWidth/2,my=innerHeight/2,rx=mx,ry=my;
  document.addEventListener('mousemove',e=>{mx=e.clientX;my=e.clientY;c.style.left=mx+'px';c.style.top=my+'px';});
  (function loop(){rx+=(mx-rx)*.13;ry+=(my-ry)*.13;r.style.left=rx+'px';r.style.top=ry+'px';requestAnimationFrame(loop);})();
  const sc=document.getElementById('stars-bg');
  if(!sc)return;
  const sx=sc.getContext('2d');
  let stars=[];
  function initS(){sc.width=innerWidth;sc.height=innerHeight;stars=[];for(let i=0;i<200;i++)stars.push({x:Math.random()*sc.width,y:Math.random()*sc.height,r:Math.random()*1.3+0.2,a:Math.random(),s:Math.random()*0.25+0.04,p:Math.random()*6.28});}
  function drawS(t){sx.clearRect(0,0,sc.width,sc.height);stars.forEach(s=>{const a=s.a*(0.5+0.5*Math.sin(t*s.s+s.p));sx.beginPath();sx.arc(s.x,s.y,s.r,0,6.28);sx.fillStyle=`rgba(232,244,255,${a})`;sx.shadowBlur=s.r>1?6:0;sx.shadowColor='#e8f4ff';sx.fill();});sx.shadowBlur=0;}
  let t0=Date.now();(function L(){drawS((Date.now()-t0)/1000);requestAnimationFrame(L);})();
  window.addEventListener('resize',initS);initS();
})();
</script>
"""

# ════════════════════════════════════════
#  MAIN PAGE  (all 8 new features wired in)
# ════════════════════════════════════════
MAIN_HTML = BASE_CSS + """
<title>MindScape — Night Sanctuary</title>
<!-- PWA manifest -->
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#020510">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<style>
body{cursor:none;}
*{cursor:none!important;}
@keyframes brand-pulse{0%,100%{filter:drop-shadow(0 0 18px rgba(74,247,196,0.5));}50%{filter:drop-shadow(0 0 36px rgba(123,107,255,0.7));}}
.brand{font-family:'Cinzel Decorative',cursive;font-size:clamp(1.8rem,4.5vw,3.4rem);background:linear-gradient(135deg,var(--aurora1),var(--aurora2),var(--aurora3));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;animation:brand-pulse 4s ease-in-out infinite;}
.tagline{font-size:.82rem;font-weight:300;letter-spacing:.28em;color:rgba(255,255,255,.36);margin-top:6px;text-transform:uppercase;}
/* ── STREAK BANNER ── */
.streak-banner{display:flex;align-items:center;justify-content:center;gap:20px;padding:10px 32px;background:linear-gradient(135deg,rgba(255,211,128,.06),rgba(74,247,196,.06));border-bottom:1px solid rgba(255,211,128,.1);font-size:.78rem;}
.streak-item{display:flex;align-items:center;gap:7px;color:rgba(255,255,255,.55);}
.streak-num{font-family:'Orbitron';font-size:1rem;color:var(--gold);}
.streak-fire{font-size:1.1rem;}
.milestone-pop{position:fixed;top:80px;left:50%;transform:translateX(-50%);z-index:3000;background:linear-gradient(135deg,rgba(255,211,128,.18),rgba(74,247,196,.12));border:1px solid rgba(255,211,128,.4);border-radius:16px;padding:16px 28px;text-align:center;backdrop-filter:blur(20px);animation:pop-in .5s cubic-bezier(.23,1,.32,1),pop-out 0.4s 3.6s forwards;pointer-events:none;}
@keyframes pop-in{from{opacity:0;transform:translateX(-50%) scale(.8) translateY(-20px);}to{opacity:1;transform:translateX(-50%) scale(1) translateY(0);}}
@keyframes pop-out{to{opacity:0;transform:translateX(-50%) translateY(-30px);}}
/* ── SLEEP TIMER ── */
.sleep-timer-btn{padding:5px 14px;border-radius:100px;border:1px solid rgba(123,107,255,.3);background:rgba(123,107,255,.08);color:rgba(123,107,255,.8);font-size:.72rem;cursor:pointer;}
.sleep-timer-btn.active{background:rgba(123,107,255,.25);color:var(--aurora2);border-color:var(--aurora2);}
#sleep-overlay{display:none;position:fixed;inset:0;z-index:5000;background:rgba(1,2,8,.92);align-items:center;justify-content:center;flex-direction:column;gap:16px;}
#sleep-overlay.show{display:flex;}
/* ── SOUND CONTROL ── */
.sound-bar{display:flex;align-items:center;gap:10px;padding:8px 32px;background:rgba(255,255,255,.02);border-bottom:1px solid var(--border);font-size:.75rem;color:rgba(255,255,255,.4);}
.sound-btn{padding:4px 14px;border-radius:100px;border:1px solid var(--border);background:var(--glass);color:rgba(255,255,255,.5);font-size:.72rem;cursor:pointer;transition:all .2s;}
.sound-btn.active{background:rgba(74,247,196,.12);border-color:rgba(74,247,196,.3);color:var(--aurora1);}
.vol-slider{-webkit-appearance:none;appearance:none;width:80px;height:3px;border-radius:2px;background:rgba(255,255,255,.15);outline:none;}
.vol-slider::-webkit-slider-thumb{-webkit-appearance:none;width:12px;height:12px;border-radius:50%;background:var(--aurora1);cursor:pointer;}
/* ── GAMES GRID ── */
.games-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(285px,1fr));gap:18px;padding:0 32px 50px;max-width:1360px;margin:0 auto;}
.game-card{position:relative;border-radius:20px;overflow:hidden;transition:transform .32s cubic-bezier(.23,1,.32,1),box-shadow .32s;background:var(--glass);border:1px solid var(--border);}
.game-card:hover{transform:translateY(-6px) scale(1.007);box-shadow:0 18px 55px rgba(0,0,0,.5);}
.card-cv{position:relative;height:185px;overflow:hidden;pointer-events:none;}
.card-cv canvas{width:100%;height:100%;display:block;}
.card-ov{position:absolute;inset:0;background:linear-gradient(to bottom,transparent 35%,rgba(2,5,16,.97) 100%);}
.card-body{padding:16px 18px 20px;}
.card-tag{font-size:.6rem;letter-spacing:.32em;text-transform:uppercase;color:var(--c1);margin-bottom:4px;font-family:'Orbitron',monospace;opacity:.8;}
.card-title{font-family:'Cinzel Decorative',cursive;font-size:1.08rem;margin-bottom:4px;color:#fff;}
.card-desc{font-size:.76rem;font-weight:300;line-height:1.6;color:rgba(255,255,255,.44);margin-bottom:12px;}
.card-btn{display:inline-flex;align-items:center;gap:6px;padding:8px 20px;border-radius:100px;background:linear-gradient(135deg,var(--c1),var(--c2));color:#000;font-weight:700;font-size:.76rem;border:none;transition:transform .22s;position:relative;z-index:5;}
.card-btn:hover{transform:scale(1.06);}
/* ── MODAL ── */
.modal-bd{display:none;position:fixed;inset:0;z-index:2000;background:rgba(2,5,16,.88);backdrop-filter:blur(18px);align-items:center;justify-content:center;padding:14px;}
.modal-bd.open{display:flex;}
.modal{background:linear-gradient(135deg,rgba(10,22,52,.97),rgba(4,10,24,.99));border:1px solid var(--border);border-radius:24px;width:100%;max-width:800px;max-height:92vh;overflow:hidden;position:relative;box-shadow:0 40px 120px rgba(0,0,0,.85);animation:modalIn .32s cubic-bezier(.23,1,.32,1);}
@keyframes modalIn{from{opacity:0;transform:scale(.94) translateY(14px);}to{opacity:1;transform:scale(1) translateY(0);}}
.modal-close{position:absolute;top:11px;right:13px;z-index:10;background:rgba(255,255,255,.1);border:2px solid rgba(255,255,255,.15);border-radius:50%;width:36px;height:36px;display:flex;align-items:center;justify-content:center;color:#fff;font-size:1rem;transition:all .2s;}
.modal-close:hover{background:rgba(255,255,255,.2);}
.modal-in{padding:26px 30px 30px;overflow-y:auto;max-height:92vh;}
.modal-title{font-family:'Cinzel Decorative',cursive;font-size:1.35rem;margin-bottom:3px;color:#fff;}
.modal-sub{font-size:.76rem;color:rgba(255,255,255,.33);margin-bottom:18px;}
#game-area{width:100%;display:flex;flex-direction:column;align-items:center;gap:12px;padding:2px 0;}
.lb-table{width:100%;border-collapse:collapse;margin-top:12px;font-size:.76rem;}
.lb-table th{color:var(--aurora1);font-family:'Orbitron';font-size:.6rem;letter-spacing:.16em;padding:6px 9px;border-bottom:1px solid var(--border);text-align:left;}
.lb-table td{padding:5px 9px;border-bottom:1px solid rgba(255,255,255,.03);color:rgba(255,255,255,.62);}
.lb-table tr:first-child td{color:var(--gold);}
/* ── GAME STYLES ── */
.hud{display:flex;gap:22px;font-family:'Orbitron';font-size:.78rem;color:rgba(255,255,255,.52);}
.hud span{color:var(--aurora2);}
.g-btn{padding:9px 26px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));border:none;color:#000;font-weight:700;font-size:.83rem;}
.g-btn2{padding:8px 22px;border-radius:100px;background:linear-gradient(135deg,var(--aurora2),var(--aurora3));border:none;color:#fff;font-weight:600;font-size:.78rem;}
canvas.gc{border-radius:12px;display:block;background:#02040e;}
.breath-ring{width:195px;height:195px;border-radius:50%;background:radial-gradient(circle at 40% 40%,rgba(74,247,196,.23),rgba(74,247,196,.03) 60%,transparent);border:2px solid rgba(74,247,196,.32);display:flex;align-items:center;justify-content:center;box-shadow:0 0 32px rgba(74,247,196,.16);transition:transform 4s ease-in-out,box-shadow 4s ease-in-out;}
.breath-ring.inhale{transform:scale(1.38);box-shadow:0 0 65px rgba(74,247,196,.48);}
.breath-ring.exhale{transform:scale(1);box-shadow:0 0 16px rgba(74,247,196,.1);}
.b-count{font-family:'Orbitron';font-size:2.1rem;color:#fff;text-align:center;}
.b-phase{font-size:.63rem;letter-spacing:.26em;color:rgba(255,255,255,.36);text-transform:uppercase;margin-top:2px;}
.cs-row{display:flex;gap:7px;flex-wrap:wrap;justify-content:center;}
.csw{width:24px;height:24px;border-radius:50%;border:2px solid transparent;transition:all .18s;}
.csw:hover,.csw.active{transform:scale(1.3);border-color:#fff;}
.mc-btn{padding:6px 16px;border-radius:100px;border:1px solid rgba(255,255,255,.11);background:rgba(255,255,255,.04);color:rgba(255,255,255,.62);font-size:.74rem;transition:all .22s;}
.mc-btn:hover{background:rgba(255,107,219,.1);border-color:var(--aurora3);color:var(--aurora3);}
.affirm-wrap{perspective:800px;width:100%;max-width:370px;height:215px;}
.affirm-card{width:100%;height:100%;position:relative;transform-style:preserve-3d;transition:transform .62s cubic-bezier(.23,1,.32,1);border-radius:15px;}
.affirm-card.flipped{transform:rotateY(180deg);}
.affirm-face{position:absolute;inset:0;border-radius:15px;backface-visibility:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;text-align:center;}
.af-front{background:linear-gradient(135deg,rgba(74,247,196,.07),rgba(123,107,255,.09));border:1px solid rgba(74,247,196,.12);}
.af-back{background:linear-gradient(135deg,rgba(123,107,255,.09),rgba(255,107,219,.06));border:1px solid rgba(255,107,219,.12);transform:rotateY(180deg);}
.af-icon{font-size:1.9rem;margin-bottom:8px;}
.af-text{font-size:.96rem;font-weight:300;line-height:1.52;color:rgba(255,255,255,.86);}
.af-hint{font-size:.65rem;color:rgba(255,255,255,.26);margin-top:9px;letter-spacing:.16em;text-transform:uppercase;}
.ap-row{display:flex;gap:5px;flex-wrap:wrap;justify-content:center;}
.ap-dot{width:6px;height:6px;border-radius:50%;background:rgba(255,255,255,.12);transition:all .25s;}
.ap-dot.done{background:var(--aurora1);box-shadow:0 0 6px var(--aurora1);}
/* ── MEDITATION GAME ── */
#meditation-game{display:flex;flex-direction:column;align-items:center;gap:14px;width:100%;}
.med-text-area{width:100%;max-width:520px;min-height:180px;background:rgba(255,255,255,.03);border:1px solid var(--border);border-radius:16px;padding:24px;text-align:center;position:relative;overflow:hidden;}
.med-line{font-size:1rem;font-weight:300;line-height:1.8;color:rgba(255,255,255,.7);opacity:0;transition:opacity 1.5s ease;position:absolute;left:0;right:0;top:50%;transform:translateY(-50%);padding:0 24px;}
.med-line.show{opacity:1;position:relative;transform:none;top:auto;}
.med-progress{width:200px;height:3px;background:rgba(255,255,255,.1);border-radius:2px;overflow:hidden;}
.med-progress-fill{height:100%;background:linear-gradient(90deg,var(--aurora1),var(--aurora2));width:0%;transition:width .5s;}
/* ── SHARE BUTTON ── */
.share-btn{padding:7px 18px;border-radius:100px;background:linear-gradient(135deg,rgba(255,211,128,.2),rgba(255,107,219,.15));border:1px solid rgba(255,211,128,.3);color:var(--gold);font-size:.76rem;cursor:pointer;transition:all .25s;display:flex;align-items:center;gap:6px;}
.share-btn:hover{transform:scale(1.05);background:linear-gradient(135deg,rgba(255,211,128,.3),rgba(255,107,219,.22));}
.share-toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:rgba(13,27,62,.98);border:1px solid rgba(74,247,196,.3);border-radius:12px;padding:12px 22px;font-size:.82rem;color:var(--aurora1);z-index:9000;opacity:0;transition:opacity .3s;pointer-events:none;}
.share-toast.show{opacity:1;}
/* ── CHAT ── */
.chat-msg{max-width:84%;padding:9px 14px;border-radius:14px;font-size:.82rem;line-height:1.52;}
.chat-msg.bot{align-self:flex-start;background:rgba(74,247,196,.07);border:1px solid rgba(74,247,196,.13);color:rgba(255,255,255,.86);}
.chat-msg.user{align-self:flex-end;background:rgba(123,107,255,.13);border:1px solid rgba(123,107,255,.22);color:rgba(255,255,255,.86);}
.chat-msg.typing{align-self:flex-start;opacity:.45;font-style:italic;font-size:.78rem;}
.features-bar{display:flex;gap:7px;justify-content:center;flex-wrap:wrap;padding:0 32px 18px;}
.feat-pill{padding:6px 18px;border-radius:100px;border:1px solid var(--border);background:var(--glass);color:rgba(255,255,255,.48);font-size:.73rem;text-decoration:none;transition:all .22s;}
.feat-pill:hover{border-color:rgba(74,247,196,.28);color:var(--aurora1);background:rgba(74,247,196,.04);}
@keyframes particle-float{0%{transform:translateY(100vh) translateX(0) scale(0);opacity:0;}10%{opacity:.6;}90%{opacity:.6;}100%{transform:translateY(-100px) translateX(var(--dx)) scale(1);opacity:0;}}
</style>
</head>
<body>
<div id="cursor"></div>
<div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div>
<div class="aurora aurora2"></div>
<div class="aurora aurora3"></div>

<!-- Sleep overlay -->
<div id="sleep-overlay">
  <div style="font-size:3rem">🌙</div>
  <div style="font-family:'Cinzel Decorative',cursive;font-size:1.4rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;">Sleep well</div>
  <div style="font-size:.85rem;color:rgba(255,255,255,.35);margin-top:6px;">Your sanctuary will be here when you wake.</div>
  <button onclick="cancelSleep()" style="margin-top:18px;padding:10px 28px;border-radius:100px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.15);color:rgba(255,255,255,.6);cursor:pointer;font-size:.82rem;">I'm still awake</button>
</div>

<!-- Share toast -->
<div class="share-toast" id="share-toast"></div>

<div class="wrap">
  <nav class="nav">
    <a href="/" class="nav-brand">MindScape</a>
    <div class="nav-links">
      {% if info.user %}
        <span class="visit-badge">✦ {{ info.user.name }}</span>
        <a href="/my-journal" class="nav-btn">Journal</a>
        <a href="/dashboard" class="nav-btn">Stats</a>
        <a href="/logout" class="nav-btn">Logout</a>
      {% else %}
        <a href="/login" class="nav-btn">Login</a>
        <a href="/signup" class="nav-btn primary">Sign Up Free</a>
      {% endif %}
      <button class="sleep-timer-btn" id="sleep-btn" onclick="toggleSleepMenu()">😴 Timer</button>
    </div>
  </nav>

  {% if info.user %}
  <div class="streak-banner" id="streak-banner" style="display:none">
    <div class="streak-item"><span class="streak-fire">🔥</span><span class="streak-num" id="s-streak">0</span><span>day streak</span></div>
    <div class="streak-item">⭐ Best: <span class="streak-num" id="s-best">0</span></div>
    <div class="streak-item">📅 Total days: <span class="streak-num" id="s-total">0</span></div>
  </div>
  {% endif %}

  <!-- Sound bar -->
  <div class="sound-bar">
    <span>🎵 Ambient:</span>
    <button class="sound-btn" data-sound="rain" onclick="toggleSound('rain',this)">🌧 Rain</button>
    <button class="sound-btn" data-sound="ocean" onclick="toggleSound('ocean',this)">🌊 Ocean</button>
    <button class="sound-btn" data-sound="forest" onclick="toggleSound('forest',this)">🌿 Forest</button>
    <button class="sound-btn" data-sound="cosmos" onclick="toggleSound('cosmos',this)">✨ Cosmos</button>
    <input type="range" class="vol-slider" id="vol-slider" min="0" max="1" step="0.05" value="0.35" oninput="setVolume(this.value)">
    <span id="vol-pct" style="font-size:.7rem;color:rgba(255,255,255,.35);font-family:'Orbitron'">35%</span>
  </div>

  {% with messages = get_flashed_messages() %}
    {% if messages %}{% for msg in messages %}<div class="flash">{{ msg }}</div>{% endfor %}{% endif %}
  {% endwith %}

  <header style="text-align:center;padding:40px 20px 18px">
    <div class="brand">MindScape</div>
    <div class="tagline">Your Night Sanctuary · Calm · Breathe · Play</div>
  </header>

  <div class="features-bar">
    <a href="/journal" class="feat-pill">✍️ Write Your Feelings</a>
    <a href="javascript:void(0)" class="feat-pill" id="chatbot-open-btn">🤖 Lumina AI</a>
    <a href="/contact" class="feat-pill">📬 Contact Us</a>
    {% if info.user %}<a href="/my-journal" class="feat-pill">📖 My Journal</a>{% endif %}
    <a href="javascript:void(0)" class="feat-pill" onclick="promptInstall()">📱 Install App</a>
  </div>

  <div style="text-align:center;padding:0 20px 20px;font-family:'Orbitron';font-size:.66rem;letter-spacing:.36em;color:rgba(255,255,255,.16);text-transform:uppercase">✦ Choose Your Calm ✦</div>

  <div class="games-grid">
    {% set cards = [
      ('breathing','Anxiety Relief','Cosmic Breath','Guided 4-7-8 breathing with a living nebula. Dissolve anxiety one breath at a time.','#4af7c4','#7b6bff','Begin'),
      ('starcatch','Focus & Flow','Star Catcher','Guide falling stars to safety. Quiets overthinking through gentle present-moment focus.','#7b6bff','#ff6bdb','Play'),
      ('mandala','Creative Therapy','Sacred Mandala','Draw 12-axis symmetrical sacred geometry. Pure mindfulness through cosmic art.','#ff6bdb','#ffd380','Create'),
      ('zen','Stress Pop','Zen Bubbles','Pop luminous floating bubbles carrying calming words. Each pop releases tension.','#4af7c4','#ffd380','Pop'),
      ('nightsky','Expressive Art','Night Sky Paint','Move your mouse to leave glowing trails of nebulae and star clusters.','#ffd380','#ff6bdb','Paint'),
      ('affirm','Self-Love','Affirmation Cards','Discover powerful affirmations in glowing cosmic cards. Reprogram your inner voice.','#7b6bff','#4af7c4','Reveal'),
      ('meditation','Guided Journey','Guided Meditation','A gentle body scan & visualisation journey. Let go of the day, breath by breath.','#4af7c4','#ff6bdb','Begin')
    ] %}
    {% for id,tag,title,desc,c1,c2,btn_txt in cards %}
    <div class="game-card" style="--c1:{{c1}};--c2:{{c2}}">
      <div class="card-cv">
        <canvas id="prev-{{id}}" width="360" height="185"></canvas>
        <div class="card-ov"></div>
      </div>
      <div class="card-body">
        <div class="card-tag">{{tag}}</div>
        <div class="card-title">{{title}}</div>
        <div class="card-desc">{{desc}}</div>
        <button class="card-btn" style="background:linear-gradient(135deg,{{c1}},{{c2}})" onclick="openGame('{{id}}')">▶ {{btn_txt}}</button>
      </div>
    </div>
    {% endfor %}
  </div>
  <footer style="text-align:center;padding:22px;font-size:.68rem;color:rgba(255,255,255,.12);letter-spacing:.16em;border-top:1px solid var(--border)">✦ MindScape v3.0 — Crafted for peaceful nights ✦</footer>
</div>

<!-- Game Modal -->
<div class="modal-bd" id="modal-bd">
  <div class="modal">
    <button class="modal-close" id="modal-close-btn">✕</button>
    <div class="modal-in">
      <div class="modal-title" id="modal-title"></div>
      <div class="modal-sub" id="modal-sub"></div>
      <div id="game-area"></div>
      <div id="lb-area" style="margin-top:14px;"></div>
    </div>
  </div>
</div>

<!-- Chatbot Modal -->
<div class="modal-bd" id="chatbot-bd">
  <div class="modal" style="max-width:500px;">
    <button class="modal-close" id="chatbot-close-btn">✕</button>
    <div class="modal-in" style="display:flex;flex-direction:column;height:76vh;max-height:540px;">
      <div class="modal-title">🌙 Lumina</div>
      <div class="modal-sub" style="margin-bottom:12px;">Your AI Companion — here to listen, always</div>
      <div id="chat-messages" style="flex:1;overflow-y:auto;display:flex;flex-direction:column;gap:9px;padding:3px 1px;margin-bottom:10px;scroll-behavior:smooth;">
        <div class="chat-msg bot">Hi, I'm Lumina ✨ I'm here with you. How are you feeling right now?</div>
      </div>
      <div style="display:flex;gap:7px;">
        <input id="chat-input" placeholder="Share what's on your mind..." style="flex:1;background:rgba(255,255,255,.05);border:1px solid var(--border);border-radius:100px;padding:9px 16px;color:#fff;font-family:'Raleway';font-size:.83rem;outline:none;">
        <button id="chat-send-btn" style="padding:9px 18px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));border:none;color:#000;font-weight:700;font-size:.78rem;">Send</button>
      </div>
    </div>
  </div>
</div>

<!-- Sleep timer menu -->
<div id="sleep-menu" style="display:none;position:fixed;top:60px;right:20px;z-index:3000;background:linear-gradient(135deg,rgba(10,22,52,.98),rgba(4,10,24,.99));border:1px solid var(--border);border-radius:16px;padding:18px 20px;min-width:200px;box-shadow:0 20px 60px rgba(0,0,0,.8);">
  <div style="font-size:.72rem;letter-spacing:.2em;color:rgba(255,255,255,.3);text-transform:uppercase;margin-bottom:12px;font-family:'Orbitron'">Sleep Timer</div>
  <div style="display:flex;flex-direction:column;gap:7px;">
    <button class="sound-btn" onclick="setSleepTimer(10)">⏱ 10 minutes</button>
    <button class="sound-btn" onclick="setSleepTimer(20)">⏱ 20 minutes</button>
    <button class="sound-btn" onclick="setSleepTimer(30)">⏱ 30 minutes</button>
    <button class="sound-btn" onclick="setSleepTimer(60)">⏱ 1 hour</button>
    <button class="sound-btn" onclick="cancelSleepTimer()" style="color:rgba(255,107,107,.7);border-color:rgba(255,107,107,.2)">✕ Cancel timer</button>
  </div>
  <div id="sleep-countdown" style="text-align:center;margin-top:10px;font-family:'Orbitron';font-size:.72rem;color:rgba(255,255,255,.3);display:none;"></div>
</div>

""" + CURSOR_JS + r"""
<script>
document.addEventListener('DOMContentLoaded', function() {

/* ══ AMBIENT SOUND ENGINE ══ */
const AudioCtx = window.AudioContext || window.webkitAudioContext;
let _audioCtx = null, _gainNode = null, _sourceNode = null, _activeSound = null;
let _vol = 0.35;

function getAudioCtx() {
  if (!_audioCtx) {
    _audioCtx = new AudioCtx();
    _gainNode = _audioCtx.createGain();
    _gainNode.gain.value = _vol;
    _gainNode.connect(_audioCtx.destination);
  }
  return _audioCtx;
}

function makeSoundBuffer(type) {
  const ctx = getAudioCtx();
  const dur = 4, sr = ctx.sampleRate;
  const buf = ctx.createBuffer(2, sr * dur, sr);
  for (let ch = 0; ch < 2; ch++) {
    const d = buf.getChannelData(ch);
    for (let i = 0; i < d.length; i++) {
      if (type === 'rain') {
        d[i] = (Math.random() * 2 - 1) * 0.18 * (1 + 0.3 * Math.sin(i / sr * 2.5));
      } else if (type === 'ocean') {
        const wave = Math.sin(i / sr * 0.12 * Math.PI * 2);
        d[i] = (Math.random() * 2 - 1) * 0.12 * Math.abs(wave) * 1.4;
      } else if (type === 'forest') {
        d[i] = (Math.random() * 2 - 1) * 0.06;
        if (Math.random() < 0.0002) d[i] += Math.sin(i * 0.08) * 0.3;
      } else if (type === 'cosmos') {
        d[i] = (Math.random() * 2 - 1) * 0.04 * (1 + Math.sin(i / sr * 0.05 * Math.PI));
      }
    }
  }
  return buf;
}

function playSound(type) {
  if (_sourceNode) { try { _sourceNode.stop(); } catch(e) {} _sourceNode = null; }
  const ctx = getAudioCtx();
  if (ctx.state === 'suspended') ctx.resume();
  const src = ctx.createBufferSource();
  src.buffer = makeSoundBuffer(type);
  src.loop = true;
  src.connect(_gainNode);
  src.start();
  _sourceNode = src;
  _activeSound = type;
}

function stopSound() {
  if (_sourceNode) { try { _sourceNode.stop(); } catch(e) {} _sourceNode = null; }
  _activeSound = null;
}

window.toggleSound = function(type, btn) {
  document.querySelectorAll('.sound-btn').forEach(b => b.classList.remove('active'));
  if (_activeSound === type) { stopSound(); return; }
  btn.classList.add('active');
  playSound(type);
};

window.setVolume = function(v) {
  _vol = parseFloat(v);
  if (_gainNode) _gainNode.gain.value = _vol;
  document.getElementById('vol-pct').textContent = Math.round(_vol * 100) + '%';
};

/* ══ SLEEP TIMER ══ */
let _sleepTimer = null, _sleepCountdown = null, _sleepMins = 0;
window.toggleSleepMenu = function() {
  const m = document.getElementById('sleep-menu');
  m.style.display = m.style.display === 'none' ? 'block' : 'none';
};
window.setSleepTimer = function(mins) {
  _sleepMins = mins;
  if (_sleepTimer) clearInterval(_sleepTimer);
  if (_sleepCountdown) clearInterval(_sleepCountdown);
  let remaining = mins * 60;
  const cd = document.getElementById('sleep-countdown');
  cd.style.display = 'block';
  document.getElementById('sleep-btn').classList.add('active');
  document.getElementById('sleep-menu').style.display = 'none';
  _sleepCountdown = setInterval(() => {
    remaining--;
    const m2 = Math.floor(remaining / 60), s = remaining % 60;
    cd.textContent = `${m2}:${String(s).padStart(2,'0')} remaining`;
    if (remaining <= 0) { clearInterval(_sleepCountdown); triggerSleep(); }
  }, 1000);
};
window.cancelSleepTimer = function() {
  if (_sleepTimer) clearInterval(_sleepTimer);
  if (_sleepCountdown) clearInterval(_sleepCountdown);
  document.getElementById('sleep-countdown').style.display = 'none';
  document.getElementById('sleep-btn').classList.remove('active');
  document.getElementById('sleep-menu').style.display = 'none';
};
function triggerSleep() {
  stopSound();
  document.getElementById('sleep-overlay').classList.add('show');
  document.getElementById('sleep-btn').classList.remove('active');
}
window.cancelSleep = function() {
  document.getElementById('sleep-overlay').classList.remove('show');
};

/* ══ STREAK ══ */
async function loadStreak() {
  try {
    const r = await fetch('/api/streak');
    const d = await r.json();
    if (!document.getElementById('streak-banner')) return;
    if (d.streak > 0 || d.total > 0) {
      document.getElementById('streak-banner').style.display = 'flex';
      document.getElementById('s-streak').textContent = d.streak;
      document.getElementById('s-best').textContent = d.best;
      document.getElementById('s-total').textContent = d.total;
    }
    if (d.milestone) {
      const pop = document.createElement('div');
      pop.className = 'milestone-pop';
      pop.innerHTML = `<div style="font-size:1.8rem">🎉</div><div style="font-family:'Cinzel Decorative',cursive;color:var(--gold);font-size:1rem;margin:6px 0">Milestone!</div><div style="font-size:.82rem;color:rgba(255,255,255,.7)">${d.milestone} streak!</div>`;
      document.body.appendChild(pop);
      setTimeout(() => pop.remove(), 4200);
    }
  } catch(e) {}
}
loadStreak();

/* ══ PWA INSTALL ══ */
let _deferredPrompt = null;
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); _deferredPrompt = e; });
window.promptInstall = function() {
  if (_deferredPrompt) {
    _deferredPrompt.prompt();
    _deferredPrompt.userChoice.then(() => { _deferredPrompt = null; });
  } else {
    showToast('To install: tap Share → Add to Home Screen (iOS) or use browser menu → Install App (Android/Chrome)');
  }
};

/* ══ SHARE TOAST ══ */
window.showToast = function(msg, dur=3500) {
  const t = document.getElementById('share-toast');
  t.textContent = msg; t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), dur);
};

/* ══ PREVIEW CANVAS ANIMATIONS ══ */
function prevBreath(c){const ctx=c.getContext('2d');let t=0;(function L(){ctx.fillStyle='rgba(2,5,16,.3)';ctx.fillRect(0,0,c.width,c.height);const cx=c.width/2,cy=c.height/2,r=30+22*Math.sin(t*.45);for(let i=3;i>=0;i--){const g=ctx.createRadialGradient(cx,cy,0,cx,cy,r+i*18);g.addColorStop(0,`rgba(74,247,196,${.12-i*.02})`);g.addColorStop(1,'transparent');ctx.beginPath();ctx.arc(cx,cy,r+i*18,0,6.28);ctx.fillStyle=g;ctx.fill();}ctx.beginPath();ctx.arc(cx,cy,r,0,6.28);ctx.strokeStyle=`rgba(74,247,196,${.32+.22*Math.sin(t*.45)})`;ctx.lineWidth=2;ctx.stroke();t+=.022;requestAnimationFrame(L);})();}
function prevStars(c){const ctx=c.getContext('2d');const pts=Array.from({length:28},()=>({x:Math.random()*c.width,y:-10,vy:Math.random()+.45,hue:Math.random()*60+240,r:Math.random()*2.8+.8}));(function L(){ctx.fillStyle='rgba(2,5,16,.22)';ctx.fillRect(0,0,c.width,c.height);pts.forEach(p=>{p.y+=p.vy;if(p.y>c.height+10){p.y=-10;p.x=Math.random()*c.width;}ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,6.28);ctx.fillStyle=`hsla(${p.hue},100%,80%,.9)`;ctx.shadowBlur=8;ctx.shadowColor=`hsla(${p.hue},100%,70%,1)`;ctx.fill();});ctx.shadowBlur=0;requestAnimationFrame(L);})();}
function prevMandala(c){const ctx=c.getContext('2d');let a=0;(function L(){ctx.fillStyle='rgba(2,5,16,.12)';ctx.fillRect(0,0,c.width,c.height);const cx=c.width/2,cy=c.height/2;for(let k=0;k<12;k++){ctx.save();ctx.translate(cx,cy);ctx.rotate(k*Math.PI/6+a);for(let rr=16;rr<70;rr+=11){const h=rr*3+a*50;ctx.beginPath();ctx.arc(0,-rr,3,0,6.28);ctx.fillStyle=`hsla(${h},100%,70%,.7)`;ctx.shadowBlur=6;ctx.shadowColor=`hsla(${h},100%,70%,1)`;ctx.fill();}ctx.restore();}ctx.shadowBlur=0;a+=.004;requestAnimationFrame(L);})();}
function prevZen(c){const ctx=c.getContext('2d');const bs=Array.from({length:11},()=>({x:Math.random()*c.width,y:c.height+20,r:Math.random()*15+9,vy:-(Math.random()+.25),hue:Math.random()*120+120}));(function L(){ctx.fillStyle='rgba(1,2,16,.26)';ctx.fillRect(0,0,c.width,c.height);bs.forEach(b=>{b.y+=b.vy;if(b.y<-40){b.y=c.height+20;b.x=Math.random()*c.width;}const g=ctx.createRadialGradient(b.x-b.r*.3,b.y-b.r*.3,1,b.x,b.y,b.r);g.addColorStop(0,`hsla(${b.hue},100%,90%,.42)`);g.addColorStop(.5,`hsla(${b.hue},90%,60%,.16)`);g.addColorStop(1,'transparent');ctx.beginPath();ctx.arc(b.x,b.y,b.r,0,6.28);ctx.fillStyle=g;ctx.fill();ctx.strokeStyle=`hsla(${b.hue},100%,80%,.32)`;ctx.lineWidth=1;ctx.stroke();});requestAnimationFrame(L);})();}
function prevNightSky(c){const ctx=c.getContext('2d');ctx.fillStyle='#000008';ctx.fillRect(0,0,c.width,c.height);const pts=[];setInterval(()=>{const x=Math.random()*c.width,y=Math.random()*c.height,h=Math.random()*60+30;for(let i=0;i<4;i++)pts.push({x,y,vx:(Math.random()-.5)*2,vy:(Math.random()-.5)*2,r:Math.random()*2+1,life:1,h});},200);(function L(){ctx.fillStyle='rgba(0,0,8,.13)';ctx.fillRect(0,0,c.width,c.height);for(let i=pts.length-1;i>=0;i--){const p=pts[i];p.x+=p.vx;p.y+=p.vy;p.life-=.018;if(p.life<=0){pts.splice(i,1);continue;}ctx.beginPath();ctx.arc(p.x,p.y,p.r*p.life,0,6.28);ctx.fillStyle=`hsla(${p.h},100%,80%,${p.life*.78})`;ctx.shadowBlur=5;ctx.shadowColor=`hsla(${p.h},100%,70%,1)`;ctx.fill();}ctx.shadowBlur=0;requestAnimationFrame(L);})();}
function prevAffirm(c){const ctx=c.getContext('2d');let t=0;(function L(){ctx.fillStyle='rgba(2,5,16,.17)';ctx.fillRect(0,0,c.width,c.height);const cx=c.width/2,cy=c.height/2;for(let i=0;i<8;i++){const a=i/8*6.28+t*.17,r=58+15*Math.sin(t*.44+i),x=cx+r*Math.cos(a),y=cy+r*Math.sin(a);ctx.beginPath();ctx.arc(x,y,2.6,0,6.28);const h=i*45+t*17;ctx.fillStyle=`hsla(${h},100%,75%,.78)`;ctx.shadowBlur=9;ctx.shadowColor=`hsla(${h},100%,70%,1)`;ctx.fill();}ctx.shadowBlur=0;t+=.017;requestAnimationFrame(L);})();}
function prevMeditation(c){const ctx=c.getContext('2d');let t=0;(function L(){ctx.fillStyle='rgba(2,5,16,.18)';ctx.fillRect(0,0,c.width,c.height);const cx=c.width/2,cy=c.height/2;for(let r=10;r<80;r+=14){const a=(t*.2+r*.05)%(Math.PI*2);const x=cx+r*Math.cos(a),y=cy+r*Math.sin(a);const gr=ctx.createRadialGradient(x,y,0,x,y,6);gr.addColorStop(0,`rgba(74,247,196,${.6-r*.006})`);gr.addColorStop(1,'transparent');ctx.beginPath();ctx.arc(x,y,6,0,6.28);ctx.fillStyle=gr;ctx.fill();}t+=.015;requestAnimationFrame(L);})();}

const prevFns = {
  breathing: prevBreath, starcatch: prevStars, mandala: prevMandala,
  zen: prevZen, nightsky: prevNightSky, affirm: prevAffirm, meditation: prevMeditation
};
Object.entries(prevFns).forEach(([id, fn]) => {
  const el = document.getElementById('prev-'+id);
  if (el) fn(el);
});

/* ══ MODAL ══ */
const CFG = {
  breathing:  {title:'Cosmic Breath', sub:'4-7-8 Breathing · Inhale 4s · Hold 7s · Exhale 8s'},
  starcatch:  {title:'Star Catcher', sub:'Move mouse to catch falling stars · 5 misses = game over'},
  mandala:    {title:'Sacred Mandala', sub:'Click & drag · 12-axis symmetry · Share your creation'},
  zen:        {title:'Zen Bubbles', sub:'Hover or click bubbles to pop them · Feel the release'},
  nightsky:   {title:'Night Sky Paint', sub:'Move mouse over canvas · Share your galaxy'},
  affirm:     {title:'Affirmation Cards', sub:'Click to reveal · Cosmic messages for your soul'},
  meditation: {title:'Guided Meditation', sub:'A gentle body scan journey · Let go, breath by breath'}
};
let _activeGame = null;
function openGame(id) {
  _activeGame = id;
  document.getElementById('modal-title').textContent = CFG[id].title;
  document.getElementById('modal-sub').textContent   = CFG[id].sub;
  document.getElementById('game-area').innerHTML     = '';
  document.getElementById('lb-area').innerHTML       = '';
  document.getElementById('modal-bd').classList.add('open');
  setTimeout(() => initGame(id), 80);
}
window.openGame = openGame;
function closeModal() {
  document.getElementById('modal-bd').classList.remove('open');
  document.getElementById('game-area').innerHTML = '';
  _activeGame = null;
  window._scRunning = false; window._bActive = false;
  if (window._medTimer) { clearTimeout(window._medTimer); window._medTimer = null; }
}
document.getElementById('modal-close-btn').addEventListener('click', closeModal);
document.getElementById('modal-bd').addEventListener('click', e => { if (e.target===document.getElementById('modal-bd')) closeModal(); });
function initGame(id) {
  const a = document.getElementById('game-area');
  if (id==='breathing') gameBreath(a);
  else if (id==='starcatch') gameStarCatch(a);
  else if (id==='mandala') gameMandala(a);
  else if (id==='zen') gameZen(a);
  else if (id==='nightsky') gameNightSky(a);
  else if (id==='affirm') gameAffirm(a);
  else if (id==='meditation') gameMeditation(a);
}

/* ══ SCORE HELPERS ══ */
async function saveScore(game, score) { try { await fetch('/api/score',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({game,score})}); } catch(e) {} }
async function loadLB(game) {
  try {
    const r = await fetch('/api/leaderboard/'+game), d = await r.json();
    if (!d.length) return;
    const el = document.getElementById('lb-area'); if (!el) return;
    el.innerHTML = '<div style="font-family:Orbitron;font-size:.58rem;letter-spacing:.22em;color:rgba(255,255,255,.18);margin-bottom:6px">TOP SCORES</div><table class="lb-table"><thead><tr><th>#</th><th>Player</th><th>Score</th><th>Date</th></tr></thead><tbody>'+d.map((x,i)=>`<tr><td>${i+1}</td><td>${x.name}</td><td>${x.score}</td><td>${x.date}</td></tr>`).join('')+'</tbody></table>';
  } catch(e) {}
}

/* ═══ SHARE ART ═══ */
async function shareArt(type, canvasId) {
  const cv = document.getElementById(canvasId); if (!cv) return;
  const imgData = cv.toDataURL('image/png');
  try {
    const r = await fetch('/api/share-art', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type, image: imgData})});
    const d = await r.json();
    if (d.url) {
      await navigator.clipboard.writeText(d.url).catch(()=>{});
      showToast('🎨 Share link copied! ' + d.url.split('/').slice(-2).join('/'));
    }
  } catch(e) { showToast('Could not create share link.'); }
}

/* ════ GAME 1: BREATHING ════ */
function gameBreath(area) {
  area.innerHTML = `
    <div class="breath-ring exhale" id="bRing"><div style="text-align:center"><div class="b-count" id="bCount">4</div><div class="b-phase" id="bPhase">Ready</div></div></div>
    <div style="font-size:.82rem;letter-spacing:.18em;text-transform:uppercase;color:var(--aurora1);font-weight:300">Breathe with the cosmos</div>
    <div style="font-family:'Orbitron';font-size:.72rem;color:rgba(255,255,255,.26)">Cycles: <span id="bCycles">0</span></div>
    <button class="g-btn" id="bBtn">Begin</button>`;
  window._bActive=false; window._bCycles=0; window._bTimer=null;
  document.getElementById('bBtn').addEventListener('click', toggleBreath);
}
function toggleBreath() {
  const btn=document.getElementById('bBtn');
  if (!window._bActive){window._bActive=true;btn.textContent='Pause';breathCycle();}
  else{window._bActive=false;btn.textContent='Resume';clearTimeout(window._bTimer);}
}
function breathCycle() {
  if (!window._bActive) return;
  breathPhase('Inhale',4,true,()=>breathPhase('Hold',7,false,()=>breathPhase('Exhale',8,false,()=>{
    window._bCycles++;
    const el=document.getElementById('bCycles'); if(el)el.textContent=window._bCycles;
    if(window._bCycles%3===0) saveScore('breathing',window._bCycles);
    breathCycle();
  })));
}
function breathPhase(name,secs,expand,done) {
  const ring=document.getElementById('bRing'),cnt=document.getElementById('bCount'),ph=document.getElementById('bPhase');
  if(!ring||!cnt||!ph)return;
  ring.className='breath-ring '+(expand?'inhale':'exhale'); ph.textContent=name;
  let rem=secs; cnt.textContent=rem;
  const tick=()=>{if(!window._bActive)return;rem--;if(rem<=0){done();return;}if(cnt)cnt.textContent=rem;window._bTimer=setTimeout(tick,1000);};
  window._bTimer=setTimeout(tick,1000);
}

/* ════ GAME 2: STAR CATCHER ════ */
function gameStarCatch(area) {
  area.innerHTML=`<div class="hud">Score:&nbsp;<span id="sc-score">0</span>&nbsp;&nbsp;Missed:&nbsp;<span id="sc-missed">0</span>/5&nbsp;&nbsp;Best:&nbsp;<span id="sc-best">0</span></div><canvas id="sc-cv" class="gc" width="520" height="300" style="border:1px solid rgba(123,107,255,.18);box-shadow:0 0 28px rgba(123,107,255,.09);"></canvas><button class="g-btn2" id="sc-btn">▶ Start Game</button>`;
  window._scBest=0;window._scRunning=false;loadLB('starcatch');
  document.getElementById('sc-btn').addEventListener('click',scStart);
}
function scStart() {
  const cv=document.getElementById('sc-cv');if(!cv)return;
  const ctx=cv.getContext('2d'),W=cv.width,H=cv.height;
  let score=0,missed=0,catX=W/2;const stars=[];
  const btn=document.getElementById('sc-btn');if(btn)btn.textContent='↺ Restart';
  window._scRunning=true;
  cv.addEventListener('mousemove',e=>{const r=cv.getBoundingClientRect();catX=e.clientX-r.left;});
  cv.addEventListener('touchmove',e=>{e.preventDefault();const r=cv.getBoundingClientRect();catX=e.touches[0].clientX-r.left;},{passive:false});
  let last=0;const CW=74,CH=12;
  function spawn(t){if(t-last>800){last=t;stars.push({x:Math.random()*(W-40)+20,y:-10,vy:Math.random()*2.2+1,r:Math.random()*6+4,hue:Math.random()*80+200,burst:false,bl:0,bp:[]});}}
  function loop(t){
    if(!window._scRunning||!document.getElementById('sc-cv'))return;
    ctx.fillStyle='rgba(1,2,14,.32)';ctx.fillRect(0,0,W,H);spawn(t);
    const cx=Math.max(CW/2,Math.min(W-CW/2,catX));
    const g=ctx.createLinearGradient(cx-CW/2,0,cx+CW/2,0);
    g.addColorStop(0,'rgba(123,107,255,0)');g.addColorStop(.5,'rgba(123,107,255,.9)');g.addColorStop(1,'rgba(123,107,255,0)');
    ctx.fillStyle=g;ctx.shadowBlur=15;ctx.shadowColor='#7b6bff';
    ctx.beginPath();ctx.roundRect(cx-CW/2,H-32,CW,CH,5);ctx.fill();ctx.shadowBlur=0;
    for(let i=stars.length-1;i>=0;i--){
      const s=stars[i];
      if(s.burst){s.bl-=.045;s.bp.forEach(p=>{p.x+=p.vx;p.y+=p.vy;p.vy+=.05;});s.bp.forEach(p=>{if(s.bl<=0)return;ctx.beginPath();ctx.arc(p.x,p.y,p.r*s.bl,0,6.28);ctx.fillStyle=`hsla(${s.hue},100%,80%,${s.bl})`;ctx.shadowBlur=5;ctx.shadowColor=`hsla(${s.hue},100%,70%,1)`;ctx.fill();});ctx.shadowBlur=0;if(s.bl<=0)stars.splice(i,1);continue;}
      s.y+=s.vy;
      if(s.y+s.r>=H-32&&s.y-s.r<=H-32+CH&&s.x>=cx-CW/2&&s.x<=cx+CW/2){
        score++;const el=document.getElementById('sc-score');if(el)el.textContent=score;
        if(score>window._scBest){window._scBest=score;const elb=document.getElementById('sc-best');if(elb)elb.textContent=score;}
        s.burst=true;s.bl=1;s.bp=Array.from({length:12},()=>({x:s.x,y:s.y,vx:(Math.random()-.5)*5,vy:(Math.random()-.5)*5-1,r:s.r*.35}));continue;
      }
      if(s.y>H+20){missed++;const elm=document.getElementById('sc-missed');if(elm)elm.textContent=missed;stars.splice(i,1);
        if(missed>=5){window._scRunning=false;saveScore('starcatch',score);ctx.fillStyle='rgba(2,5,16,.8)';ctx.fillRect(0,0,W,H);ctx.font='bold 20px Cinzel Decorative,serif';ctx.fillStyle='#4af7c4';ctx.textAlign='center';ctx.fillText('Game Over',W/2,H/2-18);ctx.font='13px Raleway,sans-serif';ctx.fillStyle='rgba(255,255,255,.58)';ctx.fillText('Score: '+score+'  |  Best: '+window._scBest,W/2,H/2+14);loadLB('starcatch');return;}continue;
      }
      ctx.save();ctx.translate(s.x,s.y);ctx.shadowBlur=16;ctx.shadowColor=`hsla(${s.hue},100%,70%,1)`;ctx.fillStyle=`hsla(${s.hue},100%,85%,.94)`;ctx.beginPath();
      for(let k=0;k<5;k++){const ao=k*Math.PI*2/5-Math.PI/2,ai=ao+Math.PI/5;ctx.lineTo(Math.cos(ao)*s.r,Math.sin(ao)*s.r);ctx.lineTo(Math.cos(ai)*s.r*.4,Math.sin(ai)*s.r*.4);}
      ctx.closePath();ctx.fill();ctx.restore();ctx.shadowBlur=0;
    }
    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);
}

/* ════ GAME 3: MANDALA ════ */
function gameMandala(area) {
  area.innerHTML=`<canvas id="mc" width="310" height="310" style="border-radius:50%;border:2px solid rgba(255,107,219,.18);background:#010308;box-shadow:0 0 45px rgba(255,107,219,.13);display:block;"></canvas>
    <div class="cs-row">
      ${['#4af7c4','#7b6bff','#ff6bdb','#ffd380','#ff6b6b','#6bffff'].map((c,i)=>`<div class="csw${i===0?' active':''}" style="background:${c}" data-color="${c}"></div>`).join('')}
      <button class="mc-btn" id="mc-clear">Clear</button>
      <button class="mc-btn" id="mc-save">Save PNG</button>
      <button class="share-btn" id="mc-share">🔗 Share</button>
    </div>
    <div style="font-size:.68rem;color:rgba(255,255,255,.18);letter-spacing:.11em">Click &amp; drag to create sacred geometry</div>`;
  const cv=document.getElementById('mc'),ctx=cv.getContext('2d'),CX=cv.width/2,CY=cv.height/2;
  let drawing=false,px=0,py=0;
  window._mcColor='#4af7c4';
  ctx.fillStyle='#010308';ctx.fillRect(0,0,cv.width,cv.height);
  function mirror(x,y,ox,oy){for(let i=0;i<12;i++){const a=i*Math.PI/6;ctx.save();ctx.translate(CX,CY);ctx.rotate(a);ctx.beginPath();ctx.moveTo(ox-CX,oy-CY);ctx.lineTo(x-CX,y-CY);ctx.strokeStyle=window._mcColor;ctx.lineWidth=2;ctx.shadowBlur=8;ctx.shadowColor=window._mcColor;ctx.stroke();ctx.beginPath();ctx.moveTo(-(ox-CX),oy-CY);ctx.lineTo(-(x-CX),y-CY);ctx.stroke();ctx.restore();}ctx.shadowBlur=0;}
  cv.addEventListener('mousedown',e=>{drawing=true;const r=cv.getBoundingClientRect();px=e.clientX-r.left;py=e.clientY-r.top;});
  cv.addEventListener('mouseup',()=>drawing=false);cv.addEventListener('mouseleave',()=>drawing=false);
  cv.addEventListener('mousemove',e=>{if(!drawing)return;const r=cv.getBoundingClientRect(),nx=e.clientX-r.left,ny=e.clientY-r.top;mirror(nx,ny,px,py);px=nx;py=ny;});
  document.querySelectorAll('.csw').forEach(el=>{el.addEventListener('click',()=>{window._mcColor=el.dataset.color;document.querySelectorAll('.csw').forEach(s=>s.classList.remove('active'));el.classList.add('active');});});
  document.getElementById('mc-clear').addEventListener('click',()=>{ctx.fillStyle='#010308';ctx.fillRect(0,0,cv.width,cv.height);});
  document.getElementById('mc-save').addEventListener('click',()=>{const a=document.createElement('a');a.href=cv.toDataURL();a.download='mandala.png';a.click();saveScore('mandala',1);});
  document.getElementById('mc-share').addEventListener('click',()=>shareArt('mandala','mc'));
}

/* ════ GAME 4: ZEN BUBBLES ════ */
function gameZen(area) {
  area.innerHTML=`<div style="font-size:.85rem;font-weight:300;color:rgba(255,255,255,.4)">Hover or click bubbles to release them ✦</div><div class="hud">Popped:&nbsp;<span id="zen-score">0</span></div><canvas id="zc" class="gc" width="520" height="300" style="box-shadow:0 0 36px rgba(74,247,196,.06);"></canvas>`;
  const cv=document.getElementById('zc'),ctx=cv.getContext('2d'),W=cv.width,H=cv.height;
  const msgs=['Let go','Breathe','Peace','Release','Calm','Rest','Glow','Ease','Flow','Heal','Safe','Enough'];
  let popCount=0;
  function mkB(){return{x:Math.random()*W*.8+W*.1,y:Math.random()*H*.8+H*.1,r:Math.random()*25+12,vy:-(Math.random()*.3+.09),vx:(Math.random()-.5)*.2,hue:Math.random()*180+140,phase:Math.random()*6.28,msg:msgs[~~(Math.random()*msgs.length)],popping:false,pl:0};}
  const bubbles=Array.from({length:16},mkB);
  cv.addEventListener('mousemove',e=>{const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;bubbles.forEach(b=>{if(!b.popping&&Math.hypot(b.x-mx,b.y-my)<b.r+6)b.popping=true;});});
  cv.addEventListener('click',e=>{const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;bubbles.forEach(b=>{if(!b.popping&&Math.hypot(b.x-mx,b.y-my)<b.r+18)b.popping=true;});});
  let t=0;
  (function loop(){if(!document.getElementById('zc'))return;ctx.fillStyle='rgba(1,2,16,.22)';ctx.fillRect(0,0,W,H);
    for(let i=bubbles.length-1;i>=0;i--){const b=bubbles[i];
      if(b.popping){b.pl+=.054;for(let k=1;k<=3;k++){ctx.beginPath();ctx.arc(b.x,b.y,b.r*(1+b.pl*k*.52),0,6.28);ctx.strokeStyle=`hsla(${b.hue},100%,80%,${Math.max(0,.52-b.pl*k*.26)})`;ctx.lineWidth=1.4;ctx.stroke();}if(b.pl>1){popCount++;const el=document.getElementById('zen-score');if(el)el.textContent=popCount;if(popCount%5===0)saveScore('zen',popCount);bubbles.splice(i,1);bubbles.push(mkB());}continue;}
      b.x+=b.vx+.14*Math.sin(t*.44+b.phase);b.y+=b.vy;if(b.y<-b.r)b.y=H+b.r;if(b.x<b.r||b.x>W-b.r)b.vx*=-1;
      const g=ctx.createRadialGradient(b.x-b.r*.3,b.y-b.r*.3,2,b.x,b.y,b.r);g.addColorStop(0,`hsla(${b.hue},80%,95%,.36)`);g.addColorStop(.5,`hsla(${b.hue},90%,65%,.11)`);g.addColorStop(1,'transparent');
      ctx.beginPath();ctx.arc(b.x,b.y,b.r,0,6.28);ctx.fillStyle=g;ctx.fill();ctx.strokeStyle=`hsla(${b.hue},100%,80%,.42)`;ctx.lineWidth=1.2;ctx.stroke();
      ctx.font=`${Math.max(8,b.r*.28)}px Raleway,sans-serif`;ctx.fillStyle=`hsla(${b.hue},60%,92%,.62)`;ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(b.msg,b.x,b.y);}
    t+=.01;requestAnimationFrame(loop);})();
}

/* ════ GAME 5: NIGHT SKY PAINT ════ */
function gameNightSky(area) {
  area.innerHTML=`<canvas id="nc" class="gc" width="520" height="300" style="box-shadow:0 0 36px rgba(255,211,128,.08);"></canvas>
    <div style="display:flex;gap:10px;flex-wrap:wrap;justify-content:center;align-items:center;">
      <button class="mc-btn" id="ns-clear">Clear</button>
      <button class="mc-btn" id="ns-save">Save PNG</button>
      <button class="share-btn" id="ns-share">🔗 Share Galaxy</button>
      <span style="font-size:.7rem;color:rgba(255,211,128,.32)">Move mouse to paint</span>
    </div>`;
  const cv=document.getElementById('nc'),ctx=cv.getContext('2d'),W=cv.width,H=cv.height;
  ctx.fillStyle='#000008';ctx.fillRect(0,0,W,H);
  const pts=[];let pmx=-1,pmy=-1,painting=false;
  cv.addEventListener('mouseenter',()=>painting=true);cv.addEventListener('mouseleave',()=>{painting=false;pmx=-1;});
  cv.addEventListener('mousemove',e=>{if(!painting)return;const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;const hue=((mx/W)*60+30+performance.now()*.017)%360;for(let i=0;i<5;i++)pts.push({x:mx+(Math.random()-.5)*7,y:my+(Math.random()-.5)*7,vx:(Math.random()-.5)*1.5,vy:(Math.random()-.5)*1.5,r:Math.random()*2.4+1.1,life:1,hue,decay:Math.random()*.01+.007});if(pmx>=0){ctx.beginPath();ctx.moveTo(pmx,pmy);ctx.lineTo(mx,my);ctx.strokeStyle=`hsla(${hue},100%,75%,.2)`;ctx.lineWidth=1;ctx.stroke();}pmx=mx;pmy=my;if(Math.random()<.11){ctx.beginPath();ctx.arc(Math.random()*W,Math.random()*H,Math.random()*1+.3,0,6.28);ctx.fillStyle=`rgba(255,255,255,${Math.random()*.5+.18})`;ctx.fill();}});
  (function loop(){if(!document.getElementById('nc'))return;ctx.fillStyle='rgba(0,0,8,.032)';ctx.fillRect(0,0,W,H);for(let i=pts.length-1;i>=0;i--){const p=pts[i];p.x+=p.vx;p.y+=p.vy;p.life-=p.decay;if(p.life<=0){pts.splice(i,1);continue;}ctx.beginPath();ctx.arc(p.x,p.y,p.r*p.life,0,6.28);ctx.fillStyle=`hsla(${p.hue},100%,80%,${p.life*.86})`;ctx.shadowBlur=6;ctx.shadowColor=`hsla(${p.hue},100%,70%,1)`;ctx.fill();}ctx.shadowBlur=0;requestAnimationFrame(loop);})();
  document.getElementById('ns-clear').addEventListener('click',()=>{ctx.fillStyle='#000008';ctx.fillRect(0,0,W,H);});
  document.getElementById('ns-save').addEventListener('click',()=>{const a=document.createElement('a');a.href=cv.toDataURL();a.download='my-galaxy.png';a.click();saveScore('nightsky',1);});
  document.getElementById('ns-share').addEventListener('click',()=>shareArt('nightsky','nc'));
}

/* ════ GAME 6: AFFIRMATION CARDS ════ */
const AFFS=[{icon:'🌌',text:'You are a universe in motion. Your potential is infinite.'},{icon:'🌙',text:'It is okay to rest. Stillness is the space where healing happens.'},{icon:'✨',text:'You have survived every difficult night so far. Tonight is no different.'},{icon:'🌊',text:'Let your thoughts drift like waves. You are the ocean, not the storm.'},{icon:'🦋',text:'Transformation takes time. Be gentle with yourself as you become.'},{icon:'🌸',text:'You are allowed to take up space. Your presence is a gift.'},{icon:'⭐',text:'Even on your darkest nights, you are still a star.'},{icon:'🌿',text:'Growth is quiet and slow. Trust the process unfolding within you.'},{icon:'💎',text:'You are not broken. You are beautifully, uniquely, perfectly you.'},{icon:'🔮',text:'Your feelings are valid. Every emotion is a messenger, not an enemy.'}];
function gameAffirm(area) {
  const sh=[...AFFS].sort(()=>Math.random()-.5);
  area.innerHTML=`<div class="affirm-wrap" id="affirm-wrap"><div class="affirm-card" id="affCard"><div class="affirm-face af-front"><div class="af-icon">🌌</div><div class="af-text">Tap to reveal your cosmic message</div><div class="af-hint">✦ click to open ✦</div></div><div class="affirm-face af-back"><div class="af-icon" id="affIcon"></div><div class="af-text" id="affText"></div></div></div></div>
    <div class="ap-row" id="apRow">${sh.map((_,i)=>`<div class="ap-dot" id="ap-${i}"></div>`).join('')}</div>
    <button class="g-btn" id="affirm-next">Next Card →</button>
    <div style="font-size:.7rem;color:rgba(255,255,255,.18)">${sh.length} cosmic affirmations</div>`;
  window._affData=sh;window._affIdx=0;window._affFlipped=false;
  document.getElementById('affIcon').textContent=sh[0].icon;
  document.getElementById('affText').textContent=sh[0].text;
  document.getElementById('affirm-wrap').addEventListener('click',()=>{window._affFlipped=!window._affFlipped;document.getElementById('affCard').classList.toggle('flipped',window._affFlipped);});
  document.getElementById('affirm-next').addEventListener('click',()=>{const d=window._affData;window._affIdx=(window._affIdx+1)%d.length;document.getElementById('affCard').classList.remove('flipped');window._affFlipped=false;const dot=document.getElementById('ap-'+window._affIdx);if(dot)dot.classList.add('done');saveScore('affirm',window._affIdx+1);setTimeout(()=>{const icon=document.getElementById('affIcon'),text=document.getElementById('affText');if(icon)icon.textContent=d[window._affIdx].icon;if(text)text.textContent=d[window._affIdx].text;},200);});
}

/* ════ GAME 7: GUIDED MEDITATION ════ */
const MED_SCRIPT = [
  {text:"Close your eyes gently. Take a slow breath in through your nose...", dur:5000},
  {text:"And breathe out slowly through your mouth. Feel your body relax.", dur:5000},
  {text:"Bring your attention to the top of your head. Let any tension melt away.", dur:5500},
  {text:"Move awareness to your shoulders. Let them drop. Feel them soften.", dur:5500},
  {text:"Notice your chest rising and falling. Each breath is a gift to yourself.", dur:5500},
  {text:"Scan down to your hands. Feel the warmth there. You are alive. You are here.", dur:6000},
  {text:"Your legs feel heavy and relaxed. You are completely supported.", dur:5500},
  {text:"You are safe in this moment. Nothing needs to be solved right now.", dur:6000},
  {text:"Imagine a soft golden light surrounding you. It is warm and protective.", dur:6000},
  {text:"With every breath, you release what no longer serves you.", dur:5500},
  {text:"You are enough. Exactly as you are, right now, in this moment.", dur:6000},
  {text:"When you're ready, gently bring awareness back. Carry this peace with you. 🌙", dur:7000}
];
function gameMeditation(area) {
  area.innerHTML=`<div id="meditation-game">
    <canvas id="med-cv" width="400" height="200" style="border-radius:16px;background:#010308;box-shadow:0 0 50px rgba(74,247,196,.1);display:block;"></canvas>
    <div class="med-text-area" id="med-text-area"><div class="med-line" id="med-line">Press Begin to start your journey...</div></div>
    <div class="med-progress"><div class="med-progress-fill" id="med-fill"></div></div>
    <div style="font-family:'Orbitron';font-size:.68rem;color:rgba(255,255,255,.25)">Step <span id="med-step">0</span> / ${MED_SCRIPT.length}</div>
    <button class="g-btn" id="med-btn">Begin Journey</button>
  </div>`;
  // Meditation canvas
  const cv=document.getElementById('med-cv'),ctx=cv.getContext('2d'),W=cv.width,H=cv.height;
  let mt=0, medRunning=true;
  (function medCanvas(){
    if(!document.getElementById('med-cv'))return;
    ctx.fillStyle='rgba(1,3,8,.18)';ctx.fillRect(0,0,W,H);
    const cx=W/2,cy=H/2;
    for(let r=8;r<80;r+=13){const a=(mt*.15+r*.04)%(Math.PI*2);const x=cx+r*Math.cos(a),y=cy+r*Math.sin(a);const gr2=ctx.createRadialGradient(x,y,0,x,y,7);gr2.addColorStop(0,`rgba(74,247,196,${.5-r*.005})`);gr2.addColorStop(1,'transparent');ctx.beginPath();ctx.arc(x,y,7,0,6.28);ctx.fillStyle=gr2;ctx.fill();
    const x2=cx+r*Math.cos(a+Math.PI),y2=cy+r*Math.sin(a+Math.PI);const gr3=ctx.createRadialGradient(x2,y2,0,x2,y2,5);gr3.addColorStop(0,`rgba(123,107,255,${.35-r*.003})`);gr3.addColorStop(1,'transparent');ctx.beginPath();ctx.arc(x2,y2,5,0,6.28);ctx.fillStyle=gr3;ctx.fill();}
    mt+=.012;requestAnimationFrame(medCanvas);
  })();
  window._medTimer=null; let _medIdx=0;
  document.getElementById('med-btn').addEventListener('click',function(){
    this.style.display='none';
    runMedStep(0);
  });
}
function runMedStep(idx) {
  if(idx>=MED_SCRIPT.length){
    const btn=document.getElementById('med-btn');
    if(btn){btn.style.display='block';btn.textContent='Begin Again';}
    saveScore('meditation',MED_SCRIPT.length);
    return;
  }
  const step=MED_SCRIPT[idx];
  const lineEl=document.getElementById('med-line');
  const fillEl=document.getElementById('med-fill');
  const stepEl=document.getElementById('med-step');
  if(!lineEl)return;
  lineEl.classList.remove('show');
  lineEl.style.opacity='0';
  setTimeout(()=>{
    lineEl.textContent=step.text;
    lineEl.style.transition='opacity 1.5s ease';
    lineEl.style.opacity='1';
    if(fillEl) fillEl.style.width=((idx+1)/MED_SCRIPT.length*100)+'%';
    if(stepEl) stepEl.textContent=idx+1;
  },400);
  window._medTimer=setTimeout(()=>runMedStep(idx+1), step.dur);
}

/* ════ CHATBOT ════ */
let _chatMessages=[{role:'assistant',content:"Hi, I'm Lumina ✨ I'm here with you. How are you feeling right now?"}];
document.getElementById('chatbot-open-btn').addEventListener('click',()=>document.getElementById('chatbot-bd').classList.add('open'));
document.getElementById('chatbot-close-btn').addEventListener('click',()=>document.getElementById('chatbot-bd').classList.remove('open'));
document.getElementById('chatbot-bd').addEventListener('click',function(e){if(e.target===this)this.classList.remove('open');});
document.getElementById('chat-send-btn').addEventListener('click',sendChat);
document.getElementById('chat-input').addEventListener('keydown',e=>{if(e.key==='Enter')sendChat();});
async function sendChat(){
  const inp=document.getElementById('chat-input'),text=inp.value.trim();if(!text)return;
  inp.value='';const msgs=document.getElementById('chat-messages');
  _chatMessages.push({role:'user',content:text});
  const ub=document.createElement('div');ub.className='chat-msg user';ub.textContent=text;msgs.appendChild(ub);
  const tb=document.createElement('div');tb.className='chat-msg typing';tb.textContent='Lumina is listening...';msgs.appendChild(tb);
  msgs.scrollTop=msgs.scrollHeight;
  try{
    const res=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages:_chatMessages.slice(1)})});
    const data=await res.json();const reply=data.reply||"I'm here with you. 🌙";
    _chatMessages.push({role:'assistant',content:reply});msgs.removeChild(tb);
    const bb=document.createElement('div');bb.className='chat-msg bot';bb.textContent=reply;msgs.appendChild(bb);
  }catch(e){msgs.removeChild(tb);const eb=document.createElement('div');eb.className='chat-msg bot';eb.textContent="I'm here with you, even through the quiet. 🌙";msgs.appendChild(eb);}
  msgs.scrollTop=msgs.scrollHeight;
}

/* Particles */
for(let i=0;i<14;i++){const p=document.createElement('div');const sz=Math.random()*3.2+.8,h=[180,260,310][~~(Math.random()*3)];p.style.cssText=`position:fixed;border-radius:50%;pointer-events:none;z-index:2;animation:particle-float linear infinite;width:${sz}px;height:${sz}px;left:${Math.random()*100}%;background:hsla(${h},100%,80%,.62);animation-duration:${Math.random()*15+11}s;animation-delay:-${Math.random()*15}s;--dx:${(Math.random()-.5)*150}px;box-shadow:0 0 ${sz*3}px hsla(${h},100%,70%,.72);`;document.body.appendChild(p);}

}); // end DOMContentLoaded
</script>
"""

# ── PWA manifest route ────────────────────────────────────────
@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "MindScape — Night Sanctuary",
        "short_name": "MindScape",
        "description": "Stress-relief games for peaceful nights",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#020510",
        "theme_color": "#020510",
        "orientation": "portrait-primary",
        "icons": [
            {"src": "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🌌</text></svg>", "sizes": "any", "type": "image/svg+xml"}
        ]
    })

# ── ART VIEW PAGE ─────────────────────────────────────────────
ART_VIEW_HTML = BASE_CSS + """
<title>MindScape — {{ art.author_name }}'s {{ art.art_type.title() }}</title>
<style>
body{display:flex;align-items:center;justify-content:center;min-height:100vh;}
.art-box{position:relative;z-index:10;text-align:center;padding:40px 20px;}
.art-title{font-family:'Cinzel Decorative',cursive;font-size:1.5rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:6px;}
.art-sub{font-size:.8rem;color:rgba(255,255,255,.3);margin-bottom:24px;}
.art-img{max-width:420px;width:100%;border-radius:{{ '50%' if art.art_type=='mandala' else '16px' }};border:1px solid rgba(255,255,255,.08);box-shadow:0 0 80px rgba(74,247,196,.2);}
.back-btn{display:inline-block;margin-top:20px;padding:9px 22px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));color:#000;font-weight:700;font-size:.8rem;text-decoration:none;}
</style>
</head><body>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div>
<div class="art-box">
  <div class="art-title">{{ art.author_name }}'s {{ art.art_type.title() }}</div>
  <div class="art-sub">Created on {{ art.created_on.strftime('%d %b %Y') }} · MindScape Night Sanctuary</div>
  <img class="art-img" src="{{ art.image_data }}" alt="{{ art.art_type }}">
  <br>
  <a href="/" class="back-btn">Visit MindScape ✦</a>
</div>""" + CURSOR_JS

# ── AUTH PAGE ─────────────────────────────────────────────────
AUTH_HTML = BASE_CSS + """
<title>MindScape — Auth</title>
<style>
body{cursor:none;}
.auth-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:20px;position:relative;z-index:10;}
.auth-box{width:100%;max-width:420px;background:linear-gradient(135deg,rgba(10,22,52,.97),rgba(4,10,24,.99));border:1px solid var(--border);border-radius:22px;padding:38px 34px;box-shadow:0 40px 100px rgba(0,0,0,.7);}
.auth-brand{font-family:'Cinzel Decorative',cursive;font-size:1.5rem;text-align:center;margin-bottom:5px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;}
.auth-sub{text-align:center;font-size:.78rem;color:rgba(255,255,255,.28);margin-bottom:26px;letter-spacing:.09em;}
.field{margin-bottom:14px;}
.field label{display:block;font-size:.68rem;letter-spacing:.16em;color:rgba(255,255,255,.32);text-transform:uppercase;margin-bottom:6px;}
.field input{width:100%;background:rgba(255,255,255,.05);border:1px solid var(--border);border-radius:10px;padding:11px 14px;color:#fff;font-size:.86rem;font-family:'Raleway';outline:none;transition:all .22s;}
.field input:focus{border-color:var(--aurora1);box-shadow:0 0 0 3px rgba(74,247,196,.08);}
.auth-btn{width:100%;padding:12px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));border:none;color:#000;font-weight:700;font-size:.9rem;cursor:pointer;transition:all .22s;margin-top:6px;}
.auth-btn:hover{transform:translateY(-2px);box-shadow:0 8px 26px rgba(74,247,196,.25);}
.auth-err{background:rgba(255,107,107,.09);border:1px solid rgba(255,107,107,.22);border-radius:9px;padding:9px 13px;font-size:.78rem;color:#ff9999;margin-bottom:13px;}
.auth-ok{background:rgba(74,247,196,.08);border:1px solid rgba(74,247,196,.2);border-radius:9px;padding:9px 13px;font-size:.78rem;color:var(--aurora1);margin-bottom:13px;}
.auth-switch{text-align:center;margin-top:18px;font-size:.78rem;color:rgba(255,255,255,.28);}
.auth-switch a{color:var(--aurora1);text-decoration:none;}
.back-link{display:block;text-align:center;margin-top:11px;font-size:.73rem;color:rgba(255,255,255,.2);text-decoration:none;}
.free-badge{text-align:center;background:rgba(74,247,196,.06);border:1px solid rgba(74,247,196,.12);border-radius:9px;padding:8px;font-size:.73rem;color:var(--aurora1);margin-bottom:18px;}
</style>
</head><body>
<div id="cursor"></div><div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div><div class="aurora aurora3"></div>
<div class="auth-wrap"><div class="auth-box">
  <div class="auth-brand">MindScape</div>
  <div class="auth-sub">
    {% if mode=='signup' %}Create your account
    {% elif mode=='login' %}Welcome back
    {% elif mode=='forgot' %}Forgot password
    {% elif mode=='reset' %}Set new password
    {% else %}Link expired{% endif %}
  </div>
  <div class="free-badge">✦ MindScape is completely free — always ✦</div>
  {% if error %}<div class="auth-err">{{ error }}</div>{% endif %}
  {% if success is defined and success %}<div class="auth-ok">{{ success }}</div>{% endif %}

  {% if mode in ['signup','login'] %}
  <form method="POST">
    {% if mode=='signup' %}<div class="field"><label>Your Name</label><input name="name" type="text" placeholder="e.g. Arjun" required></div>{% endif %}
    <div class="field"><label>Email</label><input name="email" type="email" placeholder="you@example.com" required></div>
    <div class="field"><label>Password</label><input name="password" type="password" placeholder="••••••••" required></div>
    <button class="auth-btn" type="submit">{{ 'Create Account' if mode=='signup' else 'Login' }}</button>
  </form>
  {% if mode=='login' %}<div style="text-align:center;margin-top:10px;"><a href="/forgot-password" style="font-size:.74rem;color:rgba(255,255,255,.28);text-decoration:none;">Forgot password?</a></div>{% endif %}
  {% if mode=='signup' %}<div class="auth-switch">Already have an account? <a href="/login">Login</a></div>
  {% else %}<div class="auth-switch">New here? <a href="/signup">Sign up free</a></div>{% endif %}

  {% elif mode=='forgot' %}
  {% if not (success is defined and success) %}
  <form method="POST">
    <div class="field"><label>Email</label><input name="email" type="email" placeholder="your@email.com" required></div>
    <button class="auth-btn" type="submit">Send Reset Link</button>
  </form>
  {% endif %}
  <div class="auth-switch"><a href="/login">← Back to login</a></div>

  {% elif mode=='reset' %}
  <form method="POST">
    <div class="field"><label>New Password</label><input name="password" type="password" placeholder="Min 6 characters" required></div>
    <button class="auth-btn" type="submit">Set New Password</button>
  </form>
  {% endif %}

  <a href="/" class="back-link">← Back to sanctuary</a>
</div></div>""" + CURSOR_JS

# ── JOURNAL PAGE ──────────────────────────────────────────────
JOURNAL_HTML = BASE_CSS + """
<title>MindScape — Write Your Feelings</title>
<style>
body{cursor:none;}
.j-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:20px;position:relative;z-index:10;}
.j-box{width:100%;max-width:560px;background:linear-gradient(135deg,rgba(10,22,52,.97),rgba(4,10,24,.99));border:1px solid var(--border);border-radius:22px;padding:38px 34px;box-shadow:0 40px 100px rgba(0,0,0,.7);}
.j-brand{font-family:'Cinzel Decorative',cursive;font-size:1.5rem;text-align:center;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:5px;}
.j-sub{text-align:center;font-size:.8rem;color:rgba(255,255,255,.28);margin-bottom:24px;line-height:1.58;}
.field{margin-bottom:14px;}
.field label{display:block;font-size:.68rem;letter-spacing:.16em;color:rgba(255,255,255,.3);text-transform:uppercase;margin-bottom:6px;}
.field input,.field textarea{width:100%;background:rgba(255,255,255,.04);border:1px solid var(--border);border-radius:10px;padding:11px 14px;color:#fff;font-size:.86rem;font-family:'Raleway';outline:none;transition:all .22s;resize:vertical;}
.field input:focus,.field textarea:focus{border-color:var(--aurora1);box-shadow:0 0 0 3px rgba(74,247,196,.08);}
.mood-row{display:flex;gap:8px;flex-wrap:wrap;}
.mood-btn{padding:6px 14px;border-radius:100px;border:1px solid var(--border);background:rgba(255,255,255,.03);color:rgba(255,255,255,.5);cursor:pointer;font-size:.74rem;transition:all .2s;}
.mood-btn:hover,.mood-btn.active{background:rgba(74,247,196,.09);border-color:rgba(74,247,196,.28);color:var(--aurora1);}
.j-btn{width:100%;padding:12px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));border:none;color:#000;font-weight:700;font-size:.9rem;cursor:pointer;transition:all .22s;margin-top:4px;}
.j-btn:hover{transform:translateY(-2px);}
.j-err{background:rgba(255,107,107,.08);border:1px solid rgba(255,107,107,.2);border-radius:9px;padding:9px 13px;font-size:.78rem;color:#ff9999;margin-bottom:13px;}
.j-success{text-align:center;padding:24px 16px;}
.j-success .icon{font-size:3.2rem;margin-bottom:12px;}
.j-success h2{font-family:'Cinzel Decorative',cursive;color:var(--aurora1);margin-bottom:8px;font-size:1.1rem;}
.j-success p{color:rgba(255,255,255,.45);font-size:.82rem;line-height:1.62;margin-bottom:18px;}
.back-link{display:block;text-align:center;margin-top:11px;font-size:.73rem;color:rgba(255,255,255,.2);text-decoration:none;}
.privacy-note{text-align:center;font-size:.7rem;color:rgba(255,255,255,.18);margin-top:16px;line-height:1.52;padding:9px 12px;border:1px solid rgba(255,255,255,.05);border-radius:9px;}
</style>
</head><body>
<div id="cursor"></div><div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div><div class="aurora aurora3"></div>
<div class="j-wrap"><div class="j-box">
  <div class="j-brand">✍️ Your Space</div>
  <div class="j-sub">Write freely. This is your private sanctuary.<br>Only the MindScape founder reads these — never shared.</div>
  {% if success %}
  <div class="j-success">
    <div class="icon">🌙</div>
    <h2>Thank You for Sharing</h2>
    <p>Your words have been safely received. You are never alone in this sanctuary.</p>
    <a href="/" class="j-btn" style="display:inline-block;text-align:center;text-decoration:none;color:#000;">Return to Sanctuary</a>
  </div>
  {% else %}
  {% if error %}<div class="j-err">{{ error }}</div>{% endif %}
  <form method="POST">
    {% if not user %}<div class="field"><label>Your name (optional)</label><input name="author_name" type="text" placeholder="Anonymous is perfectly fine"></div>{% endif %}
    <div class="field">
      <label>How are you feeling?</label>
      <div class="mood-row">
        {% for m,e in [('anxious','😰'),('sad','😢'),('overwhelmed','😵'),('lonely','🫂'),('numb','😶'),('hopeful','🌱'),('grateful','🙏'),('neutral','😐')] %}
        <button type="button" class="mood-btn" data-mood="{{m}}" onclick="setMood('{{m}}',this)">{{e}} {{m}}</button>
        {% endfor %}
      </div>
      <input type="hidden" name="mood" id="moodVal" value="neutral">
    </div>
    <div class="field"><label>What's on your heart?</label><textarea name="content" rows="7" placeholder="Whatever you're carrying tonight... write it here." required></textarea></div>
    <button class="j-btn" type="submit">Send to MindScape ✦</button>
  </form>
  <div class="privacy-note">🔒 Read only by the MindScape creator. Never shared or sold.</div>
  {% endif %}
  <a href="/" class="back-link">← Back to sanctuary</a>
</div></div>
<script>window.setMood=function(m,el){document.getElementById('moodVal').value=m;document.querySelectorAll('.mood-btn').forEach(b=>b.classList.remove('active'));el.classList.add('active');};</script>""" + CURSOR_JS

# ── MY JOURNAL ────────────────────────────────────────────────
MY_JOURNAL_HTML = BASE_CSS + """
<title>MindScape — My Journal</title>
<style>
body{cursor:none;}
.wrap{position:relative;z-index:10;max-width:700px;margin:0 auto;padding:32px 18px 56px;}
.page-title{font-family:'Cinzel Decorative',cursive;font-size:1.7rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:5px;}
.page-sub{font-size:.8rem;color:rgba(255,255,255,.28);margin-bottom:24px;}
.entry-card{background:var(--glass);border:1px solid var(--border);border-radius:15px;padding:20px 22px;margin-bottom:14px;}
.entry-meta{display:flex;gap:10px;align-items:center;margin-bottom:10px;font-size:.7rem;color:rgba(255,255,255,.28);flex-wrap:wrap;}
.entry-mood{padding:2px 10px;border-radius:100px;background:rgba(74,247,196,.07);border:1px solid rgba(74,247,196,.14);color:var(--aurora1);}
.entry-content{font-size:.85rem;line-height:1.68;color:rgba(255,255,255,.76);white-space:pre-wrap;margin-bottom:10px;}
.admin-reply{background:rgba(123,107,255,.07);border:1px solid rgba(123,107,255,.16);border-radius:9px;padding:12px 14px;margin-top:8px;}
.reply-label{font-size:.62rem;letter-spacing:.18em;text-transform:uppercase;color:var(--aurora2);margin-bottom:5px;font-family:'Orbitron';}
.reply-text{font-size:.82rem;line-height:1.62;color:rgba(255,255,255,.72);}
.back-btn{display:inline-flex;align-items:center;gap:6px;padding:7px 18px;border-radius:100px;background:rgba(255,255,255,.04);border:1px solid var(--border);color:rgba(255,255,255,.5);font-size:.76rem;text-decoration:none;transition:all .22s;margin-bottom:22px;}
.back-btn:hover{background:rgba(255,255,255,.09);color:#fff;}
.write-btn{display:inline-flex;align-items:center;gap:6px;padding:8px 20px;border-radius:100px;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));color:#000;font-weight:700;font-size:.76rem;text-decoration:none;margin-left:8px;}
</style>
</head><body>
<div id="cursor"></div><div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div>
<div class="wrap">
  <a href="/" class="back-btn">← Sanctuary</a>
  <a href="/journal" class="write-btn">✍️ Write More</a>
  <div class="page-title">My Journal</div>
  <div class="page-sub">{{ entries|length }} entr{{ 'y' if entries|length==1 else 'ies' }}</div>
  {% if not entries %}
  <div style="text-align:center;color:rgba(255,255,255,.2);padding:36px;font-size:.88rem">Nothing yet. <a href="/journal" style="color:var(--aurora1)">Write something ✍️</a></div>
  {% endif %}
  {% for e in entries %}
  <div class="entry-card">
    <div class="entry-meta"><span>{{ e.created_on.strftime('%d %b %Y, %I:%M %p') }}</span><span class="entry-mood">{{ e.mood }}</span></div>
    <div class="entry-content">{{ e.content }}</div>
    {% if e.admin_reply %}
    <div class="admin-reply"><div class="reply-label">✦ Message from MindScape</div><div class="reply-text">{{ e.admin_reply }}</div><div style="font-size:.66rem;color:rgba(255,255,255,.2);margin-top:5px">{{ e.replied_on.strftime('%d %b %Y') }}</div></div>
    {% else %}<div style="font-size:.68rem;color:rgba(255,255,255,.16);margin-top:7px;font-style:italic">No reply yet.</div>{% endif %}
  </div>
  {% endfor %}
</div>""" + CURSOR_JS

# ── CONTACT PAGE ─────────────────────────────────────────────
CONTACT_HTML = BASE_CSS + """
<title>MindScape — Contact Us</title>
<style>
body{cursor:none;}
.wrap{position:relative;z-index:10;max-width:580px;margin:0 auto;padding:56px 18px;}
.page-title{font-family:'Cinzel Decorative',cursive;font-size:1.9rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:7px;text-align:center;}
.page-sub{text-align:center;font-size:.82rem;color:rgba(255,255,255,.3);margin-bottom:36px;line-height:1.65;}
.contact-card{background:var(--glass);border:1px solid var(--border);border-radius:18px;padding:28px;margin-bottom:16px;display:flex;align-items:center;gap:20px;transition:all .28s;}
.contact-card:hover{border-color:rgba(74,247,196,.18);background:rgba(74,247,196,.03);}
.contact-icon{font-size:2.2rem;flex-shrink:0;}
.contact-label{font-size:.62rem;letter-spacing:.22em;text-transform:uppercase;color:rgba(255,255,255,.28);margin-bottom:5px;font-family:'Orbitron';}
.contact-value{font-size:1rem;color:#fff;font-weight:300;}
.contact-value a{color:var(--aurora1);text-decoration:none;}
.note-box{background:rgba(123,107,255,.05);border:1px solid rgba(123,107,255,.13);border-radius:13px;padding:18px 22px;text-align:center;margin-top:24px;}
.note-box p{font-size:.82rem;color:rgba(255,255,255,.42);line-height:1.62;}
.note-box a{color:var(--aurora2);}
.back-btn{display:inline-flex;align-items:center;gap:6px;padding:7px 18px;border-radius:100px;background:rgba(255,255,255,.04);border:1px solid var(--border);color:rgba(255,255,255,.5);font-size:.76rem;text-decoration:none;margin-bottom:26px;}
</style>
</head><body>
<div id="cursor"></div><div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div><div class="aurora aurora3"></div>
<div class="wrap">
  <a href="/" class="back-btn">← Back</a>
  <div class="page-title">Contact Us</div>
  <div class="page-sub">We're real humans behind this sanctuary.<br>Reach out anytime — we care.</div>
  <div class="contact-card"><div class="contact-icon">📧</div><div><div class="contact-label">Email</div><div class="contact-value"><a href="mailto:{{ email }}">{{ email }}</a></div></div></div>
  <div class="contact-card"><div class="contact-icon">📞</div><div><div class="contact-label">Phone / WhatsApp</div><div class="contact-value">{{ phone }}</div></div></div>
  <div class="note-box"><p>💙 Going through something difficult? <a href="/journal">Write to us privately</a> through our feelings journal. We read every entry with care.</p></div>
</div>""" + CURSOR_JS

# ── DASHBOARD ─────────────────────────────────────────────────
DASHBOARD_HTML = BASE_CSS + """
<title>MindScape — Dashboard</title>
<style>
body{cursor:none;}
.db-wrap{position:relative;z-index:10;max-width:820px;margin:0 auto;padding:32px 18px 56px;}
.db-header{text-align:center;margin-bottom:28px;}
.db-brand{font-family:'Cinzel Decorative',cursive;font-size:1.7rem;background:linear-gradient(135deg,var(--aurora1),var(--aurora2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;}
.db-sub{font-size:.8rem;color:rgba(255,255,255,.28);margin-top:4px;}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin-bottom:24px;}
.stat-card{background:var(--glass);border:1px solid var(--border);border-radius:15px;padding:18px 16px;text-align:center;}
.stat-num{font-family:'Orbitron';font-size:1.6rem;color:var(--aurora1);}
.stat-label{font-size:.65rem;color:rgba(255,255,255,.28);letter-spacing:.16em;text-transform:uppercase;margin-top:4px;}
.section-title{font-family:'Orbitron';font-size:.64rem;letter-spacing:.26em;color:rgba(255,255,255,.2);text-transform:uppercase;margin:22px 0 11px;}
.history-table{width:100%;border-collapse:collapse;font-size:.78rem;}
.history-table th{color:var(--aurora1);font-family:'Orbitron';font-size:.58rem;letter-spacing:.16em;padding:6px 11px;border-bottom:1px solid var(--border);text-align:left;}
.history-table td{padding:6px 11px;border-bottom:1px solid rgba(255,255,255,.03);color:rgba(255,255,255,.6);}
.back-btn{display:inline-flex;align-items:center;gap:6px;padding:7px 18px;border-radius:100px;background:rgba(255,255,255,.04);border:1px solid var(--border);color:rgba(255,255,255,.5);font-size:.76rem;text-decoration:none;margin-bottom:20px;}
.back-btn:hover{background:rgba(255,255,255,.09);color:#fff;}
/* Mood chart */
#mood-chart-wrap{background:var(--glass);border:1px solid var(--border);border-radius:15px;padding:18px;margin-bottom:22px;}
.streak-cards{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:22px;}
.streak-card{background:linear-gradient(135deg,rgba(255,211,128,.06),rgba(74,247,196,.04));border:1px solid rgba(255,211,128,.12);border-radius:13px;padding:16px;text-align:center;}
.streak-n{font-family:'Orbitron';font-size:1.5rem;color:var(--gold);}
.streak-l{font-size:.62rem;color:rgba(255,255,255,.26);letter-spacing:.14em;text-transform:uppercase;margin-top:3px;}
/* artworks */
.art-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:10px;}
.art-thumb{border-radius:10px;overflow:hidden;border:1px solid var(--border);aspect-ratio:1;}
.art-thumb img{width:100%;height:100%;object-fit:cover;display:block;}
.art-thumb a{display:block;width:100%;height:100%;}
</style>
</head><body>
<div id="cursor"></div><div id="cursor-ring"></div>
<canvas id="stars-bg"></canvas>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div>
<div class="db-wrap">
  <a href="/" class="back-btn">← Games</a>
  <div class="db-header">
    <div class="db-brand">My Sanctuary</div>
    <div class="db-sub">{{ user.name }} 🌙</div>
  </div>

  <!-- Streak cards -->
  <div class="section-title">🔥 Streak</div>
  <div class="streak-cards">
    <div class="streak-card"><div class="streak-n">{{ user.current_streak or 0 }}</div><div class="streak-l">Current streak</div></div>
    <div class="streak-card"><div class="streak-n">{{ user.best_streak or 0 }}</div><div class="streak-l">Best streak</div></div>
    <div class="streak-card"><div class="streak-n">{{ user.total_days or 0 }}</div><div class="streak-l">Total days</div></div>
  </div>

  <!-- Stats -->
  <div class="section-title">📊 Overall</div>
  <div class="stat-grid">
    <div class="stat-card"><div class="stat-num">{{ scores|length }}</div><div class="stat-label">Sessions</div></div>
    <div class="stat-card"><div class="stat-num">{{ scores|map(attribute='score')|sum }}</div><div class="stat-label">Total Score</div></div>
    <div class="stat-card"><div class="stat-num">{{ scores|map(attribute='game')|unique|list|length }}</div><div class="stat-label">Games Tried</div></div>
    <div class="stat-card"><div class="stat-num">∞</div><div class="stat-label">Free Forever</div></div>
  </div>

  <!-- Mood chart -->
  <div class="section-title">🌙 Mood (30 days)</div>
  <div id="mood-chart-wrap">
    <canvas id="moodChart" height="120"></canvas>
    <div id="no-mood-data" style="display:none;text-align:center;color:rgba(255,255,255,.2);font-size:.82rem;padding:20px">No journal entries yet. <a href="/journal" style="color:var(--aurora1)">Write something →</a></div>
  </div>

  <!-- Artworks -->
  {% if artworks %}
  <div class="section-title">🎨 My Artworks</div>
  <div class="art-grid">
    {% for art in artworks %}
    <div class="art-thumb"><a href="/art/{{ art.share_id }}" target="_blank"><img src="{{ art.image_data }}" alt="{{ art.art_type }}"></a></div>
    {% endfor %}
  </div>
  {% endif %}

  <!-- History -->
  <div class="section-title">🎮 Recent Activity</div>
  {% if scores %}
  <table class="history-table">
    <thead><tr><th>Game</th><th>Score</th><th>Date</th></tr></thead>
    <tbody>{% for s in scores %}<tr><td>{{ s.game.title() }}</td><td>{{ s.score }}</td><td>{{ s.played_on.strftime('%d %b %Y') }}</td></tr>{% endfor %}</tbody>
  </table>
  {% else %}
  <div style="text-align:center;color:rgba(255,255,255,.2);padding:24px;font-size:.86rem">No games played yet ✦</div>
  {% endif %}
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<script>
(async function(){
  try{
    const r=await fetch('/api/mood-data');
    const d=await r.json();
    if(!d.length){document.getElementById('no-mood-data').style.display='block';document.getElementById('moodChart').style.display='none';return;}
    const moodColors={hopeful:'#4af7c4',grateful:'#4af7c4',neutral:'#7b6bff',numb:'#7b6bff',lonely:'#ff6bdb',anxious:'#ff6b6b',sad:'#ff6b6b',overwhelmed:'#ff6b6b'};
    new Chart(document.getElementById('moodChart'),{
      type:'line',
      data:{labels:d.map(x=>x.date),datasets:[{label:'Mood',data:d.map(x=>x.score),borderColor:'rgba(74,247,196,.7)',backgroundColor:'rgba(74,247,196,.06)',tension:.4,fill:true,pointBackgroundColor:d.map(x=>moodColors[x.mood]||'#7b6bff'),pointRadius:5,pointHoverRadius:7}]},
      options:{responsive:true,plugins:{legend:{display:false},tooltip:{callbacks:{label:ctx=>{const moods=['','Stressed','Struggling','Neutral','OK','Positive'];return moods[ctx.raw]||'Mood: '+ctx.raw;}}}},scales:{y:{min:0,max:6,ticks:{stepSize:1,color:'rgba(255,255,255,.25)',font:{size:10},callback:v=>{return ['','Stressed','Struggling','Neutral','OK','Positive',''][v]||'';}},grid:{color:'rgba(255,255,255,.05)'}},x:{ticks:{color:'rgba(255,255,255,.25)',font:{size:10},maxRotation:45},grid:{color:'rgba(255,255,255,.04)'}}}}}
    );
  }catch(e){document.getElementById('no-mood-data').style.display='block';document.getElementById('moodChart').style.display='none';}
})();
</script>""" + CURSOR_JS

# ── ADMIN PANEL ───────────────────────────────────────────────
ADMIN_HTML = BASE_CSS + """
<title>MindScape — Admin</title>
<style>
body{cursor:default;}
.admin-wrap{position:relative;z-index:10;max-width:940px;margin:0 auto;padding:32px 18px 56px;}
.admin-title{font-family:'Cinzel Decorative',cursive;font-size:1.5rem;color:var(--aurora3);margin-bottom:3px;}
.admin-sub{font-size:.78rem;color:rgba(255,255,255,.26);margin-bottom:28px;}
.section-title{font-family:'Orbitron';font-size:.66rem;letter-spacing:.28em;color:rgba(255,255,255,.2);text-transform:uppercase;margin:24px 0 11px;padding-bottom:7px;border-bottom:1px solid var(--border);}
.entry-card{background:var(--glass);border:1px solid var(--border);border-radius:13px;padding:18px;margin-bottom:12px;}
.entry-meta{font-size:.7rem;color:rgba(255,255,255,.28);margin-bottom:7px;}
.entry-author{color:var(--aurora1);font-weight:500;}
.entry-mood{display:inline-block;padding:2px 9px;border-radius:100px;background:rgba(74,247,196,.07);color:var(--aurora1);border:1px solid rgba(74,247,196,.14);font-size:.62rem;margin-left:7px;}
.entry-content{font-size:.83rem;line-height:1.62;color:rgba(255,255,255,.7);white-space:pre-wrap;margin-bottom:12px;}
.reply-box{display:flex;gap:7px;margin-top:8px;}
.reply-box textarea{flex:1;background:rgba(255,255,255,.04);border:1px solid var(--border);border-radius:8px;padding:8px 11px;color:#fff;font-family:'Raleway';font-size:.8rem;outline:none;resize:vertical;}
.reply-box textarea:focus{border-color:var(--aurora2);}
.reply-btn{padding:7px 16px;border-radius:100px;background:linear-gradient(135deg,var(--aurora2),var(--aurora3));border:none;color:#fff;font-weight:600;cursor:pointer;font-size:.75rem;white-space:nowrap;align-self:flex-end;}
.existing-reply{background:rgba(123,107,255,.07);border:1px solid rgba(123,107,255,.16);border-radius:8px;padding:10px 13px;margin-top:7px;font-size:.8rem;color:rgba(255,255,255,.7);}
.back-btn{display:inline-flex;align-items:center;gap:6px;padding:7px 18px;border-radius:100px;background:rgba(255,255,255,.04);border:1px solid var(--border);color:rgba(255,255,255,.5);font-size:.76rem;text-decoration:none;margin-bottom:20px;}
.users-table{width:100%;border-collapse:collapse;font-size:.78rem;}
.users-table th{color:var(--aurora1);font-family:'Orbitron';font-size:.58rem;letter-spacing:.16em;padding:6px 11px;border-bottom:1px solid var(--border);text-align:left;}
.users-table td{padding:6px 11px;border-bottom:1px solid rgba(255,255,255,.03);color:rgba(255,255,255,.6);}
.email-note{font-size:.68rem;color:rgba(74,247,196,.5);margin-left:8px;}
</style>
</head><body>
<div id="stars-bg"></div>
<div class="aurora aurora1"></div><div class="aurora aurora2"></div>
<div class="admin-wrap">
  <a href="/" class="back-btn">← Back</a>
  <div class="admin-title">🔐 Admin Panel</div>
  <div class="admin-sub">{{ user.email }} · Journal entries + user management</div>
  <div class="section-title">Journal Entries ({{ entries|length }})</div>
  {% if not entries %}<div style="color:rgba(255,255,255,.2);font-size:.86rem;padding:18px">No entries yet.</div>{% endif %}
  {% for e in entries %}
  <div class="entry-card">
    <div class="entry-meta">
      <span class="entry-author">{{ e.author_name }}</span><span class="entry-mood">{{ e.mood }}</span>
      <span style="margin-left:7px">· {{ e.created_on.strftime('%d %b %Y %H:%M') }}</span>
      {% if e.user_id %}<span style="margin-left:7px">· Registered</span>{% else %}<span style="margin-left:7px">· Guest</span>{% endif %}
    </div>
    <div class="entry-content">{{ e.content }}</div>
    {% if e.admin_reply %}<div class="existing-reply"><strong style="color:var(--aurora2)">Your reply:</strong> {{ e.admin_reply }}</div>{% endif %}
    <form method="POST" action="/admin/reply/{{ e.id }}">
      <div class="reply-box">
        <textarea name="reply" rows="2" placeholder="Write a gentle reply...">{{ e.admin_reply or '' }}</textarea>
        <button class="reply-btn" type="submit">{{ 'Update' if e.admin_reply else 'Reply' }}</button>
      </div>
    </form>
    {% if e.admin_reply and e.user_id %}<span class="email-note">✉️ Email sent to user on reply</span>{% endif %}
  </div>
  {% endfor %}
  <div class="section-title">Users ({{ users|length }})</div>
  <table class="users-table">
    <thead><tr><th>#</th><th>Name</th><th>Email</th><th>Status</th><th>Streak</th><th>Joined</th></tr></thead>
    <tbody>
    {% for u in users %}<tr><td>{{ loop.index }}</td><td>{{ u.name }}</td><td>{{ u.email }}</td><td>Free Forever</td><td>🔥 {{ u.current_streak or 0 }}</td><td>{{ u.created_on.strftime('%d %b %Y') }}</td></tr>{% endfor %}
    </tbody>
  </table>
</div>
<script>const sc=document.getElementById('stars-bg');if(sc){const sx=sc.getContext('2d');function iS(){sc.width=innerWidth;sc.height=innerHeight;}iS();window.addEventListener('resize',iS);}</script>
"""

# ── DB init & run ─────────────────────────────────────────────
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        print("\n" + "="*62)
        print("  🌌  MindScape Night Sanctuary  v3.0  🌌")
        print("="*62)
        print(f"  URL           : http://localhost:5000")
        print(f"  Access        : Unlimited free — no paywall")
        print(f"  Admin email   : {ADMIN_EMAIL}")
        print(f"  AI Chatbot    : {'✅ Ready' if ANTHROPIC_KEY else '⚠️  Set ANTHROPIC_API_KEY'}")
        print(f"  Email notify  : {'✅ Ready' if app.config['MAIL_USERNAME'] else '⚠️  Set MAIL_USERNAME + MAIL_PASSWORD'}")
        print("="*62)
        print("\n  New in v3.0:")
        print("  🔊 Ambient sound engine (rain/ocean/forest/cosmos)")
        print("  🔥 Daily streak tracker with milestones")
        print("  📧 Auto-email on admin journal reply")
        print("  📊 30-day mood analytics chart (dashboard)")
        print("  📱 PWA — installable on phone homescreen")
        print("  😴 Sleep timer (10/20/30/60 min auto-dim)")
        print("  🧘 Guided Meditation (7th game)")
        print("  🎨 Share artwork with public link")
        print("  🔑 Forgot password flow")
        print("="*62 + "\n")

    import threading, webbrowser, time
    def open_browser():
        time.sleep(1.4)
        webbrowser.open("http://localhost:5000")
    threading.Thread(target=open_browser, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, debug=False)