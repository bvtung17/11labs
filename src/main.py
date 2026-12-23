import sys

from PySide6.QtWidgets import QApplication

from main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    code = app.exec()
    del window  # pages before profiles (profiles belong to the app)
    return code


if __name__ == "__main__":
    sys.exit(main())
