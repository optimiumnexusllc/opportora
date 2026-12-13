.PHONY: install test lint run demo captures migrate migration veille sources vendor
PY ?= python

install:      ## dépendances de développement
	$(PY) -m pip install -r requirements-dev.txt
test:         ## tests automatiques
	$(PY) -m pytest -q
lint:         ## contrôle du code
	ruff check .
run:          ## serveur local sur http://localhost:8000
	uvicorn app.main:app --reload
demo:         ## données de démonstration (demo@opportora.com / Demo-Opportora-2027)
	$(PY) -m scripts.seed_demo
captures:     ## régénère les captures d'écran de la documentation (docs/captures)
	$(PY) -m pip install -q playwright && $(PY) -m playwright install chromium
	$(PY) -m scripts.captures $(if $(only),--only $(only),)
migrate:      ## applique les migrations
	alembic upgrade head
migration:    ## crée une migration après modification des modèles : make migration m="ajout colonne"
	alembic revision --autogenerate -m "$(m)"
veille:       ## lance une veille complète (ou : make veille s="bceao za-etenders")
	$(PY) -m app.pipeline $(s)
sources:      ## contrôle de santé des portails
	$(PY) -m app.check_sources $(s)
vendor:       ## clone Browser-Use et DeerFlow aux versions testées
	./scripts/bootstrap_vendor.sh
