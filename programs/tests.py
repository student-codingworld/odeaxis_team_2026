"""Phase 3: Branch, Program and management permission tests."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .forms import ProgramForm
from .models import Branch, Program

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"


def make_user(username, role):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=role,
    )


def program_payload(**overrides):
    payload = {
        "name": "Python Development",
        "program_code": "PYDEV",
        "short_description": "Build real Python applications.",
        "full_description": "Full description here.",
        "duration_text": "8 weeks",
        "duration_weeks": 8,
        "branch": "",
        "difficulty": Program.Difficulty.MEDIUM,
        "eligibility": "",
        "prerequisites": "",
        "learning_outcomes": "",
    }
    payload.update(overrides)
    return payload


class BranchModelTests(TestCase):
    def test_branch_code_uppercased_on_save(self):
        branch = Branch.objects.create(code="  ece ", name="Electronics")
        self.assertEqual(branch.code, "ECE")

    def test_duplicate_branch_code_rejected(self):
        Branch.objects.create(code="CSE", name="Computer Science")
        with self.assertRaises(Exception):
            Branch.objects.create(code="cse", name="Another CSE Dept")

    def test_branch_str_includes_code_and_name(self):
        branch = Branch.objects.create(code="IT", name="Information Tech")
        self.assertEqual(str(branch), "IT - Information Tech")


class ProgramModelTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(code="CSE", name="Computer Science")

    def test_slug_auto_generated_and_unique(self):
        first = Program.objects.create(
            name="Web Development",
            program_code="WEB1",
            short_description="Learn the web.",
            duration_text="6 weeks",
            duration_weeks=6,
            branch=self.branch,
        )
        second = Program.objects.create(
            name="Web-Development",
            program_code="WEB2",
            short_description="Learn the web again.",
            duration_text="6 weeks",
            duration_weeks=6,
            branch=self.branch,
        )
        self.assertEqual(first.slug, "web-development")
        self.assertEqual(second.slug, "web-development-2")

    def test_program_requires_active_branch(self):
        payload = program_payload(branch=str(self.branch.pk))
        form = ProgramForm(data=payload)
        self.assertTrue(form.is_valid(), form.errors)


class ProgramManagementPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.branch = Branch.objects.create(code="CSE", name="Computer Science")
        cls.offer_manager = make_user(
            "offermgr", User.Role.INTERNSHIP_OFFER_MANAGER
        )
        cls.super_admin = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        cls.content_manager = make_user(
            "contentmgr", User.Role.ACADEMIC_CONTENT_MANAGER
        )
        cls.administrator = make_user("plainadmin", User.Role.ADMINISTRATOR)
        cls.student = make_user("programstu", User.Role.STUDENT)

    def test_anonymous_redirected_to_login(self):
        for url_name in ("programs:program_list", "programs:branch_list"):
            with self.subTest(url=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response,
                    f"{reverse('accounts:login')}?next={reverse(url_name)}",
                )

    def test_offer_manager_and_super_admin_allowed(self):
        for user in (self.offer_manager, self.super_admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(
                    self.client.get(reverse("programs:program_list")).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.get(reverse("programs:branch_list")).status_code,
                    200,
                )
                self.client.logout()

    def test_disallowed_roles_receive_403(self):
        for user in (self.content_manager, self.administrator, self.student):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("programs:program_list"))
                self.assertEqual(response.status_code, 403)

    def test_offer_manager_can_create_program(self):
        self.client.force_login(self.offer_manager)
        response = self.client.post(
            reverse("programs:program_create"),
            program_payload(branch=str(self.branch.pk)),
        )
        self.assertRedirects(response, reverse("programs:program_list"))
        self.assertTrue(
            Program.objects.filter(program_code="PYDEV", branch=self.branch).exists()
        )

    def test_content_manager_cannot_create_program(self):
        self.client.force_login(self.content_manager)
        response = self.client.post(
            reverse("programs:program_create"),
            program_payload(branch=str(self.branch.pk)),
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Program.objects.filter(program_code="PYDEV").exists())

    def test_duplicate_program_code_rejected_by_form(self):
        Program.objects.create(
            name="Existing Program",
            program_code="DUP1",
            short_description="Existing.",
            duration_text="4 weeks",
            duration_weeks=4,
            branch=self.branch,
        )
        form = ProgramForm(
            data=program_payload(program_code="DUP1", name="Another Program")
        )
        self.assertFalse(form.is_valid())
        self.assertIn("program_code", form.errors)

    def test_super_admin_can_create_and_edit_branch(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("programs:branch_create"),
            {"code": "mech", "name": "Mechanical", "description": "", "is_active": "on"},
        )
        self.assertRedirects(response, reverse("programs:branch_list"))
        branch = Branch.objects.get(code="MECH")
        edit = self.client.post(
            reverse("programs:branch_update", args=[branch.pk]),
            {"code": "MECH", "name": "Mechanical Engg", "description": "", "is_active": "on"},
        )
        self.assertRedirects(edit, reverse("programs:branch_list"))
        branch.refresh_from_db()
        self.assertEqual(branch.name, "Mechanical Engg")

    def test_program_list_shows_created_program(self):
        Program.objects.create(
            name="Java Program",
            program_code="JAVA1",
            short_description="Java core.",
            duration_text="10 weeks",
            duration_weeks=10,
            branch=self.branch,
        )
        self.client.force_login(self.offer_manager)
        response = self.client.get(reverse("programs:program_list"))
        self.assertContains(response, "Java Program")
        self.assertIn("Java Program", [p.name for p in response.context["programs"]])


class ListSearchFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cse = Branch.objects.create(code="CSE", name="Computer Science")
        cls.eee = Branch.objects.create(code="EEE", name="Electrical Engg")
        cls.program = Program.objects.create(
            name="Python Development",
            program_code="PYDEV",
            short_description="Build real Python applications.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=cls.cse,
        )
        cls.inactive_program = Program.objects.create(
            name="Embedded Systems",
            program_code="EMBS",
            short_description="Embedded C.",
            duration_text="6 weeks",
            duration_weeks=6,
            branch=cls.eee,
            is_active=False,
        )
        cls.manager = make_user("searchmgr", User.Role.INTERNSHIP_OFFER_MANAGER)

    def test_program_search_form_and_filter(self):
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("programs:program_list"), {"q": "Python"}
        )
        self.assertContains(response, 'id="id_program_q"')
        self.assertEqual(
            [p.name for p in response.context["programs"]],
            ["Python Development"],
        )

    def test_program_status_and_branch_filters(self):
        self.client.force_login(self.manager)
        inactive = self.client.get(
            reverse("programs:program_list"), {"status": "inactive"}
        )
        self.assertEqual(
            [p.name for p in inactive.context["programs"]],
            ["Embedded Systems"],
        )
        by_branch = self.client.get(
            reverse("programs:program_list"), {"branch": str(self.cse.pk)}
        )
        self.assertEqual(
            [p.name for p in by_branch.context["programs"]],
            ["Python Development"],
        )

    def test_branch_search_form_and_filter(self):
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("programs:branch_list"), {"q": "Electrical"}
        )
        self.assertContains(response, 'id="id_branch_q"')
        self.assertEqual(
            [b.name for b in response.context["branches"]],
            ["Electrical Engg"],
        )
