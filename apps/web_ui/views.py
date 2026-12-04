"""
Vues de l'application apps.web_ui : Rendu HTML DTL monolithique avec Tailwind CSS.
Conforme aux fonctionnalités et à l'arborescence officielle DSI v2.0 (Section 2.8.1).
"""
from typing import Any
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from apps.invoices.models import Facture, NormalisationFiscale, Client, ensure_default_seed
from apps.core.models import Utilisateur, AuditLog, SystemPreference


def login_view(request: HttpRequest) -> HttpResponse:
    """Écran de connexion professionnelle via email et mot de passe (Section 2.2.1)."""
    from django.utils.http import url_has_allowed_host_and_scheme

    if request.user.is_authenticated:
        return redirect("web_ui:factures_import")

    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if user is not None:
            login(request, user)
            AuditLog.objects.create(
                utilisateur=user,
                action="LOGIN",
                ip_address=request.META.get("REMOTE_ADDR"),
                message=f"Connexion réussie de {user.email}",
            )
            raw_next = (request.POST.get("next") or request.GET.get("next") or "").strip()
            if raw_next and url_has_allowed_host_and_scheme(
                raw_next,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(raw_next)
            return redirect("web_ui:factures_import")
        else:
            messages.error(request, "Identifiants invalides. Veuillez vérifier votre email professionnel.")

    return render(request, "web_ui/auth/login.html")


def logout_view(request: HttpRequest) -> HttpResponse:
    """Déconnexion sécurisée de la session utilisateur."""
    if request.user.is_authenticated:
        AuditLog.objects.create(
            utilisateur=request.user,
            action="LOGOUT",
            ip_address=request.META.get("REMOTE_ADDR"),
            message=f"Déconnexion de {request.user.email}",
        )
    logout(request)
    return redirect("web_ui:login")


@login_required
def root_redirect(request: HttpRequest) -> HttpResponse:
    """Redirection par défaut après connexion."""
    return redirect("web_ui:factures_import")


@login_required
def factures_import_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Importer un classeur RECAP et gestion des fichiers importés (Section 2.8.1)."""
    from apps.invoices.models import FichierImporte

    fichiers = FichierImporte.objects.select_related("uploaded_by").order_by("-created_at")

    return render(
        request,
        "web_ui/factures/importer.html",
        {
            "active_menu": "factures",
            "active_submenu": "importer",
            "fichiers_importes": fichiers,
        },
    )


@login_required
def factures_en_attente_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Liste des factures en attente de certification (Section 2.8.1)."""
    current_tab = request.GET.get("tab", "all").strip().lower()
    search_q = request.GET.get("q", "").strip()

    # Identification exacte des dossiers COSCO (ordinaire vs surestaries) dont la part -COSCO est en attente
    # Appariement par prefixe de reference_dossier (evite qu'un BL-SUR-COSCO fasse reapparaitre BL-AGL deja certifie)
    cosco_pending_refs = list(
        Facture.objects.filter(
            reference_dossier__endswith="-COSCO",
            statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON],
        ).values_list("reference_dossier", flat=True)
    )
    paired_agl_refs = [ref[:-6] + "-AGL" for ref in cosco_pending_refs]
    existing_agl_refs = set(
        Facture.objects.filter(reference_dossier__in=paired_agl_refs).values_list("reference_dossier", flat=True)
    )
    orphan_cosco_refs = [ref for ref in cosco_pending_refs if (ref[:-6] + "-AGL") not in existing_agl_refs]

    # 1. Factures simples (non COSCO scindees) + eventuelles -COSCO orphelines en attente
    q_simples = (
        Q(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON])
        & ~Q(reference_dossier__endswith="-AGL")
        & ~Q(reference_dossier__endswith="-COSCO")
    ) | Q(reference_dossier__in=orphan_cosco_refs)

    # 2. Dossiers COSCO scindes : representes par leur ligne -AGL correspondante
    q_cosco = Q(reference_dossier__endswith="-AGL") & (
        Q(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON])
        | Q(reference_dossier__in=paired_agl_refs)
    )

    base_qs = Facture.objects.filter(q_simples | q_cosco).order_by("-created_at", "-id")

    # Définition de la condition d'anomalie au niveau base de données
    q_anomaly = (
        Q(numero_bl__startswith="AF")
        | Q(numero_bl__startswith="CD")
        | Q(numero_bl__startswith="FF")
        | Q(numero_bl__isnull=True)
        | Q(numero_bl="")
        | Q(numero_bl="-")
    )

    total_pending_count = base_qs.count()
    count_anomalies = base_qs.filter(q_anomaly).count()

    # Isolation des Surestaries (Demurrage) en une seule requête (les anomalies restent prioritaires)
    demurrage_ids_clean = set(
        base_qs.filter(
            Q(lignes__code__startswith="SUR") | Q(lignes__designation__icontains="surestaries")
        )
        .exclude(q_anomaly)
        .values_list("id", flat=True)
    )
    count_surestaries = len(demurrage_ids_clean)
    count_regulieres = total_pending_count - count_anomalies - count_surestaries

    # Filtrage par onglet
    if current_tab == "anomaly":
        filtered_qs = base_qs.filter(q_anomaly)
    elif current_tab == "demurrage":
        filtered_qs = base_qs.filter(id__in=demurrage_ids_clean).exclude(q_anomaly)
    elif current_tab == "regular":
        filtered_qs = base_qs.exclude(q_anomaly).exclude(id__in=demurrage_ids_clean)
    else:
        current_tab = "all"
        filtered_qs = base_qs

    # Filtrage par recherche textuelle (Réf, BL, Client, Entité)
    if search_q:
        filtered_qs = filtered_qs.filter(
            Q(reference_dossier__icontains=search_q)
            | Q(numero_bl__icontains=search_q)
            | Q(client_nom__icontains=search_q)
            | Q(entity__icontains=search_q)
        )

    # Pagination à 50 dossiers par page
    paginator = Paginator(filtered_qs.prefetch_related("lignes"), 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Récupérer en une seule requête les sous-factures COSCO associées aux dossiers COSCO de la page
    # Appariement exact par préfixe de reference_dossier (ex: BL-AGL <-> BL-COSCO, BL-SUR-AGL <-> BL-SUR-COSCO)
    expected_cosco_refs = [
        f.reference_dossier[:-4] + "-COSCO"
        for f in page_obj.object_list
        if f.reference_dossier and f.reference_dossier.endswith("-AGL")
    ]
    cosco_map = {}
    if expected_cosco_refs:
        cosco_factures = Facture.objects.filter(
            reference_dossier__in=expected_cosco_refs
        ).prefetch_related("lignes")
        cosco_map = {f.reference_dossier: f for f in cosco_factures}

    # Déterminer is_anomaly, is_cosco, montants consolidés et associer sub_cosco / sub_agl
    for f in page_obj.object_list:
        bl = (f.numero_bl or "").strip()
        ref = (f.reference_dossier or "").strip()
        f.is_anomaly = bool(
            not bl
            or bl == "-"
            or (bl == ref and (ref.startswith("AF") or ref.startswith("CD") or ref.startswith("FF")))
            or bl.startswith("AF")
            or bl.startswith("CD")
            or bl.startswith("FF")
        )

        f.is_demurrage = f.id in demurrage_ids_clean

        # Détection dossier COSCO (normal ou surestaries)
        expected_cosco_ref = (ref[:-4] + "-COSCO") if ref.endswith("-AGL") else None
        if expected_cosco_ref and expected_cosco_ref in cosco_map:
            sub_c = cosco_map[expected_cosco_ref]
            f.is_cosco = True
            f.sub_agl = f
            f.sub_cosco = sub_c
            f.display_bl = bl
            f.display_ref = f"{bl} (SUR)" if ref.endswith("-SUR-AGL") else bl
            # Montants consolidés du dossier
            f.display_ht = f.montant_ht + sub_c.montant_ht
            f.display_debours = f.montant_debours + sub_c.montant_debours
            f.display_ttc = f.montant_ttc + sub_c.montant_ttc
        else:
            f.is_cosco = False
            f.sub_agl = f
            f.sub_cosco = None
            f.display_bl = f.numero_bl or f.reference_dossier
            f.display_ref = f.reference_dossier
            f.display_ht = f.montant_ht
            f.display_debours = f.montant_debours
            f.display_ttc = f.montant_ttc

    # Requête AJAX (recherche instantanée / changement d'onglet / pagination sans rechargement)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return render(
            request,
            "web_ui/factures/_en_attente_table.html",
            {
                "page_obj": page_obj,
                "paginator": paginator,
                "factures": page_obj.object_list,
                "current_tab": current_tab,
                "search_query": search_q,
            },
        )

    # Préparation de la file de transmission par lot (ordonnée exactement comme le tableau à l'écran)
    # Chaque dossier maritime regroupe ses factures (AGL + COSCO) pour être traité intégralement
    all_pending_dossiers = list(base_qs.values("id", "entity", "reference_dossier", "numero_bl", "statut"))
    all_cosco_sub = {
        f["reference_dossier"]: f
        for f in Facture.objects.filter(reference_dossier__endswith="-COSCO").values(
            "id", "entity", "reference_dossier", "numero_bl", "statut"
        )
    }

    batch_dossiers = []
    for d in all_pending_dossiers:
        ref = d["reference_dossier"] or ""
        bl = d["numero_bl"] or ""
        is_anomaly = bool(
            not bl
            or bl == "-"
            or (bl == ref and (ref.startswith("AF") or ref.startswith("CD") or ref.startswith("FF")))
            or bl.startswith("AF")
            or bl.startswith("CD")
            or bl.startswith("FF")
        )

        is_dem = d["id"] in demurrage_ids_clean

        expected_cosco_ref = (ref[:-4] + "-COSCO") if ref.endswith("-AGL") else None
        if expected_cosco_ref and expected_cosco_ref in all_cosco_sub:
            sub_c = all_cosco_sub[expected_cosco_ref]
            sub_invoices = []
            if d["statut"] in [Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]:
                sub_invoices.append({"id": d["id"], "entity": "AGL", "ref": d["reference_dossier"], "part": "AGL"})
            if sub_c["statut"] in [Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]:
                sub_invoices.append({"id": sub_c["id"], "entity": "COSCO", "ref": sub_c["reference_dossier"], "part": "COSCO"})

            if sub_invoices:
                batch_dossiers.append({
                    "dossier_id": d["id"],
                    "ref": f"{bl}-SUR" if ref.endswith("-SUR-AGL") else bl,
                    "bl": bl,
                    "is_cosco": True,
                    "is_anomaly": False,
                    "is_demurrage": is_dem,
                    "invoices": sub_invoices,
                })
        else:
            if d["statut"] in [Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]:
                batch_dossiers.append({
                    "dossier_id": d["id"],
                    "ref": ref,
                    "bl": bl,
                    "is_cosco": False,
                    "is_anomaly": is_anomaly,
                    "is_demurrage": is_dem,
                    "invoices": [{"id": d["id"], "entity": d["entity"], "ref": ref, "part": "UNIQUE"}],
                })

    return render(
        request,
        "web_ui/factures/en_attente.html",
        {
            "active_menu": "factures",
            "active_submenu": "en_attente",
            "page_obj": page_obj,
            "paginator": paginator,
            "factures": page_obj.object_list,
            "batch_dossiers": batch_dossiers,
            "current_tab": current_tab,
            "search_query": search_q,
            "count_regulieres": count_regulieres,
            "count_surestaries": count_surestaries,
            "count_anomalies": count_anomalies,
            "total_pending_count": total_pending_count,
        },
    )


