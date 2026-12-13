#!/bin/sh
# Source into a new shell for a disposable simulation.
export INFLUX_PASSWORD="$(openssl rand -hex 20)"
export GRAFANA_PASSWORD="$(openssl rand -hex 20)"
export ECU_API_TOKEN="$(openssl rand -hex 32)"
export INFLUX_TOKEN="$(openssl rand -hex 32)"
