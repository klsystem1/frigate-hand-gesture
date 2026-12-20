import os
import cv2
import mediapipe as mp
import requests
import numpy as np
import math
import time
import json
import threading
import paho.mqtt.client as mqtt


_original_print = print

def print(*args, **kwargs):
    _original_print(
        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "|",
        *args,
        **kwargs
    )

URL = os.getenv("FRIGATE_IMAGE_URL", "http://frigate:5000/api/garage/latest.jpg")
MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_TOPIC = os.getenv("FRIGATE_MQTT_TOPIC", "frigate/events")

INTERVAL = 0.5
OPEN_ANGLE = 150
FIST_ANGLE = 75
HOLD_TIME = 2.0
MAX_EVENT_AGE = 8.0
FACE_AUTH_VALID_TIME = 20.0
AUTH_WAIT_TIME = 20.0
MIN_FACE_SCORE = 0.80
GESTURE_COOLDOWN = 2.0
STABILITY_FRAMES = 2
NEUTRAL_TIME = 1.0

ALLOWED = set(filter(None, os.getenv("ALLOWED_PERSONS", "").split(",")))

people = {}
raw_people = {}
lock = threading.Lock()
last_angle_debug = 0.0

def angle(a, b, c):
    v1 = np.array([a.x-b.x, a.y-b.y])
    v2 = np.array([c.x-b.x, c.y-b.y])
    cos = np.dot(v1, v2) / (
        np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-8
    )
    return math.degrees(math.acos(np.clip(cos, -1, 1)))

def on_connect(client, userdata, flags, reason_code, properties):
    print("Frigate MQTT verbunden:", reason_code, flush=True)
    client.subscribe(MQTT_TOPIC)

def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload)
        event_type = data.get("type")
        a = data.get("after", {})

        if a.get("camera") != os.getenv("FRIGATE_CAMERA", "garage") or a.get("label") != "person":
            return

        event_id = a.get("id")
        if not event_id:
            return

        if event_type == "end":
            with lock:
                people.pop(event_id, None)
                raw_people.pop(event_id, None)
            return

        box = a.get("box")
        if not isinstance(box, list) or len(box) != 4:
            return
        if a.get("false_positive") is True:
            return

        with lock:
            raw_people[event_id] = {
                "box": box,
                "time": time.time()
            }

        sub = a.get("sub_label")
        if not isinstance(sub, list) or len(sub) < 2:
            print(
                "FRIGATE_PERSON_OHNE_GESICHT:",
                json.dumps({
                    "event": event_type,
                    "id": event_id,
                    "sub_label": sub,
                    "box": a.get("box"),
                    "false_positive": a.get("false_positive"),
                    "score": a.get("score"),
                    "top_score": a.get("top_score")
                }, ensure_ascii=False),
                flush=True
            )
            return

        name = sub[0]
        score = sub[1]
        box = a.get("box")

        if name not in ALLOWED or not isinstance(box, list) or len(box) != 4:
            return

        if not isinstance(score, (int, float)) or score < MIN_FACE_SCORE:
            return

        if a.get("false_positive") is True:
            return

        with lock:
            people[event_id] = {
                "name": name,
                "score": score,
                "box": box,
                "time": time.time()
            }

        print(
            f"FRIGATE_GESICHT_OK: {name} | Score: {score:.3f} | Box: {box}",
            flush=True
        )

    except Exception as e:
        print("MQTT-Auswertefehler:", e, flush=True)

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect = on_connect
client.on_message = on_message

print("\n=== FRIGATE HANDGESTEN LIVE ===")
print("OFFENE HAND = HAUSTUER")
print("FAUST       = GARAGE")
print("Nur freigegebene Personen und eindeutige Zuordnung.")
print("LIVE-Betrieb - Schaltbefehle aktiv!")
print("Beenden mit STRG+C\n", flush=True)

client.connect(MQTT_HOST, int(os.getenv("MQTT_PORT", "1883")), 60)
client.loop_start()

def publish_command(name, score, gesture, angles):
    action = "FRONTDOOR_OPEN" if gesture == "OPEN" else "GARAGE_TOGGLE"
    payload = (
        f"LIVE|{name}|{score:.4f}|{gesture}|{action}|{time.time():.3f}|"
        f"{','.join(str(round(a)) for a in angles)}"
    )
    info = client.publish(os.getenv("MQTT_COMMAND_TOPIC", "handgesture/test"), payload, qos=1)
    success = info.rc == mqtt.MQTT_ERR_SUCCESS

    print(
        "MQTT-LIVEMELDUNG:",
        "gesendet" if success else f"Fehler {info.rc}",
        flush=True
    )

    if success:
        if gesture == "OPEN":
            print(f"TUEROEFFNUNG: Befehl an openHAB gesendet | Person: {name}", flush=True)
            print(f"*** LIVE: {name} - HAUSTUER OEFFNEN ***", flush=True)
        else:
            print(f"*** LIVE: {name} - GARAGE UMSCHALTEN ***", flush=True)

    return success

