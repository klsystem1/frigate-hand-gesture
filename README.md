# Frigate Hand Gesture

A Docker-based hand-gesture recognition service for [Frigate NVR](https://github.com/blakeblackshear/frigate).

It combines Frigate person/face-recognition events with MediaPipe hand landmarks and publishes recognized gestures over MQTT. Home automation platforms such as openHAB and Home Assistant can consume those events and decide what to do.

**This service does not directly operate doors, gates, locks, or other actuators.** Keep actuation logic in your home-automation system and apply its own safety checks.

## Features

- Frigate MQTT event subscription (`frigate/events` by default)
- MediaPipe hand landmark detection from a Frigate camera snapshot
- Two example gestures:
  - open palm → `FRONTDOOR_OPEN`
  - fist → `GARAGE_TOGGLE`
- Optional allowlist based on Frigate face-recognition labels
- Hand-to-person association using the person's bounding box and a configurable head-area region
- Configurable gesture hold time, stability frames, cooldown and neutral re-arm period
- MQTT JSON event output, plus optional angle diagnostics
- Docker deployment
- Example integrations for openHAB and Home Assistant

## Architecture

```text
Frigate camera + face recognition
          |
          +---- MQTT: frigate/events
          |
          +---- snapshot HTTP API
                    |
             frigate-hand-gesture
             MediaPipe / OpenCV
                    |
             MQTT JSON events
                    |
          +---------+----------+
          |                    |
        openHAB          Home Assistant
          |                    |
       rules                automations
          +---------+----------+
                    |
          user-defined actions
```

## Requirements

- Frigate with MQTT enabled
- Face recognition enabled in Frigate if you want to use the person allowlist
- An MQTT broker reachable by this container
- Docker Engine and Docker Compose plugin
- A camera view where the hand and the recognized person are visible together

The supplied example uses Frigate's camera snapshot endpoint. Verify the endpoint from inside the container network before enabling automations.

## Quick start

1. Copy this repository to your server.
2. Create your local configuration:

   ```bash
   cp config/config.example.yml config/config.yml
   ```

3. Edit `config/config.yml`:
   - set the Frigate camera name
   - set the Frigate snapshot URL
   - set the MQTT broker host and credentials
   - add the exact Frigate face labels allowed to trigger gesture events
4. Start the service:

   ```bash
   docker compose up -d --build
   docker compose logs -f
   ```

5. Subscribe to the event topic and test recognition before connecting any actuator:

   ```bash
   mosquitto_sub -h YOUR_MQTT_HOST -t 'frigate-hand-gesture/#' -v
   ```

6. Configure openHAB or Home Assistant to consume the JSON event. Keep real door/gate control disabled until you have tested the events and your independent safety conditions.

## Configuration

All runtime settings live in `config/config.yml`. The example file documents each option. Do not commit your real configuration, face names, broker credentials, or private network details.

Important settings:

| Setting | Meaning |
|---|---|
| `frigate.camera` | Camera name used in Frigate events |
| `frigate.snapshot_url` | URL returning the camera's latest image |
| `frigate.mqtt_topic` | Frigate event topic |
| `mqtt.host` / `mqtt.port` | MQTT broker |
| `mqtt.event_topic` | Published gesture event topic |
| `recognition.allowed_persons` | Exact Frigate face labels allowed to trigger |
| `recognition.min_face_score` | Minimum Frigate face-recognition score |
| `gesture.hold_seconds` | How long a gesture must remain recognized |
| `gesture.neutral_seconds` | Neutral time required before re-arming |

An empty `allowed_persons` list denies all recognized people. This is intentional fail-closed behavior.

## MQTT output

The service publishes JSON to the configured `mqtt.event_topic`.

Example:

```json
{
  "schema": "frigate-hand-gesture/v1",
  "event": "gesture_detected",
  "person": "ExamplePerson",
  "person_score": 0.987,
  "camera": "garage",
  "gesture": "FIST",
  "action": "GARAGE_TOGGLE",
  "finger_angles": [12, 18, 24, 31],
  "timestamp": 1790000000.123
}
```

The `action` field is an intent label, not a command to an actuator. The home-automation system decides whether it is safe and appropriate to act.

Angle diagnostics are published to `mqtt.diagnostics_topic` when enabled. Diagnostics are not gesture events.

## Security and safety

- Do not expose the MQTT broker or Frigate API directly to the public internet.
- Use MQTT authentication and ACLs; grant this service publish/subscribe permissions only for required topics.
- Keep `config/config.yml` out of Git.
- Use a strict face allowlist. Do not use an empty allowlist as an “allow everyone” setting.
- Require independent checks in openHAB/Home Assistant before operating physical devices.
- Consider a separate confirmation or presence condition for unlocking a door.
- Test with actuator commands disconnected first.
- This is a hobby project, not a certified access-control or safety system.
- Face recognition and gesture recognition can produce false positives and false negatives. Never rely on them as the sole protection for access to a property.
- Observe local laws and privacy obligations when processing camera images and biometric identifiers.

## Troubleshooting

- **No person association:** check that Frigate MQTT events include a recognized `sub_label`, that the label is on the allowlist, and that the hand is within the configured head-area region of the person's bounding box.
- **No image:** test `frigate.snapshot_url` from inside the container.
- **Unstable fist recognition:** hand orientation matters. In the reference setup, the fist was most reliably recognized when the fingernails were not visible and the hand was held higher, near head height.
- **No MQTT event:** check broker connectivity, topic ACLs and container logs.
- **Repeated events:** increase `neutral_seconds` or `cooldown_seconds`; also implement duplicate protection in your home-automation rules.

## Development

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m compileall src
```

The project is intentionally configurable rather than tied to one user's camera, broker, person names, or openHAB items.

## License

MIT. See [LICENSE](LICENSE).
