"""Modeles de securite (anti-bruteforce partage) et journal d'audit."""
from __future__ import annotations

from django.db import models
from django.utils import timezone


class UnlockAttempt(models.Model):
    """Compteur d'echecs X-Unlock-Code par adresse IP partage entre workers."""

    ip_address = models.CharField(max_length=64, unique=True)
    count = models.PositiveIntegerField(default=0)
    first_attempt_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "unlock_attempts"


class AuditLog(models.Model):
    """Trace des operations critiques et echanges DGI."""

    action = models.CharField(max_length=64)
    entity = models.CharField(max_length=20, blank=True, default="")
    dossier_ref = models.CharField(max_length=128, blank=True, default="")
    user_ip = models.CharField(max_length=64, blank=True, default="")
    http_status = models.IntegerField(default=200)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-id"]
