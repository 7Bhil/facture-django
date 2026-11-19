"""
Signaux Django pour la diffusion en temps réel via WebSockets.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from apps.invoices.models import NormalisationFiscale, Facture


@receiver(post_save, sender=NormalisationFiscale)
def on_normalisation_fiscale_saved(sender, instance, created, **kwargs):
    """
    Déclenché dès qu'une certification fiscale est enregistrée en BDD.
    Diffuse immédiatement l'événement et les compteurs recalculés sur le WebSocket.
    """
    layer = get_channel_layer()
    if not layer:
        return

    try:
        async_to_sync(layer.group_send)(
            "dashboard_metrics",
            {
                "type": "metrics_broadcast",
                "invoice_id": instance.facture_id,
                "dossier_ref": instance.facture.reference_dossier if instance.facture else "",
                "code_mecef": instance.code_mecef or "",
            }
        )
    except Exception:
        # Ne jamais bloquer la transaction métier principale si le broker WebSocket est indisponible
        pass