@login_required
def factures_normalisees_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Registre des factures normalisées DGI (Section 2.8.1)."""
    search_q = request.GET.get("q", "").strip()
    factures_qs = (
        Facture.objects.select_related("normalisation")
        .filter(statut=Facture.STATUT_NORMALISE)
        .order_by("-updated_at")
    )

    if search_q:
        factures_qs = factures_qs.filter(
            Q(reference_dossier__icontains=search_q)
            | Q(numero_bl__icontains=search_q)
            | Q(client_nom__icontains=search_q)
            | Q(normalisation__code_mecef__icontains=search_q)
            | Q(normalisation__nim__icontains=search_q)
        )

    paginator = Paginator(factures_qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "web_ui/factures/normalisees.html",
        {
            "active_menu": "factures",
            "active_submenu": "normalisees",
            "page_obj": page_obj,
            "paginator": paginator,
            "factures": page_obj.object_list,
            "total_count": paginator.count,
            "search_query": search_q,
        },
    )


@login_required
def factures_rejets_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Factures rejetées / Erreurs de normalisation DGI."""
    search_q = request.GET.get("q", "").strip()
    rejets_qs = Facture.objects.filter(statut=Facture.STATUT_REJETE).prefetch_related("lignes").order_by("-updated_at")

    if search_q:
        rejets_qs = rejets_qs.filter(
            Q(reference_dossier__icontains=search_q)
            | Q(numero_bl__icontains=search_q)
            | Q(client_nom__icontains=search_q)
            | Q(motif_rejet__icontains=search_q)
            | Q(entity__icontains=search_q)
        )

    paginator = Paginator(rejets_qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "web_ui/factures/rejets.html",
        {
            "active_menu": "factures",
            "active_submenu": "rejets",
            "page_obj": page_obj,
            "paginator": paginator,
            "rejets": page_obj.object_list,
            "total_count": paginator.count,
            "search_query": search_q,
        },
    )


@login_required
def factures_avoirs_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Factures d'avoir et annulations fiscales (US-04, Section 2.8.1)."""
    search_q = request.GET.get("q", "").strip()
    avoirs_qs = Facture.objects.filter(type_facture__in=[Facture.TYPE_FA, Facture.TYPE_EA]).order_by("-created_at")

    if search_q:
        avoirs_qs = avoirs_qs.filter(
            Q(reference_dossier__icontains=search_q)
            | Q(numero_bl__icontains=search_q)
            | Q(client_nom__icontains=search_q)
            | Q(code_mecef_origine__icontains=search_q)
        )

    paginator = Paginator(avoirs_qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "web_ui/factures/avoirs.html",
        {
            "active_menu": "factures",
            "active_submenu": "avoirs",
            "page_obj": page_obj,
            "paginator": paginator,
            "avoirs": page_obj.object_list,
            "total_count": paginator.count,
            "search_query": search_q,
        },
    )


@login_required
def dashboard_stats_view(request: HttpRequest) -> HttpResponse:
    """STATISTIQUES ET TABLEAU DE BORD (Section 2.2.5 & 2.8.1)."""
    from django.db.models import Sum

    # 1. Volumétrie des factures unitaires/élémentaires (au sens fiscal DGI)
    total_normalisees = Facture.objects.filter(statut=Facture.STATUT_NORMALISE).count()
    total_en_attente = Facture.objects.filter(
        statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]
    ).count()
    total_rejets = Facture.objects.filter(statut=Facture.STATUT_REJETE).count()
    total_avoirs = Facture.objects.filter(type_facture__in=[Facture.TYPE_FA, Facture.TYPE_EA]).count()
    total_factures = total_normalisees + total_en_attente + total_rejets
    taux_succes = round((total_normalisees / (total_normalisees + total_rejets) * 100), 1) if (total_normalisees + total_rejets) > 0 else 100.0

    # 2. Volumétrie des dossiers maritimes opérationnels (alignée avec la vue "En attente")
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

    # Dossiers opérationnels entièrement certifiés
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

    # Agrégation SQL performante et exacte pour les factures de vente normalisées (exclut les avoirs FA/EA)
    agg_norm = Facture.objects.filter(
        statut=Facture.STATUT_NORMALISE,
        type_facture__in=[Facture.TYPE_FV, Facture.TYPE_EV],
    ).aggregate(
        total_ht=Sum("montant_ht"),
        total_tva=Sum("montant_tva"),
        total_debours=Sum("montant_debours"),
        total_ttc=Sum("montant_ttc"),
    )
    total_ht = agg_norm["total_ht"] or 0
    total_tva = agg_norm["total_tva"] or 0
    total_debours = agg_norm["total_debours"] or 0
    total_ttc = agg_norm["total_ttc"] or 0

    # Calcul des ratios pourcentages réels pour les visualisations
    pct_ht = round((total_ht / total_ttc * 100), 1) if total_ttc > 0 else 0
    pct_tva = round((total_tva / total_ttc * 100), 1) if total_ttc > 0 else 0
    pct_debours = round((total_debours / total_ttc * 100), 1) if total_ttc > 0 else 0

    return render(
        request,
        "web_ui/stats/dashboard.html",
        {
            "active_menu": "stats",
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
        },
    )


