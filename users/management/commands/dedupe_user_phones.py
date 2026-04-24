from __future__ import annotations

from collections import defaultdict

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from users.models import normalize_e164


User = get_user_model()


def _safe_normalize(raw: str) -> str | None:
    try:
        return normalize_e164(raw)
    except Exception:  # noqa: BLE001
        return None


class Command(BaseCommand):
    help = (
        "Report and optionally fix duplicate logical phone numbers (stored in different formats).\n\n"
        "Examples:\n"
        "  python manage.py dedupe_user_phones --report\n"
        "  python manage.py dedupe_user_phones --normalize-only --apply\n"
        "  python manage.py dedupe_user_phones --merge --apply --primary-strategy=most_related\n"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--report",
            action="store_true",
            help="Print duplicates and normalization candidates (default behavior).",
        )
        parser.add_argument(
            "--normalize-only",
            action="store_true",
            help=(
                "Only normalize phones where it is safe (no other user already owns the canonical E.164 phone). "
                "Does NOT merge users."
            ),
        )
        parser.add_argument(
            "--merge",
            action="store_true",
            help=(
                "Attempt to merge duplicate users that share the same normalized phone. "
                "Requires --apply. One-to-one conflicts abort a group."
            ),
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Actually write changes (otherwise dry-run).",
        )
        parser.add_argument(
            "--phone",
            type=str,
            default=None,
            help="Limit to a specific phone (any format).",
        )
        parser.add_argument(
            "--primary-strategy",
            type=str,
            choices=["oldest", "newest", "most_related"],
            default="most_related",
            help="How to choose the primary user when merging (default: most_related).",
        )

    def handle(self, *args, **options):
        apply = bool(options["apply"])
        normalize_only = bool(options["normalize_only"])
        merge = bool(options["merge"])
        primary_strategy = options["primary_strategy"]

        phone_limit_raw = options.get("phone")
        phone_limit_norm = _safe_normalize(phone_limit_raw) if phone_limit_raw else None

        if not (options["report"] or normalize_only or merge):
            # Default: report
            options["report"] = True

        users_qs = User.objects.all().only("id", "phone", "email", "date_joined")
        if phone_limit_raw:
            # best-effort filter: scan only matching normalized group
            if not phone_limit_norm:
                self.stderr.write(self.style.ERROR("Invalid --phone value"))
                return
            # cannot filter by normalized in DB safely; filter in-memory via scan

        # Build groups
        by_norm: dict[str, list] = defaultdict(list)
        invalid: list[tuple[int, str]] = []
        for u in users_qs.iterator():
            norm = _safe_normalize(getattr(u, "phone", ""))
            if not norm:
                invalid.append((u.id, u.phone))
                continue
            if phone_limit_norm and norm != phone_limit_norm:
                continue
            by_norm[norm].append(u)

        duplicates = {k: v for k, v in by_norm.items() if len(v) > 1}

        if options["report"]:
            self._print_report(duplicates=duplicates, invalid=invalid)

        if normalize_only:
            self._normalize_only(by_norm=by_norm, apply=apply)

        if merge:
            if not apply:
                self.stderr.write(self.style.ERROR("--merge requires --apply (dry-run would be misleading)."))
                return
            self._merge_duplicates(duplicates=duplicates, primary_strategy=primary_strategy)

    def _print_report(self, *, duplicates: dict[str, list], invalid: list[tuple[int, str]]):
        if invalid:
            self.stdout.write(self.style.WARNING("Invalid phone rows:"))
            for uid, phone in invalid:
                self.stdout.write(f"  - user_id={uid} phone={phone!r}")

        if not duplicates:
            self.stdout.write(self.style.SUCCESS("No duplicate normalized phones found."))
            return

        self.stdout.write(self.style.WARNING(f"Duplicate normalized phones: {len(duplicates)}"))
        for norm, users in sorted(duplicates.items(), key=lambda kv: kv[0]):
            self.stdout.write(f"\n{norm} -> {len(users)} users")
            for u in sorted(users, key=lambda x: x.id):
                self.stdout.write(
                    f"  - id={u.id} phone={u.phone!r} email={getattr(u, 'email', None)!r} date_joined={getattr(u, 'date_joined', None)}"
                )

        self.stdout.write(
            "\nNOTE: Duplicates typically come from legacy phone formats (e.g. '998..' vs '+998..'). "
            "Use --normalize-only --apply to fix non-conflicting rows, or --merge --apply to merge duplicates."
        )

    def _normalize_only(self, *, by_norm: dict[str, list], apply: bool):
        # Normalize users that are the only row in their normalized group
        # AND their stored phone is not canonical.
        changed = 0
        skipped = 0

        for norm, users in by_norm.items():
            if len(users) != 1:
                continue
            u = users[0]
            if u.phone == norm:
                continue
            if not apply:
                self.stdout.write(f"DRY-RUN normalize user_id={u.id} {u.phone!r} -> {norm}")
                changed += 1
                continue
            try:
                u.phone = norm
                u.save(update_fields=["phone"])
                self.stdout.write(self.style.SUCCESS(f"Normalized user_id={u.id} {u.phone!r}"))
                changed += 1
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(self.style.ERROR(f"Failed normalize user_id={u.id}: {exc}"))
                skipped += 1

        if not apply:
            self.stdout.write(self.style.WARNING(f"DRY-RUN would normalize {changed} users"))
        else:
            self.stdout.write(self.style.SUCCESS(f"Normalized {changed} users (skipped {skipped})"))

    def _merge_duplicates(self, *, duplicates: dict[str, list], primary_strategy: str):
        if not duplicates:
            self.stdout.write(self.style.SUCCESS("No duplicates to merge."))
            return

        # Build relationship graph once (models/fields pointing to User)
        user_model = User
        rel_fields: list[tuple[type, str, str]] = []
        # tuple: (model, field_name, rel_type)
        for model in apps.get_models():
            for field in model._meta.get_fields():
                if not getattr(field, "is_relation", False):
                    continue
                if getattr(field, "related_model", None) is not user_model:
                    continue
                # Skip reverse relations
                if field.auto_created and not field.concrete:
                    continue
                if getattr(field, "many_to_one", False):
                    rel_fields.append((model, field.name, "fk"))
                elif getattr(field, "one_to_one", False):
                    rel_fields.append((model, field.name, "o2o"))

        for norm, users in sorted(duplicates.items(), key=lambda kv: kv[0]):
            self.stdout.write(self.style.MIGRATE_HEADING(f"Merging phone group {norm} ({len(users)} users)"))
            with transaction.atomic():
                primary = self._choose_primary(users, strategy=primary_strategy, rel_fields=rel_fields)
                others = [u for u in users if u.id != primary.id]

                # First, ensure primary has canonical phone
                if primary.phone != norm:
                    # If some other user already owns norm, we will delete them during merge.
                    primary.phone = norm
                    primary.save(update_fields=["phone"])

                for secondary in others:
                    self._merge_user(primary=primary, secondary=secondary, rel_fields=rel_fields)

    def _choose_primary(self, users, *, strategy: str, rel_fields):
        if strategy == "oldest":
            return sorted(users, key=lambda u: (u.date_joined or 0, u.id))[0]
        if strategy == "newest":
            return sorted(users, key=lambda u: (u.date_joined or 0, u.id), reverse=True)[0]

        # most_related: count related objects across FK/O2O
        def score(u):
            cnt = 0
            for model, field_name, rel_type in rel_fields:
                if rel_type == "fk":
                    cnt += model.objects.filter(**{field_name: u}).count()
                elif rel_type == "o2o":
                    cnt += 1 if model.objects.filter(**{field_name: u}).exists() else 0
            return (cnt, -(u.id))

        return sorted(users, key=score, reverse=True)[0]

    def _merge_user(self, *, primary, secondary, rel_fields):
        self.stdout.write(f"  Merge secondary id={secondary.id} phone={secondary.phone!r} -> primary id={primary.id}")

        # Reassign relations
        for model, field_name, rel_type in rel_fields:
            if rel_type == "fk":
                updated = model.objects.filter(**{field_name: secondary}).update(**{field_name: primary})
                if updated:
                    self.stdout.write(f"    - moved {updated} {model._meta.label}.{field_name}")
            else:  # one-to-one
                has_secondary = model.objects.filter(**{field_name: secondary}).exists()
                if not has_secondary:
                    continue
                has_primary = model.objects.filter(**{field_name: primary}).exists()
                if has_primary:
                    # Conflict: cannot have two one-to-one rows
                    raise RuntimeError(
                        f"One-to-one conflict on {model._meta.label}.{field_name}: both primary and secondary have rows"
                    )
                model.objects.filter(**{field_name: secondary}).update(**{field_name: primary})
                self.stdout.write(f"    - moved 1 {model._meta.label}.{field_name} (o2o)")

        # Finally delete secondary
        secondary.delete()
        self.stdout.write(self.style.SUCCESS(f"    - deleted secondary user_id={secondary.id}"))
