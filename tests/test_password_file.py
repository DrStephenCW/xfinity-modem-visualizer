""" The password file may come from Notepad or PowerShell on Windows. """
import pytest

import ModemCheck


@pytest.mark.parametrize('raw', [
    b'pa ss\n',                                   # Linux editor
    b'pa ss\r\n',                                 # Windows line ending
    b'\xef\xbb\xbfpa ss\r\n',                     # Notepad UTF-8 with BOM
    'pa ss\r\n'.encode('utf-16'),                 # PowerShell >, Out-File
    b'pa ss',                                     # no line ending at all
    b'pa ss\nsecond line\n',                      # only the first line
])
def test_read_password(tmp_path, raw):
    path = tmp_path / 'pw'
    path.write_bytes(raw)
    assert ModemCheck.read_password(str(path)) == 'pa ss'


def test_empty_password_file(tmp_path):
    path = tmp_path / 'pw'
    path.write_bytes(b'')
    assert ModemCheck.read_password(str(path)) == ''
