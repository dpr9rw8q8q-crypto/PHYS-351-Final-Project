// Preserve completed mouse/touch gestures until the JScratch input script consumes them.
// Fast taps can otherwise occur entirely between two scheduler frames.
(() => {
    const queue = [];
    let contact = null, active = null, phase = "idle";
    const point = event => ({clientX:event.clientX, clientY:event.clientY});
    function begin(id, event) {
        if (contact) return;
        contact = {id, start:point(event)};
    }
    function finish(id, event, cancelled=false) {
        if (!contact || contact.id !== id) return;
        if (!cancelled) queue.push({start:contact.start, end:point(event)});
        contact = null;
    }
    function suppress(event) {
        if (event.cancelable) event.preventDefault();
        event.stopImmediatePropagation();
    }
    if (window.PointerEvent) {
        canvas.addEventListener("pointerdown", event => {
            if (!event.isPrimary || event.button !== 0) return;
            suppress(event);
            begin(event.pointerId, event);
            canvas.setPointerCapture?.(event.pointerId);
        });
        window.addEventListener("pointermove", event => {
            if (active || contact?.id === event.pointerId) suppress(event);
        }, true);
        window.addEventListener("pointerup", event => {
            if (contact?.id !== event.pointerId) return;
            suppress(event); finish(event.pointerId, event);
        }, true);
        window.addEventListener("pointercancel", event => {
            if (contact?.id !== event.pointerId) return;
            suppress(event); finish(event.pointerId, event, true);
        }, true);
        canvas.addEventListener("lostpointercapture", event => {
            if (contact?.id === event.pointerId) contact = null;
        });
    } else {
        canvas.addEventListener("touchstart", event => {
            suppress(event);
            const touch = event.changedTouches[0];
            if (touch) begin(touch.identifier, touch);
        }, {passive:false});
        window.addEventListener("touchmove", event => {
            if (contact) suppress(event);
        }, {capture:true, passive:false});
        for (const name of ["touchend", "touchcancel"]) {
            window.addEventListener(name, event => {
                if (!contact) return;
                suppress(event);
                for (const touch of event.changedTouches)
                    finish(touch.identifier, touch, name === "touchcancel");
            }, {capture:true, passive:false});
        }
        canvas.addEventListener("mousedown", event => {
            if (event.button === 0) { suppress(event); begin("mouse", event); }
        });
        window.addEventListener("mouseup", event => {
            if (contact?.id === "mouse") { suppress(event); finish("mouse", event); }
        }, true);
    }
    function pressed(value) {
        SENSING.leftClick = value;
        SENSING.keys.leftclick = value;
    }
    window.addEventListener("blur", () => {
        contact = active = null; queue.length = 0; phase = "idle"; pressed(false);
        ENGINE.variables["Press recorded"] = false;
        ENGINE.variables["Gesture done"] = true;
    });
    function pump() {
        const vars = ENGINE.variables;
        if (vars["Intro playing"] && !vars["Intro ready"]) { queue.length = 0; requestAnimationFrame(pump); return; }
        if (phase === "idle" && queue.length && vars["Gesture done"] && !vars["Save requested"]) {
            active = queue.shift();
            vars["Press recorded"] = false; vars["Gesture done"] = false;
            getMousePosition(active.start); pressed(true); phase = "press";
        } else if (phase === "press" && vars["Press recorded"]) {
            getMousePosition(active.end); pressed(false); phase = "release";
        } else if (phase === "release" && vars["Gesture done"]) {
            active = null; phase = "idle";
        }
        requestAnimationFrame(pump);
    }
    requestAnimationFrame(pump);
})();
