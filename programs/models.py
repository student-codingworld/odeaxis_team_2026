"""Program catalogue: Branch taxonomy and reusable Programs.

Seasonal variations (summer/winter) belong to campaigns and batches
(Phase 4), never to separate Program objects.
"""
from django.db import models
from django.utils.text import slugify


class Branch(models.Model):
    """Academic branch / department taxonomy (e.g. CSE, IT, ECE)."""

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "branch"
        verbose_name_plural = "branches"

    def __str__(self):
        return f"{self.code} - {self.name}"

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)


class Program(models.Model):
    """A reusable CodeAxis program (one per technology track)."""

    class Difficulty(models.TextChoices):
        EASY = "EASY", "Easy"
        MEDIUM = "MEDIUM", "Medium"
        HARD = "HARD", "Hard"

    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    program_code = models.CharField(max_length=30, unique=True)
    short_description = models.CharField(max_length=250)
    full_description = models.TextField(blank=True)
    duration_text = models.CharField(max_length=50, help_text='e.g. "8 weeks"')
    duration_weeks = models.PositiveIntegerField()
    thumbnail = models.ImageField(
        upload_to="programs/thumbnails/", blank=True, null=True
    )
    banner = models.ImageField(upload_to="programs/banners/", blank=True, null=True)
    eligibility = models.TextField(blank=True)
    prerequisites = models.TextField(blank=True)
    learning_outcomes = models.TextField(blank=True)
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name="programs",
    )
    difficulty = models.CharField(
        max_length=10,
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
    )
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "program"
        verbose_name_plural = "programs"

    def __str__(self):
        return f"{self.program_code} - {self.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:150] or "program"
            slug = base
            counter = 2
            while Program.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)
