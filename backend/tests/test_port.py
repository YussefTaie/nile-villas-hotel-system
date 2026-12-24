import pytest

from app.core.config import parse_port


@pytest.mark.parametrize("value", ["abc", "", "0", "65536", "-1", "2.5"])
def test_invalid_port_has_readable_error(value):
    with pytest.raises(ValueError, match="PORT must be an integer between 1 and 65535"):
        parse_port(value)


@pytest.mark.parametrize("value, expected", [("1", 1), ("8000", 8000), ("65535", 65535)])
def test_valid_port(value, expected):
    assert parse_port(value) == expected