@login_required
def historique_requetes_view(request: HttpRequest) -> HttpResponse:
    """HISTORIQUES > Historique des requêtes et échanges e-MECeF (Section 2.2.3 & 2.8.1)."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès au journal d'audit complet réservé aux administrateurs.")
        return redirect("web_ui:factures_import")
    search_q = request.GET.get("q", "").strip()
    logs_qs = AuditLog.objects.select_related("utilisateur").all().order_by("-created_at")

    if search_q:
        logs_qs = logs_qs.filter(
            Q(action__icontains=search_q)
            | Q(dossier_ref__icontains=search_q)
            | Q(message__icontains=search_q)
            | Q(ip_address__icontains=search_q)
            | Q(utilisateur__email__icontains=search_q)
        )

    paginator = Paginator(logs_qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Préparation des données JSON sécurisées pour l'inspection
    audit_logs_json = [
        {
            "id": l.id,
            "action": l.action,
            "dossier": l.dossier_ref or "",
            "payload": l.payload_envoye if isinstance(l.payload_envoye, (dict, list)) else {},
            "reponse": l.reponse_recue if isinstance(l.reponse_recue, (dict, list)) else {},
        }
        for l in page_obj.object_list
    ]

    return render(
        request,
        "web_ui/historique/requetes.html",
        {
            "active_menu": "historiques",
            "active_submenu": "requetes",
            "page_obj": page_obj,
            "paginator": paginator,
            "logs": page_obj.object_list,
            "audit_logs_json": audit_logs_json,
            "total_count": paginator.count,
            "search_query": search_q,
        },
    )


@login_required
def preferences_view(request: HttpRequest) -> HttpResponse:
    """PRÉFÉRENCES > Paramètres API e-MECeF & SMTP (Réservé Admin - Section 2.2.6)."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    prefs = SystemPreference.get_solo()
    if request.method == "POST":
        action = request.POST.get("action_type")
        if action == "backup_db":
            from django.core.management import call_command
            import io
            out = io.StringIO()
            try:
                call_command("backup_db", stdout=out)
                messages.success(request, "Sauvegarde de la base de données effectuée avec succès.")
            except Exception as e:
                messages.error(request, f"Échec de la sauvegarde : {e}")
            return redirect("web_ui:preferences")

        # Modification des paramètres sensibles : vérification obligatoire du mot de passe administrateur
        confirm_password = request.POST.get("confirm_password", "")
        if not confirm_password or not request.user.check_password(confirm_password):
            messages.error(request, "Mot de passe administrateur incorrect. Les modifications sensibles ont été rejetées.")
            return redirect("web_ui:preferences")

        # Mise à jour de l'environnement (Sandbox vs Production)
        mode_env = request.POST.get("mode_environnement", "").strip()
        if mode_env in (SystemPreference.MODE_SANDBOX, SystemPreference.MODE_PROD):
            prefs.mode_environnement = mode_env

        # Mise à jour AGL
        new_token_agl = request.POST.get("bearer_token", "").strip()
        if new_token_agl:
            prefs.set_token_agl(new_token_agl)
        prefs.ifu_emetteur = request.POST.get("ifu_emetteur", "").strip() or prefs.ifu_emetteur

        # Mise à jour COSCO
        new_token_cosco = request.POST.get("bearer_token_cosco", "").strip()
        if new_token_cosco:
            prefs.set_token_cosco(new_token_cosco)
        prefs.ifu_cosco = request.POST.get("ifu_cosco", "").strip() or prefs.ifu_cosco

        # Paramètres SMTP & Notifications (ne jamais écraser si absents du formulaire POST)
        if "smtp_host" in request.POST:
            prefs.smtp_host = request.POST.get("smtp_host", "").strip()
        if "smtp_port" in request.POST:
            try:
                prefs.smtp_port = int(request.POST.get("smtp_port", 587))
            except (ValueError, TypeError):
                prefs.smtp_port = 587
        if "smtp_user" in request.POST:
            prefs.smtp_user = request.POST.get("smtp_user", "").strip()
        smtp_pwd = request.POST.get("smtp_password", "")
        if smtp_pwd:
            from apps.core.crypto import encrypt_token
            prefs.smtp_password = encrypt_token(smtp_pwd)
        if "notification_email" in request.POST:
            prefs.notification_email = request.POST.get("notification_email", "").strip() or prefs.notification_email

        prefs.save()
        AuditLog.objects.create(
            utilisateur=request.user,
            action="CONFIG_UPDATE",
            ip_address=request.META.get("REMOTE_ADDR"),
            message="Mise à jour sécurisée des paramètres fiscaux AGL/COSCO et configuration SMTP",
        )
        messages.success(request, "Paramètres fiscaux (AGL & COSCO) et serveur SMTP enregistrés avec succès.")
        return redirect("web_ui:preferences")

    # Récupération de l'état de la base et dernière sauvegarde
    import os
    import django
    from django.conf import settings
    from django.db import connection

    db_vendor = connection.vendor
    db_engine_name = "PostgreSQL" if db_vendor == "postgresql" else "SQLite3"

    if db_vendor == "postgresql":
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_size_pretty(pg_database_size(current_database()));")
                row = cursor.fetchone()
                db_size = row[0] if row else "Inconnue"
        except Exception:
            db_size = "Connecté"
    else:
        db_path = getattr(settings, "DB_PATH", str(settings.BASE_DIR / "db.sqlite3"))
        db_size = f"{os.path.getsize(db_path) / 1024:.1f} Ko" if os.path.exists(db_path) else "0 Ko"

    backups_dir = settings.BASE_DIR / "backups"
    last_backup_info = None
    if os.path.exists(backups_dir):
        files = sorted(
            [os.path.join(backups_dir, f) for f in os.listdir(backups_dir) if f.endswith(".gz")],
            key=os.path.getmtime,
            reverse=True,
        )
        if files:
            last_file = files[0]
            from datetime import datetime
            last_backup_info = {
                "name": os.path.basename(last_file),
                "size": f"{os.path.getsize(last_file) / 1024:.1f} Ko",
                "date": datetime.fromtimestamp(os.path.getmtime(last_file)).strftime("%d/%m/%Y à %H:%M"),
            }

    # Statistiques d'exploitation pour le cockpit
    from apps.invoices.models import Facture
    stats_data = {
        "total_factures": Facture.objects.count(),
        "total_normalisees": Facture.objects.filter(statut=Facture.STATUT_NORMALISE).count(),
        "total_en_attente": Facture.objects.filter(statut__in=[Facture.STATUT_EN_ATTENTE, Facture.STATUT_BROUILLON]).count(),
        "total_avoirs": Facture.objects.filter(type_facture__in=[Facture.TYPE_FA, Facture.TYPE_EA]).count(),
        "django_version": django.get_version(),
        "db_engine_name": db_engine_name,
    }

    def mask_token(plain_token: str | None) -> str:
        if not plain_token:
            return ""
        s = plain_token.strip()
        if len(s) <= 12:
            return "******"
        return f"{s[:6]}...{s[-6:]}"

    return render(
        request,
        "web_ui/preferences/parametres.html",
        {
            "active_menu": "preferences",
            "prefs": prefs,
            "masked_token_agl": mask_token(prefs.get_token_agl()),
            "masked_token_cosco": mask_token(prefs.get_token_cosco()),
            "db_size": db_size,
            "last_backup": last_backup_info,
            "stats": stats_data,
        },
    )


@login_required
def historique_imports_view(request: HttpRequest) -> HttpResponse:
    """HISTORIQUES > Historique des imports Excel ALIS (Section 2.2.3 & 2.8.1)."""
    search_q = request.GET.get("q", "").strip()
    logs_imports_qs = AuditLog.objects.select_related("utilisateur").filter(action="IMPORT_EXCEL").order_by("-created_at")
    if not request.user.is_admin_role:
        logs_imports_qs = logs_imports_qs.filter(utilisateur=request.user)

    if search_q:
        logs_imports_qs = logs_imports_qs.filter(
            Q(message__icontains=search_q)
            | Q(ip_address__icontains=search_q)
            | Q(utilisateur__email__icontains=search_q)
        )

    paginator = Paginator(logs_imports_qs, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "web_ui/historique/imports.html",
        {
            "active_menu": "historiques",
            "active_submenu": "imports",
            "page_obj": page_obj,
            "paginator": paginator,
            "logs": page_obj.object_list,
            "total_count": paginator.count,
            "search_query": search_q,
        },
    )


@login_required
def profil_password_view(request: HttpRequest) -> HttpResponse:
    """PROFIL > Modifier mot de passe professionnel (Section 2.8.1)."""
    if request.method == "POST":
        old_password = request.POST.get("old_password", "")
        new_password = request.POST.get("new_password", "")
        confirm_password = request.POST.get("confirm_password", "")

        if not request.user.check_password(old_password):
            messages.error(request, "Le mot de passe actuel saisi est incorrect.")
        elif len(new_password) < 8:
            messages.error(request, "Le nouveau mot de passe doit comporter au moins 8 caractères.")
        elif new_password != confirm_password:
            messages.error(request, "La confirmation ne correspond pas au nouveau mot de passe.")
        else:
            request.user.set_password(new_password)
            request.user.save()
            # Maintien de la session active après changement de mot de passe
            from django.contrib.auth import update_session_auth_hash
            update_session_auth_hash(request, request.user)
            AuditLog.objects.create(
                utilisateur=request.user,
                action="CONFIG_UPDATE",
                ip_address=request.META.get("REMOTE_ADDR"),
                message=f"Modification réussie du mot de passe pour {request.user.email}",
            )
            messages.success(request, "Votre mot de passe a été mis à jour avec succès.")
            return redirect("web_ui:factures_import")

    return render(
        request,
        "web_ui/profil/modifier_mot_de_passe.html",
        {
            "active_menu": "profil",
        },
    )


@login_required
def utilisateurs_liste_view(request: HttpRequest) -> HttpResponse:
    """UTILISATEURS > Gestion des Facturiers et Administrateurs (Section 2.2.1 & 2.8.1)."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    utilisateurs = Utilisateur.objects.all().annotate(
        nb_factures_certifiees=Count("factures_creees", filter=Q(factures_creees__statut=Facture.STATUT_NORMALISE)),
        nb_imports=Count("fichiers_importes", distinct=True),
    ).order_by("email")

    return render(
        request,
        "web_ui/utilisateurs/liste.html",
        {
            "active_menu": "utilisateurs",
            "utilisateurs": utilisateurs,
        },
    )


@login_required
def utilisateur_toggle_statut_view(request: HttpRequest, user_id: int) -> HttpResponse:
    """UTILISATEURS > Activer / Désactiver un compte collaborateur."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    if request.method != "POST":
        return redirect("web_ui:utilisateurs_liste")

    target_user = get_object_or_404(Utilisateur, id=user_id)

    # Empêcher l'administrateur connecté de se désactiver lui-même
    if target_user.id == request.user.id:
        messages.warning(request, "Vous ne pouvez pas désactiver votre propre compte administrateur.")
        return redirect("web_ui:utilisateurs_liste")

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=["is_active"])

    etat_str = "activé" if target_user.is_active else "désactivé"
    AuditLog.objects.create(
        utilisateur=request.user,
        action="CONFIG_UPDATE",
        ip_address=request.META.get("REMOTE_ADDR"),
        message=f"Compte {target_user.email} {etat_str} par l'administrateur {request.user.email}",
    )
    messages.success(request, f"Le compte {target_user.email} a été {etat_str} avec succès.")
    return redirect("web_ui:utilisateurs_liste")


@login_required
def utilisateur_reinitialiser_mot_de_passe_view(request: HttpRequest, user_id: int) -> HttpResponse:
    """UTILISATEURS > Réinitialiser le mot de passe d'un utilisateur par l'administrateur."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    if request.method != "POST":
        return redirect("web_ui:utilisateurs_liste")

    target_user = get_object_or_404(Utilisateur, id=user_id)
    new_password = request.POST.get("new_password", "").strip()

    if len(new_password) < 8:
        messages.error(request, "Le mot de passe doit comporter au moins 8 caractères.")
        return redirect("web_ui:utilisateurs_liste")

    target_user.set_password(new_password)
    target_user.save()

    AuditLog.objects.create(
        utilisateur=request.user,
        action="CONFIG_UPDATE",
        ip_address=request.META.get("REMOTE_ADDR"),
        message=f"Réinitialisation administrative du mot de passe pour {target_user.email}",
    )
    messages.success(request, f"Le mot de passe de {target_user.email} a été réinitialisé avec succès.")
    return redirect("web_ui:utilisateurs_liste")


@login_required
def utilisateur_supprimer_view(request: HttpRequest, user_id: int) -> HttpResponse:
    """UTILISATEURS > Supprimer définitivement un compte utilisateur (Section 2.2.1)."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    if request.method != "POST":
        return redirect("web_ui:utilisateurs_liste")

    target_user = get_object_or_404(Utilisateur, id=user_id)

    # Empêcher l'administrateur connecté de se supprimer lui-même
    if target_user.id == request.user.id:
        messages.warning(request, "Vous ne pouvez pas supprimer votre propre compte administrateur.")
        return redirect("web_ui:utilisateurs_liste")

    email_supprime = target_user.email
    role_supprime = target_user.get_role_display()

    # Si l'utilisateur a des fichiers importés, on les réassigne à l'admin connecté pour éviter une suppression en cascade de l'historique
    from apps.invoices.models import FichierImporte
    FichierImporte.objects.filter(uploaded_by=target_user).update(uploaded_by=request.user)

    target_user.delete()

    AuditLog.objects.create(
        utilisateur=request.user,
        action="CONFIG_UPDATE",
        ip_address=request.META.get("REMOTE_ADDR"),
        message=f"Suppression définitive du compte {email_supprime} ({role_supprime}) par l'administrateur {request.user.email}",
    )
    messages.success(request, f"Le compte {email_supprime} a été supprimé définitivement.")
    return redirect("web_ui:utilisateurs_liste")


