from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.workspace import local_notifications as notifications


AT = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
END = AT.replace(minute=10)
CONFIG = notifications.SMTPConfig(
    host="smtp.example.invalid", port=465, username="etf@example.invalid",
    password="synthetic-test-only", sender="etf@example.invalid",
    recipient="owner@example.invalid",
)


def event():
    return notifications.Notification("a" * 64, "ETF", "纯文本", {
        "session": "2026-12-01", "slot": "18:00", "kind": "eod",
    }, AT)


def prepared(_message):
    return SimpleNamespace(subject="ETF 收盘", plain="收盘结果", html='<img src="cid:focus.png">',
                           inline_images=(SimpleNamespace(content_id="focus.png", filename="focus.png",
                                                          data=b"fixture image bytes"),))


def test_uses_html_and_matching_inline_content_for_settlement(monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *_args, **_kwds):
            pass

        def login(self, *_args):
            pass

        def send_message(self, message, **_kwds):
            sent.append(message)
            return {}

        def close(self):
            pass

    monkeypatch.setattr(notifications.smtplib, "SMTP_SSL", FakeSMTP)
    transport = notifications.SMTPTransport(CONFIG, settlement=prepared, clock=lambda: AT)
    transport(event())
    assert len(sent) == 1
    mail = sent[0]
    assert str(mail["Subject"]) == "ETF 收盘"
    assert mail.get_body(("plain",)).get_content().strip() == "收盘结果"
    html = mail.get_body(("html",))
    assert 'cid:focus.png' in html.get_content()
    image, = [part for part in mail.walk() if part.get_content_type() == "image/png"]
    assert image["Content-ID"] == "<focus.png>"
    assert image.get_content_disposition() == "inline"
    assert image.get_payload(decode=True) == b"fixture image bytes"


@pytest.mark.parametrize("renderer", [None, prepared])
def test_rejects_missing_renderer_or_expiry_during_preparation_before_smtp(monkeypatch, renderer):
    def no_connection(*_args, **_kwargs):
        pytest.fail("SMTP must not open for an unqualified or expired settlement message")

    monkeypatch.setattr(notifications.smtplib, "SMTP_SSL", no_connection)
    moments = iter([AT, END])
    transport = notifications.SMTPTransport(CONFIG, settlement=renderer, clock=lambda: next(moments))
    with pytest.raises(notifications.DeliveryRejected) as exc:
        transport(event())
    assert exc.value.retryable is False


def test_rechecks_cutoff_between_smtp_login_and_data(monkeypatch):
    class SlowLogin:
        def __init__(self, *_args, **_kwds):
            pass

        def login(self, *_args):
            pass

        def send_message(self, *_args, **_kwargs):
            pytest.fail("Expired settlement must not reach SMTP DATA")

        def close(self):
            pass

    monkeypatch.setattr(notifications.smtplib, "SMTP_SSL", SlowLogin)
    moments = iter([AT, AT, END])
    transport = notifications.SMTPTransport(CONFIG, settlement=prepared, clock=lambda: next(moments))
    with pytest.raises(notifications.DeliveryRejected, match="notification_slot_expired"):
        transport(event())
