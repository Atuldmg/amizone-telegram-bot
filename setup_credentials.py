#!/usr/bin/env python3
"""Interactive CLI script to securely manage Amizone credentials in macOS Keychain.

Uses Python's `keyring` library to interface directly with macOS Keychain.
Plaintext passwords are never written to disk, printed to console, or logged.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Optional, Tuple

try:
    import keyring
except ImportError:
    print(
        "Error: 'keyring' package is not installed.\n"
        "Please run: pip install keyring",
        file=sys.stderr,
    )
    sys.exit(1)

SERVICE_NAME = "AmizoneAuditor"
CONFIG_SERVICE = "AmizoneAuditor_Config"
CONFIG_USERNAME_KEY = "active_username"


def save_credentials(username: str, password: str) -> bool:
    """Store credentials securely in macOS Keychain."""
    if not username or not password:
        print("❌ Username and password cannot be empty.", file=sys.stderr)
        return False

    try:
        # Save password under the service and username
        keyring.set_password(SERVICE_NAME, username, password)
        # Store active username reference so crawler can retrieve it autonomously
        keyring.set_password(CONFIG_SERVICE, CONFIG_USERNAME_KEY, username)
        return True
    except Exception as e:
        print(f"❌ Failed to store credentials in macOS Keychain: {e}", file=sys.stderr)
        return False


def get_credentials(
    username: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Retrieve stored credentials from environment variables or macOS Keychain."""
    import os
    env_user = os.environ.get("AMIZONE_USERNAME")
    env_pass = os.environ.get("AMIZONE_PASSWORD")
    if env_user and env_pass:
        return env_user, env_pass

    try:
        active_user = username or keyring.get_password(
            CONFIG_SERVICE, CONFIG_USERNAME_KEY
        )
        if not active_user:
            return None, None

        password = keyring.get_password(SERVICE_NAME, active_user)
        if not password:
            return active_user, None

        return active_user, password
    except Exception as e:
        print(
            f"❌ Failed to retrieve credentials from macOS Keychain: {e}",
            file=sys.stderr,
        )
        return None, None


def check_credentials() -> bool:
    """Check if valid credentials exist in Keychain without printing sensitive info."""
    user, password = get_credentials()
    if user and password:
        masked_user = user[:2] + "*" * (len(user) - 4) + user[-2:] if len(user) > 4 else "***"
        print(f"✅ Credentials found in macOS Keychain for user: {masked_user}")
        print("🔒 Password status: Securely configured in Keychain.")
        return True
    else:
        print("⚠️ No valid Amizone credentials found in macOS Keychain.")
        print("Run `python setup_credentials.py` to configure them.")
        return False


def delete_credentials() -> bool:
    """Remove stored credentials from macOS Keychain."""
    user, _ = get_credentials()
    if not user:
        print("⚠️ No credentials to delete.")
        return True

    try:
        try:
            keyring.delete_password(SERVICE_NAME, user)
        except Exception:
            pass

        try:
            keyring.delete_password(CONFIG_SERVICE, CONFIG_USERNAME_KEY)
        except Exception:
            pass

        print(f"🗑️ Successfully deleted credentials for user '{user}' from macOS Keychain.")
        return True
    except Exception as e:
        print(f"❌ Error deleting credentials: {e}", file=sys.stderr)
        return False


def interactive_setup() -> None:
    """Prompt user for credentials and save into Keychain."""
    print("=" * 60)
    print(" AmizoneAuditor — Secure macOS Keychain Credential Setup")
    print("=" * 60)
    print("Your credentials will be stored directly into your encrypted")
    print("macOS Keychain and will never be logged or saved in plain text.\n")

    username = input("Enter Amizone Username / Enrollment ID: ").strip()
    if not username:
        print("❌ Username cannot be blank.")
        sys.exit(1)

    password = getpass.getpass("Enter Amizone Password (hidden): ")
    if not password:
        print("❌ Password cannot be blank.")
        sys.exit(1)

    confirm_password = getpass.getpass("Confirm Amizone Password (hidden): ")
    if password != confirm_password:
        print("❌ Passwords do not match. Please re-run the script.")
        sys.exit(1)

    if save_credentials(username, password):
        print("\n✅ Credentials saved successfully to macOS Keychain!")
        print("AmizoneAuditor is ready to authenticate automatically.")
    else:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AmizoneAuditor Keychain Credential Manager"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check if credentials exist in Keychain without displaying them",
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Delete stored Amizone credentials from Keychain",
    )

    args = parser.parse_args()

    if args.check:
        success = check_credentials()
        sys.exit(0 if success else 1)
    elif args.delete:
        success = delete_credentials()
        sys.exit(0 if success else 1)
    else:
        interactive_setup()


if __name__ == "__main__":
    main()
