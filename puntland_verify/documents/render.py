"""PDF generation: ID cards (CR80, 2 sides) and A4 letters, each with a signed QR.

Uses ReportLab only (the QR is drawn as vector, so it prints sharp at any size).
PDFs are created with invariant=1 so identical input gives identical bytes.
"""
import hashlib
import io
import textwrap
from urllib.parse import urlparse

from django.core.files.base import ContentFile
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white, black
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .signing import verify_url

CARD_SIZE = (85.6 * mm, 54 * mm)  # ISO/IEC 7810 ID-1 (CR80)
A4 = (210 * mm, 297 * mm)


# ---------- helpers ----------
def _color(ministry):
    try:
        return HexColor(ministry.primary_color)
    except Exception:
        return HexColor("#0b5d3b")


def _image(field):
    """Return an ImageReader for an ImageField, or None if missing/unreadable."""
    try:
        if field and field.name:
            with field.storage.open(field.name, "rb") as f:
                return ImageReader(io.BytesIO(f.read()))
    except Exception:
        pass
    return None


def _fmt(dt):
    return dt.strftime("%d %b %Y") if dt else "-"


def draw_qr(c, url, x, y, size):
    """Draw a vector QR (error-correction M) with a white quiet-zone box behind it."""
    pad = size * 0.06
    c.setFillColor(white)
    c.rect(x - pad, y - pad, size + 2 * pad, size + 2 * pad, stroke=0, fill=1)
    widget = QrCodeWidget(url, barLevel="M", barBorder=0)
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, x, y)


def _fit_image(c, img, x, y, w, h):
    c.drawImage(img, x, y, w, h, preserveAspectRatio=True, anchor="c", mask="auto")


def _short_url(url):
    p = urlparse(url)
    return f"{p.netloc}/v/..."


def _ref(doc):
    return str(doc.public_id).split("-")[0].upper()


# ---------- ID card ----------
def _card(doc, c):
    W, H = CARD_SIZE
    brand = _color(doc.ministry)
    url = verify_url(doc)
    logo = _image(doc.ministry.logo)
    photo = _image(doc.photo)

    # Front
    c.setFillColor(brand)
    c.rect(0, H - 13 * mm, W, 13 * mm, stroke=0, fill=1)
    if logo:
        _fit_image(c, logo, 2 * mm, H - 11.5 * mm, 10 * mm, 10 * mm)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(14 * mm, H - 6 * mm, doc.ministry.name.upper()[:44])
    c.setFont("Helvetica", 6.5)
    c.drawString(14 * mm, H - 10 * mm, doc.doc_type.name)

    if photo:
        _fit_image(c, photo, 3 * mm, 4 * mm, 24 * mm, 30 * mm)
    else:
        c.setStrokeColor(brand)
        c.rect(3 * mm, 4 * mm, 24 * mm, 30 * mm, stroke=1, fill=0)

    x = 31 * mm
    y = H - 19 * mm
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(x, y, doc.holder_name[:30])
    y -= 5 * mm
    c.setFont("Helvetica", 6.5)
    for key, value in list((doc.data or {}).items())[:4]:
        c.setFillColor(HexColor("#555555"))
        c.drawString(x, y, str(key).replace("_", " ").title()[:16] + ":")
        c.setFillColor(black)
        c.drawString(x + 22 * mm, y, str(value)[:22])
        y -= 3.8 * mm
    c.setFillColor(HexColor("#555555"))
    c.drawString(x, y, "Issued:")
    c.setFillColor(black)
    c.drawString(x + 22 * mm, y, _fmt(doc.issued_at))
    y -= 3.8 * mm
    c.setFillColor(HexColor("#555555"))
    c.drawString(x, y, "Expires:")
    c.setFillColor(black)
    c.drawString(x + 22 * mm, y, _fmt(doc.expires_at) if doc.expires_at else "No expiry")
    c.setFont("Helvetica", 5)
    c.setFillColor(HexColor("#555555"))
    c.drawRightString(W - 2 * mm, 2 * mm, f"Ref {_ref(doc)}")
    c.showPage()

    # Back: big QR
    c.setFillColor(brand)
    c.rect(0, 0, W, 6 * mm, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica", 5.5)
    c.drawCentredString(W / 2, 2.2 * mm, f"Verify only at {urlparse(url).netloc}")
    qr = 30 * mm
    draw_qr(c, url, 5 * mm, (H - qr) / 2 + 2 * mm, qr)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 8)
    tx = 42 * mm
    c.drawString(tx, H - 16 * mm, "Scan to verify")
    c.setFont("Helvetica", 6.5)
    for i, line in enumerate(textwrap.wrap(
            "Scan this code with a phone camera. The page must show VALID and the same "
            "name and photo as this card. If it does not, do not accept this card.", 36)):
        c.drawString(tx, H - 21 * mm - i * 3.6 * mm, line)
    c.showPage()


