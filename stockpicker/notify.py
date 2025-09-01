from __future__ import annotations

"""
Async SendGrid email helper.

Sends a simple text/plain email with subject and content. Logs errors but
does not raise, to avoid failing the whole run on email issues.
"""

import json
import httpx


async def send_email_via_sendgrid(api_key: str | None, from_email: str | None, to_email: str, subject: str, content: str) -> None:
    if not api_key:
        print("SENDGRID_API_KEY missing; skipping email.")
        return
    if not from_email:
        print("SENDGRID_FROM missing; skipping email.")
        return
    url = "https://api.sendgrid.com/v3/mail/send"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    data = {
        "personalizations": [{"to": [{"email": to_email}]}],
        "from": {"email": from_email},
        "subject": subject,
        "content": [{"type": "text/plain", "value": content}],
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(url, headers=headers, data=json.dumps(data))
        if r.status_code >= 400:
            print(f"SendGrid error {r.status_code}: {r.text[:200]}")
        else:
            print(f"Notification sent to {to_email}")
    except Exception as e:
        print(f"SendGrid exception: {e}")
