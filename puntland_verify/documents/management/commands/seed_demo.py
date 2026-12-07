"""Create demo ministries, staff and documents (valid, expired, revoked, draft).

Safe to run repeatedly: does nothing if the demo data already exists.
Set DEMO_PASSWORD (or pass --password); otherwise a random one is printed to the log.
"""
import io
import os
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from documents.imaging import normalize_photo
from documents.models import Document, DocumentType
from documents.signing import verify_url
from ministries.models import Membership, Ministry

MINISTRIES = [
    ("Ministry of Interior (Demo)", "demo-interior", "#0b5d3b", "interior"),
    ("Ministry of Health (Demo)", "demo-health", "#1d4e89", "health"),
    ("Ministry of Commerce (Demo)", "demo-commerce", "#8a4b08", "commerce"),
]

TYPES = {
    "demo-interior": [
        dict(name="National ID", layout="card", validity_days=1825,
             fields_schema={"id_number": "text", "dob": "date"}),
        dict(name="Residence Certificate", layout="letter", validity_days=365,
             fields_schema={"district": "text"},
             body_template="This is to certify that {holder_name} is a resident of {district} district.\n"
                           "This certificate is issued on request for official purposes."),
    ],
    "demo-health": [
        dict(name="Health Worker ID", layout="card", validity_days=730,
             fields_schema={"license_no": "text", "role": "text"}),
    ],
    "demo-commerce": [
        dict(name="Business Permit", layout="letter", validity_days=365,
             fields_schema={"business_name": "text", "plot_no": "text"},
             body_template="This permit authorises {holder_name} to operate the business "
                           "\"{business_name}\" at plot {plot_no}.\nThe holder must comply with all trading regulations."),
    ],
}

# (ministry slug, type name, holder, data, fate)
DOCS = [
    ("demo-interior", "National ID", "Axmed Cali Maxamed", {"id_number": "PL-100231", "dob": "1990-04-12"}, "valid"),
    ("demo-interior", "Residence Certificate", "Faadumo Yuusuf Diiriye", {"district": "Garowe"}, "valid"),
    ("demo-interior", "National ID", "Cabdi Warsame Jaamac", {"id_number": "PL-100232", "dob": "1985-11-02"}, "expired"),
    ("demo-interior", "National ID", "Xaawo Maxamuud Nuur", {"id_number": "PL-100233", "dob": "1992-07-19"}, "revoked"),
    ("demo-interior", "National ID", "Siciid Cabdille Faarax", {"id_number": "PL-100234", "dob": "1988-01-30"}, "draft"),
    ("demo-health", "Health Worker ID", "Hodan Maxamed Cismaan", {"license_no": "HW-0457", "role": "Nurse"}, "valid"),
    ("demo-health", "Health Worker ID", "Cabdiraxmaan Jaamac Cali", {"license_no": "HW-0458", "role": "Pharmacist"}, "draft"),
    ("demo-commerce", "Business Permit", "Maryan Cabdi Xuseen", {"business_name": "Nuurta Shop", "plot_no": "B-27"}, "valid"),
    ("demo-commerce", "Business Permit", "Yaasiin Faarax Aadan", {"business_name": "Hiddo Trading", "plot_no": "C-03"}, "revoked"),
]


def placeholder_photo(seed):
    """Neutral silhouette so demo cards look complete without real people's photos."""
    palette = ["#cfd8dc", "#d7ccc8", "#c5cae9", "#c8e6c9", "#ffe0b2"]
    img = Image.new("RGB", (300, 380), palette[seed % len(palette)])
    d = ImageDraw.Draw(img)
    d.ellipse((95, 70, 205, 180), fill="#78909c")
    d.ellipse((40, 200, 260, 460), fill="#78909c")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return normalize_photo(buf.getvalue())


class Command(BaseCommand):
    help = "Create demo data for presentations."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Password for all demo staff accounts")

    @transaction.atomic
    def handle(self, *args, **opts):
        if Ministry.objects.filter(slug="demo-interior").exists():
            self.stdout.write("Demo data already exists. Nothing to do.")
            return

        User = get_user_model()
        password = opts["password"] or os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(10)
        users = {}
        self.stdout.write("\n=== DEMO ACCOUNTS (portal: /portal/login/) ===")
        for name, slug, color, short in MINISTRIES:
            ministry = Ministry.objects.create(name=name, slug=slug, primary_color=color,
                                               signatory_title="Director General")
            for role in ("issuer", "approver", "admin"):
                username = f"{short}_{role}"
                user = User(username=username, first_name=short.title(), last_name=role.title())
                user.set_password(password)
                user.save()
                Membership.objects.create(user=user, ministry=ministry, role=role)
                users[(slug, role)] = user
                self.stdout.write(f"  {username}  /  {password}")
            for spec in TYPES[slug]:
                DocumentType.objects.create(ministry=ministry, **spec)

        self.stdout.write("\n=== DEMO DOCUMENTS ===")
        for i, (slug, type_name, holder, data, fate) in enumerate(DOCS):
            ministry = Ministry.objects.get(slug=slug)
            dt = DocumentType.objects.get(ministry=ministry, name=type_name)
            doc = Document(ministry=ministry, doc_type=dt, holder_name=holder, data=data,
                           created_by=users[(slug, "issuer")])
            if dt.layout == "card":
                doc.photo = placeholder_photo(i)
            doc.save()
            if fate != "draft":
                doc.approve(users[(slug, "approver")])
            if fate == "expired":
                Document.objects.filter(pk=doc.pk).update(
                    issued_at=timezone.now() - timedelta(days=400), expires_at=timezone.now() - timedelta(days=35))
            if fate == "revoked":
                doc.revoke(users[(slug, "admin")], "Reported lost (demo)")
            doc.refresh_from_db()
            link = verify_url(doc) if doc.status != Document.Status.DRAFT else "(draft, not issued yet)"
            self.stdout.write(f"  [{fate.upper():7}] {holder} - {type_name}\n           {link}")
        self.stdout.write("\nDemo data created. Use the links above (or print the PDFs from the portal) to scan.\n")
