"""Phase 3: registration, profile ownership and lifecycle tests."""
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from audit.models import AuditLog
from programs.models import Branch

from .models import StudentProfile
from .services import (
    activate_student,
    generate_enrollment_number,
    register_student,
    reject_student,
    suspend_student,
)

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"
ENROLLMENT_RE = re.compile(r"^CA-\d{4}-\d{5}$")

REGISTER_URL = reverse("students:register")


def register_payload(**overrides):
    payload = {
        "username": "newstudent",
        "email": "newstudent@example.com",
        "password1": PASSWORD,
        "password2": PASSWORD,
        "full_name": "New Student",
        "phone_number": "9999999999",
        "current_course_or_qualification": StudentProfile.CourseQualification.BTECH,
        "other_course_name": "",
        "college_name": "Test College",
        "college_address": "Test Address",
        "academic_year": "2025-26",
        "semester": "3",
        "branch": "",
    }
    payload.update(overrides)
    return payload


def make_admin(username="regadmin"):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=User.Role.ADMINISTRATOR,
    )


class RegistrationTests(TestCase):
    def test_registration_creates_pending_profile_and_active_user(self):
        response = self.client.post(REGISTER_URL, register_payload())
        self.assertRedirects(response, reverse("accounts:student_dashboard"))

        user = UserModel.objects.get(username="newstudent")
        profile = user.student_profile

        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertTrue(user.is_active)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertEqual(profile.status, StudentProfile.Status.PENDING)
        self.assertIsNone(profile.enrollment_number)
        self.assertEqual(profile.full_name, "New Student")
        self.assertEqual(
            profile.current_course_or_qualification,
            StudentProfile.CourseQualification.BTECH,
        )
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_registration_sends_confirmation_email_and_audit_record(self):
        self.client.post(REGISTER_URL, register_payload())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Registration received", mail.outbox[0].subject)
        self.assertTrue(
            AuditLog.objects.filter(
                action="STUDENT_REGISTERED",
                user__username="newstudent",
            ).exists()
        )

    def test_registration_requires_qualification_selection(self):
        payload = register_payload()
        payload["current_course_or_qualification"] = ""
        response = self.client.post(REGISTER_URL, payload)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "current_course_or_qualification",
            "This field is required.",
        )
        self.assertFalse(UserModel.objects.filter(username="newstudent").exists())

    def test_other_qualification_requires_course_name(self):
        payload = register_payload(
            current_course_or_qualification=StudentProfile.CourseQualification.OTHER,
            other_course_name="",
        )
        response = self.client.post(REGISTER_URL, payload)
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("other_course_name", errors)
        self.assertIn("course name", " ".join(errors["other_course_name"]))
        self.assertFalse(UserModel.objects.filter(username="newstudent").exists())

    def test_other_qualification_with_course_name_succeeds(self):
        response = self.client.post(
            REGISTER_URL,
            register_payload(
                current_course_or_qualification=StudentProfile.CourseQualification.OTHER,
                other_course_name="B.Sc Information Technology",
            ),
        )
        self.assertRedirects(response, reverse("accounts:student_dashboard"))
        profile = StudentProfile.objects.get(user__username="newstudent")
        self.assertEqual(profile.display_course, "B.Sc Information Technology")

    def test_model_clean_rejects_other_without_course_name(self):
        user = UserModel.objects.create_user(
            username="modelother", email="modelother@example.com",
            password=PASSWORD, role=User.Role.STUDENT,
        )
        profile = StudentProfile(
            user=user,
            full_name="Model Other",
            current_course_or_qualification=StudentProfile.CourseQualification.OTHER,
            other_course_name="  ",
        )
        with self.assertRaises(ValidationError):
            profile.full_clean()

    def test_duplicate_email_rejected(self):
        UserModel.objects.create_user(
            username="existing", email="dupe@example.com",
            password=PASSWORD, role=User.Role.STUDENT,
        )
        response = self.client.post(
            REGISTER_URL, register_payload(email="DUPE@example.com")
        )
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("email", errors)
        self.assertIn("already exists", " ".join(errors["email"]))
        self.assertEqual(
            UserModel.objects.filter(email__iexact="dupe@example.com").count(), 1
        )

    def test_duplicate_username_rejected_by_service(self):
        UserModel.objects.create_user(
            username="existing", email="taken@example.com",
            password=PASSWORD, role=User.Role.STUDENT,
        )
        with self.assertRaises(ValueError):
            register_student(
                username="existing",
                email="fresh@example.com",
                password=PASSWORD,
                full_name="Fresh Student",
                current_course_or_qualification=StudentProfile.CourseQualification.BCA,
            )

    def test_registration_page_renders_for_anonymous(self):
        response = self.client.get(REGISTER_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "students/register.html")

    def test_authenticated_user_redirected_away_from_registration(self):
        user = UserModel.objects.create_user(
            username="alreadyin", email="alreadyin@example.com",
            password=PASSWORD, role=User.Role.STUDENT,
        )
        self.client.force_login(user)
        response = self.client.get(REGISTER_URL)
        self.assertRedirects(response, reverse("accounts:student_dashboard"))


