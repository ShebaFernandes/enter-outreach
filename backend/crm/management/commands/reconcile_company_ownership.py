"""Dry-run by default. Production writes require a separately approved exact hash."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from crm.company_reconciliation import prepare, apply, rollback


class Command(BaseCommand):
    help='Plan an explicit, non-destructive company handover; never discovers or sends.'
    def add_arguments(self,parser):
        parser.add_argument('--manifest')
        parser.add_argument('--apply-plan',help='Explicitly approved plan SHA256; omitted means read-only dry run')
        parser.add_argument('--rollback-receipt')
        parser.add_argument('--actor',type=int)
        parser.add_argument('--apply-rollback',help='Explicitly approved rollback SHA256')
    def handle(self,*args,**options):
        try:
            if options['rollback_receipt']:
                if not options['actor'] or options['manifest'] or options['apply_plan']:raise CommandError('Rollback requires --actor and no manifest/apply-plan.')
                result=rollback(options['rollback_receipt'],options['actor'],options['apply_rollback'])
            else:
                if not options['manifest'] or options['apply_rollback']:raise CommandError('Provide an explicit manifest; no records are selected automatically.')
                spec=json.loads(Path(options['manifest']).read_text())
                result=apply(spec,options['apply_plan']) if options['apply_plan'] else prepare(spec)
            self.stdout.write(json.dumps(result,indent=2,sort_keys=True))
        except CommandError:raise
        except Exception as exc:
            raise CommandError(str(exc)) from exc
