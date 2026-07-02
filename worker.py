import time
import os
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
import models
from database import SessionLocal
from dotenv import load_dotenv

load_dotenv()

# ── Config ─────────────────────────────────────────────────────
FOLLOW_UP_INTERVAL_MINUTES = 5      # wait 5 min between follow-ups
MAX_FOLLOW_UPS = 3                  # send at most 3 follow-up emails
CHECK_INTERVAL_SECONDS = 60         # check every 60s

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")

# ── SendGrid sender ─────────────────────────────────────────────
try:
    import sendgrid
    from sendgrid.helpers.mail import Mail
    SENDGRID_AVAILABLE = True
except ImportError:
    SENDGRID_AVAILABLE = False


def send_follow_up_email(to_email: str, invite_id: int, job_id: str, follow_up_num: int) -> bool:
    sg_key = os.getenv("SENDGRID_API_KEY", "")
    sg_from = os.getenv("SENDGRID_FROM", "")

    apply_url = f"{BASE_URL}/track/{invite_id}/apply"
    not_interested_url = f"{BASE_URL}/track/{invite_id}/not-interested"

    subject = f"Following up – Job {job_id} (Reminder {follow_up_num}/{MAX_FOLLOW_UPS})"

    html = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f4f4f7;font-family:'Segoe UI',Tahoma,Geneva,Verdana,sans-serif;">
  <div style="max-width:600px;margin:40px auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,0.08);">

    <!-- Header -->
    <div style="background:linear-gradient(135deg,#f093fb 0%,#f5576c 100%);padding:32px 40px;text-align:center;">
      <h1 style="color:#fff;margin:0;font-size:24px;font-weight:600;">Just Following Up 👋</h1>
      <p style="color:rgba(255,255,255,0.85);margin:8px 0 0;font-size:14px;">Reminder {follow_up_num} of {MAX_FOLLOW_UPS}</p>
    </div>

    <!-- Body -->
    <div style="padding:40px;">
      <p style="color:#333;font-size:16px;line-height:1.6;margin:0 0 16px;">
        Hi there,
      </p>
      <p style="color:#555;font-size:15px;line-height:1.6;margin:0 0 24px;">
        We noticed you haven't responded to our invitation for <strong>Job {job_id}</strong> yet.
        We're still very interested in your profile — just let us know!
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

      <!-- Plain text links -->
      <div style="background:#f0f4ff;border-radius:8px;padding:16px;margin:0 0 16px;font-size:13px;color:#555;">
        <p style="margin:0 0 8px;font-weight:600;color:#333;">Or copy these links directly into your browser:</p>
        <p style="margin:0 0 4px;">✅ Apply: <a href="{apply_url}" style="color:#667eea;word-break:break-all;">{apply_url}</a></p>
        <p style="margin:0;">❌ Not Interested: <a href="{not_interested_url}" style="color:#999;word-break:break-all;">{not_interested_url}</a></p>
      </div>

      <p style="color:#999;font-size:13px;margin:0;">
        If you've already responded, please ignore this message. We won't follow up after {MAX_FOLLOW_UPS} reminders.
      </p>
    </div>

    <!-- Footer -->
    <div style="background:#f8f9fb;padding:20px 40px;text-align:center;border-top:1px solid #eee;">
      <p style="color:#999;font-size:12px;margin:0;">
        This is an automated follow-up from the HR Agent system.<br>Invite ID: #{invite_id}
      </p>
    </div>
  </div>
</body>
</html>"""

    if sg_key and sg_from and SENDGRID_AVAILABLE:
        try:
            message = Mail(
                from_email=sg_from,
                to_emails=to_email,
                subject=subject,
                html_content=html,
            )
            sg = sendgrid.SendGridAPIClient(api_key=sg_key)
            response = sg.send(message)
            if response.status_code in (200, 202):
                print(f"  [SENDGRID] Follow-up {follow_up_num} sent → {to_email}")
                return True
            else:
                print(f"  [SENDGRID] Status {response.status_code}: {response.body}")
        except Exception as e:
            print(f"  [SENDGRID ERROR] {e}")
        return False

    print(f"  [FOLLOW-UP NOT SENT] No email transport configured for {to_email}")
    return False


def process_follow_ups():
    now = datetime.now(timezone.utc)
    print(f"[{now.isoformat()}] Checking follow-ups...")

    db: Session = SessionLocal()
    try:
        # Only look at invites that are still pending/sent (not responded)
        invites = db.query(models.Invite).filter(
            models.Invite.invite_sent == 1,
            models.Invite.marked_not_interested == 0,
            models.Invite.marked_applied == 0,
            models.Invite.status.in_(["pending", "sent"]),
            models.Invite.follow_up_count < MAX_FOLLOW_UPS,
        ).all()

        if not invites:
            print("  No pending invites needing follow-up.")
            return

        for invite in invites:
            # Ensure sent_at is timezone-aware
            sent_at = invite.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)

            # Time since last action (initial send or last follow-up)
            # Use sent_at as base; each follow-up adds another interval
            next_follow_up_due = sent_at + timedelta(
                minutes=FOLLOW_UP_INTERVAL_MINUTES * (invite.follow_up_count + 1)
            )

            if now >= next_follow_up_due:
                follow_up_num = invite.follow_up_count + 1
                print(f"  → Sending follow-up {follow_up_num}/{MAX_FOLLOW_UPS} to {invite.email} (invite #{invite.id})")

                sent = send_follow_up_email(
                    to_email=invite.email,
                    invite_id=invite.id,
                    job_id=invite.job_id,
                    follow_up_num=follow_up_num,
                )

                if sent:
                    invite.follow_up_count = follow_up_num
                    # Log it
                    log = models.EmailLog(
                        invite_id=invite.id,
                        recipient=invite.email,
                        subject=f"Follow-up {follow_up_num} for job {invite.job_id}",
                        body=f"Follow-up email #{follow_up_num} sent via SendGrid.",
                        type="follow_up",
                    )
                    db.add(log)
            else:
                wait_secs = int((next_follow_up_due - now).total_seconds())
                print(f"  ↷ Invite #{invite.id} ({invite.email}) — next follow-up in {wait_secs}s")

        db.commit()
    except Exception as e:
        print(f"Error processing follow-ups: {e}")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    print(f"Starting follow-up worker... (interval: {FOLLOW_UP_INTERVAL_MINUTES} min, max: {MAX_FOLLOW_UPS} follow-ups)")
    while True:
        process_follow_ups()
        time.sleep(CHECK_INTERVAL_SECONDS)
