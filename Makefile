.PHONY: whisper-install whisper-start whisper-stop whisper-log whisper-status \
       up down logs dev start-all

# Whisper service management
whisper-install:
	cd whisper_service && uv sync
	cp homebrew/com.fact-check.whisper.plist ~/Library/LaunchAgents/

whisper-start:
	launchctl load ~/Library/LaunchAgents/com.fact-check.whisper.plist

whisper-stop:
	launchctl unload ~/Library/LaunchAgents/com.fact-check.whisper.plist

whisper-log:
	tail -f /tmp/fact-check-whisper.log

whisper-status:
	curl -s http://localhost:8001/health | python3 -m json.tool

# Gateway service management
up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f

# Start everything
start-all: whisper-start up

# Development mode (no Docker)
dev:
	uv run uvicorn backend.main:app --reload --port 8000
