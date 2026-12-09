# ui.js for PyScript
from pyodide.ffi import create_proxy
from pyscript import window

# Dynamically import your existing JS UI module
js_ui = await window.import_module("/system/ui/ui.js")

class WindowCreator:
    def __init__(self):
        self._win = js_ui.WindowCreator.new()

    @property
    def output(self):
        return self._win.output

    def newText(self, text, id=""):
        return self._win.newText(text, id)

    def newImage(self, url, id=""):
        return self._win.newImage(url, id)

    def newButton(self, text, action, id=""):
        # create_proxy prevents Python callbacks from being garbage collected!
        proxy_action = create_proxy(lambda event=None: action())
        return self._win.newButton(text, proxy_action, id)

    def newInput(self, id=""):
        return self._win.newInput(id)

    def newTextArea(self, id=""):
        return self._win.newTextArea(id)

    def newFrame(self, url, id="", width=300, height=300):
        return self._win.newFrame(url, id, width, height)

    def newDiv(self, id=""):
        return self._win.newDiv(id)

    def newCanvas(self, id=""):
        return self._win.newCanvas(id)

    def newSplit(self):
        return self._win.newSplit()

    def remove(self):
        self._win.remove()

def renderWindow(title, body, width=400, height=300, icon=None):
    js_ui.renderWindow(title, body, width, height, icon)

def betterAlert(text):
    js_ui.betterAlert(text)
