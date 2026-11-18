"""Commande de gestion Django pour la sauvegarde quotidienne de la base de données (Section 3.3)."""
import gzip
import os
import shutil
import subprocess
from datetime import datetime
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection
from apps.core.models import AuditLog


class Command(BaseCommand):
    help = "Effectue un dump horodaté et compressé de la base de données PostgreSQL ou SQLite (Section 3.3 DSI)."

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
        db_vendor = connection.vendor

        if db_vendor == "postgresql":
            db_conn = settings.DATABASES["default"]
            db_name = db_conn.get("NAME")
            db_user = db_conn.get("USER", "postgres")
            db_host = db_conn.get("HOST", "localhost")
            db_port = str(db_conn.get("PORT", "5432"))
            db_password = db_conn.get("PASSWORD", "")

            backup_file = os.path.join(output_dir, f"backup_facturation_agl_{now_str}.sql.gz")
            env = os.environ.copy()
            if db_password:
                env["PGPASSWORD"] = db_password

            cmd = [
                "pg_dump",
                "-h", db_host,
                "-p", db_port,
                "-U", db_user,
                "-d", db_name,
                "--no-owner",
                "--clean",
                "--if-exists",
            ]

            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
                with gzip.open(backup_file, "wb") as f_out:
                    shutil.copyfileobj(proc.stdout, f_out)
                proc.wait()
                if proc.returncode != 0:
                    err = proc.stderr.read().decode("utf-8", errors="ignore")
                    self.stderr.write(self.style.ERROR(f"Échec de pg_dump : {err}"))
                    return
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"Erreur lors de l'exécution de pg_dump : {e}"))
                return

        else:
            # Fallback SQLite
            db_path = settings.DATABASES["default"].get("NAME") or getattr(
                settings, "DB_PATH", str(settings.BASE_DIR / "db.sqlite3")
            )
            if not os.path.exists(str(db_path)):
                self.stderr.write(self.style.ERROR(f"Base de données SQLite introuvable : {db_path}"))
                return

            backup_file = os.path.join(output_dir, f"backup_facturation_agl_{now_str}.sqlite3.gz")
            with open(str(db_path), "rb") as f_in:
                with gzip.open(backup_file, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)

        file_size = os.path.getsize(backup_file)
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde réussie [{db_vendor}] : {backup_file} ({file_size} octets)"))

        AuditLog.objects.create(
            action="CONFIG_UPDATE",
            dossier_ref=f"BACKUP_{now_str}",
            statut_http=200,
            message=f"Dump de sauvegarde [{db_vendor}] exécuté ({backup_file}, {file_size} octets)",
        )
