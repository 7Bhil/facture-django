"""Signaux Django pour la diffusion en temps reel via WebSockets."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.invoices.models import NormalisationFiscale


@receiver(post_save, sender=NormalisationFiscale)
def on_normalisation_fiscale_saved(sender, instance, created, **kwargs):
    """Diffuse sur WebSocket apres COMMIT uniquement pour une certification finale (pas PENDING)."""
    code = str(instance.code_mecef or "")
    if not code or code.startswith("PENDING-"):
        return

    layer = get_channel_layer()
    if not layer:
        return

    facture_id = instance.facture_id
    dossier_ref = instance.facture.reference_dossier if instance.facture_id else ""

    def _broadcast():
        try:
            async_to_sync(layer.group_send)(
                "dashboard_metrics",
                {
                    "type": "metrics_broadcast",
                    "invoice_id": facture_id,
                    "dossier_ref": dossier_ref,
                    "code_mecef": code,
                },
            )
        except Exception:
            pass

    transaction.on_commit(_broadcast)
