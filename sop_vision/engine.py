"""Turns per-frame detections into SOP violations.

Every rule produces a set of "condition is currently true" keys per frame. A
violation is only raised once a key has stayed true for `min_duration_s`, which
filters out single-frame detector noise, and it is raised once per episode.
"""
import yaml

from .geometry import point_in_box, point_in_polygon, shrink_box
from .types import Violation


class Engine:
    def __init__(self, config):
        self.zones = config.get("zones", {})
        self.rules = config["rules"]
        self.clear_after_s = config.get("clear_after_s", 1.0)
        known = set(config.get("classes", []))
        for r in self.rules:
            for z in r.get("zones", []) + ([r["zone"]] if "zone" in r else []):
                if z not in self.zones:
                    raise ValueError(f"rule {r['id']}: unknown zone {z!r}")
            used = r.get("classes", []) + r.get("items", []) + r.get("hands", [])
            used += [r[k] for k in ("class", "container") if k in r]
            for c in used:
                if known and c not in known:
                    raise ValueError(f"rule {r['id']}: unknown class {c!r}")
        self._active = {}  # (rule_id, key) -> [first_seen, last_seen, fired]
        self._pending = []  # open event obligations: [rule, event_type, t]
        self._baseline = {}  # rule_id -> carton count in zone already accounted for

    @classmethod
    def from_yaml(cls, path):
        with open(path) as f:
            return cls(yaml.safe_load(f))

    def in_zone(self, det, zone):
        return point_in_polygon(det.center, self.zones[zone])

    def update(self, t, detections, events=()):
        """Feed one frame. `events` are external signal names (e.g. from the
        metal detector / checkweigher) that occurred since the last frame."""
        out = []
        for rule in self.rules:
            kind = rule["type"]
            if kind == "event_requires_zone_entry":
                out += self._event_rule(rule, t, detections, events)
                continue
            conditions = getattr(self, "_" + kind)(rule, detections)
            out += self._debounce(rule, t, conditions)
        return out

    # -- rule types: each returns {key: message} for conditions true right now

    def _forbidden_class(self, rule, dets):
        zones = rule.get("zones")
        hits = {}
        for d in dets:
            if d.cls not in rule["classes"]:
                continue
            if zones is None:
                hits[d.cls] = f"{d.cls} detected"
                continue
            for z in zones:
                if self.in_zone(d, z):
                    hits[(d.cls, z)] = f"{d.cls} in zone '{z}'"
        return hits

    def _required_ppe(self, rule, dets):
        hits = {}
        people = [d for d in dets if d.cls == "person" and self.in_zone(d, rule["zone"])]
        for i, p in enumerate(people):
            worn = {d.cls for d in dets if d.cls in rule["items"] and point_in_box(d.center, p.box)}
            missing = [item for item in rule["items"] if item not in worn]
            if missing:
                key = p.track_id if p.track_id is not None else f"untracked-{i}"
                hits[key] = f"person {key} missing {', '.join(missing)}"
        return hits

    def _hand_in_container(self, rule, dets):
        boxes = [shrink_box(d.box, rule.get("shrink", 0.2)) for d in dets if d.cls == rule["container"]]
        for d in dets:
            if d.cls in rule["hands"] and any(point_in_box(d.center, b) for b in boxes):
                return {"hand": f"hand inside {rule['container']}"}
        return {}

    # -- temporal logic

    def _debounce(self, rule, t, conditions):
        out = []
        for key, msg in conditions.items():
            k = (rule["id"], key)
            state = self._active.get(k)
            if state is None or t - state[1] > self.clear_after_s:
                state = self._active[k] = [t, t, False]
            state[1] = t
            if not state[2] and t - state[0] >= rule.get("min_duration_s", 0):
                state[2] = True
                out.append(Violation(t, rule["id"], rule.get("sop_ref", ""), msg))
        for k in [k for k, s in self._active.items() if t - s[1] > self.clear_after_s]:
            del self._active[k]
        return out

    def _event_rule(self, rule, t, dets, events):
        """After a reject event, a `class` object must show up in `zone` within
        `timeout_s`; otherwise the rejected product was not quarantined."""
        rid = rule["id"]
        # Count cartons in the zone; only an *increase* over the count seen
        # before settles an event, so cartons already parked there don't count.
        count = sum(d.cls == rule["class"] and self.in_zone(d, rule["zone"]) for d in dets)
        mine = [p for p in self._pending if p[0] == rid]
        if not mine or rid not in self._baseline:
            self._baseline[rid] = count
        for e in events:
            if e in rule["events"]:
                self._pending.append([rid, e, t])
                mine.append(self._pending[-1])
        for _ in range(max(0, count - self._baseline[rid])):
            if mine:
                self._pending.remove(mine.pop(0))
        self._baseline[rid] = max(self._baseline[rid], count)
        if not mine:
            return []
        out = []
        for p in mine:
            if t - p[2] > rule["timeout_s"]:
                self._pending.remove(p)
                out.append(Violation(t, rid, rule.get("sop_ref", ""),
                                     f"no {rule['class']} reached '{rule['zone']}' within "
                                     f"{rule['timeout_s']}s of {p[1]} at t={p[2]:.1f}s"))
        return out
