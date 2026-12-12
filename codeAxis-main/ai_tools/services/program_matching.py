"""Match analyzer skill gaps to real, configured CodeAxis programs.

Never invents programs, prices, discounts or partnerships. Reads only
active ``programs.Program`` rows; falls back to free next steps when
nothing matches.
"""
from __future__ import annotations

from django.urls import reverse


def recommend_programs(role_profile: dict, missing_skills: list[str]) -> list[dict]:
    """Return up to 3 active programs whose text matches role keywords.

    Each result is a display dict with the program's real name, slug URL
    and a reason tied to the student's gaps. Prices/offers are never
    fabricated here - the program detail page shows configured pricing.
    """
    from programs.models import Program

    keywords = set(role_profile.get("program_keywords") or [])
    keywords.update(skill.replace(" ", "-") for skill in missing_skills)
    keywords.update(missing_skills)

    programs = Program.objects.filter(is_active=True).only(
        "name", "slug", "short_description", "learning_outcomes", "duration_text"
    )

    scored: list[tuple[int, object, str]] = []
    for program in programs:
        haystack = " ".join(
            [
                program.name or "",
                program.short_description or "",
                program.learning_outcomes or "",
                program.slug or "",
            ]
        ).lower()
        hits = [kw for kw in keywords if kw and kw.lower() in haystack]
        if not hits:
            continue
        reason_bits = []
        if missing_skills:
            overlapping = [s for s in missing_skills if s.lower() in haystack]
            if overlapping:
                reason_bits.append(
                    "covers skills you have not yet demonstrated: "
                    + ", ".join(overlapping[:4])
                )
        if not reason_bits:
            reason_bits.append(
                "aligns with your target role (" + role_profile["label"] + ")"
            )
        scored.append(
            (
                len(hits),
                program,
                "This program " + " and ".join(reason_bits) + ".",
            )
        )

    scored.sort(key=lambda item: (-item[0], item[1].name))
    results: list[dict] = []
    for _, program, reason in scored[:3]:
        results.append(
            {
                "name": program.name,
                "slug": program.slug,
                "url": reverse("core:program_detail", args=[program.slug]),
                "short_description": program.short_description,
                "duration_text": program.duration_text,
                "reason": reason,
            }
        )
    return results


FREE_NEXT_STEPS = [
    "Rebuild one tutorial project without following it step-by-step and "
    "write a README that explains your decisions.",
    "Complete a small end-to-end project that uses the missing skills and "
    "deploy it publicly.",
    "Practise mock interviews or timed coding questions focused on your "
    "target role.",
    "Document two past projects with the problem, your approach, "
    "technologies and measurable outcome.",
]
