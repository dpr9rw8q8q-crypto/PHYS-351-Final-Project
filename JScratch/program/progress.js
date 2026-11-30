// Progress variables are updated by main.py through /api/progress.
// Code written with assistance from OpenAI ChatGPT (Codex).
whenBroadcast("Show progress",
    stopScripts("Input"), stopScripts("Control feedback"), callFunction("Hide controls"),
    uiBox("Progress backdrop", 0, 0, 480, 320, "#0e2b27"),
    createSprite("Progress frame"), spriteCostume("Progress frame", "images/tea/christmas-frame.svg", 3),
    uiText("Progress heading", "A little magic in the making", 0, 116, 22, "#f3f8f4"),
    uiSet("Progress heading", "font", "Georgia"),
    createSprite("Progress image"), spriteCostume("Progress image", "images/progress/queued.svg", 1.15), moveTo("Progress image", 0, 22),
    uiText("Progress message", getVar("Progress message"), 0, -64, 17, "#f3f8f4"),
    uiProgressBar("Making bar", 0, -95, 272, 10, getVar("Progress percent"), 100, "#35584f", "#c6e8dd"),
    uiText("Progress percentage", join(round(getVar("Progress percent")), "%"), 0, -116, 13, "#c1d6ca"),
    setVar("Progress shown stage", "queued"),
    broadcast("Animate progress"), broadcast("Progress input"),
);
whenBroadcast("Animate progress", forever(
    ifBlock(not(equal(getVar("Progress shown stage"), getVar("Progress stage"))),
        spriteCostume("Progress image", join(join("images/progress/", getVar("Progress stage")), ".svg"), 1.15),
        setVar("Progress shown stage", getVar("Progress stage")),
    ),
    direction("Progress image", mult(3, sin(mult(getVar("Winter time"), 120)))),
    moveTo("Progress image", mult(2, sin(mult(getVar("Winter time"), 70))), add(22, mult(2, sin(mult(getVar("Winter time"), 90))))),
));
// Consume taps while Python controls preparation/completion and the idle timer.
whenBroadcast("Progress input", forever(
    waitUntil(keyPressed("leftclick")),
    setVar("Press recorded", true), waitUntil(not(keyPressed("leftclick"))),
    setVar("Gesture done", true),
));
