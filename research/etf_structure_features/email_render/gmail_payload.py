"""Pure in-memory Gmail inline-PNG payload adapter.

No filesystem, network, credential or transport access.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
from email import policy
from email.message import EmailMessage
from html.parser import HTMLParser
from io import BytesIO
from typing import Any

from PIL import Image

MAX_BODY = 1_000_000
MAX_IMAGES = 100
MAX_TOTAL_BYTES = 25_000_000
MAX_FILENAME = 255
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
REQUIRED_KEYS = {"to", "subject", "body", "htmlBody", "attachments"}
PART_KEYS = {"content", "filename", "mimeType", "inline"}
BAD_FILENAME_CHARS = set('/\\:*?"<>|')


def _text(value: Any, name: str, limit: int = MAX_BODY,
          header: bool = False) -> str:
    """Validate text.

    Only header values (subject) forbid CR/LF; body and HTML keep multiline
    content verbatim.
    """
    if not isinstance(value, str):
        raise TypeError(name + " must be a string")
    if header and ("\r" in value or "\n" in value):
        raise ValueError(name + " must not contain CR/LF")
    if len(value) > limit:
        raise ValueError(name + " exceeds character limit")
    return value


def _filename(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("image filename must be a string")
    if not value or len(value) > MAX_FILENAME:
        raise ValueError("image filename must be 1..255 characters")
    if not value.lower().endswith(".png"):
        raise ValueError("image filename must end with .png")
    for ch in value:
        if ord(ch) < 0x20 or ord(ch) > 0x7E or ch in BAD_FILENAME_CHARS:
            raise ValueError("image filename contains an unsafe character")
    if ".." in value or value.startswith("."):
        raise ValueError("image filename must not be a path")
    return value


def _png(data: Any) -> bytes:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("image data must be bytes")
    data = bytes(data)
    if not data:
        raise ValueError("image data must not be empty")
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("image is not a PNG")
    pos, seen_iend = len(PNG_SIGNATURE), False
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated PNG chunk header")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        end = pos + 8 + length + 4
        if end > len(data):
            raise ValueError("truncated PNG chunk data")
        if ctype == b"IEND":
            seen_iend = end == len(data)
            break
        pos = end
    if not seen_iend:
        raise ValueError("PNG is truncated or has trailing data")
    with Image.open(BytesIO(data)) as image:
        if image.format != "PNG":
            raise ValueError("image is not a PNG")
        image.verify()
    return data


def _decode_content(content: Any) -> bytes:
    if not isinstance(content, str) or not content:
        raise TypeError("attachment content must be a non-empty base64 string")
    if len(content) > 4 * ((MAX_TOTAL_BYTES + 2) // 3):
        raise ValueError("encoded image exceeds attachment limit")
    try:
        data = base64.b64decode(content.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise ValueError("attachment content is not valid base64") from exc
    return _png(data)


def _recipients(value: Any) -> list[str]:
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise TypeError("to must be a list of recipient strings")
    if not value:
        raise ValueError("at least one recipient is required")
    out = []
    for item in value:
        if not isinstance(item, str) or not item:
            raise TypeError("each recipient must be a non-empty string")
        if "\r" in item or "\n" in item:
            raise ValueError("recipient must not contain CR/LF")
        if len(item) > 320 or not re.fullmatch(r"[^\s@<>,;:]+@[^\s@<>,;:]+\.[^\s@<>,;:]+", item):
            raise ValueError("recipient contains unsafe characters")
        out.append(item)
    return out


def _cid_references(html: str) -> set[str]:
    class Images(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.references = set()

        def handle_starttag(self, tag, attrs):
            if tag.lower() != "img":
                return
            sources = [value for name, value in attrs if name.lower() == "src"]
            if len(sources) > 1:
                raise ValueError("ambiguous image source")
            if sources and sources[0] and sources[0][:4].lower() == "cid:":
                self.references.add(_filename(sources[0][4:]))

    parser = Images()
    parser.feed(html)
    parser.close()
    return parser.references


def _image_entries(images: Any) -> list[tuple[str, bytes]]:
    if isinstance(images, (str, bytes, dict)) or not isinstance(images, (list, tuple)):
        raise TypeError("images must be a list of image dicts")
    if not images:
        raise ValueError("at least one image is required")
    if len(images) > MAX_IMAGES:
        raise ValueError("too many images")
    entries, seen, total = [], set(), 0
    for item in images:
        if not isinstance(item, dict):
            raise TypeError("each image must be a dict")
        if "filename" not in item or "data" not in item:
            raise ValueError("each image needs filename and data")
        name = _filename(item["filename"])
        if name in seen:
            raise ValueError("duplicate image filename")
        seen.add(name)
        data = _png(item["data"])
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("decoded image bytes exceed limit")
        entries.append((name, data))
    return entries


def prepare_gmail_payload(*, subject: str, body: str, html: str,
                          images: list[dict], recipients: list[str]) -> dict:
    """Build validated kwargs for a user Gmail send_email call."""
    subject = _text(subject, "subject", 998, header=True)
    body = _text(body, "body")
    html = _text(html, "html")
    to = _recipients(recipients)
    entries = _image_entries(images)
    if _cid_references(html) != {name for name, _ in entries}:
        raise ValueError("HTML cid references must exactly match image filenames")
    return {
        "to": to,
        "subject": subject,
        "body": body,
        "htmlBody": html,
        "attachments": [
            {
                "content": base64.b64encode(data).decode("ascii"),
                "filename": name,
                "mimeType": "image/png",
                "inline": True,
            }
            for name, data in entries
        ],
    }


def mime_bytes(payload: dict) -> bytes:
    """Render validated payload kwargs as SMTP-policy multipart/related bytes."""
    if not isinstance(payload, dict) or set(payload) != REQUIRED_KEYS:
        raise ValueError("payload keys must be exactly to/subject/body/htmlBody/attachments")
    subject = _text(payload["subject"], "subject", 998, header=True)
    body = _text(payload["body"], "body")
    html = _text(payload["htmlBody"], "htmlBody")
    to = _recipients(payload["to"])
    raw = payload["attachments"]
    if isinstance(raw, (str, bytes, dict)) or not isinstance(raw, (list, tuple)):
        raise TypeError("attachments must be a list")
    if not raw or len(raw) > MAX_IMAGES:
        raise ValueError("attachments must contain 1..100 images")
    entries, seen, total = [], set(), 0
    for part in raw:
        if not isinstance(part, dict) or set(part) != PART_KEYS:
            raise ValueError("each attachment must have content/filename/mimeType/inline")
        name = _filename(part["filename"])
        if part["mimeType"] != "image/png" or part["inline"] is not True:
            raise ValueError("attachments must be inline image/png")
        if name in seen:
            raise ValueError("duplicate attachment filename")
        seen.add(name)
        data = _decode_content(part["content"])
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("decoded image bytes exceed limit")
        entries.append((name, data))
    if _cid_references(html) != seen:
        raise ValueError("HTML cid references must exactly match attachment filenames")

    alternative = EmailMessage(policy=policy.SMTP)
    alternative.set_content(body)
    alternative.add_alternative(html, subtype="html")

    message = EmailMessage(policy=policy.SMTP)
    message["Subject"] = subject
    message["To"] = ", ".join(to)
    message.make_related()
    message.attach(alternative)
    for name, data in entries:
        message.add_related(data, maintype="image", subtype="png",
                            cid="<" + name + ">", disposition="inline", filename=name)
    return message.as_bytes()
