import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLineEdit

app = QApplication.instance() or QApplication([])

from accounts import Account, account_id_for
from accounts_dialog import AccountsDialog

SECRET = "JBSWY3DPEHPK3PXP"


def acc(email, password="p", secret=""):
    return Account(account_id_for(email), email, password, secret)


def test_rows_prefilled_and_returned():
    rows = [acc("one@x.com", "p1", SECRET), acc("two@x.com", "", "")]
    assert AccountsDialog(rows).accounts() == rows


def test_add_and_remove_rows():
    dialog = AccountsDialog([acc("one@x.com")])
    row = dialog.add_row()
    row.email.setText(" new@x.com ")
    row.password.setText("np")
    row.secret.setText("jbsw y3dp ehpk 3pxp")
    dialog.remove_row(dialog.rows[0])
    assert dialog.accounts() == [acc("new@x.com", "np", SECRET)]


def test_empty_dialog_starts_with_one_row():
    assert len(AccountsDialog([]).rows) == 1


def test_blank_email_rows_dropped():
    dialog = AccountsDialog([acc("one@x.com")])
    dialog.add_row().password.setText("orphan")
    assert [a.email for a in dialog.accounts()] == ["one@x.com"]


def test_duplicate_email_problem():
    dialog = AccountsDialog([acc("one@x.com"), acc("ONE@x.com")])
    assert "ONE@x.com" in dialog.problem()


def test_invalid_secret_problem():
    dialog = AccountsDialog([acc("one@x.com")])
    dialog.rows[0].secret.setText("not base32 !!")
    assert "one@x.com" in dialog.problem()
    dialog.rows[0].secret.setText(SECRET)
    assert dialog.problem() == ""


def test_secrets_hidden_until_toggled():
    dialog = AccountsDialog([acc("one@x.com", "p", SECRET)])
    row = dialog.rows[0]
    assert row.password.echoMode() == QLineEdit.Password
    assert row.secret.echoMode() == QLineEdit.Password
    dialog.show_secrets_check.setChecked(True)
    assert row.password.echoMode() == QLineEdit.Normal
    assert row.secret.echoMode() == QLineEdit.Normal
