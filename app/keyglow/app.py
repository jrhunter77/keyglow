"""Keyglow application: single instance, tray indicator, app actions."""
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, VERSION, backlight, config, device  # noqa: E402
from .config import BUILTIN_PRESETS  # noqa: E402

AppIndicator = None
for _ns in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_ns, "0.1")
        AppIndicator = getattr(__import__("gi.repository", fromlist=[_ns]), _ns)
        break
    except (ValueError, ImportError):
        pass

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
SOURCE_ICONS = os.path.join(PKG_DIR, "..", "data", "icons")  # only exists when run from the source tree


class KeyglowApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.add_main_option("hidden", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             "Start in the tray without opening the window", None)
        self.hidden_start = False
        self.window = None
        self.indicator = None

    def do_handle_local_options(self, options):
        if options.contains("hidden"):
            self.hidden_start = True
        return -1

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name(APP_NAME)
        # libayatana-appindicator warns that it is deprecated in favour of its -glib variant; harmless
        GLib.log_set_handler("libayatana-appindicator", GLib.LogLevelFlags.LEVEL_WARNING, lambda *_: None)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        if os.path.isdir(SOURCE_ICONS):
            Gtk.IconTheme.get_default().append_search_path(SOURCE_ICONS)
        Gtk.Window.set_default_icon_name(APP_ID)
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(PKG_DIR, "style.css"))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.settings = config.Settings()
        self.backlight = backlight.find()
        # Full RGB UI when the MS-1608 is present (or when there's nothing else to show);
        # brightness-only UI for single-colour backlights such as msi-ec's msiacpi::kbd_backlight.
        self.rgb_mode = device.status()[0] != "missing" or self.backlight is None
        self._actions()

        from .window import MainWindow  # after CSS/icon setup
        self.window = MainWindow(self)

        if AppIndicator:
            self.indicator = AppIndicator.Indicator.new(APP_ID, APP_ID, AppIndicator.IndicatorCategory.HARDWARE)
            if os.path.isdir(SOURCE_ICONS):
                self.indicator.set_icon_theme_path(os.path.join(SOURCE_ICONS, "hicolor", "scalable", "apps"))
            self.indicator.set_title(APP_NAME)
            self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            self.rebuild_tray()
            self.hold()  # keep running with the window closed

        if self.settings.restore_on_start:
            GLib.idle_add(self._restore)

    def _restore(self):
        if self.backlight and self.settings.backlight is not None:
            self.set_backlight(self.settings.backlight)
        if not self.rgb_mode:
            return False
        err = device.apply_zones(self.settings.zones)
        self.window.set_status(f"Couldn’t restore lighting: {err}" if err else "Restored saved lighting.", bool(err))
        return False

    def do_activate(self):
        if self.hidden_start and self.indicator:
            self.hidden_start = False
            return
        self.show_window()

    def show_window(self):
        self.window.show_all()
        if self.rgb_mode:
            self.window.update_visibility()
            self.window.rebuild_presets()
        self.window.present()

    def set_backlight(self, level):
        """Set keyboard backlight brightness, remember it, update window. Returns error text or None."""
        err = self.backlight.set(level)
        if err:
            self.window.set_status(err, True)
        else:
            self.settings.backlight = level
            self.settings.save()
            names = self.backlight.level_names()
            self.window.set_status(f"Backlight: {names[level] if level < len(names) else level}.")
        if self.window.brightness:
            self.window.brightness.sync()
        return err

    def _actions(self):
        def simple(name, cb, accels=None):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", cb)
            self.add_action(a)
            if accels:
                self.set_accels_for_action("app." + name, accels)

        def toggle(name, value, cb):
            a = Gio.SimpleAction.new_stateful(name, None, GLib.Variant.new_boolean(value))

            def changed(action, v):
                action.set_state(v)
                cb(v.get_boolean())
            a.connect("change-state", changed)
            self.add_action(a)

        simple("quit", lambda *_: self.quit(), ["<Ctrl>q"])
        simple("about", lambda *_: self.about())
        toggle("autostart", config.autostart_enabled(), config.set_autostart)

        def set_restore(v):
            self.settings.restore_on_start = v
            self.settings.save()
        toggle("restore", self.settings.restore_on_start, set_restore)

    def about(self):
        dlg = Gtk.AboutDialog(transient_for=self.window, modal=True)
        dlg.set_program_name(APP_NAME)
        dlg.set_version(VERSION)
        dlg.set_logo_icon_name(APP_ID)
        dlg.set_comments("Keyboard lighting for laptops with the MS-1608 RGB controller (USB 0db0:1608),\n"
                         "and brightness for single-colour keyboard backlights (e.g. via msi-ec).\n"
                         "Unofficial and not affiliated with or endorsed by MSI.")
        dlg.set_license_type(Gtk.License.MIT_X11)
        dlg.run()
        dlg.destroy()

    def apply_preset(self, preset):
        self.window.load_zones(preset["zones"])
        err = self.window.apply_now()
        if not err:
            self.window.set_status(f"Applied preset “{preset['name']}”.")
        elif not self.window.get_visible():
            self.show_window()

    def rebuild_tray(self):
        if not self.indicator:
            return
        menu = Gtk.Menu()

        def item(label, cb, parent=menu):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda *_: cb())
            parent.append(mi)

        item(f"Open {APP_NAME}", self.show_window)
        menu.append(Gtk.SeparatorMenuItem())
        if self.backlight:
            levels = Gtk.Menu() if self.rgb_mode else menu
            for i, name in enumerate(self.backlight.level_names()):
                item(name if not self.rgb_mode else f"Brightness: {name}", lambda i=i: self.set_backlight(i), levels)
            if self.rgb_mode:
                mi = Gtk.MenuItem(label="Backlight brightness")
                mi.set_submenu(levels)
                menu.append(mi)
            else:
                menu.append(Gtk.SeparatorMenuItem())
                item("Quit", self.quit)
                menu.show_all()
                self.indicator.set_menu(menu)
                return
        for p in BUILTIN_PRESETS:
            item(p["name"], lambda p=p: self.apply_preset(p))
        if self.settings.user_presets:
            sub = Gtk.Menu()
            for p in self.settings.user_presets:
                item(p["name"], lambda p=p: self.apply_preset(p), sub)
            mi = Gtk.MenuItem(label="My presets")
            mi.set_submenu(sub)
            menu.append(mi)
        menu.append(Gtk.SeparatorMenuItem())
        item("Quit", self.quit)
        menu.show_all()
        self.indicator.set_menu(menu)


def main():
    try:
        gi.require_foreign("cairo")
    except ImportError:
        sys.exit("Keyglow needs the PyGObject cairo bridge: sudo apt install python3-gi-cairo")
    GLib.set_prgname(APP_ID)
    return KeyglowApp().run(sys.argv)
