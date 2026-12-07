from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("find", views.lookup, name="find"),
    path("v/<str:token>", views.verify, name="verify"),
    path("v/<str:token>/report", views.report, name="report"),
    path("check-file", views.check_file, name="check_file"),
]
