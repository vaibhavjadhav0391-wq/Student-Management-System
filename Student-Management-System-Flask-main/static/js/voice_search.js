/**
 * Smart Voice Search controller.
 * Uses Chrome/Edge Web Speech API (en-IN / mr-IN) for instant, accurate recognition
 * of Indian names & enrollment numbers, with automatic fallback to Whisper (/api/voice-search).
 */
(function () {
    let mediaRecorder = null;
    let audioChunks = [];
    let activeStream = null;
    let isRecording = false;
    let activeRecognition = null;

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

        function resetMicBtn() {
            isRecording = false;
            micBtn.classList.remove("mic-btn-recording");
            micBtn.innerHTML = '<i class="bi bi-mic-fill"></i>';
        }

        function stopStream() {
            if (activeStream) {
                activeStream.getTracks().forEach((t) => t.stop());
                activeStream = null;
            }
        }

        async function runTextSearchAndNotify(recognizedText, langLabel) {
            searchInput.value = recognizedText;
            try {
                const resp = await fetch(`/api/search?q=${encodeURIComponent(recognizedText)}`);
                const data = await resp.json();
                const count = data.count || 0;
                setStatus(
                    `<i class="bi bi-check-circle-fill me-1"></i> Recognized (<strong>${langLabel}</strong>): "<strong>${recognizedText}</strong>" &mdash; ${count} match(es) found.`,
                    count > 0 ? "success" : "warning"
                );
                if (typeof onResults === "function") {
                    onResults({ recognized_text: recognizedText, language: langLabel, count, results: data.results || [] });
                }
            } catch (err) {
                setStatus(`<i class="bi bi-wifi-off me-1"></i> Search error: ${err.message}`, "danger");
            }
        }

        async function startWhisperFallback() {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                setStatus('<i class="bi bi-exclamation-triangle-fill me-1"></i> Microphone not supported in this browser.', "danger");
                return;
            }
            try {
                activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
                audioChunks = [];
                const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
                mediaRecorder = mimeType ? new MediaRecorder(activeStream, { mimeType }) : new MediaRecorder(activeStream);

                mediaRecorder.ondataavailable = (event) => {
                    if (event.data && event.data.size > 0) audioChunks.push(event.data);
                };

                mediaRecorder.onstop = async () => {
                    stopStream();
                    resetMicBtn();
                    if (audioChunks.length === 0) {
                        setStatus("No audio captured. Please try again.", "warning");
                        return;
                    }
                    setStatus('<span class="spinner-border spinner-border-sm me-2"></span>Recognizing speech with AI (Whisper)...', "primary");
                    const blob = new Blob(audioChunks, { type: "audio/webm" });
                    const formData = new FormData();
                    formData.append("audio", blob, "voice_query.webm");
                    formData.append("language", langSelect ? langSelect.value : "auto");

                    try {
                        const resp = await fetch("/api/voice-search", { method: "POST", body: formData });
                        const data = await resp.json();
                        if (!resp.ok || data.error) {
                            setStatus(`<i class="bi bi-x-circle me-1"></i> ${data.error || "Voice search failed."}`, "danger");
                            return;
                        }
                        if (!data.recognized_text) {
                            setStatus(`<i class="bi bi-info-circle me-1"></i> ${data.message || "Could not hear clearly. Please speak closer to the mic."}`, "warning");
                            return;
                        }
                        searchInput.value = data.recognized_text;
                        setStatus(
                            `<i class="bi bi-check-circle-fill me-1"></i> Recognized (<strong>${data.language}</strong>): "<strong>${data.recognized_text}</strong>" &mdash; ${data.count} match(es) found.`,
                            data.count > 0 ? "success" : "warning"
                        );
                        if (typeof onResults === "function") onResults(data);
                    } catch (err) {
                        setStatus(`<i class="bi bi-wifi-off me-1"></i> Network/server error: ${err.message}`, "danger");
                    }
                };

                mediaRecorder.start();
                isRecording = true;
                micBtn.classList.add("mic-btn-recording");
                micBtn.innerHTML = '<i class="bi bi-stop-fill"></i>';
                setStatus('<i class="bi bi-record-circle text-danger me-1"></i> Listening (Whisper)... Speak now, then click stop.', "info");
            } catch (err) {
                stopStream();
                resetMicBtn();
                setStatus(`<i class="bi bi-mic-mute-fill me-1"></i> Microphone error: ${err.message}`, "danger");
            }
        }

        micBtn.addEventListener("click", function () {
            const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

            if (isRecording) {
                if (activeRecognition) {
                    activeRecognition.stop();
                } else if (mediaRecorder && mediaRecorder.state !== "inactive") {
                    mediaRecorder.stop();
                }
                return;
            }

            if (SpeechRecognition) {
                const recognition = new SpeechRecognition();
                activeRecognition = recognition;
                const selectedLang = langSelect ? langSelect.value : "auto";
                recognition.lang = selectedLang === "mr" ? "mr-IN" : "en-IN";
                recognition.interimResults = true;
                recognition.continuous = false;
                recognition.maxAlternatives = 1;

                let finalTranscript = "";

                recognition.onstart = function () {
                    isRecording = true;
                    micBtn.classList.add("mic-btn-recording");
                    micBtn.innerHTML = '<i class="bi bi-stop-fill"></i>';
                    const label = selectedLang === "mr" ? "Marathi" : "English (India)";
                    setStatus(`<i class="bi bi-record-circle text-danger me-1"></i> Listening (${label})... Speak student name or roll number.`, "info");
                };

                recognition.onresult = function (event) {
                    let interim = "";
                    for (let i = event.resultIndex; i < event.results.length; i++) {
                        const txt = event.results[i][0].transcript;
                        if (event.results[i].isFinal) {
                            finalTranscript += txt + " ";
                        } else {
                            interim += txt;
                        }
                    }
                    const preview = (finalTranscript + interim).trim();
                    if (preview) {
                        searchInput.value = preview;
                    }
                };

                recognition.onerror = function (event) {
                    activeRecognition = null;
                    resetMicBtn();
                    if (event.error === "not-allowed" || event.error === "service-not-allowed") {
                        setStatus('<i class="bi bi-mic-mute-fill me-1"></i> Microphone permission denied. Please allow mic access in your browser.', "danger");
                    } else if (event.error === "no-speech") {
                        setStatus('<i class="bi bi-info-circle me-1"></i> No speech detected. Please speak clearly into the microphone.', "warning");
                    } else {
                        // Seamless fallback to Whisper if browser speech service is unavailable
                        startWhisperFallback();
                    }
                };

                recognition.onend = function () {
                    activeRecognition = null;
                    resetMicBtn();
                    const cleanText = finalTranscript.trim() || searchInput.value.trim();
                    if (cleanText) {
                        const label = selectedLang === "mr" ? "Marathi" : "English";
                        runTextSearchAndNotify(cleanText, label);
                    }
                };

                recognition.start();
            } else {
                startWhisperFallback();
            }
        });
    };
})();
