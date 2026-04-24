.PHONY: up down logs shell makemigrations migrate createsuperuser seed test fmt lint build

# --- Demo seed variables (override via: make seed STUDENT_PHONE=+99899... PASSWORD=...) ---
STUDENT_PHONE ?= +998990865779
PASSWORD      ?= coder777999
# Primary demo tutor (for chat + tutor dashboard)
TUTOR_PHONE   ?= +998900000001
# Public listing tutors for student demo subscriptions
TUTOR1_PHONE  ?= +998900000011
TUTOR2_PHONE  ?= +998900000012
STUDENT2_PHONE ?= +998900000003

up:
	docker compose up -d --build

down:
	docker compose down -v

logs:
	docker compose logs -f --tail=200

shell:
	docker compose exec web python manage.py shell

makemigrations:
	docker compose exec web python manage.py makemigrations

migrate:
	docker compose exec web python manage.py migrate

createsuperuser:
	docker compose exec web python manage.py createsuperuser

seed:
	# End-to-end demo data: monthly courses + subscriptions,
	# a short conversation, and an SMS log so dashboards are populated.
	# Phones can be overridden via make vars above.
	@echo "Seeding demo data (student: $(STUDENT_PHONE), tutor: $(TUTOR_PHONE)) ..."
	# 1) Tutor demo (one tutor, student + student2) with course + subscriptions
	docker compose exec web python manage.py seed_course_subscriptions_demo --tutor-phone $(TUTOR_PHONE) --student-phone $(STUDENT_PHONE) --student2-phone $(STUDENT2_PHONE) --password $(PASSWORD) --reset
	# 2) Student demo (two more tutors) -> additional courses/subscriptions for the same student
	docker compose exec web python manage.py seed_course_subscriptions_demo --student-phone $(STUDENT_PHONE) --tutor1-phone $(TUTOR1_PHONE) --tutor2-phone $(TUTOR2_PHONE) --password $(PASSWORD)
	# 3) Seed a few chat messages between the student and the primary demo tutor
	docker compose exec web python manage.py seed_demo_messages --student-phone $(STUDENT_PHONE) --tutor-phone $(TUTOR_PHONE)
	# 4) Seed an SMS so notifications block is never empty
	docker compose exec web python manage.py seed_demo_sms --phone $(STUDENT_PHONE) --count 1
	@echo "Demo seed complete."

test:
	docker compose exec web pytest -q

fmt:
	docker compose exec web black .
	docker compose exec web isort .

lint:
	docker compose exec web ruff check .
	# mypy va banditni keyinroq qo‘shamiz

build:
	docker compose build --no-cache
