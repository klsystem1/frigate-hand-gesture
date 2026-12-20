# Security checklist

- Keep the service, Frigate and MQTT broker on trusted internal networks.
- Enable MQTT username/password and topic ACLs.
- Give the service subscribe rights only to the required Frigate event topic and publish rights only to its own event/diagnostic topics.
- Do not publish camera snapshots, face images, face embeddings or personal identifiers to public brokers.
- Keep the local config file untracked.
- Treat face labels and scores as untrusted signals, not proof of identity.
- Require a separate safety layer in the home-automation platform.
- For door unlocking, consider a second factor, local presence, time restrictions and manual override.
- Never bypass the gate/door manufacturer's safety devices.
- Test with physical actuator commands disconnected.
