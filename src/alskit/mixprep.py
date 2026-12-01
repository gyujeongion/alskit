#!/usr/bin/env python3
"""mixprep: tidy an Ableton Live set before mixing.

Reads a .als and writes a NEW "<name> mix.als" in which

* dead tracks are removed: deactivated, every arrangement clip muted, or no
  clips at all (tool tracks such as Producer Pal and anything another track
  takes audio from are kept),
* the vocal group is left exactly as it is (only renamed "vocal group"),
* folder groups (groups holding other groups, mixed sounds, or a single
  track) are dissolved with their gain and effects folded into the children
  (ableton_stemprep.flatten_group), layer stacks of one sound are kept,
* top-level tracks are reordered (default, change with --order):
      vocal / kick / bass / other drums / instruments / fx and the rest
  so kick and bass sit right next to each other,
* kicks are named kick, kick2 ..., bass tracks get one colour.

The input file is never modified. Standard library only.
"""

import argparse
import json
import os
import re
import sys

from . import stemprep as sp

__version__ = "0.1.0"

SECTIONS = ["vocal", "kick", "bass", "drums", "inst", "fx"]
SECTION_LABEL = {"vocal": "vocals", "kick": "kick", "bass": "bass", "drums": "other drums",
                 "inst": "instruments", "fx": "fx and the rest"}

# Checked in this order, first hit wins. Leaf name, then sample file names,
# then enclosing group names.
RULES = [
    ("fx", r"(?i)(\bfx\b|_fx_|riser|downlift|uplift|impact|sweep|whoosh|noise|alarm|sub ?drop|reverse|\bverb\b)"),
    ("kick", r"(?i)(kick|\bkik\b|\bbd\b|bassdrum)"),
    ("inst", r"(?i)bass.*(hoover|screech|lead)|(hoover|screech|lead).*bass"),
    ("bass", r"(?i)(bass|\b808\b|\bsub\b|reese|growl|wobble|woop)"),
    ("drums", r"(?i)(snare|clap|hi ?hat|\bhh\b|hihat|\bhat\b|perc|\brim\b|\btom\b|crash|cymbal|\bride\b|shaker"
              r"|break|fill|drum|top ?loop|\bdr\b)"),
    ("inst", r"(?i)(synth|lead|pluck|pad|chord|hoover|screech|arp|keys|piano|string|serum|melo|stab|guitar"
             r"|organ|bell|brass|choir|vital|massive|sylenth|omnisphere)"),
]
# Group names that describe a section or a folder, not one sound.
FOLDER_RE = re.compile(r"(?i)(\bver\b|verse|drop|build|intro|outro|chorus|hook|bridge|\bnew\b|\bold\b|group|folder"
                       r"|misc|\betc\b|\bfx\b|sfx|\bmain\b|^\d+$)")
TOOL_RE = re.compile(r"(?i)(producer_pal|no export|reference|\bref\b)")
AUDIO_EXT = re.compile(r"(?i)\.(wav|aif|aiff|flac|mp3|ogg|m4a)$")
CLASS_KEYS = set(SECTIONS) | {"delete", "keep"}


class MixPrepError(Exception):
    pass


# ------------------------------------------------------------- inspection


def arrangement_clips(t):
    seq = t.find("DeviceChain/MainSequencer")
    if seq is None:
        return []
    slots = {id(c) for c in session_clips(t)}
    return [c for c in seq.iter() if c.tag in ("AudioClip", "MidiClip") and id(c) not in slots]


def session_clips(t):
    seq = t.find("DeviceChain/MainSequencer/ClipSlotList")
    return [c for c in seq.iter() if c.tag in ("AudioClip", "MidiClip")] if seq is not None else []


def sample_names(t):
    out = []
    for c in arrangement_clips(t) + session_clips(t):
        for p in c.iter("Path"):
            v = p.get("Value", "")
            if AUDIO_EXT.search(v):
                out.append(os.path.basename(v))
        for p in c.iter("RelativePath"):
            v = p.get("Value", "")
            if AUDIO_EXT.search(v):
                out.append(os.path.basename(v))
    return sorted(set(out))


