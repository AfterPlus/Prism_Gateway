.PHONY: up down validate migrate seed test smoke load eval-routing
up:           ; docker compose up -d
down:         ; docker compose down
validate:     ; python scripts/validate_pack.py
migrate:      ; cd gateway && alembic upgrade head
seed:         ; cd gateway && python -m app.cli seed
test:         ; cd gateway && pytest -q ../tests
smoke:        ; python scripts/smoke_test.py --url http://localhost:8080 --key prism-sk-search-1a2b3c --model fast
load:         ; python scripts/load_test.py --url http://localhost:8080 --key prism-sk-free-7g8h9i --model fast --requests 30 --concurrency 10 --rpm-limit 10
eval-routing: ; cd gateway && python -m app.routing.eval ../data/routing_eval.jsonl
