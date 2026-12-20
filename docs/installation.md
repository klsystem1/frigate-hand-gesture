# Installation notes

## Docker networks

The supplied Compose file assumes two existing external Docker networks named `frigate_default` and `mosquitto_default`. Your installation may use different names. Check with:

```bash
docker network ls
```

Edit the network names in `docker-compose.yml` to match your environment.

## Configuration

```bash
cp config/config.example.yml config/config.yml
nano config/config.yml
```

Use the camera name exactly as it appears in Frigate. The snapshot URL must be reachable from the service container. The allowlist must contain the exact face-recognition labels emitted by Frigate.

## Start

```bash
docker compose up -d --build
docker compose logs -f frigate-hand-gesture
```

## Test MQTT without controlling devices

```bash
mosquitto_sub -h YOUR_MQTT_HOST -t 'frigate-hand-gesture/#' -v
```

Check that a valid gesture produces a JSON event. Connect home-automation rules only after testing the event stream.
