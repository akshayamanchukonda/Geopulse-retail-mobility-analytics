"""
GeoPulse – Snowflake Python Connector Verification Script
Location: scripts/test_snowflake_python_connection.py

Verifies connectivity between Python and Snowflake Data Cloud using the official
snowflake-connector-python package.

Security & Safety Constraints:
- Zero hardcoded passwords, tokens, or private keys.
- Never prints or logs credentials or tokens.
- Supports externalbrowser, Snowflake username/password, and connection profiles.
- Executes read-only metadata verification query.
- Does NOT create or alter warehouses, databases, schemas, or paid cloud resources.
"""

import os
import sys
import getpass
from pathlib import Path
from typing import Dict, Any, Optional

try:
    import snowflake.connector
    from snowflake.connector.errors import DatabaseError, OperationalError, ProgrammingError
except ImportError:
    print("[ERROR] snowflake-connector-python is not installed in the active Python environment.", file=sys.stderr)
    print("        Install it inside your virtual environment using:", file=sys.stderr)
    print("        pip install snowflake-connector-python", file=sys.stderr)
    sys.exit(1)


# Attempt to load .env if available
def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass


def read_snowflake_connections_toml() -> Dict[str, str]:
    """Parse ~/.snowflake/connections.toml fallback for account/user defaults."""
    connections_file = Path.home() / ".snowflake" / "connections.toml"
    config: Dict[str, str] = {}
    if not connections_file.exists():
        return config
    try:
        with open(connections_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    config[k.strip().lower()] = v.strip().strip("'\"")
    except Exception:
        pass
    return config


def get_snowflake_config() -> Dict[str, Any]:
    """Gather configuration from environment variables, .env, or connections.toml."""
    base_dir = Path(__file__).resolve().parent.parent
    load_env_file(base_dir / ".env")
    toml_cfg = read_snowflake_connections_toml()

    account = (
        os.getenv("SNOWFLAKE_ACCOUNT")
        or toml_cfg.get("account")
        or "MTQYIST-WL54051"
    )
    user = (
        os.getenv("SNOWFLAKE_USER")
        or toml_cfg.get("user")
        or "Akshaya131207"
    )
    role = os.getenv("SNOWFLAKE_ROLE", "ACCOUNTADMIN")
    warehouse = os.getenv("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH")
    database = os.getenv("SNOWFLAKE_DATABASE") or None
    schema = os.getenv("SNOWFLAKE_SCHEMA") or None
    authenticator = os.getenv("SNOWFLAKE_AUTHENTICATOR", "externalbrowser")
    password = os.getenv("SNOWFLAKE_PASSWORD") or None

    return {
        "account": account,
        "user": user,
        "role": role,
        "warehouse": warehouse,
        "database": database,
        "schema": schema,
        "authenticator": authenticator,
        "password": password,
    }


def execute_verification_query(conn) -> Dict[str, Any]:
    """Execute the safe read-only verification query and return parsed results."""
    verification_query = """
    SELECT
        CURRENT_ACCOUNT() AS ACCOUNT_NAME,
        CURRENT_USER() AS USER_NAME,
        CURRENT_ROLE() AS ACTIVE_ROLE,
        CURRENT_WAREHOUSE() AS ACTIVE_WAREHOUSE,
        CURRENT_DATABASE() AS ACTIVE_DATABASE,
        CURRENT_SCHEMA() AS ACTIVE_SCHEMA,
        CURRENT_VERSION() AS SNOWFLAKE_VERSION;
    """
    cursor = conn.cursor()
    try:
        cursor.execute(verification_query)
        row = cursor.fetchone()
        columns = [col[0] for col in cursor.description]
        return dict(zip(columns, row))
    finally:
        cursor.close()


def main():
    print("=" * 75)
    print("  GeoPulse: Snowflake Python Connector Verification Test")
    print("=" * 75)

    print(f"  Python Runtime       : {sys.version.split()[0]}")
    print(f"  Connector Package    : snowflake-connector-python v{snowflake.connector.__version__}")
    print(f"  Executable Path      : {sys.executable}")
    print("-" * 75)

    cfg = get_snowflake_config()
    print(f"  Target Account       : {cfg['account']}")
    print(f"  Target User          : {cfg['user']}")
    print(f"  Requested Role       : {cfg['role']}")
    print(f"  Requested Warehouse  : {cfg['warehouse']}")
    print(f"  Requested Database   : {cfg['database'] or '(Not set / Default)'}")
    print(f"  Requested Schema     : {cfg['schema'] or '(Not set / Default)'}")
    print(f"  Initial Authenticator: {cfg['authenticator']}")
    print("-" * 75)

    conn = None
    auth_used = cfg["authenticator"]

    # Attempt 1: Connect using preferred authenticator (e.g. externalbrowser)
    try:
        print(f"\n[ATTEMPT 1] Initiating connection with authenticator='{auth_used}'...")
        conn_params = {
            "account": cfg["account"],
            "user": cfg["user"],
            "role": cfg["role"],
            "warehouse": cfg["warehouse"],
            "authenticator": auth_used,
            "login_timeout": 30,
        }
        if cfg["database"]:
            conn_params["database"] = cfg["database"]
        if cfg["schema"]:
            conn_params["schema"] = cfg["schema"]
        if auth_used.lower() in ("snowflake", "default") and cfg["password"]:
            conn_params["password"] = cfg["password"]

        conn = snowflake.connector.connect(**conn_params)
        print("[SUCCESS] Connection established successfully via preferred authenticator!")

    except DatabaseError as dbe:
        err_msg = str(dbe)
        print(f"[NOTICE] Preferred authentication with '{auth_used}' failed.")

        # Check for SAML SSO not configured on account (Code 390190)
        if "390190" in err_msg or "SAML Identity Provider" in err_msg:
            print("         Reason: SAML Identity Provider (SSO) is not configured on this Snowflake account.")
            print("         Account requires Snowflake Native authentication (password/OAuth/Key-Pair).")

            # Fallback check for password (from env or interactive secure prompt)
            pwd = cfg["password"]
            if not pwd and sys.stdin.isatty():
                try:
                    pwd = getpass.getpass(f"\n[INPUT] Enter password for Snowflake user '{cfg['user']}' (will not echo): ")
                except Exception:
                    pwd = None

            if pwd:
                print("\n[ATTEMPT 2] Retrying connection using Snowflake native authentication (username/password)...")
                try:
                    conn_params["authenticator"] = "snowflake"
                    conn_params["password"] = pwd
                    conn = snowflake.connector.connect(**conn_params)
                    auth_used = "snowflake (username/password)"
                    print("[SUCCESS] Connection established successfully using Snowflake native authentication!")
                except Exception as p_err:
                    print(f"[FATAL] Native password authentication failed: {p_err}", file=sys.stderr)
                    sys.exit(1)
            else:
                print("\n[NEXT STEP] To verify via Python without SAML SSO:")
                print("            1. Set your password temporarily in your shell or .env file:")
                print("               $env:SNOWFLAKE_PASSWORD = \"YourPassword\"  (PowerShell)")
                print("               or set SNOWFLAKE_PASSWORD in a local .env file.")
                print("            2. Re-run this verification script:")
                print(f"               {sys.executable} scripts/test_snowflake_python_connection.py")
                print("\n[INFO] VS Code Extension Note:")
                print("       The VS Code Snowflake extension authenticates via an internal OAuth loopback")
                print("       (OAUTH_AUTHORIZATION_CODE) configured in ~/.snowflake/connections.toml.")
                print("-" * 75)
                return

        elif "timed out" in err_msg.lower():
            print("         Reason: Browser login handshake timed out.")
            print("-" * 75)
            return
        else:
            print(f"[ERROR] Database error during connection: {err_msg}", file=sys.stderr)
            return

    except Exception as e:
        print(f"[ERROR] Unexpected connection error: {e}", file=sys.stderr)
        return

    # Execute read-only verification query
    try:
        print("\n[EXEC] Running safe read-only verification query:")
        print("       SELECT CURRENT_ACCOUNT(), CURRENT_USER(), CURRENT_ROLE(),")
        print("              CURRENT_WAREHOUSE(), CURRENT_DATABASE(), CURRENT_SCHEMA(),")
        print("              CURRENT_VERSION();\n")

        results = execute_verification_query(conn)

        print("=" * 75)
        print("  SNOWFLAKE CONNECTION VERIFICATION RESULTS")
        print("=" * 75)
        for key, val in results.items():
            print(f"  {key:<22}: {val}")
        print("=" * 75)

        # Inspect warehouse configuration status
        active_wh = results.get("ACTIVE_WAREHOUSE")
        if not active_wh or active_wh == "None":
            print("\n[WARNING] ACTIVE_WAREHOUSE is currently None.")
            print("          Ensure 'COMPUTE_WH' is selected or execute: USE WAREHOUSE COMPUTE_WH;")
        else:
            print(f"\n[PASS] Active warehouse verified: {active_wh}")

        print(f"[PASS] Authentication method utilized: {auth_used}")
        print("[PASS] Read-only verification query executed successfully!")

    except Exception as q_err:
        print(f"[ERROR] Failed to execute verification query: {q_err}", file=sys.stderr)
    finally:
        if conn and not conn.is_closed():
            conn.close()
            print("[INFO] Connection closed cleanly.")


if __name__ == "__main__":
    main()
