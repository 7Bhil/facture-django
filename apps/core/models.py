"""
Modèle Utilisateur personnalisé et traçabilité de sécurité.
Conforme aux spécifications techniques DSI AGL Bénin v2.0 (Sections 2.2.1, 2.3.3 et 2.7).
"""
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UtilisateurManager(BaseUserManager):
    """Manager utilisant l'email professionnel comme identifiant unique."""

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        if not email:
            raise ValueError("L'adresse email professionnelle est obligatoire.")
        email = self.normalize_email(email)
        user = self.model(email=email, username=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Utilisateur.ROLE_ADMIN)
        return self.create_user(email, password, **extra_fields)


class Utilisateur(AbstractUser):
    """Utilisateur applicatif rattaché à l'un des deux rôles : Facturier ou Admin."""

    ROLE_FACTURIER = "FACTURIER"
    ROLE_ADMIN = "ADMIN"

    ROLE_CHOICES = [
        (ROLE_FACTURIER, "Facturier"),
        (ROLE_ADMIN, "Administrateur"),
    ]

    username = models.CharField(max_length=150, unique=True, blank=True, null=True)
    email = models.EmailField("Adresse email professionnelle", unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_FACTURIER)
    matricule = models.CharField(max_length=32, blank=True, null=True)
    telephone = models.CharField(max_length=32, blank=True, null=True)
    service = models.CharField(max_length=64, default="Facturation Maritime")

    objects = UtilisateurManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        db_table = "utilisateurs"
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"

    def __str__(self) -> str:
        return f"{self.get_full_name() or self.email} ({self.get_role_display()})"

    @property
    def is_facturier(self) -> bool:
        return self.role == self.ROLE_FACTURIER

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.is_superuser


class SystemPreference(models.Model):
    """
    Paramètres configurables en base par l'administrateur (Section 2.2.6).
    Permet de mettre à jour le Bearer Token et l'URL DGI sans redémarrer le serveur.
    """

    api_mecef_url = models.URLField("URL API e-MECeF", default="https://sygmef.impots.bj/api/invoice")
    bearer_token = models.TextField("Bearer Token DGI e-MECeF", blank=True, default="")
    token_expiration_date = models.DateField("Date d'expiration du token", blank=True, null=True)
    ifu_emetteur = models.CharField("IFU AGL Bénin", max_length=13, default="0202430066359")
    nom_emetteur = models.CharField("Raison Sociale Émetteur", max_length=255, default="AFRICA GLOBAL LOGISTICS BÉNIN")
    adresse_emetteur = models.TextField("Adresse Émetteur", default="Zone Portuaire, Boulevard de la Marina, Cotonou")
    contact_emetteur = models.CharField("Contact Émetteur", max_length=128, default="+229 21 31 22 94")

    # Paramètres de notification SMTP
    smtp_host = models.CharField("Hôte SMTP", max_length=128, blank=True, default="")
    smtp_port = models.IntegerField("Port SMTP", default=587)
    smtp_user = models.CharField("Utilisateur SMTP", max_length=128, blank=True, default="")
    smtp_password = models.CharField("Mot de passe SMTP", max_length=128, blank=True, default="")
    notification_email = models.EmailField("Email alertes DSI", blank=True, default="dsi.benin@aglgroup.com")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "system_preferences"
        verbose_name = "Préférences Système"
        verbose_name_plural = "Préférences Système"

    @classmethod
    def get_solo(cls) -> "SystemPreference":
        obj, _ = cls.objects.get_or_create(id=1)
        return obj


class UnlockAttempt(models.Model):
    """Protection anti-bruteforce partagée inter-workers."""

    ip_address = models.GenericIPAddressField()
    count = models.IntegerField(default=1)
    first_attempt_at = models.DateTimeField(null=True, blank=True)
    attempted_at = models.DateTimeField(auto_now=True)
    success = models.BooleanField(default=False)

    class Meta:
        db_table = "unlock_attempts"
        ordering = ["-attempted_at"]


class AuditLog(models.Model):
    """Traçabilité exhaustive et immuable des flux et actions (Section 2.2.3 & 2.7)."""

    ACTION_CHOICES = [
        ("LOGIN", "Connexion utilisateur"),
        ("LOGOUT", "Déconnexion utilisateur"),
        ("IMPORT_EXCEL", "Import classeur RECAP"),
        ("SUBMIT_DGI", "Transmission e-MECeF"),
        ("DGI_SUCCESS", "Certification fiscale réussie"),
        ("DGI_REJECT", "Rejet ou anomalie e-MECeF"),
        ("CREATE_AVOIR", "Création note d'avoir"),
        ("PURGE_DB", "Purge base de données"),
        ("CONFIG_UPDATE", "Mise à jour configuration"),
    ]

    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    dossier_ref = models.CharField(max_length=128, blank=True, null=True)
    statut_http = models.IntegerField(null=True, blank=True)
    message = models.TextField()
    payload_envoye = models.JSONField(null=True, blank=True)
    reponse_recue = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
