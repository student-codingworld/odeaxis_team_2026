"""Phase 6 CGPA and percentage calculator tests."""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from ai_tools.services.cgpa_calculator import (
    CGPAError,
    cgpa_to_percentage,
    get_conversion_preset,
    overall_cgpa,
    percentage_to_cgpa,
    semester_gpa,
    target_cgpa,
)


class ConversionTests(TestCase):
    def test_cgpa_to_percentage_9_5(self):
        result = cgpa_to_percentage("8.5", multiplier="9.5")
        self.assertEqual(result.value, Decimal("8.5") * Decimal("9.5"))
        self.assertIn("9.5", result.formula)
        self.assertTrue(result.explanation)

    def test_cgpa_to_percentage_10(self):
        result = cgpa_to_percentage(Decimal("7.25"), multiplier=Decimal("10"))
        self.assertEqual(result.value_rounded, 72.5)

    def test_decimal_precision_preserved(self):
        result = cgpa_to_percentage("8.55", multiplier="9.5")
        self.assertEqual(result.value, Decimal("8.55") * Decimal("9.5"))

    def test_cgpa_out_of_range_rejected(self):
        with self.assertRaises(CGPAError):
            cgpa_to_percentage("10.01", multiplier="9.5")
        with self.assertRaises(CGPAError):
            cgpa_to_percentage("-1", multiplier="9.5")

    def test_percentage_to_cgpa_inverse(self):
        result = percentage_to_cgpa("85", divisor="10")
        self.assertEqual(result.value, Decimal("8.5"))

    def test_percentage_out_of_range_rejected(self):
        with self.assertRaises(CGPAError):
            percentage_to_cgpa("101", divisor="10")
        with self.assertRaises(CGPAError):
            percentage_to_cgpa("-5", divisor="10")

    def test_custom_multiplier_required(self):
        with self.assertRaises(CGPAError):
            cgpa_to_percentage("8", multiplier=None)

    def test_presets_available(self):
        self.assertIsNotNone(get_conversion_preset("multiplier_9_5"))
        self.assertIsNotNone(get_conversion_preset("multiplier_10"))
        self.assertIsNotNone(get_conversion_preset("custom"))
        self.assertIsNone(get_conversion_preset("nope"))


class SemesterGpaTests(TestCase):
    def test_simple_unweighted_equal_credits(self):
        result = semester_gpa(
            [
                {"grade_point": 8, "credits": 4},
                {"grade_point": 9, "credits": 4},
            ]
        )
        self.assertEqual(result.value, Decimal("8.5"))

    def test_credit_weighting(self):
        # (10*3 + 6*1) / 4 = 9
        result = semester_gpa(
            [
                {"grade_point": 10, "credits": 3},
                {"grade_point": 6, "credits": 1},
            ]
        )
        self.assertEqual(result.value, Decimal("9"))

    def test_zero_credits_rejected(self):
        with self.assertRaises(CGPAError):
            semester_gpa([{"grade_point": 8, "credits": 0}])

    def test_empty_subjects_rejected(self):
        with self.assertRaises(CGPAError):
            semester_gpa([])

    def test_grade_point_bounds(self):
        with self.assertRaises(CGPAError):
            semester_gpa([{"grade_point": 11, "credits": 3}])
        with self.assertRaises(CGPAError):
            semester_gpa([{"grade_point": -1, "credits": 3}])

    def test_decimal_credits(self):
        result = semester_gpa(
            [
                {"grade_point": "8.5", "credits": "1.5"},
                {"grade_point": "7.5", "credits": "2.5"},
            ]
        )
        expected = (Decimal("8.5") * Decimal("1.5") + Decimal("7.5") * Decimal("2.5")) / Decimal("4")
        self.assertEqual(result.value, expected)


class OverallCgpaTests(TestCase):
    def test_equal_credit_semesters(self):
        result = overall_cgpa(
            [
                {"sgpa": 8, "credits": 20},
                {"sgpa": 9, "credits": 20},
            ]
        )
        self.assertEqual(result.value, Decimal("8.5"))
        self.assertEqual(result.extra["kind"], "cumulative_cgpa")

    def test_credit_weighted_not_simple_average(self):
        # Simple average would be (9+7)/2=8; credit-weighted = (9*30+7*10)/40=8.5
        result = overall_cgpa(
            [
                {"sgpa": 9, "credits": 30},
                {"sgpa": 7, "credits": 10},
            ]
        )
        self.assertEqual(result.value, Decimal("8.5"))

    def test_empty_rejected(self):
        with self.assertRaises(CGPAError):
            overall_cgpa([])

    def test_zero_credits_rejected(self):
        with self.assertRaises(CGPAError):
            overall_cgpa([{"sgpa": 8, "credits": 0}])


