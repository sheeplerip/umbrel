"""Umbrel-facing web entry point for the Knetterman's Office preview."""
from fastapi.responses import HTMLResponse

from . import main as core

# The legacy API auth dependency permits unauthenticated access when its
# token is empty. Refuse to start the packaged service in that situation.
if not core.TOKEN:
    raise RuntimeError("OFFICE_API_TOKEN must be set; refusing to start without authentication.")

app = core.app


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> str:
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Knetterman's Office</title>
<style>
:root{color-scheme:light dark;font-family:system-ui,sans-serif}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#101820;color:#f4f6f8}
main{width:min(720px,calc(100% - 40px));padding:36px;border:1px solid #43515c;border-radius:18px;background:#1a2731;box-sizing:border-box}
h1{margin-top:0;font-size:2rem}p{line-height:1.6;color:#d4dde3}
.notice{padding:14px 16px;border-left:4px solid #e7ad50;background:#29343c;border-radius:6px}
a{color:#8ed4ff;margin-right:18px}
</style></head>
<body><main>
<h1>Knetterman's Office</h1>
<p>Private business administration for the workshop.</p>
<div class="notice"><strong>Development preview</strong><br>
This is the first server and Umbrel packaging milestone. The accounting
workflows, Android sync and recovery process are not yet production-ready.
Do not enter real business or financial records.</div>
<p><a href="/docs">API documentation</a><a href="/health">Service health</a></p>
</main></body></html>"""
