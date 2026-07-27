from sqlalchemy.engine import URL

from connecthub.helpers.dbconfig import DBConfig, DBDriver


def test_get_sqlalchemy_postgres_url_with_and_without_credentials():
    cfg = DBConfig(
        driver=DBDriver.POSTGRES,
        host="db.example",
        port=5432,
        dbname="mydb",
        user="alice",
        password="s3cret",
    )

    url_with_creds = cfg.get_sqlalchemy_postgres_url(include_credentials=True)
    assert isinstance(url_with_creds, URL)
    assert url_with_creds.drivername == "postgresql+psycopg"
    assert url_with_creds.username == "alice"
    assert url_with_creds.password == "s3cret"
    assert url_with_creds.host == "db.example"
    assert url_with_creds.port == 5432
    assert url_with_creds.database == "mydb"

    url_no_creds = cfg.get_sqlalchemy_postgres_url(include_credentials=False)
    assert url_no_creds.username is None
    assert url_no_creds.password is None
    assert url_no_creds.host == "db.example"
    assert url_no_creds.port == 5432
    assert url_no_creds.database == "mydb"
