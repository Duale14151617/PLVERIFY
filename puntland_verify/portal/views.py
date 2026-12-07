import csv
import io
import zipfile
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from documents.models import Document, DocumentType
from verify.models import Report, ScanLog
from documents.signing import verify_url
from .access import has_role, ministry_ids, staff_required, visible_documents
from .forms import DocumentForm, RevokeForm
from .models import AuditLog


def _audit(request, action, doc=None, detail=""):
    AuditLog.objects.create(user=request.user, action=action, document=doc, detail=detail[:300],
                            ip=request.META.get("REMOTE_ADDR"))


@method_decorator(ratelimit(key="ip", rate="10/m", method="POST", block=True), name="dispatch")
class PortalLogin(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True


@staff_required
def dashboard(request):
    user = request.user
    docs = visible_documents(user)
    now = timezone.now()
    stats = {
        "draft": docs.filter(status=Document.Status.DRAFT).count(),
        "active": docs.filter(status=Document.Status.ACTIVE).exclude(expires_at__lt=now).count(),
        "expiring": docs.filter(status=Document.Status.ACTIVE, expires_at__gte=now,
                                expires_at__lte=now + timedelta(days=30)).count(),
        "revoked": docs.filter(status=Document.Status.REVOKED).count(),
    }
    awaiting = (docs.filter(status=Document.Status.DRAFT, ministry_id__in=ministry_ids(user, "approver"))
                .exclude(created_by=user).order_by("created_at")[:10])
    recent_scans = ScanLog.objects.filter(document__in=docs).select_related("document").order_by("-scanned_at")[:8]
    return render(request, "portal/dashboard.html", {
        "stats": stats, "awaiting": awaiting, "recent": docs.order_by("-created_at")[:8],
        "recent_scans": recent_scans, "can_issue": bool(ministry_ids(user, "issuer")),
        "open_reports": Report.objects.filter(document__in=docs, status=Report.Status.OPEN).count(),
    })


@staff_required
def doc_list(request):
    docs = visible_documents(request.user).order_by("-created_at")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    now = timezone.now()
    if q:
        docs = docs.filter(holder_name__icontains=q)
    if status == "expired":
        docs = docs.filter(status=Document.Status.ACTIVE, expires_at__lt=now)
    elif status == "active":
        docs = docs.filter(status=Document.Status.ACTIVE).exclude(expires_at__lt=now)
    elif status in ("draft", "revoked"):
        docs = docs.filter(status=status)
    page = Paginator(docs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "portal/doc_list.html", {
        "page": page, "q": q, "status": status, "qs": params.urlencode(),
    })


@staff_required
def doc_new(request, type_id=None):
    types = (DocumentType.objects.filter(ministry_id__in=ministry_ids(request.user, "issuer"))
             .select_related("ministry").order_by("ministry__name", "name"))
    if type_id is None:
        return render(request, "portal/type_choose.html", {"types": types})
    dt = get_object_or_404(types, pk=type_id)
    form = DocumentForm(dt, request.POST or None, request.FILES or None,
                        allow_issue_now=request.user.is_superuser)
    if request.method == "POST" and form.is_valid():
        doc = Document(ministry=dt.ministry, doc_type=dt, created_by=request.user,
                       holder_name=form.cleaned_data["holder_name"], data=form.build_data())
        if form.cleaned_data.get("photo"):
            doc.photo = form.cleaned_data["photo"]
        doc.save()
        _audit(request, "created", doc)
        if request.user.is_superuser and form.cleaned_data.get("issue_now"):
            doc.approve(request.user, allow_self=True)
            _audit(request, "approved", doc, "super admin, issued immediately")
            messages.success(request, "Issued. The PDF with its QR is ready to download.")
        else:
            messages.success(request, "Draft saved. A different approver must now approve it.")
        return redirect("portal:doc_detail", pk=doc.pk)
    return render(request, "portal/doc_form.html", {"form": form, "doc_type": dt, "editing": False})


@staff_required
def doc_edit(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    if doc.status != Document.Status.DRAFT:
        raise PermissionDenied("Only drafts can be edited. Revoke and re-issue instead.")
    if not has_role(request.user, doc.ministry_id, "issuer"):
        raise PermissionDenied
    form = DocumentForm(doc.doc_type, request.POST or None, request.FILES or None, instance=doc)
    if request.method == "POST" and form.is_valid():
        doc.holder_name = form.cleaned_data["holder_name"]
        doc.data = form.build_data()
        if form.cleaned_data.get("photo"):
            doc.photo = form.cleaned_data["photo"]
        doc.save()
        _audit(request, "edited", doc)
        messages.success(request, "Draft updated.")
        return redirect("portal:doc_detail", pk=doc.pk)
    return render(request, "portal/doc_form.html", {"form": form, "doc_type": doc.doc_type,
                                                    "editing": True, "doc": doc})


@staff_required
def doc_detail(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    user = request.user
    is_draft = doc.status == Document.Status.DRAFT
    return render(request, "portal/doc_detail.html", {
        "doc": doc,
        "data_items": [(k.replace("_", " ").title(), v) for k, v in (doc.data or {}).items()],
        "can_edit": is_draft and has_role(user, doc.ministry_id, "issuer"),
        "can_approve": is_draft and has_role(user, doc.ministry_id, "approver")
                       and (doc.created_by_id != user.id or user.is_superuser),
        "needs_other_approver": is_draft and doc.created_by_id == user.id and not user.is_superuser,
        "can_revoke": doc.status == Document.Status.ACTIVE and has_role(user, doc.ministry_id, "admin"),
        "can_delete": is_draft and (doc.created_by_id == user.id or has_role(user, doc.ministry_id, "admin")),
        "link": verify_url(doc) if doc.status == Document.Status.ACTIVE else "",
        "scan_count": doc.scans.count(),
        "audit": doc.audit.select_related("user")[:15],
        "revoke_form": RevokeForm(),
    })


@staff_required
@require_POST
def doc_approve(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    if not has_role(request.user, doc.ministry_id, "approver"):
        raise PermissionDenied
    try:
        doc.approve(request.user, allow_self=request.user.is_superuser)
    except ValidationError as e:
        messages.error(request, e.messages[0])
    else:
        _audit(request, "approved", doc)
        messages.success(request, "Approved and issued. The PDF with its QR is ready to download.")
    return redirect("portal:doc_detail", pk=doc.pk)


@staff_required
@require_POST
def doc_revoke(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    if not has_role(request.user, doc.ministry_id, "admin"):
        raise PermissionDenied
    form = RevokeForm(request.POST)
    if form.is_valid():
        with transaction.atomic():
            doc.revoke(request.user, form.cleaned_data["reason"])
            _audit(request, "revoked", doc, form.cleaned_data["reason"])
        messages.success(request, "Document revoked. Scans now show REVOKED immediately.")
    else:
        messages.error(request, "A reason is required to revoke a document.")
    return redirect("portal:doc_detail", pk=doc.pk)


@staff_required
@require_POST
def doc_delete(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    if doc.status != Document.Status.DRAFT:
        raise PermissionDenied("Issued documents cannot be deleted; revoke them instead.")
    if not (doc.created_by_id == request.user.id or has_role(request.user, doc.ministry_id, "admin")):
        raise PermissionDenied
    _audit(request, "deleted", None, f"Draft for {doc.holder_name} ({doc.doc_type.name})")
    doc.delete()
    messages.success(request, "Draft deleted.")
    return redirect("portal:doc_list")


@staff_required
def doc_download(request, pk):
    doc = get_object_or_404(visible_documents(request.user), pk=pk)
    if not doc.issued_file:
        raise Http404("No PDF yet. Approve the document first.")
    _audit(request, "downloaded", doc)
    return FileResponse(doc.issued_file.open("rb"), as_attachment=True,
                        filename=doc.issued_file.name.split("/")[-1])


# ---------- bulk tools ----------
MAX_IMPORT_ROWS = 500


def _issuer_types(user):
    return DocumentType.objects.filter(ministry_id__in=ministry_ids(user, "issuer")).select_related("ministry")


@staff_required
def import_template(request, type_id):
    dt = get_object_or_404(_issuer_types(request.user), pk=type_id)
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="import-{dt.pk}.csv"'
    csv.writer(resp).writerow(["holder_name", *(dt.fields_schema or {}).keys(), "external_ref"])
    return resp


@staff_required
def doc_import(request, type_id):
    dt = get_object_or_404(_issuer_types(request.user), pk=type_id)
    keys = list((dt.fields_schema or {}).keys())
    ctx = {"doc_type": dt, "columns": ["holder_name", *keys, "external_ref"]}
    if request.method != "POST" or "file" not in request.FILES:
        return render(request, "portal/import.html", ctx)

    upload = request.FILES["file"]
    if upload.size > 2 * 1024 * 1024:
        ctx["error"] = "File too large (max 2 MB)."
        return render(request, "portal/import.html", ctx)
    try:
        text = upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        ctx["error"] = "Could not read the file. Save it as CSV (UTF-8) and try again."
        return render(request, "portal/import.html", ctx)
    reader = csv.DictReader(io.StringIO(text))
    fields = [(f or "").strip() for f in (reader.fieldnames or [])]
    if "holder_name" not in fields:
        ctx["error"] = "The first row must be a header containing holder_name. Download the template."
        return render(request, "portal/import.html", ctx)
    rows = list(reader)
    if not rows:
        ctx["error"] = "The file has no data rows."
        return render(request, "portal/import.html", ctx)
    if len(rows) > MAX_IMPORT_ROWS:
        ctx["error"] = f"Too many rows (max {MAX_IMPORT_ROWS} per file). Split the file."
        return render(request, "portal/import.html", ctx)

    existing = set(Document.objects.filter(ministry=dt.ministry).exclude(external_ref="")
                   .values_list("external_ref", flat=True))
    seen, errors, good = set(), [], []
    for line, raw in enumerate(rows, start=2):  # line 1 is the header
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k and isinstance(v, (str, type(None)))}
        data = {"holder_name": row.get("holder_name", "")}
        for key in keys:
            data[f"x_{key}"] = row.get(key, "")
        form = DocumentForm(dt, data)
        problems = []
        if not form.is_valid():
            problems = [f"{name.removeprefix('x_')}: {errs[0]}" for name, errs in form.errors.items()]
        ref = row.get("external_ref", "")[:100]
        if ref:
            if ref in existing or ref in seen:
                problems.append("external_ref already used")
            seen.add(ref)
        if problems:
            errors.append((line, "; ".join(problems)))
        else:
            good.append((form, ref))

    if errors:
        ctx.update(errors=errors[:100], error_count=len(errors), row_count=len(rows))
        return render(request, "portal/import.html", ctx)
    if request.POST.get("action") != "import":
        ctx["checked"] = len(good)
        return render(request, "portal/import.html", ctx)

    with transaction.atomic():
        for form, ref in good:
            doc = Document.objects.create(
                ministry=dt.ministry, doc_type=dt, created_by=request.user,
                holder_name=form.cleaned_data["holder_name"], data=form.build_data(), external_ref=ref)
            _audit(request, "created", doc, "bulk CSV import")
    messages.success(request, f"{len(good)} drafts created. An approver can now approve them in one go.")
    return redirect(f"{reverse('portal:doc_list')}?status=draft")


@staff_required
@require_POST
def doc_bulk(request):
    ids = [i for i in request.POST.getlist("ids") if i.isdigit()]
    docs = list(visible_documents(request.user).filter(pk__in=ids))
    action = request.POST.get("action")
    if not docs:
        messages.warning(request, "Select at least one document first.")
        return redirect(request.META.get("HTTP_REFERER") or "portal:doc_list")

    if action == "approve":
        ok = skipped = 0
        for d in docs:
            if d.status != Document.Status.DRAFT or not has_role(request.user, d.ministry_id, "approver"):
                skipped += 1
                continue
            try:
                d.approve(request.user, allow_self=request.user.is_superuser)
            except ValidationError:
                skipped += 1  # includes drafts you created yourself
                continue
            _audit(request, "approved", d, "bulk approve")
            ok += 1
        if ok:
            messages.success(request, f"{ok} approved and issued.")
        if skipped:
            messages.warning(request, f"{skipped} skipped (not a draft, no approver role, or created by you).")
        return redirect(request.META.get("HTTP_REFERER") or "portal:doc_list")

    if action == "download":
        files = [d for d in docs if d.issued_file]
        if not files:
            messages.warning(request, "None of the selected documents have a PDF yet.")
            return redirect(request.META.get("HTTP_REFERER") or "portal:doc_list")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for d in files:
                with d.issued_file.open("rb") as f:
                    z.writestr(d.issued_file.name.split("/")[-1], f.read())
                _audit(request, "downloaded", d, "bulk zip")
        resp = HttpResponse(buf.getvalue(), content_type="application/zip")
        resp["Content-Disposition"] = 'attachment; filename="documents.zip"'
        return resp

    messages.error(request, "Unknown action.")
    return redirect("portal:doc_list")


# ---------- analytics and public reports ----------
@staff_required
def analytics(request):
    user = request.user
    docs = visible_documents(user)
    now = timezone.now()
    since = now - timedelta(days=30)
    scans = ScanLog.objects.filter(document__in=docs, scanned_at__gte=since)

    counts = {r["day"]: r["n"] for r in
              scans.annotate(day=TruncDate("scanned_at")).values("day").annotate(n=Count("id"))}
    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(29, -1, -1)]
    per_day = [(d, counts.get(d, 0)) for d in days]
    peak = max([n for _, n in per_day] + [1])

    suspicious = (ScanLog.objects.filter(document__in=docs, scanned_at__gte=now - timedelta(days=1))
                  .values("document_id", "document__holder_name", "document__doc_type__name")
                  .annotate(ips=Count("ip", distinct=True), n=Count("id"))
                  .filter(ips__gte=10).order_by("-ips")[:10])
    return render(request, "portal/analytics.html", {
        "total": scans.count(),
        "per_day": [(d, n, round(n * 100 / peak)) for d, n in per_day],
        "by_result": scans.values("result").annotate(n=Count("id")).order_by("-n"),
        "by_ministry": scans.values("document__ministry__name").annotate(n=Count("id")).order_by("-n"),
        "top": (scans.values("document_id", "document__holder_name", "document__doc_type__name")
                .annotate(n=Count("id")).order_by("-n")[:10]),
        "suspicious": suspicious,
        "forged": (ScanLog.objects.filter(document__isnull=True, scanned_at__gte=since).count()
                   if user.is_superuser else None),
    })


@staff_required
def reports(request):
    qs = (Report.objects.filter(document__in=visible_documents(request.user))
          .select_related("document", "document__ministry", "document__doc_type", "handled_by"))
    if request.GET.get("show") != "all":
        qs = qs.filter(status=Report.Status.OPEN)
    return render(request, "portal/reports.html", {
        "reports": qs[:100], "show_all": request.GET.get("show") == "all",
        "admin_ids": set(ministry_ids(request.user, "admin")),
    })


@staff_required
@require_POST
def report_close(request, pk):
    rep = get_object_or_404(Report.objects.filter(document__in=visible_documents(request.user)), pk=pk)
    if not has_role(request.user, rep.document.ministry_id, "admin"):
        raise PermissionDenied
    rep.status = Report.Status.CLOSED
    rep.handled_by = request.user
    rep.handled_at = timezone.now()
    rep.save(update_fields=["status", "handled_by", "handled_at"])
    _audit(request, "report_closed", rep.document, rep.reason[:100])
    messages.success(request, "Report marked as reviewed.")
    return redirect("portal:reports")