def is_tool(t):
    if TOOL_RE.search(sp.name(t)):
        return True
    for d in sp.devices_el(t) if sp.devices_el(t) is not None else []:
        for p in d.iter():
            if p.tag in ("RelativePath", "Path", "Name", "UserName") and "producer_pal" in p.get("Value", "").lower():
                return True
    return False


def rule_class(text):
    for cls, pat in RULES:
        if re.search(pat, text):
            return cls
    return None


def lookup(t, table):
    """Override from the class/rename map: '#id' first, then exact name."""
    key = "#" + sp.tid(t)
    if key in table:
        return table[key]
    for k, v in table.items():
        if not k.startswith("#") and k.casefold() == sp.name(t).casefold():
            return v
    return None


class Plan:
    def __init__(self, root, overrides):
        self.root = root
        self.model = sp.SetModel(root)
        self.overrides = overrides
        m = self.model
        self.vocal_ids = {sp.tid(t) for t in m.tracks if m.is_vocal(t)}
        # the vocal group and everything in it is left alone; loose vocal tracks are not
        self.protected = {sp.tid(t) for t in m.tracks if sp.tid(t) in self.vocal_ids
                          and (t.tag == "GroupTrack" or any(sp.tid(a) in self.vocal_ids for a in m.ancestors(t)))}
        self.cls, self.why, self.dead = {}, {}, {}
        for t in m.tracks:
            if t.tag != "GroupTrack":
                self.cls[sp.tid(t)], self.why[sp.tid(t)] = self.classify(t)
        for t in m.tracks:
            reason = self.dead_reason(t)
            if reason:
                self.dead[sp.tid(t)] = reason

    def classify(self, t):
        o = lookup(t, self.overrides)
        if o in SECTIONS:
            return o, "map"
        if sp.tid(t) in self.vocal_ids:
            return "vocal", "vocal name or vocal group"
        if is_tool(t):
            return "fx", "tool track"
        c = rule_class(sp.name(t))
        if c:
            return c, "track name"
        for s in sample_names(t):
            c = rule_class(s)
            if c:
                return c, "sample %s" % s
        for g in self.model.ancestors(t):
            c = rule_class(sp.name(g))
            if c:
                return c, "group %s" % sp.name(g)
        return "fx", "unknown (put with the rest)"

    def dead_reason(self, t):
        if sp.tid(t) in self.protected:
            return None  # the vocal group is not touched
        o = lookup(t, self.overrides)
        if o == "keep":
            return None
        if o == "delete":
            return "map"
        if is_tool(t) or self.model.source_references(t):
            return None
        if not sp.is_on(t):
            return "track deactivated"
        if t.tag == "GroupTrack":
            return None
        arr, ses = arrangement_clips(t), session_clips(t)
        if not arr and not ses:
            return "no clips"
        if arr and not ses and all(sp.val(c, "Disabled", "false") == "true" for c in arr):
            return "all %d clips muted" % len(arr)
        return None

    def candidates(self):
        """Not deleted automatically, but worth asking about."""
        out = []
        for t in self.model.tracks:
            if sp.tid(t) in self.dead or sp.tid(t) in self.protected or t.tag == "GroupTrack":
                continue
            arr = arrangement_clips(t)
            muted = sum(sp.val(c, "Disabled", "false") == "true" for c in arr)
            if sp.is_frozen(t) and muted:
                out.append((t, "frozen, %d/%d clips muted" % (muted, len(arr))))
        return out


# ------------------------------------------------------------------- run


def live_leaves(model, g, dead):
    out = []
    for k in model.children(g):
        if sp.tid(k) in dead:
            continue
        out += live_leaves(model, k, dead) if k.tag == "GroupTrack" else [k]
    return out


