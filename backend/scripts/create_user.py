"""Create a dashboard user. The password is asked for, never passed on the command line.

    uv run python -m scripts.create_user you@example.com --name "Your Name" --role admin
"""

import argparse
from getpass import getpass

from app.dto.dashboard_dtos import UserCreate
from app.service.user_service import create_user

parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("email")
parser.add_argument("--name", required=True)
parser.add_argument("--role", choices=["admin", "agent"], default="agent")
args = parser.parse_args()

password = getpass("Password (at least 10 characters): ")
if password != getpass("Repeat password: "):
    raise SystemExit("Passwords do not match")

user = create_user(UserCreate(email=args.email, full_name=args.name, role=args.role, password=password))
print(f"Created {user['role']} {user['email']} (id {user['id']})")
