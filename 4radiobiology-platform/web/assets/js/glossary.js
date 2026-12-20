// Glossary page: the search box that filters the A-to-Z list and the "Read more"
// buttons that reveal the rest of a definition.
//
// The search bar itself (clear button, count, "nothing found") is the shared
// component in assets/js/site_search.js; what is filtered is decided here.
document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.az-more-btn').forEach(function (button) {
        button.addEventListener('click', function () {
            const definition = button.closest('.az-definition');
            const more = definition.querySelector('.az-more');
            const icon = button.querySelector('i');
            const expanded = button.getAttribute('aria-expanded') === 'true';

            more.hidden = expanded;
            button.setAttribute('aria-expanded', expanded ? 'false' : 'true');
            button.textContent = expanded ? 'Read more ' : 'Read less ';
            if (icon) {
                icon.classList.toggle('fa-chevron-down', expanded);
                icon.classList.toggle('fa-chevron-up', !expanded);
                button.appendChild(icon);
            }
        });
    });

    // The A-to-Z buttons, keyed by the panel they point at: the search greys out
    // the ones whose letter it left with nothing to show.
    const navItems = new Map();
    document.querySelectorAll('.az-nav-item[href]').forEach(function (item) {
        navItems.set(item.getAttribute('href').slice(1), item);
    });

    const panels = document.querySelectorAll('.az-panel');

    // ---------------------------------------------------------------- search
    // Substring ("contains") filter over the terms already on the page: what is
    // typed is looked for anywhere in the term and in its definition, so "50"
    // brings back "D50" as well as "50-cell cut-off". Every entry whose text does
    // not contain the string is hidden, along with the letter panels and A-to-Z
    // buttons left with nothing to show.
    const searchInput = document.getElementById('glossary-search');

    // Built once: the text never changes after the page is rendered, so walking
    // the DOM on every keystroke would re-read every definition for nothing. The
    // original text of each part is kept here because highlighting rewrites those
    // elements, and they have to be restorable when the search changes.
    const entries = Array.prototype.map.call(
        document.querySelectorAll('.az-entry'),
        function (entry) {
            const term = entry.querySelector('.az-term');
            const definition = entry.querySelector('.az-definition-text');
            // the hidden second half of a cut definition is searched and
            // highlighted too, so expanding "Read more" on a result already shows
            // the matches; the "Read more" button's own label is not part of the
            // entry and must stay out of what is searched
            const more = entry.querySelector('.az-more');

            const parts = [];
            [term, definition, more].forEach(function (element) {
                if (element) {
                    parts.push({ element: element, text: element.textContent });
                }
            });

            return {
                element: entry,
                parts: parts,
                haystack: SiteSearch.normalise(parts.map(function (p) {
                    return p.text;
                }).join(' '))
            };
        }
    );

    SiteSearch.init({
        input: searchInput,
        clearButton: document.getElementById('glossary-search-clear'),
        countLabel: document.getElementById('glossary-search-count'),
        noResults: document.getElementById('glossary-no-results'),
        noun: 'term',
        onFilter: function (query) {
            let matches = 0;

            entries.forEach(function (entry) {
                const hit = query === '' || entry.haystack.indexOf(query) !== -1;
                entry.element.hidden = !hit;
                if (!hit) {
                    return;
                }
                matches += 1;
                // term AND definition, so every occurrence of what was typed is
                // marked wherever it sits in the entry
                entry.parts.forEach(function (part) {
                    SiteSearch.highlight(part.element, part.text, query);
                });
            });

            // a letter with no match left is hidden, and its A-to-Z button greyed
            // out the same way as a letter the glossary holds no term for at all
            panels.forEach(function (panel) {
                const empty = !panel.querySelector('.az-entry:not([hidden])');
                panel.hidden = empty;
                const navItem = navItems.get(panel.id);
                if (navItem) {
                    navItem.classList.toggle('az-nav-item-empty', empty);
                    navItem.setAttribute('aria-disabled', empty ? 'true' : 'false');
                }
            });

            return matches;
        }
    });

    // a greyed-out letter points at a panel the search has taken off the screen
    navItems.forEach(function (item) {
        item.addEventListener('click', function (event) {
            if (item.classList.contains('az-nav-item-empty')) {
                event.preventDefault();
            }
        });
    });
});
