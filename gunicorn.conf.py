"""gunicorn settings for the container image (ADR 0054); tests/test_container.py checks them.

Run as ``gunicorn 'thermocline:create_app()'`` from the folder holding this file. Local
development keeps ``scripts/serve.sh`` (Flask's own server).
"""

from thermocline import DEFAULT_PORT

# Inside the container: Caddy, in its own container, reaches the app over Docker's network.
bind = f"0.0.0.0:{DEFAULT_PORT}"

# One worker: the AIS relay is a thread in the process (ADR 0013), and a second worker would
# open a second aisstream connection. Threads serve requests side by side; each open
# live-ships stream (server-sent events) holds one.
workers = 1
threads = 16

# The worker builds the app after the fork (threads started before it would not survive),
# and is never recycled, which would drop the aisstream connection.
preload_app = False
max_requests = 0

# Requests and errors go to the container log (`docker logs`).
accesslog = "-"
errorlog = "-"
