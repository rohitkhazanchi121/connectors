import os
from unittest.mock import patch

import pytest
import yaml

from connecthub.utilities import Utilities


@pytest.fixture
def utilities():
    sql_dir = os.path.dirname(__file__)
    return Utilities(sql_dir)


def test_read_sql_file_success(utilities):
    sql_file = "test.sql"
    expected_sql = "SELECT * FROM test_table"
    sql = utilities.read_file(sql_file)
    assert sql == expected_sql


def test_read_sql_file_file_not_found(utilities, caplog):
    sql_file = "test1.sql"
    with pytest.raises(FileNotFoundError, match="No such file or directory"):
        utilities.read_file(sql_file)
    assert any("SQL File not found: test1.sql" in message for message in caplog.text.split("\n")), (
        "Expected Error not found in logs"
    )


def test_read_sql_file_exception(utilities, caplog):
    sql_file = "test.sql"

    with patch("builtins.open", side_effect=Exception("Error in format of SQL file")):
        with pytest.raises(Exception, match="Error in format of SQL file"):
            utilities.read_file(sql_file)

        assert any(
            "Error reading SQL file test.sql" in message for message in caplog.text.split("\n")
        ), "Expected Error not found in logs"


def test_read_yaml_file_success(utilities):
    yaml_file = "test.yaml"
    expected_yaml = {"key": "value"}
    yaml = utilities.read_yaml_file(yaml_file)
    assert yaml == expected_yaml


def test_read_file_not_found_exception(utilities, caplog):
    yaml_file = "test1.yaml"
    with pytest.raises(FileNotFoundError, match="No such file or directory:"):
        utilities.read_yaml_file(yaml_file)
    assert any(
        "Error is locating Config file:" in message for message in caplog.text.split("\n")
    ), "Expected Error not found in logs"


def test_read_yaml_file_yaml_exception(utilities, caplog):
    yaml_file = "unformatted.yaml"
    with pytest.raises(yaml.YAMLError, match="mapping values are not allowed here"):
        utilities.read_yaml_file(yaml_file)
    assert any("Error in reading config yaml" in message for message in caplog.text.split("\n")), (
        "Expected Error not found in logs"
    )


def test_read_yaml_file_exception(utilities, caplog):
    yaml_file = "test3.yaml"

    with patch("builtins.open", side_effect=Exception("Error reading yaml file test3")):
        with pytest.raises(Exception, match="Error reading yaml file test3"):
            utilities.read_yaml_file(yaml_file)

        assert any(
            "Error reading yaml file test3.yaml" in message for message in caplog.text.split("\n")
        ), "Expected Error not"
