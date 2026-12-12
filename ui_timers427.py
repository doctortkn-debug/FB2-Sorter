"""Tk callbacks owned by a widget: cancel before its Tcl commands disappear."""
import tkinter as tk


def after_owned(widget, delay, callback):
    pending = getattr(widget, '_fb2_pending_after', None)
    if pending is None:
        pending = widget._fb2_pending_after = set()
        def cleanup(event):
            if event.widget is not widget:
                return
            for token in tuple(pending):
                try:
                    widget.after_cancel(token)
                except tk.TclError:
                    pass
            pending.clear()
        widget.bind('<Destroy>', cleanup, add='+')
    def invoke():
        pending.discard(token)
        callback()
    token = widget.after(delay, invoke)
    pending.add(token)
    return token


def cancel_owned(widget, token):
    getattr(widget, '_fb2_pending_after', set()).discard(token)
    widget.after_cancel(token)
