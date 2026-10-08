from datetime import datetime
from pathlib import Path
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from station import db


class Command(BaseCommand):
    help = 'Apply the experiment 4 validation update while preserving existing business rows.'

    def handle(self, *args, **options):
        database = db.db_config()['database']
        before = db.fetch_one('SELECT (SELECT COUNT(*) FROM packages) AS packages, (SELECT COUNT(*) FROM pickup_record) AS pickups')
        backup = {'database': database, 'before': before}
        with db.connection() as conn, conn.cursor() as cur:
            for name in ['sp_register_inbound_package', 'sp_confirm_package_pickup']:
                cur.execute(f'SHOW CREATE PROCEDURE `{name}`')
                backup[name] = cur.fetchone()['Create Procedure']
            cur.execute('SHOW CREATE TABLE pickup_record')
            backup['pickup_record'] = cur.fetchone()['Create Table']
        backup_path = Path(settings.BASE_DIR) / 'logs' / f'exp4_schema_before_{datetime.now():%Y%m%d_%H%M%S}.json'
        backup_path.parent.mkdir(exist_ok=True)
        backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        script = (Path(settings.BASE_DIR) / 'sql' / '02_programmability.sql').read_text(encoding='utf-8-sig')
        selected = [statement for statement in db.split_sql_script(script) if any(statement.startswith(prefix) for prefix in (
            'DROP PROCEDURE IF EXISTS sp_register_inbound_package', 'CREATE PROCEDURE sp_register_inbound_package',
            'DROP PROCEDURE IF EXISTS sp_confirm_package_pickup', 'CREATE PROCEDURE sp_confirm_package_pickup',
        ))]
        if len(selected) != 4:
            raise CommandError('Expected exactly four procedure update statements; no changes applied.')
        with db.connection() as conn, conn.cursor() as cur:
            cur.execute("ALTER TABLE pickup_record DROP CHECK chk_pickup_record_verification, ADD CONSTRAINT chk_pickup_record_verification CHECK (verification_type IN ('PICKUP_CODE','SCAN_CODE','ID_CARD','PHONE'))")
            for statement in selected:
                cur.execute(statement)
        after = db.fetch_one('SELECT (SELECT COUNT(*) FROM packages) AS packages, (SELECT COUNT(*) FROM pickup_record) AS pickups')
        if before != after:
            raise CommandError('Business row counts changed unexpectedly; inspect database before proceeding.')
        self.stdout.write(self.style.SUCCESS(f'Updated {database}: PHONE constraint and two procedures; business row counts unchanged: {after}'))
        self.stdout.write(f'Schema backup: {backup_path.name}')
