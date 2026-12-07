"""The pages he builds on his computer.

A model writes them, so they are treated as untrusted. A page runs only inside a sandboxed frame with
an opaque origin: no cookies, no storage, no access to the world around it, and a content policy that
allows nothing to be loaded or sent. Nothing he builds is ever run on the computer itself.
"""
from __future__ import annotations

import re
from pathlib import Path

MAX_HTML = 200_000
POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; "
          "media-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; "
          "webrtc 'block'")
# Sent as a header by the daemon. The frame must also be sandboxed by the page that embeds it.
HEADER = f"sandbox allow-scripts allow-pointer-lock; {POLICY}; frame-ancestors 'self'"

# Runs before his code: closes the one network door the policy cannot, and shows errors instead of a blank page.
GUARD = """<script>
for (const k of ["RTCPeerConnection","webkitRTCPeerConnection","WebTransport"]) { try { delete window[k]; window[k] = undefined; } catch (e) {} }
addEventListener("error", (e) => {
  const note = document.createElement("div");
  note.textContent = "Something in this page went wrong: " + e.message;
  note.style.cssText = "position:fixed;left:8px;right:8px;bottom:8px;padding:8px;border-radius:8px;background:#fff0d6;color:#5a3a10;font:14px sans-serif;z-index:2147483647";
  (document.body || document.documentElement).appendChild(note);
});
</script>"""

_IMPORT = re.compile(r"""^[ \t]*import\s+(\*\s+as\s+(\w+)|\{([^}]*)\}|(\w+))\s+from\s+["'][^"'\n]*["'];?[ \t]*$""", re.M)


def _rewrite_import(found: re.Match) -> str:
    """three.js is already on the page as THREE, so an import of it becomes a plain name."""
    _, star, named, default = found.groups()
    if star:
        return "" if star == "THREE" else f"const {star} = THREE;"
    if named is not None:
        names = [n.strip().replace(" as ", ": ") for n in named.split(",") if n.strip()]
        return f"const {{ {', '.join(names)} }} = THREE;"
    return "" if default == "THREE" else f"const {default} = THREE.{default};"


def tidy(html: str) -> str:
    """Check a model's page and adapt the usual habits. Raises ValueError if it cannot work here."""
    text = str(html).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    if len(text.encode()) > MAX_HTML:
        raise ValueError("the page is too large")
    if not re.search(r"<(!doctype|html|head|body|script|canvas|div|main|svg|style)\b", text, re.I):
        raise ValueError("that is not a web page")
    # Libraries from the internet cannot load; drop their tags and imports rather than fail on them.
    text = re.sub(r"<script\b[^>]*\btype\s*=\s*[\"']importmap[\"'][^>]*>.*?</script>", "", text, flags=re.I | re.S)
    text = re.sub(r"<script\b[^>]*\bsrc\s*=[^>]*>\s*</script>", "", text, flags=re.I)
    text = _IMPORT.sub(_rewrite_import, text)
    if re.search(r"<(iframe|frame|object|embed|base)\b|http-equiv\s*=\s*[\"']?refresh", text, re.I):
        raise ValueError("the page uses something that is not allowed")
    return text


def needs_three(html: str) -> bool:
    return re.search(r"\b(THREE\b|OrbitControls\b)", html) is not None


def page(html: str, three: Path | None) -> str:
    """The page as it is run or saved: policy and guard first, then the local copy of three.js if used."""
    head = f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{POLICY}">{GUARD}'
    if needs_three(html) and three and three.is_file():
        library = three.read_text().replace("</script", "<\\/script")
        head += f"<script>{library}</script>"
    body = re.sub(r"^\s*<!doctype[^>]*>", "", html, flags=re.I)
    # Everything of ours comes before anything of the model's.
    return f"<!doctype html>\n{head}\n{body}"
