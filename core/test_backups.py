"""Phase 14: backup services, schedule timezone, retention, upload
failure behaviour, integrity verification, status reporting and the
protected health endpoint."""
import gzip
import json
import shutil
import tarfile
import tempfile
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .backups import (
    BackupError,
    apply_retention,
    load_config,
    next_run_after,
    run_backup,
    scrub_error,
    sha256_of,
    upload_host_label,
    verify_record,
)
from .models import BackupRecord

UserModel = get_user_model()

STAGING_DIR = Path(tempfile.mkdtemp(prefix="codeaxis-p14-backups-"))


def tearDownModule():
    shutil.rmtree(STAGING_DIR, ignore_errors=True)
    shutil.rmtree(MEDIA_ROOT, ignore_errors=True)



MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="codeaxis-p14-backup-media-"))
TOKEN = "tok-never-print-this-value"

BASE_BACKUP_SETTINGS = {
    "BACKUP_STAGING_DIR": STAGING_DIR,
    "BACKUP_UPLOAD_URL": "",
    "BACKUP_UPLOAD_TOKEN": TOKEN,
    "BACKUP_DELETE_AFTER_UPLOAD": True,
    "BACKUP_DB_RETENTION_DAYS": 14,
    "BACKUP_MEDIA_RETENTION_DAYS": 30,
    "BACKUP_ENABLED": True,
}


def fake_dump(path: Path) -> None:
    with gzip.open(path, "wb") as handle:
        handle.write(b"-- fake postgres dump --\nCREATE TABLE t (id int);\n")


def failing_dump(path: Path) -> None:
    raise BackupError("pg_dump exploded (password=hunter2, token=abc123)")


class ScheduleTests(SimpleTestCase):
    """The schedule must fire at 02:00 Asia/Kolkata even on a UTC host
    (equivalent to 20:30 UTC of the previous day)."""

    IST = "Asia/Kolkata"
    UTC = ZoneInfo("UTC")

    def test_defaults_are_0200_asia_kolkata(self):
        config = load_config()
        self.assertEqual(config.schedule_time, "02:00")
        self.assertEqual(config.timezone_name, "Asia/Kolkata")

    def test_next_run_is_0200_ist_equals_2030_utc_previous_day(self):
        after = datetime(2026, 10, 16, 10, 0, tzinfo=self.UTC)  # 15:30 IST
        nxt = next_run_after(after, self.IST, "02:00")
        self.assertEqual(nxt.isoformat(), "2026-10-17T02:00:00+05:30")
        utc = nxt.astimezone(self.UTC)
        self.assertEqual((utc.month, utc.day, utc.hour, utc.minute), (10, 16, 20, 30))

    def test_next_run_just_before_schedule_is_todays_slot(self):
        after = datetime(2026, 10, 16, 20, 29, 59, tzinfo=self.UTC)  # 01:59:59 IST
        nxt = next_run_after(after, self.IST, "02:00")
        self.assertEqual(nxt.isoformat(), "2026-10-17T02:00:00+05:30")
        self.assertEqual(nxt.astimezone(self.UTC).isoformat(), "2026-10-16T20:30:00+00:00")

    def test_exact_schedule_time_rolls_to_next_day(self):
        after = datetime(2026, 10, 17, 2, 0, 0, tzinfo=ZoneInfo(self.IST))
        nxt = next_run_after(after, self.IST, "02:00")
        self.assertEqual(nxt.isoformat(), "2026-10-18T02:00:00+05:30")

    def test_utc_midday_resolves_to_next_local_morning(self):
        after = datetime(2026, 12, 31, 12, 0, tzinfo=self.UTC)  # 17:30 IST NYE
        nxt = next_run_after(after, self.IST, "02:00")
        self.assertEqual(nxt.isoformat(), "2027-01-01T02:00:00+05:30")


