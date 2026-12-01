# sourced by demo.tape (hidden): demo material, the repo's alskit, a clean prompt
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 "$REPO/demo/setup_demo.py"
alskit() { "$REPO/bin/alskit" "$@"; }
export ALSKIT_USER_LIBRARY=/tmp/alskit-demo/no-user-library   # use the Live install's empty set
export PS1='$ '
cd /tmp/alskit-demo && clear
python3 -c "import librosa.onset" 2>/dev/null   # warm the import cache so the GIF shows real run time
clear
