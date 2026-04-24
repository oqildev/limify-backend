# Generated manually for multi-language titles/subtitles

from django.db import migrations, models


def migrate_single_to_multi(apps, schema_editor):
    """Convert existing title/subtitle to titles/subtitles JSON."""
    PromoCreative = apps.get_model("promotions", "PromoCreative")
    for obj in PromoCreative.objects.all():
        # Get old values (accessing via __dict__ since fields will be removed)
        old_title = getattr(obj, 'title', '') or ''
        old_subtitle = getattr(obj, 'subtitle', '') or ''
        old_locale = getattr(obj, 'locale', 'uz') or 'uz'
        
        # Set new JSON fields with the old locale as key
        obj.titles = {old_locale: old_title} if old_title else {"uz": ""}
        obj.subtitles = {old_locale: old_subtitle} if old_subtitle else {}
        obj.save(update_fields=["titles", "subtitles"])


def migrate_multi_to_single(apps, schema_editor):
    """Reverse: extract uz title/subtitle from JSON."""
    PromoCreative = apps.get_model("promotions", "PromoCreative")
    for obj in PromoCreative.objects.all():
        titles = obj.titles or {}
        subtitles = obj.subtitles or {}
        obj.title = titles.get("uz") or list(titles.values())[0] if titles else ""
        obj.subtitle = subtitles.get("uz") or ""
        obj.locale = "uz"
        obj.save(update_fields=["title", "subtitle", "locale"])


class Migration(migrations.Migration):

    dependencies = [
        ("promotions", "0002_promocampaign_amount_minor_uzs_and_more"),
    ]

    operations = [
        # Step 1: Add new JSON fields
        migrations.AddField(
            model_name="promocreative",
            name="titles",
            field=models.JSONField(default=dict, help_text="Titles per locale: {uz, ru, en}"),
        ),
        migrations.AddField(
            model_name="promocreative",
            name="subtitles",
            field=models.JSONField(blank=True, default=dict, help_text="Subtitles per locale: {uz, ru, en}"),
        ),
        
        # Step 2: Migrate data
        migrations.RunPython(migrate_single_to_multi, migrate_multi_to_single),
        
        # Step 3: Remove old fields
        migrations.RemoveField(
            model_name="promocreative",
            name="title",
        ),
        migrations.RemoveField(
            model_name="promocreative",
            name="subtitle",
        ),
        migrations.RemoveField(
            model_name="promocreative",
            name="locale",
        ),
        
        # Step 4: Update index (remove old, add new)
        migrations.RemoveIndex(
            model_name="promocreative",
            name="idx_promo_creative_pls",
        ),
        migrations.AddIndex(
            model_name="promocreative",
            index=models.Index(fields=["placement", "status"], name="idx_promo_creative_ps"),
        ),
    ]
