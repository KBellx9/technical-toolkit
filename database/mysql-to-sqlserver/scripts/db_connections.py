import keyring
import mysql.connector
import pyodbc


def get_mysql_password():
    password = keyring.get_password("MySQL", "migration_agent")
    if password is None:
        raise RuntimeError("MySQL credential not found.")
    return password


def get_sqlserver_password():
    password = keyring.get_password("SQLServer", "migration_agent")
    if password is None:
        raise RuntimeError("SQL Server credential not found.")
    return password


def connect_mysql():
    return mysql.connector.connect(
        host="localhost",
        user="migration_agent",
        password=get_mysql_password(),
        database="migration_test",
        connection_timeout=10
    )


def connect_sqlserver():
    escaped_password = get_sqlserver_password().replace("}", "}}")

    return pyodbc.connect(
        "DRIVER={ODBC Driver 17 for SQL Server};"
        "SERVER=localhost;"
        "DATABASE=migration_test;"
        "UID=migration_agent;"
        "PWD={" + escaped_password + "};",
        timeout=10
    )
