/**
 * Smart Voice Search controller with live mic level meter, noise suppression,
 * auto-stop on silence, and Whisper + Gemini audio backend.
 */
(function () {
    let mediaRecorder = null;
    let audioChunks = [];
    let activeStream = null;
    let audioCtx = null;
    let rafId = 0;
    let maxTimer = null;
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

        function cleanupAudio() {
            isRecording = false;
            if (rafId) {
                cancelAnimationFrame(rafId);
                rafId = 0;
            }
            if (maxTimer) {
                clearTimeout(maxTimer);
                maxTimer = null;
            }
            if (audioCtx) {
                audioCtx.close().catch(() => {});
                audioCtx = null;
            }
            if (activeStream) {
                activeStream.getTracks().forEach((t) => t.stop());
                activeStream = null;
            }
            micBtn.classList.remove("mic-btn-recording");
            micBtn.innerHTML = '<i class="bi bi-mic-fill"></i>';
        }

        function stopRecording() {
            if (mediaRecorder && mediaRecorder.state === "recording") {
                mediaRecorder.stop();
            } else {
                cleanupAudio();
            }
        }

        micBtn.addEventListener("click", async function () {
            if (isRecording) {
                stopRecording();
                return;
            }

            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                setStatus('<i class="bi bi-exclamation-triangle-fill me-1"></i> Microphone not supported in this browser.', "danger");
                return;
            }

            try {
                activeStream = await navigator.mediaDevices.getUserMedia({
                    audio: {
                        echoCancellation: true,
                        noiseSuppression: true,
                        autoGainControl: true,
                    },
                });

                audioChunks = [];
                const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
                    ? "audio/webm;codecs=opus"
                    : MediaRecorder.isTypeSupported("audio/webm")
                    ? "audio/webm"
                    : "";

                mediaRecorder = mimeType
                    ? new MediaRecorder(activeStream, { mimeType })
                    : new MediaRecorder(activeStream);

                mediaRecorder.ondataavailable = (event) => {
                    if (event.data && event.data.size > 0) audioChunks.push(event.data);
                };

                let maxRmsSeen = 0;

                mediaRecorder.onstop = async () => {
                    const chunksCopy = audioChunks.slice();
                    const hadAudio = maxRmsSeen > 0.003;
                    cleanupAudio();

                    if (chunksCopy.length === 0) {
                        setStatus("No audio captured. Please check your microphone.", "warning");
                        return;
                    }
                    if (!hadAudio) {
                        setStatus('<i class="bi bi-mic-mute-fill me-1"></i> Your microphone appears muted or silent. Check Windows Sound input device.', "warning");
                        return;
                    }

                    setStatus('<span class="spinner-border spinner-border-sm me-2"></span>Recognizing speech...', "primary");
                    const blob = new Blob(chunksCopy, { type: mimeType || "audio/webm" });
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
                            setStatus(`<i class="bi bi-info-circle me-1"></i> ${data.message || "Could not hear clearly. Please try again."}`, "warning");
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

                const waveBarsHtml = Array.from({ length: 18 }, () => '<span class="voice-wave-bar"></span>').join("");
                setStatus(
                    '<div class="d-flex align-items-center justify-content-between gap-2">' +
                    '<span><i class="bi bi-record-circle text-danger me-1"></i> Listening... Speak student name or roll number</span>' +
                    `<div id="micWaveform" class="voice-wave">${waveBarsHtml}</div>` +
                    '</div>',
                    "info"
                );

                const AudioCtx = window.AudioContext || window.webkitAudioContext;
                if (AudioCtx) {
                    audioCtx = new AudioCtx();
                    const source = audioCtx.createMediaStreamSource(activeStream);
                    const analyser = audioCtx.createAnalyser();
                    analyser.fftSize = 128;
                    analyser.smoothingTimeConstant = 0.65;
                    source.connect(analyser);
                    const timeData = new Uint8Array(analyser.fftSize);
                    const freqData = new Uint8Array(analyser.frequencyBinCount);
                    const waveEl = document.getElementById("micWaveform");
                    const waveBars = waveEl ? waveEl.querySelectorAll(".voice-wave-bar") : [];

                    let spokeOnce = false;
                    let silenceStart = 0;
                    const startTime = performance.now();

                    const monitor = () => {
                        if (!isRecording) return;
                        analyser.getByteTimeDomainData(timeData);
                        analyser.getByteFrequencyData(freqData);

                        let sum = 0;
                        for (let i = 0; i < timeData.length; i++) {
                            const v = (timeData[i] - 128) / 128;
                            sum += v * v;
                        }
                        const rms = Math.sqrt(sum / timeData.length);
                        if (rms > maxRmsSeen) maxRmsSeen = rms;

                        // Animate ChatGPT-style waveform bars from live frequency bins
                        if (waveBars.length) {
                            const half = waveBars.length / 2;
                            for (let i = 0; i < waveBars.length; i++) {
                                const distFromCenter = Math.abs(i - half);
                                const bin = Math.min(freqData.length - 1, Math.floor(2 + distFromCenter * 2));
                                const amp = freqData[bin] / 255;
                                const h = Math.max(4, Math.min(26, Math.round(4 + amp * 24)));
                                waveBars[i].style.height = h + "px";
                            }
                        }

                        const now = performance.now();
                        if (rms > 0.012 && now - startTime > 300) {
                            spokeOnce = true;
                            silenceStart = 0;
                        } else if (spokeOnce && now - startTime > 1500) {
                            if (!silenceStart) silenceStart = now;
                            if (now - silenceStart > 1300) {
                                stopRecording();
                                return;
                            }
                        }
                        rafId = requestAnimationFrame(monitor);
                    };
                    rafId = requestAnimationFrame(monitor);
                }

                mediaRecorder.start();
                isRecording = true;
                micBtn.classList.add("mic-btn-recording");
                micBtn.innerHTML = '<i class="bi bi-stop-fill"></i>';

                maxTimer = setTimeout(() => {
                    if (isRecording) stopRecording();
                }, 6000);
            } catch (err) {
                cleanupAudio();
                if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
                    setStatus('<i class="bi bi-mic-mute-fill me-1"></i> Microphone permission denied. Please allow mic access in your browser.', "danger");
                } else {
                    setStatus(`<i class="bi bi-exclamation-circle me-1"></i> Microphone error: ${err.message}`, "danger");
                }
            }
        });
    };
})();
