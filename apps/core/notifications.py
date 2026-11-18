"""Module d'alertes et de notifications par e-mail (Section 2.2.4 des Spécifications DSI)."""
import logging
from django.conf import settings
from django.core.mail import get_connection, send_mail
from apps.core.models import SystemPreference

logger = logging.getLogger(__name__)


def send_system_alert(subject: str, message: str, is_html: bool = False) -> bool:
    """Envoie une alerte e-mail à l'adresse DSI configurée dans les préférences système."""
    try:
        prefs = SystemPreference.get_solo()
        recipient = prefs.notification_email or "dsi.benin@aglgroup.com"

        host = prefs.smtp_host or getattr(settings, "EMAIL_HOST", "localhost")
        port = prefs.smtp_port or getattr(settings, "EMAIL_PORT", 587)
        user = prefs.smtp_user or getattr(settings, "EMAIL_HOST_USER", "")
        password = prefs.smtp_password or getattr(settings, "EMAIL_HOST_PASSWORD", "")
        use_tls = getattr(settings, "EMAIL_USE_TLS", True)
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "facturation-dgi@bj.aglgroup.com")

        # Connexion dynamique selon les paramètres en base
        conn = get_connection(
            backend="django.core.mail.backends.smtp.EmailBackend",
            host=host,
            port=port,
            username=user or None,
            password=password or None,
            use_tls=use_tls,
            fail_silently=False,
            timeout=5,
        )

        send_mail(
            subject=f"[ALERTE FACTURATION AGL] {subject}",
            message=message if not is_html else "",
            html_message=message if is_html else None,
            from_email=from_email,
            recipient_list=[recipient],
            connection=conn,
            fail_silently=True,
        )
        return True
    except Exception as exc:
        logger.warning("Échec de l'envoi de notification SMTP : %s", exc)
        return False
