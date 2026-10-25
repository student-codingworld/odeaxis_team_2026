"""Foundation tests for Phase 1 (settings, public layout, error pages).

These tests are intentionally database-free (SimpleTestCase) so they verify
the Django foundation itself. Workflow tests requiring PostgreSQL arrive with
the phases that introduce business models.
"""
import json
import shutil
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.views import defaults

from programs.models import Branch, Program

from .models import ContactMessage
from .navigation import auto_breadcrumbs

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p14-core-media-")

EXPECTED_APPS = [
    "core",
    "accounts",
    "students",
    "programs",
    "campaigns",
    "enrollments",
    "pricing",
    "projects",
    "examinations",
    "payments",
    "certificates",
    "notifications",
    "reports",
    "audit",
    "marketing",
]


class SettingsFoundationTests(SimpleTestCase):
    def test_postgresql_is_the_only_database(self):
        self.assertEqual(list(settings.DATABASES), ["default"])
        self.assertEqual(
            settings.DATABASES["default"]["ENGINE"], "django.db.backends.postgresql"
        )
        for key in ("NAME", "USER", "HOST", "PORT"):
            self.assertIn(key, settings.DATABASES["default"])

    def test_database_name_comes_from_environment(self):
        import os

        configured = os.environ.get("POSTGRES_DB", "codeaxis")
        actual = settings.DATABASES["default"]["NAME"]
        # The test runner may prefix the name with "test_".
        self.assertIn(actual, {configured, f"test_{configured}"})

    def test_all_codeaxis_apps_installed(self):
        for app in EXPECTED_APPS:
            self.assertIn(app, settings.INSTALLED_APPS)

    def test_timezone_and_tz_awareness(self):
        self.assertEqual(settings.TIME_ZONE, "Asia/Kolkata")
        self.assertTrue(settings.USE_TZ)

    def test_secret_key_is_set(self):
        self.assertTrue(settings.SECRET_KEY)

    def test_templates_static_and_media_configured(self):
        dirs = [str(p) for p in settings.TEMPLATES[0]["DIRS"]]
        self.assertIn(str(settings.BASE_DIR / "templates"), dirs)
        # Django normalizes static/media URLs to leading-slash form.
        self.assertEqual(settings.STATIC_URL, "/static/")
        self.assertEqual(settings.MEDIA_URL, "/media/")
        self.assertTrue(str(settings.MEDIA_ROOT).startswith(str(settings.BASE_DIR)))
        self.assertTrue(str(settings.STATIC_ROOT).startswith(str(settings.BASE_DIR)))

    def test_password_validators_present(self):
        self.assertGreaterEqual(len(settings.AUTH_PASSWORD_VALIDATORS), 3)


class PublicLayoutTests(SimpleTestCase):
    # The landing page now renders live database figures, so these layout
    # checks are allowed to touch the (transactional) test database.
    databases = {"default"}

    def test_home_page_renders(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")
        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, "CodeAxis")
        self.assertContains(response, "Learn")

    def test_home_page_has_brand_navbar_and_footer(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "app-navbar")
        self.assertContains(response, "app-footer")

    def test_base_layout_includes_bootstrap(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "bootstrap@5.3.3")
        self.assertContains(response, "viewport")

    def test_brand_logo_and_device_favicons_render(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'src="/static/images/branding/image.png"')
        for asset in (
            "image.png",
            "favicon_io/favicon.ico",
            "favicon_io/favicon-32x32.png",
            "favicon_io/favicon-16x16.png",
            "favicon_io/apple-touch-icon.png",
            "favicon_io/site.webmanifest",
        ):
            with self.subTest(asset=asset):
                self.assertContains(response, f"/static/images/branding/{asset}")
                self.assertIsNotNone(
                    finders.find(f"images/branding/{asset}"),
                    f"Missing static branding asset: {asset}",
                )

    def test_favicon_manifest_uses_local_icon_paths(self):
        manifest_path = (
            settings.BASE_DIR
            / "static"
            / "images"
            / "branding"
            / "favicon_io"
            / "site.webmanifest"
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        self.assertEqual(manifest["name"], "CodeAxis")
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]):
                self.assertFalse(icon["src"].startswith("/"))
                self.assertIsNotNone(
                    finders.find(f"images/branding/favicon_io/{icon['src']}")
                )


