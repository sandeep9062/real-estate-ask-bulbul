#!/bin/sh
ollama serve &
until ollama list >/dev/null 2>&1; do sleep 1; done
ollama pull "${CHAT_MODEL:-qwen3:8b}"
ollama pull "${EMBED_MODEL:-bge-m3}"
wait