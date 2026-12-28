"""Win32 hit testing keeps message and client coordinates in physical pixels."""
def edge_hit(x,y,width,height,margin):
    if not (0<=x<width and 0<=y<height):return None
    left=x<margin;right=x>=width-margin;top=y<margin;bottom=y>=height-margin
    return 13 if top and left else 14 if top and right else 16 if bottom and left else 17 if bottom and right else 10 if left else 11 if right else 12 if top else 15 if bottom else None

def native_resize_hit(hwnd,screen_x,screen_y):
    import ctypes
    from ctypes import wintypes
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.ScreenToClient.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.POINT)];user.ScreenToClient.restype=wintypes.BOOL
    user.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)];user.GetClientRect.restype=wintypes.BOOL
    point=wintypes.POINT(screen_x,screen_y);rect=wintypes.RECT()
    if not user.ScreenToClient(hwnd,ctypes.byref(point)) or not user.GetClientRect(hwnd,ctypes.byref(rect)):return None
    user.GetDpiForWindow.argtypes=[wintypes.HWND];user.GetDpiForWindow.restype=wintypes.UINT
    dpi=user.GetDpiForWindow(hwnd) or 96
    return edge_hit(point.x,point.y,rect.right-rect.left,rect.bottom-rect.top,max(4,round(5*dpi/96)))