def delete_track(model, t):
    """Remove a track and everything inside it."""
    stack = [t]
    while stack:
        x = stack.pop()
        stack += model.children(x)
        sp.tracks_el(model.root).remove(x)
    model.refresh()


def decide_group(plan, g):
    """'keep' (layer stack) or 'dissolve', with the reason."""
    m = plan.model
    o = lookup(g, plan.overrides)
    if o in ("keep", "dissolve"):
        return o, "map"
    kids = [k for k in m.children(g) if sp.tid(k) not in plan.dead]
    leaves = live_leaves(m, g, plan.dead)
    classes = {plan.cls[sp.tid(x)] for x in leaves}
    if any(k.tag == "GroupTrack" for k in kids):
        return "dissolve", "folder group (holds groups)"
    if len(kids) < 2:
        return "dissolve", "group of one track"
    if len(classes) > 1:
        return "dissolve", "mixed sounds (%s)" % "/".join(sorted(classes))
    label = SECTION_LABEL[classes.pop()]
    if sp.device_tags(g):
        return "keep", "%s bus (%d group effects)" % (label, len(sp.device_tags(g)))
    if set(sp.envelope_pointees(g)) & set(sp.mixer_pointees(g)):
        return "keep", "%s bus (group fader automated)" % label
    if FOLDER_RE.search(sp.name(g)) or not rule_class(sp.name(g)):
        return "dissolve", "section or folder name"
    return "keep", "%s layer stack" % label


def unit_class(plan, t, order=SECTIONS):
    if t.tag != "GroupTrack":
        return plan.cls[sp.tid(t)]
    leaves = live_leaves(plan.model, t, plan.dead)
    classes = [plan.cls[sp.tid(x)] for x in leaves]
    if any(c == "vocal" for c in classes):
        return "vocal"
    return min(classes, key=order.index) if classes else "fx"


def push_group_gain(g, kids):
    """Group fader to 0 dB, gain moved onto the children (no fx on the group)."""
    gv = sp.volume(g)
    if abs(gv - 1.0) < 1e-9:
        return None
    for k in kids:
        nv = sp.volume(k) * gv
        if nv > sp.MAX_FADER * 1.0001:
            return None
    for k in kids:
        sp.set_volume(k, sp.volume(k) * gv)
    sp.set_volume(g, 1.0)
    return sp.fmt_db(gv)


