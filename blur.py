"""Asks KWin to blur behind part of a GTK window (Wayland ext-background-effect-v1). GTK has no API for it."""
import ctypes as C

import gi
gi.require_version("Gdk", "4.0")
gi.require_version("GdkWayland", "4.0")
from gi.repository import GdkWayland  # noqa: F401  loads the GTK library that ctypes looks up below

wl = C.CDLL("libwayland-client.so.0")
gtk = C.CDLL("libgtk-4.so.1")
P = C.c_void_p


class Interface(C.Structure):
    pass


class Message(C.Structure):
    _fields_ = [("name", C.c_char_p), ("signature", C.c_char_p), ("types", C.POINTER(C.POINTER(Interface)))]


Interface._fields_ = [("name", C.c_char_p), ("version", C.c_int), ("n_requests", C.c_int), ("requests", C.POINTER(Message)),
                      ("n_events", C.c_int), ("events", C.POINTER(Message))]


class Arg(C.Union):
    _fields_ = [("i", C.c_int32), ("u", C.c_uint32), ("s", C.c_char_p), ("o", P)]


for name, res, args in (
        ("wl_proxy_create_wrapper", P, [P]), ("wl_proxy_wrapper_destroy", None, [P]), ("wl_display_create_queue", P, [P]),
        ("wl_proxy_set_queue", None, [P, P]), ("wl_proxy_add_listener", C.c_int, [P, P, P]), ("wl_proxy_destroy", None, [P]),
        ("wl_display_roundtrip_queue", C.c_int, [P, P]), ("wl_proxy_get_version", C.c_uint32, [P]),
        ("wl_proxy_marshal_array_flags", P, [P, C.c_uint32, P, C.c_uint32, C.c_uint32, C.POINTER(Arg)])):
    getattr(wl, name).restype, getattr(wl, name).argtypes = res, args
for name in ("gdk_wayland_display_get_wl_display", "gdk_wayland_display_get_wl_compositor", "gdk_wayland_surface_get_wl_surface"):
    getattr(gtk, name).restype, getattr(gtk, name).argtypes = P, [P]


def known(name):
    return Interface.in_dll(wl, f"wl_{name}_interface")


def types(*items):
    return (C.POINTER(Interface) * max(len(items), 1))(*[C.pointer(i) for i in items])


EFFECT = Interface(b"ext_background_effect_surface_v1", 1, 2, (Message * 2)(
    (b"destroy", b"", types()), (b"set_blur_region", b"?o", types(known("region")))), 0, None)
MANAGER = Interface(b"ext_background_effect_manager_v1", 1, 2, (Message * 2)(
    (b"destroy", b"", types()), (b"get_background_effect", b"no", types(EFFECT, known("surface")))), 1, (Message * 1)(
    (b"capabilities", b"u", (C.POINTER(Interface) * 1)()),))
DESTROY = 1  # WL_MARSHAL_FLAG_DESTROY


def request(proxy, opcode, *args, new=None, version=None, destroy=False):
    return wl.wl_proxy_marshal_array_flags(proxy, opcode, C.byref(new) if new else None, version or wl.wl_proxy_get_version(proxy),
                                           DESTROY if destroy else 0, (Arg * max(len(args), 1))(*args))


class Blur:
    def __init__(self, display):
        self.manager = self.effect = self.surface = None
        pointer = gtk.gdk_wayland_display_get_wl_display(hash(display))
        self.compositor = gtk.gdk_wayland_display_get_wl_compositor(hash(display))
        queue = wl.wl_display_create_queue(pointer)
        wrapper = wl.wl_proxy_create_wrapper(pointer)
        wl.wl_proxy_set_queue(wrapper, queue)
        registry = request(wrapper, 1, Arg(o=None), new=known("registry"), version=1)
        wl.wl_proxy_wrapper_destroy(wrapper)
        found = []
        on_global = C.CFUNCTYPE(None, P, P, C.c_uint32, C.c_char_p, C.c_uint32)(
            lambda _d, _r, number, name, _v: found.append(number) if name == MANAGER.name else None)
        on_remove = C.CFUNCTYPE(None, P, P, C.c_uint32)(lambda *_: None)
        self.keep = (on_global, on_remove, (P * 2)(C.cast(on_global, P), C.cast(on_remove, P)))
        wl.wl_proxy_add_listener(registry, self.keep[2], None)
        wl.wl_display_roundtrip_queue(pointer, queue)
        if found:
            self.manager = request(registry, 0, Arg(u=found[0]), Arg(s=MANAGER.name), Arg(u=1), Arg(o=None), new=MANAGER, version=1)

    def drop(self):
        """Call before the window hides: its surface goes away with it."""
        if self.effect:
            request(self.effect, 0, destroy=True)
        self.effect = None

    def set(self, surface, x, y, width, height, radius):
        """Blur a rounded box. Takes effect with the next frame GTK draws."""
        if not self.manager:
            return
        if not self.effect:
            target = gtk.gdk_wayland_surface_get_wl_surface(hash(surface))
            if not target:
                return
            self.effect = request(self.manager, 1, Arg(o=None), Arg(o=target), new=EFFECT)
        region = request(self.compositor, 1, Arg(o=None), new=known("region"))
        rows = [(radius - round((radius ** 2 - (radius - i - .5) ** 2) ** .5), i) for i in range(radius)]
        boxes = [(x, y + radius, width, height - 2 * radius)]
        for inset, i in rows:
            boxes += [(x + inset, y + i, width - 2 * inset, 1), (x + inset, y + height - 1 - i, width - 2 * inset, 1)]
        for box in boxes:
            request(region, 1, *[Arg(i=int(v)) for v in box])
        request(self.effect, 1, Arg(o=region))
        request(region, 0, destroy=True)
