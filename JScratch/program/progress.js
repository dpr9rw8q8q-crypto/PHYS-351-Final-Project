// Progress variables are updated by main.py through /api/progress.
// Code written with assistance from OpenAI ChatGPT (Codex).
// The section tester can enter progress directly, without a drink-selection menu.
whenBroadcast("Show test progress",
    stopScripts("Welcome scene"), stopScripts("Intro snow"), stopScripts("Sleigh wobble"),
    deleteAllSprites(), setVar("Intro playing", false), setVar("Resume progress", false),
    setVar("Menu ready", true), broadcast("Show progress"),
);
whenBroadcast("Show progress",
    stopScripts("Input"), stopScripts("Control feedback"), callFunction("Hide controls"),
    uiBox("Progress backdrop", 0, 0, 480, 320, "#0e2b27"),
    createSprite("Progress frame"), spriteCostume("Progress frame", "images/tea/christmas-frame.svg", 3),
    uiText("Progress heading", getVar("Progress heading text"), 0, 116, 22, "#f3f8f4"),
    uiSet("Progress heading", "font", "Georgia"),
    createSprite("Progress image"), spriteCostume("Progress image", "images/progress/queued.svg", 1.15), moveTo("Progress image", 0, 22),
    uiText("Level status", getVar("Level status"), 0, 65, 21, "#f3f8f4"),
    uiText("Level X", getVar("Level x"), 0, 22, 23, "#c6e8dd"),
    uiText("Level Y", getVar("Level y"), 0, -5, 23, "#c6e8dd"),
    uiText("Level Z", getVar("Level z"), 0, -32, 23, "#c6e8dd"),
    uiText("Progress message", getVar("Progress message"), 0, -64, 17, "#f3f8f4"),
    uiProgressBar("Making bar", 0, -95, 272, 10, getVar("Progress percent"), 100, "#35584f", "#c6e8dd"),
    uiText("Progress percentage", join(round(getVar("Progress percent")), "%"), 0, -116, 13, "#c1d6ca"),
    setVar("Progress shown stage", "queued"),
    broadcast("Animate progress"), broadcast("Progress input"),
);
whenBroadcast("Animate progress", forever(
    ifBlock(getVar("Level active"),
        spriteHide("Progress image"),
        uiShow("Level status"), uiShow("Level X"), uiShow("Level Y"), uiShow("Level Z"),
    "else",
        spriteShow("Progress image"),
        uiHide("Level status"), uiHide("Level X"), uiHide("Level Y"), uiHide("Level Z"),
    ),
    ifBlock(not(equal(getVar("Progress shown stage"), getVar("Progress stage"))),
        spriteCostume("Progress image", join(join("images/progress/", getVar("Progress artwork")), ".svg"), 1.15),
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
