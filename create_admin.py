r"""Small terminal helper to manage admin accounts in my_smarttransit.users.

Run with:  .\.venv\Scripts\python.exe create_admin.py
Public /auth/register blocks role="admin", so admins are added and edited here.
"""

from getpass import getpass
import pymysql
from werkzeug.security import generate_password_hash

from app import get_connection


def list_admins():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, full_name, email, role, created_at
                FROM users
                WHERE role = 'admin'
                ORDER BY id
                """
            )
            rows = cur.fetchall()

    if not rows:
        print("No admin accounts found.")
        return

    print("\nCurrent admins:")
    for row in rows:
        print(f"  id={row['id']} | {row['full_name']} | {row['email']}")
    print()


def add_admin():
    full_name = input("Admin full name: ").strip()
    email = input("Admin email: ").strip().lower()
    password = getpass("Password (hidden, 8-72 chars): ")

    if not full_name or len(full_name) > 100:
        print("Error: full name is required (max 100 characters).")
        return
    if not email or "@" not in email or len(email) > 150:
        print("Error: enter a valid email address.")
        return
    if len(password) < 8 or len(password) > 72:
        print("Error: password must be 8 to 72 characters.")
        return

    password_hash = generate_password_hash(password)
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash, role)
                    VALUES (%s, %s, %s, 'admin')
                    """,
                    (full_name, email, password_hash),
                )
                admin_id = cur.lastrowid
            conn.commit()
    except pymysql.err.IntegrityError:
        print(f"Error: an account with email '{email}' already exists.")
        return

    print(f"Admin created: id={admin_id} | {full_name} | {email}")


def edit_admin():
    list_admins()
    raw_id = input("Enter the admin id to edit: ").strip()
    if not raw_id.isdigit():
        print("Error: enter a valid numeric id.")
        return
    admin_id = int(raw_id)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, full_name, email FROM users WHERE id = %s AND role = 'admin'",
                (admin_id,),
            )
            admin = cur.fetchone()
            if not admin:
                print("Error: admin not found.")
                return

            print("Press Enter to keep the current value.")
            new_name = input(f"New full name [{admin['full_name']}]: ").strip() or admin["full_name"]
            new_email = (input(f"New email [{admin['email']}]: ").strip().lower() or admin["email"])
            new_password = getpass("New password (hidden, leave blank to keep current): ")

            if len(new_name) > 100:
                print("Error: full name max 100 characters.")
                return
            if "@" not in new_email or len(new_email) > 150:
                print("Error: enter a valid email address.")
                return
            if new_password and (len(new_password) < 8 or len(new_password) > 72):
                print("Error: password must be 8 to 72 characters.")
                return

            try:
                if new_password:
                    password_hash = generate_password_hash(new_password)
                    cur.execute(
                        """
                        UPDATE users
                        SET full_name = %s, email = %s, password_hash = %s
                        WHERE id = %s AND role = 'admin'
                        """,
                        (new_name, new_email, password_hash, admin_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE users
                        SET full_name = %s, email = %s
                        WHERE id = %s AND role = 'admin'
                        """,
                        (new_name, new_email, admin_id),
                    )
                conn.commit()
            except pymysql.err.IntegrityError:
                print(f"Error: email '{new_email}' is already used by another account.")
                return

    print(f"Admin updated: id={admin_id} | {new_name} | {new_email}")


def main():
    print("1) List admins")
    print("2) Add a new admin")
    print("3) Edit an existing admin (name / email / password)")
    choice = input("Choose 1, 2, or 3: ").strip()
    if choice == "1":
        list_admins()
    elif choice == "2":
        add_admin()
    elif choice == "3":
        edit_admin()
    else:
        print("Invalid choice.")


if __name__ == "__main__":
    main()
