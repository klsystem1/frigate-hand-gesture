import argparse
import json
import math
import threading
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
import paho.mqtt.client as mqtt
import requests
import yaml


def load_config(path):
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def angle(a, b, c):
    v1 = np.array([a.x - b.x, a.y - b.y])
    v2 = np.array([c.x - b.x, c.y - b.y])
    denom = np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-8
    cosine = np.dot(v1, v2) / denom
    return math.degrees(math.acos(np.clip(cosine, -1, 1)))


class HandGestureService:
    def __init__(self, config):
        self.cfg = config
        self.people = {}
        self.lock = threading.Lock()
        self.last_angle_debug = 0.0
        self.session = requests.Session()

        m = config["mqtt"]
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=m.get("client_id", "frigate-hand-gesture"),
        )
        if m.get("username"):
            self.client.username_pw_set(m["username"], m.get("password", ""))

        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties):
        print(f"MQTT connected: {reason_code}", flush=True)
        client.subscribe(self.cfg["frigate"]["mqtt_topic"])

    def on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
            event_type = data.get("type")
            after = data.get("after", {})
            frigate = self.cfg["frigate"]
            recognition = self.cfg["recognition"]

            if after.get("camera") != frigate["camera"] or after.get("label") != "person":
                return

            event_id = after.get("id")
            if not event_id:
                return

            if event_type == "end":
                with self.lock:
                    self.people.pop(event_id, None)
                return

            sub_label = after.get("sub_label")
            if not isinstance(sub_label, list) or len(sub_label) < 2:
                return

            name, score = sub_label[0], sub_label[1]
            box = after.get("box")
            allowed = set(recognition.get("allowed_persons", []))

            if name not in allowed:
                return
            if not isinstance(box, list) or len(box) != 4:
                return
            if not isinstance(score, (int, float)) or score < recognition["min_face_score"]:
                return
            if after.get("false_positive") is True:
                return

            with self.lock:
                self.people[event_id] = {
                    "name": name,
                    "score": float(score),
                    "box": box,
                    "time": time.time(),
                }
        except Exception as exc:
            print(f"Frigate MQTT parse error: {exc}", flush=True)

    def publish(self, topic, payload):
        info = self.client.publish(topic, json.dumps(payload), qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            print(f"MQTT publish error {info.rc} on {topic}", flush=True)

    def classify(self, angles):
        g = self.cfg["gesture"]
        if all(value >= g["open_angle_degrees"] for value in angles):
            return "OPEN"
        if (
            sum(value <= g["fist_angle_degrees"] for value in angles) >= 3
            and max(angles) <= g["fist_max_angle_degrees"]
        ):
            return "FIST"
        return None

    def match_person(self, hx, hy, active_people):
        g = self.cfg["gesture"]
        matches = []
        for event_id, person in active_people:
            x1, y1, x2, y2 = person["box"]
            bw, bh = x2 - x1, y2 - y1
            inside_x = (
                x1 - g["head_x_margin_fraction"] * bw
                <= hx
                <= x2 + g["head_x_margin_fraction"] * bw
            )
            head_y = (
                y1 + g["head_y_top_fraction"] * bh
                <= hy
                <= y1 + g["head_y_bottom_fraction"] * bh
            )
            if inside_x and head_y:
                matches.append((event_id, person))
        return matches

    def run(self):
        frigate = self.cfg["frigate"]
        mqtt_cfg = self.cfg["mqtt"]
        gesture_cfg = self.cfg["gesture"]

        print("\n=== FRIGATE HAND GESTURE ===", flush=True)
        print("OPEN HAND = FRONTDOOR_OPEN intent", flush=True)
        print("FIST      = GARAGE_TOGGLE intent", flush=True)
        print("MQTT events only; no direct actuator control.", flush=True)

        self.client.connect(
            mqtt_cfg["host"],
            int(mqtt_cfg.get("port", 1883)),
            int(mqtt_cfg.get("keepalive_seconds", 60)),
        )
        self.client.loop_start()

        gesture_start = None
        confirmed = False
        last_state = None
        neutral_start = None
        gesture_gap_start = None
        armed = True
        last_trigger = {}
        pending_state = None
        pending_count = 0

        try:
            with mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=4,
                model_complexity=0,
                min_detection_confidence=0.6,
                min_tracking_confidence=0.6,
            ) as hands:
                while True:
                    cycle_start = time.time()
                    gesture_detected = False
                    try:
                        response = self.session.get(
                            frigate["snapshot_url"], timeout=5
                        )
                        response.raise_for_status()
                        image = cv2.imdecode(
                            np.frombuffer(response.content, np.uint8),
                            cv2.IMREAD_COLOR,
                        )
                        if image is None:
                            raise RuntimeError("Could not decode Frigate snapshot")

                        height, width = image.shape[:2]
                        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
                        result = hands.process(rgb)
                        now = time.time()

                        with self.lock:
                            active_people = []
                            max_age = frigate.get("max_person_event_age_seconds", 3.0)
                            for event_id, person in list(self.people.items()):
                                if now - person["time"] > max_age:
                                    self.people.pop(event_id, None)
                                else:
                                    active_people.append((event_id, person.copy()))

                        matches = []
                        for hand in result.multi_hand_landmarks or []:
                            p = hand.landmark
                            angles = [
                                angle(p[5], p[6], p[8]),
                                angle(p[9], p[10], p[12]),
                                angle(p[13], p[14], p[16]),
                                angle(p[17], p[18], p[20]),
                            ]
                            gesture = self.classify(angles)

                            if gesture is None:
                                if (
                                    mqtt_cfg.get("publish_diagnostics", True)
                                    and now - self.last_angle_debug >= 1.0
                                ):
                                    self.publish(
                                        mqtt_cfg["diagnostics_topic"],
                                        {
                                            "schema": "frigate-hand-gesture/v1",
                                            "event": "finger_angles",
                                            "camera": frigate["camera"],
                                            "finger_angles": [round(v) for v in angles],
                                            "timestamp": now,
                                        },
                                    )
                                    self.last_angle_debug = now
                                continue

                            hx = sum(p[i].x for i in [0, 5, 9, 13, 17]) / 5 * width
                            hy = sum(p[i].y for i in [0, 5, 9, 13, 17]) / 5 * height

                            candidates = self.match_person(hx, hy, active_people)
                            if len(candidates) == 1:
                                gesture_detected = True
                                matches.append(
                                    (gesture, candidates[0][0], candidates[0][1], angles)
                                )

                        unique = {}
                        for match in matches:
                            unique.setdefault((match[0], match[1]), match)
                        matches = list(unique.values())

                        if len(matches) == 1:
                            candidate = matches[0]
                            state_candidate = (candidate[0], candidate[1])
                            if state_candidate == pending_state:
                                pending_count += 1
                            else:
                                pending_state = state_candidate
                                pending_count = 1
                            if pending_count < gesture_cfg["stability_frames"]:
                                matches = []
                        else:
                            pending_state = None
                            pending_count = 0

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
                                        f"Recognized {gesture}: {person['name']} "
                                        f"face={person['score']:.3f} "
                                        f"angles={[round(v) for v in angles]}",
                                        flush=True,
                                    )

                                if now - gesture_start >= gesture_cfg["hold_seconds"] and not confirmed:
                                    cooldown_key = (person["name"], gesture)
                                    previous = last_trigger.get(cooldown_key, 0)
                                    remaining = gesture_cfg["cooldown_seconds"] - (now - previous)

                                    if remaining <= 0:
                                        action = (
                                            "FRONTDOOR_OPEN"
                                            if gesture == "OPEN"
                                            else "GARAGE_TOGGLE"
                                        )
                                        event = {
                                            "schema": "frigate-hand-gesture/v1",
                                            "event": "gesture_detected",
                                            "person": person["name"],
                                            "person_score": round(person["score"], 4),
                                            "camera": frigate["camera"],
                                            "gesture": gesture,
                                            "action": action,
                                            "finger_angles": [round(v) for v in angles],
                                            "timestamp": time.time(),
                                        }
                                        self.publish(mqtt_cfg["event_topic"], event)
                                        print(
                                            f"MQTT gesture event: {person['name']} {gesture} -> {action}",
                                            flush=True,
                                        )
                                        last_trigger[cooldown_key] = now
                                    else:
                                        print(f"Cooldown: {remaining:.1f}s", flush=True)

                                    confirmed = True
                                    armed = False
                                    print("Gesture lock active; waiting for neutral re-arm.", flush=True)

                        elif len(matches) > 1:
                            neutral_start = None
                            if gesture_start is not None:
                                if gesture_gap_start is None:
                                    gesture_gap_start = now
                                elif now - gesture_gap_start > gesture_cfg["tracking_gap_seconds"]:
                                    gesture_start = None
                                    confirmed = False
                                    last_state = None
                                    gesture_gap_start = None
                        else:
                            if gesture_start is not None:
                                if gesture_gap_start is None:
                                    gesture_gap_start = now
                                elif now - gesture_gap_start > gesture_cfg["tracking_gap_seconds"]:
                                    gesture_start = None
                                    confirmed = False
                                    last_state = None
                                    gesture_gap_start = None

                        if not gesture_detected:
                            if neutral_start is None:
                                neutral_start = now
                            if now - neutral_start >= gesture_cfg["neutral_seconds"]:
                                if not armed:
                                    print("Neutral period complete; re-armed.", flush=True)
                                armed = True
                        else:
                            neutral_start = None

                    except Exception as exc:
                        print(f"Processing error: {exc}", flush=True)
                        gesture_start = None
                        confirmed = False
                        last_state = None
                        gesture_gap_start = None

                    elapsed = time.time() - cycle_start
                    time.sleep(max(0, gesture_cfg["interval_seconds"] - elapsed))
        except KeyboardInterrupt:
            print("Stopping.", flush=True)
        finally:
            self.client.loop_stop()
            self.client.disconnect()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/config.yml")
    args = parser.parse_args()
    config_path = Path(args.config)
    if not config_path.exists():
        raise SystemExit(
            f"Missing config: {config_path}. Copy config/config.example.yml "
            "to config/config.yml and edit it."
        )
    config = load_config(config_path)
    HandGestureService(config).run()


if __name__ == "__main__":
    main()
