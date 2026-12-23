"""Print this morning's named Buy / Hold / Sell notes for Claude's daily review.

Reads the locked site/data/private/alerts.enc from GitHub and unlocks it with the passphrase in the
environment variable TRADES_KEY (set by Vizz in the project's cloud environment, never in chat).
Prints JSON to stdout only: never commit, post publicly, or save this output to memory or project files.
usage: python3 read_alerts.py            (needs: pip install cryptography)
"""
import json, os, sys, urllib.request, base64

URL = "https://raw.githubusercontent.com/vizz1405/Market-dashboard/main/site/data/private/alerts.enc"


def main():
    pw = os.environ.get("TRADES_KEY", "")
    if not pw:
        sys.exit("TRADES_KEY is not set in this environment.")
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        blob = json.load(urllib.request.urlopen(URL, timeout=30))
    except Exception as e:
        sys.exit(f"No locked notes yet ({type(e).__name__}).")
    key = PBKDF2HMAC(hashes.SHA256(), 32, base64.b64decode(blob["salt"]), int(blob.get("iter", 250000))).derive(pw.encode())
    try:
        out = json.loads(AESGCM(key).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]), None))
    except Exception:
        sys.exit("TRADES_KEY does not unlock the notes (passphrase mismatch).")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
