# Installation

## Requirements

- Docker Engine and Docker Compose
- Frigate with MQTT and face recognition enabled
- An MQTT broker reachable from the container
- A Docker network named mosquitto_default, or the network configured in docker-compose.yml

## Configuration

Clone the repository and enter its directory.

Create the environment file:

    cp .env.example .env

Edit .env and configure:

- FRIGATE_IMAGE_URL: Frigate snapshot URL
- FRIGATE_CAMERA: camera name in Frigate
- FRIGATE_MQTT_TOPIC: Frigate event topic
- MQTT_HOST and MQTT_PORT: broker connection
- MQTT_COMMAND_TOPIC: output topic
- ALLOWED_PERSONS: comma-separated exact Frigate face labels

An empty ALLOWED_PERSONS value denies everyone.

The default snapshot URL is http://frigate:5000/api/garage/latest.jpg. Make sure the hostname and Docker network are correct for your installation.

## Start

    docker compose up -d --build

View logs:

    docker compose logs -f handgesture

## Test MQTT

Subscribe to the configured output topic, for example:

    mosquitto_sub -h YOUR_MQTT_HOST -t handgesture/test -v

Gesture messages use the LIVE pipe-separated format. Diagnostic messages start with ANGLE.

Test with physical actuators disconnected. Only connect home automation actions after verifying the messages and adding independent safety checks.
