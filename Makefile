export UID := $(shell id -u)
export GID := $(shell id -g)
.PHONY: build test ingest themes videos up down
build: ; docker compose build
test: build
	docker compose run --rm --no-deps --entrypoint "" web python -m pytest -q -p no:cacheprovider /app/tests
ingest: build
	mkdir -p db && docker compose --profile ingest run --rm ingest
themes: build
	docker compose run --rm --no-deps --entrypoint "" web python -m usaidviz.ingest --themes-only --db /db/usaid.sqlite
videos: build
	docker compose run --rm --no-deps --entrypoint "" web python -m usaidviz.ingest --videos-only --db /db/usaid.sqlite --data /data
up: build
	docker compose up -d web && echo "http://127.0.0.1:8000"
down:  ; docker compose down
