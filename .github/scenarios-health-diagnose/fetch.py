"""Download the study's data build into the Hugging Face cache and check its SHA-256."""
import hashlib
import os

from huggingface_hub import hf_hub_download

path = hf_hub_download(
    "policyengine/populace-us", "populace_us_2024.h5", repo_type="dataset", revision=os.environ["DATA_REVISION"]
)
with open(path, "rb") as f:
    got = hashlib.file_digest(f, "sha256").hexdigest()
if got != os.environ["DATA_SHA256"]:
    raise SystemExit(f"wrong data: {got}")
print(path, got)
