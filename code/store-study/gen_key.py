"""Create the study's Ed25519 signing key and store it in Secret Manager.

Prints only the public key and its thumbprint. Refuses to overwrite an existing secret.
"""
import json
import subprocess
import sys

import wba

SECRET = "web-bot-auth-key"

exists = subprocess.run(["gcloud", "secrets", "describe", SECRET], capture_output=True)
if exists.returncode == 0:
    sys.exit(f"{SECRET} already exists; not overwriting")

jwk = wba.new_jwk()
subprocess.run(["gcloud", "secrets", "create", SECRET, "--replication-policy=automatic",
                "--data-file=-"], input=json.dumps(jwk).encode(), check=True,
               capture_output=True)
print("stored", SECRET)
print("public x:", jwk["x"])
print("keyid:", wba.thumbprint(jwk))
