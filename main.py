from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
import models
from database import engine, get_db
import ranking_agent

import os
import requests as http_requests
import openai
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
try:
    import sendgrid
    from sendgrid.helpers.mail import Mail
    SENDGRID_AVAILABLE = True
except ImportError:
    SENDGRID_AVAILABLE = False
from dotenv import load_dotenv

load_dotenv()

# Create the database tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="HR Agent API")

# ── Configuration ──────────────────────────────────────────────
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")


# ── Pydantic Request Models ───────────────────────────────────

class JobSourceConfig(BaseModel):
    job_description: str
    keywords: str
    num_candidates: int = 5
    # Optional: override the default scoring rubric for this specific JD
    scoring_config: Optional[Dict[str, Any]] = None
    company_tiers: Optional[Dict[str, Any]] = None
    college_tiers: Optional[Dict[str, Any]] = None

class InviteRequest(BaseModel):
    emails: List[str]


# ── Utility ────────────────────────────────────────────────────

def is_placeholder(value: str) -> bool:
    """Detect placeholder / dummy API key values."""
    if not value:
        return True
    markers = ("your_", "placeholder", "xxx", "changeme", "replace_", "todo", "_here")
    return any(m in value.lower() for m in markers)


# ── ContactOut: Search ─────────────────────────────────────────

def search_contactout(keywords: str, num_candidates: int):
    api_key = os.getenv("CONTACTOUT_API_KEY", "")
    if is_placeholder(api_key):
        print("[MOCK] ContactOut search - returning rich dummy candidates")
        return [
            {
                "name": "Arjun Mehta",
                "linkedin_url": "linkedin.com/in/arjunmehta",
                "title": "Senior Python Developer",
                "skills": "Python, FastAPI, AWS, Docker, PostgreSQL, Redis, Kubernetes",
                "experience_years": 5,
                "location": "Bangalore, India",
                "current_company": "Flipkart",
                "previous_companies": ["Wipro", "TCS"],
                "college": "IIT Bombay",
                "education": "B.Tech Computer Science",
                "certifications": "AWS Solutions Architect",
                "employment_history": [
                    {"company": "Flipkart", "start": "2021-01", "end": "present"},
                    {"company": "Wipro", "start": "2019-06", "end": "2020-12"},
                ],
            },
            {
                "name": "Priya Sharma",
                "linkedin_url": "linkedin.com/in/priyasharma",
                "title": "Backend Engineer",
                "skills": "Python, Django, MySQL, Docker",
                "experience_years": 3,
                "location": "Pune, India",
                "current_company": "Infosys",
                "previous_companies": ["Capgemini"],
                "college": "NIT Pune",
                "education": "B.Tech Information Technology",
                "certifications": "",
                "employment_history": [
                    {"company": "Infosys", "start": "2022-03", "end": "present"},
                    {"company": "Capgemini", "start": "2021-01", "end": "2022-02"},
                ],
            },
            {
                "name": "Rahul Nair",
                "linkedin_url": "linkedin.com/in/rahulnair",
                "title": "Full Stack Developer",
                "skills": "JavaScript, React, Node.js, MongoDB",
                "experience_years": 4,
                "location": "Mumbai, India",
                "current_company": "Startup XYZ",
                "previous_companies": ["Cognizant"],
                "college": "Mumbai University",
                "education": "B.E. Computer Engineering",
                "certifications": "",
                "employment_history": [
                    {"company": "Startup XYZ", "start": "2023-01", "end": "present"},
                    {"company": "Cognizant", "start": "2020-06", "end": "2022-12"},
                ],
            },
            {
                "name": "Sneha Reddy",
                "linkedin_url": "linkedin.com/in/snehareddy",
                "title": "Python Developer",
                "skills": "Python, FastAPI, PostgreSQL, AWS, Docker, CI/CD",
                "experience_years": 6,
                "location": "Hyderabad, India",
                "current_company": "Amazon",
                "previous_companies": ["Zoho", "Freshworks"],
                "college": "BITS Pilani",
                "education": "B.E. Computer Science",
                "certifications": "AWS Developer Associate",
                "employment_history": [
                    {"company": "Amazon", "start": "2022-06", "end": "present"},
                    {"company": "Zoho", "start": "2020-01", "end": "2022-05"},
                    {"company": "Freshworks", "start": "2018-07", "end": "2019-12"},
                ],
            },
            {
                "name": "Karan Verma",
                "linkedin_url": "linkedin.com/in/karanverma",
                "title": "Junior Software Engineer",
                "skills": "Python, Flask",
                "experience_years": 1,
                "location": "Delhi, India",
                "current_company": "Unknown Firm",
                "previous_companies": [],
                "college": "Delhi College of Engineering",
                "education": "B.Tech",
                "certifications": "",
                "employment_history": [
                    {"company": "Unknown Firm", "start": "2024-01", "end": "present"},
                ],
            },
        ]
    headers = {"authorization": f"Bearer {api_key}"}
    response = http_requests.get(
        f"https://api.contactout.com/v1/search?title={keywords}&limit={num_candidates}",
        headers=headers,
    )
    return response.json().get("candidates", [])