@login_required
def utilisateur_ajouter_view(request: HttpRequest) -> HttpResponse:
    """UTILISATEURS > Ajouter un nouveau compte Facturier ou Administrateur (Section 2.2.1)."""
    if not request.user.is_admin_role:
        messages.error(request, "Accès réservé aux administrateurs de la DSI.")
        return redirect("web_ui:factures_import")

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        role = request.POST.get("role", Utilisateur.ROLE_FACTURIER)
        service = request.POST.get("service", "Facturation Maritime").strip()
        password = request.POST.get("password", "")

        valid_roles = {r[0] for r in Utilisateur.ROLE_CHOICES}
        if role not in valid_roles:
            role = Utilisateur.ROLE_FACTURIER

        if not email or "@" not in email:
            messages.error(request, "Veuillez saisir une adresse email professionnelle valide.")
        elif Utilisateur.objects.filter(email=email).exists():
            messages.error(request, f"Un compte avec l'adresse {email} existe déjà.")
        elif len(password) < 8:
            messages.error(request, "Le mot de passe initial doit contenir au moins 8 caractères.")
        else:
            is_staff = role == Utilisateur.ROLE_ADMIN
            is_superuser = role == Utilisateur.ROLE_ADMIN
            user = Utilisateur.objects.create_user(
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                role=role,
                service=service,
                is_staff=is_staff,
                is_superuser=is_superuser,
            )
            AuditLog.objects.create(
                utilisateur=request.user,
                action="CONFIG_UPDATE",
                ip_address=request.META.get("REMOTE_ADDR"),
                message=f"Création d'un nouveau compte {user.get_role_display()} pour {user.email}",
            )
            messages.success(request, f"Compte {user.email} créé avec succès ({user.get_role_display()}).")
            return redirect("web_ui:utilisateurs_liste")

    return render(
        request,
        "web_ui/utilisateurs/ajouter.html",
        {
            "active_menu": "utilisateurs",
        },
    )


@login_required
def factures_supprimer_fichier_view(request: HttpRequest) -> HttpResponse:
    """
    Suppression d'un ou plusieurs fichiers importés avec contrôle de mot de passe et permissions.
    - Vérification obligatoire du mot de passe de l'utilisateur connecté.
    - Seul l'auteur du document ou un administrateur peut supprimer un fichier.
    - Supporte la suppression unitaire et la suppression en masse (liste d'identifiants).
    """
    if request.method != "POST":
        return redirect("web_ui:factures_import")

    from apps.invoices.models import FichierImporte

    password = request.POST.get("password", "")
    if not password or not request.user.check_password(password):
        messages.error(request, "Mot de passe de confirmation incorrect. Suppression annulée.")
        return redirect("web_ui:factures_import")

    # Récupérer les identifiants sélectionnés (cast int sécurisé)
    raw_ids = list(request.POST.getlist("file_ids"))
    single_id = request.POST.get("file_id")
    if single_id and single_id not in raw_ids:
        raw_ids.append(single_id)
    file_ids = []
    for fid in raw_ids:
        try:
            file_ids.append(int(fid))
        except (TypeError, ValueError):
            continue

    if not file_ids:
        messages.warning(request, "Aucun fichier sélectionné pour la suppression.")
        return redirect("web_ui:factures_import")

    fichiers = FichierImporte.objects.filter(id__in=file_ids).select_related("uploaded_by")
    deleted_count = 0
    refused_count = 0
    deleted_names = []

    is_admin = request.user.is_admin_role

    for f in fichiers:
        # Contrôle d'accès : auteur ou administrateur
        if f.uploaded_by_id == request.user.id or is_admin:
            nom = f.nom_original
            # Suppression du fichier sur le disque
            if f.fichier:
                f.fichier.delete(save=False)
            f.delete()
            deleted_count += 1
            deleted_names.append(nom)
        else:
            refused_count += 1

    if deleted_count > 0:
        names_str = ", ".join(deleted_names[:5])
        if len(deleted_names) > 5:
            names_str += f" et {len(deleted_names) - 5} autre(s)"

        AuditLog.objects.create(
            utilisateur=request.user,
            action="PURGE_DB",
            ip_address=request.META.get("REMOTE_ADDR"),
            message=f"Suppression de {deleted_count} fichier(s) importé(s) ({names_str}).",
        )
        messages.success(request, f"{deleted_count} fichier(s) supprimé(s) avec succès.")

    if refused_count > 0:
        messages.error(
            request,
            f"{refused_count} fichier(s) non supprimé(s) : vous n'avez pas les droits pour supprimer les documents déposés par d'autres collaborateurs.",
        )

    return redirect("web_ui:factures_import")


_PREDICTIONS_HISTORY_CACHE: dict[str, Any] | None = None


def _load_predictions_history() -> dict[str, Any]:
    """Charge une seule fois la base de connaissances historique (JSON léger) pour des prédictions pointues."""
    global _PREDICTIONS_HISTORY_CACHE
    if _PREDICTIONS_HISTORY_CACHE is not None:
        return _PREDICTIONS_HISTORY_CACHE
    import json
    from pathlib import Path

    data_path = Path(__file__).resolve().parent / "data" / "predictions_historique.json"
    if data_path.exists():
        try:
            _PREDICTIONS_HISTORY_CACHE = json.loads(data_path.read_text(encoding="utf-8"))
            return _PREDICTIONS_HISTORY_CACHE
        except Exception:
            pass
    _PREDICTIONS_HISTORY_CACHE = {}
    return _PREDICTIONS_HISTORY_CACHE