class ScrubAndLabelTests(SimpleTestCase):
    def test_scrub_error_redacts_token_password_and_url_credentials(self):
        text = (
            f"failed token={TOKEN} password=secret1 "
            "connect https://user:pass@backup.example.com/x "
            "authorization: Bearer abc.def"
        )
        cleaned = scrub_error(text, token=TOKEN)
        self.assertNotIn(TOKEN, cleaned)
        self.assertNotIn("pass@", cleaned)
        self.assertNotIn("secret1", cleaned)
        self.assertNotIn("Bearer abc.def", cleaned)

    def test_upload_host_label_strips_credentials_and_query(self):
        label = upload_host_label("https://user:pass@host.example:9000/path?sig=abc")
        self.assertEqual(label, "https://host.example:9000/path")
        self.assertEqual(upload_host_label(""), "local")


@override_settings(**BASE_BACKUP_SETTINGS)
class DatabaseBackupTests(TestCase):
    def _run(self, dumper=fake_dump, uploader=None):
        return run_backup("database", dumper=dumper, uploader=uploader)

    def test_successful_backup_creates_record_and_artifact(self):
        record = self._run()
        self.assertEqual(record.status, BackupRecord.Status.SUCCESS)
        self.assertEqual(record.destination, "local")
        path = STAGING_DIR / record.filename
        self.assertTrue(path.is_file())
        self.assertEqual(record.size_bytes, path.stat().st_size)
        self.assertEqual(record.sha256, sha256_of(path))
        with gzip.open(path, "rb") as handle:
            self.assertIn(b"CREATE TABLE", handle.read())
        problems = verify_record(record)
        self.assertEqual(problems, [])

    def test_dumper_failure_records_scrubbed_error(self):
        with self.assertRaises(BackupError):
            self._run(dumper=failing_dump)
        record = BackupRecord.objects.get(kind="database")
        self.assertEqual(record.status, BackupRecord.Status.FAILED)
        self.assertNotIn("hunter2", record.error)
        self.assertNotIn("abc123", record.error)
        self.assertNotIn(TOKEN, record.error)
        self.assertIn("pg_dump exploded", record.error)

    @override_settings(
        **{**BASE_BACKUP_SETTINGS, "BACKUP_UPLOAD_URL": "https://backups.example.com/db/"}
    )
    def test_upload_success_removes_staged_file_and_records_host(self):
        def uploader(path, config):
            self.assertTrue(path.is_file())
            self.assertEqual(config.upload_token, TOKEN)

        record = self._run(uploader=uploader)
        self.assertEqual(record.status, BackupRecord.Status.SUCCESS)
        self.assertEqual(record.destination, "https://backups.example.com/db/")
        self.assertFalse((STAGING_DIR / record.filename).exists())
        self.assertNotIn(TOKEN, record.destination)

    @override_settings(
        **{
            **BASE_BACKUP_SETTINGS,
            "BACKUP_UPLOAD_URL": "https://backups.example.com/db/?sig=query",
        }
    )
    def test_upload_failure_preserves_staged_file_and_records_error(self):
        def uploader(path, config):
            raise BackupError(f"HTTP 503 from receiver token={config.upload_token}")

        with self.assertRaises(BackupError):
            self._run(uploader=uploader)
        record = BackupRecord.objects.get(kind="database")
        self.assertEqual(record.status, BackupRecord.Status.FAILED)
        self.assertIn("staged file preserved", record.error)
        self.assertNotIn(TOKEN, record.error)
        self.assertTrue((STAGING_DIR / record.filename).is_file())
        self.assertEqual(record.destination, "https://backups.example.com/db/")

    @override_settings(
        **{
            **BASE_BACKUP_SETTINGS,
            "BACKUP_UPLOAD_URL": "https://backups.example.com/db/",
            "BACKUP_DELETE_AFTER_UPLOAD": False,
        }
    )
    def test_keep_local_copy_option_preserves_successful_upload_copy(self):
        record = self._run(uploader=lambda path, config: None)
        self.assertEqual(record.status, BackupRecord.Status.SUCCESS)
        self.assertTrue((STAGING_DIR / record.filename).is_file())


