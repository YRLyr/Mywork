import re
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from station import db


class Command(BaseCommand):
    help = 'Reset only an explicitly confirmed experiment 4 test database to the sample data.'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-database', required=True)

    def handle(self, *args, **options):
        name = db.db_config()['database']
        if not re.fullmatch(r'courier_exp4_[A-Za-z0-9_]+', name) or options['confirm_database'] != name:
            raise CommandError('This command only resets a matching courier_exp4_ test database.')
        with db.connection(include_database=False) as conn, conn.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS `{name}`')
        call_command('init_db')
        self.stdout.write(self.style.SUCCESS('Test database restored to the bundled sample data.'))