@override_settings(DEBUG=False)
class ErrorPageTests(SimpleTestCase):
    def test_unknown_url_renders_custom_404(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "Page not found", status_code=404)

    def test_403_handler_renders_custom_template(self):
        request = RequestFactory().get("/restricted/")
        response = defaults.permission_denied(
            request, exception=PermissionDenied("Not allowed.")
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Access denied", status_code=403)

    def test_500_template_renders_standalone(self):
        # The 500 handler renders with a bare context, so the template must
        # not depend on view context.
        html = render_to_string("500.html")
        self.assertIn("500", html)
        self.assertIn("Something went wrong", html)
        self.assertIn("/static/images/branding/image.png", html)
        self.assertIn("/static/images/branding/favicon_io/favicon.ico", html)


# --- Phase 13: public website ---------------------------------------------


class PublicSiteTests(SimpleTestCase):
    """Static public pages: rendering, navigation and accessibility basics."""

    PAGES = (
        "core:about",
        "core:how_it_works",
        "core:contact",
        "core:privacy",
        "core:terms",
        "core:certificate_policy",
        "core:refunds",
    )

    def test_public_pages_render_with_single_h1_and_main_landmark(self):
        for name in self.PAGES:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="main-content"')
                self.assertContains(response, "Skip to main content")
                self.assertEqual(
                    response.content.decode().count("<h1"), 1, f"{name} must have one h1"
                )

    def test_contact_form_fields_are_labelled(self):
        response = self.client.get(reverse("core:contact"))
        for field in ("name", "email", "subject", "message"):
            self.assertContains(response, f'for="id_{field}"')
            self.assertContains(response, f'id="id_{field}"')

    def test_responsive_viewport_meta_present(self):
        response = self.client.get(reverse("core:about"))
        self.assertContains(response, 'name="viewport"')
        self.assertContains(response, "width=device-width")


class PublicSiteDataTests(TestCase):
    """Database-driven public pages: catalogue, live figures, contact form."""

    def setUp(self):
        self.branch = Branch.objects.create(code="CSE", name="Computer Science")
        self.active = Program.objects.create(
            name="Python Development",
            program_code="PYDEV",
            short_description="Build real Python applications.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=self.branch,
            difficulty=Program.Difficulty.MEDIUM,
        )
        self.inactive = Program.objects.create(
            name="Retired Track",
            program_code="RETIRED",
            short_description="No longer offered.",
            duration_text="4 weeks",
            duration_weeks=4,
            branch=self.branch,
            difficulty=Program.Difficulty.EASY,
            is_active=False,
        )

    def test_program_list_shows_active_programs_only(self):
        response = self.client.get(reverse("core:programs"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Python Development")
        self.assertNotContains(response, "Retired Track")

    def test_program_detail_renders_active_program(self):
        response = self.client.get(
            reverse("core:program_detail", args=[self.active.slug])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/program_detail.html")
        self.assertContains(response, self.active.name)

    def test_program_detail_hides_inactive_and_unknown_programs(self):
        inactive_url = reverse("core:program_detail", args=[self.inactive.slug])
        self.assertEqual(self.client.get(inactive_url).status_code, 404)
        unknown_url = reverse("core:program_detail", args=["does-not-exist"])
        self.assertEqual(self.client.get(unknown_url).status_code, 404)

    def test_home_shows_live_platform_figures(self):
        response = self.client.get(reverse("core:home"))
        stats = response.context["stats"]
        self.assertEqual(stats["published_programs"], 1)
        self.assertEqual(stats["open_campaigns"], 0)
        self.assertEqual(stats["issued_certificates"], 0)
        # Figures are labelled as live data, never as fabricated statistics.
        self.assertContains(response, "Live figures counted from the platform")

    def test_home_featured_programs_come_from_database(self):
        response = self.client.get(reverse("core:home"))
        self.assertIn(self.active, response.context["featured_programs"])
        self.assertNotIn(self.inactive, response.context["featured_programs"])

    def test_navbar_links_to_every_public_destination(self):
        response = self.client.get(reverse("core:home"))
        for url in (
            reverse("core:programs"),
            reverse("campaigns:public_list"),
            reverse("core:how_it_works"),
            reverse("core:about"),
            reverse("core:contact"),
            reverse("certificates:verify"),
            reverse("accounts:login"),
            reverse("students:register"),
        ):
            self.assertContains(response, f'href="{url}"')

    def test_footer_links_to_all_legal_pages(self):
        response = self.client.get(reverse("core:home"))
        for name in (
            "core:privacy",
            "core:terms",
            "core:certificate_policy",
            "core:refunds",
        ):
            self.assertContains(response, f'href="{reverse(name)}"')

    def test_contact_valid_submission_is_stored_and_redirects(self):
        payload = {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "subject": "Enrollment question",
            "message": "How do I enroll in the next batch?",
        }
        response = self.client.post(reverse("core:contact"), payload)
        self.assertRedirects(response, reverse("core:contact"))
        self.assertEqual(ContactMessage.objects.count(), 1)
        stored = ContactMessage.objects.get()
        self.assertEqual(stored.email, "ada@example.com")
        self.assertFalse(stored.handled)

    def test_contact_invalid_submission_rerenders_with_errors(self):
        payload = {"name": "", "email": "not-an-email", "subject": "", "message": ""}
        response = self.client.post(reverse("core:contact"), payload)
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("email", errors)
        self.assertIn("name", errors)
        self.assertEqual(ContactMessage.objects.count(), 0)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class QueryManagementTests(TestCase):
    """Super-administrator contact inbox, mail delivery and destructive actions."""

    def setUp(self):
        self.admin = UserModel.objects.create_user(
            username="queryadmin",
            email="queryadmin@example.com",
            role=UserModel.Role.SUPER_ADMINISTRATOR,
        )
        self.query = ContactMessage.objects.create(
            name="Grace Hopper",
            email="grace@example.com",
            subject="Course enrollment",
            message="Could you explain the enrollment process?",
        )
        self.list_url = reverse("core:query_management")
        self.client.force_login(self.admin)

    def test_dashboard_and_sidebar_link_to_query_management(self):
        response = self.client.get(reverse("accounts:super_admin_dashboard"))
        self.assertContains(response, "Query Management")
        self.assertContains(response, self.list_url)
        self.assertEqual(self.list_url, "/super-admin-dashboard/query-management/")

    def test_query_list_searches_and_filters_by_reply_status(self):
        handled = ContactMessage.objects.create(
            name="Ada Lovelace",
            email="ada@example.com",
            subject="Python program",
            message="I have a question about Python.",
            handled=True,
        )

        response = self.client.get(self.list_url, {"q": "enrollment"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["queries"]), [self.query])
        self.assertContains(response, self.query.subject)
        self.assertNotContains(response, handled.subject)

        response = self.client.get(self.list_url, {"status": "handled"})
        self.assertEqual(list(response.context["queries"]), [handled])
        response = self.client.get(self.list_url, {"status": "open"})
        self.assertEqual(list(response.context["queries"]), [self.query])

    def test_query_detail_displays_submitted_message_and_confirmation(self):
        response = self.client.get(reverse("core:query_detail", args=[self.query.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.query.message)
        self.assertContains(response, 'data-confirm="Permanently delete this query?')
        self.assertContains(response, reverse("core:query_reply", args=[self.query.pk]))

    def test_reply_uses_configured_email_backend_and_marks_query_handled(self):
        from django.core import mail

        response = self.client.post(
            reverse("core:query_reply", args=[self.query.pk]),
            {"reply": "Please visit the enrollment page to apply."},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reply sent to grace@example.com.")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.query.email])
        self.assertEqual(mail.outbox[0].subject, "Re: Course enrollment")
        self.assertIn("Please visit the enrollment page to apply.", mail.outbox[0].body)
        self.query.refresh_from_db()
        self.assertTrue(self.query.handled)
        from audit.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(
                action="CONTACT_QUERY_REPLIED",
                entity_type="core.ContactMessage",
                entity_id=str(self.query.pk),
            ).exists()
        )

    def test_reply_is_not_reported_sent_if_backend_returns_zero(self):
        with patch("core.services.send_mail", return_value=0):
            response = self.client.post(
                reverse("core:query_reply", args=[self.query.pk]),
                {"reply": "We will follow up."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The reply could not be sent.")
        self.assertNotContains(response, "Reply sent to grace@example.com.")
        self.query.refresh_from_db()
        self.assertFalse(self.query.handled)

    def test_reply_backend_exception_is_shown_as_delivery_failure(self):
        with patch("core.services.send_mail", side_effect=OSError("SMTP unavailable")):
            response = self.client.post(
                reverse("core:query_reply", args=[self.query.pk]),
                {"reply": "We will follow up."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The reply could not be sent.")
        self.query.refresh_from_db()
        self.assertFalse(self.query.handled)

    def test_invalid_saved_recipient_is_rejected_before_sending(self):
        self.query.email = "not-an-email"
        self.query.save(update_fields=["email"])

        with patch("core.services.send_mail") as send:
            response = self.client.post(
                reverse("core:query_reply", args=[self.query.pk]),
                {"reply": "We will follow up."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "saved recipient email address is invalid")
        send.assert_not_called()
        self.query.refresh_from_db()
        self.assertFalse(self.query.handled)

    def test_query_deletion_is_post_only_and_audited(self):
        from audit.models import AuditLog

        self.assertEqual(
            self.client.get(
                reverse("core:query_delete", args=[self.query.pk])
            ).status_code,
            405,
        )
        self.assertEqual(
            self.client.post(
                reverse("core:query_delete", args=[self.query.pk])
            ).status_code,
            302,
        )
        self.assertFalse(ContactMessage.objects.filter(pk=self.query.pk).exists())
        self.assertTrue(
            AuditLog.objects.filter(
                action="CONTACT_QUERY_DELETED",
                entity_type="core.ContactMessage",
                entity_id=str(self.query.pk),
            ).exists()
        )

    def test_only_super_administrators_can_access_query_management_actions(self):
        self.client.logout()
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

        administrator = UserModel.objects.create_user(
            username="queryadministrator",
            email="queryadministrator@example.com",
            role=UserModel.Role.ADMINISTRATOR,
        )
        self.client.force_login(administrator)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        dashboard = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertNotContains(dashboard, self.list_url)
        self.assertEqual(
            self.client.post(
                reverse("core:query_delete", args=[self.query.pk])
            ).status_code,
            403,
        )
        self.assertTrue(ContactMessage.objects.filter(pk=self.query.pk).exists())


# --- Phase 13: dashboard shell (sidebar, topbar, breadcrumbs) -------------


class DashboardShellTests(TestCase):
    """Spec section 20: responsive sidebar, mobile navigation, account menu,
    breadcrumbs, role name in header - enforced server-side for every role."""

    def _make_user(self, username, role):
        return UserModel.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password="shell-test-password",
            role=role,
        )

    def test_anonymous_dashboard_redirects_to_login(self):
        response = self.client.get(reverse("accounts:super_admin_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_super_admin_dashboard_has_full_shell(self):
        self.client.force_login(
            self._make_user("shelladmin", UserModel.Role.SUPER_ADMINISTRATOR)
        )
        response = self.client.get(reverse("accounts:super_admin_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="appSidebar"')
        self.assertContains(response, 'aria-label="Dashboard navigation"')
        self.assertContains(response, 'id="sidebarToggle"')
        self.assertContains(response, 'aria-controls="appSidebar"')
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, 'aria-label="Breadcrumb"')
        # Role name in the header + account menu.
        self.assertContains(response, "Super Administrator")
        self.assertContains(response, "Change password")
        self.assertContains(response, reverse("accounts:logout"))
        # Role-specific sidebar destinations.
        self.assertContains(response, reverse("reports:menu"))
        self.assertContains(response, reverse("accounts:team_list"))

    def test_student_sidebar_is_role_specific(self):
        self.client.force_login(self._make_user("shellstudent", UserModel.Role.STUDENT))
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertContains(response, reverse("enrollments:my_applications"))
        self.assertContains(response, reverse("students:my_profile"))
        self.assertNotContains(response, reverse("reports:menu"))
        self.assertNotContains(response, reverse("accounts:team_list"))

    def test_admin_gets_operations_but_not_reports_or_team(self):
        self.client.force_login(self._make_user("shelladmin2", UserModel.Role.ADMINISTRATOR))
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertContains(response, reverse("payments:payment_list"))
        self.assertContains(response, reverse("students:admin_list"))
        self.assertNotContains(response, reverse("reports:menu"))
        self.assertNotContains(response, reverse("accounts:team_list"))

    def test_reporting_viewer_gets_reports_and_audit_only(self):
        self.client.force_login(
            self._make_user("shellreporter", UserModel.Role.REPORTING_AUDIT_VIEWER)
        )
        response = self.client.get(reverse("accounts:reports_dashboard"))
        self.assertContains(response, reverse("reports:menu"))
        self.assertContains(response, reverse("audit:log_list"))
        self.assertNotContains(response, reverse("payments:payment_list"))
        self.assertNotContains(response, reverse("students:admin_list"))

    def test_sidebar_marks_the_current_page_active(self):
        self.client.force_login(
            self._make_user("shelladmin3", UserModel.Role.SUPER_ADMINISTRATOR)
        )
        response = self.client.get(reverse("students:admin_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, "sidebar-link active")

    def test_anonymous_home_has_no_dashboard_shell(self):
        response = self.client.get(reverse("core:home"))
        self.assertNotContains(response, 'id="appSidebar"')
        self.assertNotContains(response, "app-topbar")

    def test_authenticated_user_gets_my_dashboard_nav_link(self):
        student = self._make_user("shellstudent2", UserModel.Role.STUDENT)
        self.client.force_login(student)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, reverse("accounts:student_dashboard"))


class BreadcrumbTests(SimpleTestCase):
    """Automatic breadcrumbs derived from the request path."""

    def test_dashboard_path_yields_readable_labels(self):
        request = RequestFactory().get("/student-dashboard/")
        crumbs = auto_breadcrumbs(request)
        self.assertEqual([c["label"] for c in crumbs], ["Home", "Student Dashboard"])
        self.assertIsNone(crumbs[-1]["url"])

    def test_identifier_segments_become_details(self):
        request = RequestFactory().get("/accounts/team/12/")
        crumbs = auto_breadcrumbs(request)
        self.assertEqual(
            [c["label"] for c in crumbs],
            ["Home", "Account", "Team accounts", "Details"],
        )
        self.assertIsNone(crumbs[-1]["url"])

    def test_home_path_has_no_breadcrumbs(self):
        request = RequestFactory().get("/")
        self.assertEqual(auto_breadcrumbs(request), [])


class FrontendAssetTests(SimpleTestCase):
    """Responsive and accessibility behaviours shipped in the static assets."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = (settings.BASE_DIR / "static" / "css" / "app.css").read_text()
        cls.js = (settings.BASE_DIR / "static" / "js" / "app.js").read_text()
        cls.spinner = (
            settings.BASE_DIR / "templates" / "components" / "loading"
            / "button_spinner.html"
        ).read_text()

    def test_css_defines_mobile_off_canvas_sidebar(self):
        self.assertIn("@media (max-width: 991.98px)", self.css)
        self.assertIn(".app-sidebar.is-open", self.css)

    def test_css_hides_shell_chrome_when_printing(self):
        self.assertIn("@media print", self.css)
        print_block = self.css.split("@media print", 1)[1]
        self.assertIn(".app-sidebar", print_block)
        self.assertIn(".app-topbar", print_block)

    def test_css_applies_one_consistent_card_surface(self):
        self.assertIn("--bs-card-bg: #0f2140", self.css)
        self.assertIn(".auth-card", self.css)

    def test_js_toggles_sidebar_and_tracks_aria_state(self):
        self.assertIn("sidebarToggle", self.js)
        self.assertIn('setAttribute("aria-expanded"', self.js)
        self.assertIn('getElementById("appSidebar")', self.js)

    def test_js_provides_confirmations_and_loading_state(self):
        self.assertIn("data-confirm", self.js)
        self.assertIn("spinner-border", self.spinner)
        self.assertIn("aria-busy", self.js)

    def test_js_only_shows_loading_state_for_post_forms(self):
        self.assertIn('toLowerCase() === "get"', self.js)

    def test_loading_components_are_reusable_and_accessible(self):
        spinner = render_to_string("components/loading/button_spinner.html")
        skeleton = render_to_string(
            "components/loading/skeleton.html",
            {"loading_label": "Loading program", "skeleton_id": "program-results"},
        )
        progress = render_to_string("components/loading/top_progress.html")
        base = (settings.BASE_DIR / "templates" / "base.html").read_text()

        self.assertIn('id="buttonLoadingTemplate"', spinner)
        self.assertIn("data-loading-label", spinner)
        self.assertIn('role="status"', skeleton)
        self.assertIn('aria-label="Loading program"', skeleton)
        self.assertIn('id="program-results"', skeleton)
        self.assertIn('data-loading-skeleton', skeleton)
        self.assertIn('role="progressbar"', progress)
        self.assertIn('data-loading-progress', progress)
        self.assertIn('include "components/loading/top_progress.html"', base)
        self.assertIn('include "components/loading/button_spinner.html"', base)

    def test_loading_api_uses_decoupled_state_events(self):
        self.assertIn("codeaxis:loading:start", self.js)
        self.assertIn("codeaxis:loading:stop", self.js)
        self.assertIn("codeaxis:loading:progress:start", self.js)
        self.assertIn("window.CodeAxisLoading", self.js)
        self.assertIn("showSkeleton", self.js)
        self.assertIn("startProgress", self.js)
        self.assertNotIn("MutationObserver", self.js)
        self.assertNotIn("setInterval", self.js)

    def test_loading_motion_respects_reduced_motion(self):
        self.assertIn(".ca-top-progress", self.css)
        self.assertIn(".ca-skeleton-line", self.css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.css)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProgramThumbnailTests(TestCase):
    """Phase 14: public catalogue thumbnails come from a guarded
    endpoint so the rest of the media root can stay private."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    @staticmethod
    def _thumbnail():
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(
            "thumb.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 64,
            content_type="image/png",
        )

    def setUp(self):
        self.branch = Branch.objects.create(code="THM", name="Thumb Branch")
        self.program = Program.objects.create(
            name="Thumbnail Program",
            program_code="THUMB",
            short_description="Public thumbnail.",
            duration_text="4 weeks",
            duration_weeks=4,
            branch=self.branch,
            thumbnail=self._thumbnail(),
        )
        self.inactive = Program.objects.create(
            name="Hidden Program",
            program_code="HIDDEN",
            short_description="Inactive.",
            duration_text="2 weeks",
            duration_weeks=2,
            branch=self.branch,
            is_active=False,
        )

    def test_active_program_thumbnail_served_publicly(self):
        response = self.client.get(
            reverse("core:program_thumbnail", args=[self.program.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("public", response["Cache-Control"])

    def test_inactive_program_thumbnail_404(self):
        self.assertEqual(
            self.client.get(
                reverse("core:program_thumbnail", args=[self.inactive.pk])
            ).status_code,
            404,
        )

    def test_missing_thumbnail_404(self):
        bare = Program.objects.create(
            name="No Thumb",
            program_code="NOTHM",
            short_description="No thumbnail.",
            duration_text="1 week",
            duration_weeks=1,
            branch=self.branch,
        )
        self.assertEqual(
            self.client.get(reverse("core:program_thumbnail", args=[bare.pk])).status_code,
            404,
        )

    def test_programs_page_links_endpoint(self):
        response = self.client.get(reverse("core:programs"))
        self.assertContains(
            response, reverse("core:program_thumbnail", args=[self.program.pk])
        )
        self.assertNotContains(response, self.program.thumbnail.url)