@override_settings(**{**BASE_BACKUP_SETTINGS, "MEDIA_ROOT": MEDIA_ROOT})
class MediaBackupTests(TestCase):
    def setUp(self):
        (MEDIA_ROOT / "submissions").mkdir(exist_ok=True)
        (MEDIA_ROOT / "submissions" / "doc.txt").write_text("private file")

    def test_media_archive_contains_media_tree_and_verifies(self):
        record = run_backup("media")
        self.assertEqual(record.status, BackupRecord.Status.SUCCESS)
        path = STAGING_DIR / record.filename
        with tarfile.open(path, "r:gz") as tar:
            names = tar.getnames()
        self.assertIn("media/submissions/doc.txt", names)
        self.assertEqual(verify_record(record), [])

    def test_missing_media_root_fails_cleanly(self):
        with override_settings(MEDIA_ROOT=Path("/nonexistent/media-root-xyz")):
            with self.assertRaises(BackupError):
                run_backup("media")
        record = BackupRecord.objects.get(kind="media")
        self.assertEqual(record.status, BackupRecord.Status.FAILED)


@override_settings(**BASE_BACKUP_SETTINGS)
class RetentionTests(TestCase):
    def _record_with_file(self, filename, age_days):
        path = STAGING_DIR / filename
        path.write_bytes(b"data")
        record = BackupRecord.objects.create(
            kind="database",
            status=BackupRecord.Status.SUCCESS,
            filename=filename,
            size_bytes=path.stat().st_size,
            sha256="",
            destination="local",
            started_at=timezone.now(),
            finished_at=timezone.now(),
        )
        BackupRecord.objects.filter(pk=record.pk).update(
            created_at=timezone.now() - timedelta(days=age_days)
        )
        return record, path

    def test_retention_removes_old_files_but_keeps_records(self):
        old_record, old_path = self._record_with_file("old.sql.gz", age_days=20)
        new_record, new_path = self._record_with_file("new.sql.gz", age_days=1)
        removed = apply_retention("database", load_config())
        self.assertIn(old_path, removed)
        self.assertFalse(old_path.exists())
        self.assertTrue(new_path.exists())
        self.assertTrue(BackupRecord.objects.filter(pk=old_record.pk).exists())
        self.assertEqual(
            BackupRecord.objects.filter(pk=new_record.pk).count(), 1
        )


@override_settings(**BASE_BACKUP_SETTINGS)
class BackupVerificationCommandTests(TestCase):
    def _good_record(self):
        return run_backup("database", dumper=fake_dump)

    def test_verify_ok_record_passes(self):
        record = self._good_record()
        out = StringIO()
        call_command("verify_backup", record=record.pk, stdout=out)
        self.assertIn("Backup OK", out.getvalue())

    def test_corrupted_archive_fails_verification(self):
        record = self._good_record()
        path = STAGING_DIR / record.filename
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0xFF  # same size, broken gzip CRC
        path.write_bytes(bytes(data))
        with self.assertRaises(CommandError):
            call_command("verify_backup", record=record.pk, stdout=StringIO(),
                         stderr=StringIO())

    def test_hash_mismatch_fails_verification(self):
        record = self._good_record()
        BackupRecord.objects.filter(pk=record.pk).update(sha256="0" * 64)
        with self.assertRaises(CommandError):
            call_command("verify_backup", record=record.pk, stdout=StringIO(),
                         stderr=StringIO())

    def test_verify_file_mode_checks_archive_only(self):
        record = self._good_record()
        path = STAGING_DIR / record.filename
        out = StringIO()
        call_command(
            "verify_backup", file=str(path), kind="database", stdout=out
        )
        self.assertIn("Backup OK", out.getvalue())

    def test_unknown_record_fails(self):
        with self.assertRaises(CommandError):
            call_command("verify_backup", record=999999, stdout=StringIO())

    def test_requires_record_or_file(self):
        with self.assertRaises(CommandError):
            call_command("verify_backup", stdout=StringIO())


