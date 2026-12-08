"""
Automatic WhatsApp sending through Meta's WhatsApp Cloud API (no middleman).

Used by the admin "message to all customers" page. Business-initiated WhatsApp
messages must use a template that Meta approved in advance, so the barber's
free text is passed into that template as a parameter.

Setup (environment variables on the server):
    WHATSAPP_TOKEN            permanent System User access token
    WHATSAPP_PHONE_NUMBER_ID  the "Phone number ID" from WhatsApp Manager / the app dashboard
    WHATSAPP_TEMPLATE_NAME    optional, default "customer_update". The approved template's
                              body must have exactly 2 variables, e.g.:
                              "היי {{1}}, עדכון מהמספרה: {{2}}"
    WHATSAPP_TEMPLATE_LANG    optional, default "he"
    WHATSAPP_API_VERSION      optional, default "v23.0"

If WHATSAPP_TOKEN or WHATSAPP_PHONE_NUMBER_ID is missing, is_configured() is False
and the page only offers the free one-by-one sending from the barber's own WhatsApp.
"""
import json
import logging
import os
import re
import urllib.error
import urllib.request

log = logging.getLogger(__name__)


def _cfg():
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not token or not phone_id:
        return None
    return {
        "token": token,
        "phone_id": phone_id,
        "template": os.environ.get("WHATSAPP_TEMPLATE_NAME", "customer_update").strip(),
        "lang": os.environ.get("WHATSAPP_TEMPLATE_LANG", "he").strip(),
        "version": os.environ.get("WHATSAPP_API_VERSION", "v23.0").strip(),
    }


def is_configured():
    return _cfg() is not None


def _clean_param(text):
    # Meta rejects template parameters containing new lines, tabs or 4+ spaces in a row.
    text = re.sub(r"\s*\n\s*", " · ", (text or "").strip())
    return re.sub(r"[\t ]{2,}", " ", text)


def send_template(to_digits, first_name, message):
    """Send one template message. to_digits = international digits (972501234567).
    Returns (ok, error_text)."""
    cfg = _cfg()
    if not cfg:
        return False, "WhatsApp API not configured"
    body = {
        "messaging_product": "whatsapp",
        "to": to_digits,
        "type": "template",
        "template": {
            "name": cfg["template"],
            "language": {"code": cfg["lang"]},
            "components": [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": _clean_param(first_name) or "לקוח יקר"},
                    {"type": "text", "text": _clean_param(message)},
                ],
            }],
        },
    }
    req = urllib.request.Request(
        f"https://graph.facebook.com/{cfg['version']}/{cfg['phone_id']}/messages",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {cfg['token']}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True, ""
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        log.warning("WhatsApp send to %s failed: %s %s", to_digits, e.code, detail)
        return False, f"{e.code} {detail}"
    except Exception as e:  # network errors etc.
        log.warning("WhatsApp send to %s failed: %s", to_digits, e)
        return False, str(e)
