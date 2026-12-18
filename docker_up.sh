#!/bin/bash
# Levanta Docker Compose desde el directorio del proyecto.
# Llamado por iniciar_todo.bat via: wsl bash docker_up.sh
set -e
cd "$(dirname "$(realpath "$0")")"
docker compose up -d --build
