#!/usr/bin/with-contenv bashio
export MQTT_HOST=$(bashio::services mqtt "host")
export MQTT_PORT=$(bashio::services mqtt "port")
export MQTT_USER=$(bashio::services mqtt "username")
export MQTT_PASS=$(bashio::services mqtt "password")
export SERIAL_PORT=$(bashio::config 'serial_port')
export READ_ONLY=$(bashio::config 'read_only')
bashio::log.info "Starting Pelican AC bridge on ${SERIAL_PORT}"
exec python3 -u /pelican.py
