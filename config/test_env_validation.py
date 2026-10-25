"""Phase 14: production environment validation tests."""
from types import SimpleNamespace

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.env_validation import (
    assert_production_env,
    validate_production_env,
)

GOOD_SECRET = "v" * 50 + "-a-real-random-production-secret-value"


def valid_config(**overrides):
    config = {
        "SECRET_KEY": GOOD_SECRET,
        "DEBUG": False,
        "ALLOWED_HOSTS": ["codeaxis.example.com"],
        "DATABASES": {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": "codeaxis",
                "USER": "codeaxis",
                "PASSWORD": "db-secret",
                "HOST": "db.internal",
                "PORT": "5432",
            }
        },
        "EMAIL_HOST": "smtp.example.com",
        "CSRF_TRUSTED_ORIGINS": ["https://codeaxis.example.com"],
        "BACKUP_UPLOAD_URL": "https://backups.example.com/upload/",
        "BACKUP_ALLOW_INSECURE_UPLOAD": False,
        "LOGIN_MAX_ATTEMPTS": 5,
        "LOGIN_MAX_IP_ATTEMPTS": 20,
        "LOGIN_LOCKOUT_WINDOW_MINUTES": 15,
    }
    config.update(overrides)
    return config


class ValidateProductionEnvTests(SimpleTestCase):
    def test_valid_config_has_no_problems(self):
        self.assertEqual(validate_production_env(valid_config()), [])

    def test_accepts_module_like_objects_too(self):
        self.assertEqual(validate_production_env(SimpleNamespace(**valid_config())), [])

    def test_missing_or_weak_secret_key_flagged(self):
        for secret, fragment in (
            ("", "DJANGO_SECRET_KEY is not set"),
            ("short", "shorter than"),
            ("insecure-" + "x" * 40, "placeholder marker"),
        ):
            with self.subTest(secret=secret[:20]):
                problems = validate_production_env(valid_config(SECRET_KEY=secret))
                self.assertTrue(any(fragment in p for p in problems), problems)

    def test_problem_messages_never_include_secret_values(self):
        secret = "short"  # intentionally invalid: too short
        db_password = "db-secret-password-value"
        config = valid_config(SECRET_KEY=secret)
        config["DATABASES"]["default"]["PASSWORD"] = db_password
        config["BACKUP_UPLOAD_URL"] = "http://insecure-upload.example.com/x/"
        problems = validate_production_env(config)
        joined = "\n".join(problems)
        self.assertIn("DJANGO_SECRET_KEY", joined)
        self.assertIn("BACKUP_UPLOAD_URL", joined)
        self.assertNotIn(db_password, joined)
        self.assertNotIn(GOOD_SECRET, joined)

    def test_debug_and_hosts_problems_flagged(self):
        problems = validate_production_env(valid_config(DEBUG=True))
        self.assertTrue(any("DEBUG must be False" in p for p in problems))
        problems = validate_production_env(valid_config(ALLOWED_HOSTS=[]))
        self.assertTrue(any("DJANGO_ALLOWED_HOSTS is empty" in p for p in problems))
        problems = validate_production_env(valid_config(ALLOWED_HOSTS=["*"]))
        self.assertTrue(any("'*'" in p for p in problems))

    def test_database_and_email_problems_flagged(self):
        config = valid_config()
        config["DATABASES"]["default"]["PASSWORD"] = ""
        problems = validate_production_env(config)
        self.assertTrue(any("POSTGRES_PASSWORD" in p for p in problems))

        config = valid_config()
        config["DATABASES"]["default"]["ENGINE"] = "django.db.backends.sqlite3"
        problems = validate_production_env(config)
        self.assertTrue(any("PostgreSQL" in p for p in problems))

        problems = validate_production_env(valid_config(EMAIL_HOST=""))
        self.assertTrue(any("EMAIL_HOST" in p for p in problems))

    def test_csrf_and_backup_upload_must_be_https(self):
        problems = validate_production_env(
            valid_config(CSRF_TRUSTED_ORIGINS=["http://codeaxis.example.com"])
        )
        self.assertTrue(any("https://" in p for p in problems))

        problems = validate_production_env(
            valid_config(BACKUP_UPLOAD_URL="http://backups.internal:9000/")
        )
        self.assertTrue(any("BACKUP_UPLOAD_URL" in p for p in problems))

        problems = validate_production_env(
            valid_config(
                BACKUP_UPLOAD_URL="http://backups.internal:9000/",
                BACKUP_ALLOW_INSECURE_UPLOAD=True,
            )
        )
        self.assertEqual([p for p in problems if "BACKUP_UPLOAD_URL" in p], [])

    def test_lockout_settings_must_be_positive(self):
        for name in ("LOGIN_MAX_ATTEMPTS", "LOGIN_MAX_IP_ATTEMPTS",
                     "LOGIN_LOCKOUT_WINDOW_MINUTES"):
            with self.subTest(name=name):
                problems = validate_production_env(valid_config(**{name: 0}))
                self.assertTrue(any(name in p for p in problems), problems)

    def test_assert_production_env_lists_all_problems(self):
        config = valid_config(DEBUG=True, ALLOWED_HOSTS=[], EMAIL_HOST="")
        with self.assertRaises(ImproperlyConfigured) as ctx:
            assert_production_env(config)
        message = str(ctx.exception)
        self.assertIn("DEBUG must be False", message)
        self.assertIn("DJANGO_ALLOWED_HOSTS is empty", message)
        self.assertIn("EMAIL_HOST", message)

    def test_assert_passes_for_valid_config(self):
        assert_production_env(valid_config())  # no raise
