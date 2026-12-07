import hashlib

from django.http import Http404
from django.shortcuts import redirect, render
from django_ratelimit.decorators import ratelimit

from documents.models import Document
from documents.signing import parse_token
from .i18n import STRINGS, get_lang
from .models import Report, ScanLog


def _page(request, template, ctx=None, status=200):
    lang = get_lang(request)
    resp = render(request, template, {"t": STRINGS[lang], "lang": lang, **(ctx or {})}, status=status)
    if request.GET.get("lang") in STRINGS:
        resp.set_cookie("lang", lang, max_age=60 * 60 * 24 * 365, samesite="Lax")
    return resp


def _log(request, result, document=None):
    ScanLog.objects.create(
        document=document,
        result=result,
        ip=request.META.get("REMOTE_ADDR"),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
    )


def _result(request, state, doc=None, message="", token="", status=200):
    t = STRINGS[get_lang(request)]
    return _page(request, "verify/result.html", {
        "state": state, "doc": doc, "message": message, "token": token,
        "banner": t[state.lower()],
    }, status=status)


def home(request):
    return _page(request, "verify/home.html")


@ratelimit(key="ip", rate="30/m", block=True)
def lookup(request):
    """Manual entry for when a QR will not scan: accepts a full link or just the code."""
    raw = request.GET.get("code", "").strip()
    token = raw.rsplit("/v/", 1)[-1].split("?")[0].strip().strip("/") if raw else ""
    if not token or "/" in token:
        return _page(request, "verify/home.html", {"bad_code": bool(raw)})
    return redirect("verify", token=token)


@ratelimit(key="ip", rate="30/m", block=True)
def verify(request, token):
    t = STRINGS[get_lang(request)]
    public_id = parse_token(token)
    if public_id is None:
        _log(request, ScanLog.Result.BAD_SIGNATURE)
        return _result(request, "INVALID", message=t["invalid_text"], status=404)

    doc = (Document.objects.select_related("ministry", "doc_type")
           .filter(public_id=public_id).first())
    if doc is None or doc.effective_status == "NOT_ISSUED":
        _log(request, ScanLog.Result.NOT_FOUND)
        return _result(request, "INVALID", message=t["invalid_text"], status=404)

    state = doc.effective_status  # VALID / EXPIRED / REVOKED
    _log(request, ScanLog.Result[state], doc)
    return _result(request, state, doc=doc, token=token)


@ratelimit(key="ip", rate="10/m", block=True)
def check_file(request):
    t = STRINGS[get_lang(request)]
    if request.method != "POST" or "file" not in request.FILES:
        return _page(request, "verify/check_file.html")
    upload = request.FILES["file"]
    if upload.size > 10 * 1024 * 1024:
        return _page(request, "verify/check_file.html", {"error": t["too_large"]})
    h = hashlib.sha256()
    for chunk in upload.chunks():
        h.update(chunk)
    doc = (Document.objects.select_related("ministry", "doc_type")
           .filter(file_hash=h.hexdigest()).first())
    if doc is None:
        _log(request, ScanLog.Result.NOT_FOUND)
        return _result(request, "INVALID", message=t["file_mismatch"], status=404)
    state = doc.effective_status
    _log(request, ScanLog.Result[state], doc)
    return _result(request, state, doc=doc)


@ratelimit(key="ip", rate="5/h", block=True)
def report(request, token):
    public_id = parse_token(token)
    doc = (Document.objects.select_related("ministry", "doc_type")
           .filter(public_id=public_id, status__in=[Document.Status.ACTIVE, Document.Status.REVOKED]).first()
           if public_id else None)
    if doc is None:
        raise Http404
    ctx = {"doc": doc, "token": token}
    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()[:1000]
        if reason:
            Report.objects.create(document=doc, reason=reason, ip=request.META.get("REMOTE_ADDR"),
                                  contact=request.POST.get("contact", "").strip()[:150])
            ctx["sent"] = True
    return _page(request, "verify/report.html", ctx)
