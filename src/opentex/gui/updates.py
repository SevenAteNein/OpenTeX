"""The offer of a newer OpenTeX: on the main screen, in the settings, and after the window has closed."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QFileSystemWatcher, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox, QVBoxLayout, QWidget

from opentex.core import relaunch
from opentex.core import updates as u
from opentex.core.i18n import tr
from opentex.core.settings import Settings

IDLE, CHECKING, CURRENT, AVAILABLE, WORKING, READY, FAILED = "idle", "checking", "current", "available", "working", "ready", "failed"
PATIENCE_S = 300  # how long OpenTeX stays after its window has closed
AGAIN_MS = 20 * 60 * 1000  # until it looks again whether a new version has passed its tests


class Updater(QObject):
    """One for the whole program: it goes on when a window is replaced by another."""

    changed = Signal()
    ended = Signal()  # a check or an installation, however it went
    _said = Signal(str)
    _done = Signal(object, str)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.state, self.version, self.said = IDLE, "", ""
        self.command: list[str] = []  # starts the new version
        self._way: u.Way | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._then = lambda _result, _why: None
        self._over = False  # another OpenTeX has taken over
        self._again = QTimer(self, singleShot=True, timeout=self.check)
        self._said.connect(self._say, Qt.QueuedConnection)
        self._done.connect(lambda result, why: self._then(result, why), Qt.QueuedConnection)

    @property
    def way(self) -> u.Way:
        if self._way is None:
            self._way = u.find_way()
        return self._way

    @property
    def busy(self) -> bool:
        return self.state in (CHECKING, WORKING)

    def _set(self, state: str, said: str = "") -> None:
        self.state, self.said = state, said
        self.changed.emit()

    def _say(self, text: str) -> None:
        if self.state == WORKING:
            self._set(WORKING, text)

    def _start(self, work, then) -> None:
        """Run `work` in the background, and `then` with what it returned or why it failed."""
        self._stop.clear()
        self._then = then

        def run() -> None:
            result, why = None, ""
            try:
                result = work()
            except u.UpdateError as e:
                why = str(e)
            except Exception as e:  # noqa: BLE001
                why = tr("The update could not be installed: {error}", error=e)
            try:
                self._done.emit(result, why)
            except RuntimeError:  # the program is ending
                pass

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    # ── looking ──

    def check(self) -> None:
        if self.busy or self.state == READY:
            return
        self._set(CHECKING, tr("Looking for updates…"))

        def look() -> tuple[str, bool]:
            version = u.newest(self.way) or ""
            newer = u.is_newer(version)
            return version, newer and u.is_tested(self.way, version)

        self._start(look, self._checked)

    def _checked(self, found: tuple[str, bool] | None, why: str) -> None:
        version, tested = found or ("", False)
        if why:
            self._set(FAILED, why)
        elif u.is_newer(version) and not tested:
            self._set(CURRENT, tr("ver.{version} has not passed its tests yet. It is offered here once it has.", version=version))
            self._again.start(AGAIN_MS)
        elif tested:
            self.version = version
            self._set(AVAILABLE, tr("ver.{version} is available.", version=version))
        else:
            self._set(CURRENT, tr("OpenTeX is up to date!"))
        self.ended.emit()

    # ── installing ──

    def install(self) -> None:
        if self.busy or not self.version or not self.way.alone:
            return
        self._set(WORKING, tr("Installing ver.{version}", version=self.version))
        way, version = self.way, self.version
        if sys.platform == "win32" and way.kind != u.APP:  # nothing to do before OpenTeX has ended
            self._installed(u.restart_command(way), "")
            return
        self._start(lambda: u.install(way, version, self._said.emit, self._stop.is_set), self._installed)

    def _installed(self, command: list[str] | None, why: str) -> None:
        if why:
            self._set(FAILED, why)
        else:
            self.command = command or []
            self._set(READY)
        self.ended.emit()

    def wanted_now(self, window: QWidget) -> None:
        """ "Update now" was pressed."""
        if self.way.alone:
            self.install()
        elif self.way.flake:
            self._in_flake(window)
        else:
            by = "git pull" if self.way.kind == u.SOURCE else tr("your system's package manager")
            QMessageBox.information(window, tr("Updates"), tr("This OpenTeX is updated with what installed it: {program}", program=by))

    def _in_flake(self, window: QWidget) -> None:
        folder = u.find_flake(self.settings.update_flake)
        if not folder:
            text = tr("OpenTeX is part of your own Nix configuration. Choose the folder with its flake.nix.")
            if QMessageBox.information(window, tr("Updates"), text, QMessageBox.Ok | QMessageBox.Cancel) != QMessageBox.Ok:
                return
            chosen = QFileDialog.getExistingDirectory(window, tr("Folder with flake.nix"), str(Path.home()))
            if not chosen:
                return
            if not u.flake_input(Path(chosen)):
                QMessageBox.warning(
                    window, tr("Updates"), tr("The flake in {folder} does not have OpenTeX among its inputs.", folder=chosen)
                )
                return
            folder = Path(chosen).resolve()
            self.settings.update_flake = str(folder)
            self.settings.save()
        script = u.flake_script(self.way, folder)
        box = QMessageBox(QMessageBox.Question, tr("Updates"), tr("These commands update OpenTeX as a part of your own Nix configuration:"))
        box.setParent(window, box.windowFlags())
        box.setInformativeText(script)
        run = box.addButton(tr("Run in a Terminal"), QMessageBox.AcceptRole)
        copy = box.addButton(tr("Copy"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is copy:
            QApplication.clipboard().setText(script)
        elif box.clickedButton() is run:
            if u.run_in_terminal(script):
                self._set(AVAILABLE, tr("Once the terminal is done, it asks whether to restart OpenTeX."))
            else:
                QApplication.clipboard().setText(script)
                QMessageBox.information(window, tr("Updates"), tr("No terminal was found. The commands are on the clipboard."))

    # ── the end of the program ──

    def listen(self) -> None:
        """An update in a terminal may ask this OpenTeX to close, so that the new one can start."""
        try:
            relaunch.announce()
        except OSError:
            return
        self._ear = QFileSystemWatcher([str(relaunch.folder())], self)
        self._ear.directoryChanged.connect(lambda _d: relaunch.asked() and QTimer.singleShot(0, self.make_way))

    def make_way(self) -> None:
        app = QApplication.instance()
        window, project = getattr(app, "opentex_window", None), ""
        if window and window.isVisible():
            if window.workspace:
                project = str(window.workspace.project.root)
                window.workspace.save_all(compile_after=False, wait=True)
            window.close()
        relaunch.answer(project)
        self._over = True
        app.quit()

    def restart(self, window: QWidget, project: str = "") -> None:
        """Close, and start the new version."""
        if self.state != READY:
            return
        command = [*self.command, *(["gui", project] if project else [])]
        if not window.close():
            return
        if sys.platform == "win32":
            u.finish_on_windows(self.way, command)
        else:
            subprocess.Popen(
                command,
                env=u.outside_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        self._over = True
        QApplication.quit()

    def after_closing(self) -> bool:
        """The window is closed: install what is new, if that is wanted. True if somebody wants the window back."""
        if self._over:
            return False
        if self.state == READY:  # installed while it was open; on Windows this is when it happens
            if sys.platform == "win32":
                u.finish_on_windows(self.way)
            return False
        if not (self.settings.update_on_close or self.state == WORKING) or not self.way.alone:
            return False
        app, loop, back = QApplication.instance(), QEventLoop(), []
        begun = time.monotonic()

        def go_on() -> None:
            if self.state == AVAILABLE:
                self.install()
            if not self.busy:
                loop.quit()

        def came_back(state) -> None:
            if state == Qt.ApplicationActive and time.monotonic() > begun + 1:
                back.append(True)
                loop.quit()

        def late() -> None:
            if time.monotonic() > begun + PATIENCE_S:
                loop.quit()

        self.ended.connect(go_on, Qt.QueuedConnection)
        clock = QTimer(self, interval=1000, timeout=late)
        clock.start()
        if sys.platform == "darwin":  # elsewhere, another start is another program
            app.applicationStateChanged.connect(came_back)
        if self.state in (IDLE, CURRENT, FAILED):
            self.check()
        QTimer.singleShot(0, go_on)
        loop.exec()
        clock.stop()
        self.ended.disconnect(go_on)
        if sys.platform == "darwin":
            app.applicationStateChanged.disconnect(came_back)
        if back:
            return True
        self._stop.set()
        if self._thread:
            self._thread.join(3)
        if self.state == READY and sys.platform == "win32":
            u.finish_on_windows(self.way)
        return False


class UpdateNotice(QWidget):
    """At the bottom right of the main screen, when there is something to say."""

    settings_wanted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.updater: Updater | None = None
        self.title, self.text = QLabel(), QLabel()
        self.title.setObjectName("h2")
        self.text.setObjectName("muted")
        self.text.linkActivated.connect(self._follow)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        for lab in (self.title, self.text):
            lab.setAlignment(Qt.AlignRight)
            lay.addWidget(lab)
        self.hide()

    def follow(self, updater: Updater) -> None:
        self.updater = updater
        updater.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        up = self.updater
        if not up or not up.version or up.state not in (AVAILABLE, WORKING, READY, FAILED):
            self.hide()
            return
        settings = tr('You can also change settings related to updates in <a href="settings">Settings &gt; General</a>')
        self.title.setText(tr("A new update is available: ver.{version}", version=up.version))
        if up.state == AVAILABLE:
            self.text.setText(tr('Would you like to <a href="now">update now</a>?') + " " + settings)
        elif up.state == WORKING:
            self.text.setText(up.said + "…")
        elif up.state == READY:
            if sys.platform == "win32":
                self.text.setText(tr('OpenTeX has to close for it. <a href="restart">Update and restart</a>'))
            else:
                self.title.setText(tr("ver.{version} is installed", version=up.version))
                self.text.setText(tr('It is there from the next start. <a href="restart">Restart now</a>'))
        else:
            self.text.setText(tr('The update did not work. <a href="why">Why?</a> <a href="now">Try again</a>'))
        self.show()

    def _follow(self, link: str) -> None:
        if link == "settings":
            self.settings_wanted.emit()
        elif link == "now":
            self.updater.wanted_now(self.window())
        elif link == "restart":
            self.updater.restart(self.window())
        elif link == "why":
            QMessageBox.warning(self.window(), tr("Updates"), self.updater.said)
