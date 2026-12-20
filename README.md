# Frigate Hand Gesture

Docker-based hand gesture recognition using Frigate, MediaPipe, OpenCV and MQTT.

## Gestures

- OPEN (open palm): FRONTDOOR_OPEN
- FIST (closed fist): GARAGE_TOGGLE

The service publishes MQTT messages only. It does not directly operate doors, gates or locks. Implement independent safety checks in your home automation system.

## Features

- Frigate MQTT event subscription
- Camera snapshot processing
- MediaPipe hand landmark recognition
- Association with Frigate face-recognition events
- Explicit face allowlist; an empty allowlist denies everyone
- 20-second face authorization validity after the latest successful recognition
- Gesture hold, stability, cooldown and neutral re-arm handling
- LIVE command messages and ANGLE diagnostics over MQTT

## Requirements

- Frigate with MQTT and face recognition enabled
- MQTT broker reachable from the container
- Docker Engine and Docker Compose
- Camera view with visible face and hand

## Installation

1. Clone this repository and enter its directory.
2. Copy the environment template: cp .env.example .env
3. Edit .env and set ALLOWED_PERSONS to exact Frigate face labels, separated by commas.
4. Check the Docker network and Frigate snapshot URL.
5. Start: docker compose up -d --build
6. Logs: docker compose logs -f handgesture

## Environment variables

- FRIGATE_IMAGE_URL: snapshot URL; default http://frigate:5000/api/garage/latest.jpg
- FRIGATE_CAMERA: camera name; default garage
- FRIGATE_MQTT_TOPIC: Frigate event topic; default frigate/events
- MQTT_HOST: broker hostname; default mosquitto
- MQTT_PORT: broker port; default 1883
- MQTT_COMMAND_TOPIC: output topic; default handgesture/test
- ALLOWED_PERSONS: comma-separated authorized face labels; empty means nobody is authorized

## MQTT format

Gesture message:
LIVE|person|score|gesture|action|timestamp|angles

Example:
LIVE|Person1|0.9812|OPEN|FRONTDOOR_OPEN|1797772188.123|179,180,178,180

Diagnostic message:
ANGLE|angle1,angle2,angle3,angle4

## Security

- Never commit .env or personal face labels.
- Keep Frigate and MQTT on trusted networks.
- Use MQTT authentication and topic ACLs.
- Do not expose door control directly to MQTT without independent safety checks.
- Test with physical actuators disconnected.
- This project is not a certified access-control system.

## Development

Create a virtual environment, install requirements.txt and run python3 -m py_compile src/handlive.py.

## License

MIT. See LICENSE.
