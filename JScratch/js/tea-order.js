// Transport only: JScratch owns the display and input; Python owns machine progress.
let teaSaving = false;
let progressOpening = false;
let beginSaving = false;
function showTeaProgress() {
    const vars = ENGINE.variables;
    if (!vars["Menu ready"] || vars["Progress active"] || progressOpening) return;
    progressOpening = true;
    vars["Progress active"] = true;
    broadcastMessage("Show progress");
    vars["Resume progress"] = false;
    progressOpening = false;
}
async function teaOrderBridge() {
    if (ENGINE.variables["Begin requested"] && !beginSaving) {
        beginSaving = true;
        ENGINE.variables["Begin failed"] = false;
        try {
            const response = await fetch("/api/begin", {method:"POST"});
            if (!response.ok) throw new Error("Begin failed");
        } catch (error) {
            ENGINE.variables["Begin failed"] = true;
        } finally {
            ENGINE.variables["Begin requested"] = false;
            beginSaving = false;
        }
    }
    if (ENGINE.variables["Save requested"] && !teaSaving) {
        teaSaving = true;
        const vars = ENGINE.variables;
        vars.Status = "Saving your order…";
        const order = {beverage:vars.Beverage, sugar:vars.Sugar, size:vars.Size};
        try {
            const response = await fetch("/api/order", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(order)});
            if (!response.ok) throw new Error("Save failed");
            vars.Submitted = true;
            vars["Progress stage"] = "queued";
            vars["Progress message"] = "Order received. Getting ready…";
            vars["Progress percent"] = 0;
            vars["Progress busy"] = true;
            showTeaProgress();
        } catch (error) {
            vars.Status = "Could not submit. Machine busy or offline.";
        } finally {
            vars["Save requested"] = false;
            teaSaving = false;
        }
    }
    requestAnimationFrame(teaOrderBridge);
}
async function pollTeaProgress() {
    try {
        const response = await fetch("/api/progress", {cache:"no-store"});
        if (!response.ok) throw new Error("Progress unavailable");
        const state = await response.json();
        const vars = ENGINE.variables;
        vars["Website section"] = state.section;
        vars["Progress stage"] = state.stage;
        vars["Progress message"] = state.message;
        vars["Progress percent"] = state.percent;
        vars["Progress busy"] = state.busy;
        vars["Customer id"] = state.customer_id || 0;
        if (state.section === "intro" && state.customer_id > (vars["Seen customer"] || 0))
            vars["Customer arrived"] = true;
        if (state.section === "idle" && !vars["Intro playing"] && (vars["Menu ready"] || vars["Progress active"]))
            broadcastMessage("Return idle");
        if (state.busy && vars["Idle ready"]) {
            vars["Resume progress"] = true;
            vars["Customer arrived"] = true;
        }
        if (state.busy || vars["Resume progress"]) showTeaProgress();
    } catch (error) {
        if (ENGINE.variables["Progress active"])
            ENGINE.variables["Progress message"] = "Reconnecting to the machine…";
    } finally {
        setTimeout(pollTeaProgress, 250);
    }
}
requestAnimationFrame(teaOrderBridge);
pollTeaProgress();
