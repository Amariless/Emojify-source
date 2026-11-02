// Emojify KWin helper.
// - Owns the global shortcut so the picker opens instantly and knows which window
//   had the focus (needed to paste with Ctrl+Shift+V in terminals).
// - Places and focuses the picker window (Wayland apps cannot position themselves).
// - Reports every window that gets the focus while the picker exists: that is the
//   moment Emojify can paste.
// - Receives commands from Emojify through the picker's window title, which is
//   "Emojify Picker|<position>|<pinned 0/1>|<pins>|<taskbar 0/1>|<focus|nofocus>|<seq>:<command>". KWin scripts
//   cannot export D-Bus methods, and a title change reaches us instantly.
//   Pinned positions are per screen and relative to it: "DP-1=120,40;HDMI-A-1=10,900".
//   "|nofocus|" makes the window rule installed by Emojify refuse the focus, so clicks on the
//   picker don't take the keyboard away from the chat (like an on-screen keyboard).

const SERVICE = "org.emojify.Emojify";
const PATH = "/Emojify";
const IFACE = "org.emojify.Emojify";
const PREFIX = "Emojify Picker";
const SHADOW = 18;  // transparent shadow margin around the card (ui/picker.py)
const GAP = 8;      // distance between the card and the panel / screen edge

let picker = null;
let target = null;      // window that receives the emojis
let lastSeq = "";
let justClosed = false;  // report the activation that follows the picker closing

function isPicker(w) {
    return w && String(w.resourceClass) === "emojify" && String(w.caption).indexOf(PREFIX) === 0;
}

function parse(caption) {
    const p = String(caption).split("|");
    const pins = {};
    for (const item of (p[3] || "").split(";")) {
        const kv = item.split("=");
        const xy = (kv[1] || "").split(",");
        if (kv.length === 2 && xy.length === 2) {
            pins[kv[0]] = { x: Number(xy[0]), y: Number(xy[1]) };
        }
    }
    const cmd = (p[6] || "").split(":");
    return {
        position: p[1] || "tray",
        pinned: p[2] === "1",
        pins: pins,
        taskbar: p[4] === "1",
        passive: p[5] === "nofocus",
        seq: cmd[0] || "",
        command: cmd[1] || "",
    };
}

function info(method, w) {
    callDBus(SERVICE, PATH, IFACE, method,
             w ? String(w.resourceClass) : "", w ? String(w.internalId) : "", w ? String(w.caption) : "");
}

function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(v, Math.max(lo, hi)));
}

function place(w, opts) {
    const screen = workspace.activeScreen;
    const area = workspace.clientArea(KWin.PlacementArea, screen, workspace.currentDesktop);
    const full = workspace.clientArea(KWin.FullScreenArea, screen, workspace.currentDesktop);
    const g = w.frameGeometry;
    // The card may touch the area edge; its transparent shadow can overflow it.
    const minX = area.x - SHADOW, maxX = area.x + area.width - g.width + SHADOW;
    const minY = area.y - SHADOW, maxY = area.y + area.height - g.height + SHADOW;
    let x, y;
    const pin = opts.pinned ? opts.pins[screen.name] : undefined;
    if (pin && !isNaN(pin.x)) {
        x = screen.geometry.x + pin.x;
        y = screen.geometry.y + pin.y;
    } else if (opts.position === "cursor") {
        const c = workspace.cursorPos;
        x = c.x - g.width / 2;
        y = c.y - g.height + SHADOW - 12;  // card bottom just above the pointer
    } else if (opts.position === "center") {
        x = area.x + (area.width - g.width) / 2;
        y = area.y + (area.height - g.height) / 2;
    } else {
        // "tray": corner next to the system tray, i.e. on the panel side of the screen.
        const panelTop = (area.y - full.y) > (full.y + full.height - area.y - area.height);
        const panelLeft = (area.x - full.x) > (full.x + full.width - area.x - area.width);
        x = panelLeft ? minX + GAP : maxX - GAP;
        y = panelTop ? minY + GAP : maxY - GAP;
    }
    w.frameGeometry = {
        x: Math.round(clamp(x, minX, maxX)),
        y: Math.round(clamp(y, minY, maxY)),
        width: g.width,
        height: g.height,
    };
}

function reportPosition(w) {
    const out = w.output;
    if (!out) {
        return;
    }
    callDBus(SERVICE, PATH, IFACE, "Moved", String(out.name),
             String(Math.round(w.frameGeometry.x - out.geometry.x)), String(Math.round(w.frameGeometry.y - out.geometry.y)));
}

function onCaption() {
    if (!picker) {
        return;
    }
    const opts = parse(picker.caption);
    if (opts.seq === lastSeq) {
        return;
    }
    lastSeq = opts.seq;
    picker.skipTaskbar = !opts.taskbar;
    if (opts.command === "target" && target && target !== picker) {
        workspace.activeWindow = target;  // paste there, keep the picker open
    } else if (opts.command === "self") {
        workspace.activeWindow = picker;
    }
}

registerShortcut("emojify-toggle", "Emojify: abrir el selector de emojis", "Meta+.", function () {
    const w = workspace.activeWindow;
    if (isPicker(w)) {
        callDBus(SERVICE, PATH, IFACE, "Hide");
    } else if (picker) {
        target = w;  // picker is open but the chat has the keyboard: Emojify takes it back
        callDBus(SERVICE, PATH, IFACE, "Refocus");
    } else {
        target = w;
        info("Toggle", w);
    }
});

workspace.windowAdded.connect(function (w) {
    if (!isPicker(w)) {
        return;
    }
    picker = w;
    justClosed = false;
    const opts = parse(w.caption);
    lastSeq = opts.seq;
    w.skipTaskbar = !opts.taskbar;
    w.skipPager = true;
    w.skipSwitcher = true;
    w.keepAbove = true;
    place(w, opts);
    w.captionChanged.connect(onCaption);
    w.interactiveMoveResizeFinished.connect(function () { reportPosition(w); });
    if (!opts.passive) {
        workspace.activeWindow = w;  // otherwise the chat keeps the focus (Emojify reads the keyboard itself)
    }
});

workspace.windowRemoved.connect(function (w) {
    if (w === picker) {
        reportPosition(w);
        picker = null;
        justClosed = true;
    } else if (w === target) {
        target = null;
    }
});

workspace.windowActivated.connect(function (w) {
    if (isPicker(w)) {
        callDBus(SERVICE, PATH, IFACE, "PickerFocused");
        return;
    }
    if (!picker && !justClosed) {
        return;
    }
    justClosed = false;
    if (w) {
        target = w;
    }
    info("Activated", w);
});
