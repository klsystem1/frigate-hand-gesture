# Security checklist

- Keep the service, Frigate and MQTT broker on trusted internal networks.
- Enable MQTT username/password and topic ACLs.
- Give the service subscribe rights only to the required Frigate event topic.
- Give the service publish rights only to its configured MQTT command topic.
- Never commit .env. It may contain personal face labels or broker credentials.
- Do not publish camera snapshots, face images, face embeddings or personal identifiers to public brokers.
- Treat face labels and scores as untrusted signals, not proof of identity.
- Use an explicit ALLOWED_PERSONS allowlist. An empty allowlist denies everyone.
- Require a separate safety layer in the home-automation platform.
- For door unlocking, consider a second factor, local presence, time restrictions and manual override.
- Never bypass the gate or door manufacturer safety devices.
- Test with physical actuator commands disconnected.
- This project is not a certified access-control system.
