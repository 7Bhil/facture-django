"""Commande de gestion Django pour la sauvegarde quotidienne de la base de données (Section 3.3)."""
import os
import shutil
import gzip
from datetime import datetime
from django.core.management.base import BaseCommand
from django.conf import settings
from apps.core.models import AuditLog


class Command(BaseCommand):
    help = "Effectue un dump horodaté et compressé de la base de données (Section 3.3 DSI)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output-dir",
            type=str,
            default=str(settings.BASE_DIR / "backups"),
            help="Répertoire de stockage des sauvegardes de la base.",
        )

    def handle(self, *args, **options):
        output_dir = options["output_dir"]
        os.makedirs(output_dir, exist_ok=True)

        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        db_path = getattr(settings, "DB_PATH", str(settings.BASE_DIR / "db.sqlite3"))

        if not os.path.exists(db_path):
            self.stderr.write(self.style.ERROR(f"Base de données introuvable : {db_path}"))
            return

        backup_file = os.path.join(output_dir, f"backup_facturation_agl_{now_str}.sqlite3.gz")
        
        with open(db_path, "rb") as f_in:
            with gzip.open(backup_file, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)

        file_size = os.path.getsize(backup_file)
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde réussie : {backup_file} ({file_size} octets)"))

        AuditLog.objects.create(
            action="CONFIG_UPDATE",
            dossier_ref=f"BACKUP_{now_str}",
            statut_http=200,
            message=f"Dump de sauvegarde de la base de données exécuté ({backup_file}, {file_size} octets)",
        )
