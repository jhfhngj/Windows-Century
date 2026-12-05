import { WindowCreator, renderWindow } from "/system/ui/ui.js";
import { newFile } from "/system/important/fs.js";

let myWin = new WindowCreator();

myWin.newInput("txt");
myWin.newText("Save to... (Filename only plz)", "");
myWin.newInput("sve");

myWin.newButton("Save", function () {
    const filename = document.getElementById("sve").value;
    const contents = document.getElementById("txt").value;

    newFile("/notes/", filename, contents);
}, "btn");

renderWindow("Notes", myWin.output, 400, 300);