@login_required
def factures_nouvelle_view(request: HttpRequest) -> HttpResponse:
    """FACTURES > Saisie manuelle d'une facture (Ordinaire ou Surestaries, COSCO ou Non-COSCO)."""
    import json
    from decimal import Decimal
    from django.core.cache import cache
    from django.db import IntegrityError, transaction
    from django.http import JsonResponse
    from apps.invoices.models import LigneFacture

    hist = _load_predictions_history()

    ALIS_TOP_AMOUNTS_BY_CODE: dict[str, list[tuple[int, int]]] = {
        "REC-ISPS": [(3550, 907), (6750, 400), (1775, 178), (7100, 126), (10650, 29), (14200, 15), (17750, 12), (5325, 5), (6400, 5), (9600, 5), (28400, 4), (32000, 3)],
        "REC-ECH": [(20300, 991), (40600, 648), (10150, 179), (81200, 104), (60938, 78), (48956, 50), (153110, 48), (122390, 46), (60900, 38), (61195, 36), (244781, 34), (15254, 134)],
        "ADMIN-DOCS": [(3046, 908), (6090, 520), (1523, 179), (6092, 124), (12180, 88), (3045, 66), (9138, 29), (24360, 18), (18270, 18), (12184, 15), (15230, 12), (9135, 8)],
        "REC-STAM": [(3000, 521)],
        "COMM": [(236, 1423), (118, 321), (473, 219), (709, 51), (945, 34), (354, 25), (1181, 22), (591, 14), (2363, 8), (1772, 7), (1418, 7), (827, 6)],
        "COMM-FISC": [(305, 2816)],
        "CGUP": [(1015, 2274)],
        "REC-LET": [(17966, 1300), (15225, 1220), (7613, 999)],
        "REC-REC": [(43118, 350), (36540, 284), (18270, 183)],
        "SUR-COM": [(3780, 42), (2835, 18), (5040, 17), (1260, 12), (1890, 12), (4725, 12), (6300, 11), (2520, 11), (1748, 8), (1800, 7), (5985, 7), (12285, 7)],
        "SUR-AGL": [(3780, 42), (2835, 18), (5040, 17), (1260, 12), (1890, 12), (4725, 12), (6300, 11), (2520, 11), (1748, 8), (1800, 7), (5985, 7), (12285, 7)],
    }

    def get_top_amounts_by_code() -> dict[str, list[dict[str, int]]]:
        cache_key = "web_ui:top_amounts_by_code:v4"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        db_by_code: dict[str, dict[int, int]] = {}

        # 1. Montants réellement saisis (cellules jaunes) dans Facture.payload_recap (dédupliqués par BL)
        recap_field_to_code = {
            "redevanceIsps": "REC-ISPS",
            "echangeConnaissement": "REC-ECH",
            "adminDocsFee": "ADMIN-DOCS",
            "timbreFiscal": "REC-STAM",
            "commission": "COMM",
            "commissionTimbre": "COMM-FISC",
            "fraisSydonia": "CGUP",
            "lettreGarantie": "REC-LET",
            "rectifManifeste": "REC-REC",
            "redevanceCncb": "CNCB",
            "redevanceDtmfl": "DTMFL",
        }
        seen_bl_recap: set[str] = set()
        for f_bl, p_recap in Facture.objects.exclude(payload_recap__isnull=True).values_list("numero_bl", "payload_recap"):
            if not isinstance(p_recap, dict):
                continue
            bl_key = (f_bl or "").strip().upper()
            if bl_key and bl_key in seen_bl_recap:
                continue
            if bl_key:
                seen_bl_recap.add(bl_key)
            t1 = p_recap.get("tableau1") or {}
            for field_name, code_k in recap_field_to_code.items():
                val = t1.get(field_name)
                if val and float(val) > 0:
                    mnt = int(round(float(val)))
                    bucket = db_by_code.setdefault(code_k, {})
                    bucket[mnt] = bucket.get(mnt, 0) + 1
            sur = p_recap.get("surestaries") or {}
            deb_lines = sur.get("deboursLines") or ([sur.get("surestariesArmateur")] if sur.get("surestariesArmateur") else [])
            for val in deb_lines:
                if val and float(val) > 0:
                    mnt = int(round(float(val)))
                    bucket = db_by_code.setdefault("SUR-DEB", {})
                    bucket[mnt] = bucket.get(mnt, 0) + 1
            prest_lines = sur.get("prestationsLines") or ([sur.get("cisionHt")] if sur.get("cisionHt") else [])
            for val in prest_lines:
                if val and float(val) > 0:
                    mnt = int(round(float(val)))
                    for sur_code in ("SUR-COM", "SUR-AGL"):
                        bucket = db_by_code.setdefault(sur_code, {})
                        bucket[mnt] = bucket.get(mnt, 0) + 1

        # 2. Compléter avec les lignes directes de LigneFacture (codes non couverts par payload_recap)
        rows = (
            LigneFacture.objects.exclude(code__isnull=True)
            .exclude(code="")
            .filter(total_ligne_ttc__gt=0)
            .values("code", "total_ligne_ttc")
            .annotate(freq=Count("id"))
            .order_by("code", "-freq", "-total_ligne_ttc")
        )
        for r in rows:
            c_up = (r["code"] or "").strip().upper()
            if not c_up:
                continue
            bucket = db_by_code.setdefault(c_up, {})
            mnt = int(r["total_ligne_ttc"])
            bucket[mnt] = bucket.get(mnt, 0) + int(r["freq"])

        fallback_by_code: dict[str, dict[int, int]] = {}
        for code_k, pairs in ALIS_TOP_AMOUNTS_BY_CODE.items():
            fallback_by_code[code_k] = {mnt: freq for mnt, freq in pairs}
        for code_k, pairs in (hist.get("amounts_by_code") or {}).items():
            bucket = fallback_by_code.setdefault(code_k.upper(), {})
            for mnt, freq in pairs:
                bucket[int(mnt)] = bucket.get(int(mnt), 0) + int(freq)

        all_codes = set(db_by_code.keys()) | set(fallback_by_code.keys())
        mapping: dict[str, list[dict[str, int]]] = {}
        for c_up in all_codes:
            db_map = db_by_code.get(c_up, {})
            fb_map = fallback_by_code.get(c_up, {})
            db_ordered = sorted(db_map.items(), key=lambda kv: (-kv[1], -kv[0]))
            fb_ordered = sorted(
                ((m, f) for m, f in fb_map.items() if m not in db_map),
                key=lambda kv: (-kv[1], -kv[0]),
            )
            combined = db_ordered + fb_ordered
            mapping[c_up] = [{"montant": m, "freq": f} for m, f in combined[:30]]
        cache.set(cache_key, mapping, 600)
        return mapping

    # Lookup AJAX d'un BL existant pour pré-remplir Client / Navire / Voyage / Ville
    lookup_bl = request.GET.get("lookup_bl", "").strip().upper()
    if request.method == "GET" and lookup_bl:
        existing = Facture.objects.filter(numero_bl__iexact=lookup_bl).order_by("-updated_at").first()
        if existing:
            return JsonResponse({
                "found": True,
                "client_nom": existing.client_nom or "",
                "client_ifu": existing.client_ifu or "",
                "client_adresse": existing.client_adresse or "",
                "nom_navire": existing.nom_navire or "",
                "numero_voyage": existing.numero_voyage or "",
            })
        hist_bl = (hist.get("bl_index") or {}).get(lookup_bl)
        if hist_bl:
            return JsonResponse({"found": True, **hist_bl})
        return JsonResponse({"found": False})

    # Autocomplétion AJAX légère depuis PostgreSQL (client, ifu, ville, navire, voyage)
    suggest = request.GET.get("suggest", "").strip().lower()
    if request.method == "GET" and suggest:
        q = request.GET.get("q", "").strip()
        navire_filter = request.GET.get("navire", "").strip()
        limit = 12

        if suggest == "client":
            seen: dict[str, dict[str, str]] = {}
            q_up = q.upper()
            client_qs = Client.objects.exclude(nom="").order_by("-updated_at")
            fac_qs = Facture.objects.exclude(client_nom="").order_by("-updated_at")
            if q:
                client_qs = client_qs.filter(nom__icontains=q)
                fac_qs = fac_qs.filter(client_nom__icontains=q)
            for c in client_qs.values("nom", "ifu", "adresse")[: limit * 3]:
                nom = (c["nom"] or "").strip().upper()
                if not nom:
                    continue
                if nom not in seen:
                    seen[nom] = {
                        "nom": nom,
                        "ifu": (c["ifu"] or "").strip(),
                        "adresse": (c["adresse"] or "").strip().upper(),
                    }
            for f in fac_qs.values("client_nom", "client_ifu", "client_adresse")[: limit * 4]:
                nom = (f["client_nom"] or "").strip().upper()
                if not nom:
                    continue
                if nom not in seen:
                    seen[nom] = {
                        "nom": nom,
                        "ifu": (f["client_ifu"] or "").strip(),
                        "adresse": (f["client_adresse"] or "").strip().upper(),
                    }
                else:
                    if not seen[nom]["ifu"] and f["client_ifu"]:
                        seen[nom]["ifu"] = f["client_ifu"].strip()
                    if not seen[nom]["adresse"] and f["client_adresse"]:
                        seen[nom]["adresse"] = f["client_adresse"].strip().upper()
            for hc in hist.get("clients") or []:
                nom = (hc.get("nom") or "").strip().upper()
                if not nom or (q_up and q_up not in nom):
                    continue
                if nom not in seen:
                    seen[nom] = {
                        "nom": nom,
                        "ifu": (hc.get("ifu") or "").strip(),
                        "adresse": (hc.get("adresse") or "").strip().upper(),
                    }
                else:
                    if not seen[nom]["ifu"] and hc.get("ifu"):
                        seen[nom]["ifu"] = str(hc["ifu"]).strip()
                    if not seen[nom]["adresse"] and hc.get("adresse"):
                        seen[nom]["adresse"] = str(hc["adresse"]).strip().upper()
            items = list(seen.values())
            if q_up:
                items.sort(key=lambda x: (0 if x["nom"].startswith(q_up) else 1, x["nom"]))
            return JsonResponse({"suggestions": items[:limit]})

        if suggest == "ifu":
            seen_ifu: dict[str, dict[str, str]] = {}
            q_up = q.upper()
            client_qs = Client.objects.exclude(ifu__isnull=True).exclude(ifu="").order_by("-updated_at")
            fac_qs = Facture.objects.exclude(client_ifu__isnull=True).exclude(client_ifu="").order_by("-updated_at")
            if q:
                client_qs = client_qs.filter(ifu__icontains=q)
                fac_qs = fac_qs.filter(client_ifu__icontains=q)
            for c in client_qs.values("ifu", "nom", "adresse")[: limit * 3]:
                ifu = (c["ifu"] or "").strip()
                if not ifu:
                    continue
                if ifu not in seen_ifu:
                    seen_ifu[ifu] = {
                        "ifu": ifu,
                        "nom": (c["nom"] or "").strip().upper(),
                        "adresse": (c["adresse"] or "").strip().upper(),
                    }
            for f in fac_qs.values("client_ifu", "client_nom", "client_adresse")[: limit * 4]:
                ifu = (f["client_ifu"] or "").strip()
                if not ifu:
                    continue
                if ifu not in seen_ifu:
                    seen_ifu[ifu] = {
                        "ifu": ifu,
                        "nom": (f["client_nom"] or "").strip().upper(),
                        "adresse": (f["client_adresse"] or "").strip().upper(),
                    }
            for hc in hist.get("clients") or []:
                ifu = (hc.get("ifu") or "").strip()
                if not ifu or (q_up and q_up not in ifu.upper()):
                    continue
                if ifu not in seen_ifu:
                    seen_ifu[ifu] = {
                        "ifu": ifu,
                        "nom": (hc.get("nom") or "").strip().upper(),
                        "adresse": (hc.get("adresse") or "").strip().upper(),
                    }
            items_ifu = list(seen_ifu.values())
            if q_up:
                items_ifu.sort(key=lambda x: (0 if x["ifu"].upper().startswith(q_up) else 1, x["ifu"]))
            return JsonResponse({"suggestions": items_ifu[:limit]})

        if suggest == "ville":
            standard_villes = [
                "COTONOU/ BENIN",
                "LAGOS/ NIGERIA",
                "NIAMEY/ NIGER",
                "LOME/ TOGO",
                "OUAGADOUGOU/ BURKINA FASO",
                "BAMAKO/ MALI",
            ]
            results: list[str] = []
            seen_v: set[str] = set()
            q_upper = q.upper()

            fac_qs = Facture.objects.exclude(client_adresse__isnull=True).exclude(client_adresse="")
            client_qs = Client.objects.exclude(adresse__isnull=True).exclude(adresse="")
            if q:
                fac_qs = fac_qs.filter(client_adresse__icontains=q)
                client_qs = client_qs.filter(adresse__icontains=q)

            for v in fac_qs.order_by("-updated_at").values_list("client_adresse", flat=True)[: limit * 3]:
                val = (v or "").strip().upper()
                if val and val not in seen_v:
                    seen_v.add(val)
                    results.append(val)
            for v in client_qs.order_by("-updated_at").values_list("adresse", flat=True)[: limit * 3]:
                val = (v or "").strip().upper()
                if val and val not in seen_v:
                    seen_v.add(val)
                    results.append(val)
            for hv, _cnt in hist.get("villes") or []:
                val = (hv or "").strip().upper()
                if val and (not q_upper or q_upper in val) and val not in seen_v:
                    seen_v.add(val)
                    results.append(val)
            for v in standard_villes:
                if (not q_upper or q_upper in v) and v not in seen_v:
                    seen_v.add(v)
                    results.append(v)
            if q_upper:
                results.sort(key=lambda x: (0 if x.startswith(q_upper) else 1))
            return JsonResponse({"suggestions": results[:limit]})

        if suggest == "navire":
            q_up = q.upper()
            fac_qs = Facture.objects.exclude(nom_navire__isnull=True).exclude(nom_navire="")
            if q:
                fac_qs = fac_qs.filter(nom_navire__icontains=q)
            results = []
            seen_n: set[str] = set()
            for n in fac_qs.order_by("-updated_at").values_list("nom_navire", flat=True)[: limit * 4]:
                val = (n or "").strip().upper()
                if val and val not in seen_n:
                    seen_n.add(val)
                    results.append(val)
            for hn, _cnt in hist.get("navires") or []:
                val = (hn or "").strip().upper()
                if val and (not q_up or q_up in val) and val not in seen_n:
                    seen_n.add(val)
                    results.append(val)
            if q_up:
                results.sort(key=lambda x: (0 if x.startswith(q_up) else 1))
            return JsonResponse({"suggestions": results[:limit]})

        if suggest == "voyage":
            q_up = q.upper()
            nav_up = navire_filter.upper()
            results = []
            seen_voy: set[str] = set()
            base_qs = Facture.objects.exclude(numero_voyage__isnull=True).exclude(numero_voyage="")
            if q:
                base_qs = base_qs.filter(numero_voyage__icontains=q)
            if navire_filter:
                for voy in (
                    base_qs.filter(nom_navire__iexact=navire_filter)
                    .order_by("-updated_at")
                    .values_list("numero_voyage", flat=True)[: limit * 3]
                ):
                    val = (voy or "").strip().upper()
                    if val and val not in seen_voy:
                        seen_voy.add(val)
                        results.append(val)
                for hv, _cnt in (hist.get("voyages_by_navire") or {}).get(nav_up, []):
                    val = (hv or "").strip().upper()
                    if val and (not q_up or q_up in val) and val not in seen_voy:
                        seen_voy.add(val)
                        results.append(val)
            for voy in base_qs.order_by("-updated_at").values_list("numero_voyage", flat=True)[: limit * 4]:
                val = (voy or "").strip().upper()
                if val and val not in seen_voy:
                    seen_voy.add(val)
                    results.append(val)
            for hv, _cnt in hist.get("voyages") or []:
                val = (hv or "").strip().upper()
                if val and (not q_up or q_up in val) and val not in seen_voy:
                    seen_voy.add(val)
                    results.append(val)
            if q_up:
                results.sort(key=lambda x: (0 if x.startswith(q_up) else 1))
            return JsonResponse({"suggestions": results[:limit]})

        if suggest == "ligne":
            catalogue_std = [
                {"code": "REC-ISPS", "designation": "Redevance ISPS", "groupe_taxe": "F", "part": "AGL", "montant_default": 6750},
                {"code": "REC-ISPS-COS", "designation": "Redevance ISPS", "groupe_taxe": "F", "part": "COSCO", "montant_default": 3694},
                {"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "part": "AGL", "montant_default": 23954},
                {"code": "REC-ECH-COS", "designation": "Echange Connaissement", "groupe_taxe": "B", "part": "COSCO", "montant_default": 27547},
                {"code": "ADMIN-DOCS", "designation": "Administrative Docs Fees", "groupe_taxe": "B", "part": "AGL", "montant_default": 3593},
                {"code": "REC-STAM", "designation": "Timbre Fiscal", "groupe_taxe": "F", "part": "AGL", "montant_default": 3000},
                {"code": "COMM", "designation": "Commission", "groupe_taxe": "B", "part": "AGL", "montant_default": 118},
                {"code": "COMM-FISC", "designation": "Commission/Timbre Fiscal", "groupe_taxe": "B", "part": "AGL", "montant_default": 305},
                {"code": "CGUP", "designation": "Frais Sydonia / GUP", "groupe_taxe": "B", "part": "AGL", "montant_default": 1015},
                {"code": "REC-LET", "designation": "Lettre de garantie", "groupe_taxe": "B", "part": "AGL", "montant_default": 17966},
                {"code": "REC-LET-COS", "designation": "Lettre de garantie", "groupe_taxe": "B", "part": "COSCO", "montant_default": 8982},
                {"code": "REC-REC", "designation": "Rectification de Manifeste", "groupe_taxe": "B", "part": "AGL", "montant_default": 43118},
                {"code": "CNCB", "designation": "Redevance CNCB", "groupe_taxe": "F", "part": "AGL", "montant_default": 7856},
                {"code": "DTMFL", "designation": "Redevance DTMFL", "groupe_taxe": "F", "part": "AGL", "montant_default": 19640},
                {"code": "SUR-DEB", "designation": "Total Débours", "groupe_taxe": "B", "part": "AGL", "montant_default": 0},
                {"code": "SUR-COM", "designation": "Total Prestations", "groupe_taxe": "B", "part": "AGL", "montant_default": 0},
                {"code": "SUR-COS", "designation": "Total Débours", "groupe_taxe": "B", "part": "COSCO", "montant_default": 99120},
                {"code": "SUR-AGL", "designation": "Total Prestations", "groupe_taxe": "B", "part": "AGL", "montant_default": 16260},
            ]
            seen_ln: dict[tuple[str, str], dict[str, Any]] = {}
            ln_qs = LigneFacture.objects.exclude(designation="").filter(total_ligne_ttc__gt=0)
            if q:
                ln_qs = ln_qs.filter(Q(code__icontains=q) | Q(designation__icontains=q))

            top_db = (
                ln_qs.values("code", "designation", "groupe_taxe")
                .annotate(freq=Count("id"))
                .order_by("-freq")[: limit * 3]
            )
            for row in top_db:
                code_v = (row["code"] or "").strip().upper()
                desig_v = (row["designation"] or "").strip().upper()
                grp_v = (row["groupe_taxe"] or "B").strip().upper()
                if grp_v not in ("A", "B", "F"):
                    grp_v = "B"
                key = (code_v, desig_v)
                if key in seen_ln:
                    continue
                part_v = "COSCO" if ("COSCO" in desig_v or code_v in ("ECHBC", "ISPSL", "SUR-COS")) else "AGL"
                top_amt = (
                    LigneFacture.objects.filter(code=row["code"], designation=row["designation"], total_ligne_ttc__gt=0)
                    .values("total_ligne_ttc")
                    .annotate(c=Count("id"))
                    .order_by("-c")
                    .first()
                )
                seen_ln[key] = {
                    "code": code_v,
                    "designation": desig_v,
                    "groupe_taxe": grp_v,
                    "part": part_v,
                    "montant_default": int(top_amt["total_ligne_ttc"]) if top_amt else 0,
                }
                if len(seen_ln) >= limit:
                    break

            q_up = q.upper()
            if len(seen_ln) < limit:
                for item in hist.get("lignes_top") or []:
                    c_v = (item.get("code") or "").upper()
                    d_v = (item.get("designation") or "").upper()
                    if q_up and q_up not in c_v and q_up not in d_v:
                        continue
                    key = (c_v, d_v)
                    if key not in seen_ln:
                        seen_ln[key] = {
                            "code": c_v,
                            "designation": d_v,
                            "groupe_taxe": item.get("groupe_taxe", "B"),
                            "part": item.get("part", "AGL"),
                            "montant_default": int(item.get("montant_default", 0)),
                        }
                        if len(seen_ln) >= limit:
                            break
            if len(seen_ln) < limit:
                for item in catalogue_std:
                    if q_up and q_up not in item["code"] and q_up not in item["designation"]:
                        continue
                    key = (item["code"], item["designation"])
                    if key not in seen_ln:
                        seen_ln[key] = item
                        if len(seen_ln) >= limit:
                            break
            return JsonResponse({"suggestions": list(seen_ln.values())[:limit]})

        if suggest == "montant":
            code_f = request.GET.get("code", "").strip()
            desig_f = request.GET.get("designation", "").strip()
            q_digits = "".join(ch for ch in q if ch.isdigit())
            if code_f:
                cached_list = get_top_amounts_by_code().get(code_f.upper())
                if cached_list:
                    if q_digits:
                        starts = [item for item in cached_list if str(item["montant"]).startswith(q_digits)]
                        contains = [item for item in cached_list if q_digits in str(item["montant"]) and not str(item["montant"]).startswith(q_digits)]
                        filtered = starts + contains
                    else:
                        filtered = cached_list
                    if filtered or not q_digits:
                        return JsonResponse({"suggestions": filtered[:8]})
            m_qs = LigneFacture.objects.filter(total_ligne_ttc__gt=0)
            if code_f and desig_f:
                m_qs = m_qs.filter(Q(code__iexact=code_f) | Q(designation__iexact=desig_f))
            elif code_f:
                m_qs = m_qs.filter(code__iexact=code_f)
            elif desig_f:
                m_qs = m_qs.filter(designation__icontains=desig_f)
            elif not q_digits:
                return JsonResponse({"suggestions": []})

            top_amounts = (
                m_qs.values("total_ligne_ttc")
                .annotate(freq=Count("id"))
                .order_by("-freq", "-total_ligne_ttc")[:50]
            )
            results_m = [
                {"montant": int(r["total_ligne_ttc"]), "freq": r["freq"]}
                for r in top_amounts
                if not q_digits or q_digits in str(int(r["total_ligne_ttc"]))
            ]
            return JsonResponse({"suggestions": results_m[:5]})

        return JsonResponse({"suggestions": []})

    # Génération à la volée du Récap Excel avant enregistrement (100% aligné recap1.xlsx)
    if request.method == "POST" and request.GET.get("action") == "recap":
        import re
        from apps.excel_parser.recap1_engine import compute_recap1_from_manual_lines
        from apps.excel_parser.recap_generator import generate_recap_excel_buffer

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"success": False, "error": "Payload JSON invalide."}, status=400)
        bl = str(body.get("numero_bl") or "BROUILLON").strip().upper()
        safe_bl = re.sub(r'[\r\n;/\\?%*:|"<>]', "_", bl) or "BROUILLON"
        lignes = body.get("lignes") or []
        is_cosco = bool(body.get("split_cosco", False)) or str(body.get("entity") or "").upper() == "COSCO"
        computed = compute_recap1_from_manual_lines(lignes, is_cosco=is_cosco)
        recap_invoice = {
            "blNumber": bl,
            "dossierRef": bl,
            "entity": str(body.get("entity") or ("COSCO" if is_cosco else "AGL")).strip().upper(),
            "clientName": str(body.get("client_nom") or "").strip().upper(),
            "clientIfu": str(body.get("client_ifu") or "").strip(),
            "clientAddress": str(body.get("client_adresse") or "COTONOU/ BENIN").strip().upper(),
            "vesselName": str(body.get("nom_navire") or "").strip().upper(),
            "voyage": str(body.get("numero_voyage") or "").strip().upper(),
            "isCosco": is_cosco,
            "recap": computed["payload_recap"],
        }
        buf = generate_recap_excel_buffer(recap_invoice)
        resp = HttpResponse(
            buf,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="RECAP_{safe_bl}.xlsx"'
        return resp

    if request.method == "POST":
        import re
        from apps.excel_parser.recap1_engine import (
            compute_recap1_from_manual_lines,
            is_surestarie_line as engine_is_surestarie,
            round_std,
        )

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"success": False, "error": "Payload JSON invalide."}, status=400)

        numero_bl = str(body.get("numero_bl") or "").strip().upper()
        client_nom = str(body.get("client_nom") or "").strip().upper()
        client_ifu = str(body.get("client_ifu") or "").strip()
        client_adresse = str(body.get("client_adresse") or "").strip().upper()
        client_contact = str(body.get("client_contact") or "").strip()
        nom_navire = str(body.get("nom_navire") or "").strip().upper()
        numero_voyage = str(body.get("numero_voyage") or "").strip().upper()
        date_arrivee = str(body.get("date_arrivee") or "").strip()
        entity = str(body.get("entity") or "AGL").strip().upper()
        categorie = str(body.get("categorie") or "ORDINAIRE").strip().upper()
        type_facture = str(body.get("type_facture") or "FV").strip().upper()
        mode_paiement = str(body.get("mode_paiement") or "ESPECES").strip().upper()
        code_mecef_origine = re.sub(r"[^A-Za-z0-9]", "", str(body.get("code_mecef_origine") or "")).upper()
        split_cosco = bool(body.get("split_cosco", False))
        auto_recap1 = bool(body.get("auto_recap1", False))
        raw_lignes = body.get("lignes") or []

        try:
            taux_aib = int(body.get("taux_aib") or 0)
        except (TypeError, ValueError):
            taux_aib = 0
        if taux_aib not in (0, 1, 5):
            taux_aib = 0

        if not numero_bl:
            return JsonResponse({"success": False, "error": "Le numéro de BL ou référence est obligatoire."}, status=400)
        if not client_nom:
            return JsonResponse({"success": False, "error": "Le nom du client est obligatoire."}, status=400)
        if client_ifu and (not client_ifu.isdigit() or len(client_ifu) != 13):
            return JsonResponse({"success": False, "error": "L'IFU doit contenir exactement 13 chiffres."}, status=400)
        if entity not in ("AGL", "COSCO", "SOCOPAO"):
            return JsonResponse({"success": False, "error": "Entité émettrice invalide."}, status=400)
        if type_facture not in ("FV", "EV", "FA", "EA"):
            return JsonResponse({"success": False, "error": "Type de facture invalide."}, status=400)
        if type_facture in ("FA", "EA") and len(code_mecef_origine) != 24:
            return JsonResponse(
                {"success": False, "error": "Pour un avoir (FA/EA), le code MECeF d'origine doit contenir exactement 24 caractères."},
                status=400,
            )
        if mode_paiement not in ("ESPECES", "VIREMENT", "CHEQUES", "MOBILEMONEY", "CARTEBANCAIRE", "CREDIT", "AUTRE"):
            return JsonResponse({"success": False, "error": f"Mode de paiement invalide : {mode_paiement}."}, status=400)
        if not isinstance(raw_lignes, list) or len(raw_lignes) == 0:
            return JsonResponse({"success": False, "error": "Ajoutez au moins une ligne de facturation."}, status=400)

        ville_pays_map = {
            "COTONOU": "COTONOU/ BENIN",
            "PORTO-NOVO": "PORTO-NOVO/ BENIN",
            "PARAKOU": "PARAKOU/ BENIN",
            "LAGOS": "LAGOS/ NIGERIA",
            "ABUJA": "ABUJA/ NIGERIA",
            "KANO": "KANO/ NIGERIA",
            "NIAMEY": "NIAMEY/ NIGER",
            "MARADI": "MARADI/ NIGER",
            "ZINDER": "ZINDER/ NIGER",
            "TESSAOUA": "TESSAOUA/ NIGER",
            "LOME": "LOME/ TOGO",
            "OUAGADOUGOU": "OUAGADOUGOU/ BURKINA FASO",
            "BOBO-DIOULASSO": "BOBO-DIOULASSO/ BURKINA FASO",
            "BAMAKO": "BAMAKO/ MALI",
            "ABIDJAN": "ABIDJAN/ COTE D IVOIRE",
        }
        if client_adresse:
            client_adresse = ville_pays_map.get(client_adresse, client_adresse)
        else:
            client_adresse = "COTONOU/ BENIN"

        parsed_lignes: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_lignes, start=1):
            designation = str(item.get("designation") or "").strip()
            code = str(item.get("code") or "").strip().upper() or f"LIG-{idx}"
            groupe = str(item.get("groupe_taxe") or "B").strip().upper()
            part = str(item.get("part") or entity).strip().upper()
            amount_mode = str(item.get("amount_mode") or ("RECAP" if auto_recap1 else "TTC")).strip().upper()
            try:
                montant_ttc = round_std(float(item.get("montant_ttc") or 0))
                quantite = Decimal(str(item.get("quantite") or "1"))
            except (TypeError, ValueError):
                return JsonResponse({"success": False, "error": f"Montant invalide sur la ligne {idx}."}, status=400)

            if not designation or montant_ttc <= 0:
                continue
            if quantite <= 0:
                quantite = Decimal("1")
            if groupe not in ("A", "B", "F"):
                groupe = "B"
            parsed_lignes.append({
                "code": code,
                "designation": designation,
                "groupe_taxe": groupe,
                "montant_ttc": montant_ttc,
                "quantite": quantite,
                "part": "COSCO" if part == "COSCO" else "AGL",
                "amount_mode": amount_mode,
            })

        if not parsed_lignes:
            return JsonResponse({"success": False, "error": "Toutes les lignes ont un montant nul ou vide."}, status=400)

        def build_totals(lines: list[dict[str, Any]]) -> tuple[int, int, int, int, int]:
            # Calcul agrege identique a la DGI e-MECeF (arrondi half-up sur la somme du groupe B)
            ttc_b = sum(int(ln["montant_ttc"]) for ln in lines if ln["groupe_taxe"] == "B")
            ttc_a = sum(int(ln["montant_ttc"]) for ln in lines if ln["groupe_taxe"] == "A")
            ttc_f = sum(int(ln["montant_ttc"]) for ln in lines if ln["groupe_taxe"] not in ("A", "B"))
            ht_sum = round_std(ttc_b / 1.18) if ttc_b > 0 else 0
            tva_sum = ttc_b - ht_sum
            debours_sum = ttc_a + ttc_f
            aib_base_ht = ht_sum + ttc_a
            aib_val = round_std(aib_base_ht * (taux_aib / 100.0)) if taux_aib > 0 else 0
            total_ttc = ht_sum + tva_sum + debours_sum + aib_val
            return ht_sum, tva_sum, debours_sum, aib_val, total_ttc

        factures_to_create: list[tuple[str, str, list[dict[str, Any]]]] = []
        payload_recap_to_save: dict[str, Any] | None = None

        if auto_recap1:
            # Mode officiel recap1.xlsx : repartition automatique exacte AGL / COSCO / Surestaries
            computed = compute_recap1_from_manual_lines(parsed_lignes, is_cosco=split_cosco)
            payload_recap_to_save = computed["payload_recap"]
            if split_cosco:
                if computed["ord_agl_lines"]:
                    factures_to_create.append(("AGL", f"{numero_bl}-AGL", computed["ord_agl_lines"]))
                if computed["ord_cosco_lines"]:
                    factures_to_create.append(("COSCO", f"{numero_bl}-COSCO", computed["ord_cosco_lines"]))
                if computed["sur_agl_lines"]:
                    factures_to_create.append(("AGL", f"{numero_bl}-SUR-AGL", computed["sur_agl_lines"]))
                if computed["sur_cosco_lines"]:
                    factures_to_create.append(("COSCO", f"{numero_bl}-SUR-COSCO", computed["sur_cosco_lines"]))
            else:
                if computed["ord_agl_lines"]:
                    factures_to_create.append((entity, numero_bl, computed["ord_agl_lines"]))
                if computed["sur_agl_lines"]:
                    factures_to_create.append((entity, f"{numero_bl}-SUR-AGL", computed["sur_agl_lines"]))
                # Part Armateur (O6 / S13) conservee dans payload_recap pour le Recap Excel, non creee en brouillon IFU AGL
        else:
            # Mode direct (compatibilite API / lignes pre-scindees)
            computed_recap = compute_recap1_from_manual_lines(parsed_lignes, is_cosco=split_cosco)
            payload_recap_to_save = computed_recap["payload_recap"]

            ord_lines = [ln for ln in parsed_lignes if not engine_is_surestarie(ln["code"], ln["designation"])]
            sur_lines = [ln for ln in parsed_lignes if engine_is_surestarie(ln["code"], ln["designation"])]

            if not sur_lines and categorie == "SURESTARIES":
                sur_lines = ord_lines
                ord_lines = []

            lots: list[tuple[bool, list[dict[str, Any]]]] = []
            if ord_lines:
                lots.append((False, ord_lines))
            if sur_lines:
                lots.append((True, sur_lines))

            for is_sur_lot, lot_lines in lots:
                if split_cosco:
                    agl_lines = [ln for ln in lot_lines if ln["part"] == "AGL"]
                    cosco_lines = [ln for ln in lot_lines if ln["part"] == "COSCO"]
                    if len(lots) == 1 and (not agl_lines or not cosco_lines):
                        return JsonResponse(
                            {"success": False, "error": "En mode scission COSCO, renseignez au moins une ligne AGL et une ligne COSCO."},
                            status=400,
                        )
                    if agl_lines:
                        ref_agl = f"{numero_bl}-SUR-AGL" if is_sur_lot else f"{numero_bl}-AGL"
                        factures_to_create.append(("AGL", ref_agl, agl_lines))
                    if cosco_lines:
                        ref_cosco = f"{numero_bl}-SUR-COSCO" if is_sur_lot else f"{numero_bl}-COSCO"
                        factures_to_create.append(("COSCO", ref_cosco, cosco_lines))
                else:
                    ref_unique = f"{numero_bl}-SUR" if is_sur_lot else numero_bl
                    factures_to_create.append((entity, ref_unique, lot_lines))

        if not factures_to_create:
            return JsonResponse({"success": False, "error": "Aucune facture exploitable n'a pu être générée."}, status=400)

        force_overwrite = bool(body.get("force_overwrite", False))

        # Detection prealable des doublons pour informer l'utilisateur et demander confirmation
        existing_conflicts: list[dict[str, Any]] = []
        for ent, ref_dossier, _lines in factures_to_create:
            ex = Facture.objects.filter(
                entity=ent,
                reference_dossier=ref_dossier,
                type_facture=type_facture,
            ).first()
            if ex:
                is_mutable = ex.statut in (Facture.STATUT_BROUILLON, Facture.STATUT_REJETE)
                existing_conflicts.append({
                    "ref": ex.reference_dossier,
                    "entity": ex.entity,
                    "statut": ex.statut,
                    "ttc": ex.montant_ttc,
                    "action": "replace" if is_mutable else "new_version",
                })

        if existing_conflicts and not force_overwrite:
            return JsonResponse(
                {
                    "success": False,
                    "requires_confirmation": True,
                    "error": f"Une facture existe déjà en base pour la référence {numero_bl}. Confirmez pour enregistrer quand même.",
                    "existing": existing_conflicts,
                },
                status=409,
            )

        created_items: list[dict[str, Any]] = []
        try:
            with transaction.atomic():
                client_obj = None
                if client_ifu:
                    client_obj, _ = Client.objects.get_or_create(
                        ifu=client_ifu,
                        defaults={
                            "nom": client_nom,
                            "adresse": client_adresse,
                            "contact": client_contact or None,
                        },
                    )

                for ent, ref_dossier, lines in factures_to_create:
                    ht, tva, debours, aib_val, total_ttc = build_totals(lines)
                    existing_fac = Facture.objects.select_for_update().filter(
                        entity=ent,
                        reference_dossier=ref_dossier,
                        type_facture=type_facture,
                    ).first()

                    target_ref = ref_dossier
                    if existing_fac and existing_fac.statut in (Facture.STATUT_BROUILLON, Facture.STATUT_REJETE):
                        # Remplacement propre du brouillon/rejet apres confirmation utilisateur
                        existing_fac.statut = Facture.STATUT_BROUILLON
                        existing_fac.motif_rejet = None
                        existing_fac.client = client_obj
                        existing_fac.client_nom = client_nom
                        existing_fac.client_ifu = client_ifu or None
                        existing_fac.client_adresse = client_adresse
                        existing_fac.client_contact = client_contact or None
                        existing_fac.nom_navire = nom_navire or None
                        existing_fac.numero_voyage = numero_voyage or None
                        existing_fac.date_arrivee = date_arrivee or None
                        existing_fac.numero_bl = numero_bl
                        existing_fac.code_mecef_origine = code_mecef_origine or None
                        existing_fac.montant_ht = ht
                        existing_fac.montant_tva = tva
                        existing_fac.montant_debours = debours
                        existing_fac.montant_aib = aib_val
                        existing_fac.montant_ttc = total_ttc
                        existing_fac.taux_aib = taux_aib
                        existing_fac.mode_paiement = mode_paiement
                        existing_fac.fichier_source = "SAISIE_MANUELLE"
                        existing_fac.payload_recap = payload_recap_to_save
                        existing_fac.save()
                        existing_fac.lignes.all().delete()
                        fac = existing_fac
                    else:
                        if existing_fac:
                            # Facture deja certifiee DGI : ne jamais l'ecraser, creer une version -V2 / -V3...
                            v_idx = 2
                            while Facture.objects.filter(
                                entity=ent,
                                reference_dossier=f"{ref_dossier}-V{v_idx}",
                                type_facture=type_facture,
                            ).exists():
                                v_idx += 1
                            target_ref = f"{ref_dossier}-V{v_idx}"

                        fac = Facture.objects.create(
                            reference_dossier=target_ref,
                            entity=ent,
                            type_facture=type_facture,
                            statut=Facture.STATUT_BROUILLON,
                            client=client_obj,
                            client_nom=client_nom,
                            client_ifu=client_ifu or None,
                            client_adresse=client_adresse,
                            client_contact=client_contact or None,
                            nom_navire=nom_navire or None,
                            numero_voyage=numero_voyage or None,
                            date_arrivee=date_arrivee or None,
                            numero_bl=numero_bl,
                            code_mecef_origine=code_mecef_origine or None,
                            montant_ht=ht,
                            montant_tva=tva,
                            montant_debours=debours,
                            montant_aib=aib_val,
                            montant_ttc=total_ttc,
                            taux_aib=taux_aib,
                            mode_paiement=mode_paiement,
                            fichier_source="SAISIE_MANUELLE",
                            payload_recap=payload_recap_to_save,
                            cree_par=request.user,
                        )
                    for idx_l, ln in enumerate(lines, start=1):
                        qty = Decimal(str(ln.get("quantite") or "1"))
                        line_ttc = int(ln["montant_ttc"])
                        unit_price = round_std(line_ttc / float(qty)) if qty != Decimal("1") else line_ttc
                        LigneFacture.objects.create(
                            facture=fac,
                            numero_ligne=idx_l,
                            code=ln["code"],
                            designation=ln["designation"],
                            groupe_taxe=ln["groupe_taxe"],
                            prix_unitaire_ttc=unit_price,
                            quantite=qty,
                            total_ligne_ttc=line_ttc,
                        )
                    created_items.append({"id": fac.id, "entity": fac.entity, "ref": fac.reference_dossier, "ttc": fac.montant_ttc})

                AuditLog.objects.create(
                    utilisateur=request.user,
                    action="MANUAL_CREATE",
                    dossier_ref=numero_bl[:128],
                    ip_address=request.META.get("REMOTE_ADDR"),
                    statut_http=200,
                    message=f"Saisie manuelle du dossier {numero_bl} ({len(created_items)} facture(s) créée(s) pour {client_nom}).",
                )
        except IntegrityError:
            return JsonResponse(
                {"success": False, "error": f"Une facture existe déjà en base pour la référence {numero_bl} ({categorie})."},
                status=409,
            )

        cache.delete("web_ui:top_amounts_by_code:v4")
        return JsonResponse({"success": True, "created": created_items})

    clients_recents = list(Client.objects.order_by("-updated_at").values("nom", "ifu", "adresse", "contact")[:50])
    top_amounts_map = get_top_amounts_by_code()

    # Presets 100% alignes sur les cellules jaunes de recap1.xlsx (montants a 0 par defaut)
    presets = {
        "ORDINAIRE_SIMPLE": [
            {"code": "REC-ISPS", "designation": "Redevance ISPS", "groupe_taxe": "F", "montant_ttc": 0, "part": "AGL"},
            {"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "ADMIN-DOCS", "designation": "Administrative Docs Fees", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "REC-STAM", "designation": "Timbre Fiscal", "groupe_taxe": "F", "montant_ttc": 0, "part": "AGL"},
            {"code": "COMM", "designation": "Commission", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "COMM-FISC", "designation": "Commission/Timbre Fiscal", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "CGUP", "designation": "Frais Sydonia / GUP", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
        ],
        "ORDINAIRE_COSCO": [
            {"code": "REC-ISPS", "designation": "Redevance ISPS", "groupe_taxe": "F", "montant_ttc": 0, "part": "AGL"},
            {"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "ADMIN-DOCS", "designation": "Administrative Docs Fees", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "REC-STAM", "designation": "Timbre Fiscal", "groupe_taxe": "F", "montant_ttc": 0, "part": "AGL"},
            {"code": "COMM", "designation": "Commission", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "COMM-FISC", "designation": "Commission/Timbre Fiscal", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "CGUP", "designation": "Frais Sydonia / GUP", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "REC-LET", "designation": "Lettre de garantie", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
        ],
        "SURESTARIES_SIMPLE": [
            {"code": "SUR-DEB", "designation": "Total Débours", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
            {"code": "SUR-COM", "designation": "Total Prestations", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
        ],
        "SURESTARIES_COSCO": [
            {"code": "SUR-COS", "designation": "Total Débours", "groupe_taxe": "B", "montant_ttc": 0, "part": "COSCO"},
            {"code": "SUR-AGL", "designation": "Total Prestations", "groupe_taxe": "B", "montant_ttc": 0, "part": "AGL"},
        ],
        "CATALOGUE": [
            {"code": "REC-ISPS", "designation": "Redevance ISPS", "groupe_taxe": "F", "montant_ttc": 0},
            {"code": "REC-ECH", "designation": "Echange Connaissement", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "ADMIN-DOCS", "designation": "Administrative Docs Fees", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "REC-STAM", "designation": "Timbre Fiscal", "groupe_taxe": "F", "montant_ttc": 0},
            {"code": "COMM", "designation": "Commission", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "COMM-FISC", "designation": "Commission/Timbre Fiscal", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "CGUP", "designation": "Frais Sydonia / GUP", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "REC-LET", "designation": "Lettre de garantie", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "REC-REC", "designation": "Rectification de Manifeste", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "CNCB", "designation": "Redevance CNCB", "groupe_taxe": "F", "montant_ttc": 0},
            {"code": "DTMFL", "designation": "Redevance DTMFL", "groupe_taxe": "F", "montant_ttc": 0},
            {"code": "SUR-DEB", "designation": "Total Débours", "groupe_taxe": "B", "montant_ttc": 0},
            {"code": "SUR-COM", "designation": "Total Prestations", "groupe_taxe": "B", "montant_ttc": 0},
        ],
    }

    return render(
        request,
        "web_ui/factures/nouvelle.html",
        {
            "active_menu": "factures",
            "active_submenu": "nouvelle",
            "presets_data": presets,
            "clients_data": clients_recents,
            "top_amounts_data": top_amounts_map,
            "presets_json": json.dumps(presets),
            "clients_json": json.dumps(clients_recents),
            "top_amounts_json": json.dumps(top_amounts_map),
        },
    )

