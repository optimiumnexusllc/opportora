.PHONY: install lock test e2e lint run demo captures migrate migration veille sources vendor
PY ?= python

install:      ## dépendances (versions verrouillées) et outils de développement
	$(PY) -m pip install --require-hashes -r requirements.lock
	$(PY) -m pip install -r requirements-dev.txt
lock:         ## recalcule les fichiers verrouillés après une modification de requirements*.txt
	$(PY) -m pip install -q uv
	uv pip compile requirements.txt --universal --python-version 3.12 --generate-hashes --no-header -o requirements.lock
	uv pip compile requirements.txt requirements-agents.txt --universal --python-version 3.12 --generate-hashes --no-header -o requirements-agents.lock
test:         ## tests automatiques
	$(PY) -m pytest -q
e2e:          ## parcours dans un vrai navigateur (Chromium) : client, admin, marque blanche, téléphone
	$(PY) -m playwright install chromium
	$(PY) -m pytest e2e -q
lint:         ## contrôle du code
	ruff check .
run:          ## serveur local sur http://localhost:8000
	uvicorn app.main:app --reload
demo:         ## données de démonstration (demo@opportora.com / Demo-Opportora-2027)
	$(PY) -m scripts.seed_demo
captures:     ## régénère les captures d'écran de la documentation (docs/captures)
	$(PY) -m playwright install chromium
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
