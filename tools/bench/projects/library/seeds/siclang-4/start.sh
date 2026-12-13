#!/bin/sh
cd "$(dirname "$0")"
export DATA_FILE="${DATA_FILE:-./library.data}"
exec python3 native/python/server.py
