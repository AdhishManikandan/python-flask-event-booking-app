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
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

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
            const response = await fetch("/admin/verify-qr", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrfToken,
                },
                body: JSON.stringify({ booking_ref: bookingRef }),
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

        resultContainer.classList.add("d-none");
        nextBtn.classList.add("d-none");
        html5QrCode = new Html5Qrcode("qr-reader");

        try {
            setStatus("Requesting camera permission...");
            await html5QrCode.start(
                { facingMode: "environment" },
                { fps: 10, qrbox: { width: 240, height: 240 } },
                onScanSuccess
            );
            isRunning = true;
            startBtn.classList.add("d-none");
            stopBtn.classList.remove("d-none");
            setStatus("Camera active. Point it at a booking QR code.");
        } catch (err) {
            setStatus("Camera unavailable.");
            renderResult({
                result: "error",
                message: "Unable to access camera. Allow camera permission (HTTPS or localhost required) or use manual entry below.",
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
})();