class TargetCgpaTests(TestCase):
    def test_basic_target(self):
        # current 8 over 60 credits, target 8.5 over 100 total, 40 remaining
        # required = (8.5*100 - 8*60) / 40 = (850-480)/40 = 9.25
        result = target_cgpa(
            current_cgpa=8,
            credits_completed=60,
            target_cgpa_value=8.5,
            credits_remaining=40,
        )
        self.assertEqual(result.value, Decimal("9.25"))
        self.assertIn("achievable", result.extra["note"])

    def test_unreachable_target_noted(self):
        result = target_cgpa(
            current_cgpa=5,
            credits_completed=90,
            target_cgpa_value=9.5,
            credits_remaining=10,
        )
        # (9.5*100 - 5*90)/10 = (950-450)/10 = 50 -> above 10
        self.assertEqual(result.value, Decimal("50"))
        self.assertIn("not reachable", result.extra["note"])

    def test_already_exceeds_target(self):
        # required = (7*100 - 9*90)/10 = (700-810)/10 = -11 -> clamped to 0
        result = target_cgpa(
            current_cgpa=9,
            credits_completed=90,
            target_cgpa_value=7,
            credits_remaining=10,
        )
        self.assertEqual(result.value, Decimal("0"))
        self.assertIn("exceeds", result.extra["note"])

    def test_remaining_credits_must_be_positive(self):
        with self.assertRaises(CGPAError):
            target_cgpa(
                current_cgpa=8,
                credits_completed=60,
                target_cgpa_value=9,
                credits_remaining=0,
            )


class CgpaViewTests(TestCase):
    def test_all_calculator_pages_render(self):
        for name in [
            "ai_tools:cgpa_calculator",
            "ai_tools:cgpa_to_percentage",
            "ai_tools:percentage_to_cgpa",
            "ai_tools:semester_gpa",
            "ai_tools:overall_cgpa",
            "ai_tools:target_cgpa",
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_all_calculator_pages_have_meta_descriptions(self):
        for name in [
            "ai_tools:cgpa_to_percentage",
            "ai_tools:percentage_to_cgpa",
            "ai_tools:semester_gpa",
            "ai_tools:overall_cgpa",
            "ai_tools:target_cgpa",
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, 'name="description"')

    def test_cgpa_to_percentage_conversion(self):
        response = self.client.post(
            reverse("ai_tools:cgpa_to_percentage"),
            {"cgpa": "8.50", "conversion_rule": "multiplier_9_5"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "80.75")
        self.assertContains(response, "CGPA x")

    def test_custom_multiplier(self):
        response = self.client.post(
            reverse("ai_tools:cgpa_to_percentage"),
            {
                "cgpa": "8.00",
                "conversion_rule": "custom",
                "custom_multiplier": "9.0",
            },
        )
        self.assertContains(response, "72.0")

    def test_custom_multiplier_missing_errors(self):
        response = self.client.post(
            reverse("ai_tools:cgpa_to_percentage"),
            {"cgpa": "8.00", "conversion_rule": "custom"},
        )
        self.assertTrue(
            response.context["form"].errors.get("custom_multiplier")
        )

    def test_invalid_cgpa_shows_error(self):
        response = self.client.post(
            reverse("ai_tools:cgpa_to_percentage"),
            {"cgpa": "99", "conversion_rule": "multiplier_10"},
        )
        self.assertTrue(response.context["form"].errors.get("cgpa"))

    def test_percentage_to_cgpa_conversion(self):
        response = self.client.post(
            reverse("ai_tools:percentage_to_cgpa"),
            {"percentage": "85.00", "conversion_rule": "divisor_10"},
        )
        self.assertContains(response, "8.5")

    def test_semester_gpa_calculation(self):
        response = self.client.post(
            reverse("ai_tools:semester_gpa"),
            {
                "subject_count": 2,
                "gp_1": "8",
                "credits_1": "4",
                "gp_2": "9",
                "credits_2": "4",
            },
        )
        self.assertContains(response, "8.5")
        self.assertContains(response, "Semester GPA")

    def test_semester_gpa_missing_subject_errors(self):
        response = self.client.post(
            reverse("ai_tools:semester_gpa"),
            {"subject_count": 2, "gp_1": "8", "credits_1": "4"},
        )
        form = response.context["form"]
        self.assertFalse(form.is_valid())
        self.assertTrue(form.non_field_errors())

    def test_overall_cgpa_calculation(self):
        response = self.client.post(
            reverse("ai_tools:overall_cgpa"),
            {
                "semester_count": 2,
                "sgpa_1": "8",
                "credits_1": "20",
                "sgpa_2": "9",
                "credits_2": "20",
            },
        )
        self.assertContains(response, "8.5")
        self.assertContains(response, "Cumulative CGPA")

    def test_target_cgpa_calculation(self):
        response = self.client.post(
            reverse("ai_tools:target_cgpa"),
            {
                "current_cgpa": "8",
                "credits_completed": "60",
                "target_cgpa_value": "8.5",
                "credits_remaining": "40",
            },
        )
        self.assertContains(response, "9.25")

    def test_no_login_required(self):
        for name in [
            "ai_tools:cgpa_to_percentage",
            "ai_tools:percentage_to_cgpa",
            "ai_tools:semester_gpa",
            "ai_tools:overall_cgpa",
            "ai_tools:target_cgpa",
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
