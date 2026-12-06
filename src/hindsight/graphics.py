"""Pick a working Qt Quick graphics backend.

Qt Quick defaults to OpenGL. If that can't start, Qt aborts the whole process
the moment the first Quick window is shown ("Failed to create RHI"), which took
down the background app when the library opened. That happens on NixOS when the
Qt in the package doesn't match the system's EGL stack (NVIDIA hybrid laptops
too). So before any Quick window exists: try to create an OpenGL context, and
if that fails, use the software renderer (PySide6 can't probe Vulkan, and a
broken Vulkan would abort the same way).
"""

from __future__ import annotations

import logging
import os

from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

log = logging.getLogger(__name__)


def opengl_works() -> bool:
    surface = QOffscreenSurface()
    surface.create()
    context = QOpenGLContext()
    if not context.create():
        return False
    ok = context.makeCurrent(surface)
    if ok:
        context.doneCurrent()
    return ok


def choose_backend() -> str:
    """Set Qt Quick's graphics API. Returns which one was chosen."""
    if os.environ.get("QSG_RHI_BACKEND") or os.environ.get("QT_QUICK_BACKEND"):
        return "environment"  # the user chose; don't override
    if QGuiApplication.platformName() in ("offscreen", "minimal"):
        return "default"
    if opengl_works():
        return "opengl"
    log.warning("OpenGL isn't available, so the library window uses software rendering.")
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    return "software"
