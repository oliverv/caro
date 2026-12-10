#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

MODE="docker"
if [ "$1" = "--local" ]; then
    MODE="local"
elif [ "$1" = "--health-only" ]; then
    MODE="health"
fi

check_memlord() {
    echo "Verifying Memlord service on :8005..."
    if curl -s -f http://127.0.0.1:8005/health > /dev/null; then
        echo "✅ Memlord is healthy on :8005."
    else
        echo "⚠️ Warning: Memlord on :8005 did not respond. (Is it running?)"
    fi
}

if [ "$MODE" = "health" ]; then
    check_memlord
    
    echo "Verifying Carolina Dashboard on :8090..."
    if curl -s -f http://127.0.0.1:8090/health > /dev/null; then
        echo "✅ Carolina Dashboard is healthy on :8090."
    else
        echo "❌ Carolina Dashboard on :8090 is not responding."
        exit 1
    fi
    exit 0
fi

if [ "$MODE" = "local" ]; then
    echo "Starting locally using poetry & uvicorn..."
    poetry install
    poetry run uvicorn app.main:app --host 0.0.0.0 --port 8090 --reload
else
    echo "Building and starting via Docker Compose..."
    
    # Ensure data dir exists
    mkdir -p data
    
    docker-compose build --no-cache
    docker-compose up -d
    
    echo "Waiting for health check..."
    sleep 5
    check_memlord
    
    echo "Dashboard started on http://127.0.0.1:8090"
fi
