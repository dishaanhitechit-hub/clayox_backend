"""Encrypts single values, such as bank account numbers, before they are stored."""
from cryptography.fernet import Fernet, MultiFernet
from flask import current_app


def _cipher() -> MultiFernet:
    return MultiFernet([Fernet(key) for key in current_app.config["ENCRYPTION_KEYS"]])


def encrypt(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _cipher().decrypt(value.encode()).decode()
