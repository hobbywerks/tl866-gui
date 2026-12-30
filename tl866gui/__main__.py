"""Start the app:  python -m tl866gui"""
import sys

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen

from . import __version__
from .db import Database, find_share_dir


def main():
    QCoreApplication.setOrganizationName("tl866-gui")
    QCoreApplication.setApplicationName("tl866-gui")
    app = QApplication(sys.argv)
    app.setApplicationVersion(__version__)
    from .wheelguard import install as guard_wheel
    guard_wheel(app)          # the wheel doesn't change drop-downs the pointer only passes over
    import os
    from PySide6.QtGui import QIcon
    in_flatpak = os.path.exists("/.flatpak-info")
    app.setDesktopFileName("io.github.hobbywerks.tl866-gui" if in_flatpak else "tl866-gui")
    app.setApplicationDisplayName("TL866 Programmer")
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "icon.svg")))
    from .singleinstance import SingleInstance
    single = SingleInstance()
    if single.already_running():
        return 0          # the running copy has been brought to the front
    share = find_share_dir()
    if not share:
        QMessageBox.critical(None, "tl866-gui", "minipro's chip list (infoic.xml) wasn't found.\n\n"
                             "Install minipro first (bash ~/tl866-gui/install.sh).")
        return 1
    from PySide6.QtCore import QSettings
    db = Database(share, QSettings().value("model", "tl866a"))   # the model used last time
    from .mainwindow import MainWindow
    w = MainWindow(db)
    single.listen(w)
    w.show()
    try:
        return app.exec()
    finally:
        single.close()


if __name__ == "__main__":
    sys.exit(main())
