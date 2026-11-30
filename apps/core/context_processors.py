"""Context processors pour injecter les metadonnees publiques et compteurs dans les templates."""
from apps.core.models import SystemPreference, Utilisateur
from apps.invoices.models import Facture


def system_context(request):
    """Fournit les metadonnees sures de l'application (sans jamais exposer tokens ou mots de passe)."""
    if not request.user.is_authenticated:
        return {}

    prefs = SystemPreference.get_solo()
    safe_prefs = {
        "mode_environnement": prefs.mode_environnement,
        "is_production": prefs.is_production,
        "nom_emetteur": prefs.nom_emetteur,
        "ifu_emetteur": prefs.ifu_emetteur,
    }

    pending_count = Facture.objects.filter(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]).count()
    rejected_count = Facture.objects.filter(statut=Facture.STATUT_REJETE).count()
    users_count = Utilisateur.objects.count() if request.user.is_admin_role else 0

    return {
        "system_prefs": safe_prefs,
        "sidebar_pending_count": pending_count,
        "sidebar_rejected_count": rejected_count,
        "sidebar_users_count": users_count,
    }