def run(args):
    root = sp.load_set(args.als)
    sp.check_version(root)
    overrides = json.load(open(args.map, encoding="utf-8")) if args.map else {}
    bad = {v for v in overrides.values() if v not in CLASS_KEYS | {"dissolve"}}
    if bad:
        raise MixPrepError("map values must be one of %s, got %s" % (sorted(CLASS_KEYS | {"dissolve"}), sorted(bad)))
    renames = json.load(open(args.rename, encoding="utf-8")) if args.rename else {}
    plan = Plan(root, overrides)
    m = plan.model
    report = {"input": args.als, "deleted": [], "candidates": [], "groups": [], "renamed": [],
              "warnings": [], "order": []}

    for t, why in plan.candidates():
        report["candidates"].append({"track": sp.name(t), "id": sp.tid(t), "reason": why})

    # 1. delete dead tracks (outermost first)
    for t in list(m.tracks):
        if sp.tid(t) in plan.dead and t in m.tracks and not any(sp.tid(a) in plan.dead for a in m.ancestors(t)):
            n = 1 + len([x for x in m.tracks if t in m.ancestors(x)])
            report["deleted"].append({"track": sp.name(t), "id": sp.tid(t), "reason": plan.dead[sp.tid(t)],
                                      "tracks": n})
            delete_track(m, t)

    # 2. groups: vocal untouched, others kept as stacks or dissolved (innermost first)
    ids = sp.Ids(root)
    util = sp.find_utility_template(root)
    flat_report = []
    for g in sorted(m.groups(), key=m.depth, reverse=True):
        if g not in m.tracks or sp.tid(g) in plan.protected:
            continue
        if not live_leaves(m, g, plan.dead):
            report["deleted"].append({"track": sp.name(g), "id": sp.tid(g), "reason": "empty group", "tracks": 1})
            delete_track(m, g)
            continue
        action, why = decide_group(plan, g)
        entry = {"group": sp.name(g), "action": action, "reason": why, "gain": sp.fmt_db(sp.volume(g)),
                 "fx": sp.device_tags(g)}
        if action == "dissolve":
            blocked = sp.check_group(m, g)
            if blocked:
                entry.update(action="keep", reason="cannot dissolve: " + "; ".join(blocked))
            else:
                # gain goes straight onto the faders (as you would by hand); the
                # pre-gain Utility is only used when a child's fader is automated
                try:
                    try:
                        sp.flatten_group(m, g, ids, None, True, flat_report)
                    except sp.StemPrepError:
                        sp.flatten_group(m, g, ids, util, True, flat_report)
                    entry["warnings"] = flat_report[-1]["warnings"]
                except sp.StemPrepError as e:
                    entry.update(action="keep", reason="cannot dissolve: %s" % e)
        if entry["action"] == "keep" and not sp.device_tags(g) and not (
                set(sp.envelope_pointees(g)) & set(sp.mixer_pointees(g))):
            moved = push_group_gain(g, m.children(g))
            if moved:
                entry["gain_pushed"] = moved
        report["groups"].append(entry)
    ids.commit()

    # 3. vocal group name
    top_vocal_groups = [t for t in m.tracks if t.tag == "GroupTrack" and sp.group_id(t) == "-1"
                        and sp.tid(t) in plan.protected]
    if len(top_vocal_groups) == 1 and sp.name(top_vocal_groups[0]) != "vocal group" \
            and lookup(top_vocal_groups[0], renames) is None:
        report["renamed"].append([sp.name(top_vocal_groups[0]), "vocal group"])
        sp.set_name(top_vocal_groups[0], "vocal group")

    # 4. reorder top-level units
    T = sp.tracks_el(root)
    regular = [c for c in T if c.tag in ("AudioTrack", "MidiTrack", "GroupTrack")]
    others = [c for c in T if c.tag not in ("AudioTrack", "MidiTrack", "GroupTrack")]
    units = []
    for t in regular:
        if sp.group_id(t) == "-1":
            body = [t] + [x for x in regular if t in m.ancestors(x)]
            units.append((args.order.index(unit_class(plan, t, args.order)), len(units), body))
    units.sort(key=lambda u: (u[0], u[1]))
    for c in list(T):
        T.remove(c)
    for _, _, body in units:
        for x in body:
            T.append(x)
    for c in others:
        T.append(c)
    m.refresh()
    if len(regular) != len(m.tracks):
        raise MixPrepError("track count changed while reordering (%d -> %d)" % (len(regular), len(m.tracks)))

    # 5. names and colours
    kicks = [t for t in m.tracks if sp.group_id(t) == "-1" and t.tag != "GroupTrack"
             and plan.cls.get(sp.tid(t)) == "kick"]
    for i, t in enumerate(kicks):
        new = "kick" if i == 0 else "kick%d" % (i + 1)
        if lookup(t, renames) is None and sp.name(t) != new:
            report["renamed"].append([sp.name(t), new])
            sp.set_name(t, new)
    for t in m.tracks:
        new = lookup(t, renames)
        if new and new != sp.name(t):
            report["renamed"].append([sp.name(t), new])
            sp.set_name(t, new)
    if args.bass_color is not None:
        for t in m.tracks:
            if plan.cls.get(sp.tid(t)) == "bass" or (t.tag == "GroupTrack" and unit_class(plan, t) == "bass"):
                t.find("Color").set("Value", str(args.bass_color))

    for t in m.tracks:
        cls = unit_class(plan, t, args.order)
        report["order"].append({"depth": m.depth(t), "name": sp.name(t), "kind": t.tag[:-5].lower(),
                                "section": cls, "why": plan.why.get(sp.tid(t), "")})

    problems = sp.validate(root)
    if problems:
        raise MixPrepError("validation failed, nothing written:\n  " + "\n  ".join(problems))
    out = args.output or os.path.splitext(args.als)[0] + " mix.als"
    report["output"] = out
    if not args.dry_run:
        if os.path.exists(out) and not args.force:
            raise MixPrepError("%s already exists (use --force or -o)" % out)
        sp.save_set(root, out)
    return report


