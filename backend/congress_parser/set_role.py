"""
Make an account an admin, or turn it back into a regular user.

    python3 -m congress_parser.set_role someone@example.com admin

The account has to have signed in once, which is what creates it.
"""

import argparse
import sys

from sqlalchemy import func

from congress_db.models import User
from congress_db.session import Session

ROLES = ("user", "admin")


def set_role(session, email: str, role: str) -> bool:
    """Returns False if nobody has signed in with that email"""
    user = (
        session.query(User).filter(func.lower(User.email) == email.lower()).first()
    )
    if user is None:
        return False
    user.role = role
    session.commit()
    return True


def main():
    parser = argparse.ArgumentParser(description="Set an account's role.")
    parser.add_argument("email")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()

    if not set_role(Session(), args.email, args.role):
        sys.exit(f"No account for {args.email}. Sign in on the site once first.")
    print(f"{args.email} is now: {args.role}")


if __name__ == "__main__":
    main()
