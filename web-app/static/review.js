for (const button of document.querySelectorAll("[data-copy]")) {
    button.addEventListener("click", async () => {
        const field = document.getElementById(button.dataset.copy);
        try {
            await navigator.clipboard.writeText(field.value);
            button.textContent = "Copied";
        } catch {
            field.focus();
            field.select();
            button.textContent = "Press Ctrl+C or Command+C";
        }
    });
}

const audio = document.getElementById("meeting-audio");
if (audio) {
    const status = document.getElementById("audio-status");
    let stopAt = null;

    for (const button of document.querySelectorAll("[data-start]")) {
        button.addEventListener("click", async () => {
            stopAt = Number(button.dataset.end);
            try {
                audio.currentTime = Number(button.dataset.start);
                await audio.play();
                status.textContent = "";
            } catch {
                stopAt = null;
                status.textContent = "Audio could not be played.";
            }
        });
    }

    audio.addEventListener("timeupdate", () => {
        if (stopAt !== null && audio.currentTime >= stopAt) {
            audio.pause();
            audio.currentTime = stopAt;
            stopAt = null;
        }
    });
}
