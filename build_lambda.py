#!/usr/bin/env python3
"""Build the Lambda deployment package locally (no Docker required).

Installs dependencies from requirements-lambda.txt and copies the
backend/ module into a build/ directory ready for CDK Code.from_asset.
"""

import os
import shutil
import subprocess
import sys


BUILD_DIR = os.path.join(os.path.dirname(__file__), "build", "lambda_package")
REQUIREMENTS = os.path.join(os.path.dirname(__file__), "requirements-lambda.txt")
BACKEND_DIR = os.path.join(os.path.dirname(__file__), "backend")


def build() -> None:
    """Build the Lambda package into build/lambda_package/."""
    # Clean previous build
    if os.path.exists(BUILD_DIR):
        shutil.rmtree(BUILD_DIR)
    os.makedirs(BUILD_DIR, exist_ok=True)

    # Install dependencies
    subprocess.check_call([
        sys.executable, "-m", "pip", "install",
        "-r", REQUIREMENTS,
        "-t", BUILD_DIR,
        "--quiet",
        "--platform", "manylinux2014_x86_64",
        "--python-version", "3.12",
        "--only-binary=:all:",
    ])

    # Copy backend module
    dest = os.path.join(BUILD_DIR, "backend")
    shutil.copytree(BACKEND_DIR, dest, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc",
    ))

    print(f"Lambda package built at: {BUILD_DIR}")


if __name__ == "__main__":
    build()
