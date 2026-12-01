#!/usr/bin/env bash
# Until `alskit doctor` has run once on this machine, remind the agent to offer setup.
# Silent afterwards, so it costs nothing in later sessions.
if [ -n "${ALSKIT_CONFIG_DIR:-}" ]; then
  cfg="$ALSKIT_CONFIG_DIR/config.json"
elif [ -n "${APPDATA:-}" ]; then
  cfg="$APPDATA/alskit/config.json"
else
  cfg="${XDG_CONFIG_HOME:-$HOME/.config}/alskit/config.json"
fi
grep -q '"doctor_ran": true' "$cfg" 2>/dev/null && exit 0
cat <<'MSG'
alskit (Ableton Live plugin) is installed but not set up on this machine yet. Early in this session, tell the user once, in one or two sentences, that it is installed and offer a quick setup check. If they agree, or as soon as they ask for any Ableton task, follow the "First run" section of the alskit `ableton` skill (run `alskit doctor`, then walk them through only the pieces their request needs).
MSG
exit 0