@override_settings(**{**BASE_BACKUP_SETTINGS, "BACKUP_UPLOAD_URL": "https://b.example/u"})
class StatusReportingTests(TestCase):
    def _seed(self):
        now = timezone.now()
        BackupRecord.objects.create(
            kind="database",
            status=BackupRecord.Status.SUCCESS,
            filename="codeaxis-database-good.sql.gz",
            size_bytes=1234,
            sha256="a" * 64,
            destination="https://b.example/u",
            started_at=now,
            finished_at=now,
        )
        BackupRecord.objects.create(
            kind="database",
            status=BackupRecord.Status.FAILED,
            filename="codeaxis-database-bad.sql.gz",
            size_bytes=None,
            error="HTTP 500 token=abc",
            started_at=now,
            finished_at=now,
        )

    def test_status_command_reports_success_and_failure_without_secrets(self):
        self._seed()
        out = StringIO()
        call_command("backup_status", as_json=True, stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(
            payload["database"]["last_success"]["filename"],
            "codeaxis-database-good.sql.gz",
        )
        self.assertEqual(
            payload["database"]["last_success"]["size_bytes"], 1234
        )
        self.assertEqual(
            payload["database"]["last_failed"]["filename"],
            "codeaxis-database-bad.sql.gz",
        )
        self.assertIsNone(payload["media"]["last_success"])
        self.assertNotIn(TOKEN, out.getvalue())
        self.assertNotIn("b.example", out.getvalue())

    def test_status_endpoint_super_admin_only_and_secret_free(self):
        self._seed()
        url = reverse("core:backup_status")
        # Anonymous -> login redirect.
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")
        # Administrator -> 403.
        admin = UserModel.objects.create_user(
            username="bkstatusadm",
            email="bkstatusadm@example.com",
            password="S3cure!TestPassw0rd",
            role=UserModel.Role.ADMINISTRATOR,
        )
        self.client.force_login(admin)
        self.assertEqual(self.client.get(url).status_code, 403)
        # Super administrator -> 200 JSON.
        superuser = UserModel.objects.create_user(
            username="bkstatusroot",
            email="bkstatusroot@example.com",
            password="S3cure!TestPassw0rd",
            role=UserModel.Role.SUPER_ADMINISTRATOR,
        )
        self.client.force_login(superuser)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(
            payload["database"]["last_success"]["filename"],
            "codeaxis-database-good.sql.gz",
        )
        body = response.content.decode()
        self.assertNotIn(TOKEN, body)
        self.assertNotIn("b.example", body)


@override_settings(**BASE_BACKUP_SETTINGS)
class SchedulerCommandTests(TestCase):
    def test_dry_run_prints_next_run_in_backup_and_utc_time(self):
        out = StringIO()
        call_command("run_backup_scheduler", dry_run=True, stdout=out)
        text = out.getvalue()
        self.assertIn("Next backup run:", text)
        self.assertIn("+05:30", text)
        self.assertIn("T20:30:00+00:00", text)
        self.assertIn("02:00", text)
        self.assertIn("Asia/Kolkata", text)

    @mock.patch(
        "core.management.commands.run_backup_scheduler.run_backup",
        side_effect=lambda kind: BackupRecord.objects.create(
            kind=kind,
            status=BackupRecord.Status.SUCCESS,
            filename=f"codeaxis-{kind}-x.sql.gz",
            size_bytes=1,
            sha256="",
            destination="local",
            started_at=timezone.now(),
            finished_at=timezone.now(),
        ),
    )
    def test_once_runs_both_backups(self, mocked_run):
        call_command("run_backup_scheduler", once=True, stdout=StringIO())
        self.assertEqual(
            [call.args[0] for call in mocked_run.call_args_list],
            ["database", "media"],
        )

    @mock.patch(
        "core.management.commands.run_backup_scheduler.run_backup",
        side_effect=BackupError("upload failed"),
    )
    def test_once_raises_when_a_backup_fails(self, mocked_run):
        with self.assertRaises(CommandError):
            call_command("run_backup_scheduler", once=True, stdout=StringIO(),
                         stderr=StringIO())

    def test_scheduler_refuses_to_loop_when_disabled(self):
        with override_settings(BACKUP_ENABLED=False):
            with self.assertRaises(CommandError):
                call_command("run_backup_scheduler", stdout=StringIO())