class PendingAccessTests(TestCase):
    def setUp(self):
        self.user, self.profile = register_student(
            username="pendingstu",
            email="pending@example.com",
            password=PASSWORD,
            full_name="Pending Student",
            current_course_or_qualification=StudentProfile.CourseQualification.DIPLOMA,
        )

    def test_pending_student_can_login_and_open_dashboard(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "pendingstu", "password": PASSWORD},
        )
        self.assertRedirects(response, reverse("accounts:student_dashboard"))
        dashboard = self.client.get(reverse("accounts:student_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(
            dashboard.context["student_profile"].status,
            StudentProfile.Status.PENDING,
        )

    def test_pending_student_can_view_own_profile(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("students:my_profile"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "students/my_profile.html")
        self.assertEqual(response.context["profile"].pk, self.profile.pk)

    def test_student_cannot_access_admin_student_list(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("students:admin_list"))
        self.assertEqual(response.status_code, 403)

    def test_pending_profile_requires_no_enrollment_number(self):
        self.assertIsNone(self.profile.enrollment_number)


class ActivationTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.user, self.profile = register_student(
            username="activstu",
            email="activ@example.com",
            password=PASSWORD,
            full_name="Activate Me",
            current_course_or_qualification=StudentProfile.CourseQualification.BCA,
        )
        mail.outbox.clear()

    def test_admin_activation_assigns_enrollment_number(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("students:admin_activate", args=[self.profile.pk])
        )
        self.assertRedirects(
            response, reverse("students:admin_detail", args=[self.profile.pk])
        )
        self.profile.refresh_from_db()
        self.user.refresh_from_db()

        self.assertEqual(self.profile.status, StudentProfile.Status.ACTIVE)
        self.assertTrue(ENROLLMENT_RE.match(self.profile.enrollment_number))
        self.assertEqual(self.profile.activated_by, self.admin)
        self.assertIsNotNone(self.profile.activated_at)
        self.assertTrue(self.user.is_active)

    def test_activation_sends_email_and_creates_audit_record(self):
        activate_student(self.profile, actor=self.admin)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Registration approved", mail.outbox[0].subject)
        self.assertIn(
            self.profile.enrollment_number, mail.outbox[0].body
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="STUDENT_ACTIVATED", user=self.admin
            ).exists()
        )

    def test_activation_of_active_profile_rejected(self):
        activate_student(self.profile, actor=self.admin)
        with self.assertRaises(ValueError):
            activate_student(self.profile, actor=self.admin)

    def test_enrollment_numbers_are_unique_and_sequential(self):
        _, second = register_student(
            username="secondstu",
            email="second@example.com",
            password=PASSWORD,
            full_name="Second Student",
            current_course_or_qualification=StudentProfile.CourseQualification.DIPLOMA,
        )
        activate_student(self.profile, actor=self.admin)
        activate_student(second, actor=self.admin)
        self.assertNotEqual(
            self.profile.enrollment_number, second.enrollment_number
        )
        first_seq = int(self.profile.enrollment_number.rsplit("-", 1)[-1])
        second_seq = int(second.enrollment_number.rsplit("-", 1)[-1])
        self.assertEqual(second_seq, first_seq + 1)

    def test_generated_number_format(self):
        self.assertTrue(ENROLLMENT_RE.match(generate_enrollment_number()))

    def test_pending_profile_blocks_admin_detail_view_for_students(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("students:admin_detail", args=[self.profile.pk])
        )
        self.assertEqual(response.status_code, 403)


class RejectionTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.user, self.profile = register_student(
            username="rejstu",
            email="rej@example.com",
            password=PASSWORD,
            full_name="Reject Me",
            current_course_or_qualification=StudentProfile.CourseQualification.BTECH,
        )
        mail.outbox.clear()

    def test_rejection_deactivates_account_and_stores_reason(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("students:admin_reject", args=[self.profile.pk]),
            {"reason": "Documents not provided."},
        )
        self.assertRedirects(
            response, reverse("students:admin_detail", args=[self.profile.pk])
        )
        self.profile.refresh_from_db()
        self.user.refresh_from_db()

        self.assertEqual(self.profile.status, StudentProfile.Status.REJECT)
        self.assertEqual(self.profile.status_reason, "Documents not provided.")
        self.assertFalse(self.user.is_active)
        self.assertEqual(
            self.user.account_status, User.AccountStatus.INACTIVE
        )

    def test_rejected_student_cannot_login(self):
        reject_student(
            self.profile, actor=self.admin, reason="Incomplete profile"
        )
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "rejstu", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.client.session.get("_auth_user_id"))
        self.assertTrue(response.context["form"].non_field_errors())

    def test_rejection_sends_email_and_audits(self):
        reject_student(self.profile, actor=self.admin, reason="No ID proof")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Registration rejected", mail.outbox[0].subject)
        self.assertIn("No ID proof", mail.outbox[0].body)
        self.assertTrue(
            AuditLog.objects.filter(
                action="STUDENT_REJECTED", user=self.admin
            ).exists()
        )


class SuspensionTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.user, self.profile = register_student(
            username="susstu",
            email="susp@example.com",
            password=PASSWORD,
            full_name="Suspend Me",
            current_course_or_qualification=StudentProfile.CourseQualification.BCA,
        )
        activate_student(self.profile, actor=self.admin)

    def test_suspension_blocks_login_and_revokes_sessions(self):
        self.client.force_login(self.user)
        suspend_student(
            self.profile, actor=self.admin, reason="Policy violation"
        )

        self.profile.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.profile.status, StudentProfile.Status.SUSPENDED)
        self.assertEqual(
            self.user.account_status, User.AccountStatus.SUSPENDED
        )
        self.assertFalse(self.user.is_active)
        self.assertIsNone(self.client.session.get("_auth_user_id"))

        response = self.client.post(
            reverse("accounts:login"),
            {"username": "susstu", "password": PASSWORD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.client.session.get("_auth_user_id"))

    def test_suspension_via_view_creates_audit_record(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("students:admin_suspend", args=[self.profile.pk]),
            {"reason": "Fee default."},
        )
        self.assertRedirects(
            response, reverse("students:admin_detail", args=[self.profile.pk])
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="STUDENT_SUSPENDED", user=self.admin
            ).exists()
        )

    def test_reinstated_student_can_login_again(self):
        suspend_student(self.profile, actor=self.admin, reason="Temporary")
        from .services import reinstate_student

        reinstate_student(self.profile, actor=self.admin)
        self.profile.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.profile.status, StudentProfile.Status.ACTIVE)
        self.assertTrue(self.user.is_active)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "susstu", "password": PASSWORD},
        )
        self.assertRedirects(response, reverse("accounts:student_dashboard"))


class OwnershipTests(TestCase):
    def setUp(self):
        self.student_a, self.profile_a = register_student(
            username="ownera",
            email="ownera@example.com",
            password=PASSWORD,
            full_name="Owner A",
            current_course_or_qualification=StudentProfile.CourseQualification.BCA,
        )
        self.student_b, self.profile_b = register_student(
            username="ownerb",
            email="ownerb@example.com",
            password=PASSWORD,
            full_name="Owner B",
            current_course_or_qualification=StudentProfile.CourseQualification.DIPLOMA,
        )
        self.admin = make_admin(username="ownadmin")

    def test_profile_page_shows_only_own_profile(self):
        self.client.force_login(self.student_a)
        response = self.client.get(reverse("students:my_profile"))
        self.assertEqual(response.context["profile"].pk, self.profile_a.pk)
        self.assertNotEqual(response.context["profile"].pk, self.profile_b.pk)

    def test_student_profile_update_persists_own_data_only(self):
        self.client.force_login(self.student_a)
        response = self.client.post(
            reverse("students:my_profile"),
            {
                "full_name": "Owner A Updated",
                "phone_number": "1234567890",
                "current_course_or_qualification": StudentProfile.CourseQualification.BCA,
                "other_course_name": "",
                "college_name": "College A",
                "college_address": "",
                "academic_year": "2025-26",
                "semester": "5",
                "branch": "",
            },
        )
        self.assertRedirects(response, reverse("students:my_profile"))
        self.profile_a.refresh_from_db()
        self.profile_b.refresh_from_db()
        self.assertEqual(self.profile_a.full_name, "Owner A Updated")
        self.assertEqual(self.profile_b.full_name, "Owner B")

    def test_student_cannot_activate_profiles(self):
        self.client.force_login(self.student_a)
        response = self.client.post(
            reverse("students:admin_activate", args=[self.profile_b.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.profile_b.refresh_from_db()
        self.assertEqual(self.profile_b.status, StudentProfile.Status.PENDING)

    def test_team_roles_without_permission_get_403_on_profile_page(self):
        manager = UserModel.objects.create_user(
            username="ownmanager",
            email="ownmanager@example.com",
            password=PASSWORD,
            role=User.Role.INTERNSHIP_OFFER_MANAGER,
        )
        self.client.force_login(manager)
        response = self.client.get(reverse("students:my_profile"))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_redirected_to_login_for_profile(self):
        response = self.client.get(reverse("students:my_profile"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('students:my_profile')}",
        )


class StudentAdminAccessTests(TestCase):
    def setUp(self):
        self.admin = make_admin(username="listadmin")
        self.student, self.profile = register_student(
            username="listedstu",
            email="listed@example.com",
            password=PASSWORD,
            full_name="Listed Student",
            current_course_or_qualification=StudentProfile.CourseQualification.BTECH,
        )

    def test_admin_student_list_renders_with_search_and_filters(self):
        branch = Branch.objects.create(code="cse", name="Computer Science")
        self.profile.branch = branch
        self.profile.save()

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("students:admin_list"),
            {"q": "Listed", "status": "PENDING", "branch": str(branch.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "students/admin_list.html")
        self.assertIn(self.profile, response.context["profiles"])

    def test_admin_detail_renders(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("students:admin_detail", args=[self.profile.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "students/admin_detail.html")

    def test_student_dashboard_shows_profile_card(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["student_profile"], self.profile)
