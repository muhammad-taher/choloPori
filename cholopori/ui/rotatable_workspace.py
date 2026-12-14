"""Rotatable workspace wrapper allowing 0°, -90° (left), and +90° (right) reading orientation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsProxyWidget,
    QGraphicsScene,
    QGraphicsView,
    QVBoxLayout,
    QWidget,
)


class RotatableWorkspace(QWidget):
    """
    Hosts the interactive reading workspace widget and supports toggling between
    normal 0° layout and -90° (left) or +90° (right) rotated views for bed reading.
    """

    def __init__(self, content: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._content = content
        self._angle: int = 0
        self._proxy: QGraphicsProxyWidget | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._layout.addWidget(self._content)

        self._scene = QGraphicsScene(self)
        self._scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self._view = QGraphicsView(self._scene, self)
        self._view.setFrameShape(QFrame.Shape.NoFrame)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._view.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self._view.setRenderHints(QPainter.RenderHint.TextAntialiasing)
        self._view.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing, True)
        self._view.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontSavePainterState, True)
        self._view.setMouseTracking(True)
        self._view.viewport().setMouseTracking(True)
        self._view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._view.hide()

    def rotation_angle(self) -> int:
        """Return current rotation angle in degrees (-90, 0, or 90)."""
        return self._angle

    def is_rotated(self) -> bool:
        """Return True when the workspace is rotated (-90° or +90°)."""
        return self._angle != 0

    def set_background_color(self, hex_color: str) -> None:
        """Keep the rotated QGraphicsView backdrop synchronized with the active theme."""
        brush = QBrush(QColor(hex_color))
        self._view.setBackgroundBrush(brush)
        self._scene.setBackgroundBrush(brush)

    def set_rotation_angle(self, angle: int) -> None:
        """Switch between 0° (normal), -90° (left), and +90° (right) rotation."""
        target = angle if angle in (-90, 0, 90) else 0
        if target == self._angle:
            return

        was_rotated = self._angle != 0
        self._angle = target

        if target != 0:
            if not was_rotated:
                self._layout.removeWidget(self._content)
                self._content.setParent(None)
                self._proxy = self._scene.addWidget(self._content)
                self._proxy.setAcceptHoverEvents(True)
                self._layout.addWidget(self._view)
                self._view.show()
            self._sync_rotated_geometry()
        else:
            self._layout.removeWidget(self._view)
            self._view.hide()
            if self._proxy is not None:
                # Detach widget before removing proxy so Qt does not destroy self._content
                self._proxy.setWidget(None)
                self._scene.removeItem(self._proxy)
                self._proxy = None
            self._content.setMinimumSize(0, 0)
            self._content.setMaximumSize(16777215, 16777215)
            self._layout.addWidget(self._content)
            self._content.show()

    def _sync_rotated_geometry(self) -> None:
        """Size inner content to (height x width) and apply the active 90° transform."""
        if self._angle == 0 or self._proxy is None:
            return
        vp = self._view.viewport().size()
        w = max(200, vp.width() or self.width())
        h = max(200, vp.height() or self.height())

        self._proxy.setPos(0, 0)
        self._proxy.resize(h, w)
        self._content.resize(h, w)
        self._scene.setSceneRect(0, 0, h, w)
        self._view.resetTransform()
        self._view.rotate(self._angle)
        self._view.centerOn(h / 2.0, w / 2.0)
        self._view.viewport().update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._angle != 0:
            self._sync_rotated_geometry()