# ── ContactOut: Enrich ─────────────────────────────────────────

def enrich_contactout(linkedin_url: str):
    api_key = os.getenv("CONTACTOUT_API_KEY", "")
    if is_placeholder(api_key):
        # All dummy candidates map to your inbox so you receive every invite
        mock_map = {
            "linkedin.com/in/arjunmehta":   "krishna.patil@diacto.com",
            "linkedin.com/in/priyasharma":  "krishna.patil@diacto.com",
            "linkedin.com/in/rahulnair":    "krishna.patil@diacto.com",
            "linkedin.com/in/snehareddy":   "krishna.patil@diacto.com",
            "linkedin.com/in/karanverma":   "krishna.patil@diacto.com",
        }
        email = mock_map.get(
            linkedin_url, f"{linkedin_url.split('/')[-1]}@example.com"
        )
        print(f"[MOCK] ContactOut enrich: {linkedin_url} -> {email}")
        return email
    headers = {"authorization": f"Bearer {api_key}"}
    response = http_requests.get(
        f"https://api.contactout.com/v1/enrich?profile={linkedin_url}",
        headers=headers,
    )
    return response.json().get("email", "")


# ── Ranking: Deterministic Agent ─────────────────────────────────────────

def rank_candidates(job_description: str, candidates: List[dict],
                    scoring_config=None, company_tiers=None, college_tiers=None):
    """Thin wrapper: uses mock scores when no OpenAI key, else calls the deterministic agent."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    if is_placeholder(api_key):
        print("[MOCK] Ranking — no OpenAI key, assigning mock scores")
        threshold = (scoring_config or ranking_agent.DEFAULT_SCORING_CONFIG).get("threshold", 6.0)
        for i, c in enumerate(candidates):
            c["rank_score"] = 9 - i
            c["rank_score_float"] = float(9 - i)
            c["rank_decision"] = "PASS" if (9 - i) >= threshold else "REJECT"
            c["rank_reason"] = "Mock ranking (no API key)"
            c["rank_breakdown"] = []
            c["rank_confidence"] = 100
        return candidates

    client = openai.Client(api_key=api_key)
    return ranking_agent.run_deterministic_ranking(
        openai_client=client,
        job_description=job_description,
        candidates=candidates,
        scoring_config=scoring_config,
        company_tiers=company_tiers,
        college_tiers=college_tiers,
    )




# ── Email: SendGrid + SMTP Sender ─────────────────────────────

def send_email(to_email: str, subject: str, html_body: str) -> bool:
    """Send HTML email via SendGrid API (preferred) or SMTP fallback."""

    # ── SendGrid path ──────────────────────────────────────────
    sg_key = os.getenv("SENDGRID_API_KEY", "")
    sg_from = os.getenv("SENDGRID_FROM", "")

    if sg_key and sg_from and SENDGRID_AVAILABLE:
        try:
            message = Mail(
                from_email=sg_from,
                to_emails=to_email,
                subject=subject,
                html_content=html_body,
            )
            sg = sendgrid.SendGridAPIClient(api_key=sg_key)
            response = sg.send(message)
            if response.status_code in (200, 202):
                print(f"  [SENDGRID] Email sent → {to_email} | Subject: {subject}")
                return True
            else:
                print(f"  [SENDGRID] Unexpected status {response.status_code}: {response.body}")
        except Exception as e:
            print(f"  [SENDGRID ERROR] {e}")
        return False

    # ── SMTP fallback ──────────────────────────────────────────
    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    smtp_from = os.getenv("SMTP_FROM", smtp_user)

    if smtp_host and smtp_user:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = smtp_from
            msg["To"] = to_email
            msg.attach(MIMEText(html_body, "html"))
            with smtplib.SMTP(smtp_host, smtp_port) as server:
                server.starttls()
                server.login(smtp_user, smtp_password)
                server.sendmail(smtp_from, to_email, msg.as_string())
            print(f"  [SMTP] Email sent → {to_email} | Subject: {subject}")
            return True
        except Exception as e:
            print(f"  [SMTP ERROR] {e}")
            return False

    # ── No transport configured ────────────────────────────────
    print(f"\n  [EMAIL NOT SENT - No transport configured]")
    print(f"  To:      {to_email}")
    print(f"  Subject: {subject}\n")
    return False


# ── Email Template ─────────────────────────────────────────────

def build_invite_email(job_id: str, candidate_name: str, invite_id: int):
    """Return (subject, html_body) for an invite email."""
    apply_url = f"{BASE_URL}/track/{invite_id}/apply"
    not_interested_url = f"{BASE_URL}/track/{invite_id}/not-interested"

    subject = f"You're invited to apply - Job {job_id}"

    html = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f4f4f7;font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;">
  <div style="max-width:600px;margin:40px auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,0.08);">

    <!-- Header -->
    <div style="background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);padding:32px 40px;text-align:center;">
      <h1 style="color:#fff;margin:0;font-size:24px;font-weight:600;">You're Invited!</h1>
      <p style="color:rgba(255,255,255,0.85);margin:8px 0 0;font-size:14px;">A new opportunity awaits</p>
    </div>

    <!-- Body -->
    <div style="padding:40px;">
      <p style="color:#333;font-size:16px;line-height:1.6;margin:0 0 16px;">
        Hi <strong>{candidate_name}</strong>,
      </p>
      <p style="color:#555;font-size:15px;line-height:1.6;margin:0 0 24px;">
        We found your profile to be a great match for our open position.
        We'd love to invite you to apply for <strong>Job {job_id}</strong>.
      </p>

      <!-- Job card -->
      <div style="background:#f8f9fb;border-left:4px solid #667eea;border-radius:8px;padding:20px;margin:0 0 32px;">
        <p style="color:#333;font-size:14px;margin:0;font-weight:600;">Position Reference</p>
        <p style="color:#667eea;font-size:18px;margin:8px 0 0;font-weight:700;">{job_id}</p>
      </div>

      <p style="color:#555;font-size:15px;line-height:1.6;margin:0 0 32px;">
        Please let us know your interest by clicking one of the buttons below:
      </p>

      <!-- Buttons -->
      <div style="text-align:center;margin:0 0 24px;">
        <a href="{apply_url}"
           style="display:inline-block;background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);color:#fff;text-decoration:none;padding:14px 40px;border-radius:8px;font-size:16px;font-weight:600;margin:0 8px 12px;">
          ✅ I'm Interested - Apply
        </a>
        <br>
        <a href="{not_interested_url}"
           style="display:inline-block;background:#f4f4f7;color:#666;text-decoration:none;padding:12px 32px;border-radius:8px;font-size:14px;font-weight:500;margin:0 8px;border:1px solid #ddd;">
          ❌ Not Interested
        </a>
      </div>

      <!-- Plain text links (always visible) -->
      <div style="background:#f0f4ff;border-radius:8px;padding:16px;margin:0 0 16px;font-size:13px;color:#555;">
        <p style="margin:0 0 8px;font-weight:600;color:#333;">Or copy these links directly into your browser:</p>
        <p style="margin:0 0 4px;">✅ Apply: <a href="{apply_url}" style="color:#667eea;word-break:break-all;">{apply_url}</a></p>
        <p style="margin:0;">❌ Not Interested: <a href="{not_interested_url}" style="color:#999;word-break:break-all;">{not_interested_url}</a></p>
      </div>
    </div>

    <!-- Footer -->
    <div style="background:#f8f9fb;padding:20px 40px;text-align:center;border-top:1px solid #eee;">
      <p style="color:#999;font-size:12px;margin:0;">
        This is an automated message from the HR Agent system.
        <br>Invite ID: #{invite_id}
      </p>
    </div>
  </div>
</body>
</html>"""

    return subject, html


