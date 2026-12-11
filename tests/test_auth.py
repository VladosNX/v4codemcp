from pathlib import Path

from v4codemcp.auth import read_or_create_token, rotate_token, token_matches


def test_token_is_created_once_and_rotated(tmp_path: Path):
    token_file = tmp_path / "config" / "token"
    first, created = read_or_create_token(token_file)
    second, created_again = read_or_create_token(token_file)
    assert created is True
    assert created_again is False
    assert first == second
    assert token_file.stat().st_mode & 0o777 == 0o600

    replacement = rotate_token(token_file)
    assert replacement != first
    assert token_matches(replacement, replacement)
    assert not token_matches(replacement, first)


def test_token_comparison_rejects_missing_token():
    assert not token_matches("secret", None)
    assert not token_matches("secret", "wrong")
