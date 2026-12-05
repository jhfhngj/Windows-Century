import { renderWindow, WindowCreator } from "/system/ui/ui.js"
const win = new WindowCreator
var a = win.newTextArea()
a.style.width = 490
a.style.height = 500
var inp = win.newInput()
const log = function(toPrint){
    a.value = a.value + toPrint.toString() + "
"
}
win.newButton("Determine", function(){a.value += eval(inp.value).toString() + "
"})
renderWindow("CTerm",win.output,500,600)