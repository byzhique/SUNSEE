"""Read only focus geometry, never text. Run accessibility calls off the GUI thread."""
import ctypes as ct
from ctypes import wintypes as wt
from queue import Queue
from threading import Thread
import sys
from PySide6.QtCore import QRect, QPoint, QObject, Signal
from PySide6.QtGui import QCursor, QGuiApplication


def logical(box):
    x,y,w,h=box
    for screen in QGuiApplication.screens():
        g=screen.geometry(); scale=screen.devicePixelRatio()
        rect=QRect(g.x()+round((x-g.x())/scale),g.y()+round((y-g.y())/scale),
                   max(1,round(w/scale)),max(1,round(h/scale)))
        if g.contains(rect.center()):
            return rect
    return QRect()


class GuiInfo(ct.Structure):
    _fields_=[('size',wt.DWORD),('flags',wt.DWORD)]+[(k,wt.HWND) for k in
              ('active','focus','capture','menu','move','caret')]+[('rect',wt.RECT)]


def native_geometry():
    if sys.platform!='win32':return QRect(),QRect()
    api=ct.windll.user32
    info=GuiInfo(); info.size=ct.sizeof(info)
    caret=window=QRect()
    if api.GetGUIThreadInfo(0,ct.byref(info)):
        r=info.rect; pt=wt.POINT(r.left,r.top)
        if info.caret and r.bottom>r.top and api.ClientToScreen(wt.HWND(info.caret),ct.byref(pt)):
            caret=logical((pt.x,pt.y,1,r.bottom-r.top))
        bounds=wt.RECT()
        if info.active and api.GetWindowRect(wt.HWND(info.active),ct.byref(bounds)):
            window=logical((bounds.left,bounds.top,bounds.right-bounds.left,bounds.bottom-bounds.top))
    return caret,window


def focused_box(client,u):
    obj=client.GetFocusedElement()
    if not obj or obj.CurrentIsPassword or obj.CurrentIsOffscreen:return None
    b=obj.CurrentBoundingRectangle
    for v2 in (True,False):
        try:
            ptr=obj.GetCurrentPattern(u.UIA_TextPattern2Id if v2 else u.UIA_TextPatternId)
            if not ptr:continue
            if v2:
                active,span=ptr.QueryInterface(u.IUIAutomationTextPattern2).GetCaretRange()
                if not active:continue
            else:
                spans=ptr.QueryInterface(u.IUIAutomationTextPattern).GetSelection()
                if not spans or not spans.Length:continue
                span=spans.GetElement(0)
            coords=span.GetBoundingRectangles()
            if coords and len(coords)>=4:
                x,y,w,h=coords[:4]
                if b.left<=x<=b.right and b.top<=y<=b.bottom and 0<h<250:return (x,y,w,h)
        except Exception:pass
    if obj.CurrentControlType in (50004,50030) and b.right>b.left and b.bottom>b.top:
        return (b.left,b.top,b.right-b.left,b.bottom-b.top)
    return None


class FocusProbe(QObject):
    result=Signal(int,object)
    def __init__(self,parent):
        super().__init__(parent);self.jobs=Queue(1)
        if sys.platform=='win32' and QGuiApplication.platformName()=='windows':
            try:import comtypes.client  # Initialize the default apartment on the GUI thread.
            except (ImportError,OSError):return
            Thread(target=self._worker,daemon=True).start()

    def request(self,serial):
        if not self.jobs.full():self.jobs.put_nowait(serial)

    def _worker(self):
        try:
            ct.windll.ole32.CoInitializeEx(None,0)
            from comtypes.client import CreateObject,GetModule
            try:from comtypes.gen import UIAutomationClient as u
            except ImportError:u=GetModule('UIAutomationCore.dll')
            client=CreateObject(u.CUIAutomation,interface=u.IUIAutomation)
        except Exception:return
        while True:
            serial=self.jobs.get()
            try:box=focused_box(client,u)
            except Exception:box=None
            try:self.result.emit(serial,box)
            except RuntimeError:return
