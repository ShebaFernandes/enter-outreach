"""Read-only verification restricted to the outreach database."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.db import connection
assert connection.settings_dict['NAME'] == 'enter_outreach'
assert connection.settings_dict['HOST'] == '127.0.0.1'
assert str(connection.settings_dict['PORT']) == '5434'
with connection.cursor() as cursor:
    cursor.execute('SELECT current_database(), current_user, version()')
    print(cursor.fetchone())
    cursor.execute('SELECT count(*) FROM information_schema.tables WHERE table_schema = %s', ['public'])
    print('Existing public tables:', cursor.fetchone()[0])
