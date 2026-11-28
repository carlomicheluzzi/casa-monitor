#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec '.local/casa-control/venv312/bin/python3' -m casa_control.server
