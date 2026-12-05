import { WindowCreator, renderWindow } from "/system/ui/ui.js";
import { reinstall } from "/system/important/fs.js";

var win = new WindowCreator();

// Warning text
win.newText("This will erase all apps, files, and settings in Windows CY.");
win.newText("Your system will reboot after reset.");

// Reset button
win.newButton("Reset Windows CY", async function () {
    await reinstall();     // wipe FS + reinstall fresh
    location.reload();     // simulate reboot
});

// Render window
renderWindow("Reset this PC", win.output, 360, 180);
