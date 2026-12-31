
from database import get_db_connection
from werkzeug.security import generate_password_hash
from getpass import getpass

name = input("Enter conductor name: ")
email = input("Enter conductor email: ")
password = getpass("Create conductor password: ")

password_hash = generate_password_hash(password)

connection = get_db_connection()
cursor = connection.cursor()

query = """
INSERT INTO users (full_name, email, password_hash, role)
VALUES (%s, %s, %s, 'conductor')
"""

try:
    cursor.execute(query, (name, email, password_hash))
    connection.commit()
    print("Conductor account created successfully!")

except Exception as e:
    connection.rollback()
    print("Error:", e)

finally:
    cursor.close()
    connection.close()
