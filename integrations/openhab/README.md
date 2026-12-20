# openHAB integration

The service publishes pipe-separated MQTT messages to the topic handgesture/test by default. Configure MQTT_COMMAND_TOPIC to change it.

## LIVE messages

Format:
LIVE|person|score|gesture|action|timestamp|angles

Example:
LIVE|Person1|0.9812|OPEN|FRONTDOOR_OPEN|1797772188.123|179,180,178,180

Actions:
- FRONTDOOR_OPEN: open the front door
- GARAGE_TOGGLE: toggle the garage door

## ANGLE diagnostics

Format:
ANGLE|angle1,angle2,angle3,angle4

Diagnostic messages must never trigger door actions.

## Integration

Subscribe an openHAB MQTT channel to the configured output topic. Parse the payload by splitting it at the pipe character. Check that the first field is LIVE before processing a command.

Field positions:
- 0: message type
- 1: recognized person
- 2: face score
- 3: gesture
- 4: action
- 5: timestamp
- 6: finger angles

Only process FRONTDOOR_OPEN with OPEN and GARAGE_TOGGLE with FIST. Add independent authorization and safety checks in openHAB before operating physical devices.

The MQTT service only publishes commands. It does not directly operate doors.
