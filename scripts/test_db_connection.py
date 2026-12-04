from sqlalchemy import text

from app.core.database import engine


def test_connection():
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT current_user, current_database(), version()")
            )

            row = result.fetchone()

            print("Database connection successful!")
            print("Current user:", row[0])
            print("Current database:", row[1])
            print("PostgreSQL version:", row[2])

    except Exception as error:
        print("Database connection failed!")
        print(type(error).__name__, error)

    finally:
        engine.dispose()


if __name__ == "__main__":
    test_connection()