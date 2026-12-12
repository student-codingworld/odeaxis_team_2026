"""Create Django groups for the Ambassador and Ambassador Manager roles."""
from django.db import migrations

ROLE_GROUPS = [
    ("AMBASSADOR", "Ambassador"),
    ("AMBASSADOR_MANAGER", "Ambassador Manager"),
]


def create_role_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name, _display in ROLE_GROUPS:
        Group.objects.get_or_create(name=name)


def remove_role_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name__in=[name for name, _ in ROLE_GROUPS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_user_is_email_verified_teamemailotp"),
        ("auth", "0010_alter_group_name_max_length"),
    ]

    operations = [
        migrations.RunPython(create_role_groups, remove_role_groups),
    ]
