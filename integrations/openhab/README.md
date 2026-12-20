# openHAB example

The service publishes JSON events to `frigate-hand-gesture/events`. Configure an MQTT Thing/channel subscribed to that topic and use a rule to parse the JSON.

Do not copy a rule that directly operates a real door or gate without adapting it to your own Items, safety interlocks, authorization and risk assessment.

A minimal JS Scripting rule can log received events:

```javascript
const payload = event.itemState.toString();
const data = JSON.parse(payload);

if (data.schema !== "frigate-hand-gesture/v1" ||
    data.event !== "gesture_detected") {
  return;
}

console.info(`Gesture ${data.gesture} from ${data.person}: ${data.action}`);
```

This is an event-consumption example only. Add your own explicit checks before sending any actuator command.
