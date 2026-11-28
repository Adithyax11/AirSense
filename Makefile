.PHONY: up down reset psql check venv

venv:
	python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

up:
	docker compose up -d db

down:
	docker compose down

reset:
	docker compose down -v

psql:
	docker compose exec db psql -U $${POSTGRES_USER:-airsense} -d $${POSTGRES_DB:-airsense}

check:
	python -m scripts.check_setup