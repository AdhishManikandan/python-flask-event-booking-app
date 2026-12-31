// Browser-based QR scanner using html5-qrcode.
// Scans a booking reference, sends it to POST /admin/verify-qr,
// and shows a clear success / already-used / invalid result.

(function () {
    const startBtn = document.getElementById("start-scan-btn");
    const stopBtn = document.getElementById("stop-scan-btn");
    const nextBtn = document.getElementById("scan-next-btn");
    const statusText = document.getElementById("scanner-status");
    const resultContainer = document.getElementById("scan-result");
    const manualForm = document.getElementById("manual-verify-form");
    const manualInput = document.getElementById("manual-ref-input");
    const fileInput = document.getElementById("qr-file-input");
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";
    const configEl = document.getElementById("scanner-config");
    const eventId = configEl && configEl.dataset.eventId ? parseInt(configEl.dataset.eventId, 10) : null;
    const statCheckedInBookings = document.getElementById("stat-checked-in-bookings");
    const statTotalBookings = document.getElementById("stat-total-bookings");
    const statCheckedInTickets = document.getElementById("stat-checked-in-tickets");
    const statTotalTickets = document.getElementById("stat-total-tickets");

    let html5QrCode = null;
    let isRunning = false;
    let isVerifying = false;

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text == null ? "" : String(text);
        return div.innerHTML;
    }

    function setStatus(message) {
        statusText.textContent = message;
    }

    function renderResult(data) {
        const styles = {
            success: { alert: "alert-success", heading: "Valid Ticket — Checked In" },
            already_used: { alert: "alert-warning", heading: "Already Checked In" },
            wrong_event: { alert: "alert-danger", heading: "Wrong Event Ticket" },
            invalid: { alert: "alert-danger", heading: "Invalid Ticket" },
            error: { alert: "alert-danger", heading: "Verification Error" },
        };
        const style = styles[data.result] || styles.error;

        let detailsHtml = "";
        if (data.booking) {
            const b = data.booking;
            detailsHtml = `
                <hr class="my-2">
                <div class="small">
                    <div><strong>Booking Ref:</strong> <span class="booking-ref-badge">${escapeHtml(b.booking_ref)}</span></div>
                    <div><strong>Attendee:</strong> ${escapeHtml(b.user_name)}</div>
                    <div><strong>Event:</strong> ${escapeHtml(b.event_title)}</div>
                    <div><strong>Tickets to Admit:</strong> <span class="fs-6 fw-bold">${escapeHtml(b.quantity)}</span></div>
                    ${b.checked_in_at ? `<div><strong>Checked In At:</strong> ${escapeHtml(b.checked_in_at)}</div>` : ""}
                </div>
            `;
        }

        resultContainer.innerHTML = `
            <div class="alert ${style.alert} shadow-sm mb-0" role="alert">
                <h5 class="alert-heading mb-1">${escapeHtml(style.heading)}</h5>
                <p class="mb-0">${escapeHtml(data.message)}</p>
                ${detailsHtml}
            </div>
        `;
        resultContainer.classList.remove("d-none");

        if (data.event_stats) {
            if (statCheckedInBookings) statCheckedInBookings.textContent = data.event_stats.checked_in_bookings;
            if (statTotalBookings) statTotalBookings.textContent = data.event_stats.total_bookings;
            if (statCheckedInTickets) statCheckedInTickets.textContent = data.event_stats.checked_in_tickets;
            if (statTotalTickets) statTotalTickets.textContent = data.event_stats.total_tickets;
        }

        if (isRunning) {
            nextBtn.classList.remove("d-none");
        }
    }

    async function verifyBookingRef(rawRef) {
        const bookingRef = (rawRef || "").trim().toUpperCase();
        if (!bookingRef || isVerifying) {
            return;
        }

        isVerifying = true;
        setStatus("Verifying booking reference...");

        try {
            const payload = { booking_ref: bookingRef };
            if (eventId !== null) {
                payload.event_id = eventId;
            }
            const response = await fetch("/admin/verify-qr", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrfToken,
                },
                body: JSON.stringify(payload),
            });

            const data = await response.json();
            renderResult(data);
            setStatus("Verification complete. Click 'Scan Next Ticket' to continue.");
        } catch (err) {
            renderResult({
                result: "error",
                message: "Could not reach the server. Check your connection and try again.",
            });
            setStatus("Server error.");
        } finally {
            isVerifying = false;
        }
    }

    async function onScanSuccess(decodedText) {
        if (isVerifying) {
            return;
        }
        // Pause scanner right away so the same QR code is not posted repeatedly
        if (html5QrCode && isRunning) {
            try {
                html5QrCode.pause(true);
            } catch (_) {
                // Ignore if already paused
            }
        }
        await verifyBookingRef(decodedText);
    }

    function describeCameraError(err) {
        const text = String(err && err.message ? err.message : err || "");
        const name = (err && err.name) || "";
        const detail = [name, text].filter(Boolean).join(": ");

        if (!window.isSecureContext) {
            return "Camera is blocked on non-HTTPS addresses. Open this page via http://127.0.0.1:5000, http://localhost:5000, or HTTPS.";
        }
        if (name === "NotAllowedError" || /permission|denied/i.test(text)) {
            return `Camera permission was denied (${detail || "NotAllowedError"}). Check browser site permissions AND your OS camera privacy/Snap settings, then try again.`;
        }
        if (name === "NotFoundError" || /no camera|device not found|requested device/i.test(text)) {
            return `No camera was found on this device (${detail || "NotFoundError"}). Connect/enable a webcam or use manual entry below.`;
        }
        if (name === "NotReadableError" || /in use|could not start video/i.test(text)) {
            return `Camera is already in use by another app or browser tab (${detail || "NotReadableError"}). Close it and try again.`;
        }
        return `Unable to start camera (${detail || "unknown error"}). Use manual entry below.`;
    }

    async function startScanner() {
        if (isRunning) {
            return;
        }
        if (typeof Html5Qrcode === "undefined") {
            renderResult({
                result: "error",
                message: "QR scanner library failed to load. Check internet access or use manual entry below.",
            });
            return;
        }
        if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            setStatus("Camera unavailable in this browser context.");
            renderResult({
                result: "error",
                message: describeCameraError(new Error("insecure context")),
            });
            return;
        }

        resultContainer.classList.add("d-none");
        nextBtn.classList.add("d-none");
        html5QrCode = new Html5Qrcode("qr-reader");
        const scanConfig = { fps: 10, qrbox: { width: 240, height: 240 } };

        try {
            setStatus("Requesting camera permission...");
            const cameras = await Html5Qrcode.getCameras();
            if (!cameras || cameras.length === 0) {
                const err = new Error("No cameras detected");
                err.name = "NotFoundError";
                throw err;
            }
            // Prefer a rear/back camera on phones; otherwise use the laptop camera
            const rear = cameras.find((c) => /back|rear|environment/i.test(c.label || ""));
            const selectedCameraId = rear ? rear.id : cameras[0].id;

            await html5QrCode.start(selectedCameraId, scanConfig, onScanSuccess);
            isRunning = true;
            startBtn.classList.add("d-none");
            stopBtn.classList.remove("d-none");
            setStatus("Camera active. Point it at a booking QR code.");
        } catch (err) {
            setStatus("Camera unavailable.");
            renderResult({
                result: "error",
                message: describeCameraError(err),
            });
        }
    }

    async function stopScanner() {
        if (!html5QrCode || !isRunning) {
            return;
        }
        try {
            await html5QrCode.stop();
            await html5QrCode.clear();
        } catch (_) {
            // Ignore cleanup errors
        }
        isRunning = false;
        stopBtn.classList.add("d-none");
        nextBtn.classList.add("d-none");
        startBtn.classList.remove("d-none");
        setStatus("Camera stopped.");
    }

    function resumeScanner() {
        nextBtn.classList.add("d-none");
        resultContainer.classList.add("d-none");
        if (html5QrCode && isRunning) {
            try {
                html5QrCode.resume();
                setStatus("Camera active. Point it at the next booking QR code.");
            } catch (_) {
                startScanner();
            }
        }
    }

    startBtn.addEventListener("click", startScanner);
    stopBtn.addEventListener("click", stopScanner);
    nextBtn.addEventListener("click", resumeScanner);

    manualForm.addEventListener("submit", async function (event) {
        event.preventDefault();
        const ref = manualInput.value;
        await verifyBookingRef(ref);
        manualInput.value = "";
        manualInput.focus();
    });

    if (fileInput) {
        fileInput.addEventListener("change", async function (event) {
            const file = event.target.files && event.target.files[0];
            if (!file) {
                return;
            }
            if (typeof Html5Qrcode === "undefined") {
                renderResult({
                    result: "error",
                    message: "QR scanner library failed to load. Check internet access or use manual entry below.",
                });
                fileInput.value = "";
                return;
            }

            setStatus("Reading QR code from image...");
            const fileScanner = new Html5Qrcode("qr-file-reader");
            try {
                const decodedText = await fileScanner.scanFile(file, false);
                await verifyBookingRef(decodedText);
            } catch (err) {
                setStatus("Could not read QR code from image.");
                renderResult({
                    result: "invalid",
                    message: "No valid QR code found in that image. Try a clearer screenshot or manual entry below.",
                });
            } finally {
                try {
                    fileScanner.clear();
                } catch (_) {
                    // Ignore cleanup errors
                }
                fileInput.value = "";
            }
        });
    }
})();
