"""
Consumers WebSocket pour la diffusion temps réel des métriques et des notifications.
"""
import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.db.models import Q, Sum


class DashboardStatsConsumer(AsyncWebsocketConsumer):
    """
    Consumer WebSocket pour le tableau de bord et les indicateurs globaux.
    Permet à tous les navigateurs connectés de recevoir les mises à jour
    instantanées des compteurs sans recharger la page.
    """
    GROUP_NAME = "dashboard_metrics"

    async def connect(self):
        # Authentification requise pour écouter les flux de facturation
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close()
            return

        await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        await self.accept()

        # Envoi initial de l'état des compteurs à la connexion
        metrics = await self.get_current_metrics()
        await self.send(text_data=json.dumps({
            "type": "metrics_update",
            "data": metrics,
        }))

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        """Gestion des requêtes entrantes du client WebSocket (ex: demande de rafraîchissement)."""
        if not text_data:
            return
        try:
            payload = json.loads(text_data)
            action = payload.get("action")
            if action == "refresh":
                metrics = await self.get_current_metrics()
                await self.send(text_data=json.dumps({
                    "type": "metrics_update",
                    "data": metrics,
                }))
        except Exception:
            pass

    async def metrics_broadcast(self, event):
        """Gestionnaire de message diffusé depuis le channel layer."""
        data = event.get("data")
        if not data:
            data = await self.get_current_metrics()

        await self.send(text_data=json.dumps({
            "type": "metrics_update",
            "data": data,
        }))

    @database_sync_to_async
    def get_current_metrics(self):
        """Calcul précis et performant de l'état consolidé de la facturation."""
        from apps.invoices.models import Facture

        # 1. Factures fiscales élémentaires
        total_normalisees = Facture.objects.filter(statut=Facture.STATUT_NORMALISE).count()
        total_en_attente = Facture.objects.filter(
            statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]
        ).count()
        total_rejets = Facture.objects.filter(statut=Facture.STATUT_REJETE).count()
        total_avoirs = Facture.objects.filter(type_facture__in=[Facture.TYPE_FA, Facture.TYPE_EA]).count()
        total_factures = total_normalisees + total_en_attente + total_rejets
        taux_succes = round((total_normalisees / (total_normalisees + total_rejets) * 100), 1) if (total_normalisees + total_rejets) > 0 else 100.0

        # 2. Dossiers maritimes opérationnels
        cosco_pending_bls = Facture.objects.filter(
            reference_dossier__endswith="-COSCO",
            statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON],
        ).values_list("numero_bl", flat=True)

        q_simples = (
            Q(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON])
            & ~Q(reference_dossier__endswith="-AGL")
            & ~Q(reference_dossier__endswith="-COSCO")
        )
        q_cosco = Q(reference_dossier__endswith="-AGL") & (
            Q(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON])
            | Q(numero_bl__in=cosco_pending_bls)
        )
        base_pending_qs = Facture.objects.filter(q_simples | q_cosco)
        q_anomaly = (
            Q(numero_bl__startswith="AF")
            | Q(numero_bl__startswith="CD")
            | Q(numero_bl__startswith="FF")
            | Q(numero_bl__isnull=True)
            | Q(numero_bl="")
            | Q(numero_bl="-")
        )

        dossiers_attente_total = base_pending_qs.count()
        dossiers_attente_reguliers = base_pending_qs.exclude(q_anomaly).count()
        dossiers_attente_anomalies = base_pending_qs.filter(q_anomaly).count()

        # Dossiers clos
        cosco_all_bls = set(Facture.objects.filter(reference_dossier__endswith="-COSCO").values_list("numero_bl", flat=True))
        cosco_uncompleted_bls = set(cosco_pending_bls) | set(
            Facture.objects.filter(
                reference_dossier__endswith="-AGL",
                statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON],
            ).values_list("numero_bl", flat=True)
        )
        dossiers_cosco_clos = len(cosco_all_bls - cosco_uncompleted_bls)
        dossiers_simples_clos = Facture.objects.filter(
            statut=Facture.STATUT_NORMALISE
        ).exclude(reference_dossier__endswith="-AGL").exclude(reference_dossier__endswith="-COSCO").count()
        dossiers_clos_total = dossiers_simples_clos + dossiers_cosco_clos
        total_dossiers_operationnels = dossiers_clos_total + dossiers_attente_total

        # Montants financiers (factures de vente normalisees uniquement, hors avoirs FA/EA)
        agg_norm = Facture.objects.filter(
            statut=Facture.STATUT_NORMALISE,
            type_facture__in=[Facture.TYPE_FV, Facture.TYPE_EV],
        ).aggregate(
            total_ht=Sum("montant_ht"),
            total_tva=Sum("montant_tva"),
            total_debours=Sum("montant_debours"),
            total_ttc=Sum("montant_ttc"),
        )
        total_ht = float(agg_norm["total_ht"] or 0)
        total_tva = float(agg_norm["total_tva"] or 0)
        total_debours = float(agg_norm["total_debours"] or 0)
        total_ttc = float(agg_norm["total_ttc"] or 0)

        pct_ht = round((total_ht / total_ttc * 100), 1) if total_ttc > 0 else 0
        pct_tva = round((total_tva / total_ttc * 100), 1) if total_ttc > 0 else 0
        pct_debours = round((total_debours / total_ttc * 100), 1) if total_ttc > 0 else 0

        return {
            "total_normalisees": total_normalisees,
            "total_en_attente": total_en_attente,
            "total_rejets": total_rejets,
            "total_avoirs": total_avoirs,
            "total_factures": total_factures,
            "total_dossiers": total_dossiers_operationnels,
            "dossiers_attente_total": dossiers_attente_total,
            "dossiers_attente_reguliers": dossiers_attente_reguliers,
            "dossiers_attente_anomalies": dossiers_attente_anomalies,
            "dossiers_clos_total": dossiers_clos_total,
            "taux_succes": taux_succes,
            "total_ht": total_ht,
            "total_tva": total_tva,
            "total_debours": total_debours,
            "total_ttc": total_ttc,
            "pct_ht": pct_ht,
            "pct_tva": pct_tva,
            "pct_debours": pct_debours,
        }
