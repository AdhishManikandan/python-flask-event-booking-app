// Non-scrollable single-month Date & Time picker for admin event forms.
// Submits value in YYYY-MM-DDTHH:MM format via the hidden input so the
// Flask backend (parse_event_form) needs no changes.

(function () {
    const hiddenInput = document.getElementById("event_date");
    const displayInput = document.getElementById("event_date_display");
    const toggleBtn = document.getElementById("event_date_toggle");
    const popover = document.getElementById("event_date_popover");
    const form = hiddenInput ? hiddenInput.closest("form") : null;

    if (!hiddenInput || !displayInput || !toggleBtn || !popover) {
        return;
    }

    const MONTHS = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ];
    const SHORT_MONTHS = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
    ];
    const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

    function pad2(n) {
        return String(n).padStart(2, "0");
    }

    function parseValue(raw) {
        const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(raw || "");
        if (!match) {
            return null;
        }
        return {
            year: parseInt(match[1], 10),
            month: parseInt(match[2], 10) - 1,
            day: parseInt(match[3], 10),
            hour24: parseInt(match[4], 10),
            minute: parseInt(match[5], 10),
        };
    }

    function to24Hour(hour12, period) {
        const h = parseInt(hour12, 10);
        if (period === "AM") {
            return h === 12 ? 0 : h;
        }
        return h === 12 ? 12 : h + 12;
    }

    function to12Hour(hour24) {
        const period = hour24 >= 12 ? "PM" : "AM";
        let hour12 = hour24 % 12;
        if (hour12 === 0) {
            hour12 = 12;
        }
        return { hour12, period };
    }

    function formatDisplay(state) {
        const { hour12, period } = to12Hour(state.hour24);
        return (
            pad2(state.day) + " " +
            SHORT_MONTHS[state.month] + " " +
            state.year + ", " +
            pad2(hour12) + ":" + pad2(state.minute) + " " + period
        );
    }

    function formatValue(state) {
        return (
            state.year + "-" +
            pad2(state.month + 1) + "-" +
            pad2(state.day) + "T" +
            pad2(state.hour24) + ":" +
            pad2(state.minute)
        );
    }

    const now = new Date();
    const initial = parseValue(hiddenInput.value);

    // Selected date/time state (null if not yet chosen)
    let selected = initial ? { ...initial } : null;

    // Month currently shown in the fixed calendar grid
    let viewYear = initial ? initial.year : now.getFullYear();
    let viewMonth = initial ? initial.month : now.getMonth();

    // Time defaults for when user clicks a day
    let selHour12 = initial ? to12Hour(initial.hour24).hour12 : 10;
    let selMinute = initial ? initial.minute : 0;
    let selPeriod = initial ? to12Hour(initial.hour24).period : "AM";

    function syncInputs() {
        if (selected) {
            hiddenInput.value = formatValue(selected);
            displayInput.value = formatDisplay(selected);
            displayInput.setCustomValidity("");
        } else {
            hiddenInput.value = "";
            displayInput.value = "";
        }
    }

    function buildOptions(start, end, selectedVal, formatter) {
        let html = "";
        for (let i = start; i <= end; i++) {
            const selAttr = i === selectedVal ? " selected" : "";
            const label = formatter ? formatter(i) : pad2(i);
            html += `<option value="${i}"${selAttr}>${label}</option>`;
        }
        return html;
    }

    function render() {
        const firstDay = new Date(viewYear, viewMonth, 1).getDay();
        const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
        const todayY = now.getFullYear();
        const todayM = now.getMonth();
        const todayD = now.getDate();

        let cellsHtml = WEEKDAYS.map(
            (w) => `<div class="dt-weekday">${w}</div>`
        ).join("");

        // Empty cells before the 1st of the month
        for (let i = 0; i < firstDay; i++) {
            cellsHtml += `<div class="dt-day-empty"></div>`;
        }

        for (let day = 1; day <= daysInMonth; day++) {
            const isSelected =
                selected &&
                selected.year === viewYear &&
                selected.month === viewMonth &&
                selected.day === day;
            const isToday =
                viewYear === todayY && viewMonth === todayM && day === todayD;

            const classes = ["dt-day"];
            if (isSelected) classes.push("selected");
            else if (isToday) classes.push("today");

            cellsHtml += `<button type="button" class="${classes.join(" ")}" data-day="${day}">${day}</button>`;
        }

        popover.innerHTML = `
            <div class="dt-header">
                <button type="button" class="btn btn-sm btn-outline-secondary dt-nav-btn" data-nav="prev" aria-label="Previous month">&lsaquo;</button>
                <span class="fw-semibold small">${MONTHS[viewMonth]} ${viewYear}</span>
                <button type="button" class="btn btn-sm btn-outline-secondary dt-nav-btn" data-nav="next" aria-label="Next month">&rsaquo;</button>
            </div>
            <div class="dt-grid">${cellsHtml}</div>
            <div class="dt-time-row border-top pt-2 mt-2">
                <span class="small text-muted me-1">Time:</span>
                <select class="form-select form-select-sm dt-time-select" data-time="hour" aria-label="Hour">
                    ${buildOptions(1, 12, selHour12)}
                </select>
                <span class="fw-semibold">:</span>
                <select class="form-select form-select-sm dt-time-select" data-time="minute" aria-label="Minute">
                    ${buildOptions(0, 59, selMinute)}
                </select>
                <select class="form-select form-select-sm dt-period-select" data-time="period" aria-label="AM or PM">
                    <option value="AM"${selPeriod === "AM" ? " selected" : ""}>AM</option>
                    <option value="PM"${selPeriod === "PM" ? " selected" : ""}>PM</option>
                </select>
            </div>
            <div class="d-flex justify-content-between gap-2 mt-2 pt-2 border-top">
                <button type="button" class="btn btn-sm btn-outline-secondary" data-action="clear">Clear</button>
                <button type="button" class="btn btn-sm btn-primary px-3" data-action="done">Done</button>
            </div>
        `;
    }

    function openPopover() {
        render();
        popover.classList.remove("d-none");
        toggleBtn.setAttribute("aria-expanded", "true");
    }

    function closePopover() {
        popover.classList.add("d-none");
        toggleBtn.setAttribute("aria-expanded", "false");
    }

    function togglePopover() {
        if (popover.classList.contains("d-none")) {
            openPopover();
        } else {
            closePopover();
        }
    }

    function updateSelectedTime() {
        if (!selected) {
            return;
        }
        selected.hour24 = to24Hour(selHour12, selPeriod);
        selected.minute = selMinute;
        syncInputs();
    }

    // Prevent mouse-wheel / trackpad scrolling inside the calendar popup
    // so neither the calendar nor the page behind it scrolls accidentally.
    popover.addEventListener(
        "wheel",
        function (event) {
            event.preventDefault();
            event.stopPropagation();
        },
        { passive: false }
    );

    popover.addEventListener("click", function (event) {
        // Keep clicks inside the popover from bubbling to the document close handler
        // (re-rendering replaces the clicked button node, so contains(target) would be false).
        event.stopPropagation();

        const navBtn = event.target.closest("[data-nav]");
        if (navBtn) {
            if (navBtn.dataset.nav === "prev") {
                viewMonth -= 1;
                if (viewMonth < 0) {
                    viewMonth = 11;
                    viewYear -= 1;
                }
            } else {
                viewMonth += 1;
                if (viewMonth > 11) {
                    viewMonth = 0;
                    viewYear += 1;
                }
            }
            render();
            return;
        }

        const dayBtn = event.target.closest("[data-day]");
        if (dayBtn) {
            const day = parseInt(dayBtn.dataset.day, 10);
            selected = {
                year: viewYear,
                month: viewMonth,
                day,
                hour24: to24Hour(selHour12, selPeriod),
                minute: selMinute,
            };
            syncInputs();
            render();
            return;
        }

        const actionBtn = event.target.closest("[data-action]");
        if (actionBtn) {
            if (actionBtn.dataset.action === "clear") {
                selected = null;
                syncInputs();
                render();
            } else if (actionBtn.dataset.action === "done") {
                if (selected) {
                    updateSelectedTime();
                }
                closePopover();
            }
        }
    });

    popover.addEventListener("change", function (event) {
        const role = event.target.dataset.time;
        if (!role) {
            return;
        }
        if (role === "hour") {
            selHour12 = parseInt(event.target.value, 10);
        } else if (role === "minute") {
            selMinute = parseInt(event.target.value, 10);
        } else if (role === "period") {
            selPeriod = event.target.value;
        }
        updateSelectedTime();
    });

    displayInput.addEventListener("click", openPopover);
    toggleBtn.addEventListener("click", togglePopover);

    // Block arrow-key / wheel changes on the read-only display input
    displayInput.addEventListener("wheel", function (event) {
        event.preventDefault();
    }, { passive: false });

    document.addEventListener("click", function (event) {
        if (
            !popover.classList.contains("d-none") &&
            !popover.contains(event.target) &&
            event.target !== displayInput &&
            !toggleBtn.contains(event.target)
        ) {
            closePopover();
        }
    });

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && !popover.classList.contains("d-none")) {
            closePopover();
        }
    });

    if (form) {
        form.addEventListener("submit", function (event) {
            if (!hiddenInput.value) {
                event.preventDefault();
                displayInput.setCustomValidity("Please select an event date and time.");
                displayInput.reportValidity();
                openPopover();
            }
        });
    }

    syncInputs();
})();
