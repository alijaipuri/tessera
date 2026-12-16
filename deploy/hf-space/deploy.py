"""Build the Hugging Face Space from this repo and upload it.

    python deploy/hf-space/deploy.py <hf-username>/<space-name>

Uses the login saved by `hf auth login`. Creates the Space (Docker SDK, public) if it does not exist yet.
Uploads only what the container needs: the tessera package, requirements, pyproject, Dockerfile and README.
"""
import os
import shutil
import sys
import tempfile

from huggingface_hub import HfApi

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HERE = os.path.dirname(os.path.abspath(__file__))


def build(dst: str) -> None:
    shutil.copytree(os.path.join(ROOT, "tessera"), os.path.join(dst, "tessera"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.so", "*.dylib", "build"))
    for f in ("requirements.txt", "pyproject.toml"):
        shutil.copy(os.path.join(ROOT, f), dst)
    for f in ("Dockerfile", "README.md"):
        shutil.copy(os.path.join(HERE, f), dst)


def main() -> None:
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        sys.exit(__doc__)
    repo = sys.argv[1]
    api = HfApi()
    print("signed in to Hugging Face as", api.whoami()["name"])
    api.create_repo(repo, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        build(d)
        api.upload_folder(folder_path=d, repo_id=repo, repo_type="space",
                          commit_message="Deploy Tessera web demo", delete_patterns=["tessera/**"])
    print(f"uploaded. Build log and app: https://huggingface.co/spaces/{repo}")


if __name__ == "__main__":
    main()
