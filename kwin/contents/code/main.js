registerShortcut("Artemis", "Open Artemis", "Meta+Shift+Space", function () {
    callDBus("local.artemis.App", "/", "local.artemis.App", "Show",
        Math.round(workspace.cursorPos.x), Math.round(workspace.cursorPos.y));
});
