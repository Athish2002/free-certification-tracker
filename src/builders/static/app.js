/* CertPulse Client Application — Enterprise Static Interactive Catalog */
function escapeHtml(str) {
    if (str == null) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function escapeJs(str) {
    if (str == null) return "";
    return String(str)
        .replace(/\\/g, "\\\\")
        .replace(/'/g, "\\'")
        .replace(/"/g, '\\"')
        .replace(/</g, "\\x3c")
        .replace(/>/g, "\\x3e");
}

function sanitizeUrl(url) {
    if (!url || typeof url !== "string") return "#";
    const trimmed = url.trim();
    if (trimmed.startsWith("/") || trimmed.startsWith("./") || trimmed.startsWith("#")) {
        return escapeHtml(trimmed);
    }
    try {
        const baseOrigin =
            typeof window === "object" && window && window.location
                ? window.location.origin
                : "https://example.org";
        const parsed = new URL(trimmed, baseOrigin);
        if (parsed.protocol === "https:" || parsed.protocol === "http:") {
            return escapeHtml(parsed.href);
        }
    } catch (_err) {
        return "#";
    }
    return "#";
}

(function () {
    "use strict";

    const dataEl = document.getElementById("certpulse-data");
    const newsDataEl = document.getElementById("certpulse-news-data");
    const offersData = dataEl ? JSON.parse(dataEl.textContent || "[]") : [];
    const newsData = newsDataEl ? JSON.parse(newsDataEl.textContent || "[]") : [];
    window.offersData = offersData;

    // The page is static. If the automation stops, it must not keep showing old offers as open.
    const MAX_DAYS_WITHOUT_CHECK = 3;
    const MAX_DAYS_SINCE_FOUND = 7;
    (function stopShowingLapsedOffers() {
        const now = Date.now();
        let lapsed = 0;
        let lastCheck = 0;
        offersData.forEach((o) => {
            lastCheck = Math.max(lastCheck, Date.parse((o.evidence_check || {}).checked_at) || 0);
            const seen = Math.max(Date.parse((o.evidence_check || {}).last_found_at) || 0, Date.parse((o.policy_note || {}).reviewed_on) || 0);
            if (o.status === "Active" && now - seen > MAX_DAYS_SINCE_FOUND * 86400000) {
                o.status = "Review Needed";
                o.inspection_notes = `The quoted sentence was last found on the vendor page on ${new Date(seen).toISOString().slice(0, 10)}.`;
                ["claim_steps", "redemption_guide", "cart_balance_verified", "checkout_field", "eligibility"].forEach((k) => delete o[k]);
                lapsed += 1;
            }
        });
        const stale = lastCheck > 0 && now - lastCheck > MAX_DAYS_WITHOUT_CHECK * 86400000;
        if (!lapsed && !stale) return;
        const active = offersData.filter((o) => o.status === "Active").length;
        document.querySelectorAll("[data-active-count]").forEach((el) => (el.textContent = active));
        const box = document.createElement("p");
        box.id = "staleNotice";
        box.className = "evidence-box";
        box.setAttribute("role", "status");
        box.textContent =
            (stale ? `The automated checks last ran on ${new Date(lastCheck).toISOString().slice(0, 10)}. Terms on this page, including freebies, may have changed since. ` : "") +
            (lapsed ? `${lapsed} offer(s) have not been checked for over ${MAX_DAYS_SINCE_FOUND} days and are shown as Needs re-check.` : "");
        const main = document.querySelector("main");
        if (main) main.prepend(box);
    })();
    window.newsData = newsData;
    window.escapeHtml = escapeHtml;
    window.escapeJs = escapeJs;
    window.sanitizeUrl = sanitizeUrl;
    window.getOfferTier = getOfferTier;

    const THEMES = [
        { id: "github-dark", name: "GitHub Dark", meta: "#0d1117", type: "dark" },
        { id: "github-light", name: "GitHub Light", meta: "#ffffff", type: "light" },
    ];
    window.THEMES = THEMES;

    let currentTier = "all";
    let currentCategory = "All";
    let currentSearch = "";
    let currentLayout = "grid";
    let currentTab = "vouchers";
    let currentNewsCategory = "All";
    let currentNewsSearch = "";
    let previousActiveElement = null;

    let checkedOfferIds = [];
    try {
        checkedOfferIds = JSON.parse(localStorage.getItem("certpulse_checked_offers") || "[]");
        if (!Array.isArray(checkedOfferIds)) checkedOfferIds = [];
    } catch (_err) {
        checkedOfferIds = [];
    }

    function showToast(msg) {
        const toast = document.getElementById("toast");
        if (!toast) return;
        toast.textContent = msg;
        toast.classList.remove("hidden");
        clearTimeout(toast._timer);
        toast._timer = setTimeout(() => toast.classList.add("hidden"), 2600);
    }

    function applyTheme(id) {
        const targetId = id === "github-light" || id === "light" ? "github-light" : "github-dark";
        document.documentElement.setAttribute("data-theme", targetId);
        try {
            localStorage.setItem("certpulse_theme_v2", targetId);
            localStorage.setItem("theme", targetId);
        } catch (_err) {}
        const meta = document.getElementById("themeColorMeta");
        if (meta) meta.content = targetId === "github-light" ? "#ffffff" : "#0d1117";
        const btn = document.getElementById("themeToggleBtn");
        if (btn) btn.textContent = targetId === "github-light" ? "Dark theme" : "Light theme";
    }
    window.applyTheme = applyTheme;

    window.toggleTheme = function toggleTheme() {
        const current = document.documentElement.getAttribute("data-theme") || "github-dark";
        applyTheme(current === "github-light" ? "github-dark" : "github-light");
    };

    function getPolicy(offer) {
        return offer.policy_note || offer.truth_verification || null;
    }

    function getOfferTier(offer) {
        if (offer.is_historical_archive) return "wave";
        return offer.category_tier || "badge";
    }

    function getPlatformBadgeHtml(platform) {
        const label = escapeHtml((platform || "?").trim().slice(0, 2).toUpperCase());
        return `<span class="badge" style="min-width:26px;justify-content:center;font-weight:700;" aria-hidden="true">${label}</span>`;
    }

    function isOfferTracked(id) {
        return checkedOfferIds.includes(id);
    }

    window.toggleOfferChecked = function toggleOfferChecked(id) {
        const idx = checkedOfferIds.indexOf(id);
        if (idx >= 0) {
            checkedOfferIds.splice(idx, 1);
            showToast("Removed from saved study list");
        } else {
            checkedOfferIds.push(id);
            showToast("Saved to study list (stored in browser)");
        }
        try {
            localStorage.setItem("certpulse_checked_offers", JSON.stringify(checkedOfferIds));
        } catch (_err) {}
        renderCards();
    };

    window.downloadCalendarReminder = function downloadCalendarReminder(id) {
        const offer = offersData.find((o) => o.id === id);
        if (!offer) return;
        const dt = new Date(Date.now() + 7 * 86400000);
        const ymd = dt.toISOString().slice(0, 10).replace(/-/g, "");
        const ics = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//CertPulse//Tracker//EN",
            "BEGIN:VEVENT",
            "UID:" + id + "@certpulse",
            "DTSTART;VALUE=DATE:" + ymd,
            "SUMMARY:" + String(offer.platform || "") + " - " + String(offer.title || ""),
            "URL:" + String(offer.direct_verified_url || offer.url || ""),
            "END:VEVENT",
            "END:VCALENDAR",
        ].join("\r\n");
        const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = id + "-reminder.ics";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    };

    function getFilteredOffers() {
        const statusEl = document.getElementById("statusFilter");
        const statusVal = statusEl ? statusEl.value : "active";
        const sortEl = document.getElementById("sortSelect");
        const sortVal = sortEl ? sortEl.value : "name-asc";

        return offersData
            .filter((o) => {
                if (currentTier !== "all") {
                    const tier = getOfferTier(o);
                    if (currentTier === "wave" && tier !== "wave") return false;
                    if (currentTier === "discount" && tier !== "discount") return false;
                    if ((currentTier === "badge" || currentTier === "skill_badge_lab") && tier !== "badge") {
                        return false;
                    }
                    if (currentTier === "proctored_exam" && tier === "badge") return false;
                }

                if (currentCategory === "Tracked") {
                    if (!isOfferTracked(o.id)) return false;
                } else if (currentCategory === "History") {
                    if (!o.is_historical_archive && o.status !== "Expired") return false;
                } else if (currentCategory !== "All") {
                    const cat = (o.category || "").toLowerCase();
                    const platform = (o.platform || "").toLowerCase();
                    if (currentCategory === "Cloud" && !cat.includes("cloud") && !platform.includes("cloud")) return false;
                    if (currentCategory === "Security" && !cat.includes("security")) return false;
                    if (currentCategory === "DevOps" && !cat.includes("devops") && !cat.includes("api")) return false;
                    if (currentCategory === "AI & Data" && !cat.includes("ai") && !cat.includes("data")) return false;
                    if (currentCategory === "Networking" && !cat.includes("network") && !cat.includes("system")) {
                        return false;
                    }
                }

                if (statusVal === "active" && o.status !== "Active") return false;
                if (statusVal === "closed" && (o.status === "Active" || o.is_historical_archive)) return false;
                if (statusVal === "history" && !o.is_historical_archive) return false;

                if (currentSearch) {
                    const q = currentSearch.toLowerCase();
                    const hay = [
                        o.title,
                        o.platform,
                        o.certification_name,
                        o.category,
                        o.exam_code,
                        o.eligibility,
                        o.credential_tier,
                    ]
                        .filter(Boolean)
                        .join(" ")
                        .toLowerCase();
                    if (!hay.includes(q)) return false;
                }
                return true;
            })
            .sort((a, b) => {
                if (sortVal === "title-asc") {
                    return (a.title || "").localeCompare(b.title || "");
                }
                return (a.platform || "").localeCompare(b.platform || "");
            });
    }

    function statusLabel(status) {
        return !status || status === "Review Needed" ? "Needs re-check" : status;
    }

    function tierLabel(o) {
        if (o.is_historical_archive) return "Past campaign, unconfirmed";
        const tier = getOfferTier(o);
        if (tier === "discount") return "Discount or student offer";
        if (tier === "wave") return "Exam offer";
        return "Course or badge";
    }

    function renderStatusBadge(status) {
        if (status === "Active") {
            return '<span class="badge badge-active">Active</span>';
        }
        if (status === "Broken Link" || status === "Server Error") {
            return `<span class="badge badge-danger">${escapeHtml(status)}</span>`;
        }
        return `<span class="badge badge-warn">${escapeHtml(statusLabel(status))}</span>`;
    }

    // "Verified" is used only when a person compared the page with the quotes. An AI reading says so.
    function readerLine(p) {
        const who = p.reviewed_by || "unknown";
        return `${/^(agent:|unknown$)/.test(who) ? "Read" : "Verified"} by ${who} on ${p.reviewed_on || "an unrecorded date"}`;
    }

    function renderEvidenceBlock(o) {
        const ev = getPolicy(o) || {};
        const ec = o.evidence_check || {};
        if (o.is_historical_archive) {
            const link = o.archive_url
                ? ` <a href="${sanitizeUrl(o.archive_url)}" target="_blank" rel="noopener">Archived page</a>`
                : "";
            return `<div data-evidence="none" class="evidence-box">${escapeHtml(o.inspection_notes || "Nothing confirmed.")}${link}</div>`;
        }
        if (!ev.evidence_quote || !ev.evidence_url) {
            return '<div data-evidence="none" class="evidence-box"><span style="color:var(--fg-muted);">No quoted source recorded. Open the vendor page to check current terms.</span></div>';
        }
        let checkText = "Not yet re-checked automatically";
        let checkColor = "var(--fg-muted)";
        if (ec.result === "found") {
            checkText = `Sentence found on vendor page (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
        } else if (ec.result === "not_found") {
            checkText = `Sentence not found on last check (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
            checkColor = "var(--attention-fg)";
        }
        const cc = o.catalog_check || {};
        let catHtml = "";
        if (cc.status === "listed_active") {
            catHtml = `<div class="evidence-meta" style="color:var(--fg-muted);">Public catalog: listed active in ${escapeHtml(cc.catalog_source || "vendor catalog")}</div>`;
        } else if (cc.status === "retired_in_catalog") {
            catHtml = `<div class="evidence-meta" style="color:var(--attention-fg);">Public catalog: marked retired in ${escapeHtml(cc.catalog_source || "vendor catalog")}</div>`;
        }
        return `
        <div data-evidence="quote" class="evidence-box">
            <div class="evidence-label">What the vendor page says</div>
            <blockquote class="evidence-quote">${escapeHtml(ev.evidence_quote)}</blockquote>
            ${(ev.supporting_quotes || []).map((q) => `<blockquote class="evidence-quote">${escapeHtml(q)}</blockquote>`).join("")}
            <div class="evidence-meta tabular-nums">${escapeHtml(readerLine(ev))} · <a href="${sanitizeUrl(ev.evidence_url)}" target="_blank" rel="noopener">open source page</a></div>
            <div class="evidence-meta tabular-nums" style="color:${checkColor};">${checkText}</div>
            ${catHtml}
        </div>`;
    }

    function renderCardHtml(o) {
        const tierChip = `<span class="badge badge-accent">${tierLabel(o)}</span>`;

        const pol = getPolicy(o) || {};
        let policyChip = "";
        if (pol.policy_type === "partial_discount_copay") {
            policyChip = `<span class="badge badge-warn">${escapeHtml(o.copay_terms || "Partial discount (co-pay)")}</span>`;
        } else if (pol.policy_type === "student_verified_only") {
            policyChip = '<span class="badge badge-accent">Student / Educator Verification</span>';
        } else if (pol.policy_type === "verified_100pct_free" && o.status === "Active") {
            policyChip = '<span class="badge badge-active">Policy note: free</span>';
        }

        const checkedBadge = o.last_zero_dollar_confirmed_date
            ? `<span class="badge tabular-nums" title="Date the vendor terms were last recorded as read. The automated check date is shown under the quote.">Terms read ${escapeHtml(o.last_zero_dollar_confirmed_date)}</span>`
            : "";
        const targetUrl = sanitizeUrl(o.direct_verified_url || o.verified_vendor_url || o.url);

        const selectedCls = selectedInspectorId === o.id ? " is-selected" : "";

        return `
        <article class="primer-card${selectedCls}" id="card-${escapeHtml(o.id)}" data-offer-id="${escapeJs(o.id)}" onclick="selectOfferForInspector('${escapeJs(o.id)}')">
            <div>
                <div class="card-top">
                    <div class="vendor-meta">
                        ${getPlatformBadgeHtml(o.platform)}
                        <span class="vendor-name">${escapeHtml(o.platform)}</span>
                    </div>
                    ${renderStatusBadge(o.status)}
                </div>
                <div class="chip-row">
                    ${tierChip}
                    ${checkedBadge}
                    ${policyChip}
                </div>
                <h3 class="card-title">${escapeHtml(o.title)}</h3>
                ${renderEvidenceBlock(o)}
                ${o.eligibility ? `<p class="card-elig">${escapeHtml(o.eligibility)}</p>` : ""}
            </div>
            <div class="card-footer">
                <div class="card-actions-left">
                    <button type="button" class="btn btn-subtle" data-details-id="${escapeJs(o.id)}" onclick="openProofModal('${escapeJs(o.id)}')">Details</button>
                    ${
                        o.has_proof
                            ? `<button type="button" class="btn" data-proof-id="${escapeJs(o.id)}" onclick="openProofModal('${escapeJs(o.id)}')">Screenshot</button>`
                            : '<span style="font-size:11px;color:var(--fg-subtle);">No screenshot</span>'
                    }
                    ${o.status === "Active" ? `<button type="button" class="btn" onclick="openRedemptionFor('${escapeJs(o.id)}')">Where to apply</button>` : ""}
                    <button type="button" class="btn btn-icon" onclick="toggleOfferChecked('${escapeJs(o.id)}')" title="Save to study list">${isOfferTracked(o.id) ? "Saved" : "Save"}</button>
                </div>
                <a href="${targetUrl}" target="_blank" rel="noopener" class="btn btn-primary">Open vendor page</a>
            </div>
        </article>`;
    }

    function renderGridView(filtered) {
        const grid = document.getElementById("offersGrid");
        if (!grid) return;

        if (filtered.length === 0) {
            grid.innerHTML = `
            <div class="empty-state">
                <div style="font-weight:700;color:var(--fg-default);margin-bottom:6px;">No offers match the current filter</div>
                <p style="margin:0 0 12px;">Switch status to "Needs re-check / Closed" or reset filters to see other tracked programs.</p>
                <button type="button" class="btn" onclick="resetFilters()">Reset filters</button>
            </div>`;
            return;
        }

        const waves = filtered.filter((o) => getOfferTier(o) === "wave");
        const discounts = filtered.filter((o) => getOfferTier(o) === "discount");
        const badges = filtered.filter((o) => getOfferTier(o) === "badge");

        let html = "";
        if (waves.length > 0) {
            html += `
            <div class="section-header">
                <div>
                    <h2>Exam Offers</h2>
                    <p>Offers for certification exams. Only those marked Active are confirmed as open.</p>
                </div>
                <span class="section-count tabular-nums">${waves.length}</span>
            </div>
            ${waves.map(renderCardHtml).join("")}`;
        }

        if (discounts.length > 0) {
            html += `
            <div class="section-header">
                <div>
                    <h2>Discounts and Student-Only Offers</h2>
                    <p>Partial discounts and academic programs. Co-pays and student restrictions are listed clearly.</p>
                </div>
                <span class="section-count tabular-nums">${discounts.length}</span>
            </div>
            ${discounts.map(renderCardHtml).join("")}`;
        }

        if (badges.length > 0) {
            html += `
            <details class="badges-details" open>
                <summary>
                    <div>
                        <h2 style="margin:0;font-size:14px;font-weight:700;">Courses and Badges</h2>
                        <p style="margin:2px 0 0;font-size:12px;color:var(--fg-muted);">Ongoing unproctored courses, labs, and digital badges (not proctored exam vouchers).</p>
                    </div>
                    <span class="section-count tabular-nums">${badges.length}</span>
                </summary>
                <div class="badges-subgrid">
                    ${badges.map(renderCardHtml).join("")}
                </div>
            </details>`;
        }

        grid.innerHTML = html;
    }

    function renderTableView(filtered) {
        const tbody = document.getElementById("offersTableBody");
        if (!tbody) return;
        if (filtered.length === 0) {
            tbody.innerHTML = '<div style="padding:24px;text-align:center;color:var(--fg-muted);">No records found matching criteria.</div>';
            return;
        }

        const renderRow = (o) => {
            const targetUrl = sanitizeUrl(o.direct_verified_url || o.verified_vendor_url || o.url);
            const selectedCls = selectedInspectorId === o.id ? " is-selected" : "";
            return `
            <div class="table-row${selectedCls}" data-offer-id="${escapeJs(o.id)}" onclick="selectOfferForInspector('${escapeJs(o.id)}')">
                <div class="vendor-meta">
                    ${getPlatformBadgeHtml(o.platform)}
                    <div>
                        <div class="vendor-name">${escapeHtml(o.platform)}</div>
                        <span class="badge" style="margin-top:3px;">${tierLabel(o)}</span>
                    </div>
                </div>
                <div>
                    <div style="font-weight:600;color:var(--fg-default);">${escapeHtml(o.certification_name || o.title)}</div>
                    <div style="font-size:12px;color:var(--fg-muted);">${escapeHtml(o.category)}</div>
                </div>
                <div>
                    ${renderStatusBadge(o.status)}
                    <div style="font-size:11px;color:var(--fg-muted);margin-top:3px;">${escapeHtml(o.copay_terms || "—")}</div>
                </div>
                <div class="card-actions-left" style="justify-content:flex-end;">
                    <button type="button" class="btn btn-subtle" data-details-id="${escapeJs(o.id)}" onclick="event.stopPropagation(); openProofModal('${escapeJs(o.id)}')">Details</button>
                    ${
                        o.has_proof
                            ? `<button type="button" class="btn" data-proof-id="${escapeJs(o.id)}" onclick="event.stopPropagation(); openProofModal('${escapeJs(o.id)}')">Screenshot</button>`
                            : '<span style="font-size:11px;color:var(--fg-subtle);">No screenshot</span>'
                    }
                    <a href="${targetUrl}" target="_blank" rel="noopener" class="btn btn-primary" onclick="event.stopPropagation()">Open</a>
                </div>
            </div>`;
        };

        const waves = filtered.filter((o) => getOfferTier(o) === "wave");
        const discounts = filtered.filter((o) => getOfferTier(o) === "discount");
        const badges = filtered.filter((o) => getOfferTier(o) === "badge");

        let html = "";
        if (waves.length) {
            html += `<div class="table-group-header">Exam Offers (${waves.length})</div>` + waves.map(renderRow).join("");
        }
        if (discounts.length) {
            html += `<div class="table-group-header">Discounts and Student-Only Offers (${discounts.length})</div>` + discounts.map(renderRow).join("");
        }
        if (badges.length) {
            html += `<div class="table-group-header">Courses and Badges (${badges.length})</div>` + badges.map(renderRow).join("");
        }
        tbody.innerHTML = html;
    }

    let selectedInspectorId = null;

    window.selectOfferForInspector = function selectOfferForInspector(offerId) {
        const offer = offersData.find((o) => o.id === offerId);
        if (!offer) return;
        selectedInspectorId = offer.id;

        document.querySelectorAll(".primer-card.is-selected, .table-row.is-selected").forEach((el) => {
            el.classList.remove("is-selected");
        });
        document.querySelectorAll(`[data-offer-id="${CSS.escape(offer.id)}"]`).forEach((el) => {
            el.classList.add("is-selected");
        });

        const titleEl = document.getElementById("inspTitle");
        const badgeEl = document.getElementById("inspBadge");
        const alertEl = document.getElementById("inspAlert");
        const quoteEl = document.getElementById("inspQuote");
        const quoteMetaEl = document.getElementById("inspQuoteMeta");
        const balanceEl = document.getElementById("inspBalance");
        const eligEl = document.getElementById("inspEligibility");
        const catEl = document.getElementById("inspCatalog");
        const capEl = document.getElementById("inspCapturedAt");
        const imgEl = document.getElementById("inspImage");
        const fbEl = document.getElementById("inspFallback");
        const directLink = document.getElementById("inspDirectLink");
        const sourceLink = document.getElementById("inspSourceLink");

        if (titleEl) titleEl.textContent = offer.certification_name || offer.title || "Offer";
        if (badgeEl) {
            badgeEl.textContent = statusLabel(offer.status);
            badgeEl.className = offer.status === "Active" ? "badge badge-active" : "badge badge-warn";
        }

        const ec = offer.evidence_check || {};
        if (alertEl) {
            if (offer.status === "Active") {
                if (ec.result === "found") {
                    alertEl.textContent = `Sentence found on vendor page (${String(ec.checked_at || "").slice(0, 10)})`;
                } else if (ec.result === "not_found") {
                    alertEl.textContent = `Sentence not found on last check (${String(ec.checked_at || "").slice(0, 10)})`;
                } else {
                    alertEl.textContent = "Not yet re-checked automatically";
                }
            } else {
                alertEl.textContent = `${statusLabel(offer.status)}: ${offer.inspection_notes || "Excluded from Active listing."}`;
            }
        }

        const pol = getPolicy(offer) || {};
        if (quoteEl) {
            quoteEl.textContent = pol.evidence_quote ? `"${pol.evidence_quote}"` : "No verbatim vendor sentence recorded.";
        }
        if (quoteMetaEl) {
            quoteMetaEl.textContent = pol.reviewed_on
                ? readerLine(pol)
                : "Pending manual review";
        }
        if (balanceEl) balanceEl.textContent = offer.copay_terms || "See vendor page";
        if (eligEl) eligEl.textContent = offer.eligibility || "See vendor terms";

        const cc = offer.catalog_check || {};
        if (catEl) {
            if (cc.status === "listed_active") {
                catEl.textContent = `Listed active in ${cc.catalog_source || "public vendor catalog"}`;
            } else if (cc.status === "retired_in_catalog") {
                catEl.textContent = `Marked retired in ${cc.catalog_source || "public vendor catalog"}`;
            } else {
                catEl.textContent = "Not matched to a public catalog API";
            }
        }

        const shotPath = (offer.visual_proof && offer.visual_proof.screenshot_path) || offer.screenshot_path || "";
        const capAt = (offer.visual_proof && offer.visual_proof.captured_at) || "";
        if (capEl) capEl.textContent = capAt ? String(capAt).slice(0, 10) : "";
        if (imgEl && fbEl) {
            if (shotPath) {
                imgEl.src = shotPath.replace(/^docs\//, "");
                imgEl.classList.remove("hidden");
                fbEl.classList.add("hidden");
            } else {
                imgEl.src = "";
                imgEl.classList.add("hidden");
                fbEl.classList.remove("hidden");
            }
        }

        const targetUrl = sanitizeUrl(offer.direct_verified_url || offer.verified_vendor_url || offer.url);
        if (directLink) directLink.href = targetUrl;
        if (sourceLink) sourceLink.href = sanitizeUrl(pol.evidence_url || pol.source_url || targetUrl);
    };

    window.openSelectedProofModal = function openSelectedProofModal() {
        if (selectedInspectorId) openProofModal(selectedInspectorId);
    };

    function renderCards() {
        const filtered = getFilteredOffers();
        const countEl = document.getElementById("resultsCount");
        if (countEl) countEl.textContent = `Showing ${filtered.length} of ${offersData.length} offers`;
        if (currentLayout === "list") renderTableView(filtered);
        else renderGridView(filtered);
        if (filtered.length > 0) {
            const keep = filtered.some((o) => o.id === selectedInspectorId);
            selectOfferForInspector(keep ? selectedInspectorId : filtered[0].id);
        }
    }
    window.renderCards = renderCards;

    window.setViewMode = function setViewMode(mode) {
        currentLayout = mode === "list" ? "list" : "grid";
        const gridEl = document.getElementById("offersGrid");
        const tableEl = document.getElementById("offersTableContainer");
        const btnGrid = document.getElementById("viewBtnGrid");
        const btnList = document.getElementById("viewBtnList");
        if (gridEl) gridEl.classList.toggle("hidden", currentLayout !== "grid");
        if (tableEl) tableEl.classList.toggle("hidden", currentLayout !== "list");
        if (btnGrid) btnGrid.classList.toggle("active", currentLayout === "grid");
        if (btnList) btnList.classList.toggle("active", currentLayout === "list");
        renderCards();
    };

    window.setTierFilter = function setTierFilter(tier) {
        currentTier = tier || "all";
        ["All", "Wave", "Discount", "Badge"].forEach((name) => {
            const el = document.getElementById("tierPill" + name);
            if (!el) return;
            const key = name.toLowerCase();
            el.classList.toggle("active", currentTier === key || (name === "Badge" && currentTier === "skill_badge_lab"));
        });
        renderCards();
    };

    window.filterCategory = function filterCategory(cat, btn) {
        currentCategory = cat || "All";
        document.querySelectorAll("#catFilterBar .cat-pill").forEach((el) => el.classList.remove("active"));
        if (btn) btn.classList.add("active");
        renderCards();
    };

    window.resetFilters = function resetFilters() {
        currentTier = "all";
        currentCategory = "All";
        currentSearch = "";
        const searchEl = document.getElementById("searchInput");
        if (searchEl) searchEl.value = "";
        const statusEl = document.getElementById("statusFilter");
        if (statusEl) statusEl.value = "active";
        window.setTierFilter("all");
        const firstCat = document.querySelector("#catFilterBar .cat-pill");
        window.filterCategory("All", firstCat);
    };

    window.switchTab = function switchTab(tab) {
        currentTab = tab;
        const map = {
            vouchers: ["vouchersSection", "tabBtnVouchers"],
            freebies: ["freebiesSection", "tabBtnFreebies"],
            news: ["newsSection", "tabBtnNews"],
            redemption: ["redemptionSection", "tabBtnRedemption"],
        };
        Object.entries(map).forEach(([key, [secId, btnId]]) => {
            const sec = document.getElementById(secId);
            const btn = document.getElementById(btnId);
            if (sec) sec.classList.toggle("hidden", key !== tab);
            if (btn) btn.classList.toggle("active", key === tab);
        });
        if (tab === "news") renderNews();
        if (tab === "redemption") renderRedemptionMatrix();
    };

    window.openRedemptionFor = function openRedemptionFor(offerId) {
        window.switchTab("redemption");
        setTimeout(() => {
            const el = document.getElementById("guide-" + offerId);
            if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 50);
    };

    function renderRedemptionMatrix() {
        const grid = document.getElementById("redemptionStepsGrid");
        if (!grid) return;
        const activeList = offersData.filter((o) => o.status === "Active");
        grid.innerHTML = activeList
            .map((o) => {
                const rg = o.redemption_guide || {};
                const steps = Array.isArray(rg.instructions) ? rg.instructions : [o.claim_steps || "Follow instructions on vendor page."];
                return `
                <article class="panel-card" id="guide-${escapeHtml(o.id)}">
                    <div class="card-top">
                        <strong>${escapeHtml(o.platform)} — ${escapeHtml(o.certification_name || o.title)}</strong>
                        ${renderStatusBadge(o.status)}
                    </div>
                    <p style="font-size:12px;color:var(--fg-muted);margin:6px 0;">Expected cost: ${escapeHtml(o.cart_balance_verified || "See vendor terms")}</p>
                    <ol style="margin:8px 0 0;padding-left:18px;font-size:13px;color:var(--fg-default);">
                        ${steps.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}
                    </ol>
                </article>`;
            })
            .join("");
    }
    window.renderRedemptionMatrix = renderRedemptionMatrix;

    function renderNews() {
        const container = document.getElementById("newsFeed");
        const countEl = document.getElementById("newsCountDisplay");
        if (!container) return;
        const q = currentNewsSearch.trim().toLowerCase();
        const items = newsData.filter((n) => {
            if (currentNewsCategory !== "All" && n.category !== currentNewsCategory) return false;
            if (q && !(String(n.title || "") + " " + String(n.company || "") + " " + String(n.summary || "")).toLowerCase().includes(q)) {
                return false;
            }
            return true;
        });
        if (countEl) countEl.textContent = `${items.length} dispatches`;
        container.innerHTML = items
            .map(
                (n) => `
            <article class="panel-card">
                <div class="card-top">
                    <span class="badge">${escapeHtml(n.company || n.source)}</span>
                    <span class="tabular-nums" style="font-size:11px;color:var(--fg-muted);">${escapeHtml(n.published_date)}</span>
                </div>
                <h3 class="card-title"><a href="${sanitizeUrl(n.url)}" target="_blank" rel="noopener">${escapeHtml(n.title)}</a></h3>
                <p class="card-elig">${escapeHtml(n.summary || "")}</p>
            </article>`
            )
            .join("");
    }
    window.renderNews = renderNews;

    window.filterNewsCategory = function filterNewsCategory(cat, btn) {
        currentNewsCategory = cat || "All";
        document.querySelectorAll("#newsFilterBar .pill-btn").forEach((el) => el.classList.remove("active"));
        if (btn) btn.classList.add("active");
        renderNews();
    };

    window.openProofModal = function openProofModal(offerId) {
        const offer = offersData.find((o) => o.id === offerId);
        if (!offer) return;
        previousActiveElement = document.activeElement;

        const modal = document.getElementById("proofModal");
        const titleEl = document.getElementById("proofModalTitle");
        const tierEl = document.getElementById("proofModalTier");
        const eligEl = document.getElementById("proofModalEligibility");
        const capturedEl = document.getElementById("proofModalCapturedAt");
        const alertEl = document.getElementById("proofModalAlert");
        const badgeEl = document.getElementById("proofModalBadge");
        const termsEl = document.getElementById("proofModalTerms");
        const portalLink = document.getElementById("proofModalPortal");
        const directLink = document.getElementById("proofModalDirectLink");
        const fullResLink = document.getElementById("proofModalFullResLink");
        const img = document.getElementById("proofModalImage");
        const fallback = document.getElementById("proofModalFallback");
        const fallbackPath = document.getElementById("proofModalFallbackPath");
        const policyCard = document.getElementById("proofModalPolicyCard");
        const policyTypeEl = document.getElementById("proofModalPolicyType");
        const sourceNameEl = document.getElementById("proofModalSourceName");
        const sourceLink = document.getElementById("proofModalSource");
        const policyNotesEl = document.getElementById("proofModalPolicyNotes");
        const quoteEl = document.getElementById("proofModalEvidenceQuote");
        const quoteMetaEl = document.getElementById("proofModalEvidenceMeta");

        if (titleEl) titleEl.textContent = `${offer.platform} — ${offer.title}`;
        if (tierEl) tierEl.textContent = tierLabel(offer);
        if (eligEl) eligEl.textContent = offer.eligibility || "See vendor page";

        if (capturedEl) {
            if (!offer.has_proof) capturedEl.textContent = "No screenshot captured";
            else if (offer.visual_proof && offer.visual_proof.captured_at) {
                capturedEl.textContent = String(offer.visual_proof.captured_at).replace("T", " ").slice(0, 19) + " UTC";
            } else capturedEl.textContent = offer.verification_date || "Captured";
        }

        if (alertEl) {
            if (offer.status === "Active") {
                alertEl.className = "modal-alert";
                const ec = offer.evidence_check || {};
                let checkText = "Not yet re-checked automatically";
                if (ec.result === "found") {
                    checkText = `Sentence found on vendor page (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
                } else if (ec.result === "not_found") {
                    checkText = `Sentence not found on last check (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
                } else if (ec.result) {
                    checkText = `Automated check result: ${escapeHtml(String(ec.result))}`;
                }
                alertEl.textContent = checkText;
            } else {
                alertEl.className = "modal-alert badge-warn";
                alertEl.textContent = `${statusLabel(offer.status)}: ${offer.inspection_notes || "Not shown as Active."}`;
            }
        }
        if (badgeEl) badgeEl.textContent = statusLabel(offer.status);
        if (termsEl) termsEl.textContent = offer.cart_balance_verified || "Not shown: this offer is not confirmed as open";

        const pol = getPolicy(offer);
        if (pol && policyCard) {
            policyCard.classList.remove("hidden");
            if (policyTypeEl) {
                const pt = String(pol.policy_type || "policy").replace(/_/g, " ").toLowerCase();
                policyTypeEl.textContent = pt;
            }
            if (sourceNameEl) sourceNameEl.textContent = pol.source_name || pol.truth_source_name || offer.platform;
            if (sourceLink) sourceLink.href = sanitizeUrl(pol.source_url || pol.truth_source_url || offer.url);
            if (policyNotesEl) policyNotesEl.textContent = pol.verdict_notes || "";
            if (quoteEl) quoteEl.textContent = pol.evidence_quote ? `"${pol.evidence_quote}"` : "No verbatim sentence recorded.";
            if (quoteMetaEl) {
                const readLine = pol.reviewed_on
                    ? readerLine(pol)
                    : "Pending manual review";
                const ec = offer.evidence_check || {};
                let checkLine = "";
                if (ec.result === "found") {
                    checkLine = `Sentence found on vendor page (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
                } else if (ec.result === "not_found") {
                    checkLine = `Sentence not found on last check (${escapeHtml(String(ec.checked_at || "").slice(0, 10))})`;
                } else if (ec.result) {
                    checkLine = `Automated check result: ${escapeHtml(String(ec.result))}`;
                }
                quoteMetaEl.textContent = pol.reviewed_on ? `${readLine} · ${checkLine}` : `${readLine} · ${checkLine}`;
            }
        } else if (policyCard) {
            policyCard.classList.add("hidden");
        }

        const targetLaunchUrl = sanitizeUrl(offer.direct_verified_url || offer.verified_vendor_url || offer.url);
        if (portalLink) portalLink.href = targetLaunchUrl;
        if (directLink) directLink.href = targetLaunchUrl;

        const shotPath = offer.screenshot_path
            ? offer.screenshot_path.startsWith("docs/")
                ? "./" + offer.screenshot_path.slice(5)
                : "./" + offer.screenshot_path
            : "./screenshots/" + offer.id + ".png";

        if (fullResLink) {
            fullResLink.href = offer.has_proof ? shotPath : "#";
            fullResLink.classList.toggle("hidden", !offer.has_proof);
        }

        if (fallback) fallback.classList.add("hidden");
        if (!offer.has_proof) {
            if (img) {
                img.onerror = null;
                img.removeAttribute("src");
                img.classList.add("hidden");
            }
            if (fallback) {
                fallback.classList.remove("hidden");
                const msg = fallback.querySelector("span");
                if (msg) msg.textContent = "No screenshot has been captured for this offer.";
            }
        } else if (img) {
            img.classList.remove("hidden");
            img.src = shotPath;
            img.onerror = function () {
                img.classList.add("hidden");
                if (fallback) fallback.classList.remove("hidden");
                if (fallbackPath) fallbackPath.textContent = "docs/screenshots/" + offer.id + ".png";
            };
        }

        if (modal) {
            modal.classList.remove("hidden");
            document.body.style.overflow = "hidden";
            const closeBtn = document.getElementById("closeProofModalBtn");
            if (closeBtn) closeBtn.focus();
        }
    };

    function closeProofModal() {
        const modal = document.getElementById("proofModal");
        if (modal && !modal.classList.contains("hidden")) {
            modal.classList.add("hidden");
            document.body.style.overflow = "";
            if (previousActiveElement && typeof previousActiveElement.focus === "function") {
                previousActiveElement.focus();
            }
        }
    }
    window.closeProofModal = closeProofModal;

    document.addEventListener("DOMContentLoaded", () => {
        const savedTheme = document.documentElement.getAttribute("data-theme") || "github-dark";
        applyTheme(savedTheme);

        const searchEl = document.getElementById("searchInput");
        if (searchEl) {
            searchEl.addEventListener("input", (e) => {
                currentSearch = e.target.value || "";
                renderCards();
            });
        }
        const newsSearchEl = document.getElementById("newsSearchInput");
        if (newsSearchEl) {
            newsSearchEl.addEventListener("input", (e) => {
                currentNewsSearch = e.target.value || "";
                renderNews();
            });
        }

        const modal = document.getElementById("proofModal");
        if (modal) {
            modal.addEventListener("click", (e) => {
                if (e.target === modal) closeProofModal();
            });
        }

        renderCards();

        try {
            const params = new URLSearchParams(window.location.search);
            const tabParam = params.get("tab");
            if (tabParam === "freebies" || tabParam === "news" || tabParam === "redemption" || tabParam === "vouchers") {
                window.switchTab(tabParam);
            }
            const viewParam = params.get("view");
            if (viewParam === "list" || viewParam === "grid") {
                window.setViewMode(viewParam);
            }
        } catch (_err) {}
    });

    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            closeProofModal();
            return;
        }
        const tag = (e.target && e.target.tagName) || "";
        if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;
        if (e.key === "1") window.switchTab("vouchers");
        else if (e.key === "2") window.switchTab("news");
        else if (e.key === "3") window.switchTab("redemption");
        else if (e.key === "4") window.switchTab("freebies");
        else if (e.key === "t" || e.key === "T") window.toggleTheme();
        else if (e.key === "v" || e.key === "V") {
            window.setViewMode(currentLayout === "list" ? "grid" : "list");
        }
    });
})();