# ---------------------------------------------------------------- output


def print_report(r, dry):
    print("input:  %s" % r["input"])
    print("output: %s%s" % (r["output"], "  (dry run, not written)" if dry else ""))
    print("\n[deleted] %d" % len(r["deleted"]))
    for d in r["deleted"]:
        extra = " (with %d tracks inside)" % d["tracks"] if d["tracks"] > 1 else ""
        print("  - %s : %s%s" % (d["track"], d["reason"], extra))
    if r["candidates"]:
        print("\n[maybe delete - check these, not deleted]")
        for c in r["candidates"]:
            print("  ? %s (#%s) : %s" % (c["track"], c["id"], c["reason"]))
    print("\n[groups]")
    for g in r["groups"]:
        extra = ""
        if g.get("gain_pushed"):
            extra = "  group gain %s moved onto the tracks, group at 0 dB" % g["gain_pushed"]
        elif g["action"] == "dissolve" and (g["gain"] != "+0.0 dB" or g["fx"]):
            extra = "  gain %s%s folded into the tracks" % (g["gain"], " + %d effects" % len(g["fx"]) if g["fx"] else "")
        print("  %s %s : %s%s" % ("keep    " if g["action"] == "keep" else "dissolve", g["group"], g["reason"], extra))
        for w in g.get("warnings", []):
            m = re.match(r"(.+): level into the copied effects differs by (\S+ dB)", w)
            if m:
                w = ("%s: gain went onto the fader, so the copied group effects get %s different input "
                     "(compressors and saturators will sound slightly different)" % m.groups())
            print("      ! %s" % w)
    if r["renamed"]:
        print("\n[renamed]")
        for a, b in r["renamed"]:
            print("  %s -> %s" % (a, b))
    print("\n[final order]")
    last = None
    for o in r["order"]:
        if o["depth"] == 0 and o["section"] != last:
            print("  -- %s" % SECTION_LABEL[o["section"]])
            last = o["section"]
        kind = {"group": "[G]", "midi": "[M]", "audio": "[A]"}.get(o["kind"], "[?]")
        why = "   (%s)" % o["why"] if o["why"] and o["depth"] == 0 and o["why"] != "track name" else ""
        print("  %s%s %s%s" % ("  " * o["depth"], kind, o["name"], why))


def parse_order(text):
    order = [x.strip() for x in text.split(",") if x.strip()]
    if sorted(order) != sorted(SECTIONS):
        raise argparse.ArgumentTypeError("--order must list each of %s once" % ",".join(SECTIONS))
    return order


def build_parser():
    p = argparse.ArgumentParser(prog="alskit mix", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("plan", "run"):
        s = sub.add_parser(cmd)
        s.add_argument("als")
        s.add_argument("--map", help='JSON {"#id or track name": "vocal|kick|bass|drums|inst|fx|delete|keep|dissolve"}')
        s.add_argument("--rename", help='JSON {"#id or track name": "new name"}')
        s.add_argument("--order", type=parse_order, default=list(SECTIONS),
                       help="section order top to bottom (default %s)" % ",".join(SECTIONS))
        s.add_argument("--bass-color", type=int, default=42, help="Live colour index for bass tracks (default 42, -1 = leave)")
        s.add_argument("-o", "--output")
        s.add_argument("--force", action="store_true")
        s.add_argument("--json", action="store_true")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.dry_run = args.cmd == "plan"
    if args.bass_color is not None and args.bass_color < 0:
        args.bass_color = None
    try:
        r = run(args)
    except (MixPrepError, sp.StemPrepError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print_report(r, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
