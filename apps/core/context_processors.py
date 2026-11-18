"""
Context processors pour injecter les préférences système dynamiques et compteurs dans les templates.
"""
from apps.core.models import SystemPreference, Utilisateur
from apps.invoices.models import Facture


def system_context(request):
    """Fournit les métadonnées de l'application et les paramètres DGI réels."""
    if not request.user.is_authenticated:
        return {}

    prefs = SystemPreference.get_solo()
    
    # Compteurs réels pour badges éventuels
    pending_count = Facture.objects.filter(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]).count()
    rejected_count = Facture.objects.filter(statut=Facture.STATUT_REJETE).count()
    users_count = Utilisateur.objects.count() if request.user.is_admin_role else 0

    return {
        "system_prefs": prefs,
        "sidebar_pending_count": pending_count,
        "sidebar_rejected_count": rejected_count,
        "sidebar_users_count": users_count,
    }
