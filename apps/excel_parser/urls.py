"""Routage des endpoints Excel sous /api/excel/."""
from django.urls import path
from apps.excel_parser.views import parse_alis_view, recap_download_view

urlpatterns = [
    path("parse-alis", parse_alis_view, name="excel-parse-alis"),
    path("parse-batch", parse_alis_view, name="excel-parse-batch"),
    path("recap-download", recap_download_view, name="excel-recap-download"),
    path("generate-recap", recap_download_view, name="excel-generate-recap"),
]
