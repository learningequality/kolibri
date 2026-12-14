from kolibri.deployment.default.sqlite_db_names import get_sqlite_database_path
from kolibri.utils import conf

SQLITE_TIMEOUT = 100


def get_postgres_ssl_options(database_options):
    ssl_mode = database_options["DATABASE_SSL_MODE"]
    if ssl_mode == "disable":
        return {}

    ssl_options = {"sslmode": ssl_mode}
    ssl_root_cert = database_options["DATABASE_SSL_ROOT_CERT"].strip()
    if ssl_root_cert:
        ssl_options["sslrootcert"] = ssl_root_cert
    return ssl_options


def get_sqlite_connection_params():
    return {
        "database": get_sqlite_database_path("default"),
        "timeout": SQLITE_TIMEOUT,
    }


def get_postgres_connection_params():
    options = conf.OPTIONS["Database"]
    params = {
        "dbname": options["DATABASE_NAME"],
        "user": options["DATABASE_USER"],
        "password": options["DATABASE_PASSWORD"],
        "host": options["DATABASE_HOST"],
        "port": options["DATABASE_PORT"],
        **get_postgres_ssl_options(options),
    }
    return {key: value for key, value in params.items() if value}
