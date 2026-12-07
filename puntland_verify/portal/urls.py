from django.contrib.auth.views import LogoutView
from django.urls import path
from . import views

app_name = "portal"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.PortalLogin.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("analytics/", views.analytics, name="analytics"),
    path("reports/", views.reports, name="reports"),
    path("reports/<int:pk>/close/", views.report_close, name="report_close"),
    path("documents/", views.doc_list, name="doc_list"),
    path("documents/new/", views.doc_new, name="doc_new"),
    path("documents/new/<int:type_id>/", views.doc_new, name="doc_new_type"),
    path("documents/bulk/", views.doc_bulk, name="doc_bulk"),
    path("import/<int:type_id>/", views.doc_import, name="doc_import"),
    path("import/<int:type_id>/template.csv", views.import_template, name="import_template"),
    path("documents/<int:pk>/", views.doc_detail, name="doc_detail"),
    path("documents/<int:pk>/edit/", views.doc_edit, name="doc_edit"),
    path("documents/<int:pk>/approve/", views.doc_approve, name="doc_approve"),
    path("documents/<int:pk>/revoke/", views.doc_revoke, name="doc_revoke"),
    path("documents/<int:pk>/delete/", views.doc_delete, name="doc_delete"),
    path("documents/<int:pk>/download/", views.doc_download, name="doc_download"),
]
