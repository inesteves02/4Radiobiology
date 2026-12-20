document.addEventListener('DOMContentLoaded', function () {
    let plotChart = null ; 
    const isDisabledEndpoint = endpoint => typeof endpoint === "string"
        && endpoint.toUpperCase().includes("AVM");

    // AVM endpoints remain in the database, but are temporarily excluded from
    // the comparison page and from the client-side facet dataset.
    document.querySelectorAll(".filter-nameendpoint").forEach(input => {
        if (isDisabledEndpoint(input.value)) {
            input.checked = false;
            input.disabled = true;
            const option = input.closest(".endpoint-item");
            if (option) option.style.display = "none";
        }
    });

    // let currentModelName, currentStructureName;
    // let currentparameter1ConfInterval95max, currentparameter2ConfInterval95max, currentparameter3ConfInterval95max, currentparameter4ConfInterval95max, currentparameter5ConfInterval95max; 
    // let selectedIC95Key = null;
    // const modelsIC95 = {};
    // let compteur = 0 ; 


    // Every radio/checkbox on the page re-runs the query when it changes (see below) - except
    // the controls inside .plot-controls, which only change how the results already on screen
    // are drawn. Without this the plot's "Show confidence intervals" toggle would re-filter and
    // re-render everything, wiping the chart instead of just hiding the bands.
    const filters = [...document.querySelectorAll("input[type=radio],input[type=checkbox]")]
        .filter(input => !input.closest(".plot-controls"));
    const changeViewBtn = document.getElementById("changeViewBtn");
    let currentView = 'classic'; 

    document.querySelectorAll(".filter-typemodel, .filter-nameorgan, .filter-nametumor, .filter-severity, .filter-nameendpoint, .filter-modality, .filter-nameauthor").forEach(cb => {
        cb.addEventListener("change", () => {
            const hint = document.getElementById("hint-box"); 
            console.log("hint is", hint);
            if (hint){
                console.log("hint exists");
                hint.style.display= "none"; 
            }
        });
    }); 

    let lastData = [];

    // every distinct raw severity string present in the data (used to expand the fixed
    // grade buttons back into the actual e.severity values the server filters on)
    const visibleFacetRecords = (typeof facetRecords !== "undefined")
        ? facetRecords.filter(record => !isDisabledEndpoint(record.endpoint))
        : [];
    const allSeverities = visibleFacetRecords.length
        ? [...new Set(visibleFacetRecords.map(r => r.severity).filter(s => s != null))]
        : [];

    // map a raw severity string to the fixed grade buckets shown in the filter.
    //   "1 2 3"                       -> ["1","2","3"]
    //   "2"                           -> ["2"]
    //   "≥ 2 point increase ..."      -> ["2","3","4"]       (>= N means N..4, see below)
    //   "NR", "Increased density ≥ 0.361 gcm-3" -> ["Others"] (no plain 1-5 grade token)
    function gradesForSeverity(raw) {
        if (raw == null) return [];
        const s = String(raw).trim();
        if (s === "") return [];

        // "≥ N" / ">= N" with an integer 1-5 : that grade and everything above it, but
        // capped at 4 - grade 5 (death) is only ever claimed by an endpoint that states
        // it explicitly ("≥ 5" or a plain "5"), never by an open-ended "≥ 2".
        const geMatch = s.match(/(?:≥|>=)\s*([1-5])(?!\d)/);
        if (geMatch) {
            const from = parseInt(geMatch[1], 10);
            const to = from >= 5 ? 5 : 4;
            const grades = [];
            for (let g = from; g <= to; g++) grades.push(String(g));
            return grades;
        }

        // otherwise a grade is a standalone token that is exactly a single digit 1-5
        // (so "gcm-3" or "0.361" do NOT count as a grade)
        const grades = s.split(/[\s,]+/).filter(p => /^[1-5]$/.test(p));
        if (grades.length) return [...new Set(grades)];

        // nothing numeric -> "Others"
        return ["Others"];
    }

    // turn a raw DB severity string into a compact grade label for display.
    //   "1 2 3"                  -> "G≤3"    (a run 1..N shows as "up to N")
    //   "2 3"                    -> "G2–3"   (a run that does not start at 1)
    //   "2"                      -> "G2"
    //   "1 3"                    -> "G1, G3" (non-contiguous grades)
    //   "≥ 2 point increase ..." -> "G≥2"
    //   "NR", "Increased density ≥ 0.361 gcm-3" -> the raw string (no plain grade)
    function formatGrade(raw) {
        if (raw == null) return "";
        const s = String(raw).trim();
        if (s === "" || s.toLowerCase() === "null") return "";

        // "≥ N" / ">= N" with an integer 1-5 : grade N and above
        const geMatch = s.match(/(?:≥|>=)\s*([1-5])(?!\d)/);
        if (geMatch) return "G≥" + geMatch[1];

        // standalone single-digit 1-5 tokens are the grades
        const grades = [...new Set(s.split(/[\s,]+/).filter(p => /^[1-5]$/.test(p)))]
            .map(Number)
            .sort((a, b) => a - b);

        if (grades.length === 0) return s;              // no numeric grade -> show as-is
        if (grades.length === 1) return "G" + grades[0];

        const min = grades[0], max = grades[grades.length - 1];
        const contiguous = grades.every((g, i) => g === min + i);
        if (contiguous) {
            return min === 1 ? "G≤" + max : "G" + min + "–" + max;
        }
        // non-contiguous -> list each grade
        return grades.map(g => "G" + g).join(", ");
    }

    // show DB parameter names in mathematical notation (g -> γ, D50 -> D₅₀, italic variables)
    function prettyParamName(name) {
        if (typeof name !== "string") return name;
        const mathNames = { "g": "γ", "D50": "D₅₀", "m": "𝑚", "n": "𝑛", "k": "𝑘", "s": "𝑠" };
        return mathNames[name.trim()] || name;
    }

    // raw DB parameter-name -> value map for a data row (e.g. {D50: 52.3, s: 1, g: 1.28}).
    // Used by the plot to look up D50 and γ (g) by NAME instead of by column position,
    // which is what actually determines the curve for each model.
    function rawParamMap(row) {
        const m = {};
        for (let i = 1; i <= 5; i++) {
            const name = row[`parameter${i}Name`];
            if (name && String(name).toLowerCase() !== "null") {
                m[String(name).trim()] = row[`parameter${i}Value`];
            }
        }
        return m;
    }

    // raw DB parameter-name -> confidence-interval map for a data row, e.g.
    // {D50: {95: {min: 48.1, max: 56.4}, 68: null}, g: {95: null, 68: {min: 1.1, max: 1.4}}}.
    // Same NAME keys as rawParamMap, so the plot can pair each fitted value with its interval
    // without caring about column order. A parameter with no usable interval is left out, and
    // a level with only one end filled in is dropped (a half interval cannot bound a curve).
    function rawParamCIMap(row) {
        const interval = (min, max) => {
            const lo = (min === null || min === undefined || min === "") ? NaN : Number(min);
            const hi = (max === null || max === undefined || max === "") ? NaN : Number(max);
            if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
            return { min: Math.min(lo, hi), max: Math.max(lo, hi) };
        };

        const m = {};
        for (let i = 1; i <= 5; i++) {
            const name = row[`parameter${i}Name`];
            if (!name || String(name).toLowerCase() === "null") continue;
            const ci95 = interval(row[`parameter${i}ConfInterval95min`], row[`parameter${i}ConfInterval95max`]);
            const ci68 = interval(row[`parameter${i}ConfInterval68min`], row[`parameter${i}ConfInterval68max`]);
            if (ci95 || ci68) m[String(name).trim()] = { 95: ci95, 68: ci68 };
        }
        return m;
    }


    // description of every filter group : how to read its checked inputs and how to label a chip
    const filterGroups = [
        { selector: "input[name=option]:checked", label: "Type" },
        { selector: ".filter-typemodel:checked",  label: "Model" },
        { selector: ".filter-nametumor:checked",  label: "Group" },
        { selector: ".filter-nameorgan:checked",  label: "Organ/Structure" },
        { selector: ".filter-nameendpoint:checked", label: "Endpoint" },
        { selector: ".filter-severity:checked",   label: "Grade" },
        { selector: ".filter-modality:checked",   label: "Modality" },
        { selector: ".filter-nameauthor:checked", label: "Author" },
    ];

    // rebuild the bar with one chip per active filter (+ a cross to remove it)
    function renderActiveFilters() {
        const chipsContainer = document.getElementById("active-filters-chips");
        const clearAllBtn = document.getElementById("clear-all-filters");
        if (!chipsContainer) return;

        chipsContainer.innerHTML = "";
        let anyActive = false;

        // when every available option is checked (e.g. after "Select all filters"),
        // show a single summary chip instead of one chip per option
        const allCheckboxes = Array.from(document.querySelectorAll(
            ".filter-typemodel, .filter-nameorgan, .filter-nametumor, .filter-severity, .filter-nameendpoint, .filter-modality, .filter-nameauthor"
        ));
        const enabledCheckboxes = allCheckboxes.filter(input => !input.disabled);
        const allSelected = enabledCheckboxes.length > 0 && enabledCheckboxes.every(input => input.checked);

        // with everything selected, only the Type chip (radio) keeps its own chip
        const groupsToRender = allSelected ? filterGroups.filter(g => g.label === "Type") : filterGroups;

        groupsToRender.forEach(group => {
            document.querySelectorAll(group.selector).forEach(input => {
                anyActive = true;

                const chip = document.createElement("span");
                chip.className = "filter-chip";

                const text = document.createElement("span");
                text.className = "filter-chip-label";
                const shownValue = group.prefix ? group.prefix + input.value : input.value;
                text.textContent = `${group.label}=${shownValue}`;
                chip.appendChild(text);

                const removeBtn = document.createElement("button");
                removeBtn.type = "button";
                removeBtn.className = "filter-chip-remove";
                removeBtn.setAttribute("aria-label", `Remove filter ${group.label}=${input.value}`);
                removeBtn.innerHTML = "&times;";
                removeBtn.addEventListener("click", () => {
                    input.checked = false;
                    // let every listener bound to this input react (main filter + model->organ/tumor sync)
                    input.dispatchEvent(new Event("change", { bubbles: true }));
                });
                chip.appendChild(removeBtn);

                chipsContainer.appendChild(chip);
            });
        });

        if (allSelected) {
            anyActive = true;

            const chip = document.createElement("span");
            chip.className = "filter-chip";

            const text = document.createElement("span");
            text.className = "filter-chip-label";
            text.textContent = "All filters selected";
            chip.appendChild(text);

            const removeBtn = document.createElement("button");
            removeBtn.type = "button";
            removeBtn.className = "filter-chip-remove";
            removeBtn.setAttribute("aria-label", "Remove all filters");
            removeBtn.innerHTML = "&times;";
            removeBtn.addEventListener("click", () => {
                allCheckboxes.forEach(input => { input.checked = false; });
                applyFilters();
            });
            chip.appendChild(removeBtn);

            chipsContainer.appendChild(chip);
        }

        if (clearAllBtn) clearAllBtn.style.display = anyActive ? "" : "none";
    }

    function applyFilters() {
        const organType = document.querySelector("input[name=option]:checked")?.value || "";
        const modelType = Array.from(document.querySelectorAll(".filter-typemodel:checked")).map(e1 => e1.value);
        const organName = Array.from(document.querySelectorAll(".filter-nameorgan:checked")).map(e1 => e1.value);
        const tumorType = Array.from(document.querySelectorAll(".filter-nametumor:checked")).map(e1 => e1.value);
        // severity is chosen as fixed grade buckets (1-5 / Others); expand each to the raw
        // e.severity strings present in the data so the server keeps its e.severity IN (...) query
        const severityGrades = Array.from(document.querySelectorAll(".filter-severity:checked")).map(e1 => e1.value);
        const severity = allSeverities.filter(raw => gradesForSeverity(raw).some(g => severityGrades.includes(g)));
        const endpointName = Array.from(document.querySelectorAll(".filter-nameendpoint:checked")).map(e1 => e1.value);
        const modality = Array.from(document.querySelectorAll(".filter-modality:checked")).map(e1 => e1.value);
        const authorName = Array.from(document.querySelectorAll(".filter-nameauthor:checked")).map(e1 => e1.value);

        renderActiveFilters();
        updateAvailableFilters();

        const hint = document.getElementById("hint-box");
        const hasAnyFilter = organType !== "" || modelType.length || organName.length || tumorType.length || severityGrades.length || endpointName.length || modality.length || authorName.length;

        document.getElementById("tabs-container").style.display = "none";

        // no filter active : go back to the initial empty state (hint shown, no rows)
        if (!hasAnyFilter) {
            lastData = [];
            selectedModelIds.clear(); // nothing filtered -> nothing selected
            const tbody = document.querySelector("#query tbody");
            const thead = document.querySelector("#query thead");
            if (tbody) tbody.innerHTML = "";
            if (thead) thead.innerHTML = "";
            if (hint) hint.style.display = "";
            return;
        }

        if (hint) hint.style.display = "none";

        fetch("includes/filter.php", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ organType, modelType, organName, tumorType, severity, endpointName, modality, authorName })
        })
            .then(res => res.json())
            .then(data => {
                console.log("data are", data);
                lastData = data.filter(row => !isDisabledEndpoint(row.endpointName));
                // keep the selection strictly limited to what the current filter shows:
                // drop any selected model that is no longer in the results
                const presentIds = new Set(lastData.map(r => String(r.idStudiedModel)));
                selectedModelIds.forEach(id => { if (!presentIds.has(id)) selectedModelIds.delete(id); });
                renderView(lastData);
            })
            .catch(error => console.error('Error in the fetch', error));
    }

    filters.forEach(input => {
        input.addEventListener('change', applyFilters);
    });

    const clearAllBtn = document.getElementById("clear-all-filters");
    if (clearAllBtn) {
        clearAllBtn.addEventListener("click", () => {
            document.querySelectorAll(".filter-typeorgan, .filter-typemodel, .filter-nameorgan, .filter-nametumor, .filter-severity, .filter-nameendpoint, .filter-modality, .filter-nameauthor")
                .forEach(input => { input.checked = false; });
            // applyFilters re-renders the chips and, via updateAvailableFilters,
            // re-enables every option that was hidden by the previous selection
            applyFilters();
        });
    }

    const selectAllBtn = document.getElementById("select-all-filters");
    if (selectAllBtn) {
        selectAllBtn.addEventListener("click", () => {
            // check every option still available given the current selection
            // (disabled ones are hidden by the bidirectional faceting)
            document.querySelectorAll(".filter-typemodel, .filter-nameorgan, .filter-nametumor, .filter-severity, .filter-nameendpoint, .filter-modality, .filter-nameauthor")
                .forEach(input => { if (!input.disabled) input.checked = true; });
            applyFilters();
        });
    }

    // ---- bidirectional (faceted) filtering ----------------------------------
    // Each filter only offers values that still have data given the OTHER active
    // filters. facetRecords (one row per studied model x tumor) is injected by
    // design3.php with the fields below.
    const facetConfig = [
        { key: "type",     inputClass: "filter-typeorgan", itemClass: "type-item" },
        { key: "model",    inputClass: "filter-typemodel", itemClass: "model-item" },
        { key: "grp",      inputClass: "filter-nametumor", itemClass: "tumor-item" },
        { key: "organ",    inputClass: "filter-nameorgan", itemClass: "organ-item" },
        { key: "endpoint", inputClass: "filter-nameendpoint", itemClass: "endpoint-item" },
        { key: "severity", inputClass: "filter-severity",  itemClass: "severity-item" },
        { key: "modality", inputClass: "filter-modality",  itemClass: "modality-item" },
        { key: "author",   inputClass: "filter-nameauthor", itemClass: "author-item" },
    ];

    function getCheckedValues(inputClass) {
        return Array.from(document.querySelectorAll(`.${inputClass}:checked`)).map(i => i.value);
    }

    // normalize a facet value before comparing. Stray whitespace in the data (e.g. an
    // author stored as "Gagliardi " with a trailing space, or a doubled inner space)
    // must not make a filter option's value differ from the same value in facetRecords,
    // otherwise the option silently disappears from the filter. Applied on BOTH sides of
    // every facet comparison so it is generic (works for any current or future facet),
    // not a per-column fix. See recordFacetValues / updateAvailableFilters below.
    function normFacet(v) {
        return v == null ? "" : String(v).replace(/\s+/g, " ").trim();
    }

    // values a record contributes to a facet. Most facets map 1:1 to a column, but
    // severity is bucketed into the fixed grades (1-5 / Others) via gradesForSeverity.
    // Every returned value is whitespace-normalized so matching is robust to dirty data.
    function recordFacetValues(rec, key) {
        if (key === "severity") {
            return rec.severity != null ? gradesForSeverity(rec.severity) : [];
        }
        // a stored modality can combine several values ("Photons Electrons"):
        // split it so the record matches each individual modality option
        if (key === "modality") {
            return rec.modality != null ? rec.modality.split(/[\s,]+/).filter(v => v !== "") : [];
        }
        return rec[key] != null ? [normFacet(rec[key])] : [];
    }

    function updateAvailableFilters() {
        if (typeof facetRecords === "undefined") return;

        // current selection for every facet (values normalized to match recordFacetValues)
        const selection = {};
        facetConfig.forEach(f => { selection[f.key] = getCheckedValues(f.inputClass).map(normFacet); });

        facetConfig.forEach(target => {
            // values of this facet present in at least one record that satisfies
            // every OTHER facet's selection (a facet ignores its own selection so
            // it stays multi-selectable)
            const availableValues = new Set();
            visibleFacetRecords.forEach(rec => {
                const matchesOthers = facetConfig.every(other => {
                    if (other.key === target.key) return true;
                    const sel = selection[other.key];
                    if (sel.length === 0) return true;
                    return recordFacetValues(rec, other.key).some(v => sel.includes(v));
                });
                if (matchesOthers) {
                    recordFacetValues(rec, target.key).forEach(v => availableValues.add(v));
                }
            });

            document.querySelectorAll(`.${target.inputClass}`).forEach(input => {
                // a checked option is always kept visible so it can still be removed
                const isAvailable = input.checked || availableValues.has(normFacet(input.value));
                const wrapper = input.closest(`.${target.itemClass}`) || input;
                input.disabled = !isAvailable;
                wrapper.style.display = isAvailable ? "" : "none";
            });
        });
    }

    // initialise availability on load (nothing selected yet -> everything shown)
    updateAvailableFilters();


    let currentRenderMode = 'classic'; // or 'comparative'

    // models the user has picked for comparison, kept across view switches
    // (Classic <-> Parameters Comparison) and re-renders. Keyed by idStudiedModel,
    // the one id both a classic row and a comparative column share.
    const selectedModelIds = new Set();

    function setModelSelected(id, isSelected) {
        if (id == null || id === "") return;
        if (isSelected) selectedModelIds.add(String(id));
        else selectedModelIds.delete(String(id));
    }

    const comparativeButton = document.getElementById("comparativeButton");

    comparativeButton.addEventListener("click", () => {
        if (currentRenderMode === 'classic') {
            onComparitiveButtonClick();
        } else if (currentRenderMode === 'comparative') {
            onComparitiveColumnButtonClick();
        }
    });

    // export the parameters of the currently selected models to a CSV (opens in Excel).
    // Works from either view since the selection (selectedModelIds) is shared.
    const exportSelectedBtn = document.getElementById("exportSelectedBtn");
    if (exportSelectedBtn) {
        exportSelectedBtn.addEventListener("click", () => {
            const selected = lastData.filter(r => selectedModelIds.has(String(r.idStudiedModel)));
            if (selected.length === 0) {
                alert("Please select at least one model to export.");
                return;
            }

            // union of parameter columns across the selected models (they can expose
            // different parameters: D50, s, γ, m, n, k ...). Same labels as on screen.
            // For each parameter we export the full data: value, CI 68%, CI 95% and SD.
            const paramKeys = [];
            const seenKeys = new Set();
            const paramKeyOf = (name, unit) => {
                const pretty = prettyParamName(name);
                return (unit && String(unit).toLowerCase() !== "nounity") ? `${pretty} (${unit})` : String(pretty);
            };
            const val = v => (v === null || v === undefined) ? "" : v;
            const ci = (min, max) => (min == null || min === "") && (max == null || max === "")
                ? "" : `[${val(min)}, ${val(max)}]`;
            const rowParamData = row => {
                const m = {};
                for (let i = 1; i <= 5; i++) {
                    const name = row[`parameter${i}Name`];
                    if (name && String(name).toLowerCase() !== "null") {
                        const key = paramKeyOf(name, row[`parameter${i}Unit`]);
                        if (!seenKeys.has(key)) { seenKeys.add(key); paramKeys.push(key); }
                        m[key] = {
                            value: row[`parameter${i}Value`],
                            ci68: ci(row[`parameter${i}ConfInterval68min`], row[`parameter${i}ConfInterval68max`]),
                            ci95: ci(row[`parameter${i}ConfInterval95min`], row[`parameter${i}ConfInterval95max`]),
                            sd: row[`parameter${i}StandardDeviation`],
                        };
                    }
                }
                return m;
            };
            const rowsParamData = selected.map(rowParamData); // also builds paramKeys

            const header = ["Model", "Structure", "Endpoint", "Grade", "Author", "Year"];
            paramKeys.forEach(k => header.push(k, `${k} CI 68%`, `${k} CI 95%`, `${k} SD`));
            header.push("Method", "QUID", "AUC", "AIC");

            const dataRows = selected.map((row, idx) => {
                const pd = rowsParamData[idx];
                const cells = [
                    row.refModelName || "",
                    row.nameStructure || "",
                    row.endpointName || "",
                    formatGrade(row.endpointScore),
                    row.nameAuthor || "",
                    row.year != null ? row.year : "",
                ];
                paramKeys.forEach(k => {
                    const d = pd[k];
                    if (d) cells.push(val(d.value), d.ci68, d.ci95, val(d.sd));
                    else cells.push("", "", "", "");
                });
                cells.push(val(row.method), val(row.quid), val(row.auc), val(row.aic));
                return cells;
            });

            // BOM + quoted cells so Excel opens UTF-8 (accents) and commas/quotes are safe
            const csvCell = v => `"${(v == null ? "" : String(v)).replace(/"/g, '""')}"`;
            const csv = "﻿" + [header, ...dataRows].map(r => r.map(csvCell).join(",")).join("\r\n");

            const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "selected_models.csv";
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        });
    }

    changeViewBtn.addEventListener("click", function () {
        currentView = currentView === 'classic' ? 'comparative' : 'classic';
        changeViewBtn.textContent = currentView === 'classic' ? 'Switch To Parameters Comparison' : 'Switch To Classic View';
        renderView(lastData);
    });

    function renderView(data) {
        if (currentView === 'classic') {
            renderClassicTable(data);
        } else {
            renderComparativeTable(data);
        }
    }

    function renderClassicTable(data) {
        currentRenderMode = 'classic';
        const tbody = document.querySelector("#query tbody");
        const thead = document.querySelector("#query thead");

        thead.innerHTML = `<tr><th>Model</th><th> Endpoint - Grade </th><th>Parameters</th><th>Details</th> <th>Author</th></tr>`;
        tbody.innerHTML = "";

        data.forEach(row => {
            const tr = document.createElement("tr");
            console.log("DEBUG data are ", data);
            tr.dataset.idStudiedModel = row.idStudiedModel ; // stable id, shared with the comparative view
            tr.dataset.params = JSON.stringify(rawParamMap(row)); // name->value, for the plot
            tr.dataset.paramsCI = JSON.stringify(rawParamCIMap(row)); // name->CI, for the plot band
            tr.dataset.idEndpoint = row.idEndpoint ;
            tr.dataset.nameModel = row.refModelName ;
            tr.dataset.nameStructure = row.nameStructure ;
            tr.dataset.param1 = row.parameter1Value; 
            tr.dataset.param2 = row.parameter2Value; 
            tr.dataset.param3 = row.parameter3Value; 
            tr.dataset.param4 = row.parameter4Value; 
            tr.dataset.param5 = row.parameter5Value; 
            tr.dataset.sliceThicknessPlanning = row.sliceThickness1_Mm; 
            tr.dataset.sliceThicknessIGRT = row.sliceThickness2_Mm; 
            tr.dataset.nameAuthor = row.nameAuthor; 
            tr.dataset.title = row.title ; 
            tr.dataset.publication = row.publication ; 
            tr.dataset.year = row.year ;
            tr.dataset.othersInfo = row.othersInfo; 
            tr.dataset.doi = row.doi; 
            tr.dataset.url = row.url; 
            tr.dataset.veff = row.vEff;
            tr.dataset.method = row.method;
            tr.dataset.quid = row.quid;
            tr.dataset.endpointScore = row.endpointScore;

            // restore a selection made in the other view (or before a re-render)
            if (selectedModelIds.has(String(row.idStudiedModel))) tr.classList.add('selected');

            tr.addEventListener("click", function(){
                const on = tr.classList.toggle('selected');
                setModelSelected(tr.dataset.idStudiedModel, on);
            })

            const tdNameModel = document.createElement("td"); 
            const aLinkModel = document.createElement('a'); 
            aLinkModel.href = "models_available.php";
            aLinkModel.textContent = row.refModelName || ''; 
            tdNameModel.appendChild(aLinkModel); 
            tr.appendChild(tdNameModel); 


            const tdEndpoint = document.createElement("td");
            const alink = document.createElement("a");
            alink.href = "models_available.php";
            alink.textContent = (row.endpointName || '-') + (row.endpointScore ? ' - ' + formatGrade(row.endpointScore) : '');
            tdEndpoint.appendChild(alink);
            tr.appendChild(tdEndpoint);

            const tdParam = document.createElement("td");
            const ul = document.createElement("ul");
            ul.classList.add("param-group");

            for (let i = 1; i <= 5; i++) {
                const name = prettyParamName(row[`parameter${i}Name`]);
                const value = row[`parameter${i}Value`];
                const unit = row[`parameter${i}Unit`];
                const interval68 = [ row[`parameter${i}ConfInterval68min`], row[`parameter${i}ConfInterval68max`] ];
                const interval95 = [ row[`parameter${i}ConfInterval95min`], row[`parameter${i}ConfInterval95max`] ]; 

                if (name && name.toLowerCase() !== 'null') {
                    const li = document.createElement("li");
                    const strong = document.createElement("strong");
                    strong.textContent = name + ": ";
                    li.appendChild(strong);
                    li.appendChild(document.createTextNode(value !== null ? value : ''));

                    if (unit && unit.toLowerCase() !== 'nounity') {
                        const em = document.createElement("em");
                        em.textContent = ` (${unit})`;
                        li.appendChild(em);
                    }
                    
                    let text = [];

                    if (interval68[0] !== null || interval68[1] !== null) {
                        text.push(` CI 68% [${interval68[0]}, ${interval68[1]}]`);
                    }

                    if (interval95[0] !== null || interval95[1] !== null) {
                        text.push(` CI 95% [${interval95[0]}, ${interval95[1]}]`);
                    }
                    if (text.length > 0) {
                        const span = document.createElement("span");
                        span.style.marginLeft = "8px";
                        span.style.fontSize = "0.9em";
                        span.style.color = "#777";
                        span.textContent = `| ${text.join(" | ")}`;
                        li.appendChild(span);
                    }
                   
                    ul.appendChild(li);
                }
            }

            tdParam.appendChild(ul);
            tr.appendChild(tdParam);

            const tdMoreDetails = document.createElement('td');
            const a = document.createElement("a");
            a.href = `more_details.php?id=${row.idStudiedModel}`;
            a.target = "_blank";
            a.textContent = "More Details";
            tdMoreDetails.appendChild(a);
            tr.appendChild(tdMoreDetails);

            const tdAuthorRef = document.createElement('td');
            const aLinkAuthor = document.createElement('a');
            aLinkAuthor.href = row.url ; 
            aLinkAuthor.target = "_blank";
            aLinkAuthor.textContent = (row.nameAuthor || '-') + (row.year ? (" " + row.year ): '') ; 
            tdAuthorRef.appendChild(aLinkAuthor)
            tr.appendChild(tdAuthorRef); 

            tbody.appendChild(tr);

            //TODO à arranger : 
            // const tdNameOrgan = document.createElement('td'); 
            // tdNameOrgan.textContent = row.nameStructure; 
            // th2.appendChild(tdNameOrgan);

        });

    }

    function onComparitiveButtonClick(){

        //erase the old version of the tabs 
        document.getElementById("treatment").innerHTML = `
            <table class="tab-treatment" id="tab-treatment">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;                
            
            document.getElementById("followup").innerHTML = `
            <table class="tab-followup" id="tab-followup">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;       

            document.getElementById("prescription").innerHTML = `
            <table class="tab-prescription" id="tab-prescription">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;   

            document.getElementById("tumor").innerHTML = `
            <table class="tab-tumor" id="tab-tumor">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;   

            document.getElementById("technicalinfo").innerHTML = `
            <table class="tab-technicalinfo" id="tab-technicalinfo">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;       
            
            document.getElementById("dosedistribution").innerHTML = `
            <table class="tab-dosedistribution" id="tab-dosedistribution">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;         
            
            
            document.getElementById("patientgroup").innerHTML = `
            <table class="tab-patientgroup" id="tab-patientgroup">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            
            document.getElementById("imaging").innerHTML = `
            <table class="tab-imaging" id="tab-imaging">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            document.getElementById("references").innerHTML = `
            <table class="tab-references" id="tab-references">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            document.getElementById("quality").innerHTML = `
            <table class="tab-quality" id="tab-quality">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            //erase the old graph of the tabs 

            if(plotChart){
                plotChart.destroy();
                plotChart = null;
            }
            
        
            document.getElementById("imaging").innerHTML = `
            <table class="tab-imaging" id="tab-imaging">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;        


            const selectedRows = [...document.querySelectorAll('#query tbody tr.selected')]; 
            console.log("the selectedRows are", selectedRows); 

            if(selectedRows.length < 1 ) {
            alert("Please select at least 1 line to compare"); 
            return; 
            }

            selectedRows.forEach( (row, curveIndex) => {
                plotChart = null ; 

                const idEndpoint = row.dataset.idEndpoint ;
                fetch(`includes/getTreatmentDetails.php?idStudiedModel=${row.dataset.idStudiedModel}&idEndpoint=${idEndpoint}`)
                .then(res=>res.json())
                .then(details => { 
                    console.log("endpojnt is", row.dataset.endpointScore);
                    console.log("details are", details); 
                    displayTreatmentDetails(details, "treatment", row.dataset.nameModel, row.dataset.nameStructure);
                    displayFollowUpDetails(details, "followup",row.dataset.nameModel, row.dataset.nameStructure, row.dataset.endpointScore);
                    displayPrescriptionDetails(details, "prescription",row.dataset.nameModel, row.dataset.nameStructure);
                    displayImagingDetails(details, "imaging",row.dataset.nameModel, row.dataset.nameStructure, row.dataset.sliceThicknessPlanning, row.dataset.sliceThicknessIGRT);
                    displayTumorDetails(details, "tumor",row.dataset.nameModel,row.dataset.nameStructure);
                    displayTechInfo(details, "technicalinfo", row.dataset.nameModel, row.dataset.nameStructure);
                    displayDoseDistribution(details, "dosedistribution", row.dataset.nameModel, row.dataset.nameStructure);
                    displayPatientGroupDetails(details, "followup",row.dataset.nameModel, row.dataset.nameStructure);
                    displayReferences("references" ,row.dataset.nameModel, row.dataset.nameStructure, row.dataset.nameAuthor, row.dataset.title, row.dataset.publication, row.dataset.year, row.dataset.othersInfo, row.dataset.doi, row.dataset.url);
                    displayQualityMethod(details, "quality",row.dataset.nameModel, row.dataset.nameStructure, row.dataset.veff, row.dataset.method, row.dataset.quid)
                    displayPlotDetails(details, "plot",row.dataset.nameModel, row.dataset.nameStructure, row.dataset.params, row.dataset.nameAuthor, row.dataset.year, row.dataset.paramsCI, curveIndex);
                })
            })

            document.getElementById("tabs-container").style.display = "block"; 
            const tabs = document.querySelectorAll('.tab');
            const contents = document.querySelectorAll('.tab-content');

            tabs.forEach(tab => {
                tab.addEventListener('click', () => {
                tabs.forEach(t => t.classList.remove('active'));
                contents.forEach(c => c.classList.remove('active'));
        
                tab.classList.add('active');
                document.getElementById(tab.dataset.tab).classList.add('active');
            });
            });
    };

    function onComparitiveColumnButtonClick(){
        console.log("enter in onComparitiveColumnButtonClick")
        //erase the old version of the tabs 
        document.getElementById("treatment").innerHTML = `
            <table class="tab-treatment" id="tab-treatment">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;                
            
            document.getElementById("followup").innerHTML = `
            <table class="tab-followup" id="tab-followup">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;       

            document.getElementById("prescription").innerHTML = `
            <table class="tab-prescription" id="tab-prescription">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;   

            document.getElementById("tumor").innerHTML = `
            <table class="tab-tumor" id="tab-tumor">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;   

            document.getElementById("technicalinfo").innerHTML = `
            <table class="tab-technicalinfo" id="tab-technicalinfo">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;       
            
            document.getElementById("dosedistribution").innerHTML = `
            <table class="tab-dosedistribution" id="tab-dosedistribution">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;         
            
            
            document.getElementById("patientgroup").innerHTML = `
            <table class="tab-patientgroup" id="tab-patientgroup">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            
            document.getElementById("imaging").innerHTML = `
            <table class="tab-imaging" id="tab-imaging">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  


            document.getElementById("references").innerHTML = `
            <table class="tab-references" id="tab-references">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  


            document.getElementById("quality").innerHTML = `
            <table class="tab-quality" id="tab-quality">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;  

            //erase the old graph of the tabs 

            if(plotChart){
                plotChart.destroy();
                plotChart = null;
            }
            
            document.getElementById("imaging").innerHTML = `
            <table class="tab-imaging" id="tab-imaging">
                <thead></thead>
                <tbody></tbody>
            </table>
            `;        


            const selectedColumn = [...document.querySelectorAll('#query thead th.selected')];
            console.log("selectedColumn is",selectedColumn );
            const selectedData = selectedColumn.map(th =>
                ({
                    idEndpoint: th.dataset.idEndpoint,
                    idStudiedModel: th.dataset.idStudiedModel,
                    params: th.dataset.params,
                    paramsCI: th.dataset.paramsCI,
                    modelName: th.dataset.modelName,
                    nameStructure: th.dataset.nameStructure, 
                    param1:  th.dataset.param1, 
                    param2:  th.dataset.param2, 
                    param3:  th.dataset.param3, 
                    param4:  th.dataset.param4, 
                    param5:  th.dataset.param5, 
                    author : th.dataset.nameAuthor,
                    title : th.dataset.title,
                    publication : th.dataset.publication,
                    year: th.dataset.year,
                    othersInfo: th.dataset.othersInfo,
                    veff: th.dataset.veff, 
                    method: th.dataset.method, 
                    quid: th.dataset.quid,
                    endpointScore: th.dataset.endpointScore,
                    doi: th.dataset.doi, 
                    url: th.dataset.url,
                }));

            if(selectedData.length < 1 ) {
            alert("Please select at least 1 line to compare"); 
            return; 
            }

            selectedData.forEach( ( {idEndpoint, idStudiedModel, params, paramsCI, modelName, nameStructure, param1, param2, param3, param4, param5,
            author, title, publication, year, othersInfo, veff, method, quid, endpointScore, doi, url}, curveIndex ) => {
                plotChart = null ;

                fetch(`includes/getTreatmentDetails.php?idStudiedModel=${idStudiedModel}&idEndpoint=${idEndpoint}`)
                .then(res=>res.json())
                .then(details => { 
                    console.log("COLUMN details are", details); 
                    displayTreatmentDetails(details, "treatment", modelName, nameStructure);
                    displayFollowUpDetails(details, "followup", modelName, nameStructure, endpointScore);
                    displayPrescriptionDetails(details, "prescription",modelName, nameStructure);
                    displayImagingDetails(details, "imaging",modelName, nameStructure);
                    displayTumorDetails(details, "tumor",modelName, nameStructure);
                    displayTechInfo(details, "technicalinfo",modelName, nameStructure);
                    displayDoseDistribution(details, "dosedistribution", modelName, nameStructure);
                    displayPatientGroupDetails(details, "followup",modelName, nameStructure);
                    displayReferences("references" ,modelName, nameStructure,author, title, publication, year, othersInfo, doi, url);
                    displayQualityMethod(details, "quality",modelName, nameStructure, veff, method, quid);
                    displayPlotDetails(details, "plot",modelName, nameStructure, params, author, year, paramsCI, curveIndex);

                })

            })

            document.getElementById("tabs-container").style.display = "block"; 
            const tabs = document.querySelectorAll('.tab');
            const contents = document.querySelectorAll('.tab-content');

            tabs.forEach(tab => {
                tab.addEventListener('click', () => {
                tabs.forEach(t => t.classList.remove('active'));
                contents.forEach(c => c.classList.remove('active'));
        
                tab.classList.add('active');
                document.getElementById(tab.dataset.tab).classList.add('active');
            });

            });
            
    };

    function renderComparativeTable(data) {
        currentRenderMode = 'comparative';
        const tbody = document.querySelector("#query tbody");
        const thead = document.querySelector("#query thead");
        tbody.innerHTML = "";
        thead.innerHTML = "";

        if (!data.length) return;

        const allParams = new Set();
        data.forEach(row => {
            for (let i = 1; i <= 5; i++) {
                const name = prettyParamName(row[`parameter${i}Name`]);
                const unit = row[`parameter${i}Unit`];
                if (name && name.toLowerCase() !== 'null') {
                    const nameWithUnit = unit && unit.toLowerCase() !== 'nounity'
                    ? `${name} (${unit})` 
                    : name
                    allParams.add(nameWithUnit);
                }
            }
            
        });

        //endpoints with their parameters 
        const endpoints = data.map((row, index) => {
            const paramMap = {};
            for (let i = 1; i <= 5; i++) {
                const name = prettyParamName(row[`parameter${i}Name`]);
                const value = row[`parameter${i}Value`];
                const unit = row[`parameter${i}Unit`];


                if (name && name.toLowerCase() !== 'null') {
                const key = (unit && unit.toLowerCase() !== 'nounity')
                    ? `${name} (${unit})`
                    : name;
                paramMap[key] = value !== null && value !== undefined ? value : "—";
                }
            }
            return {
                name: row.endpointName ? row.endpointName + (row.endpointScore ? " - " + formatGrade(row.endpointScore) : '') : 'Unnamed Endpoint',
                id: row.idStudiedModel,
                modelName: row.refModelName || '—',
                params: paramMap,
                rawParams: rawParamMap(row), // name->value, for the plot
                rawParamsCI: rawParamCIMap(row), // name->CI, for the plot band

                idEndpoint: row.idEndpoint, 
                nameStructure: row.nameStructure, 
                colIndex: index,
                nameAuthor: row.nameAuthor,
                title: row.title,
                publication: row.publication,
                year: row.year,
                othersInfo: row.othersInfo, 
                veff: row.vEff, 
                method: row.method,
                quid: row.quid, 
                endpointScore : row.endpointScore,
                doi : row.doi, 
                url: row.url,
            };
        });
    
        //param row 
        const headRow = document.createElement("tr");

        // Premier <th> : "Parameters"
        const firstTh = document.createElement("th");
        firstTh.textContent = "Parameters";
        headRow.appendChild(firstTh);
    

        endpoints.forEach((endpoint, i) => {
            const th = document.createElement("th");
            th.innerHTML = `<a href="models_available.php" target="_blank">${endpoint.name}</a>`;
            th.dataset.idEndpoint = endpoint.idEndpoint;
            th.dataset.idStudiedModel = endpoint.id; // stable id, shared with the classic view
            th.dataset.params = JSON.stringify(endpoint.rawParams); // name->value, for the plot
            th.dataset.paramsCI = JSON.stringify(endpoint.rawParamsCI); // name->CI, for the plot band
            th.dataset.colIndex = i;
            th.dataset.modelName = endpoint.modelName ;
            th.dataset.nameStructure = endpoint.nameStructure ;
            th.dataset.nameAuthor = endpoint.nameAuthor;
            th.dataset.title = endpoint.title ; 
            th.dataset.publication = endpoint.publication;
            th.dataset.year = endpoint.year ; 
            th.dataset.othersInfo = endpoint.othersInfo ; 
            th.dataset.veff = endpoint.veff; 
            th.dataset.method = endpoint.method;
            th.dataset.quid = endpoint.quid;
            th.dataset.endpointScore = endpoint.endpointScore; 
            th.dataset.doi = endpoint.doi; 
            th.dataset.url = endpoint.url; 
            th.classList.add(`col-${i}`);
    
            if(endpoint.params && typeof endpoint.params === "object"){
                const entries = Object.entries(endpoint.params).slice(0,5); 
                for (let j = 0; j < 5; j++) {
                    th.dataset[`param${j + 1}`] = entries[j]?.[1] ?? ""; // having the second value in the entries object where there is the value
                }
            } else {
                for (let j = 0; j < 5; j++) {
                    th.dataset[`param${j + 1}`] = "";
                }
            }

            // add the toggle to select the column
            th.addEventListener("click", () => {
                const colClass = `col-${i}`;
                const on = !th.classList.contains("selected");
                document.querySelectorAll(`.${colClass}`).forEach(cell => {
                    cell.classList.toggle("selected", on);
                });
                setModelSelected(th.dataset.idStudiedModel, on);
            });

            headRow.appendChild(th);
        });

        thead.appendChild(headRow);

        const modelRow = document.createElement("tr");

        // First cell : title of the line 
        const firstTd = document.createElement("td");
        firstTd.textContent = "Model Name";  
        modelRow.appendChild(firstTd);
        
        // cell for each endpoint 
        endpoints.forEach((endpoint, i) => {
            const td = document.createElement("td");
            const aModel = document.createElement("a"); 
            aModel.href = "models_available.php"; 
            aModel.textContent = endpoint.modelName || "—"; 
            td.appendChild(aModel);
            td.classList.add(`col-${i}`);
            modelRow.appendChild(td);
        });
        
        tbody.appendChild(modelRow);
        
        allParams.forEach(param => {
            const tr = document.createElement("tr");
            tr.innerHTML = `<td>${param}</td>`;
            endpoints.forEach((endpoint, i) => {
                const td = document.createElement("td");
                td.textContent = endpoint.params[param] || "—";
                td.classList.add(`col-${i}`); // important for the selection
                tr.appendChild(td);
            });
    
            tbody.appendChild(tr);

       
        });

        const authorRow = document.createElement("tr");

        // last cell : title of the line 
        const lastTd = document.createElement("td");
        lastTd.textContent = "Author";  
        authorRow.appendChild(lastTd);
        
        // cell for each endpoint 
        endpoints.forEach((endpoint, i) => {
            const td = document.createElement("td");
            if(endpoint.url){
                const a = document.createElement("a");
                a.href = endpoint.url ; 
                a.textContent = ( endpoint.nameAuthor || '-') + (endpoint.year ? " " + endpoint.year: '');
                a.target= "_blank"; 
                a.rel = "noopener noreferrer";
                td.appendChild(a);
            } else{
                td.textContent = endpoint.nameAuthor || "—";
                console.log("Salut error");
            }
            td.classList.add(`col-${i}`);
            authorRow.appendChild(td);
        });
        
        tbody.appendChild(authorRow);

        // restore, per column, any selection carried over from the classic view
        // (or from before this re-render): mark every cell of that column selected
        endpoints.forEach((endpoint, i) => {
            if (selectedModelIds.has(String(endpoint.id))) {
                document.querySelectorAll(`#query .col-${i}`).forEach(cell => cell.classList.add("selected"));
            }
        });


    }


    function displayTreatmentDetails(details, containerId, nameModel, nameStructure){

        const container = document.getElementById(containerId); 
        if(!container) return ; 


        const tbody = document.querySelector("#tab-treatment tbody");
        const thead = document.querySelector("#tab-treatment thead"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th> Technique </th> 
        <th>Treatment Unit</th>
        <th> Modality </th>
        <th>Energy MV/M<span class="no-uppercase">e</span>V </th>
        <th>Fields</th>
        </tr>`;

        const tr = document.createElement("tr"); 

        //Name Model
        const tdNameModel = document.createElement("td"); 
        tdNameModel.textContent = nameModel ; 
        tr.appendChild(tdNameModel); 

        //Name Structure  

        const tdNameStructure = document.createElement("td"); 
        tdNameStructure.textContent = nameStructure ; 
        tr.appendChild(tdNameStructure); 

        //technique 
        const tdTechnique = document.createElement("td"); 
        tdTechnique.textContent = details.technicalinfo.technique || "-"; 
        tr.appendChild(tdTechnique); 

        // Treatment Unit
        const tdTreatmentUnit = document.createElement("td");
        tdTreatmentUnit.textContent = details.treatmentPlan.treatmentUnit || '-';
        tr.appendChild(tdTreatmentUnit);
        
        //modality 
        const tdModality = document.createElement("td"); 
        tdModality.textContent = details.technicalinfo.modality || "-"; 
        tr.appendChild(tdModality); 

        // Energy
        const tdEnergy = document.createElement("td");
        tdEnergy.textContent = details.treatmentPlan.energy !== null && details.treatmentPlan.energy !== undefined ? details.treatmentPlan.energy 
            : ( details.treatmentPlan.energy_String ? details.treatmentPlan.energy_String : 
                ( details.technicalinfo.meanEnergy ? details.technicalinfo.meanEnergy : "-" )) ;
        tr.appendChild(tdEnergy);

        //Gantry 
        //const tdGantry = document.createElement("td"); 
        //tdGantry.textContent = details.treatmentPlan.beamGantryDirection || '-';
        //tr.appendChild(tdGantry); 

        //colimator
        //const tdCollimator = document.createElement("td"); 
        //tdCollimator.textContent = details.treatmentPlan.beamCollimatorDirection || '-';
        //tr.appendChild(tdCollimator); 

        // Accessories
        //const tdAccessories = document.createElement("td");
        //tdAccessories.textContent = details.treatmentPlan.accessories_String || '-';
        //tr.appendChild(tdAccessories);


        // Field
        const tdField = document.createElement("td");
        tdField.textContent = details.treatmentPlan.field_String || '-';
        tr.appendChild(tdField);


        tbody.appendChild(tr); 


    }

    // standard normal CDF Φ(x), needed by the LKB/Lyman probit models.
    // erf via Abramowitz & Stegun 7.1.26 (max error ~1.5e-7), then Φ(x) = ½(1 + erf(x/√2)).
    function normCdf(x) {
        const s = x < 0 ? -1 : 1;
        const ax = Math.abs(x) / Math.SQRT2;
        const t = 1 / (1 + 0.3275911 * ax);
        const erf = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t
            - 0.284496736) * t + 0.254829592) * t * Math.exp(-ax * ax);
        return 0.5 * (1 + s * erf);
    }

    // P(D) response curve for the comparison plot. `params` is a NAME->value map for the row
    // (e.g. {D50: 52.3, g: 1.28} or {D50: 60, m: 0.15, n: 0.2}), so inputs are looked up by
    // parameter NAME and column order never matters. EVERY model gets its own equation and
    // reads its own parameters (see the DB parameter names per model), instead of forcing one
    // shared sigmoid onto all of them. Curves are drawn for a uniform-dose response, so the
    // volume parameters (n for LKB/Lyman, s for Seriality, the critical-volume fraction) do
    // not enter a single P-vs-D curve; every model here reduces to a function of D, D50 and
    // its steepness parameter. γ ("g") is the normalised dose-response gradient γ50, so every
    // γ-based model passes through P(D50)=0.5 with normalised slope γ.
    //
    //   Poisson / Critical Volume / Seriality : D50, g  -> Poisson (Källman) sigmoid
    //   Logistic                              : D50, g  -> logistic in dose
    //   Log-Logistic                          : D50, g  -> logistic in ln(dose)
    //   Probit                                : D50, g  -> Källman probit
    //   LKB / gLKB / Lyman                    : D50, m  -> Lyman probit
    //   Logit / Logit EUD                     : D50, k  -> logit
    //
    // Returns null when the values that model's formula needs are missing/invalid (or
    // D50 <= 0), so the caller skips it instead of drawing a bogus curve.
    function makeResponseFunction(nameModel, params) {
        const num = v => (v === null || v === undefined || v === "") ? NaN : Number(v);
        const E = Math.E;

        const D50 = num(params["D50"]);
        if (!Number.isFinite(D50) || D50 <= 0) return null;

        const g = num(params["g"]);   // γ50, normalised dose-response gradient
        const m = num(params["m"]);   // LKB / Lyman slope parameter
        const k = num(params["k"]);   // Logit steepness
        const steepness = Number.isFinite(g) ? g : k;

        // Poisson (Källman) sigmoid: P = exp(-N0 · exp(-D/D50 · (e·γ - ln ln2))), N0 = exp(e·γ).
        const poisson = () => {
            if (!Number.isFinite(g)) return null;
            const N0 = Math.exp(E * g);
            return d => Math.exp(-N0 * Math.exp(-d / D50 * (E * g - Math.log(Math.log(2)))));
        };

        let P; // dose d (Gy) -> probability
        switch (String(nameModel).trim().toLowerCase()) {
            // Poisson, Critical Volume and the relative-Seriality model all reduce to the
            // Poisson response for a uniform-dose single curve (s / volume terms drop out).
            case "poisson":
            case "critical volume":
            case "seriality":
                P = poisson();
                break;

            // logistic in dose: P = 1 / (1 + exp(-4γ·(D/D50 - 1)))
            case "logistic":
                if (!Number.isFinite(steepness)) return null;
                P = d => 1 / (1 + Math.exp(-4 * steepness * (d / D50 - 1)));
                break;

            // log-logistic (logistic in ln dose): P = 1 / (1 + (D50/D)^(4γ))
            case "log-logistic":
                if (!Number.isFinite(g)) return null;
                P = d => d <= 0 ? 0 : 1 / (1 + Math.pow(D50 / d, 4 * g));
                break;

            // Källman probit: P = Φ( √(2π)·γ·(D/D50 - 1) )
            case "probit":
                if (!Number.isFinite(g)) return null;
                P = d => normCdf(Math.sqrt(2 * Math.PI) * g * (d / D50 - 1));
                break;

            // Lyman–Kutcher–Burman probit: P = Φ( (D - D50) / (m·D50) ).
            // Uniform dose -> EUD = D, so the volume parameter n does not enter.
            case "lkb":
            case "glkb":
            case "lyman":
                if (!Number.isFinite(m) || m <= 0) return null;
                P = d => normCdf((d - D50) / (m * D50));
                break;

            // Logit: P = 1 / (1 + (D50/D)^k). k is the steepness; P(0) = 0.
            case "logit":
            case "logit eud":
                if (!Number.isFinite(k)) return null;
                P = d => d <= 0 ? 0 : 1 / (1 + Math.pow(D50 / d, k));
                break;

            // unknown model -> fall back to the Poisson response if it carries γ
            default:
                P = poisson();
        }

        return P || null;
    }

    // dose grid (Gy) shared by every curve and by its confidence band, so the band edges line
    // up point-for-point with the curve they belong to
    const CURVE_DOSES = Array.from({ length: 101 }, (_, d) => d);

    function computeCurveData(nameModel, params) {
        const P = makeResponseFunction(nameModel, params);
        if (!P) return null;
        return { x: CURVE_DOSES, y: CURVE_DOSES.map(d => P(d)) };
    }

    // the parameters that actually shape a single P-vs-D curve for a model: D50 plus that
    // model's steepness parameter (mirrors the switch in makeResponseFunction). The volume
    // parameters (n, s) do not enter a uniform-dose curve, so their intervals are ignored.
    function curveParamNames(nameModel) {
        switch (String(nameModel).trim().toLowerCase()) {
            case "lkb":
            case "glkb":
            case "lyman":
                return ["D50", "m"];
            case "logit":
            case "logit eud":
                return ["D50", "k"];
            case "logistic":
                return ["D50", "g", "k"];
            default:
                return ["D50", "g"];
        }
    }

    // Confidence band around a response curve, from the published intervals on its parameters.
    // The curve is re-evaluated for every combination of {lower bound, fitted value, upper
    // bound} of the parameters that shape it, and the band is the pointwise min/max envelope
    // of that family - i.e. the range of responses compatible with the reported intervals.
    // A single level is used for the whole band (95% when the row carries it, otherwise 68%)
    // so both edges always mean the same thing; a parameter without an interval at that level
    // stays fixed at its fitted value.
    // Returns null when no shaping parameter has an interval, i.e. there is nothing to shade.
    function computeCurveBand(nameModel, params, ci) {
        if (!ci) return null;

        const num = v => (v === null || v === undefined || v === "") ? NaN : Number(v);
        const names = curveParamNames(nameModel).filter(n => Number.isFinite(num(params[n])));
        const boundsOf = (name, level) => (ci[name] && ci[name][level]) || null;

        const level = names.some(n => boundsOf(n, 95)) ? 95
                    : names.some(n => boundsOf(n, 68)) ? 68
                    : null;
        if (!level) return null;

        // one candidate list per shaping parameter, then their cartesian product: the corners
        // (and centre) of the parameter box. At most 2 parameters -> at most 9 curves.
        const grids = names.map(name => {
            const b = boundsOf(name, level);
            const v = num(params[name]);
            return b ? [b.min, v, b.max] : [v];
        });
        let combos = [{}];
        names.forEach((name, i) => {
            const next = [];
            combos.forEach(c => grids[i].forEach(v => next.push(Object.assign({}, c, { [name]: v }))));
            combos = next;
        });

        const fns = combos
            .map(c => makeResponseFunction(nameModel, Object.assign({}, params, c)))
            .filter(Boolean);
        if (fns.length < 2) return null;

        const lo = [], hi = [];
        CURVE_DOSES.forEach(d => {
            let min = Infinity, max = -Infinity;
            fns.forEach(P => {
                const p = P(d);
                if (!Number.isFinite(p)) return;
                if (p < min) min = p;
                if (p > max) max = p;
            });
            lo.push(Number.isFinite(min) ? min : null);
            hi.push(Number.isFinite(max) ? max : null);
        });
        return { x: CURVE_DOSES, lo, hi, level };
    }
    
    // Fixed categorical palette for the compared curves - eight hues in a fixed order, chosen
    // so that every neighbouring pair stays apart both in normal vision and under the common
    // colour-vision deficiencies. Random colours were the old approach and could hand two
    // curves the same (or an unreadably pale) colour; a slot is now decided by the model's
    // position in the selection, so a comparison always paints the same way.
    // Curves are always solid, because a dashed line always means a confidence-interval edge.
    // Past the eighth curve a new hue is generated instead (golden-angle steps around the
    // colour wheel), so every curve keeps a colour of its own.
    const CURVE_PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100",
                           "#e87ba4", "#008300", "#4a3aa7", "#e34948"];
    // dash of the confidence-interval edges, drawn in the colour of their curve
    const CI_EDGE_DASH = [5, 4];

    // HSL -> "#rrggbb", so generated colours still work with hexToRgba below
    function hslToHex(h, s, l) {
        s /= 100; l /= 100;
        const k = n => (n + h / 30) % 12;
        const a = s * Math.min(l, 1 - l);
        const f = n => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
        const hex = x => Math.round(x * 255).toString(16).padStart(2, "0");
        return `#${hex(f(0))}${hex(f(8))}${hex(f(4))}`;
    }

    function curveStyle(index) {
        const i = Number.isFinite(Number(index)) ? Math.max(0, Math.trunc(Number(index))) : 0;
        if (i < CURVE_PALETTE.length) return { color: CURVE_PALETTE[i], dash: [] };
        const extra = i - CURVE_PALETTE.length;
        // darker or lighter than the palette (which sits around 50% lightness), alternating,
        // so a generated hue close to a palette hue still looks like a different curve
        return { color: hslToHex((extra * 137.508 + 20) % 360, 70, extra % 2 ? 62 : 30), dash: [] };
    }

    // same hue as the curve, but see-through - used for the confidence band so it reads as a
    // lighter version of its own curve instead of a new colour
    function hexToRgba(hex, alpha) {
        const h = String(hex).replace("#", "");
        const full = h.length === 3 ? h.split("").map(c => c + c).join("") : h;
        const n = parseInt(full, 16);
        if (!Number.isFinite(n)) return `rgba(0, 0, 0, ${alpha})`;
        return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
    }

    
    // "Show confidence intervals" checkbox above the plot. The bands are ordinary datasets, so
    // showing/hiding them is just flipping `hidden` on every isCiBand dataset - nothing else
    // touches their visibility, since they are filtered out of the legend. The curve's own
    // label carries the "(95% CI)" suffix only while its band is actually on screen.
    const ciToggle = document.getElementById("toggle-ci");
    const ciBandsVisible = () => !ciToggle || ciToggle.checked;

    function applyCiVisibility() {
        if (!plotChart) return;
        const visible = ciBandsVisible();
        plotChart.data.datasets.forEach(ds => {
            if (ds.isCiBand) {
                ds.hidden = !visible;
            } else if (ds.baseLabel) {
                ds.label = (visible && ds.ciLevel) ? `${ds.baseLabel} (${ds.ciLevel}% CI)` : ds.baseLabel;
            }
        });
        plotChart.update();
    }

    if (ciToggle) ciToggle.addEventListener("change", applyCiVisibility);

    // `curveIndex` is the model's position in the current selection, not the order its details
    // happened to come back from the server, so the colours do not shuffle between two
    // comparisons of the same rows.
    function displayPlotDetails(details, containerId, nameModel, nameStructure, paramsJson, nameAuthor, year, paramsCIJson, curveIndex ){

        console.log("entering displayPlotDetails");
        const container = containerId ;
        if(!container) return ;

        // name->value map for this row; computeCurveData picks the model's formula and
        // reads its own parameters (γ, or m, or k) by name, returning null when the values
        // that formula needs are missing/invalid, so that model is skipped rather than
        // drawing a bogus/empty curve
        let params = {};
        try { params = JSON.parse(paramsJson || "{}"); } catch (e) { params = {}; }

        // name->interval map for the same row; empty for rows whose parameters carry no
        // published confidence interval, in which case the curve is simply drawn on its own
        let paramsCI = {};
        try { paramsCI = JSON.parse(paramsCIJson || "{}"); } catch (e) { paramsCI = {}; }

        const curveData = computeCurveData(nameModel, params);
        if (!curveData) {
            console.warn(`Plot skipped for ${nameModel} - ${nameStructure}: missing essential curve values`);
            return;
        }

        const canvas = document.querySelector("canvas");

        const style = curveStyle(curveIndex);
        const color = style.color;
        const band = computeCurveBand(nameModel, params, paramsCI);
        const baseLabel = `${nameModel} - ${nameStructure} - ${nameAuthor}${year && year !== 'null' ? ' ' + year : ''}`;
        const showBand = band && ciBandsVisible();

        const newDataset = {
            label: showBand ? `${baseLabel} (${band.level}% CI)` : baseLabel,
            baseLabel,                             // kept so the toggle can rebuild the label
            ciLevel: band ? band.level : null,
            data: curveData.x.map((d, i) => ({x: d, y: curveData.y[i]})),
            fill: false,
            pointRadius: 0,
            pointHoverRadius: 5,
            borderColor: color,
            borderWidth: 2,
            borderDash: style.dash,
            tension: 0.5,
            order: 1,
        };

        // the band is two datasets: the lower edge, then the upper edge filled down to it.
        // Both are flagged isCiBand so the legend and the tooltip keep treating the model as a
        // single entry, and both sit behind the curve (a higher `order` is drawn first).
        // Hiding both together means the fill has no visible target, so the band disappears
        // completely when the toggle is off. The edges are drawn in the curve's own colour,
        // dashed, so each interval is read as belonging to its curve without a legend entry.
        const bandStyle = {
            borderColor: color,
            backgroundColor: hexToRgba(color, 0.08),
            borderWidth: 1.5,
            borderDash: CI_EDGE_DASH,
            pointRadius: 0,
            pointHoverRadius: 0,
            tension: 0.5,
            order: 2,
            isCiBand: true,
            hidden: !ciBandsVisible(),
        };
        const bandDatasets = !band ? [] : [
            Object.assign({
                label: `${baseLabel} - ${band.level}% CI lower`,
                data: band.x.map((d, i) => ({x: d, y: band.lo[i]})),
                fill: false,
            }, bandStyle),
            Object.assign({
                label: `${baseLabel} - ${band.level}% CI upper`,
                data: band.x.map((d, i) => ({x: d, y: band.hi[i]})),
                fill: '-1', // shade down to the lower edge added just above
            }, bandStyle),
        ];

        if (!plotChart) {
            plotChart = new Chart(canvas.getContext('2d'), {
                type: 'line',
                data: {
                    datasets: [...bandDatasets, newDataset]
                },
                options: {
                    // let the chart use the full height of .chart-container instead of deriving
                    // it from the width, so the legend takes its room from the container rather
                    // than pushing the plot out of it
                    maintainAspectRatio: false,
                    // 'index' rather than 'nearest': the band edges are real datasets, so
                    // "nearest" could latch onto one of them and leave the tooltip empty once
                    // the filter below drops it. Every curve shares the same dose grid, so an
                    // index hover reports each selected model at the hovered dose.
                    interaction: {
                        mode: 'index',
                        axis: 'x',
                        intersect: false
                    },
                    scales: {
                        x: { type: 'linear', position: 'bottom', title: {display:true, text:'D (Gy)'} },
                        y: { title: {display:true, text:'P'} }
                    },
                    plugins: {
                        tooltip: {
                            enabled: true,
                            mode: 'index',
                            axis: 'x',
                            intersect: false,
                            filter: item => !item.dataset.isCiBand
                        },
                        // legend at the bottom: the entry for a curve is long
                        // ("model - structure - author year"), and a vertical legend gets one
                        // narrow column of the chart width, so those entries were clipped.
                        // Along the bottom they flow into as many full-width rows as needed.
                        legend: {
                            position: "bottom",
                            align: "start",
                            display: true,
                            labels: {
                                boxWidth: 24,
                                padding: 12,
                                filter: (item, data) => !data.datasets[item.datasetIndex].isCiBand
                            }
                        }
                    }
                }
            });
        } else {
            plotChart.data.datasets.push(...bandDatasets, newDataset);
            plotChart.update();
        }
        //In development : CI98 and CI65s
        // addModelToList(details, nameModel, nameStructure, nameAuthor);

        // modelsIC95[`${nameModel}_${nameStructure}`] = {
        //     nameModel,
        //     nameStructure,
        //     params: [
        //         details.studiedModel.parameter1ConfInterval95max,
        //         details.studiedModel.parameter2ConfInterval95max,
        //         details.studiedModel.parameter3ConfInterval95max,
        //         details.studiedModel.parameter4ConfInterval95max,
        //         details.studiedModel.parameter5ConfInterval95max,
        //     ]
        // };
        // currentModelName = nameModel;
        // currentStructureName = nameStructure;
        // currentparameter1ConfInterval95max = details.studiedModel.parameter1ConfInterval95max; 
        // currentparameter2ConfInterval95max = details.studiedModel.parameter2ConfInterval95max;
        // currentparameter3ConfInterval95max = details.studiedModel.parameter3ConfInterval95max; 
        // currentparameter4ConfInterval95max = details.studiedModel.parameter4ConfInterval95max; 
        // currentparameter5ConfInterval95max = details.studiedModel.parameter5ConfInterval95max; 

    }

    function displayFollowUpDetails(details, containerId ,nameModel, nameStructure, endpointScore){
       
        const container = containerId ; 
        if(!container) return ; 


        const tbody = document.querySelector("#tab-followup tbody");
        const thead = document.querySelector("#tab-followup thead"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th>Endpoint Description </th>
        <th>Grade</th> 
        <th>Time</th>
        <th>Objective Assessment</th>
        <th>Subjective Assessment</th>
        <th>Comments</th>
        </tr>`;

        const tr = document.createElement("tr"); 

        const tdNameModel = document.createElement("td"); 
        tdNameModel.textContent = nameModel ; 
        tr.appendChild(tdNameModel); 

        const tdNameStructure = document.createElement("td"); 
        tdNameStructure.textContent = nameStructure; 
        tr.appendChild(tdNameStructure); 


        //time model endpoint   
        const tdDescription = document.createElement("td"); 
        tdDescription.textContent = details.followUp.endpointDescription  || '-' ; 
        tr.appendChild(tdDescription); 

        //endpoint score
        const tdEndpointScore = document.createElement("td"); 
        console.log("endpointScore is", endpointScore);
        if(endpointScore != "null"){
            tdEndpointScore.textContent =   formatGrade(endpointScore) ;
            tr.appendChild(tdEndpointScore);
        }
        else{
            tdEndpointScore.textContent =  "-" ; 
            tr.appendChild(tdEndpointScore); 
        }

        //time model endpoint   
        const tdTime = document.createElement("td"); 
        tdTime.textContent = details.followUp.timeModelEndpoint  || '-' ; 
        tr.appendChild(tdTime); 

        //duration_Year  
        //const tdDuration = document.createElement("td"); 
        //tdDuration.textContent = details.followUp.duration_Year  || '-' ; 
        //tr.appendChild(tdDuration); 

        //periodicity  
        //const tdPeriodicity = document.createElement("td"); 
        //tdPeriodicity.textContent = details.followUp.periodicity  || '-' ; 
        //tr.appendChild(tdPeriodicity); 

        //nameExams 
        //const tdNameExams = document.createElement("td"); 
        //tdNameExams.textContent = details.followUp.nameExams != null 
        //? details.followUp.nameExams 
        //: (details.followUp.nameexams_String != null 
        //    ? details.followUp.nameexams_String
        //    : "-" );
        //tr.appendChild(tdNameExams); 

        //objectiveAssessment  
        const tdObjectiveAssessment = document.createElement("td"); 
        tdObjectiveAssessment.textContent = details.followUp.objectiveAssessment  || '-' ;  
        tr.appendChild(tdObjectiveAssessment); 

        //subjectiveAssessment  
        const tdSubjectiveAssessment = document.createElement("td"); 
        tdSubjectiveAssessment.textContent = details.followUp.subjectiveAssessment  || '-' ; 
        tr.appendChild(tdSubjectiveAssessment); 

        //comments  
        const tdComments = document.createElement("td"); 
        tdComments.textContent = details.followUp.comments  || '-'; 
        tr.appendChild(tdComments); 

        tbody.appendChild(tr); 

    }

    function displayPrescriptionDetails(details, containerId,nameModel,nameStructure){

        const container = containerId ; 

        if(!container) {
            console.log("containerId null"); 
            return; 
        }

        const thead = document.querySelector("#tab-prescription thead ");
        const tbody = document.querySelector("#tab-prescription tbody"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th> Target Volume </th>
        <th> Mean Dose <span class="no-uppercase">(Gy)</span></th>
        <th> Dose Range <span class="no-uppercase">(Gy)</span> </th>
        <th>Fr/wk</th>
        <th>Fr/Day</th>
        <th>Dose/Fr <span class="no-uppercase">(Gy)</span></th>
        <th>OTT <span class="no-uppercase">(Days)</span> </th>
        </tr>`;

        const tr = document.createElement("tr"); 

        //Model Name
        const tdModelName = document.createElement("td"); 
        tdModelName.textContent = nameModel ; 
        tr.appendChild(tdModelName); 

        //Structure Name

        const tdStructureName = document.createElement("td"); 
        tdStructureName.textContent = nameStructure ; 
        tr.appendChild(tdStructureName); 


        //Volume 
        const tdVolume = document.createElement("td"); 
        tdVolume.textContent = details.prescription.volume || "-"; 
        tr.appendChild(tdVolume); 


        //meanTotalDose_Gy 
        const tdMeanTotalDose = document.createElement("td"); 
        tdMeanTotalDose.textContent = details.prescription.meanTotalDose_Gy != null 
        ? details.prescription.meanTotalDose_Gy  
        : (details.prescription.meanTotalDose_String != null 
            ? details.prescription.meanTotalDose_String
            : "-"); 
        tr.appendChild(tdMeanTotalDose); 


        // //meanTotalDose_String 
        // const tdMeanTotalDoseString = document.createElement("td"); 
        // tdMeanTotalDoseString.textContent = details.prescription.meanTotalDose_String || "-"; 
        // tr.appendChild(tdMeanTotalDoseString); 

        //totalDoseRange 
        const tdTotalDoseRange = document.createElement("td"); 

        tdTotalDoseRange.textContent = details.prescription.totalDoseRange || "-"; 
        tr.appendChild(tdTotalDoseRange); 

        //TotalDoseStandardDeviation 
        // const tdTotalDoseStandardDeviation = document.createElement("td"); 
        // tdTotalDoseStandardDeviation.textContent = details.prescription.totalDoseStandardDeviation || "-"; 
        // tr.appendChild(tdTotalDoseStandardDeviation); 


        //fractionPerWeek 
        const tdFractionPerWeek = document.createElement("td"); 
        tdFractionPerWeek.textContent = details.prescription.fractionPerWeek || "-"; 
        tr.appendChild(tdFractionPerWeek); 


        //numberFractionPerDay 
        const tdNumberFractionPerDay = document.createElement("td"); 
        tdNumberFractionPerDay.textContent = details.prescription.numberFractionPerDay || "-"; 
        tr.appendChild(tdNumberFractionPerDay); 

        //dosePerFraction 
        const tdDosePerFraction = document.createElement("td"); 
        tdDosePerFraction.textContent = details.prescription.dosePerFraction || "-"; 
        tr.appendChild(tdDosePerFraction); 

        //overallTreatmentTime 
        const tdOverallTreatmentTime = document.createElement("td"); 
        tdOverallTreatmentTime.textContent = details.prescription.overallTreatmentTime || "-"; 
        tr.appendChild(tdOverallTreatmentTime); 

        //comments 
        // const tdComments = document.createElement("td"); 
        // tdComments.textContent = details.prescription.comments || "-"; 
        // tr.appendChild(tdComments); 

        tbody.appendChild(tr);


        

    }

    function displayImagingDetails(details, containerId,nameModel,nameStructure, sliceThicknessPlanning, sliceThicknessIGRT){
        const container = containerId ; 

        if(!container) {
            console.log("containerId null"); 
            return; 
        }

        const thead = document.querySelector("#tab-imaging thead ");
        const tbody = document.querySelector("#tab-imaging tbody"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th> Immobilization system </th>  
        <th> Planning Image  </th>
        <th> Slice Thickness <span class="no-uppercase">(mm)</span> </th>
        <th> IGRT </th>
        </tr>`;

        const tr = document.createElement("tr"); 

        //Model Name

        const tdModelName = document.createElement("td"); 
        tdModelName.textContent = nameModel ; 
        tr.appendChild(tdModelName); 


        //Structure Name

        const tdStructureName = document.createElement("td"); 
        tdStructureName.textContent = nameStructure ; 
        tr.appendChild(tdStructureName); 

       
        //Immobilization System  

        const tdImmobilization = document.createElement("td"); 
        console.log("typeof immobilization is ", details.treatmentPlan.immobilizationSystem  ); 
        tdImmobilization.textContent = details.treatmentPlan.immobilizationSystem || '-';
        tr.appendChild(tdImmobilization); 

        //planning_type 
        const tdPlanning = document.createElement("td"); 
        tdPlanning.textContent = details.imaging.planning_type || "-"; 
        tr.appendChild(tdPlanning); 

        //sliceThicknessPlanning
        const tdSliceThicknessPlanning = document.createElement("td"); 
        tdSliceThicknessPlanning.textContent = sliceThicknessPlanning * 10 || "-" ; 
        tr.appendChild(tdSliceThicknessPlanning); 

        //IGRT_type
        const tdIGRTType = document.createElement("td"); 
        tdIGRTType.textContent = details.imaging.IGRT_type || "-"; 
        tr.appendChild(tdIGRTType); 

        // //sliceThicknessIGRT 
        // const tdSliceThicknessIGRT = document.createElement("td"); 
        // tdSliceThicknessIGRT.textContent = sliceThicknessIGRT || "-"; 
        // tr.appendChild(tdSliceThicknessIGRT);
        // console.log("DEBUG : sliceThickness is", typeof sliceThicknessIGRT); 
        // console.log("DEBUG : sliceThicknessTD  is", tdSliceThicknessIGRT); 

 

        tbody.appendChild(tr);

    }

    function displayTumorDetails(details, containerId,nameModel,nameStructure){

        const container = containerId ; 

        if(!container) {
            console.log("containerId null"); 
            return; 
        }

        const thead = document.querySelector("#tab-tumor thead ");
        const tbody = document.querySelector("#tab-tumor tbody"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th> Tumor Type </th> 
        <th>Location </th>
        <th> Stage TNM </th>
        <th> Stage AJCC </th>
        <th> Histology </th>
        </tr>`;

        const tr = document.createElement("tr"); 

        //Model Name

        const tdModelName = document.createElement("td"); 
        tdModelName.textContent = nameModel ; 
        tr.appendChild(tdModelName); 


        //Structure Name

        const tdStructureName = document.createElement("td"); 
        tdStructureName.textContent = nameStructure ; 
        tr.appendChild(tdStructureName); 


        const tdTumorType = document.createElement("td"); 
        tdTumorType.textContent = details.tumor.typeTumor ; 
        tr.appendChild(tdTumorType); 

        //location 
        const tdLocation = document.createElement("td"); 
        tdLocation.textContent = details.tumor.location || "-"; 
        tr.appendChild(tdLocation); 

        //subLocation 
        //const tdSubLocation = document.createElement("td"); 
        //tdSubLocation.textContent = details.tumor.tdSubLocation || "-"; 
        //tr.appendChild(tdSubLocation); 


        //stageTumorTNM 
        const tdStageTumorTNM = document.createElement("td"); 
        tdStageTumorTNM.textContent = details.tumor.stageTumorTNM || "-"; 
        tr.appendChild(tdStageTumorTNM); 

        //cancerStageAJCC 
        const tdCancerStageAJCC = document.createElement("td"); 
        tdCancerStageAJCC.textContent = details.tumor.cancerStageAJCC || "-"; 
        tr.appendChild(tdCancerStageAJCC); 

        //gtvVolume_cm3 
        //const tdGtvVolume_cm3 = document.createElement("td"); 
        //tdGtvVolume_cm3.textContent = details.tumor.gtvVolume_cm3 || "-"; 
        //tr.appendChild(tdGtvVolume_cm3); 


        //ctvVolume_cm3 
        //const tdCtvVolume_cm3 = document.createElement("td"); 
        //tdCtvVolume_cm3.textContent = details.tumor.ctvVolume_cm3 || "-"; 
        //tr.appendChild(tdCtvVolume_cm3); 


        //ptvVolume_cm3 
        //const tdPtvVolume_cm3 = document.createElement("td"); 
        //tdPtvVolume_cm3.textContent = details.tumor.ptvVolume_cm3 || "-"; 
        //tr.appendChild(tdPtvVolume_cm3); 

        //histologicFinding 
        const tdHistologicFinding = document.createElement("td"); 
        tdHistologicFinding.textContent = details.tumor.histologicFinding || "-"; 
        tr.appendChild(tdHistologicFinding); 

        tbody.appendChild(tr);

    }

    function displayTechInfo(details, containerId,nameModel,nameStructure){

        const container = containerId ; 

        if(!container) {
            console.log("containerId null"); 
            return; 
        }

        const thead = document.querySelector("#tab-technicalinfo thead ");
        const tbody = document.querySelector("#tab-technicalinfo tbody"); 

        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th>Planning System </th>
        <th> TPS Version </th>
        <th> Manufacture </th>
        </tr>`;

        const tr = document.createElement("tr"); 

        //Model Name
        const tdModelName = document.createElement("td"); 
        tdModelName.textContent = nameModel ; 
        tr.appendChild(tdModelName); 


        //Structure Name
        const tdStructureName = document.createElement("td"); 
        tdStructureName.textContent = nameStructure ; 
        tr.appendChild(tdStructureName); 


        //planningSystem 
        const tdPlanningSystem = document.createElement("td"); 
        tdPlanningSystem.textContent = details.technicalinfo.planningSystem || "-"; 
        tr.appendChild(tdPlanningSystem); 

        // TPS Version
        const tdTPSVersion = document.createElement("td");
        tdTPSVersion.textContent = details.treatmentPlan.versionTPS || '-';
        tr.appendChild(tdTPSVersion);

        //manufacture 
        const tdManufacture = document.createElement("td"); 
        tdManufacture.textContent = details.technicalinfo.manufacture || "-"; 
        tr.appendChild(tdManufacture); 

        //TODO : a retirer une fois qu'on a vérifié que ça a marché 
        //meanEnergy 
        // const tdMeanEnergy = document.createElement("td"); 
        // tdMeanEnergy.textContent = details.technicalinfo.meanEnergy || "-"; 
        // tr.appendChild(tdMeanEnergy); 

        tbody.appendChild(tr);

    }

    function displayDoseDistribution(details, containerId,nameModel,nameStructure){

        const container = containerId ; 

        if(!container) {
            console.log("containerId null"); 
            return; 
        }

        const thead = document.querySelector("#tab-dosedistribution thead ");
        const tbody = document.querySelector("#tab-dosedistribution tbody"); 

        thead.innerHTML = `<tr>
        <th> Model </th>
        <th> Structure </th>
        <th> Dose Algorithm </th>
        <th> Heterogeneity Correction </th>
        <th> Calculation Grid <span class="no-uppercase">(mm3)</span> </th>
        <th> Fractionation Correction </th>
        <th> Reference Fr <span class="no-uppercase">(Gy)</span> </th>
        <th> ɑ/β Treatment Conversion <span class="no-uppercase">(Gy)</span> </th>


        </tr>`;

        const tr = document.createElement("tr"); 

        //Model Name
        const tdModelName = document.createElement("td"); 
        tdModelName.textContent = nameModel ; 
        tr.appendChild(tdModelName); 


        //Structure Name
        const tdStructureName = document.createElement("td"); 
        tdStructureName.textContent = nameStructure ; 
        tr.appendChild(tdStructureName); 

        //Dose Algorithm
        const tdDoseAlgorithm = document.createElement("td"); 
        tdDoseAlgorithm.textContent = details.dosedistribution.nameAlgorithm || "-" ; 
        tr.appendChild(tdDoseAlgorithm); 

        //heterogeneityCorrection 
        const tdHeterogeneityCorrection = document.createElement("td"); 
        tdHeterogeneityCorrection.textContent = details.dosedistribution.heterogeneityCorrection != null 
            ? details.dosedistribution.heterogeneityCorrection === 1 
                ? "Yes" 
                : "No"
            : "-"; 
        tr.appendChild(tdHeterogeneityCorrection); 

        //calculationGrid_mm3 
        const tdCalculationGrid_mm3 = document.createElement("td"); 
        tdCalculationGrid_mm3.textContent = details.dosedistribution.calculationGrid_mm3 || "-"; 
        tr.appendChild(tdCalculationGrid_mm3); 

        //planningSystem 
        const tdPhysicalToBiological = document.createElement("td"); 
        tdPhysicalToBiological.textContent = details.dosedistribution.physicalToBiological != null 
            ? details.dosedistribution.physicalToBiological === 1 
                ? "Yes"
                : "No" 
            : "-"; 
        tr.appendChild(tdPhysicalToBiological); 

        //referenceFraction_Gy 
        const tdReferenceFraction_Gy = document.createElement("td"); 
        tdReferenceFraction_Gy.textContent = details.dosedistribution.referenceFraction_Gy != null 
            ? details.dosedistribution.referenceFraction_Gy 
            : "-"; 
        tr.appendChild(tdReferenceFraction_Gy); 

        //alphaBetaTreatmentConversion_Gy 
        const tdAlphaBetaTreatmentConversion_Gy = document.createElement("td"); 
        tdAlphaBetaTreatmentConversion_Gy.textContent = details.dosedistribution.alphaBetaTreatmentConversion_Gy || "-"; 
        tr.appendChild(tdAlphaBetaTreatmentConversion_Gy); 

        tbody.appendChild(tr);

    }
    function displayPatientGroupDetails(details, containerId ,nameModel, nameStructure){
 
         const container = containerId ; 
         if(!container) return ; 
 
         const tbody = document.querySelector("#tab-patientgroup tbody");
         const thead = document.querySelector("#tab-patientgroup thead"); 
 
 
         thead.innerHTML = `<tr>
         <th>Model</th>
         <th>Structure</th>
         <th>Nb Patients</th>
         <th>% Male </th>
         <th>Age Mean</th>
         <th>Age Range</th>
         <th>Other Treatments </th>
         <th>Chemotherapy</th>
         <th>Karnofsky Score (%)</th>
         <th>Clinical History</th>


         </tr>`;
 
         const tr = document.createElement("tr"); 
 
         const tdNameModel = document.createElement("td"); 
         tdNameModel.textContent = nameModel ; 
         tr.appendChild(tdNameModel); 
 
         const tdNameStructure = document.createElement("td"); 
         tdNameStructure.textContent = nameStructure; 
         tr.appendChild(tdNameStructure); 
 
         //numberPopulation  
         const tdNumberPopulation = document.createElement("td"); 
         tdNumberPopulation.textContent = details.patientGroup.numberPopulation  || '-' ; 
         tr.appendChild(tdNumberPopulation); 
 
 
         //fractionMasculine  
         const tdFractionMasculine = document.createElement("td"); 
         console.log("the part of the male is",details.patientGroup.fractionMasculine); 
         tdFractionMasculine.textContent =
            details.patientGroup.fractionMasculine != null
                ? (details.patientGroup.numberPopulation
                    ? ((details.patientGroup.fractionMasculine / details.patientGroup.numberPopulation) * 100).toFixed(2)
                    : '-')
                : '-';
     
         tr.appendChild(tdFractionMasculine); 
 
         //ageMean  
         const tdAgeMean = document.createElement("td"); 
         tdAgeMean.textContent = details.patientGroup.ageMean  || '-' ; 
         tr.appendChild(tdAgeMean); 
 
 
         //ageMin  
         const tdAgeRange = document.createElement("td"); 
         tdAgeRange.textContent = details.patientGroup.ageRange  || '-' ; 
         tr.appendChild(tdAgeRange); 

 
         //otherTreatment  
         const tdOtherTreatments = document.createElement("td"); 
         tdOtherTreatments.textContent = details.patientGroup.otherTreatments  || '-'; 
         tr.appendChild(tdOtherTreatments); 

         //chemotherapy  
         const tdChemotherapy = document.createElement("td"); 
         tdChemotherapy.textContent = details.patientGroup.chemotherapy  || '-'; 
         tr.appendChild(tdChemotherapy); 

         //karnofskyScore  
         const tdKarnofskyScore = document.createElement("td"); 
         tdKarnofskyScore.textContent = details.patientGroup.karnofskyScore  || '-'; 
         tr.appendChild(tdKarnofskyScore); 

         //clinicalHistory  
         const tdClinicalHistory = document.createElement("td"); 
         tdClinicalHistory.textContent = details.patientGroup.clinicalHistory  || '-'; 
         tr.appendChild(tdClinicalHistory); 

        //  //comments  
        //  const tdComments = document.createElement("td"); 
        //  tdComments.textContent = details.patientGroup.comments  || '-'; 
        //  tr.appendChild(tdComments); 
 
         tbody.appendChild(tr); 
 
     }

    function displayReferences(containerId ,nameModel, nameStructure, author, title, publication, year, othersInfo, doi, url){
        const container = containerId ; 
        
        if(!container) return ; 

        const tbody = document.querySelector("#tab-references tbody");
        const thead = document.querySelector("#tab-references thead"); 
        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th>Author</th>
        <th>Title </th>
        <th>Publication</th>
        <th>Year</th>
        <th> DOI </th> 
    
        </tr>`;

        const tr = document.createElement("tr"); 

        const tdNameModel = document.createElement("td"); 
        tdNameModel.textContent = nameModel ; 
        tr.appendChild(tdNameModel); 

        const tdNameStructure = document.createElement("td"); 
        tdNameStructure.textContent = nameStructure; 
        tr.appendChild(tdNameStructure); 

        //author  
        const tdAuthor = document.createElement("td"); 
        console.log("the typeof aurhot is", typeof author); 
        if(author != 'null'){
            tdAuthor.textContent = author ; 
            tr.appendChild(tdAuthor); 
        }
        else{
            tdAuthor.textContent = "-" ; 
            tr.appendChild(tdAuthor); 

        }


        //title  
        const tdTitle = document.createElement("td"); 
        if(title != 'null'){
            tdTitle.textContent = title ; 
            tr.appendChild(tdTitle); 
        }
        else{
            tdTitle.textContent = "-" ; 
            tr.appendChild(tdTitle); 

        }
        
        //publication  
        const tdPublication = document.createElement("td"); 
        if(publication != 'null'){
            tdPublication.textContent = publication ; 
            tr.appendChild(tdPublication); 
        }
        else{
            tdPublication.textContent = "-" ; 
            tr.appendChild(tdPublication); 

        }

        //year  
        const tdYear = document.createElement("td"); 
        if(year != 'null'){
            tdYear.textContent = year ; 
            tr.appendChild(tdYear); 
        }
        else{
            tdYear.textContent = "-" ; 
            tr.appendChild(tdYear); 

        }

        //othersInfo
        // const tdOtherInfo = document.createElement("td"); 
        // tdOtherInfo.textContent = othersInfo || '-' ; 
        // tr.appendChild(tdOtherInfo); 

        const tdDOI = document.createElement("td"); 
        // console.log("type of DOi is", typeof doi); 
        // console.log("displayreference url is", url);

        if(doi != 'null'){

            const aLink = document.createElement("a"); 
            aLink.href = url ; 
            aLink.textContent = doi ; 
            aLink.target = "_blank"; 
            tdDOI.appendChild(aLink); 
            tr.appendChild(tdDOI);
        }
        else{
            tdDOI.textContent = "-" ; 
            tr.appendChild(tdDOI);

        }
       
        tbody.appendChild(tr); 



    }

    function displayQualityMethod(details, containerId ,nameModel, nameStructure,veff, method, quid){
        const container = containerId ; 
        if(!container) return ; 

        const tbody = document.querySelector("#tab-quality tbody");
        const thead = document.querySelector("#tab-quality thead"); 


        thead.innerHTML = `<tr>
        <th>Model</th>
        <th>Structure</th>
        <th>Method </th>
        <th>Quid^2</th>
        <th>AUC</th>
        <th>AIC</th>

        </tr>`;

        const tr = document.createElement("tr"); 

        const tdNameModel = document.createElement("td"); 
        tdNameModel.textContent = nameModel ; 
        tr.appendChild(tdNameModel); 

        const tdNameStructure = document.createElement("td"); 
        tdNameStructure.textContent = nameStructure; 
        tr.appendChild(tdNameStructure); 

        //veff  
        //const tdVeff = document.createElement("td"); 
        //tdVeff.textContent = veff !== "null" ? veff : '-' ; 
        //tr.appendChild(tdVeff); 


        //method  
        const tdMethod = document.createElement("td"); 
        tdMethod.textContent = method !== "null" ? method : '-' ;  
        tr.appendChild(tdMethod); 

        //quid  
        const tdQuid = document.createElement("td"); 
        tdQuid.textContent = (quid !== null && quid !== 'null' && quid !== undefined) ? quid : '-';
        tr.appendChild(tdQuid); 


        //auc  
        const tdAuc = document.createElement("td"); 
        tdAuc.textContent = details.studiedModel.auc != null 
            ? details.studiedModel.auc 
            : "-"; 
        tr.appendChild(tdAuc); 

        //aic  
        const tdAic = document.createElement("td"); 
        // tdAic.textContent = (aic !== null && aic !== 'null' && aic !== undefined) ? aic : '-';
        tdAic.textContent = details.studiedModel.aic != null 
            ? details.studiedModel.aic 
            : "-"; 
        tr.appendChild(tdAic); 

      
        tbody.appendChild(tr); 
    }

    // function displayIC68Curves(nameModel, nameStructure, param1, param2, param3, param4, param5) {
    //     // const variations = 5; // nombre de courbes à générer
    //     // const stdDev = 0.05;  // suppose un écart-type de 5%, à adapter selon l'échelle réelle
    //     console.log("enter in displayIC68")
    //     const curveData = computeCurveData(nameModel, param1, param2, param3, param4, param5);
    //     const dataset = {
    //         label: `${nameModel} IC68 - ${i + 1}`,
    //         data: curveData.x.map((d, j) => ({x: d, y: curveData.y[j]})),
    //         fill: false,
    //         pointRadius: 0,
    //         borderColor: getRandomColor(),
    //         borderDash: [5, 5],
    //         tension: 0.5,
    //     };
    //     plotChart.data.datasets.push(dataset);

    //     // for (let i = 0; i < variations; i++) {
    //     //     const p1 = param1 * (1 + (Math.random() - 0.5) * stdDev * 2);
    //     //     const p2 = param2 * (1 + (Math.random() - 0.5) * stdDev * 2);
    //     //     const p3 = param3 * (1 + (Math.random() - 0.5) * stdDev * 2);
    //     //     const p4 = param4 * (1 + (Math.random() - 0.5) * stdDev * 2);
    //     //     const p5 = param5 * (1 + (Math.random() - 0.5) * stdDev * 2);
    
    //     //     const curveData = computeCurveData(nameModel, p1, p2, p3, p4, p5);
    
    //     //     const dataset = {
    //     //         label: `${nameModel} IC68 - ${i + 1}`,
    //     //         data: curveData.x.map((d, j) => ({x: d, y: curveData.y[j]})),
    //     //         fill: false,
    //     //         pointRadius: 0,
    //     //         borderColor: getRandomColor(),
    //     //         borderDash: [5, 5],
    //     //         tension: 0.5,
    //     //     };
    
    //     //     plotChart.data.datasets.push(dataset);
    //     // }
    
    //     plotChart.update();
    // }
    
    
    // function displayIC95Curves(nameModel, nameStructure, param1, param2, param3, param4, param5) {
    //     console.log("entering displayIC95Curves");
    
    //     const canvas = document.querySelector("canvas");
    //     if (!canvas) return;
    
    //     // recalcul de la courbe avec les paramètres IC95
    //     const curveData = computeCurveData(nameModel, param1, param2, param3, param4, param5);
    
    //     const newDataset = {
    //         label: `${nameModel} - ${nameStructure} (IC95)`,
    //         data: curveData.x.map((d, i) => ({ x: d, y: curveData.y[i] })),
    //         fill: false,
    //         pointRadius: 0,
    //         pointHoverRadius: 5,
    //         borderColor: getRandomColor(), 
    //         borderDash: [5, 5], 
    //         tension: 0.5,
    //     };
    
    //     if (!plotChart) {
    //         plotChart = new Chart(canvas.getContext("2d"), {
    //             type: "line",
    //             data: {
    //                 datasets: [newDataset],
    //             },
    //             options: {
    //                 interaction: {
    //                     mode: "nearest",
    //                     axis: "x",
    //                     intersect: false,
    //                 },
    //                 scales: {
    //                     x: {
    //                         type: "linear",
    //                         position: "bottom",
    //                         title: { display: true, text: "D (Gy)" },
    //                     },
    //                     y: {
    //                         title: { display: true, text: "P" },
    //                     },
    //                 },
    //                 plugins: {
    //                     tooltip: {
    //                         enabled: true,
    //                         mode: "nearest",
    //                         intersect: false,
    //                     },
    //                     legend: { 
    //                         position: "left", 
    //                         display: true, 
    //                         onClick: function (evt, legendItem, legend) {
    //                             const datasetIndex = legendItem.datasetIndex;
    //                             const selectedDataset = legend.chart.data.datasets[datasetIndex]; // récupérer la courbe que l'user utilise 
    //                             selectedIC95Key = selectedDataset.label.split(" - ").slice(0,3).join("_");
                
    //                             alert(`Modèle sélectionné : ${selectedIC95Key}`);
    //                         }
    //                     },
    //                 },
    //             },
    //         });
    //     } else {
    //         plotChart.data.datasets.push(newDataset);
    //         plotChart.update();
    //     }
    // }

    // function to add the nameModel to the dictionnary 
    // function addModelToList(details, nameModel, nameStructure, nameAuthor) {
    //     compteur++ ;  
    //     const key = `${nameModel}_${nameStructure}_${nameAuthor}_${compteur}`;

    //     const params = [
    //         details.studiedModel.parameter1ConfInterval95max,
    //         details.studiedModel.parameter2ConfInterval95max,
    //         details.studiedModel.parameter3ConfInterval95max,
    //         details.studiedModel.parameter4ConfInterval95max,
    //         details.studiedModel.parameter5ConfInterval95max
    //     ]; 

    //     console.log(`IC95 params pour ${nameModel} - ${nameStructure} - ${nameAuthor}:`, params);

    //     // Sauvegarde des paramètres IC95
    //     modelsIC95[key] = {
    //         nameModel,
    //         nameStructure,
    //         nameAuthor,
    //         params: params
    //     };

    //     // Ajouter le bouton si il n'existe pas encore
    //     const list = document.getElementById("modelList");
    //     if (!document.getElementById(key)) {
    //         const btn = document.createElement("button");
    //         btn.id = key;
    //         btn.textContent = `${nameModel} - ${nameStructure}`;
    //         btn.addEventListener("click", () => {
    //             selectedIC95Key = key;
    //             console.log("Modèle sélectionné :", selectedIC95Key);

    //             // Visualisation : surbrillance du bouton sélectionné
    //             Array.from(list.children).forEach(b => b.classList.remove("selected"));
    //             btn.classList.add("selected");
    //         });
    //         list.appendChild(btn);
    //     }
    // }


    // const btnIC68 = document.getElementById("btnIC68");
    // btnIC68.addEventListener("click", function () {
    // if (!selectedIC95Key) {
    //     alert("Veuillez sélectionner un modèle avant de tracer IC95 !");
    //     return;
    // }

    // const modelData = modelsIC95[selectedIC95Key];
    // if (modelData) {
    //     displayIC95Curves(
    //         modelData.nameModel,
    //         modelData.nameStructure,
    //         ...modelData.params.map(Number)
    //     );
    // }
    // });


    

});
