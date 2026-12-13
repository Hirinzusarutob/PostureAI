import getpass
import sqlite3

from auth_database import create_user, get_connection

print("\n========== POSTUREAI ADMIN BOOTSTRAP ==========")

with get_connection() as connection:
    admin_count = connection.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'admin'"
    ).fetchone()[0]

if admin_count:
    raise SystemExit(
        "An administrator already exists. Bootstrap cancelled."
    )

username = input("Administrator username: ").strip()
email = input("Administrator email: ").strip()
full_name = input("Administrator display name: ").strip()

password = getpass.getpass("Administrator password (minimum 10 characters): ")
confirmation = getpass.getpass("Confirm administrator password: ")

if password != confirmation:
    raise SystemExit("Passwords do not match. No account was created.")

if len(password) < 10:
    raise SystemExit("Password must contain at least 10 characters.")

try:
    user_id = create_user(
        username=username,
        email=email,
        password=password,
        role="admin",
        full_name=full_name
    )
except (ValueError, sqlite3.IntegrityError) as error:
    raise SystemExit(f"Administrator creation failed: {error}")

print("\nADMINISTRATOR CREATED SUCCESSFULLY")
print(f"Account ID: {user_id}")
print(f"Username: {username}")
print(f"Email: {email}")
print("Role: ADMIN")
print("Password: stored as a secure hash; not displayed.")