# ── Tracking Confirmation Pages ────────────────────────────────

def tracking_page_html(title: str, message: str, icon: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
  <title>{title}</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
</head>
<body style="margin:0;padding:0;background:#f4f4f7;font-family:'Inter','Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;">
  <div style="background:#fff;border-radius:16px;padding:48px;text-align:center;max-width:480px;box-shadow:0 8px 32px rgba(0,0,0,0.1);">
    <div style="font-size:64px;margin-bottom:24px;">{icon}</div>
    <h1 style="color:#333;font-size:24px;margin:0 0 12px;">{title}</h1>
    <p style="color:#666;font-size:16px;line-height:1.6;margin:0;">{message}</p>
    <div style="margin-top:32px;padding-top:24px;border-top:1px solid #eee;">
      <a href="{BASE_URL}/dashboard"
         style="color:#667eea;font-size:13px;text-decoration:none;">View Dashboard</a>
      <span style="color:#ccc;margin:0 8px;">|</span>
      <span style="color:#999;font-size:13px;">You can close this page.</span>
    </div>
  </div>
</body>
</html>"""


# ═══════════════════════════════════════════════════════════════
# API ENDPOINTS
# ═══════════════════════════════════════════════════════════════

# ── Process 1: Source → Rank → Enrich ──────────────────────────

@app.post("/jobs/{job_id}/source")
def source_candidates(job_id: str, config: JobSourceConfig, db: Session = Depends(get_db)):
    """
    Process 1: Search, rank, and enrich candidates for a job.
    Uses ContactOut for search/enrichment and OpenAI for ranking.
    """
    # 1. Search (ContactOut)
    candidates_found = search_contactout(config.keywords, config.num_candidates)
    print(f"\n[SOURCE] Found {len(candidates_found)} candidates")

    # 2. Rank (Deterministic Agent)
    ranked_candidates = rank_candidates(
        job_description=config.job_description,
        candidates=candidates_found,
        scoring_config=config.scoring_config,
        company_tiers=config.company_tiers,
        college_tiers=config.college_tiers,
    )

    created_candidates = []
    for cand_data in ranked_candidates:
        decision = cand_data.get("rank_decision", "REJECT")
        score = cand_data.get("rank_score_float", 0.0)
        if decision != "PASS":
            print(f"  ❌ {cand_data.get('name')} REJECTED (score {score:.2f})")
            continue

        print(f"  ✔️ {cand_data.get('name')} PASSED (score {score:.2f}) — proceeding to enrichment")

        # 3. Enrich (ContactOut)
        email = enrich_contactout(cand_data.get("linkedin_url", ""))
        if not email:
            print(f"  X {cand_data.get('name')} skipped (no email from enrichment)")
            continue

        # Save to DB (upsert)
        db_cand = db.query(models.Candidate).filter(models.Candidate.email == email).first()
        if not db_cand:
            db_cand = models.Candidate(
                job_id=job_id,
                name=cand_data.get("name", "Unknown"),
                email=email,
                rank_score=round(score),
                enriched=True,
            )
            db.add(db_cand)
            db.commit()
            db.refresh(db_cand)
            print(f"  + {db_cand.name} | {db_cand.email} | Score: {score:.2f}")
        else:
            print(f"  ~ {db_cand.name} already exists")

        created_candidates.append(
            {
                "id": db_cand.id,
                "name": db_cand.name,
                "email": db_cand.email,
                "rank_score": db_cand.rank_score,
                "enriched": db_cand.enriched,
            }
        )

    return {"message": "Sourcing complete", "candidates": created_candidates}


# ── Process 2: Send Invites ────────────────────────────────────

@app.post("/jobs/{job_id}/invites")
def send_invites(job_id: str, request: InviteRequest, db: Session = Depends(get_db)):
    """
    Process 2: Create invite records and send emails with tracking links.
    """
    results = []
    for email_addr in request.emails:
        # Find or create candidate
        candidate = db.query(models.Candidate).filter(
            models.Candidate.email == email_addr
        ).first()
        if not candidate:
            candidate = models.Candidate(
                job_id=job_id, email=email_addr, enriched=False
            )
            db.add(candidate)
            db.commit()
            db.refresh(candidate)

        # Create Invite
        invite = models.Invite(
            email=email_addr,
            job_id=job_id,
            invite_sent=1,
            marked_not_interested=0,
            marked_applied=0,
            status="sent",
            follow_up_count=0,
        )
        db.add(invite)
        db.commit()
        db.refresh(invite)

        # Build and send the email
        candidate_name = candidate.name or email_addr.split("@")[0]
        subject, html_body = build_invite_email(job_id, candidate_name, invite.id)
        email_sent = send_email(email_addr, subject, html_body)

        # Log email to DB
        email_log = models.EmailLog(
            invite_id=invite.id,
            recipient=email_addr,
            subject=subject,
            body=f"HTML invite email for {email_addr}",
            type="initial",
        )
        db.add(email_log)
        db.commit()

        # Build tracking links
        apply_url = f"{BASE_URL}/track/{invite.id}/apply"
        ni_url = f"{BASE_URL}/track/{invite.id}/not-interested"

        print(f"\n  [TRACKING LINKS for {email_addr}]")
        print(f"    Apply:          {apply_url}")
        print(f"    Not Interested: {ni_url}")

        results.append(
            {
                "email": email_addr,
                "invite_id": invite.id,
                "email_sent": email_sent,
                "status": "email sent" if email_sent else "logged (configure SMTP to send)",
                "tracking_links": {
                    "apply": apply_url,
                    "not_interested": ni_url,
                },
            }
        )

    return {"message": "Invites processed", "results": results}


# ── Tracking Endpoints (GET - clickable from emails) ──────────

@app.get("/track/{invite_id}/apply", response_class=HTMLResponse)
def track_apply(invite_id: int, db: Session = Depends(get_db)):
    """Candidate clicks 'Apply' link from the email."""
    invite = db.query(models.Invite).filter(models.Invite.id == invite_id).first()
    if not invite:
        return HTMLResponse(
            tracking_page_html(
                "Not Found",
                "This invite link is invalid or has expired.",
                "&#10067;",
            ),
            status_code=404,
        )

    if invite.status in ("applied", "not_interested"):
        return HTMLResponse(
            tracking_page_html(
                "Already Responded",
                f"You have already responded to this invite. Current status: {invite.status}.",
                "&#8505;&#65039;",
            )
        )

    invite.marked_applied = 1
    invite.status = "applied"
    db.commit()

    print(f"\n  [TRACKING] Invite #{invite_id} ({invite.email}) -> APPLIED")

    return HTMLResponse(
        tracking_page_html(
            "Application Received!",
            "Thank you for your interest! We have recorded your application and our team will be in touch shortly.",
            "&#127881;",
        )
    )


@app.get("/track/{invite_id}/not-interested", response_class=HTMLResponse)
def track_not_interested(invite_id: int, db: Session = Depends(get_db)):
    """Candidate clicks 'Not Interested' link from the email."""
    invite = db.query(models.Invite).filter(models.Invite.id == invite_id).first()
    if not invite:
        return HTMLResponse(
            tracking_page_html(
                "Not Found",
                "This invite link is invalid or has expired.",
                "&#10067;",
            ),
            status_code=404,
        )

    if invite.status in ("applied", "not_interested"):
        return HTMLResponse(
            tracking_page_html(
                "Already Responded",
                f"You have already responded to this invite. Current status: {invite.status}.",
                "&#8505;&#65039;",
            )
        )

    invite.marked_not_interested = 1
    invite.status = "not_interested"
    db.commit()

    print(f"\n  [TRACKING] Invite #{invite_id} ({invite.email}) -> NOT INTERESTED")

    return HTMLResponse(
        tracking_page_html(
            "Response Recorded",
            "Thank you for letting us know. We will not send further follow-ups for this position.",
            "&#128075;",
        )
    )


# ── Original POST tracking endpoints (API usage) ──────────────

@app.post("/invites/{invite_id}/apply")
def mark_applied(invite_id: int, db: Session = Depends(get_db)):
    invite = db.query(models.Invite).filter(models.Invite.id == invite_id).first()
    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found")
    invite.marked_applied = 1
    invite.status = "applied"
    db.commit()
    return {"message": "Marked as applied"}


@app.post("/invites/{invite_id}/not_interested")
def mark_not_interested(invite_id: int, db: Session = Depends(get_db)):
    invite = db.query(models.Invite).filter(models.Invite.id == invite_id).first()
    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found")
    invite.marked_not_interested = 1
    invite.status = "not_interested"
    db.commit()
    return {"message": "Marked as not interested"}


# ── Dashboard ──────────────────────────────────────────────────

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(db: Session = Depends(get_db)):
    """Live dashboard showing candidates, invites, and email logs."""
    candidates = db.query(models.Candidate).all()
    invites = db.query(models.Invite).all()
    email_logs = db.query(models.EmailLog).all()

    # Build candidate rows
    cand_rows = ""
    for c in candidates:
        cand_rows += f"""<tr>
          <td>{c.id}</td><td>{c.name or '-'}</td><td>{c.email}</td>
          <td>{c.job_id}</td><td>{c.rank_score}</td>
          <td>{'Yes' if c.enriched else 'No'}</td>
        </tr>"""

    # Build invite rows
    inv_rows = ""
    status_colors = {
        "sent": "#3498db",
        "applied": "#27ae60",
        "not_interested": "#e74c3c",
        "pending": "#f39c12",
    }
    for inv in invites:
        color = status_colors.get(inv.status, "#95a5a6")
        apply_link = f"{BASE_URL}/track/{inv.id}/apply"
        ni_link = f"{BASE_URL}/track/{inv.id}/not-interested"
        actions = ""
        if inv.status == "sent":
            actions = f"""<a href="{apply_link}" style="color:#27ae60;margin-right:8px;">Apply</a>
                          <a href="{ni_link}" style="color:#e74c3c;">Not Interested</a>"""
        inv_rows += f"""<tr>
          <td>{inv.id}</td><td>{inv.email}</td><td>{inv.job_id}</td>
          <td><span style="background:{color};color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600;">{inv.status}</span></td>
          <td>{inv.follow_up_count}</td>
          <td>{inv.sent_at.strftime('%Y-%m-%d %H:%M') if inv.sent_at else '-'}</td>
          <td>{actions}</td>
        </tr>"""

    # Build email log rows
    log_rows = ""
    for log in email_logs:
        type_color = "#3498db" if log.type == "initial" else "#f39c12"
        log_rows += f"""<tr>
          <td>{log.id}</td><td>{log.invite_id}</td><td>{log.recipient}</td>
          <td><span style="background:{type_color};color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;">{log.type}</span></td>
          <td>{log.subject or '-'}</td>
          <td>{log.sent_at.strftime('%Y-%m-%d %H:%M') if log.sent_at else '-'}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html>
<head>
  <title>HR Agent Dashboard</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="refresh" content="10">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{ background:#0f0f1a; color:#e0e0e0; font-family:'Inter',sans-serif; padding:32px; }}
    h1 {{ font-size:28px; font-weight:700; margin-bottom:8px;
          background:linear-gradient(135deg,#667eea,#764ba2); -webkit-background-clip:text;
          -webkit-text-fill-color:transparent; }}
    .subtitle {{ color:#888; font-size:14px; margin-bottom:32px; }}
    .section {{ background:#1a1a2e; border-radius:12px; padding:24px; margin-bottom:24px;
                border:1px solid #2a2a3e; }}
    .section h2 {{ font-size:18px; font-weight:600; margin-bottom:16px; color:#fff; }}
    .badge {{ display:inline-block; background:#667eea; color:#fff; padding:2px 10px;
              border-radius:10px; font-size:12px; font-weight:600; margin-left:8px; }}
    table {{ width:100%; border-collapse:collapse; font-size:13px; }}
    th {{ text-align:left; padding:10px 12px; color:#888; font-weight:500;
          border-bottom:1px solid #2a2a3e; font-size:11px; text-transform:uppercase;
          letter-spacing:0.5px; }}
    td {{ padding:10px 12px; border-bottom:1px solid #1f1f35; }}
    tr:hover td {{ background:rgba(102,126,234,0.05); }}
    a {{ color:#667eea; text-decoration:none; font-weight:500; }}
    a:hover {{ text-decoration:underline; }}
    .empty {{ text-align:center; padding:32px; color:#555; }}
  </style>
</head>
<body>
  <h1>HR Agent Dashboard</h1>
  <p class="subtitle">Auto-refreshes every 10 seconds &bull; {len(candidates)} candidates &bull; {len(invites)} invites &bull; {len(email_logs)} emails</p>

  <!-- Candidates -->
  <div class="section">
    <h2>Candidates <span class="badge">{len(candidates)}</span></h2>
    {'<table><tr><th>ID</th><th>Name</th><th>Email</th><th>Job</th><th>Score</th><th>Enriched</th></tr>' + cand_rows + '</table>' if candidates else '<p class="empty">No candidates yet. Run the sourcing endpoint.</p>'}
  </div>

  <!-- Invites -->
  <div class="section">
    <h2>Invites <span class="badge">{len(invites)}</span></h2>
    {'<table><tr><th>ID</th><th>Email</th><th>Job</th><th>Status</th><th>Follow-ups</th><th>Sent</th><th>Actions</th></tr>' + inv_rows + '</table>' if invites else '<p class="empty">No invites yet.</p>'}
  </div>

  <!-- Email Logs -->
  <div class="section">
    <h2>Email Logs <span class="badge">{len(email_logs)}</span></h2>
    {'<table><tr><th>ID</th><th>Invite</th><th>Recipient</th><th>Type</th><th>Subject</th><th>Sent</th></tr>' + log_rows + '</table>' if email_logs else '<p class="empty">No emails logged yet.</p>'}
  </div>
</body>
</html>"""

    return HTMLResponse(html)
