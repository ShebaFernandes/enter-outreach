from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('crm', '0013_emailtemplate_is_archived')]
    operations = [
        migrations.AddField(model_name='company', name='canonical_company', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='identity_aliases', to='crm.company')),
        migrations.AddConstraint(model_name='company', constraint=models.CheckConstraint(condition=~models.Q(id=models.F('canonical_company')), name='company_not_own_alias')),
    ]
