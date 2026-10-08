from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from station.db import apply_sql_file


class Command(BaseCommand):
    help = "Execute the three course-design SQL scripts against local MySQL."

    def handle(self, *args, **options):
        sql_dir = Path(settings.BASE_DIR) / "sql"
        scripts = [
            sql_dir / "01_schema.sql",
            sql_dir / "02_programmability.sql",
            sql_dir / "03_seed_and_verification.sql",
        ]
        for script in scripts:
            if not script.exists():
                self.stderr.write(self.style.ERROR(f"缺少脚本：{script}"))
                continue
            count = apply_sql_file(script)
            self.stdout.write(self.style.SUCCESS(f"{script.name} 已执行 {count} 条语句"))
