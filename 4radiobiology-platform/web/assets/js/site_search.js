// Behaviour shared by the search bars of the site (glossary.php,
// models_available.php): the clear button, the Escape shortcut, the result count
// and the "nothing found" message.
//
// What each page actually filters stays its own business: init() calls
// onFilter(query) whenever the text changes and only needs the number of matches
// back, so a page can hide list items, table rows or whole sections as it sees fit.
(function (global) {
    'use strict';

    // é -> e, Á -> a ... so a word written with accents also answers to its
    // unaccented spelling and the reader never has to reproduce them. Greek
    // letters have no latin decomposition, so α and γ keep matching themselves.
    function normalise(text) {
        return String(text).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    }

    // Re-draw `element` as `text`, with EVERY occurrence of `query` wrapped in a
    // <mark>, so it is visible why an entry came back and where the match is.
    // Rebuilt from the raw text each time, so no highlight from a previous search
    // can survive into the next one.
    //
    // `text` must be the element's own plain text: it is written back as text
    // nodes, never as HTML, so nothing coming from the database can turn into
    // markup here.
    function highlight(element, text, query) {
        if (!element) {
            return;
        }
        element.textContent = '';
        if (query === '') {
            element.textContent = text;
            return;
        }

        // normalise() maps every character to exactly one character (it only drops
        // combining marks and lowercases), so an index into the normalised string
        // is also an index into the original one, and the highlight keeps the
        // original spelling and case rather than the typed one
        const haystack = normalise(text);
        const fragment = document.createDocumentFragment();
        let from = 0;
        let at = haystack.indexOf(query);

        while (at !== -1) {
            if (at > from) {
                fragment.appendChild(document.createTextNode(text.slice(from, at)));
            }
            const mark = document.createElement('mark');
            mark.className = 'site-search-hit';
            mark.textContent = text.slice(at, at + query.length);
            fragment.appendChild(mark);
            from = at + query.length;
            at = haystack.indexOf(query, from);
        }

        fragment.appendChild(document.createTextNode(text.slice(from)));
        element.appendChild(fragment);
    }

    /**
     * Wire one search bar.
     *
     * options.input        the <input> of the search bar (required)
     * options.clearButton  the × button, hidden while the box is empty
     * options.countLabel   element the "N terms found" line is written into
     * options.noResults    element shown when a non-empty search matches nothing
     * options.noun         what is being counted, singular (default "result")
     * options.nounPlural   its plural (default: noun + "s")
     * options.onFilter     called with the normalised query, returns the number
     *                      of matches. Called with "" when the box is emptied.
     *
     * Returns an object with apply(), to re-run the filter after the page changed.
     */
    function init(options) {
        const input = options.input;
        if (!input) {
            return null;
        }

        const clearButton = options.clearButton || null;
        const countLabel = options.countLabel || null;
        const noResults = options.noResults || null;
        const noun = options.noun || 'result';
        const nounPlural = options.nounPlural || (noun + 's');

        function apply() {
            const query = normalise(input.value).trim();
            const matches = options.onFilter(query) || 0;

            if (noResults) {
                noResults.hidden = query === '' || matches > 0;
            }
            if (countLabel) {
                countLabel.hidden = query === '';
                countLabel.textContent = matches === 1
                    ? '1 ' + noun + ' found'
                    : matches + ' ' + nounPlural + ' found';
            }
            if (clearButton) {
                clearButton.hidden = input.value === '';
            }
        }

        input.addEventListener('input', apply);

        // Escape empties the box, the way a search field is expected to behave
        input.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && input.value !== '') {
                input.value = '';
                apply();
            }
        });

        if (clearButton) {
            clearButton.addEventListener('click', function () {
                input.value = '';
                apply();
                input.focus();
            });
        }

        // run once on load: a browser restoring the previous value on a back
        // navigation would otherwise show the whole list under a filled-in box
        apply();

        return { apply: apply };
    }

    global.SiteSearch = {
        normalise: normalise,
        highlight: highlight,
        init: init
    };
})(window);
