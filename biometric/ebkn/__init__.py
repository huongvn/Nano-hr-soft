"""
EBKN FaceID terminals (FID M50/F500, "WebSocket SDK Protocol").

The terminals are WebSocket clients that send XML messages. ``gateway`` runs the
server (``python manage.py run_ebkn_gateway``); ``codec`` parses and builds the
messages; ``session`` holds the Register/Login/KeepAlive trust rules; ``logs``
turns recognitions into attendance; ``commands`` runs admin requests.

Protocol contract: specs/002-ebkn-faceid/contracts/terminal-protocol.md.
"""