# ---------- A4 letter ----------
class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _letter_body(doc):
    ctx = _SafeDict(doc.data or {})
    ctx["holder_name"] = doc.holder_name
    ctx["issued_at"] = _fmt(doc.issued_at)
    ctx["expires_at"] = _fmt(doc.expires_at) if doc.expires_at else "No expiry"
    text = doc.doc_type.body_template or "This is to certify the above-named holder under {holder_name}."
    try:
        return text.format_map(ctx)
    except (ValueError, IndexError):
        return text


def _letter(doc, c):
    W, H = A4
    brand = _color(doc.ministry)
    url = verify_url(doc)
    logo = _image(doc.ministry.logo)
    margin = 20 * mm

    c.setFillColor(brand)
    c.rect(0, H - 8 * mm, W, 8 * mm, stroke=0, fill=1)
    if logo:
        _fit_image(c, logo, margin, H - 38 * mm, 22 * mm, 22 * mm)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(margin + 26 * mm, H - 25 * mm, doc.ministry.name)
    c.setFont("Helvetica", 9)
    c.setFillColor(HexColor("#555555"))
    c.drawString(margin + 26 * mm, H - 31 * mm, "Puntland State of Somalia")
    c.setStrokeColor(brand)
    c.setLineWidth(1)
    c.line(margin, H - 42 * mm, W - margin, H - 42 * mm)

    c.setFillColor(black)
    c.setFont("Helvetica", 9)
    c.drawRightString(W - margin, H - 50 * mm, f"Ref: {_ref(doc)}    Date: {_fmt(doc.issued_at)}")
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(W / 2, H - 66 * mm, doc.doc_type.name.upper())

    c.setFont("Helvetica", 11)
    y = H - 82 * mm
    for para in _letter_body(doc).split("\n"):
        for line in (textwrap.wrap(para, 88) or [""]):
            c.drawString(margin, y, line)
            y -= 6 * mm
        y -= 2 * mm

    # Photo (if any) top-right of body
    photo = _image(doc.photo)
    if photo:
        _fit_image(c, photo, W - margin - 30 * mm, H - 100 * mm, 30 * mm, 38 * mm)

    # Signature block + QR
    approver = doc.approved_by.get_full_name() or doc.approved_by.get_username() if doc.approved_by else ""
    c.setFont("Helvetica", 10)
    c.line(margin, 62 * mm, margin + 60 * mm, 62 * mm)
    c.drawString(margin, 57 * mm, approver)
    c.setFont("Helvetica", 9)
    c.setFillColor(HexColor("#555555"))
    c.drawString(margin, 52.5 * mm, doc.ministry.signatory_title or "Authorised signatory")
    if doc.expires_at:
        c.drawString(margin, 47 * mm, f"Valid until {_fmt(doc.expires_at)}")

    qr = 32 * mm
    draw_qr(c, url, W - margin - qr, 38 * mm, qr)
    c.setFillColor(black)
    c.setFont("Helvetica", 7)
    c.drawRightString(W - margin, 33 * mm, "Scan to verify authenticity")

    c.setFillColor(brand)
    c.rect(0, 0, W, 14 * mm, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica", 7.5)
    c.drawCentredString(W / 2, 7.5 * mm, f"Genuine only if the verification page at {urlparse(url).netloc} shows VALID "
                                         "with matching details.")
    c.showPage()


# ---------- public API ----------
def build_pdf(doc) -> bytes:
    buf = io.BytesIO()
    if doc.doc_type.layout == "letter":
        c = canvas.Canvas(buf, pagesize=A4, invariant=1)
        _letter(doc, c)
    else:
        c = canvas.Canvas(buf, pagesize=CARD_SIZE, invariant=1)
        _card(doc, c)
    c.setTitle(f"{doc.doc_type.name} - {doc.holder_name}")
    c.setAuthor(doc.ministry.name)
    c.save()
    return buf.getvalue()


def attach_pdf(doc):
    """Render, store the PDF on the document and record its SHA-256."""
    data = build_pdf(doc)
    doc.file_hash = hashlib.sha256(data).hexdigest()
    name = f"{doc.ministry.slug}-{_ref(doc)}.pdf"
    doc.issued_file.save(name, ContentFile(data), save=False)
    doc.save(update_fields=["issued_file", "file_hash"])
    return data
