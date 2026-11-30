// This control stays independent of scene animations and the canvas input queue.
(() => {
    const button = document.getElementById("quit-program");
    let stopping = false;
    async function quit(event) {
        event.preventDefault();
        event.stopPropagation();
        if (stopping) return;
        stopping = true;
        button.disabled = true;
        try {
            const response = await fetch("/api/quit", {method: "POST"});
            if (!response.ok) throw new Error("Shutdown failed: " + response.status);
            button.textContent = "…";
            button.title = "Stopping program…";
        } catch (error) {
            stopping = false;
            button.disabled = false;
            button.title = "Could not stop. Tap to retry.";
            console.error(error);
        }
    }
    // Stop on press, with click also supporting keyboard and older touch browsers.
    button.addEventListener("pointerdown", quit);
    button.addEventListener("click", quit);
})();
