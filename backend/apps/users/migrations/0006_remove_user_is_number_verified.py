from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0005_user_auth_provider_alter_user_role'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='user',
            name='is_number_verified',
        ),
    ]

