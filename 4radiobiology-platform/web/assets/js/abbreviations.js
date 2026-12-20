// Abbreviation dictionary + inline hover tooltips.
// Any abbreviation that appears as text inside the result tables (or the filter
// labels) is wrapped in an <abbr> and shows its definition on hover/focus.
// To add or edit an abbreviation, just change the ABBREVIATIONS map below.
(function () {
    "use strict";

    const ABBREVIATIONS = {
        "APPA": "Anterior-Posterior and Posterior-Anterior",
        "AVM": "Arteriovenous Malformation",
        "Ca": "Carcinoma",
        "CH": "Chemotherapy",
        "CT": "Computed Tomography",
        "CTCAE": "Common Terminology Criteria for Adverse Events",
        "CTV": "Clinical Target Volume",
        "Dmean": "Mean Dose",
        "Dose/Fr": "Dose per Fraction",
        "DVH": "Dose-Volume Histogram",
        "EORTC": "European Organisation for Research and Treatment of Cancer",
        "FU": "Follow-Up",
        "GTV": "Gross Tumour Volume",
        "H&N": "Head and Neck",
        "IMC": "Internal Mammary Chain",
        "Lat": "Lateral",
        "LN": "Lymph Nodes",
        "LKB": "Lyman-Kutcher-Burman",
        "MAC": "Macroscopic",
        "MIC": "Microscopic",
        "Nb_Fr/Day": "Number of fractions per day",
        "NSF": "Nasopharynx",
        "OTT": "Overall Treatment Time",
        "PTV": "Planning Target Volume",
        "RT": "Radiation Therapy",
        "RTOG": "Radiation Therapy Oncology Group",
        "SCV": "Supraclavicular",
        "SS": "Step and Shoot",
        "Tg": "Tangential",
        "TT": "Treatment Time",
        "Wk": "Week"
    };

    function escapeRegExp(s) {
        return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    // Longest first so "CTCAE"/"CTV" win over "CT" at the same position.
    const keys = Object.keys(ABBREVIATIONS).sort((a, b) => b.length - a.length);
    // Word boundaries that ignore punctuation: an abbreviation only matches when
    // it is not glued to a letter/digit, so "CT" matches "CT scan" but not the
    // "ct" inside "reaction", while "Dose/Fr" and "H&N" still match.
    const patternSource =
        "(?<![A-Za-z0-9])(?:" + keys.map(escapeRegExp).join("|") + ")(?![A-Za-z0-9])";

    const SKIP_TAGS = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, INPUT: 1, OPTION: 1, ABBR: 1 };

    function annotateTextNode(node) {
        const text = node.nodeValue;
        const re = new RegExp(patternSource, "g");
        let match;
        let lastIndex = 0;
        let frag = null;

        while ((match = re.exec(text)) !== null) {
            if (!frag) frag = document.createDocumentFragment();
            const term = match[0];
            if (match.index > lastIndex) {
                frag.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
            }
            const abbr = document.createElement("abbr");
            abbr.className = "abbr-term";
            abbr.textContent = term;
            abbr.setAttribute("data-tip", ABBREVIATIONS[term]);
            abbr.setAttribute("aria-label", term + ": " + ABBREVIATIONS[term]);
            abbr.setAttribute("tabindex", "0");
            frag.appendChild(abbr);
            lastIndex = match.index + term.length;
        }

        if (frag) {
            if (lastIndex < text.length) {
                frag.appendChild(document.createTextNode(text.slice(lastIndex)));
            }
            node.parentNode.replaceChild(frag, node);
        }
    }

    function annotate(root) {
        if (!root) return;
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
            acceptNode(node) {
                if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
                const parent = node.parentNode;
                if (!parent || SKIP_TAGS[parent.nodeName]) return NodeFilter.FILTER_REJECT;
                if (parent.classList && parent.classList.contains("abbr-term")) {
                    return NodeFilter.FILTER_REJECT;
                }
                return NodeFilter.FILTER_ACCEPT;
            }
        });
        const nodes = [];
        let n;
        while ((n = walker.nextNode())) nodes.push(n);
        nodes.forEach(annotateTextNode);
    }

    // ---- single floating tooltip (fixed, so table overflow never clips it) ----
    let tip;

    function ensureTip() {
        if (tip) return tip;
        tip = document.createElement("div");
        tip.id = "abbr-tooltip";
        tip.setAttribute("role", "tooltip");
        document.body.appendChild(tip);
        return tip;
    }

    function showTip(target) {
        const text = target.getAttribute("data-tip");
        if (!text) return;
        const el = ensureTip();
        el.textContent = text;
        el.classList.add("visible");

        const r = target.getBoundingClientRect();
        const tr = el.getBoundingClientRect();
        let left = r.left + r.width / 2 - tr.width / 2;
        left = Math.max(8, Math.min(left, window.innerWidth - tr.width - 8));
        let top = r.top - tr.height - 8;
        if (top < 8) top = r.bottom + 8; // flip below when there is no room above
        el.style.left = left + "px";
        el.style.top = top + "px";
    }

    function hideTip() {
        if (tip) tip.classList.remove("visible");
    }

    function closestAbbr(node) {
        return node && node.closest ? node.closest(".abbr-term") : null;
    }

    function bindTooltip() {
        document.addEventListener("mouseover", function (e) {
            const t = closestAbbr(e.target);
            if (t) showTip(t);
        });
        document.addEventListener("mouseout", function (e) {
            if (closestAbbr(e.target)) hideTip();
        });
        document.addEventListener("focusin", function (e) {
            const t = closestAbbr(e.target);
            if (t) showTip(t);
        });
        document.addEventListener("focusout", hideTip);
        window.addEventListener("scroll", hideTip, true);
        window.addEventListener("resize", hideTip);
    }

    // ---- keep annotations in sync with the dynamically rendered tables --------
    function watch(root) {
        if (!root) return;
        let pending = false;
        const observer = new MutationObserver(function () {
            if (pending) return;
            pending = true;
            requestAnimationFrame(function () {
                pending = false;
                observer.disconnect();
                annotate(root);
                observer.observe(root, { childList: true, subtree: true });
            });
        });
        annotate(root);
        observer.observe(root, { childList: true, subtree: true });
    }

    function init() {
        bindTooltip();
        // static content rendered once by PHP (filter labels, etc.)
        annotate(document.querySelector(".filterbar"));
        // dynamic result areas rebuilt by filter_results.js
        watch(document.querySelector(".table-container"));
        watch(document.getElementById("tabs-container"));
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
