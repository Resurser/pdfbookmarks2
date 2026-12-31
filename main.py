"""Вікно програми на Kivy. Обробка PDF — у core.py."""
import os
import queue
import threading
from contextlib import redirect_stdout

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.properties import (
    BooleanProperty, ListProperty, NumericProperty, ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.popup import Popup
from kivy.uix.recycleview.views import RecycleDataViewBehavior
from kivy.utils import platform

import core

ANDROID_STORAGE = "/storage/emulated/0"
LOG_LINES = 500

KV = """
#:import dp kivy.metrics.dp

<Btn@Button>:
    size_hint_y: None
    height: dp(48)
    font_size: "15sp"
    background_normal: ""
    background_down: ""
    background_disabled_normal: ""
    fill: (.08, .33, .67, 1) if self.state == "down" else (.10, .43, .82, 1)
    background_color: (.72, .74, .78, 1) if self.disabled else self.fill
    disabled_color: 1, 1, 1, .9
    text_size: self.width - dp(8), self.height
    halign: "center"
    valign: "middle"
    shorten: True

<Field@TextInput>:
    size_hint_y: None
    height: dp(48)
    font_size: "15sp"
    multiline: False
    padding: dp(10), dp(13)

<Dark@Label>:
    color: .13, .15, .19, 1
    text_size: self.width, None
    halign: "left"

<FileRow>:
    size_hint_y: None
    height: dp(60)
    padding: dp(10), dp(6)
    spacing: dp(12)
    canvas.before:
        Color:
            rgba: (.86, .92, 1, 1) if self.badge else (1, 1, 1, 1)
        Rectangle:
            pos: self.pos
            size: self.size
        Color:
            rgba: .88, .89, .91, 1
        Rectangle:
            pos: self.pos
            size: self.width, 1
    Label:
        size_hint: None, None
        size: dp(34), dp(34)
        pos_hint: {"center_y": .5}
        text: root.badge
        bold: True
        canvas.before:
            Color:
                rgba: (.10, .43, .82, 1) if root.badge else (.72, .74, .78, 1)
            RoundedRectangle:
                pos: self.pos
                size: self.size
                radius: [dp(6)]
            Color:
                rgba: (.10, .43, .82, 1) if root.badge else (1, 1, 1, 1)
            RoundedRectangle:
                pos: self.x + dp(2), self.y + dp(2)
                size: self.width - dp(4), self.height - dp(4)
                radius: [dp(4)]
    BoxLayout:
        orientation: "vertical"
        Dark:
            text: root.title
            font_size: "16sp"
            shorten: True
            shorten_from: "center"
        Dark:
            text: root.subtitle
            font_size: "12sp"
            color: .42, .45, .50, 1
            shorten: True
            shorten_from: "left"

<DirRow>:
    size_hint_y: None
    height: dp(48)
    background_normal: ""
    background_color: (.86, .92, 1, 1) if self.state == "down" else (1, 1, 1, 1)
    color: .13, .15, .19, 1
    text_size: self.width - dp(24), None
    halign: "left"
    shorten: True

<FolderPopup>:
    title: "Виберіть папку"
    size_hint: .95, .9
    BoxLayout:
        orientation: "vertical"
        spacing: dp(6)
        Label:
            size_hint_y: None
            height: dp(40)
            text: root.path
            text_size: self.width, None
            shorten: True
            shorten_from: "left"
        Btn:
            text: "На рівень вище"
            on_release: root.open_dir(root.parent_dir)
        RecycleView:
            id: dirs
            viewclass: "DirRow"
            RecycleBoxLayout:
                default_size: None, dp(48)
                default_size_hint: 1, None
                size_hint_y: None
                height: self.minimum_height
                orientation: "vertical"
                spacing: 1
        BoxLayout:
            size_hint_y: None
            height: dp(48)
            spacing: dp(6)
            Btn:
                text: "Скасувати"
                on_release: root.dismiss()
            Btn:
                text: "Вибрати цю папку"
                on_release: root.choose()

<MessagePopup>:
    size_hint: .92, None
    height: min(dp(150) + message.height, app.root_height * .9)
    BoxLayout:
        orientation: "vertical"
        spacing: dp(8)
        ScrollView:
            Label:
                id: message
                text: root.message
                size_hint_y: None
                text_size: self.width, None
                height: self.texture_size[1]
        BoxLayout:
            size_hint_y: None
            height: dp(48)
            spacing: dp(6)
            Btn:
                text: "Скасувати" if root.action else "Закрити"
                on_release: root.dismiss()
            Btn:
                text: root.yes_text
                disabled: not root.action
                opacity: 1 if root.action else 0
                size_hint_x: 1 if root.action else None
                width: 0
                on_release: root.confirm()

<SavePopup>:
    title: "Назва об'єднаного файлу"
    size_hint: .92, None
    height: dp(240)
    pos_hint: {"top": .9}
    BoxLayout:
        orientation: "vertical"
        spacing: dp(8)
        Label:
            text: "Папка: " + root.folder
            text_size: self.width, None
            shorten: True
            shorten_from: "left"
        Field:
            id: name
            text: "merged.pdf"
        BoxLayout:
            size_hint_y: None
            height: dp(48)
            spacing: dp(6)
            Btn:
                text: "Скасувати"
                on_release: root.dismiss()
            Btn:
                text: "Об'єднати"
                on_release: root.save(name.text)

BoxLayout:
    orientation: "vertical"
    padding: dp(10)
    spacing: dp(6)
    canvas.before:
        Color:
            rgba: .95, .96, .97, 1
        Rectangle:
            pos: self.pos
            size: self.size
    BoxLayout:
        size_hint_y: None
        height: dp(48) if app.need_access else 0
        opacity: 1 if app.need_access else 0
        Btn:
            text: "Надати доступ до файлів"
            disabled: not app.need_access
            size_hint_y: 1
            on_release: app.request_access()
    BoxLayout:
        size_hint_y: None
        height: dp(48)
        spacing: dp(6)
        Field:
            text: app.folder
            hint_text: "Папка"
            on_text: app.folder = self.text
            on_text_validate: app.search()
        Btn:
            size_hint_x: None
            width: dp(100)
            text: "Огляд"
            disabled: app.busy
            on_release: app.browse()
    BoxLayout:
        size_hint_y: None
        height: dp(48)
        spacing: dp(6)
        Field:
            text: app.name_filter
            hint_text: "Назва містить…"
            on_text: app.name_filter = self.text
            on_text_validate: app.search()
        Btn:
            size_hint_x: None
            width: dp(100)
            text: "Знайти"
            disabled: app.busy
            on_release: app.search()
    BoxLayout:
        size_hint_y: None
        height: dp(48)
        spacing: dp(6)
        Btn:
            text: "Підпапки: так" if app.recursive else "Підпапки: ні"
            disabled: app.busy
            on_release: app.recursive = not app.recursive
        Btn:
            text: "Зняти всі" if app.marked and len(app.marked) == len(app.rows) else "Позначити все"
            disabled: app.busy or not app.rows
            on_release: app.toggle_all()
    RecycleView:
        size_hint_y: 3
        viewclass: "FileRow"
        data: app.row_data
        bar_width: dp(5)
        RecycleBoxLayout:
            default_size: None, dp(60)
            default_size_hint: 1, None
            size_hint_y: None
            height: self.minimum_height
            orientation: "vertical"
    RecycleView:
        id: log
        size_hint_y: 1.2
        viewclass: "Dark"
        data: app.log_data
        bar_width: dp(5)
        RecycleBoxLayout:
            default_size: None, dp(20)
            default_size_hint: 1, None
            size_hint_y: None
            height: self.minimum_height
            orientation: "vertical"
    Dark:
        text: app.status
        size_hint_y: None
        height: self.texture_size[1] + dp(6)
        font_size: "14sp"
    BoxLayout:
        size_hint_y: None
        height: dp(48)
        spacing: dp(6)
        Btn:
            text: f"Додати закладки ({len(app.marked)})"
            disabled: app.busy or not app.marked
            on_release: app.process()
        Btn:
            size_hint_x: .5
            text: "Зупинити"
            disabled: not app.busy or app.stopping
            on_release: app.request_stop()
    Btn:
        text: f"Об'єднати в один PDF ({len(app.marked)})"
        disabled: app.busy or len(app.marked) < 2
        on_release: app.merge()
"""


class FileRow(RecycleDataViewBehavior, ButtonBehavior, BoxLayout):
    path = StringProperty()
    title = StringProperty()
    subtitle = StringProperty()
    badge = StringProperty()

    def on_release(self):
        App.get_running_app().toggle(self.path)


class DirRow(RecycleDataViewBehavior, Factory.Button):
    path = StringProperty()
    popup = ObjectProperty(None, allownone=True)

    def on_release(self):
        self.popup.open_dir(self.path)


class FolderPopup(Popup):
    path = StringProperty()
    parent_dir = StringProperty()

    def __init__(self, path, on_choose, **kwargs):
        super().__init__(**kwargs)
        self.on_choose = on_choose
        self.open_dir(path if os.path.isdir(path) else default_folder())

    def open_dir(self, path):
        try:
            with os.scandir(path) as entries:
                names = sorted(
                    (e.name for e in entries if not e.name.startswith(".") and e.is_dir()),
                    key=str.casefold)
        except OSError:
            return  # Android не дає читати теки над спільною пам'яттю
        self.path = path
        self.parent_dir = os.path.dirname(path)
        self.ids.dirs.data = [
            {"text": name, "path": os.path.join(path, name), "popup": self} for name in names]
        self.ids.dirs.scroll_y = 1

    def choose(self):
        self.dismiss()
        self.on_choose(self.path)


class MessagePopup(Popup):
    message = StringProperty()
    yes_text = StringProperty("Продовжити")
    action = ObjectProperty(None, allownone=True)

    def confirm(self):
        self.dismiss()
        self.action()


class SavePopup(Popup):
    folder = StringProperty()

    def __init__(self, on_save, **kwargs):
        super().__init__(**kwargs)
        self.on_save = on_save

    def save(self, name):
        name = name.strip()
        if not name or os.path.basename(name) != name:
            return
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        self.dismiss()
        self.on_save(os.path.join(self.folder, name))


class QueueWriter:
    """Перенаправляє print() з робочого потоку в чергу вікна."""

    def __init__(self, events):
        self.events = events

    def write(self, text):
        self.events.put(("log", text))
        return len(text)

    def flush(self):
        pass


def default_folder():
    for path in (ANDROID_STORAGE + "/Download", ANDROID_STORAGE):
        if os.path.isdir(path):
            return path
    return os.path.expanduser("~")


def has_file_access():
    if platform != "android":
        return True
    from jnius import autoclass
    if autoclass("android.os.Build$VERSION").SDK_INT >= 30:
        return bool(autoclass("android.os.Environment").isExternalStorageManager())
    from android.permissions import Permission, check_permission
    return check_permission(Permission.WRITE_EXTERNAL_STORAGE)


def open_access_settings(on_result):
    from jnius import autoclass
    if autoclass("android.os.Build$VERSION").SDK_INT < 30:
        from android.permissions import Permission, request_permissions
        request_permissions(
            [Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE],
            lambda *_args: Clock.schedule_once(on_result))
        return
    # Після повернення з налаштувань доступ перевіряє on_resume
    activity = autoclass("org.kivy.android.PythonActivity").mActivity
    Intent = autoclass("android.content.Intent")
    Settings = autoclass("android.provider.Settings")
    Uri = autoclass("android.net.Uri")
    intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
    intent.setData(Uri.parse("package:" + activity.getPackageName()))
    activity.startActivity(intent)


class PdfBookmarksApp(App):
    title = "Закладки PDF"
    folder = StringProperty()
    name_filter = StringProperty()
    recursive = BooleanProperty(True)
    status = StringProperty("Виберіть папку та натисніть «Знайти»")
    busy = BooleanProperty(False)
    stopping = BooleanProperty(False)
    need_access = BooleanProperty(False)
    rows = ListProperty()  # (шлях, папка, розмір)
    marked = ListProperty()  # шляхи в порядку позначення
    row_data = ListProperty()
    log_data = ListProperty()
    root_height = NumericProperty(600)

    def build(self):
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.log_tail = ""
        self.closing = False
        self.folder = default_folder()
        Window.softinput_mode = "below_target"
        Window.bind(height=lambda _w, h: setattr(self, "root_height", h),
                    on_keyboard=self.on_key, on_request_close=self.on_close)
        self.root_height = Window.height
        self.bind(rows=self.refresh, marked=self.refresh)
        Clock.schedule_interval(self.poll, 0.1)
        return Builder.load_string(KV)

    def on_start(self):
        self.check_access()

    # --- Android

    def on_pause(self):
        return True

    def on_resume(self):
        self.check_access()

    def check_access(self, *_args):
        had_access = not self.need_access
        self.need_access = not has_file_access()
        if self.need_access:
            self.status = "Потрібен доступ до файлів, щоб знаходити й зберігати PDF"
        elif not had_access:
            self.folder = default_folder()
            self.search()

    def request_access(self):
        open_access_settings(self.check_access)

    def on_key(self, _window, key, *_args):
        # Кнопка «Назад» не має обривати обробку
        return key == 27 and self.busy

    def on_close(self, *_args):
        if self.busy:
            self.closing = True
            self.request_stop()
            return True
        return False

    # --- Список файлів

    def refresh(self, *_args):
        order = {path: str(number) for number, path in enumerate(self.marked, 1)}
        self.row_data = [
            {"path": path, "title": os.path.basename(path), "subtitle": f"{size} МБ · {folder}",
             "badge": order.get(path, "")}
            for path, folder, size in self.rows]

    def toggle(self, path):
        if self.busy:
            return
        if path in self.marked:
            self.marked.remove(path)
        else:
            self.marked.append(path)

    def toggle_all(self):
        paths = [row[0] for row in self.rows]
        if len(self.marked) == len(paths):
            self.marked = []
        else:
            marked = set(self.marked)
            self.marked = self.marked + [path for path in paths if path not in marked]

    def browse(self):
        def choose(path):
            self.folder = path
            self.search()

        FolderPopup(self.folder, choose).open()

    # --- Робочі потоки

    def start(self, target, *args):
        self.stop_event.clear()
        self.stopping = False
        self.busy = True
        Window.allow_screensaver = False  # інакше екран згасне посеред довгої обробки
        threading.Thread(target=target, args=args, daemon=True).start()

    def request_stop(self):
        self.stop_event.set()
        self.stopping = True
        self.status = "Зупинка…"

    def search(self):
        if self.busy:
            return
        folder = os.path.abspath(os.path.expanduser(self.folder.strip()))
        if not os.path.isdir(folder):
            self.show("Помилка", f"Папку не знайдено:\n{folder}")
            return
        self.folder = folder
        self.status = "Пошук…"
        self.start(self.search_worker, folder, self.name_filter, self.recursive)

    def search_worker(self, folder, name_filter, recursive):
        rows = []
        try:
            for path in core.search_pdfs(folder, name_filter, recursive, self.stop_event):
                rows.append((path, os.path.dirname(path), core.file_size_mb(path)))
        finally:
            self.events.put(("found", rows))

    def process(self):
        files = list(self.marked)
        self.show(
            "Підтвердження",
            f"Файлів: {len(files)}.\nЗакладки буде записано в самі файли, "
            "оригінали буде перезаписано.",
            lambda: self.start(self.process_worker, files))

    def process_worker(self, files):
        done = 0
        errors = []
        with redirect_stdout(QueueWriter(self.events)):
            for number, path in enumerate(files, 1):
                if self.stop_event.is_set():
                    break
                self.events.put(("status", f"Обробка {number} з {len(files)}…"))
                try:
                    core.process_file(path, self.stop_event)
                    done += 1
                except core.Cancelled:
                    print("  зупинено, файл не змінено")
                    break
                except Exception as exc:  # один пошкоджений файл не зупиняє решту
                    errors.append(f"{os.path.basename(path)}: {exc}")
                    print(f"  ПОМИЛКА: {errors[-1]}")
        prefix = "Зупинено" if done + len(errors) < len(files) else "Готово"
        self.events.put(
            ("done", (f"{prefix}. Оброблено: {done}, помилок: {len(errors)}", errors)))

    def merge(self):
        SavePopup(self.confirm_merge, folder=os.path.abspath(self.folder)).open()

    def confirm_merge(self, output):
        files = list(self.marked)

        def run():
            self.start(self.merge_worker, files, output)

        if core.path_key(output) in {core.path_key(path) for path in files}:
            self.show("Помилка", "Результат не можна зберегти поверх одного з файлів, "
                                 "що об'єднуються.")
        elif os.path.exists(output):
            self.show("Файл уже існує", f"Замінити {os.path.basename(output)}?", run)
        else:
            run()

    def merge_worker(self, files, output):
        current = output
        errors = []

        def on_file(number, path):
            nonlocal current
            current = path
            self.events.put(("status", f"Об'єднання: файл {number} з {len(files)}…"))

        with redirect_stdout(QueueWriter(self.events)):
            try:
                core.merge_files(files, output, self.stop_event, on_file)
                result = f"Готово. Об'єднано файлів: {len(files)}, збережено {output}"
            except core.Cancelled:
                result = "Зупинено. Об'єднаний файл не створено"
            except Exception as exc:
                result = "Помилка об'єднання, файл не створено"
                errors.append(f"{os.path.basename(current)}: {exc}")
                print(f"  ПОМИЛКА: {errors[-1]}")
        self.events.put(("done", (result, errors)))

    def poll(self, _dt):
        # Віджети оновлюємо лише з головного потоку
        text = []
        for _ in range(1000):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                text.append(value)
            elif kind == "status":
                if not self.stopping:
                    self.status = value
            elif kind == "found":
                self.show_found(value)
                self.finish(f"Знайдено PDF: {len(value)}. Номер — порядок об'єднання")
            else:
                result, errors = value
                self.finish(result)
                if errors and not self.closing:
                    self.show(result, "\n\n".join(errors))
        if text:
            self.add_log("".join(text))

    def show_found(self, found):
        # Позначені файли лишаються у списку, щоб об'єднувати PDF з різних папок
        marked = set(self.marked)
        kept = [row for row in self.rows if row[0] in marked]
        self.rows = kept + [row for row in found if row[0] not in marked]

    def finish(self, status):
        self.status = status
        self.busy = False
        self.stopping = False
        Window.allow_screensaver = True
        if self.closing:
            self.stop()

    def add_log(self, text):
        # У шрифті Roboto немає символу ★
        *lines, self.log_tail = (self.log_tail + text).replace("★", "#").split("\n")
        added = [{"text": line, "font_size": "13sp", "shorten": True} for line in lines if line]
        self.log_data = (self.log_data + added)[-LOG_LINES:]
        self.root.ids.log.scroll_y = 0

    def show(self, title, message, on_yes=None):
        MessagePopup(title=title, message=message, action=on_yes).open()


if __name__ == "__main__":
    PdfBookmarksApp().run()