gesture_start = None
confirmed = False
last_state = None
neutral_start = None
gesture_gap_start = None
armed = True
last_trigger = {}
pending_authorization = None
pending_state = None
pending_count = 0
last_hand_debug = 0
last_gesture_debug = 0
last_person_debug = 0

try:
    with mp.solutions.hands.Hands(
        static_image_mode=False,
        max_num_hands=4,
        model_complexity=0,
        min_detection_confidence=0.6,
        min_tracking_confidence=0.6
    ) as hands:

        while True:
            cycle_start = time.time()

            try:
                response = requests.get(URL, timeout=5)
                response.raise_for_status()

                img = cv2.imdecode(
                    np.frombuffer(response.content, np.uint8),
                    cv2.IMREAD_COLOR
                )

                if img is None:
                    raise RuntimeError("Bild konnte nicht gelesen werden")

                height, width = img.shape[:2]
                rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                result = hands.process(rgb)

                active_people = []
                now = time.time()

                with lock:
                    for event_id, auth in list(people.items()):
                        if now - auth["time"] > FACE_AUTH_VALID_TIME:
                            people.pop(event_id, None)

                    for event_id, raw in list(raw_people.items()):
                        if now - raw["time"] > MAX_EVENT_AGE:
                            raw_people.pop(event_id, None)
                        else:
                            person = raw.copy()
                            auth = people.get(event_id)
                            if auth:
                                person["name"] = auth["name"]
                                person["score"] = auth["score"]
                            active_people.append((event_id, person))

                matches = []
                gesture_detected = False

                for hand in result.multi_hand_landmarks or []:
                    if now - last_hand_debug >= 1.0:
                        print("HAND_ERKANNT", flush=True)
                        last_hand_debug = now
                    p = hand.landmark

                    angles = [
                        angle(p[5], p[6], p[8]),
                        angle(p[9], p[10], p[12]),
                        angle(p[13], p[14], p[16]),
                        angle(p[17], p[18], p[20])
                    ]

                    gesture = None

                    if all(a >= OPEN_ANGLE for a in angles):
                        gesture = "OPEN"
                    elif sum(a <= FIST_ANGLE for a in angles) >= 3 and max(angles) <= 135:
                        gesture = "FIST"
                    else:
                        if now - last_angle_debug >= 1.0:
                            angle_values = ",".join(str(round(a)) for a in angles)
                            print("WINKEL-DIAGNOSE:", angle_values, flush=True)
                            client.publish(
                                os.getenv("MQTT_COMMAND_TOPIC", "handgesture/test"),
                                "ANGLE|" + angle_values,
                                qos=1
                            )
                            last_angle_debug = now

                    if gesture is None:
                        continue

                    if now - last_gesture_debug >= 1.0:
                        print("GESTE_ERKANNT:", gesture, flush=True)
                        last_gesture_debug = now
                    # Mittelpunkt der Handfläche
                    hx = sum(p[i].x for i in [0, 5, 9, 13, 17]) / 5
                    hy = sum(p[i].y for i in [0, 5, 9, 13, 17]) / 5

                    hx *= width
                    hy *= height

                    candidates = []

                    for event_id, person in active_people:
                        x1, y1, x2, y2 = person["box"]
                        bw = x2 - x1
                        bh = y2 - y1

                        # Hand muss auf Kopfhöhe zur Person liegen.
                        inside_x = x1 - 0.35*bw <= hx <= x2 + 0.35*bw
                        head_y = y1 - 0.10*bh <= hy <= y1 + 0.45*bh

                        if inside_x and head_y:
                            head_cx = (x1 + x2) / 2
                            head_cy = y1 + 0.20 * bh
                            distance = (
                                ((hx - head_cx) / max(bw * 0.5, 1)) ** 2
                                + ((hy - head_cy) / max(bh * 0.275, 1)) ** 2
                            )
                            candidates.append((distance, event_id, person))

                    if candidates:
                        candidates.sort(key=lambda c: c[0])
                        best_distance, best_id, best_person = candidates[0]

                        if now - last_person_debug >= 1.0:
                            print(
                                "PERSON_POSITION_ZUGEORDNET:",
                                best_person.get("name", "Gesicht noch offen"),
                                "| Abstand:", round(best_distance, 2),
                                "| passende Personen:", len(candidates),
                                flush=True
                            )
                            last_person_debug = now

                        gesture_detected = True
                        matches.append((
                            gesture,
                            best_id,
                            best_person,
                            angles
                        ))

                # Identische Gesten derselben Person zusammenfassen.
                # Unterschiedliche Gesten oder Personen bleiben mehrdeutig.
                unique_matches = {}
                for match in matches:
                    key = (match[0], match[1])
                    if key not in unique_matches:
                        unique_matches[key] = match
                matches = list(unique_matches.values())

                # Stabilitätsfilter: Geste muss mehrfach hintereinander erkannt werden
                if len(matches) == 1:
                    candidate = matches[0]
                    candidate_state = (candidate[0], candidate[1])

                    if candidate_state == pending_state:
                        pending_count += 1
                    else:
                        pending_state = candidate_state
                        pending_count = 1

                    if pending_count < STABILITY_FRAMES:
                        matches = []
                else:
                    pending_state = None
                    pending_count = 0

                # Einmal-Auslösung mit Neutral-Sperre und Cooldown
                if len(matches) == 1:
                    gesture, event_id, person, angles = matches[0]
                    gesture_gap_start = None
                    neutral_start = None

                    if armed:
                        state = (gesture, event_id)

                        if state != last_state:
                            gesture_start = now
                            confirmed = False
                            last_state = state

                            print(
                                "Zuordnung:",
                                person.get("name", f"Event {event_id}"),
                                "|",
                                "OFFENE HAND" if gesture == "OPEN" else "FAUST",
                                "| Gesicht:",
                                f'{person["score"]*100:.1f}%' if "score" in person else "Erkennung ausstehend",
                                "| Fingerwinkel:", [round(a) for a in angles],
                                flush=True
                            )

                        if now - gesture_start >= HOLD_TIME and not confirmed:
                            with lock:
                                auth = people.get(event_id)
                                if auth and now - auth["time"] <= FACE_AUTH_VALID_TIME:
                                    auth = auth.copy()
                                else:
                                    auth = None

                            if auth:
                                key = (auth["name"], gesture)
                                previous = last_trigger.get(key, 0)
                                remaining = GESTURE_COOLDOWN - (now - previous)

                                if remaining <= 0:
                                    if publish_command(auth["name"], auth["score"], gesture, angles):
                                        last_trigger[key] = now
                                else:
                                    print(f"Cooldown: noch {remaining:.1f} Sekunden", flush=True)
                            else:
                                pending_authorization = {
                                    "event_id": event_id,
                                    "gesture": gesture,
                                    "angles": list(angles),
                                    "expires": now + AUTH_WAIT_TIME
                                }
                                print(
                                    f"GESTE_GESPEICHERT: {gesture} | "
                                    f"warte bis zu {AUTH_WAIT_TIME:.0f}s auf Gesichtserkennung.",
                                    flush=True
                                )

                            confirmed = True
                            armed = False
                            print(
                                "GESTENSPERRE AKTIV - 2 Sekunden ohne Geste zur Freigabe.",
                                flush=True
                            )

                elif len(matches) > 1:
                    neutral_start = None
                    if gesture_start is not None:
                        if gesture_gap_start is None:
                            gesture_gap_start = now
                        elif now - gesture_gap_start > 1.0:
                            gesture_start = None
                            confirmed = False
                            last_state = None
                            gesture_gap_start = None
                    print(
                          "MEHRDEUTIG:",
                          [(m[0], m[2]["name"], m[1]) for m in matches],
                          "| erkannte Hände:", len(result.multi_hand_landmarks or []),
                          "| aktive Personen:", [(eid, person["name"]) for eid, person in active_people],
                          flush=True
                      )

                else:
                    if gesture_start is not None:
                        if gesture_gap_start is None:
                            gesture_gap_start = now
                        elif now - gesture_gap_start > 1.0:
                            gesture_start = None
                            confirmed = False
                            last_state = None
                            gesture_gap_start = None

                # Gespeicherte Geste nach nachtraeglicher Gesichtserkennung freigeben
                if pending_authorization is not None:
                    pending_id = pending_authorization["event_id"]

                    with lock:
                        auth = people.get(pending_id)
                        raw = raw_people.get(pending_id)
                        if auth:
                            auth = auth.copy()

                    if (
                        auth is not None
                        and raw is not None
                        and now - auth["time"] <= FACE_AUTH_VALID_TIME
                    ):
                        gesture = pending_authorization["gesture"]
                        angles = pending_authorization["angles"]
                        key = (auth["name"], gesture)
                        previous = last_trigger.get(key, 0)
                        remaining = GESTURE_COOLDOWN - (now - previous)

                        if remaining <= 0:
                            if publish_command(auth["name"], auth["score"], gesture, angles):
                                last_trigger[key] = now
                        else:
                            print(
                                f"Cooldown: noch {remaining:.1f} Sekunden",
                                flush=True
                            )

                        print(
                            f"GESPEICHERTE_GESTE_FREIGEGEBEN: {auth['name']} | {gesture}",
                            flush=True
                        )
                        pending_authorization = None

                    elif raw is None or now > pending_authorization["expires"]:
                        print(
                            "GESTE_ABGELAUFEN: keine rechtzeitige eindeutige Gesichtserkennung.",
                            flush=True
                        )
                        pending_authorization = None

                # Wiederfreigabe zentral bei jeder Schleife
                if pending_authorization is not None:
                    neutral_start = None
                elif not gesture_detected:
                    if neutral_start is None:
                        neutral_start = now

                    if now - neutral_start >= 2.0:
                        if not armed:
                            print("2 SEKUNDEN KEINE GESTE - wieder freigegeben.", flush=True)
                        armed = True
                else:
                    neutral_start = None
            except Exception as e:
                print("Fehler:", str(e), flush=True)
                gesture_start = None
                confirmed = False
                last_state = None
                gesture_gap_start = None

            elapsed = time.time() - cycle_start
            time.sleep(max(0, INTERVAL - elapsed))

except KeyboardInterrupt:
    print("\nTest beendet.", flush=True)

finally:
    client.loop_stop()
    client.disconnect()
