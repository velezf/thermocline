# Shared by scripts/serve.sh and scripts/stop.sh (sourced, not run).

# The dev server's command line, as `ps` shows it. Matched against ONE process's arguments,
# never as a pattern over every process (pgrep/pkill -f match themselves).
SERVER_WORDS="flask --app thermocline run"

# DEFAULT_PORT in src/thermocline/__init__.py, the port's one authority.
default_port() {
  uv run --quiet python -c 'from thermocline import DEFAULT_PORT; print(DEFAULT_PORT)'
}

# The process listening on TCP port $1, if any.
listener() {
  lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | head -1 || true
}

# Is process $1 the dev server? `-ww`: the whole command line. Linux's ps otherwise cuts it to
# the terminal's width (80 columns on CI), and the server's words come at its end.
is_server() {
  ps -ww -o args= -p "$1" 2>/dev/null | grep -q -- "$SERVER_WORDS"
}

command_of() {
  ps -ww -o args= -p "$1" 2>/dev/null || true
}
