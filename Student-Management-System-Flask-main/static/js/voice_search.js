/**
 * Offline AI Voice Search (Faster-Whisper) controller.
 * Captures microphone audio via MediaRecorder and posts to /api/voice-search.
 */
(function () {
    let mediaRecorder = null;
    let audioChunks = [];
    let activeStream = null;
    let isRecording = false;

    window.initVoiceSearch = function (config) {
        const micBtn = document.getElementById(config.micBtnId);
        const searchInput = document.getElementById(config.searchInputId);
        const langSelect = document.getElementById(config.langSelectId);
        const statusBox = document.getElementById(config.statusBoxId);
        const onResults = config.onResults;

        if (!micBtn || !searchInput) return;

        function setStatus(html, type = "info") {
            if (!statusBox) return;
            statusBox.className = `alert alert-${type} py-2 px-3 mt-2 mb-0 small`;
            statusBox.innerHTML = html;
            statusBox.classList.remove("d-none");
        }

        function stopStream() {
            if (activeStream) {
                activeStream.getTracks().forEach((t) => t.stop());
                activeStream = null;
            }
        }

        micBtn.addEventListener("click", async function () {
            if (!isRecording) {
                if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                    setStatus(
                        '<i class="bi bi-exclamation-triangle-fill me-1"></i> Your browser does not support microphone recording.',
                        "danger"
                    );
                    return;
                }

                try {
                    activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
                    audioChunks = [];
                    const mimeType = MediaRecorder.isTypeSupported("audio/webm")
                        ? "audio/webm"
                        : "";
                    mediaRecorder = mimeType
                        ? new MediaRecorder(activeStream, { mimeType })
                        : new MediaRecorder(activeStream);

                    mediaRecorder.ondataavailable = (event) => {
                        if (event.data && event.data.size > 0) {
                            audioChunks.push(event.data);
                        }
                    };

                    mediaRecorder.onstop = async () => {
                        stopStream();
                        micBtn.classList.remove("mic-btn-recording");
                        micBtn.innerHTML = '<i class="bi bi-mic-fill"></i>';
                        isRecording = false;

                        if (audioChunks.length === 0) {
                            setStatus("No audio captured. Please try again.", "warning");
                            return;
                        }

                        setStatus(
                            '<span class="spinner-border spinner-border-sm me-2"></span>Recognizing speech with offline AI (Whisper)...',
                            "primary"
                        );

                        const blob = new Blob(audioChunks, { type: "audio/webm" });
                        const formData = new FormData();
                        formData.append("audio", blob, "voice_query.webm");
                        formData.append("language", langSelect ? langSelect.value : "auto");

                        try {
                            const resp = await fetch("/api/voice-search", {
                                method: "POST",
                                body: formData,
                            });
                            const data = await resp.json();

                            if (!resp.ok || data.error) {
                                setStatus(
                                    `<i class="bi bi-x-circle me-1"></i> ${data.error || "Voice search failed."}`,
                                    "danger"
                                );
                                return;
                            }

                            if (!data.recognized_text) {
                                setStatus(
                                    `<i class="bi bi-info-circle me-1"></i> ${data.message || "No speech detected."}`,
                                    "warning"
                                );
                                return;
                            }

                            searchInput.value = data.recognized_text;
                            setStatus(
                                `<i class="bi bi-check-circle-fill me-1"></i> Recognized (<strong>${data.language}</strong>): "<strong>${data.recognized_text}</strong>" — ${data.count} match(es) found.`,
                                data.count > 0 ? "success" : "warning"
                            );

                            if (typeof onResults === "function") {
                                onResults(data);
                            }
                        } catch (err) {
                            setStatus(
                                `<i class="bi bi-wifi-off me-1"></i> Network/server error: ${err.message}`,
                                "danger"
                            );
                        }
                    };

                    mediaRecorder.start();
                    isRecording = true;
                    micBtn.classList.add("mic-btn-recording");
                    micBtn.innerHTML = '<i class="bi bi-stop-fill"></i>';
                    setStatus(
                        '<i class="bi bi-record-circle text-danger me-1"></i> Listening... Speak student name or roll number, then click stop.',
                        "info"
                    );
                } catch (err) {
                    stopStream();
                    if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
                        setStatus(
                            '<i class="bi bi-mic-mute-fill me-1"></i> Microphone permission denied. Please allow microphone access in your browser.',
                            "danger"
                        );
                    } else {
                        setStatus(
                            `<i class="bi bi-exclamation-circle me-1"></i> Microphone error: ${err.message}`,
                            "danger"
                        );
                    }
                }
            } else {
                if (mediaRecorder && mediaRecorder.state !== "inactive") {
                    mediaRecorder.stop();
                }
            }
        });
    };
})();
